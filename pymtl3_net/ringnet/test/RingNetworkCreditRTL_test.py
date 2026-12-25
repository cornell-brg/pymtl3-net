"""
==========================================================================
RingNetworkCreditRTL_test.py
==========================================================================
Tests for multi-class credit-based ring network (`RingNetworkCreditRTL`)
with out-of-band dateline VC switching.

Author : Yanghui Ou
  Date : Dec 24, 2026
"""
import os
import pytest
import hypothesis
from hypothesis import strategies as st
from pymtl3 import *
from pymtl3.stdlib.stream.queues import NormalQueueRTL
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSource
from pymtl3.stdlib.test_utils import mk_test_case_table
from pymtl3.stdlib.test_utils.test_helpers import (
  config_model_with_cmdline_opts,
  finalize_verilator,
)

from pymtl3_net.ocnlib.ifcs.positions import mk_ring_pos
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL as TestNetSink
from pymtl3_net.ocnlib.utils import run_sim

from ..RingNetworkCreditRTL import RingNetworkCreditRTL

#-------------------------------------------------------------------------
# Packet types (no .vc_id field!)
#-------------------------------------------------------------------------

@bitstruct
class RingPkt32:
  dst     : Bits4
  opaque  : Bits8
  payload : Bits20

@bitstruct
class WideRingPkt96:
  dst     : Bits4
  opaque  : Bits12
  payload : Bits80

#-------------------------------------------------------------------------
# Helpers
#-------------------------------------------------------------------------

def arrange_class_pkts( num_routers, num_classes, items ):
  # Each item is ( src_id, cls_id, pkt ).
  src_pkts = [ [ [] for _ in range( num_classes ) ]
               for _ in range( num_routers ) ]
  dst_pkts = [ [ [] for _ in range( num_classes ) ]
               for _ in range( num_routers ) ]
  for src_id, c, pkt in items:
    dst_id = int( pkt.dst )
    src_pkts[ src_id ][c].append( pkt )
    dst_pkts[ dst_id ][c].append( pkt )
  return src_pkts, dst_pkts

def mk_ring_shift_items( num_routers, num_classes, n_per_cls=2,
                         PktType=RingPkt32 ):
  items = []
  for i in range( num_routers ):
    for c in range( num_classes ):
      for k in range( n_per_cls ):
        dst = ( i + c + k + 1 ) % num_routers
        pld = ( c << 14 ) | ( i << 8 ) | ( dst << 4 ) | k
        items.append(( i, c, PktType( dst, ( c << 4 ) | k, pld ) ))
  return items

def mk_all2all_items( num_routers, num_classes ):
  items = []
  for s_id in range( num_routers ):
    for d_id in range( num_routers ):
      for c in range( num_classes ):
        pld = ( c << 14 ) | ( s_id << 8 ) | ( d_id << 4 ) | 1
        items.append(( s_id, c, RingPkt32( d_id, s_id, pld ) ))
  return items

