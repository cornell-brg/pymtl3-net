"""
==========================================================================
TorusNetworkMflitCreditRTL_test.py
==========================================================================
Tests for multi-flit, multi-class credit-based 2D torus network
(`TorusNetworkMflitCreditRTL`) with wormhole grant-hold switching,
out-of-band 2D dateline VC promotion, Y-to-X turn VC reset, and
packet-atomic dateline ejection (`MflitDatelineEjectRTL`).

Author : Yanghui Ou
  Date : Dec 27, 2026
"""
import os
import pytest
import hypothesis
from hypothesis import strategies as st

from pymtl3 import *
from pymtl3.stdlib.test_utils import mk_test_case_table
from pymtl3.stdlib.test_utils.test_helpers import (
  config_model_with_cmdline_opts,
  finalize_verilator,
)

from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos

from ..TorusNetworkMflitCreditRTL import TorusNetworkMflitCreditRTL

#-------------------------------------------------------------------------
# Multi-flit header format (16-bit phit, no .vc_id / src_x / src_y)
#-------------------------------------------------------------------------

@bitstruct
class TorusMflitHdr:
  dst_x  : Bits3
  dst_y  : Bits3
  plen   : Bits4
  opaque : Bits6

def mk_pkt( dst_x, dst_y, opq, body_vals ):
  hdr = TorusMflitHdr( dst_x, dst_y, len( body_vals ), opq ).to_bits()
  return [ hdr ] + [ Bits16( v ) for v in body_vals ]

def split_packets( flits ):
  # Parse contiguous multi-flit packets from a flat phit stream; raises
  # AssertionError if any packet is truncated or interleaved.
  pkts = []
  idx  = 0
  while idx < len( flits ):
    hdr  = TorusMflitHdr.from_bits( Bits16( int( flits[idx] ) ) )
    plen = int( hdr.plen )
    end  = idx + 1 + plen
    assert end <= len( flits ), (
      f'Truncated packet at idx={idx}: expected {plen} body flits!'
    )
    pkts.append( tuple( int( x ) for x in flits[idx:end] ) )
    idx = end
  return pkts

def verify_mflit_run( ncols, nrows, num_classes, credit_line, chl_lat,
                      items, cmdline_opts, src_intv=0, snk_intv=0,
                      max_cycles=2500 ):
  # items: list of (src_id, cls_id, dst_x, dst_y, opq, body_vals)
  n       = ncols * nrows
  MeshPos = mk_mesh_pos( ncols, nrows )
  dut     = TorusNetworkMflitCreditRTL(
    TorusMflitHdr, MeshPos, ncols=ncols, nrows=nrows,
    num_classes=num_classes, credit_line=credit_line,
  )
  dut.set_param( 'top.channels*.construct', latency=chl_lat )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, duts=[] )
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()

  src_q  = [ [ [] for _ in range( num_classes ) ] for _ in range( n ) ]
  exp_rx = [ [ [] for _ in range( num_classes ) ] for _ in range( n ) ]
  got_rx = [ [ [] for _ in range( num_classes ) ] for _ in range( n ) ]

  for s_id, c, dx, dy, opq, body in items:
    flits = mk_pkt( dx, dy, opq, body )
    d_id  = dy * ncols + dx
    src_q[s_id][c].extend( flits )
    exp_rx[d_id][c].append( tuple( int( x ) for x in flits ) )

  tx_idx  = [ [ 0 for _ in range( num_classes ) ] for _ in range( n ) ]
  exp_tot = sum( len( fl ) for t in src_q for fl in t )
  got_tot = 0

  try:
    for cyc in range( max_cycles ):
      for i in range( n ):
        for c in range( num_classes ):
          q = src_q[i][c]
          k = tx_idx[i][c]
          can_send = ( k < len( q ) ) and (
            src_intv == 0 or ( ( cyc + i + c ) % ( src_intv + 1 ) == 0 )
          )
          if can_send:
            dut.recv[i][c].val @= 1
            dut.recv[i][c].msg @= q[k]
          else:
            dut.recv[i][c].val @= 0
            dut.recv[i][c].msg @= Bits16(0)

          can_recv = (
            snk_intv == 0 or ( ( cyc + i + c ) % ( snk_intv + 1 ) == 0 )
          )
          dut.send[i][c].rdy @= 1 if can_recv else 0

      dut.sim_eval_combinational()

      for i in range( n ):
        for c in range( num_classes ):
          if dut.recv[i][c].val and dut.recv[i][c].rdy:
            tx_idx[i][c] += 1
          if dut.send[i][c].val and dut.send[i][c].rdy:
            got_rx[i][c].append( int( dut.send[i][c].msg ) )
            got_tot += 1

      dut.sim_tick()
      if got_tot == exp_tot:
        break

    assert got_tot == exp_tot, (
      f'Timed out: received {got_tot}/{exp_tot} flits in {max_cycles} cyc'
    )

    # Verify strictly contiguous, non-interleaved packet boundaries
    for i in range( n ):
      for c in range( num_classes ):
        got_pkts = split_packets( got_rx[i][c] )
        assert sorted( got_pkts ) == sorted( exp_rx[i][c] )
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# Sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  MeshPos = mk_mesh_pos( 2, 2 )
  dut = TorusNetworkMflitCreditRTL( TorusMflitHdr, MeshPos,
                                    ncols=2, nrows=2,
                                    num_classes=2, credit_line=2 )
  dut.elaborate()
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()
  dut.sim_tick()
  dut.sim_tick()

