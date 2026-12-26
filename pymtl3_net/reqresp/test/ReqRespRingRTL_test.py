"""
==========================================================================
ReqRespRingRTL_test.py
==========================================================================
End-to-end directed, colocated & disjoint placement, heterogeneous-latency
reordering, protocol/reorder deadlock-freedom, `set_param` channel/tag
override, asymmetric multi-flit, and Hypothesis tests for ReqRespRingRTL.

Author : Yanghui Ou
  Date : Dec 24, 2026
"""
import os

import hypothesis
from hypothesis import strategies as st
import pytest
from pymtl3 import *
from pymtl3.stdlib.stream import SinkRTL as TestSink
from pymtl3.stdlib.stream import SourceRTL as TestSource

from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL
from pymtl3_net.ocnlib.utils import run_sim

from ..dst_logic import DstLogicAddrSlice, DstLogicSingleResp
from ..ReqRespRingRTL import ReqRespRingRTL
from .ReqRespMeshRTL_test import (
  CaptureSink,
  CustomTagReq24,
  CustomTagResp24,
  DelayResponder,
  TestReq24,
  TestResp24,
  WideReq104,
  WideResp72,
  mk_req_resp,
  mk_resp_from_req,
)

#-------------------------------------------------------------------------
# RingTestHarness
#-------------------------------------------------------------------------

class RingTestHarness( Component ):

  def construct( s, ReqType, RespType, num_routers, req_msgs, exp_resps,
                 req_terminals=None, resp_terminals=None,
                 max_req_in_flight=2, in_order=False,
                 DstLogicT=DstLogicSingleResp,
                 phit_nbits=None, credit_line=2,
                 resp_latencies=None, src_interval=0, sink_interval=0,
                 tag_field='opaque', capture_order=False ):
    num_requesters = (
      num_routers if req_terminals is None else len( req_terminals )
    )
    num_responders = (
      num_routers if resp_terminals is None else len( resp_terminals )
    )
    if resp_latencies is None:
      resp_latencies = [ 1 ] * num_responders

    s.num_requesters = num_requesters
    s.capture_order  = capture_order

    s.dut = ReqRespRingRTL(
      ReqType, RespType,
      num_routers       = num_routers,
      req_terminals     = req_terminals,
      resp_terminals    = resp_terminals,
      max_req_in_flight = max_req_in_flight,
      in_order          = in_order,
      DstLogicT         = DstLogicT,
      phit_nbits        = phit_nbits,
      credit_line       = credit_line,
    )

    s.srcs = [
      TestSource( ReqType, req_msgs[i], interval_delay=src_interval )
      for i in range( num_requesters )
    ]

    if capture_order:
      s.sinks = [
        CaptureSink( RespType, len( exp_resps[i] ),
                     interval_delay=sink_interval )
        for i in range( num_requesters )
      ]
    elif in_order:
      s.sinks = [
        TestSink( RespType, exp_resps[i], interval_delay=sink_interval )
        for i in range( num_requesters )
      ]
    else:
      s.sinks = [
        NetSinkRTL( RespType, exp_resps[i], interval_delay=sink_interval,
                    cmp_fn=lambda a, b: a == b )
        for i in range( num_requesters )
      ]

    resp_fn = mk_resp_from_req( ReqType, RespType, tag_field )
    s.resps = [
      DelayResponder( ReqType, RespType, resp_fn,
                      latency=resp_latencies[j], resp_id=j )
      for j in range( num_responders )
    ]

    for i in range( num_requesters ):
      s.srcs[i].send         //= s.dut.minion[i].req
      s.dut.minion[i].resp   //= s.sinks[i].recv
    for j in range( num_responders ):
      s.dut.master[j].req    //= s.resps[j].minion.req
      s.resps[j].minion.resp //= s.dut.master[j].resp

  def done( s ):
    return (
      all( m.done() for m in s.srcs  ) and
      all( m.done() for m in s.sinks )
    )

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  dut = ReqRespRingRTL( TestReq24, TestResp24, num_routers=4 )
  dut.elaborate()
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()
  dut.sim_tick()

