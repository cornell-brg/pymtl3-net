"""
==========================================================================
ReqRespTorusRTL_test.py
==========================================================================
End-to-end directed, colocated & disjoint placement, heterogeneous-latency
reordering across 2D datelines, protocol/reorder deadlock-freedom,
`set_param` channel/tag override, asymmetric multi-flit, and Hypothesis
tests for ReqRespTorusRTL.

Author : Yanghui Ou
  Date : Dec 27, 2026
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
from ..ReqRespTorusRTL import ReqRespTorusRTL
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
# TorusTestHarness
#-------------------------------------------------------------------------

class TorusTestHarness( Component ):

  def construct( s, ReqType, RespType, ncols, nrows, req_msgs, exp_resps,
                 req_terminals=None, resp_terminals=None,
                 max_req_in_flight=2, in_order=False,
                 DstLogicT=DstLogicSingleResp,
                 phit_nbits=None, credit_line=2,
                 resp_latencies=None, src_interval=0, sink_interval=0,
                 tag_field='opaque', capture_order=False ):
    nterminals     = ncols * nrows
    num_requesters = (
      nterminals if req_terminals is None else len( req_terminals )
    )
    num_responders = (
      nterminals if resp_terminals is None else len( resp_terminals )
    )
    if resp_latencies is None:
      resp_latencies = [ 1 ] * num_responders

    s.num_requesters = num_requesters
    s.capture_order  = capture_order

    s.dut = ReqRespTorusRTL(
      ReqType, RespType,
      ncols             = ncols,
      nrows             = nrows,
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
  for in_order in ( False, True ):
    for phit_nbits in ( None, 16 ):
      dut = ReqRespTorusRTL(
        TestReq24, TestResp24, ncols=2, nrows=2,
        max_req_in_flight=4, in_order=in_order,
        DstLogicT=DstLogicAddrSlice, phit_nbits=phit_nbits,
      )
      dut.elaborate()
      dut.apply( DefaultPassGroup() )
      dut.sim_reset()
      dut.sim_tick()
      dut.sim_tick()

#-------------------------------------------------------------------------
# Directed single-flit & multi-flit tests (colocated and disjoint)
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'ncols, nrows, req_t, resp_t, in_order, phit_nbits, credit_line',
  [
    # Colocated 2x2 torus (single-flit & multi-flit, OOO & ROB)
    ( 2, 2, None,           None,         False, None, 2 ),
    ( 2, 2, None,           None,         True,  None, 2 ),
    ( 2, 2, None,           None,         False, 16,   2 ),
    ( 2, 2, None,           None,         True,  16,   2 ),
    # Rectangular 2x3 & 3x2 tori (colocated & disjoint)
    ( 2, 3, None,           None,         True,  None, 2 ),
    ( 3, 2, None,           None,         False, 16,   1 ),
    ( 3, 2, ( 0, 2, 3, 5 ), ( 1, 4 ),     False, None, 2 ),
    ( 3, 2, ( 0, 2, 3, 5 ), ( 1, 4 ),     True,  16,   1 ),
    # Asymmetric disjoint placement (3 requesters -> 1 responder)
    ( 2, 2, ( 0, 1, 3 ),    ( 2, ),       True,  None, 2 ),
    ( 2, 2, ( 0, 1, 3 ),    ( 2, ),       True,  16,   2 ),
    # Odd 3x3 torus (single-flit, disjoint edge tiles -> center/corner)
    ( 3, 3, ( 0, 2, 6, 8 ), ( 1, 4, 7 ),  True,  None, 1 ),
  ],
)
def test_reqresp_torus_directed( ncols, nrows, req_t, resp_t, in_order,
                                 phit_nbits, credit_line, cmdline_opts ):
  nterm = ncols * nrows
  nreq  = nterm if req_t  is None else len( req_t  )
  nresp = nterm if resp_t is None else len( resp_t )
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

  th = TorusTestHarness(
    TestReq24, TestResp24, ncols, nrows, req_msgs, exp_resps,
    req_terminals=req_t, resp_terminals=resp_t,
    max_req_in_flight=4, in_order=in_order,
    DstLogicT=DstT, phit_nbits=phit_nbits, credit_line=credit_line,
    src_interval=1, sink_interval=1,
  )
  th.set_param( 'top.dut.net.channels*.construct', latency=1 )
  run_sim( th, cmdline_opts, max_cycles=1800 )

#-------------------------------------------------------------------------
# Asymmetric wide Req (104b) / Resp (72b): single-flit & multi-flit
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'phit_nbits', [ None, 32 ] )
@pytest.mark.parametrize( 'in_order',   [ False, True ] )
def test_asymmetric_wide_torus( phit_nbits, in_order, cmdline_opts ):
  req_t     = ( 0, 2 )
  resp_t    = ( 1, 3 )
  req_msgs  = [ [] for _ in range( 2 ) ]
  exp_resps = [ [] for _ in range( 2 ) ]
  for i in range( 2 ):
    for k in range( 5 ):
      bank      = ( i + k ) % 2
      tag       = ( 0xa0 + i * 16 + k ) & 0xff
      req, resp = mk_req_resp( WideReq104, WideResp72, tag, bank, k )
      req_msgs[i].append ( req  )
      exp_resps[i].append( resp )

  th = TorusTestHarness(
    WideReq104, WideResp72, 2, 2, req_msgs, exp_resps,
    req_terminals=req_t, resp_terminals=resp_t,
    max_req_in_flight=4, in_order=in_order,
    DstLogicT=DstLogicAddrSlice, phit_nbits=phit_nbits, credit_line=2,
  )
  th.set_param( 'top.dut.net.channels*.construct', latency=1 )
  run_sim( th, cmdline_opts, max_cycles=1500 )

#-------------------------------------------------------------------------
# Heterogeneous-latency reordering across 2D Y/X datelines (OOO vs ROB)
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'phit_nbits', [ None, 16 ] )
@pytest.mark.parametrize( 'in_order',   [ False, True ] )
def test_heterogeneous_latency_ordering( phit_nbits, in_order,
                                         cmdline_opts ):
  # On a 2x3 torus, requester at (0, 0) issues slow bank 0 at (0, 1)
  # (node 2, latency=12) then fast bank 1 at (1, 2) (node 5, latency=1,
  # crossing the Y-dateline SOUTH and turning Y->X EAST to reset VC).
  req_msgs  = [ [] ]
  exp_resps = [ [] ]
  for k, ( bank, tag ) in enumerate([
    ( 0, 0x11 ), ( 1, 0x22 ), ( 0, 0x33 ), ( 1, 0x44 ),
  ]):
    req, resp = mk_req_resp( TestReq24, TestResp24, tag, bank, k )
    req_msgs[0].append ( req  )
    exp_resps[0].append( resp )

  th = TorusTestHarness(
    TestReq24, TestResp24, 2, 3, req_msgs, exp_resps,
    req_terminals=( 0, ), resp_terminals=( 2, 5 ),
    max_req_in_flight=4, in_order=in_order,
    DstLogicT=DstLogicAddrSlice, phit_nbits=phit_nbits, credit_line=1,
    resp_latencies=[ 12, 1 ], capture_order=True,
  )
  run_sim( th, cmdline_opts, max_cycles=600 )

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
  ncols, nrows = 2, 2
  nterm        = ncols * nrows
  req_msgs     = [ [] for _ in range( nterm ) ]
  exp_resps    = [ [] for _ in range( nterm ) ]
  for i in range( nterm ):
    for k in range( 8 ):
      bank      = ( i + k + 1 ) % nterm
      tag       = 0x77  # Deliberately aliased tag across all in-flight reqs
      req, resp = mk_req_resp( TestReq24, TestResp24, tag, bank, k )
      req_msgs[i].append ( req  )
      exp_resps[i].append( resp )

  th = TorusTestHarness(
    TestReq24, TestResp24, ncols, nrows, req_msgs, exp_resps,
    max_req_in_flight=4, in_order=True,
    DstLogicT=DstLogicAddrSlice, phit_nbits=phit_nbits, credit_line=1,
    resp_latencies=[ 10, 1, 7, 2 ], sink_interval=4,
  )
  th.set_param( 'top.dut.net.channels*.construct', latency=1 )
  run_sim( th, cmdline_opts, max_cycles=3000 )

#-------------------------------------------------------------------------
# Custom tag_field & channel latency via set_param
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'phit_nbits', [ None, 16 ] )
def test_custom_tag_field_set_param( phit_nbits, cmdline_opts ):
  req_msgs  = [ [] for _ in range( 2 ) ]
  exp_resps = [ [] for _ in range( 2 ) ]
  for i in range( 2 ):
    for k in range( 5 ):
      bank      = ( i + k ) % 2
      tag       = ( 0x50 + i * 8 + k ) & 0xff
      req, resp = mk_req_resp( CustomTagReq24, CustomTagResp24,
                               tag, bank, k )
      req_msgs[i].append ( req  )
      exp_resps[i].append( resp )

  th = TorusTestHarness(
    CustomTagReq24, CustomTagResp24, 2, 2, req_msgs, exp_resps,
    req_terminals=( 0, 3 ), resp_terminals=( 1, 2 ),
    max_req_in_flight=4, in_order=True,
    DstLogicT=DstLogicAddrSlice, phit_nbits=phit_nbits, credit_line=2,
    tag_field='txn_id',
  )
  th.set_param( 'top.dut.net.channels*.construct',  latency=2      )
  th.set_param( 'top.dut.req_adapters*.construct',  tag_field='txn_id' )
  th.set_param( 'top.dut.resp_adapters*.construct', tag_field='txn_id' )
  run_sim( th, cmdline_opts, max_cycles=1200 )

#-------------------------------------------------------------------------
# Hypothesis property-based random test
#-------------------------------------------------------------------------

@st.composite
def reqresp_torus_strategy( draw ):
  ncols, nrows = draw( st.sampled_from([ ( 2, 2 ), ( 2, 3 ), ( 3, 2 ) ]) )
  nterm        = ncols * nrows
  colocated    = draw( st.booleans() )
  if colocated:
    req_t  = None
    resp_t = None
    nreq   = nterm
    nresp  = nterm
  else:
    nreq   = draw( st.integers( 1, min( 4, nterm ) ) )
    nresp  = draw( st.integers( 1, min( 4, nterm ) ) )
    req_t  = tuple( draw( st.permutations( range( nterm ) ) )[:nreq]  )
    resp_t = tuple( draw( st.permutations( range( nterm ) ) )[:nresp] )

  in_order    = draw( st.booleans() )
  phit_nbits  = draw( st.sampled_from([ None, 16 ]) )
  max_crd     = 1 if ( nterm > 4 and phit_nbits is not None ) else 2
  credit_line = draw( st.integers( 1, max_crd ) )
  max_flight  = draw( st.sampled_from([ 1, 2, 4 ]) )
  chl_lat     = draw( st.integers( 0, 1 ) )
  src_intv    = draw( st.integers( 0, 2 ) )
  snk_intv    = draw( st.integers( 0, 2 ) )
  resp_lats   = [ draw( st.integers( 1, 5 ) ) for _ in range( nresp ) ]

  req_msgs  = [ [] for _ in range( nreq ) ]
  exp_resps = [ [] for _ in range( nreq ) ]
  for i in range( nreq ):
    cnt = draw( st.integers( 1, 5 ) )
    for k in range( cnt ):
      bank      = draw( st.integers( 0, nresp - 1 ) )
      tag       = draw( st.integers( 0, 0xff ) )
      req, resp = mk_req_resp( TestReq24, TestResp24, tag, bank, k )
      req_msgs[i].append ( req  )
      exp_resps[i].append( resp )

  return (
    ncols, nrows, req_t, resp_t, in_order, phit_nbits, credit_line,
    max_flight, chl_lat, src_intv, snk_intv, resp_lats, req_msgs,
    exp_resps,
  )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 4 if os.environ.get( 'CI' ) else 12,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=reqresp_torus_strategy() )
def test_hypothesis_reqresp_torus( cfg, cmdline_opts ):
  (
    ncols, nrows, req_t, resp_t, in_order, phit_nbits, credit_line,
    max_flight, chl_lat, src_intv, snk_intv, resp_lats, req_msgs,
    exp_resps,
  ) = cfg
  nterm = ncols * nrows
  nresp = nterm if resp_t is None else len( resp_t )
  DstT  = DstLogicSingleResp if nresp == 1 else DstLogicAddrSlice

  th = TorusTestHarness(
    TestReq24, TestResp24, ncols, nrows, req_msgs, exp_resps,
    req_terminals=req_t, resp_terminals=resp_t,
    max_req_in_flight=max_flight, in_order=in_order,
    DstLogicT=DstT, phit_nbits=phit_nbits, credit_line=credit_line,
    resp_latencies=resp_lats,
    src_interval=src_intv, sink_interval=snk_intv,
  )
  if chl_lat > 0:
    th.set_param( 'top.dut.net.channels*.construct', latency=chl_lat )
  run_sim( th, cmdline_opts, max_cycles=2500 )