#-------------------------------------------------------------------------
# Directed topology, class count, credit_line, and channel latency matrix
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'ncols, nrows, num_classes, credit_line, chl_lat',
  [
    ( 2, 2, 1, 2, 0 ),
    ( 2, 2, 2, 2, 0 ),
    ( 2, 2, 2, 1, 1 ),
    ( 2, 3, 1, 1, 1 ),
    ( 2, 3, 2, 1, 0 ),
    ( 3, 2, 2, 1, 1 ),
    ( 3, 3, 1, 1, 0 ),
    ( 3, 3, 1, 2, 2 ),
  ],
)
def test_mflit_torus_matrix( ncols, nrows, num_classes, credit_line,
                             chl_lat, cmdline_opts ):
  items = []
  idx   = 0
  for sy in range( nrows ):
    for sx in range( ncols ):
      s_id = sy * ncols + sx
      for c in range( num_classes ):
        for k in range( 2 ):
          dx   = ( sx + c + k + 1 ) % ncols
          dy   = ( sy + c + k + 1 ) % nrows
          plen = ( idx % 4 )
          body = [ ( ( idx & 0xff ) << 8 ) | b for b in range( plen ) ]
          items.append(( s_id, c, dx, dy, idx & 0x3f, body ))
          idx += 1

  verify_mflit_run(
    ncols, nrows, num_classes, credit_line, chl_lat,
    items, cmdline_opts, src_intv=0, snk_intv=1,
  )

#-------------------------------------------------------------------------
# Y->X turn VC reset + concurrent even-VC wormhole atomicity & dateline
# ejection atomicity under flit bubbles and slow sink
#-------------------------------------------------------------------------

def test_y_to_x_reset_and_dateline_eject_atomicity( cmdline_opts ):
  # 3x3 torus, 1 class (VCs {0, 1}), credit_line=1:
  # - Pkt A: (0,0) -> (1,2): crosses Y-dateline SOUTH (VC 1), turns Y->X
  #   EAST at (0,2) resetting VC 1 -> VC 0, arrives at (1,2) on VC 0!
  # - Pkt B: (0,2) -> (1,2): injects directly EAST on VC 0 at (0,2),
  #   colliding with Pkt A on su_even[EAST]!
  # - Pkt C: (2,2) -> (1,2): goes WEST on VC 0 (non-dateline).
  # - Pkt D: (0,1) -> (1,2): goes NORTH to (0,2), then turns EAST (VC 0).
  # - Pkt E: (2,2) -> (0,2): crosses X-dateline EAST (VC 1) to (0,2),
  #   while Pkt F (1,2) -> (0,2) goes WEST (VC 0) -> simultaneous VC 0 &
  #   VC 1 multi-flit ejection at (0,2)!
  items = [
    ( 0, 0, 1, 2, 0x01, [ 0xa001, 0xa002, 0xa003, 0xa004 ] ),
    ( 6, 0, 1, 2, 0x02, [ 0xb001, 0xb002, 0xb003, 0xb004 ] ),
    ( 8, 0, 1, 2, 0x03, [ 0xc001, 0xc002, 0xc003 ] ),
    ( 3, 0, 1, 2, 0x04, [ 0xd001, 0xd002 ] ),
    ( 8, 0, 0, 2, 0x05, [ 0xe001, 0xe002, 0xe003, 0xe004 ] ),
    ( 7, 0, 0, 2, 0x06, [ 0xf001, 0xf002, 0xf003, 0xf004 ] ),
  ]
  verify_mflit_run(
    3, 3, 1, credit_line=1, chl_lat=1, items=items,
    cmdline_opts=cmdline_opts, src_intv=1, snk_intv=3, max_cycles=1500,
  )