#-------------------------------------------------------------------------
# Directed single-flit & multi-flit tests (colocated and disjoint)
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'num_routers, req_t, resp_t, in_order, phit_nbits',
  [
    # Colocated 4-node ring (single-flit & multi-flit, OOO & ROB)
    ( 4, None,          None,          False, None ),
    ( 4, None,          None,          True,  None ),
    ( 4, None,          None,          False, 16   ),
    ( 4, None,          None,          True,  16   ),
    # Minimal 2-node ring
    ( 2, None,          None,          True,  None ),
    ( 2, None,          None,          True,  16   ),
    # Odd 5-node ring (non-power-of-2)
    ( 5, None,          None,          True,  None ),
    # Disjoint placement on 6-node ring (3 reqs, 3 resps alternating)
    ( 6, ( 0, 2, 4 ),   ( 1, 3, 5 ),   False, None ),
    ( 6, ( 0, 2, 4 ),   ( 1, 3, 5 ),   True,  None ),
    ( 6, ( 0, 2, 4 ),   ( 1, 3, 5 ),   False, 16   ),
    ( 6, ( 0, 2, 4 ),   ( 1, 3, 5 ),   True,  16   ),
    # Asymmetric disjoint placement (3 requesters -> 1 responder)
    ( 4, ( 0, 1, 3 ),   ( 2, ),        True,  None ),
    ( 4, ( 0, 1, 3 ),   ( 2, ),        True,  16   ),
  ],
)
def test_reqresp_ring_directed( num_routers, req_t, resp_t, in_order,
                                phit_nbits, cmdline_opts ):
  nreq  = num_routers if req_t  is None else len( req_t  )
  nresp = num_routers if resp_t is None else len( resp_t )
  DstT  = DstLogicSingleResp if nresp == 1 else DstLogicAddrSlice

  req_msgs  = [ [] for _ in range( nreq ) ]
  exp_resps = [ [] for _ in range( nreq ) ]
  for i in range( nreq ):
    for k in range( 6 ):
      bank      = ( i + k ) % nresp
      tag       = ( i * 13 + k ) & 0xff
      req, resp = mk_req_resp( TestReq24, TestResp24, tag, bank, k )
      req_msgs[i].append ( req  )
      exp_resps[i].append( resp )

  th = RingTestHarness(
    TestReq24, TestResp24, num_routers, req_msgs, exp_resps,
    req_terminals=req_t, resp_terminals=resp_t,
    max_req_in_flight=4, in_order=in_order,
    DstLogicT=DstT, phit_nbits=phit_nbits, credit_line=2,
    src_interval=1, sink_interval=1,
  )
  th.set_param( 'top.dut.net.channels*.construct', latency=1 )
  run_sim( th, cmdline_opts, max_cycles=1500 )

#-------------------------------------------------------------------------
# Asymmetric wide Req (104b) / Resp (72b): single-flit & multi-flit
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'phit_nbits', [ None, 32 ] )
@pytest.mark.parametrize( 'in_order',   [ False, True ] )
def test_asymmetric_wide_ring( phit_nbits, in_order, cmdline_opts ):
  num_routers = 4
  req_t       = ( 0, 2 )
  resp_t      = ( 1, 3 )
  req_msgs    = [ [] for _ in range( 2 ) ]
  exp_resps   = [ [] for _ in range( 2 ) ]
  for i in range( 2 ):
    for k in range( 5 ):
      bank      = ( i + k ) % 2
      tag       = ( 0xa0 + i * 16 + k ) & 0xff
      req, resp = mk_req_resp( WideReq104, WideResp72, tag, bank, k )
      req_msgs[i].append ( req  )
      exp_resps[i].append( resp )

  th = RingTestHarness(
    WideReq104, WideResp72, num_routers, req_msgs, exp_resps,
    req_terminals=req_t, resp_terminals=resp_t,
    max_req_in_flight=4, in_order=in_order,
    DstLogicT=DstLogicAddrSlice, phit_nbits=phit_nbits, credit_line=2,
  )
  th.set_param( 'top.dut.net.channels*.construct', latency=1 )
  run_sim( th, cmdline_opts, max_cycles=1500 )

