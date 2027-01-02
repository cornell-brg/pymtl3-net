"""
==========================================================================
TorusNetworkCreditRTL_test.py
==========================================================================
Tests for multi-class credit-based 2D torus (`TorusNetworkCreditRTL`)
with out-of-band 2D dateline VC switching and Y-to-X turn VC reset.

Author : Yanghui Ou
  Date : Dec 27, 2026
"""
import os
import pytest
import hypothesis
from hypothesis import strategies as st

from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSource
from pymtl3.stdlib.test_utils import mk_test_case_table
from pymtl3.stdlib.test_utils.test_helpers import (
  config_model_with_cmdline_opts,
  finalize_verilator,
)

from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL as TestNetSink
from pymtl3_net.ocnlib.utils import run_sim

from ..TorusNetworkCreditRTL import TorusNetworkCreditRTL

#-------------------------------------------------------------------------
# Packet types (no .vc_id, src_x, or src_y fields!)
#-------------------------------------------------------------------------

@bitstruct
class TorusPkt32:
  dst_x   : Bits3
  dst_y   : Bits3
  opaque  : Bits6
  payload : Bits20

@bitstruct
class WideTorusPkt96:
  dst_x   : Bits3
  dst_y   : Bits3
  opaque  : Bits10
  payload : Bits80

#-------------------------------------------------------------------------
# Helpers
#-------------------------------------------------------------------------

def arrange_class_pkts( ncols, nrows, num_classes, items ):
  # Each item is ( src_id, cls_id, pkt ).
  n        = ncols * nrows
  src_pkts = [ [ [] for _ in range( num_classes ) ] for _ in range( n ) ]
  dst_pkts = [ [ [] for _ in range( num_classes ) ] for _ in range( n ) ]
  for src_id, c, pkt in items:
    dst_id = int( pkt.dst_y ) * ncols + int( pkt.dst_x )
    src_pkts[src_id][c].append( pkt )
    dst_pkts[dst_id][c].append( pkt )
  return src_pkts, dst_pkts

def mk_torus_shift_items( ncols, nrows, num_classes, n_per_cls=2,
                          PktType=TorusPkt32 ):
  items = []
  for sy in range( nrows ):
    for sx in range( ncols ):
      s_id = sy * ncols + sx
      for c in range( num_classes ):
        for k in range( n_per_cls ):
          dx  = ( sx + c + k + 1 ) % ncols
          dy  = ( sy + c + k + 1 ) % nrows
          pld = ( c << 14 ) | ( s_id << 8 ) | ( ( dy * ncols + dx ) << 2 ) | k
          items.append(( s_id, c, PktType( dx, dy, ( c << 3 ) | k, pld ) ))
  return items

def mk_all2all_items( ncols, nrows, num_classes ):
  items = []
  for sy in range( nrows ):
    for sx in range( ncols ):
      s_id = sy * ncols + sx
      for dy in range( nrows ):
        for dx in range( ncols ):
          for c in range( num_classes ):
            pld = ( c << 14 ) | ( s_id << 8 ) | ( dy * ncols + dx )
            items.append(( s_id, c, TorusPkt32( dx, dy, s_id & 0x3f, pld ) ))
  return items

def mk_hotspot_items( ncols, nrows, num_classes ):
  items = []
  dx, dy = ncols - 1, nrows - 1
  for s_id in range( ncols * nrows ):
    for c in range( num_classes ):
      for k in range( 3 ):
        pld = ( c << 14 ) | ( s_id << 6 ) | k
        items.append((
          s_id, c, TorusPkt32( dx, dy, ( s_id + k ) & 0x3f, pld )
        ))
  return items

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, PacketType, PositionType, ncols, nrows, num_classes,
                 credit_line, src_pkts, dst_pkts ):
    s.nrouters    = ncols * nrows
    s.num_classes = num_classes

    s.src = [
      [ TestSource( PacketType, src_pkts[i][c] )
        for c in range( num_classes ) ]
      for i in range( s.nrouters )
    ]

    s.dut = TorusNetworkCreditRTL(
      PacketType, PositionType, ncols=ncols, nrows=nrows,
      num_classes=num_classes, credit_line=credit_line,
    )

    s.sink = [
      [ TestNetSink( PacketType, dst_pkts[i][c] )
        for c in range( num_classes ) ]
      for i in range( s.nrouters )
    ]

    for i in range( s.nrouters ):
      for c in range( num_classes ):
        s.src[i][c].send //= s.dut.recv[i][c]
        s.dut.send[i][c] //= s.sink[i][c].recv

  def done( s ):
    for i in range( s.nrouters ):
      for c in range( s.num_classes ):
        if not s.src[i][c].done() or not s.sink[i][c].done():
          return False
    return True

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  MeshPos = mk_mesh_pos( 3, 3 )
  dut = TorusNetworkCreditRTL( TorusPkt32, MeshPos, ncols=3, nrows=3,
                               num_classes=2, credit_line=2 )
  dut.elaborate()
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()
  dut.sim_tick()
  dut.sim_tick()

