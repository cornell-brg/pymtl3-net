"""
==========================================================================
MeshNetworkCreditRTL_test.py
==========================================================================
Directed, bypass, deadlock, stress, and Hypothesis property-based tests
for single-flit, multi-VC credit-based MeshNetworkCreditRTL.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
import os

import hypothesis
from hypothesis import strategies as st
import pytest
from pymtl3 import *
from pymtl3.stdlib.stream.queues import NormalQueueRTL
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSource
from pymtl3.stdlib.test_utils import (
  config_model_with_cmdline_opts,
  mk_test_case_table,
)
from pymtl3.stdlib.test_utils.test_helpers import finalize_verilator

from pymtl3_net.meshnet.DORYMeshRouteUnitRTL import DORYMeshRouteUnitRTL
from pymtl3_net.meshnet.MeshNetworkCreditRTL import MeshNetworkCreditRTL
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL as TestNetSink
from pymtl3_net.ocnlib.utils import run_sim

#-------------------------------------------------------------------------
# Test packet types (no vc_id or plen fields!)
#-------------------------------------------------------------------------

@bitstruct
class CreditPkt32:
  dst_x   : Bits4
  dst_y   : Bits4
  opaque  : Bits8
  payload : Bits16

@bitstruct
class WideCreditPkt96:
  dst_x   : Bits4
  dst_y   : Bits4
  cmd     : Bits8
  opaque  : Bits16
  payload : Bits64

@bitstruct
class MeshPos4:
  pos_x : Bits4
  pos_y : Bits4

#-------------------------------------------------------------------------
# Helpers
#-------------------------------------------------------------------------

def arrange_vc_pkts( ncols, nrows, vc, items ):
  nterminals = ncols * nrows
  src_pkts   = [ [ [] for _ in range( vc ) ] for _ in range( nterminals ) ]
  dst_pkts   = [ [ [] for _ in range( vc ) ] for _ in range( nterminals ) ]
  for src_id, v, pkt in items:
    dst_id = int( pkt.dst_y ) * ncols + int( pkt.dst_x )
    src_pkts[ src_id ][ v ].append( pkt )
    dst_pkts[ dst_id ][ v ].append( pkt )
  return src_pkts, dst_pkts

def mk_ring_shift_items( ncols, nrows, vc, n_per_vc=3, PktT=CreditPkt32 ):
  nterminals = ncols * nrows
  items      = []
  for t in range( nterminals ):
    for v in range( vc ):
      for k in range( n_per_vc ):
        dst = ( t + v + k + 1 ) % nterminals
        dx, dy = dst % ncols, dst // ncols
        if PktT is WideCreditPkt96:
          pkt = WideCreditPkt96(
            dx, dy, v, ( t << 4 ) | k,
            0xdeadbeef_00000000 | ( t << 16 ) | ( v << 8 ) | k,
          )
        else:
          pkt = CreditPkt32(
            dx, dy, ( t << 4 ) | k, ( t << 12 ) | ( v << 8 ) | k,
          )
        items.append( ( t, v, pkt ) )
  return items

def mk_hotspot_items( ncols, nrows, vc ):
  nterminals = ncols * nrows
  dst        = nterminals - 1
  dx, dy     = dst % ncols, dst // ncols
  items      = []
  for t in range( nterminals ):
    for v in range( vc ):
      for k in range( 4 ):
        pkt = CreditPkt32(
          dx, dy, ( t << 4 ) | ( v << 2 ) | k,
          ( t << 12 ) | ( v << 8 ) | k,
        )
        items.append( ( t, v, pkt ) )
  return items

def mk_all2all_items( ncols, nrows, vc ):
  nterminals = ncols * nrows
  items      = []
  for s_id in range( nterminals ):
    for d_id in range( nterminals ):
      dx, dy = d_id % ncols, d_id // ncols
      for v in range( vc ):
        pkt = CreditPkt32(
          dx, dy, ( s_id << 4 ) | d_id, ( s_id << 12 ) | ( d_id << 8 ) | v,
        )
        items.append( ( s_id, v, pkt ) )
  return items

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, PktT, PosT, ncols, nrows, vc, credit_line,
                 src_pkts, dst_pkts ):
    s.nterminals = ncols * nrows
    s.vc         = vc

    s.src  = [
      [ TestSource( PktT, src_pkts[i][v] ) for v in range( vc ) ]
      for i in range( s.nterminals )
    ]
    s.dut  = MeshNetworkCreditRTL(
      PktT, PosT, ncols=ncols, nrows=nrows,
      vc=vc, credit_line=credit_line,
    )
    s.sink = [
      [ TestNetSink( PktT, dst_pkts[i][v] ) for v in range( vc ) ]
      for i in range( s.nterminals )
    ]

    for i in range( s.nterminals ):
      for v in range( vc ):
        s.src[i][v].send //= s.dut.recv[i][v]
        s.dut.send[i][v] //= s.sink[i][v].recv

  def done( s ):
    for i in range( s.nterminals ):
      for v in range( s.vc ):
        if not s.src[i][v].done() or not s.sink[i][v].done():
          return False
    return True

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  dut = MeshNetworkCreditRTL( CreditPkt32, MeshPos4, 2, 2, vc=3 )
  dut.elaborate()
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()
  dut.sim_tick()
  dut.sim_tick()

#-------------------------------------------------------------------------
# Topology, VC count, credit_line, and ChannelCreditRTL latency matrix
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'ncols, nrows, vc, credit_line, chl_lat',
  [
    ( 2, 2, 1, 2, 0 ),
    ( 2, 2, 1, 2, 1 ),
    ( 2, 2, 2, 1, 0 ),
    ( 2, 2, 2, 2, 0 ),
    ( 2, 2, 2, 2, 1 ),
    ( 2, 2, 2, 2, 2 ),
    ( 2, 2, 3, 2, 1 ),
    ( 2, 2, 4, 4, 1 ),
    ( 3, 2, 2, 2, 1 ),
    ( 1, 3, 2, 2, 1 ),
    ( 3, 1, 2, 2, 1 ),
    ( 1, 1, 2, 2, 0 ),
    ( 4, 4, 2, 2, 1 ),
  ],
)
def test_credit_vc_mesh( ncols, nrows, vc, credit_line, chl_lat,
                         cmdline_opts ):
  items = mk_ring_shift_items( ncols, nrows, vc, n_per_vc=2 )
  src_pkts, dst_pkts = arrange_vc_pkts( ncols, nrows, vc, items )
  th = TestHarness( CreditPkt32, MeshPos4, ncols, nrows,
                    vc, credit_line, src_pkts, dst_pkts )
  if ncols * nrows > 1:
    th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# YX routing override via set_param
#-------------------------------------------------------------------------

def test_dory_routing( cmdline_opts ):
  ncols, nrows, vc = 3, 2, 3
  items = mk_all2all_items( ncols, nrows, vc )
  src_pkts, dst_pkts = arrange_vc_pkts( ncols, nrows, vc, items )
  th = TestHarness( CreditPkt32, MeshPos4, ncols, nrows, vc, 2,
                    src_pkts, dst_pkts )
  th.set_param( 'top.dut.routers*.construct',
                RouteUnitType=DORYMeshRouteUnitRTL )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# Wide BitStruct packet (96-bit, no vc_id / no plen) on 3-VC credit mesh
#-------------------------------------------------------------------------

def test_wide_bitstruct_3vc( cmdline_opts ):
  ncols, nrows, vc = 2, 2, 3
  items = mk_ring_shift_items( ncols, nrows, vc, n_per_vc=3,
                               PktT=WideCreditPkt96 )
  src_pkts, dst_pkts = arrange_vc_pkts( ncols, nrows, vc, items )
  th = TestHarness( WideCreditPkt96, MeshPos4, ncols, nrows, vc, 2,
                    src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# Exact per-hop ChannelCreditRTL latency cycle-count check
#-------------------------------------------------------------------------

def test_channel_latency_cycles( cmdline_opts ):
  # credit_line=6 (>= 2*max_lat + 2) avoids credit-RTT bubbles so the
  # cycle delta isolates forward ChannelCreditRTL pipeline latency.
  ncols, nrows = 3, 2
  hops         = ( ncols - 1 ) + ( nrows - 1 )
  items        = [
    ( 0, 0, CreditPkt32( ncols - 1, nrows - 1, 1, 0xbeef ) ),
    ( 0, 0, CreditPkt32( ncols - 1, nrows - 1, 2, 0xcafe ) ),
    ( 0, 0, CreditPkt32( ncols - 1, nrows - 1, 3, 0xface ) ),
  ]
  src_pkts, dst_pkts = arrange_vc_pkts( ncols, nrows, 2, items )

  cycles = {}
  for chl_lat in ( 0, 1, 2 ):
    th = TestHarness( CreditPkt32, MeshPos4, ncols, nrows, 2, 6,
                      src_pkts, dst_pkts )
    th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
    run_sim( th, cmdline_opts, max_cycles=100 )
    cycles[ chl_lat ] = th.sim_cycle_count()

  assert cycles[1] - cycles[0] == hops
  assert cycles[2] - cycles[0] == 2 * hops

#-------------------------------------------------------------------------
# Cross-VC bypass under complete VC 0 saturation (zero HoL blocking)
#-------------------------------------------------------------------------

def test_vc_bypass( cmdline_opts ):
  # Terminal (0,0) floods 10 packets on VC 0 plus 4 packets on VC 1 and
  # VC 2 along the same path (0,0)->(1,0)->(1,1). VC 0's sink at (1,1) is
  # stalled for 40 cycles so VC 0 fills all buffers and freezes across
  # the mesh; VC 1 and VC 2 must bypass it and complete before cycle 25.
  ncols, nrows, vc, credit_line = 2, 2, 3, 2
  items = (
    [ ( 0, 0, CreditPkt32( 1, 1, k, 0xa000 + k ) ) for k in range( 10 ) ] +
    [ ( 0, 1, CreditPkt32( 1, 1, k, 0xb000 + k ) ) for k in range( 4 ) ] +
    [ ( 0, 2, CreditPkt32( 1, 1, k, 0xc000 + k ) ) for k in range( 4 ) ]
  )
  src_pkts, dst_pkts = arrange_vc_pkts( ncols, nrows, vc, items )

  th = TestHarness( CreditPkt32, MeshPos4, ncols, nrows,
                    vc, credit_line, src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  th.set_param( 'top.sink[3][0].construct', initial_delay=40 )
  th = config_model_with_cmdline_opts( th, cmdline_opts, duts=[ 'dut' ] )
  try:
    th.apply( DefaultPassGroup() )
    th.sim_reset()

    vc1_done = None
    vc2_done = None
    while not th.done() and th.sim_cycle_count() < 150:
      th.sim_tick()
      if vc1_done is None and th.sink[3][1].done():
        vc1_done = th.sim_cycle_count()
      if vc2_done is None and th.sink[3][2].done():
        vc2_done = th.sim_cycle_count()

    assert th.done()
    assert vc1_done is not None and vc1_done < 25
    assert vc2_done is not None and vc2_done < 25
    assert th.sim_cycle_count() > 45
  finally:
    finalize_verilator( th )

#-------------------------------------------------------------------------
# Protocol-deadlock freedom: saturated all-to-all Req (VC 0) / Resp (VC 1)
#-------------------------------------------------------------------------
# Each terminal continuously injects requests on VC 0 while echoing every
# received VC 0 request back to its sender on VC 1 (backpressuring VC 0
# whenever VC 1 injection is not ready). With credit_line=1, a single-VC
# mesh deadlocks; the 2-VC credit mesh drains cleanly.

class ReqRespLoopHarness( Component ):

  def construct( s, ncols, nrows, req_pkts, resp_pkts ):
    s.nterminals = ncols * nrows

    s.src    = [ TestSource ( CreditPkt32, req_pkts[i]  )
                 for i in range( s.nterminals ) ]
    s.sink   = [ TestNetSink( CreditPkt32, resp_pkts[i] )
                 for i in range( s.nterminals ) ]
    s.resp_q = [ NormalQueueRTL( CreditPkt32, num_entries=1 )
                 for _ in range( s.nterminals ) ]
    s.dut    = MeshNetworkCreditRTL(
      CreditPkt32, MeshPos4, ncols=ncols, nrows=nrows,
      vc=2, credit_line=1,
    )

    for i in range( s.nterminals ):
      # Inject requests on VC 0; sink responses on VC 1
      s.src[i].send    //= s.dut.recv[i][0]
      s.dut.send[i][1] //= s.sink[i].recv

      # Loop VC 0 received request back to sender on VC 1 via 1-entry
      # responder queue (opaque holds src_y[7:4] | src_x[3:0]).
      s.dut.send[i][0]     //= s.resp_q[i].recv
      s.resp_q[i].send.val //= s.dut.recv[i][1].val
      s.resp_q[i].send.rdy //= s.dut.recv[i][1].rdy

    @update
    def up_echo_resp():
      for i in range( s.nterminals ):
        s.dut.recv[i][1].msg.dst_x   @= s.resp_q[i].send.msg.opaque[ 0:4 ]
        s.dut.recv[i][1].msg.dst_y   @= s.resp_q[i].send.msg.opaque[ 4:8 ]
        s.dut.recv[i][1].msg.opaque  @= s.resp_q[i].send.msg.opaque
        s.dut.recv[i][1].msg.payload @= s.resp_q[i].send.msg.payload

  def done( s ):
    return all(
      s.src[i].done() and s.sink[i].done() for i in range( s.nterminals )
    )

  def line_trace( s ):
    return s.dut.line_trace()

def test_protocol_deadlock_free_req_resp( cmdline_opts ):
  ncols, nrows = 2, 2
  nterminals   = ncols * nrows
  req_pkts     = [ [] for _ in range( nterminals ) ]
  resp_pkts    = [ [] for _ in range( nterminals ) ]

  for t in range( nterminals ):
    sx, sy = t % ncols, t // ncols
    src_opq = ( sy << 4 ) | sx
    for r in range( 8 ):
      dst    = ( t + r + 1 ) % nterminals
      dx, dy = dst % ncols, dst // ncols
      pld    = ( t << 12 ) | r
      req_pkts[t].append ( CreditPkt32( dx, dy, src_opq, pld ) )
      resp_pkts[t].append( CreditPkt32( sx, sy, src_opq, pld ) )

  th = ReqRespLoopHarness( ncols, nrows, req_pkts, resp_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  th.set_param( 'top.sink*.construct', interval_delay=2 )
  run_sim( th, cmdline_opts, max_cycles=1000 )

#-------------------------------------------------------------------------
# Directed contention, bubble, and backpressure stress tests
#-------------------------------------------------------------------------

stress_case_table = mk_test_case_table([
  (                    'msg_func          ncols nrows vc lat src_i snk_i' ),
  [ 'hotspot_vc2_lat0', mk_hotspot_items, 2,    2,    2, 0,  0,    3     ],
  [ 'hotspot_vc2_lat1', mk_hotspot_items, 2,    2,    2, 1,  0,    3     ],
  [ 'hotspot_vc3_lat1', mk_hotspot_items, 2,    2,    3, 1,  1,    2     ],
  [ 'all2all_2x2_vc2',  mk_all2all_items, 2,    2,    2, 1,  1,    2     ],
  [ 'all2all_2x2_vc4',  mk_all2all_items, 2,    2,    4, 1,  0,    2     ],
  [ 'all2all_3x2_vc2',  mk_all2all_items, 3,    2,    2, 1,  1,    1     ],
])

@pytest.mark.parametrize( **stress_case_table )
def test_credit_vc_stress( test_params, cmdline_opts ):
  ncols = test_params.ncols
  nrows = test_params.nrows
  vc    = test_params.vc
  items = test_params.msg_func( ncols, nrows, vc )
  src_pkts, dst_pkts = arrange_vc_pkts( ncols, nrows, vc, items )

  th = TestHarness( CreditPkt32, MeshPos4, ncols, nrows, vc, 2,
                    src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=test_params.lat )
  th.set_param( 'top.src*.construct',  interval_delay=test_params.src_i )
  th.set_param( 'top.sink*.construct', interval_delay=test_params.snk_i )
  run_sim( th, cmdline_opts, max_cycles=2000 )

#-------------------------------------------------------------------------
# Hypothesis property-based random test
#-------------------------------------------------------------------------

@st.composite
def credit_mesh_strategy( draw ):
  ncols       = draw( st.integers( 1, 3 ) )
  nrows       = draw( st.integers( 1, 3 ) )
  vc          = draw( st.integers( 1, 3 ) )
  credit_line = draw( st.integers( 1, 4 ) )
  chl_lat     = draw( st.integers( 0, 2 ) )
  src_intv    = draw( st.integers( 0, 3 ) )
  snk_intv    = draw( st.integers( 0, 3 ) )
  nterminals  = ncols * nrows
  npkts       = draw( st.integers( 1, 16 ) )
  items       = []
  for k in range( npkts ):
    src_id = draw( st.integers( 0, nterminals - 1 ) )
    dst_id = draw( st.integers( 0, nterminals - 1 ) )
    v      = draw( st.integers( 0, vc - 1 ) )
    pld    = draw( st.integers( 0, 0xffff ) )
    items.append((
      src_id, v,
      CreditPkt32( dst_id % ncols, dst_id // ncols, k & 0xff, pld ),
    ))
  return ncols, nrows, vc, credit_line, chl_lat, src_intv, snk_intv, items

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 30,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=credit_mesh_strategy() )
def test_hypothesis_credit_mesh( cfg, cmdline_opts ):
  ncols, nrows, vc, credit_line, chl_lat, src_intv, snk_intv, items = cfg
  src_pkts, dst_pkts = arrange_vc_pkts( ncols, nrows, vc, items )
  th = TestHarness( CreditPkt32, MeshPos4, ncols, nrows,
                    vc, credit_line, src_pkts, dst_pkts )
  if ncols * nrows > 1:
    th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  th.set_param( 'top.src*.construct',  interval_delay=src_intv )
  th.set_param( 'top.sink*.construct', interval_delay=snk_intv )
  run_sim( th, cmdline_opts, max_cycles=1500 )