#-------------------------------------------------------------------------
# Heterogeneous-latency reordering: in_order=False (OOO) vs True (ROB)
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'phit_nbits', [ None, 16 ] )
@pytest.mark.parametrize( 'in_order',   [ False, True ] )
def test_heterogeneous_latency_ordering( phit_nbits, in_order,
                                         cmdline_opts ):
  # Requester at node 0 issues slow bank 0 (latency=12, node 1) then fast
  # bank 1 (latency=1, node 3 -> crosses dateline 0->3->0).
  req_msgs  = [ [] ]
  exp_resps = [ [] ]
  for k, ( bank, tag ) in enumerate([
    ( 0, 0x11 ), ( 1, 0x22 ), ( 0, 0x33 ), ( 1, 0x44 ),
  ]):
    req, resp = mk_req_resp( TestReq24, TestResp24, tag, bank, k )
    req_msgs[0].append ( req  )
    exp_resps[0].append( resp )

  th = RingTestHarness(
    TestReq24, TestResp24, 4, req_msgs, exp_resps,
    req_terminals=( 0, ), resp_terminals=( 1, 3 ),
    max_req_in_flight=4, in_order=in_order,
    DstLogicT=DstLogicAddrSlice, phit_nbits=phit_nbits, credit_line=2,
    resp_latencies=[ 12, 1 ], capture_order=True,
  )
  run_sim( th, cmdline_opts, max_cycles=500 )

  got = th.sinks[0].captured
  if in_order:
    assert got == exp_resps[0]
  else:
    assert sorted( got, key=lambda m: int( m.to_bits() ) ) == \
           sorted( exp_resps[0], key=lambda m: int( m.to_bits() ) )
    assert got != exp_resps[0]

#-------------------------------------------------------------------------
# Protocol & reorder deadlock-freedom under minimal buffering (credit=1)
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'phit_nbits', [ None, 16 ] )
def test_protocol_and_reorder_deadlock_free( phit_nbits, cmdline_opts ):
  num_routers = 4
  req_msgs    = [ [] for _ in range( num_routers ) ]
  exp_resps   = [ [] for _ in range( num_routers ) ]
  for i in range( num_routers ):
    for k in range( 8 ):
      bank      = ( i + k + 1 ) % num_routers
      tag       = 0x77  # Deliberately aliased tag across all in-flight reqs
      req, resp = mk_req_resp( TestReq24, TestResp24, tag, bank, k )
      req_msgs[i].append ( req  )
      exp_resps[i].append( resp )

  th = RingTestHarness(
    TestReq24, TestResp24, num_routers, req_msgs, exp_resps,
    max_req_in_flight=4, in_order=True,
    DstLogicT=DstLogicAddrSlice, phit_nbits=phit_nbits, credit_line=1,
    resp_latencies=[ 10, 1, 7, 2 ], sink_interval=4,
  )
  th.set_param( 'top.dut.net.channels*.construct', latency=1 )
  run_sim( th, cmdline_opts, max_cycles=3000 )

#-------------------------------------------------------------------------
# Custom tag_field via set_param
#-------------------------------------------------------------------------