#-------------------------------------------------------------------------
# Mid-packet cross-class bypass across 2D dateline
#-------------------------------------------------------------------------

def test_mflit_mid_packet_cross_class_bypass( cmdline_opts ):
  ncols, nrows = 2, 3
  MeshPos = mk_mesh_pos( ncols, nrows )
  dut     = TorusNetworkMflitCreditRTL(
    TorusMflitHdr, MeshPos, ncols=ncols, nrows=nrows,
    num_classes=2, credit_line=1,
  )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, duts=[] )
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()

  try:
    n   = ncols * nrows
    dst = 5  # (1, 2) from (0, 0): SOUTH Y-dateline -> Y->X turn EAST!
    for i in range( n ):
      for c in range( 2 ):
        dut.recv[i][c].val @= 0
        dut.recv[i][c].msg @= Bits16(0)
        dut.send[i][c].rdy @= 1

    c0_pkt = mk_pkt( 1, 2, 0x01, [ 0x1111, 0x2222, 0x3333, 0x4444 ] )
    c1_pkt = mk_pkt( 1, 2, 0x02, [ 0xaaaa, 0xbbbb, 0xcccc ] )
    c0_tx  = 0
    c0_got = []

    # Send Class 0 packet and freeze its sink right after receiving header
    for _ in range( 30 ):
      if c0_tx < len( c0_pkt ):
        dut.recv[0][0].val @= 1
        dut.recv[0][0].msg @= c0_pkt[c0_tx]
      else:
        dut.recv[0][0].val @= 0

      dut.send[dst][0].rdy @= 1 if len( c0_got ) == 0 else 0
      dut.sim_eval_combinational()
      if dut.recv[0][0].val and dut.recv[0][0].rdy:
        c0_tx += 1
      if dut.send[dst][0].val and dut.send[dst][0].rdy:
        c0_got.append( int( dut.send[dst][0].msg ) )
      dut.sim_tick()
      if len( c0_got ) == 1 and c0_tx >= 3:
        break

    assert len( c0_got ) == 1

    # Class 0 is now frozen mid-packet across the 2D torus path!
    # Inject full Class 1 multi-flit packet along the exact same path ->
    # MUST arrive intact without waiting for Class 0!
    c1_tx  = 0
    c1_got = []
    for _ in range( 40 ):
      if c0_tx < len( c0_pkt ):
        dut.recv[0][0].val @= 1
        dut.recv[0][0].msg @= c0_pkt[c0_tx]
      else:
        dut.recv[0][0].val @= 0

      if c1_tx < len( c1_pkt ):
        dut.recv[0][1].val @= 1
        dut.recv[0][1].msg @= c1_pkt[c1_tx]
      else:
        dut.recv[0][1].val @= 0

      dut.send[dst][0].rdy @= 0
      dut.send[dst][1].rdy @= 1
      dut.sim_eval_combinational()
      if dut.recv[0][0].val and dut.recv[0][0].rdy:
        c0_tx += 1
      if dut.recv[0][1].val and dut.recv[0][1].rdy:
        c1_tx += 1
      if dut.send[dst][1].val and dut.send[dst][1].rdy:
        c1_got.append( int( dut.send[dst][1].msg ) )
      dut.sim_tick()
      if len( c1_got ) == len( c1_pkt ):
        break

    assert c1_got == [ int( x ) for x in c1_pkt ]

    # Release Class 0 sink -> remaining body flits finish cleanly!
    dut.recv[0][1].val @= 0
    for _ in range( 40 ):
      if c0_tx < len( c0_pkt ):
        dut.recv[0][0].val @= 1
        dut.recv[0][0].msg @= c0_pkt[c0_tx]
      else:
        dut.recv[0][0].val @= 0
      dut.send[dst][0].rdy @= 1
      dut.sim_eval_combinational()
      if dut.recv[0][0].val and dut.recv[0][0].rdy:
        c0_tx += 1
      if dut.send[dst][0].val and dut.send[dst][0].rdy:
        c0_got.append( int( dut.send[dst][0].msg ) )
      dut.sim_tick()
      if len( c0_got ) == len( c0_pkt ):
        break

    assert c0_got == [ int( x ) for x in c0_pkt ]
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# Directed deadlock stress with credit_line=1 and slow sinks
#-------------------------------------------------------------------------