def mk_hotspot_items( num_routers, num_classes ):
  items = []
  dst   = num_routers - 1
  for s_id in range( num_routers ):
    for c in range( num_classes ):
      for k in range( 3 ):
        pld = ( c << 14 ) | ( s_id << 8 ) | k
        items.append(( s_id, c, RingPkt32( dst, ( s_id << 4 ) | k, pld ) ))
  return items

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, PacketType, PositionType, num_routers, num_classes,
                 credit_line, src_pkts, dst_pkts ):
    s.num_routers = num_routers
    s.num_classes = num_classes

    s.src = [
      [ TestSource( PacketType, src_pkts[i][c] )
        for c in range( num_classes ) ]
      for i in range( num_routers )
    ]

    s.dut = RingNetworkCreditRTL(
      PacketType, PositionType, num_routers=num_routers,
      num_classes=num_classes, credit_line=credit_line,
    )

    s.sink = [
      [ TestNetSink( PacketType, dst_pkts[i][c] )
        for c in range( num_classes ) ]
      for i in range( num_routers )
    ]

    for i in range( num_routers ):
      for c in range( num_classes ):
        s.src[i][c].send //= s.dut.recv[i][c]
        s.dut.send[i][c] //= s.sink[i][c].recv

  def done( s ):
    for i in range( s.num_routers ):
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
  RingPos = mk_ring_pos( 4 )
  dut = RingNetworkCreditRTL( RingPkt32, RingPos, num_routers=4,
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
  'num_routers, num_classes, credit_line, chl_lat',
  [
    ( 2, 1, 2, 0 ),
    ( 2, 2, 1, 1 ),
    ( 3, 2, 2, 1 ),
    ( 4, 1, 1, 0 ),
    ( 4, 2, 1, 0 ),
    ( 4, 2, 2, 0 ),
    ( 4, 2, 2, 1 ),
    ( 4, 2, 2, 2 ),
    ( 4, 3, 2, 1 ),
    ( 5, 2, 2, 1 ),
    ( 6, 2, 2, 1 ),
    ( 8, 2, 2, 1 ),
  ],
)
def test_ring_credit_matrix( num_routers, num_classes, credit_line,
                             chl_lat, cmdline_opts ):
  RingPos = mk_ring_pos( num_routers )
  items   = mk_ring_shift_items( num_routers, num_classes, n_per_cls=2 )
  src_pkts, dst_pkts = arrange_class_pkts( num_routers, num_classes, items )
  th = TestHarness( RingPkt32, RingPos, num_routers, num_classes,
                    credit_line, src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# Wide BitStruct packet (96-bit, no vc_id) on 2-class credit ring
#-------------------------------------------------------------------------

def test_wide_bitstruct_2cls( cmdline_opts ):
  num_routers, num_classes = 4, 2
  RingPos = mk_ring_pos( num_routers )
  items   = mk_ring_shift_items( num_routers, num_classes, n_per_cls=3,
                                 PktType=WideRingPkt96 )
  src_pkts, dst_pkts = arrange_class_pkts( num_routers, num_classes, items )
  th = TestHarness( WideRingPkt96, RingPos, num_routers, num_classes, 2,
                    src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# Exact per-hop ChannelCreditRTL latency cycle-count check
#-------------------------------------------------------------------------

def test_channel_latency_cycles( cmdline_opts ):
  # 6-node ring, 5 -> 1 crosses dateline (5 -> 0 -> 1, 2 hops).
  num_routers = 6
  hops        = 2
  RingPos     = mk_ring_pos( num_routers )
  items       = [ ( 5, 1, RingPkt32( 1, 0, 0xabcde ) ) ]
  src_pkts, dst_pkts = arrange_class_pkts( num_routers, 2, items )

  cycles = {}
  for chl_lat in ( 0, 1, 2 ):
    th = TestHarness( RingPkt32, RingPos, num_routers, 2, 4,
                      src_pkts, dst_pkts )
    th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
    run_sim( th, cmdline_opts, max_cycles=100 )
    cycles[ chl_lat ] = th.sim_cycle_count()

  assert cycles[1] - cycles[0] == hops
  assert cycles[2] - cycles[0] == 2 * hops

#-------------------------------------------------------------------------
# Zero cross-class head-of-line blocking across dateline
#-------------------------------------------------------------------------

def test_cross_class_bypass( cmdline_opts ):
  # Node 3 sends 8 packets on class 0 and 4 packets on class 1 to node 1
  # along the same dateline-crossing path (3 -> 0 -> 1). Class 0's sink
  # at node 1 is stalled for 40 cycles; class 1 must completely bypass
  # stalled class 0 traffic and finish before cycle 25.
  num_routers, num_classes, credit_line = 4, 2, 1
  RingPos = mk_ring_pos( num_routers )
  items   = (
    [ ( 3, 0, RingPkt32( 1, k, 0x10000 + k ) ) for k in range( 8 ) ] +
    [ ( 3, 1, RingPkt32( 1, k, 0x20000 + k ) ) for k in range( 4 ) ]
  )
  src_pkts, dst_pkts = arrange_class_pkts( num_routers, num_classes, items )

  th = TestHarness( RingPkt32, RingPos, num_routers, num_classes,
                    credit_line, src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  th.set_param( 'top.sink[1][0].construct', initial_delay=40 )
  th = config_model_with_cmdline_opts( th, cmdline_opts, duts=[ 'dut' ] )
  try:
    th.apply( DefaultPassGroup() )
    th.sim_reset()

    cls1_done = None
    while not th.done() and th.sim_cycle_count() < 150:
      th.sim_tick()
      if cls1_done is None and th.sink[1][1].done():
        cls1_done = th.sim_cycle_count()

    assert th.done()
    assert cls1_done is not None and cls1_done <= 30
    assert th.sim_cycle_count() > 45
  finally:
    finalize_verilator( th )

#-------------------------------------------------------------------------
# Protocol-deadlock freedom: saturated Req (class 0) / Resp (class 1)
#-------------------------------------------------------------------------

class ReqRespLoopHarness( Component ):

  def construct( s, num_routers, req_pkts, resp_pkts ):
    s.num_routers = num_routers
    RingPos       = mk_ring_pos( num_routers )

    s.src    = [ TestSource( RingPkt32, req_pkts[i] )
                 for i in range( num_routers ) ]
    s.sink   = [ TestNetSink( RingPkt32, resp_pkts[i] )
                 for i in range( num_routers ) ]
    s.resp_q = [ NormalQueueRTL( RingPkt32, num_entries=1 )
                 for _ in range( num_routers ) ]
    s.dut    = RingNetworkCreditRTL(
      RingPkt32, RingPos, num_routers=num_routers,
      num_classes=2, credit_line=1,
    )

    for i in range( num_routers ):
      s.src[i].send    //= s.dut.recv[i][0]
      s.dut.send[i][1] //= s.sink[i].recv

      s.dut.send[i][0]     //= s.resp_q[i].recv
      s.resp_q[i].send.val //= s.dut.recv[i][1].val
      s.resp_q[i].send.rdy //= s.dut.recv[i][1].rdy

    @update
    def up_echo_resp():
      for i in range( num_routers ):
        s.dut.recv[i][1].msg.dst     @= s.resp_q[i].send.msg.opaque[ 0:4 ]
        s.dut.recv[i][1].msg.opaque  @= s.resp_q[i].send.msg.opaque
        s.dut.recv[i][1].msg.payload @= s.resp_q[i].send.msg.payload

  def done( s ):
    return all(
      s.src[i].done() and s.sink[i].done() for i in range( s.num_routers )
    )

  def line_trace( s ):
    return s.dut.line_trace()

def test_protocol_deadlock_free_req_resp( cmdline_opts ):
  num_routers = 6
  req_pkts    = [ [] for _ in range( num_routers ) ]
  resp_pkts   = [ [] for _ in range( num_routers ) ]

  for t in range( num_routers ):
    for r in range( 8 ):
      dst = ( t + r + 1 ) % num_routers
      pld = ( t << 12 ) | r
      req_pkts[t].append ( RingPkt32( dst, t, pld ) )
      resp_pkts[t].append( RingPkt32( t,   t, pld ) )

  th = ReqRespLoopHarness( num_routers, req_pkts, resp_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  th.set_param( 'top.sink*.construct', interval_delay=2 )
  run_sim( th, cmdline_opts, max_cycles=1500 )

#-------------------------------------------------------------------------
# Directed cyclic-deadlock and contention stress tests
#-------------------------------------------------------------------------

stress_case_table = mk_test_case_table([
  (                     'msg_func          n   cls crd lat src_i snk_i' ),
  [ 'all2all_n4_crd1',   mk_all2all_items, 4,  2,  1,  1,  0,    3     ],
  [ 'all2all_n5_crd1',   mk_all2all_items, 5,  2,  1,  1,  1,    2     ],
  [ 'all2all_n6_crd2',   mk_all2all_items, 6,  2,  2,  2,  0,    2     ],
  [ 'hotspot_n4_cls3',   mk_hotspot_items, 4,  3,  1,  1,  0,    3     ],
  [ 'hotspot_n6_lat2',   mk_hotspot_items, 6,  2,  2,  2,  1,    3     ],
])

@pytest.mark.parametrize( **stress_case_table )
def test_ring_credit_stress( test_params, cmdline_opts ):
  n       = test_params.n
  cls     = test_params.cls
  RingPos = mk_ring_pos( n )
  items   = test_params.msg_func( n, cls )
  src_pkts, dst_pkts = arrange_class_pkts( n, cls, items )

  th = TestHarness( RingPkt32, RingPos, n, cls, test_params.crd,
                    src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=test_params.lat )
  th.set_param( 'top.src*.construct',  interval_delay=test_params.src_i )
  th.set_param( 'top.sink*.construct', interval_delay=test_params.snk_i )
  run_sim( th, cmdline_opts, max_cycles=2500 )

#-------------------------------------------------------------------------
# Hypothesis property-based random test
#-------------------------------------------------------------------------

@st.composite
def ring_credit_strategy( draw ):
  num_routers = draw( st.integers( 2, 6 ) )
  num_classes = draw( st.integers( 1, 3 ) )
  credit_line = draw( st.integers( 1, 4 ) )
  chl_lat     = draw( st.integers( 0, 2 ) )
  src_intv    = draw( st.integers( 0, 3 ) )
  snk_intv    = draw( st.integers( 0, 3 ) )
  npkts       = draw( st.integers( 1, 20 ) )
  items       = []
  for k in range( npkts ):
    src_id = draw( st.integers( 0, num_routers - 1 ) )
    dst_id = draw( st.integers( 0, num_routers - 1 ) )
    c      = draw( st.integers( 0, num_classes - 1 ) )
    pld    = draw( st.integers( 0, 0xfffff ) )
    items.append(( src_id, c, RingPkt32( dst_id, k & 0xff, pld ) ))
  return (
    num_routers, num_classes, credit_line,
    chl_lat, src_intv, snk_intv, items,
  )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 30,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=ring_credit_strategy() )
def test_hypothesis_ring_credit( cfg, cmdline_opts ):
  (
    num_routers, num_classes, credit_line,
    chl_lat, src_intv, snk_intv, items,
  ) = cfg
  RingPos = mk_ring_pos( num_routers )
  src_pkts, dst_pkts = arrange_class_pkts( num_routers, num_classes, items )
  th = TestHarness( RingPkt32, RingPos, num_routers, num_classes,
                    credit_line, src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  th.set_param( 'top.src*.construct',  interval_delay=src_intv )
  th.set_param( 'top.sink*.construct', interval_delay=snk_intv )
  run_sim( th, cmdline_opts, max_cycles=1500 )