#-------------------------------------------------------------------------
# Topology, class count, credit_line, and channel latency matrix
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'ncols, nrows, num_classes, credit_line, chl_lat',
  [
    ( 2, 2, 1, 2, 0 ),
    ( 2, 2, 2, 1, 1 ),
    ( 2, 3, 2, 1, 1 ),
    ( 3, 2, 2, 1, 1 ),
    ( 3, 3, 1, 1, 0 ),
    ( 3, 3, 2, 1, 1 ),
    ( 2, 2, 3, 2, 0 ),
    ( 4, 2, 1, 2, 2 ),
  ],
)
def test_torus_credit_matrix( ncols, nrows, num_classes, credit_line,
                              chl_lat, cmdline_opts ):
  MeshPos = mk_mesh_pos( ncols, nrows )
  items   = mk_torus_shift_items( ncols, nrows, num_classes, n_per_cls=2 )
  src_pkts, dst_pkts = arrange_class_pkts( ncols, nrows, num_classes, items )

  th = TestHarness( TorusPkt32, MeshPos, ncols, nrows, num_classes,
                    credit_line, src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  run_sim( th, cmdline_opts, max_cycles=1500 )

#-------------------------------------------------------------------------
# Wide payload (> 64 bits, no .vc_id)
#-------------------------------------------------------------------------

def test_wide_packet_no_vc( cmdline_opts ):
  ncols, nrows, num_classes = 2, 2, 2
  MeshPos = mk_mesh_pos( ncols, nrows )
  items   = mk_torus_shift_items( ncols, nrows, num_classes, n_per_cls=2,
                                  PktType=WideTorusPkt96 )
  src_pkts, dst_pkts = arrange_class_pkts( ncols, nrows, num_classes, items )

  th = TestHarness( WideTorusPkt96, MeshPos, ncols, nrows, num_classes,
                    2, src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  run_sim( th, cmdline_opts, max_cycles=800 )

#-------------------------------------------------------------------------
# Cross-class bypass under stalled Class 0 (zero HOL blocking across 2D
# Y-dateline + Y->X turn + X-dateline!)
#-------------------------------------------------------------------------

def test_cross_class_bypass_2d_dateline( cmdline_opts ):
  ncols, nrows = 3, 3
  MeshPos = mk_mesh_pos( ncols, nrows )

  # Wrap inside a thin top component with child `dut` so PyMTL3 preserves
  # the `s.dut` hierarchy prefix and reuses the cached 3x3 build.
  class BypassWrapper( Component ):
    def construct( s ):
      n      = ncols * nrows
      s.recv = [ [ RecvIfcRTL( TorusPkt32 ) for _ in range( 2 ) ]
                 for _ in range( n ) ]
      s.send = [ [ SendIfcRTL( TorusPkt32 ) for _ in range( 2 ) ]
                 for _ in range( n ) ]
      s.dut  = TorusNetworkCreditRTL( TorusPkt32, MeshPos,
                                      ncols=ncols, nrows=nrows,
                                      num_classes=2, credit_line=1 )
      for i in range( n ):
        for c in range( 2 ):
          s.recv[i][c]     //= s.dut.recv[i][c]
          s.dut.send[i][c] //= s.send[i][c]

  top = BypassWrapper()
  top.set_param( 'top.dut.channels*.construct', latency=1 )
  top = config_model_with_cmdline_opts( top, cmdline_opts, duts=[ 'dut' ] )
  top.apply( DefaultPassGroup() )
  top.sim_reset()
  dut = top

  try:
    n   = ncols * nrows
    dst = n - 1
    for i in range( n ):
      for c in range( 2 ):
        dut.recv[i][c].val @= 0
        dut.recv[i][c].msg @= TorusPkt32()
        # Stall Class 0 sink at (2, 2) completely; keep Class 1 open!
        dut.send[i][c].rdy @= 0 if ( i == dst and c == 0 ) else 1

    # Flood Class 0 from (0, 0) -> (2, 2) (crosses Y-dateline SOUTH,
    # turns Y->X, crosses X-dateline WEST) until Class 0 backs up.
    c0_sent = 0
    for cyc in range( 25 ):
      dut.recv[0][0].val @= 1 if c0_sent < 6 else 0
      dut.recv[0][0].msg @= TorusPkt32( 2, 2, c0_sent, 0x100 + c0_sent )
      top.sim_eval_combinational()
      if dut.recv[0][0].val and dut.recv[0][0].rdy:
        c0_sent += 1
      top.sim_tick()
    dut.recv[0][0].val @= 0

    # Now send 4 packets on Class 1 along the EXACT SAME 2D dateline path
    # (0, 0) -> (2, 2) while Class 0 remains completely stalled!
    c1_exp = [ TorusPkt32( 2, 2, 0x20 + k, 0x500 + k ) for k in range( 4 ) ]
    c1_tx  = 0
    c1_got = []
    for _ in range( 60 ):
      if c1_tx < len( c1_exp ):
        dut.recv[0][1].val @= 1
        dut.recv[0][1].msg @= c1_exp[c1_tx]
      else:
        dut.recv[0][1].val @= 0

      top.sim_eval_combinational()
      if dut.recv[0][1].val and dut.recv[0][1].rdy:
        c1_tx += 1
      if dut.send[dst][1].val and dut.send[dst][1].rdy:
        c1_got.append( dut.send[dst][1].msg.clone() )
      top.sim_tick()
      if len( c1_got ) == len( c1_exp ):
        break

    assert c1_got == c1_exp

    # Unblock Class 0 sink -> all injected Class 0 packets drain cleanly!
    dut.send[dst][0].rdy @= 1
    c0_got = []
    for _ in range( 60 ):
      top.sim_eval_combinational()
      if dut.send[dst][0].val and dut.send[dst][0].rdy:
        c0_got.append( dut.send[dst][0].msg.clone() )
      top.sim_tick()
      if len( c0_got ) == c0_sent:
        break
    assert len( c0_got ) == c0_sent
  finally:
    finalize_verilator( top )

#-------------------------------------------------------------------------
# Directed deadlock and contention stress tests
#-------------------------------------------------------------------------

stress_case_table = mk_test_case_table([
  (                     'msg_func          nc nr cls crd lat src_i snk_i' ),
  [ 'all2all_2x3_crd1',  mk_all2all_items, 2, 3, 2,  1,  1,  0,    2     ],
  [ 'all2all_3x2_crd1',  mk_all2all_items, 3, 2, 2,  1,  1,  1,    2     ],
  [ 'all2all_3x3_crd1',  mk_all2all_items, 3, 3, 2,  1,  1,  0,    2     ],
  [ 'hotspot_3x3_cls2',  mk_hotspot_items, 3, 3, 2,  1,  1,  0,    3     ],
  [ 'hotspot_2x4_lat2',  mk_hotspot_items, 2, 4, 1,  1,  2,  1,    3     ],
])

@pytest.mark.parametrize( **stress_case_table )
def test_torus_credit_stress( test_params, cmdline_opts ):
  nc, nr  = test_params.nc, test_params.nr
  cls     = test_params.cls
  MeshPos = mk_mesh_pos( nc, nr )
  items   = test_params.msg_func( nc, nr, cls )
  src_pkts, dst_pkts = arrange_class_pkts( nc, nr, cls, items )

  th = TestHarness( TorusPkt32, MeshPos, nc, nr, cls, test_params.crd,
                    src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=test_params.lat )
  th.set_param( 'top.src*.construct',  interval_delay=test_params.src_i )
  th.set_param( 'top.sink*.construct', interval_delay=test_params.snk_i )
  run_sim( th, cmdline_opts, max_cycles=3000 )

#-------------------------------------------------------------------------
# Hypothesis property-based random test
#-------------------------------------------------------------------------

@st.composite
def torus_credit_strategy( draw ):
  ncols, nrows, num_classes = draw( st.sampled_from([
    ( 2, 2, 1 ), ( 2, 2, 2 ),
    ( 2, 3, 1 ), ( 2, 3, 2 ),
    ( 3, 2, 1 ), ( 3, 2, 2 ),
    ( 3, 3, 1 ), ( 4, 2, 1 ), ( 2, 4, 1 ),
  ]) )
  credit_line = draw( st.integers( 1, 3 ) )
  chl_lat     = draw( st.integers( 0, 2 ) )
  src_intv    = draw( st.integers( 0, 3 ) )
  snk_intv    = draw( st.integers( 0, 3 ) )
  npkts       = draw( st.integers( 1, 20 ) )
  n           = ncols * nrows
  items       = []
  for k in range( npkts ):
    src_id = draw( st.integers( 0, n - 1 ) )
    dx     = draw( st.integers( 0, ncols - 1 ) )
    dy     = draw( st.integers( 0, nrows - 1 ) )
    c      = draw( st.integers( 0, num_classes - 1 ) )
    pld    = draw( st.integers( 0, 0xfffff ) )
    items.append(( src_id, c, TorusPkt32( dx, dy, k & 0x3f, pld ) ))
  return (
    ncols, nrows, num_classes, credit_line,
    chl_lat, src_intv, snk_intv, items,
  )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 25,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=torus_credit_strategy() )
def test_hypothesis_torus_credit( cfg, cmdline_opts ):
  (
    ncols, nrows, num_classes, credit_line,
    chl_lat, src_intv, snk_intv, items,
  ) = cfg
  MeshPos = mk_mesh_pos( ncols, nrows )
  src_pkts, dst_pkts = arrange_class_pkts( ncols, nrows, num_classes, items )
  th = TestHarness( TorusPkt32, MeshPos, ncols, nrows, num_classes,
                    credit_line, src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  th.set_param( 'top.src*.construct',  interval_delay=src_intv )
  th.set_param( 'top.sink*.construct', interval_delay=snk_intv )
  run_sim( th, cmdline_opts, max_cycles=2000 )