def test_custom_tag_field_set_param( cmdline_opts ):
  num_routers = 4
  req_msgs    = [ [] for _ in range( 2 ) ]
  exp_resps   = [ [] for _ in range( 2 ) ]
  for i in range( 2 ):
    for k in range( 5 ):
      bank      = ( i + k ) % 2
      tag       = ( 0x50 + i * 8 + k ) & 0xff
      req, resp = mk_req_resp( CustomTagReq24, CustomTagResp24,
                               tag, bank, k )
      req_msgs[i].append ( req  )
      exp_resps[i].append( resp )

  th = RingTestHarness(
    CustomTagReq24, CustomTagResp24, num_routers, req_msgs, exp_resps,
    req_terminals=( 0, 2 ), resp_terminals=( 1, 3 ),
    max_req_in_flight=4, in_order=True,
    DstLogicT=DstLogicAddrSlice, phit_nbits=16, credit_line=2,
    tag_field='txn_id',
  )
  th.set_param( 'top.dut.req_adapters*.construct',  tag_field='txn_id' )
  th.set_param( 'top.dut.resp_adapters*.construct', tag_field='txn_id' )
  run_sim( th, cmdline_opts, max_cycles=1000 )

#-------------------------------------------------------------------------
# Hypothesis property-based random test
#-------------------------------------------------------------------------

@st.composite
def reqresp_ring_strategy( draw ):
  num_routers = draw( st.integers( 2, 5 ) )
  colocated   = draw( st.booleans() )
  if colocated:
    req_t  = None
    resp_t = None
    nreq   = num_routers
    nresp  = num_routers
  else:
    nreq   = draw( st.integers( 1, num_routers ) )
    nresp  = draw( st.integers( 1, num_routers ) )
    req_t  = tuple( draw( st.permutations( range( num_routers ) ) )[:nreq] )
    resp_t = tuple( draw( st.permutations( range( num_routers ) ) )[:nresp] )

  in_order    = draw( st.booleans() )
  phit_nbits  = draw( st.sampled_from( [ None, 16 ] ) )
  max_flight  = draw( st.sampled_from( [ 1, 2, 4 ] ) )
  chl_lat     = draw( st.integers( 0, 1 ) )
  src_intv    = draw( st.integers( 0, 2 ) )
  snk_intv    = draw( st.integers( 0, 2 ) )
  resp_lats   = [ draw( st.integers( 1, 5 ) ) for _ in range( nresp ) ]

  req_msgs  = [ [] for _ in range( nreq ) ]
  exp_resps = [ [] for _ in range( nreq ) ]
  for i in range( nreq ):
    cnt = draw( st.integers( 1, 6 ) )
    for k in range( cnt ):
      bank      = draw( st.integers( 0, nresp - 1 ) )
      tag       = draw( st.integers( 0, 0xff ) )
      req, resp = mk_req_resp( TestReq24, TestResp24, tag, bank, k )
      req_msgs[i].append ( req  )
      exp_resps[i].append( resp )

  return (
    num_routers, req_t, resp_t, in_order, phit_nbits, max_flight,
    chl_lat, src_intv, snk_intv, resp_lats, req_msgs, exp_resps,
  )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 4 if os.environ.get( 'CI' ) else 12,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=reqresp_ring_strategy() )
def test_hypothesis_reqresp_ring( cfg, cmdline_opts ):
  (
    num_routers, req_t, resp_t, in_order, phit_nbits, max_flight,
    chl_lat, src_intv, snk_intv, resp_lats, req_msgs, exp_resps,
  ) = cfg
  nresp = num_routers if resp_t is None else len( resp_t )
  DstT  = DstLogicSingleResp if nresp == 1 else DstLogicAddrSlice

  th = RingTestHarness(
    TestReq24, TestResp24, num_routers, req_msgs, exp_resps,
    req_terminals=req_t, resp_terminals=resp_t,
    max_req_in_flight=max_flight, in_order=in_order,
    DstLogicT=DstT, phit_nbits=phit_nbits, credit_line=2,
    resp_latencies=resp_lats,
    src_interval=src_intv, sink_interval=snk_intv,
  )
  if chl_lat > 0:
    th.set_param( 'top.dut.net.channels*.construct', latency=chl_lat )
  run_sim( th, cmdline_opts, max_cycles=2500 )
