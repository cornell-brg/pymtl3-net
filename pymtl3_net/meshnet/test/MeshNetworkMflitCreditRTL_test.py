"""
==========================================================================
MeshNetworkMflitCreditRTL_test.py
==========================================================================
Tests for multi-flit, multi-VC credit-based mesh network.

Author : Yanghui Ou
  Date : Dec 19, 2026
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

from pymtl3_net.ocnlib.packets import MflitPacket as Packet
from pymtl3_net.ocnlib.test.test_sinks import MflitPacketSinkRTL as TestSink
from pymtl3_net.ocnlib.test.test_srcs import MflitPacketSourceRTL as TestSource
from pymtl3_net.ocnlib.utils import run_sim

from ..MeshNetworkMflitCreditRTL import MeshNetworkMflitCreditRTL

#-------------------------------------------------------------------------
# TestHeader / TestPosition
#-------------------------------------------------------------------------

@bitstruct
class TestHeader:
  opaque : Bits8
  src_x  : Bits4
  src_y  : Bits4
  dst_x  : Bits4
  dst_y  : Bits4
  plen   : Bits8

@bitstruct
class TestPosition:
  pos_x : Bits4
  pos_y : Bits4

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, Header, Position, ncols, nrows, vc, credit_line,
                 src_pkts, sink_pkts ):
    nterminals = ncols * nrows

    s.src  = [ [ TestSource( Header, src_pkts[i][v] )
                 for v in range( vc ) ]
               for i in range( nterminals ) ]
    s.dut  = MeshNetworkMflitCreditRTL( Header, Position, ncols, nrows,
                                        vc=vc, credit_line=credit_line )
    s.sink = [ [ TestSink( Header, sink_pkts[i][v] )
                 for v in range( vc ) ]
               for i in range( nterminals ) ]

    for i in range( nterminals ):
      for v in range( vc ):
        s.src[i][v].send //= s.dut.recv[i][v]
        s.dut.send[i][v] //= s.sink[i][v].recv

  def done( s ):
    src_done  = all( m.done() for row in s.src  for m in row )
    sink_done = all( m.done() for row in s.sink for m in row )
    return src_done and sink_done

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Helpers
#-------------------------------------------------------------------------

def mk_pkt( src_x, src_y, dst_x, dst_y, payload=(), opaque=0 ):
  plen        = len( payload )
  header      = TestHeader( opaque, src_x, src_y, dst_x, dst_y, plen )
  header_bits = header.to_bits()
  flits       = [ header_bits ] + list( payload )
  return Packet( TestHeader, flits )

def arrange_vc_pkts( Header, ncols, nrows, vc, vc_pkt_lst ):
  nterminals = ncols * nrows
  src_pkts   = [ [ [] for _ in range( vc ) ] for _ in range( nterminals ) ]
  sink_pkts  = [ [ [] for _ in range( vc ) ] for _ in range( nterminals ) ]

  for v, pkt in vc_pkt_lst:
    header = Header.from_bits( pkt.flits[0] )
    src_id = header.src_x.uint() + header.src_y.uint() * ncols
    dst_id = header.dst_x.uint() + header.dst_y.uint() * ncols
    src_pkts [ src_id ][ v ].append( pkt )
    sink_pkts[ dst_id ][ v ].append( pkt )

  return src_pkts, sink_pkts

#-------------------------------------------------------------------------
# Traffic generators
#-------------------------------------------------------------------------

def neighbor_vc_pkts( ncols, nrows, vc ):
  pkts       = []
  nterminals = ncols * nrows
  for i in range( nterminals ):
    src_x = i %  ncols
    src_y = i // ncols
    dst_x = ( i + 1 ) % ncols
    dst_y = ( ( i + 1 ) % nterminals ) // ncols
    for v in range( vc ):
      plen = ( i + v ) % 5
      pl   = [ 0x10000000 + v * 4096 + i * 16 + j for j in range( plen ) ]
      pkts.append( ( v, mk_pkt( src_x, src_y, dst_x, dst_y, pl, opaque=v ) ) )
  return pkts

def hotspot_vc_pkts( ncols, nrows, vc ):
  pkts       = []
  nterminals = ncols * nrows
  dst_x      = ncols - 1
  dst_y      = nrows - 1
  for i in range( nterminals ):
    src_x = i %  ncols
    src_y = i // ncols
    for v in range( vc ):
      pl0 = [ 0x20000000 + v * 4096 + i * 16 + j
              for j in range( ( i + v ) % 3 ) ]
      pl1 = [ 0x30000000 + v * 4096 + i * 16 + j
              for j in range( ( i % 3 ) + 2 ) ]
      pkts.append( ( v, mk_pkt( src_x, src_y, dst_x, dst_y, pl0, opaque=i ) ) )
      pkts.append( ( v, mk_pkt( src_x, src_y, dst_x, dst_y, pl1, opaque=i ) ) )
  return pkts

def all_to_all_vc_pkts( ncols, nrows, vc ):
  pkts       = []
  nterminals = ncols * nrows
  for s_id in range( nterminals ):
    for d_id in range( nterminals ):
      src_x = s_id %  ncols
      src_y = s_id // ncols
      dst_x = d_id %  ncols
      dst_y = d_id // ncols
      for v in range( vc ):
        plen = ( s_id + d_id + v ) % 4
        pl   = [ 0x40000000 + v * 4096 + s_id * 256 + d_id * 16 + j
                 for j in range( plen ) ]
        pkts.append(
          ( v, mk_pkt( src_x, src_y, dst_x, dst_y, pl, opaque=s_id ) )
        )
  return pkts

def mixed_zlong_vc_pkts( ncols, nrows, vc ):
  pkts       = []
  nterminals = ncols * nrows
  dst_x      = ncols - 1
  dst_y      = nrows - 1
  lens       = [ 0, 4, 0, 2 ]
  for i in range( nterminals ):
    src_x = i %  ncols
    src_y = i // ncols
    for v in range( vc ):
      for k, plen in enumerate( lens ):
        pl = [ 0x50000000 + v * 4096 + i * 256 + k * 16 + j
               for j in range( plen ) ]
        pkts.append(
          ( v, mk_pkt( src_x, src_y, dst_x, dst_y, pl, opaque=k ) )
        )
  return pkts

#-------------------------------------------------------------------------
# Sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  net = MeshNetworkMflitCreditRTL( TestHeader, TestPosition,
                                   ncols=2, nrows=2, vc=2, credit_line=2 )
  net.elaborate()
  net.apply( DefaultPassGroup() )
  net.sim_reset()
  net.sim_tick()

#-------------------------------------------------------------------------
# Topology, VC count, credit_line, and channel latency matrix
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'ncols, nrows, vc, credit_line, chl_lat', [
  ( 2, 2, 1, 2, 0 ),
  ( 2, 2, 1, 2, 1 ),
  ( 2, 2, 2, 2, 0 ),
  ( 2, 2, 2, 2, 1 ),
  ( 2, 2, 2, 2, 2 ),
  ( 2, 2, 4, 4, 1 ),
  ( 3, 2, 2, 2, 1 ),
  ( 1, 3, 2, 2, 1 ),
  ( 3, 1, 2, 2, 1 ),
  ( 1, 1, 2, 2, 0 ),
  ( 3, 3, 2, 2, 1 ),
  ( 4, 4, 2, 2, 1 ),
])
def test_mflit_vc_mesh( ncols, nrows, vc, credit_line, chl_lat,
                        cmdline_opts ):
  # 4x4 multi-flit credit Verilation generates a 76 MB single-TU C++ file
  # that exhausts GitHub Actions runner RAM under g++; 3x3 covers full
  # interior-router Verilator simulation on CI while 4x4 runs in Python.
  if ( ncols * nrows >= 16 and 'CI' in os.environ and
       cmdline_opts['test_verilog'] ):
    pytest.skip( '4x4 mflit credit Verilation exceeds CI runner RAM' )

  pkts = neighbor_vc_pkts( ncols, nrows, vc )
  if ncols == 1 and nrows == 1:
    pkts = [
      ( v, mk_pkt( 0, 0, 0, 0, [ 0xdead0000 + v, 0xcafe0000 + v ] ) )
      for v in range( vc )
    ]
  src_pkts, dst_pkts = arrange_vc_pkts( TestHeader, ncols, nrows, vc, pkts )

  th = TestHarness( TestHeader, TestPosition, ncols, nrows,
                    vc, credit_line, src_pkts, dst_pkts )
  if ncols * nrows > 1:
    th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# Exact per-hop ChannelCreditRTL latency cycle-count check
#-------------------------------------------------------------------------

def test_channel_latency_cycles( cmdline_opts ):
  # Use credit_line=6 (>= 2*max_lat + 2) so credit round-trip latency
  # does not add bubbles to the 3-flit packet and the cycle delta
  # isolates forward ChannelCreditRTL pipeline latency per hop.
  ncols, nrows = 3, 2
  hops         = ( ncols - 1 ) + ( nrows - 1 )
  pkts         = [
    ( 0, mk_pkt( 0, 0, ncols - 1, nrows - 1, [ 0xdeadbeef, 0xcafebabe ] ) ),
  ]
  src_pkts, dst_pkts = arrange_vc_pkts( TestHeader, ncols, nrows, 2, pkts )

  cycles = {}
  for chl_lat in ( 0, 1, 2 ):
    th = TestHarness( TestHeader, TestPosition, ncols, nrows,
                      2, 6, src_pkts, dst_pkts )
    th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
    run_sim( th, cmdline_opts, max_cycles=100 )
    cycles[ chl_lat ] = th.sim_cycle_count()

  assert cycles[1] - cycles[0] == hops
  assert cycles[2] - cycles[0] == 2 * hops

#-------------------------------------------------------------------------
# Mid-packet cross-VC bypass (zero HoL blocking / protocol-deadlock free)
#-------------------------------------------------------------------------

def test_mid_packet_vc_bypass( cmdline_opts ):
  # Terminal (0,0) sends an 8-flit packet on VC 0 and a 4-flit packet on
  # VC 1 to (1,1) along the exact same physical path (0,0)->(1,0)->(1,1).
  # VC 0's sink at (1,1) is stalled for 40 cycles so VC 0 freezes
  # mid-packet across the mesh; VC 1 must completely bypass it and finish
  # before cycle 25, after which VC 0 drains intact.
  ncols, nrows, vc, credit_line = 2, 2, 2, 2
  vc0_pkt = mk_pkt( 0, 0, 1, 1, [ 0xa0000000 + j for j in range( 7 ) ],
                    opaque=0 )
  vc1_pkt = mk_pkt( 0, 0, 1, 1, [ 0xb0000000 + j for j in range( 3 ) ],
                    opaque=1 )
  src_pkts, dst_pkts = arrange_vc_pkts(
    TestHeader, ncols, nrows, vc, [ ( 0, vc0_pkt ), ( 1, vc1_pkt ) ]
  )

  th = TestHarness( TestHeader, TestPosition, ncols, nrows,
                    vc, credit_line, src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  th.set_param( 'top.sink[3][0].construct', initial_delay=40 )
  th = config_model_with_cmdline_opts( th, cmdline_opts, duts=[ 'dut' ] )
  try:
    th.apply( DefaultPassGroup() )
    th.sim_reset()

    vc1_done_cycle = None
    while not th.done() and th.sim_cycle_count() < 150:
      th.sim_tick()
      if vc1_done_cycle is None and th.sink[3][1].done():
        vc1_done_cycle = th.sim_cycle_count()

    assert th.done()
    assert vc1_done_cycle is not None
    assert vc1_done_cycle < 25
    assert th.sim_cycle_count() > 45
  finally:
    finalize_verilator( th )

#-------------------------------------------------------------------------
# Directed multi-VC contention, bubble, and backpressure stress tests
#-------------------------------------------------------------------------

stress_case_table = mk_test_case_table([
  (                    'msg_func             ncols nrows vc lat src_f snk_f' ),
  [ 'hotspot_vc2_lat0', hotspot_vc_pkts,     2,    2,    2, 0,  0,    3     ],
  [ 'hotspot_vc2_lat1', hotspot_vc_pkts,     2,    2,    2, 1,  0,    3     ],
  [ 'hotspot_vc2_lat2', hotspot_vc_pkts,     2,    2,    2, 2,  0,    2     ],
  [ 'hotspot_bubbles',  hotspot_vc_pkts,     2,    2,    2, 1,  2,    2     ],
  [ 'all2all_2x2_vc2',  all_to_all_vc_pkts,  2,    2,    2, 1,  1,    2     ],
  [ 'mixed_zlong_vc4',  mixed_zlong_vc_pkts, 2,    2,    4, 1,  1,    2     ],
])

@pytest.mark.parametrize( **stress_case_table )
def test_mflit_vc_stress( test_params, cmdline_opts ):
  ncols = test_params.ncols
  nrows = test_params.nrows
  vc    = test_params.vc
  pkts  = test_params.msg_func( ncols, nrows, vc )
  src_pkts, dst_pkts = arrange_vc_pkts( TestHeader, ncols, nrows, vc, pkts )

  th = TestHarness( TestHeader, TestPosition, ncols, nrows,
                    vc, 2, src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=test_params.lat )
  th.set_param( 'top.src*.construct',  flit_interval_delay=test_params.src_f )
  th.set_param( 'top.sink*.construct', flit_interval_delay=test_params.snk_f )
  run_sim( th, cmdline_opts, max_cycles=3000 )

#-------------------------------------------------------------------------
# Hypothesis PBRT
#-------------------------------------------------------------------------

hex_words = [ 0x8badf00d, 0xdeadbeef, 0xfaceb00c, 0xdeadc0de ]

@st.composite
def vc_pkt_strat( draw, ncols, nrows, vc, max_plen=8 ):
  v       = draw( st.integers( 0, vc - 1 ) )
  payload = draw(
    st.lists( st.sampled_from( hex_words ), min_size=0, max_size=max_plen )
  )
  src_x = draw( st.integers( 0, ncols - 1 ) )
  src_y = draw( st.integers( 0, nrows - 1 ) )
  dst_x = draw( st.integers( 0, ncols - 1 ) )
  dst_y = draw( st.integers( 0, nrows - 1 ) )
  return ( v, mk_pkt( src_x, src_y, dst_x, dst_y, payload, opaque=v ) )

@hypothesis.settings(
  deadline=None,
  max_examples=30 if 'CI' not in os.environ else 5,
  suppress_health_check=[ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given(
  ncols       = st.integers( 1, 3 ),
  nrows       = st.integers( 1, 3 ),
  vc          = st.integers( 1, 3 ),
  chl_lat     = st.integers( 0, 2 ),
  src_fdelay  = st.integers( 0, 2 ),
  sink_fdelay = st.integers( 0, 3 ),
  pkts        = st.data(),
)
def test_pyh2( ncols, nrows, vc, chl_lat, src_fdelay, sink_fdelay,
               pkts, cmdline_opts ):
  vc_pkts = pkts.draw(
    st.lists( vc_pkt_strat( ncols, nrows, vc ), min_size=1, max_size=30 )
  )
  src_pkts, dst_pkts = arrange_vc_pkts( TestHeader, ncols, nrows, vc, vc_pkts )
  th = TestHarness( TestHeader, TestPosition, ncols, nrows,
                    vc, 2, src_pkts, dst_pkts )
  if ncols * nrows > 1:
    th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  th.set_param( 'top.src*.construct',  flit_interval_delay=src_fdelay  )
  th.set_param( 'top.sink*.construct', flit_interval_delay=sink_fdelay )
  run_sim( th, cmdline_opts, max_cycles=5000 )
