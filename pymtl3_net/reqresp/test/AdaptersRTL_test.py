"""
==========================================================================
AdaptersRTL_test.py
==========================================================================
Unit, out-of-order, ROB-reordering, custom tag-field, and Hypothesis
tests for DstLogic, ReqAdapterRTL, and RespAdapterRTL.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
import os

import hypothesis
from hypothesis import strategies as st
import pytest
from pymtl3 import *
from pymtl3.stdlib.stream import SinkRTL as TestSink
from pymtl3.stdlib.stream import SourceRTL as TestSource
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL
from pymtl3.stdlib.test_utils import config_model_with_cmdline_opts
from pymtl3.stdlib.test_utils.test_helpers import finalize_verilator

from pymtl3_net.ocnlib.utils import run_sim

from ..dst_logic import DstLogicAddrSlice, DstLogicSingleResp
from ..msg_types import mk_net_msg
from ..ReqAdapterRTL import ReqAdapterRTL
from ..RespAdapterRTL import RespAdapterRTL

#-------------------------------------------------------------------------
# Test message types
#-------------------------------------------------------------------------

@bitstruct
class TestReq24:
  opaque : Bits8
  addr   : Bits10
  data   : Bits6

@bitstruct
class TestResp24:
  opaque : Bits8
  status : Bits4
  data   : Bits12

@bitstruct
class CustomTagReq24:
  txn_id : Bits8
  addr   : Bits10
  data   : Bits6

@bitstruct
class CustomTagResp24:
  txn_id : Bits8
  status : Bits4
  data   : Bits12

@bitstruct
class WideReq80:
  opaque : Bits8
  addr   : Bits32
  data   : Bits40

@bitstruct
class WideResp72:
  opaque : Bits8
  data   : Bits64

#-------------------------------------------------------------------------
# DstLogic tests
#-------------------------------------------------------------------------

def test_dst_logic_single_resp( cmdline_opts ):
  dut = DstLogicSingleResp( TestReq24, Bits2, Bits2 )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  try:
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()
    dut.in_req    @= TestReq24( 0x11, 0x3ff, 0x2b )
    dut.in_src_id @= 3
    dut.sim_eval_combinational()
    assert dut.out_dst == 0
  finally:
    finalize_verilator( dut )

def test_dst_logic_addr_slice( cmdline_opts ):
  dut = DstLogicAddrSlice( TestReq24, Bits2, Bits2,
                           addr_field='addr', lsb=6 )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  try:
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()
    for bank in range( 4 ):
      dut.in_req    @= TestReq24( 0x22, ( bank << 6 ) | 0x14, 0 )
      dut.in_src_id @= 1
      dut.sim_eval_combinational()
      assert int( dut.out_dst ) == bank
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# Sanity checks
#-------------------------------------------------------------------------

def test_sanity_check():
  for in_order in ( False, True ):
    req_adp = ReqAdapterRTL(
      TestReq24, TestResp24, req_id=0,
      num_requesters=4, num_responders=2,
      max_req_in_flight=4, in_order=in_order,
    )
    req_adp.elaborate()
    req_adp.apply( DefaultPassGroup() )
    req_adp.sim_reset()
    req_adp.sim_tick()

  resp_adp = RespAdapterRTL(
    TestReq24, TestResp24, resp_id=0,
    num_requesters=4, num_responders=2,
  )
  resp_adp.elaborate()
  resp_adp.apply( DefaultPassGroup() )
  resp_adp.sim_reset()
  resp_adp.sim_tick()

#-------------------------------------------------------------------------
# Standalone RespAdapterRTL test (1, 4, and 16 requesters + custom tag)
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'num_req, num_resp, ReqT, RespT, tag_field',
  [
    (  1, 1, TestReq24,      TestResp24,      'opaque' ),
    (  4, 2, TestReq24,      TestResp24,      'opaque' ),
    ( 16, 4, TestReq24,      TestResp24,      'opaque' ),
    (  4, 2, CustomTagReq24, CustomTagResp24, 'txn_id' ),
    (  4, 2, WideReq80,      WideResp72,      'opaque' ),
  ],
)
def test_resp_adapter( num_req, num_resp, ReqT, RespT, tag_field,
                       cmdline_opts ):
  NetReq    = mk_net_msg( ReqT,  num_resp )
  NetResp   = mk_net_msg( RespT, num_req  )
  src_nbits = 0 if num_req == 1 else clog2( num_req )

  in_net_reqs   = []
  exp_m_reqs    = []
  in_m_resps    = []
  exp_net_resps = []

  for k in range( 6 ):
    src_id = k % num_req
    tag    = ( ( k % 4 ) << src_nbits ) | src_id
    if ReqT is WideReq80:
      r  = WideReq80 ( tag, 0x1000 + k, 0xdead0000 + k )
      rp = WideResp72( tag, 0xcafe0000 + k )
    else:
      r  = ReqT ( tag, 0x100 + k, ( 0x10 + k ) & 0x3f )
      rp = RespT( tag, k & 0xf,   0x300 + k )
    in_net_reqs.append( NetReq( 0, r ) )
    exp_m_reqs.append( r )
    in_m_resps.append( rp )
    exp_net_resps.append( NetResp( src_id, rp ) )

  class RespAdpHarness( Component ):
    def construct( s ):
      s.src_req   = TestSource( NetReq,  in_net_reqs   )
      s.sink_req  = TestSink  ( ReqT,    exp_m_reqs    )
      s.src_resp  = TestSource( RespT,   in_m_resps    )
      s.sink_resp = TestSink  ( NetResp, exp_net_resps )
      s.dut       = RespAdapterRTL(
        ReqT, RespT, resp_id=0,
        num_requesters=num_req, num_responders=num_resp,
        tag_field=tag_field,
      )
      s.src_req.send     //= s.dut.minion.req
      s.dut.master.req   //= s.sink_req.recv
      s.src_resp.send    //= s.dut.master.resp
      s.dut.minion.resp  //= s.sink_resp.recv

    def done( s ):
      return ( s.src_req.done() and s.sink_req.done() and
               s.src_resp.done() and s.sink_resp.done() )

    def line_trace( s ):
      return s.dut.line_trace()

  th = RespAdpHarness()
  th.set_param( 'top.sink_req.construct',  interval_delay=2 )
  th.set_param( 'top.sink_resp.construct', interval_delay=1 )
  run_sim( th, cmdline_opts, max_cycles=300 )

#-------------------------------------------------------------------------
# ReqAdapterRTL: OoO response arrival with RemapTable vs. ReorderBuffer
#-------------------------------------------------------------------------
# Sends a batch of requests with distinct original tags through
# ReqAdapterRTL, then delivers responses back in REVERSE order:
#   - in_order=False (RemapTableRTL): responses exit in reverse arrival
#     order, each with its original tag restored.
#   - in_order=True  (ReorderBufferRTL): responses are buffered and exit
#     in STRICT FIFO issue order with original tags restored.

@pytest.mark.parametrize(
  'num_req, req_id, num_resp, max_in_flight, in_order, ReqT, RespT, tag_field',
  [
    ( 1, 0, 1, 1, False, TestReq24,      TestResp24,      'opaque' ),
    ( 1, 0, 1, 1, True,  TestReq24,      TestResp24,      'opaque' ),
    ( 1, 0, 2, 4, False, TestReq24,      TestResp24,      'opaque' ),
    ( 1, 0, 2, 4, True,  TestReq24,      TestResp24,      'opaque' ),
    ( 4, 2, 4, 1, False, TestReq24,      TestResp24,      'opaque' ),
    ( 4, 2, 4, 1, True,  TestReq24,      TestResp24,      'opaque' ),
    ( 4, 3, 4, 3, False, TestReq24,      TestResp24,      'opaque' ),
    ( 4, 3, 4, 3, True,  TestReq24,      TestResp24,      'opaque' ),
    ( 4, 1, 4, 4, False, CustomTagReq24, CustomTagResp24, 'txn_id' ),
    ( 4, 1, 4, 4, True,  CustomTagReq24, CustomTagResp24, 'txn_id' ),
    ( 4, 2, 4, 4, True,  WideReq80,      WideResp72,      'opaque' ),
  ],
)
def test_req_adapter_ooo_and_rob(
  num_req, req_id, num_resp, max_in_flight, in_order,
  ReqT, RespT, tag_field, cmdline_opts
):
  DstLogicT = DstLogicSingleResp if num_resp == 1 else DstLogicAddrSlice
  src_nbits = 0 if num_req == 1 else clog2( num_req )
  idx_nbits = 0 if max_in_flight == 1 else clog2( max_in_flight )
  NetResp   = mk_net_msg( RespT, num_req )

  dut = ReqAdapterRTL(
    ReqT, RespT, req_id=req_id,
    num_requesters=num_req, num_responders=num_resp,
    max_req_in_flight=max_in_flight, in_order=in_order,
    DstLogicT=DstLogicT, tag_field=tag_field,
  )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  try:
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()

    # Issue max_in_flight requests back-to-back
    sent = []
    for k in range( max_in_flight ):
      orig_tag = ( 0xc0 + k ) & 0xff
      bank     = k % num_resp
      addr     = ( bank << 6 ) | k
      if ReqT is WideReq80:
        req_msg = WideReq80( orig_tag, addr, 0xaa0000 + k )
      else:
        req_msg = ReqT( orig_tag, addr, ( 0x10 + k ) & 0x3f )

      dut.minion.req.val  @= 1
      dut.minion.req.msg  @= req_msg
      dut.master.req.rdy  @= 1
      dut.master.resp.val @= 0
      dut.minion.resp.rdy @= 0
      dut.sim_eval_combinational()

      assert dut.minion.req.rdy == 1
      assert dut.master.req.val == 1
      assert int( dut.master.req.msg.dst ) == ( 0 if num_resp == 1 else bank )

      inflight_tag = int( getattr( dut.master.req.msg.payload, tag_field ) )
      if src_nbits > 0:
        assert ( inflight_tag & ( ( 1 << src_nbits ) - 1 ) ) == req_id
      sent.append( ( orig_tag, inflight_tag, k ) )
      dut.sim_tick()

    # Table / ROB is now full: minion.req.rdy must drop to 0
    dut.minion.req.val @= 0
    dut.master.req.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.minion.req.rdy == 0

    # Deliver responses in REVERSE order (newest first, oldest last!)
    got = []
    for orig_tag, inflight_tag, k in reversed( sent ):
      if RespT is WideResp72:
        resp_pld = WideResp72( inflight_tag, 0xbeef0000 + k )
      else:
        resp_pld = RespT( inflight_tag, k & 0xf, 0x500 + k )

      dut.master.resp.val @= 1
      dut.master.resp.msg @= NetResp( req_id, resp_pld )
      dut.minion.resp.rdy @= 1
      dut.sim_eval_combinational()
      assert dut.master.resp.rdy == 1
      if dut.minion.resp.val:
        got.append((
          int( getattr( dut.minion.resp.msg, tag_field ) ),
          int( dut.minion.resp.msg.data ),
        ))
      dut.sim_tick()

    # Drain remaining responses (for in_order=True ROB, they retire now)
    dut.master.resp.val @= 0
    dut.minion.resp.rdy @= 1
    for _ in range( max_in_flight + 2 ):
      dut.sim_eval_combinational()
      if dut.minion.resp.val:
        got.append((
          int( getattr( dut.minion.resp.msg, tag_field ) ),
          int( dut.minion.resp.msg.data ),
        ))
      dut.sim_tick()

    if RespT is WideResp72:
      exp_in_order = [ ( t, 0xbeef0000 + k ) for t, _, k in sent ]
    else:
      exp_in_order = [ ( t, 0x500 + k ) for t, _, k in sent ]

    if in_order:
      assert got == exp_in_order
    else:
      assert got == list( reversed( exp_in_order ) )
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# Hypothesis property-based random test: ReqAdapter <-> RespAdapter
#-------------------------------------------------------------------------
# Randomizes num_requesters, num_responders, max_req_in_flight, in_order,
# and arbitrary out-of-order response delivery permutations across a full
# ReqAdapterRTL <-> RespAdapterRTL pair.

class AdapterPairRTL( Component ):

  def construct( s, num_requesters, num_responders, req_id,
                 max_req_in_flight, in_order ):
    NetReq  = mk_net_msg( TestReq24,  num_responders )
    NetResp = mk_net_msg( TestResp24, num_requesters )
    DstT    = DstLogicSingleResp if num_responders == 1 else DstLogicAddrSlice

    s.req_in   = RecvIfcRTL( TestReq24  )
    s.resp_out = SendIfcRTL( TestResp24 )
    s.m_req    = SendIfcRTL( TestReq24  )
    s.m_resp   = RecvIfcRTL( TestResp24 )
    s.req_dst  = OutPort   ( NetReq.get_field_type( 'dst' ) )
    s.resp_dst = OutPort   ( NetResp.get_field_type( 'dst' ) )

    s.req_adp  = ReqAdapterRTL(
      TestReq24, TestResp24, req_id=req_id,
      num_requesters=num_requesters, num_responders=num_responders,
      max_req_in_flight=max_req_in_flight, in_order=in_order,
      DstLogicT=DstT,
    )
    s.resp_adp = RespAdapterRTL(
      TestReq24, TestResp24, resp_id=0,
      num_requesters=num_requesters, num_responders=num_responders,
    )

    s.req_in               //= s.req_adp.minion.req
    s.req_adp.minion.resp  //= s.resp_out
    s.req_adp.master.req   //= s.resp_adp.minion.req
    s.resp_adp.minion.resp //= s.req_adp.master.resp
    s.resp_adp.master.req  //= s.m_req
    s.m_resp               //= s.resp_adp.master.resp
    s.req_dst              //= s.req_adp.master.req.msg.dst
    s.resp_dst             //= s.resp_adp.minion.resp.msg.dst

@st.composite
def adapter_pair_strategy( draw ):
  num_req   = draw( st.sampled_from([ 1, 2, 4, 8 ]) )
  num_resp  = draw( st.sampled_from([ 1, 2, 4 ]) )
  req_id    = draw( st.integers( 0, num_req - 1 ) )
  max_infl  = draw( st.integers( 1, 4 ) )
  in_order  = draw( st.booleans() )
  nreqs     = draw( st.integers( 2, 16 ) )
  reqs      = [
    ( draw( st.integers( 0, 255 ) ),
      draw( st.integers( 0, 0x3ff ) ),
      draw( st.integers( 0, 0x3f ) ) )
    for _ in range( nreqs )
  ]
  # Per-cycle pseudo-random choices for OoO responder & backpressure
  choices = [
    ( draw( st.booleans() ),
      draw( st.integers( 0, 7 ) ),
      draw( st.booleans() ) )
    for _ in range( 200 )
  ]
  return num_req, num_resp, req_id, max_infl, in_order, reqs, choices

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 30,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=adapter_pair_strategy() )
def test_hypothesis_adapters( cfg, cmdline_opts ):
  num_req, num_resp, req_id, max_infl, in_order, reqs, choices = cfg
  dut = AdapterPairRTL( num_req, num_resp, req_id, max_infl, in_order )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  try:
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()

    req_idx  = 0
    pending  = []  # [ (inflight_tag, expected_data) ]
    expected = [ ( opq, ( data + 1 ) & 0xfff ) for opq, _, data in reqs ]
    received = []

    for step in range( 200 ):
      if req_idx >= len( reqs ) and len( received ) >= len( reqs ):
        break

      want_resp, pick, out_rdy = choices[ step ]
      if step >= 150:
        want_resp = True
        out_rdy   = True

      # Drive incoming request if any left
      if req_idx < len( reqs ):
        opq, addr, data = reqs[ req_idx ]
        dut.req_in.val @= 1
        dut.req_in.msg @= TestReq24( opq, addr, data )
      else:
        dut.req_in.val @= 0
        dut.req_in.msg @= TestReq24()

      dut.m_req.rdy    @= 1
      dut.resp_out.rdy @= int( out_rdy )

      # Pick an arbitrary in-flight request to respond to (OoO!)
      resp_idx = None
      if want_resp and pending:
        resp_idx = pick % len( pending )
        itag, rdata = pending[ resp_idx ]
        dut.m_resp.val @= 1
        dut.m_resp.msg @= TestResp24( itag, 0, rdata )
      else:
        dut.m_resp.val @= 0
        dut.m_resp.msg @= TestResp24()

      dut.sim_eval_combinational()

      if dut.m_resp.val and dut.m_resp.rdy:
        assert int( dut.resp_dst ) == req_id

      req_accepted = bool( dut.req_in.val and dut.req_in.rdy )
      m_req_seen   = bool( dut.m_req.val and dut.m_req.rdy )
      m_resp_sent  = bool( dut.m_resp.val and dut.m_resp.rdy )
      resp_got     = bool( dut.resp_out.val and dut.resp_out.rdy )

      if m_req_seen:
        new_pending = (
          int( dut.m_req.msg.opaque ),
          ( int( dut.m_req.msg.data ) + 1 ) & 0xfff,
        )
      if resp_got:
        received.append((
          int( dut.resp_out.msg.opaque ),
          int( dut.resp_out.msg.data ),
        ))

      dut.sim_tick()

      if req_accepted:
        req_idx += 1
      if m_req_seen:
        pending.append( new_pending )
      if m_resp_sent:
        pending.pop( resp_idx )

    assert len( received ) == len( expected )
    if in_order:
      assert received == expected
    else:
      assert sorted( received ) == sorted( expected )
  finally:
    finalize_verilator( dut )