stress_case_table = mk_test_case_table([
  (                     'nc nr cls crd lat src_i snk_i' ),
  [ 'all2all_2x2_cls2',  2, 2, 2,  1,  1,  0,    2     ],
  [ 'all2all_2x3_cls2',  2, 3, 2,  1,  1,  1,    2     ],
  [ 'all2all_3x2_cls1',  3, 2, 1,  1,  2,  0,    3     ],
  [ 'hotspot_3x3_cls1',  3, 3, 1,  1,  1,  0,    3     ],
])

@pytest.mark.parametrize( **stress_case_table )
def test_mflit_torus_stress( test_params, cmdline_opts ):
  nc, nr = test_params.nc, test_params.nr
  cls    = test_params.cls
  items  = []
  idx    = 0
  for sy in range( nr ):
    for sx in range( nc ):
      s_id = sy * nc + sx
      for c in range( cls ):
        if nc * nr <= 6:
          for dy in range( nr ):
            for dx in range( nc ):
              plen = ( idx % 3 ) + 1
              body = [ ( ( idx & 0xff ) << 8 ) | b for b in range( plen ) ]
              items.append(( s_id, c, dx, dy, idx & 0x3f, body ))
              idx += 1
        else:
          for k in range( 2 ):
            plen = ( idx % 3 ) + 1
            body = [ ( ( idx & 0xff ) << 8 ) | b for b in range( plen ) ]
            items.append(( s_id, c, nc - 1, nr - 1, idx & 0x3f, body ))
            idx += 1

  verify_mflit_run(
    nc, nr, cls, test_params.crd, test_params.lat, items, cmdline_opts,
    src_intv=test_params.src_i, snk_intv=test_params.snk_i, max_cycles=3500,
  )

#-------------------------------------------------------------------------
# Hypothesis property-based random test
#-------------------------------------------------------------------------

@st.composite
def mflit_torus_strategy( draw ):
  # Bound 2-class configs to <= 6 routers so Verilator CI obj_dir stays
  # well below runner RAM limits while covering square & rectangular tori.
  ncols, nrows, num_classes = draw( st.sampled_from([
    ( 2, 2, 1 ), ( 2, 2, 2 ),
    ( 2, 3, 1 ), ( 2, 3, 2 ),
    ( 3, 2, 1 ), ( 3, 2, 2 ),
    ( 3, 3, 1 ),
  ]) )
  max_crd     = 1 if ( num_classes == 2 and ncols * nrows > 4 ) else 2
  credit_line = draw( st.integers( 1, max_crd ) )
  chl_lat     = draw( st.integers( 0, 2 ) )
  src_intv    = draw( st.integers( 0, 2 ) )
  snk_intv    = draw( st.integers( 0, 3 ) )
  npkts       = draw( st.integers( 1, 14 ) )
  n           = ncols * nrows
  items       = []
  for k in range( npkts ):
    s_id = draw( st.integers( 0, n - 1 ) )
    c    = draw( st.integers( 0, num_classes - 1 ) )
    dx   = draw( st.integers( 0, ncols - 1 ) )
    dy   = draw( st.integers( 0, nrows - 1 ) )
    plen = draw( st.integers( 0, 4 ) )
    body = [ draw( st.integers( 0, 0xffff ) ) for _ in range( plen ) ]
    items.append(( s_id, c, dx, dy, k & 0x3f, body ))
  return (
    ncols, nrows, num_classes, credit_line,
    chl_lat, src_intv, snk_intv, items,
  )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 4 if os.environ.get( 'CI' ) else 20,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=mflit_torus_strategy() )
def test_hypothesis_mflit_torus( cfg, cmdline_opts ):
  (
    ncols, nrows, num_classes, credit_line,
    chl_lat, src_intv, snk_intv, items,
  ) = cfg
  verify_mflit_run(
    ncols, nrows, num_classes, credit_line, chl_lat, items, cmdline_opts,
    src_intv=src_intv, snk_intv=snk_intv, max_cycles=2500,
  )
