"""
==========================================================================
ReqRespXbarRTL_test.py
==========================================================================
End-to-end directed, heterogeneous-latency reordering, custom tag-field,
asymmetric multi-flit, and Hypothesis tests for ReqRespXbarRTL.

Author : Yanghui Ou
  Date : Dec 23, 2026
"""
import os

import hypothesis
from hypothesis import strategies as st
import pytest
from pymtl3 import *
from pymtl3.extra import clone_deepcopy
from pymtl3.stdlib.stream import SinkRTL as TestSink
from pymtl3.stdlib.stream import SourceRTL as TestSource
from pymtl3.stdlib.stream.ifcs import MinionIfcRTL, RecvIfcRTL

from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL
from pymtl3_net.ocnlib.utils import run_sim

from ..dst_logic import DstLogicAddrSlice, DstLogicSingleResp
from ..ReqRespXbarRTL import ReqRespXbarRTL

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
class WideReq104:
  opaque : Bits8
  addr   : Bits32
  data   : Bits64

@bitstruct
class WideResp72:
  opaque : Bits8
  data   : Bits64

#-------------------------------------------------------------------------
# Helper: build request & expected response pairs
#-------------------------------------------------------------------------

def mk_req_resp( ReqT, RespT, tag, bank, seq ):
  addr = ( bank << 6 ) | ( seq & 0x3f )
  if ReqT is WideReq104:
    req_data  = ( ( bank + 1 ) << 40 ) | ( 0x100000 + seq )
    resp_data = ( req_data ^ 0x55aa_0000_0000 ) + bank + 1
    return (
      WideReq104( tag, addr, req_data  ),
      WideResp72( tag, resp_data ),
    )
  req_data  = ( seq + bank * 7 ) & 0x3f
  resp_data = ( ( bank << 8 ) | ( req_data + 1 ) ) & 0xfff
  return (
    ReqT ( tag, addr, req_data ),
    RespT( tag, bank & 0xf, resp_data ),
  )

def mk_resp_from_req( ReqT, RespT, tag_field ):
  def _fn( req_msg, resp_id ):
    tag = int( getattr( req_msg, tag_field ) )
    if ReqT is WideReq104:
      rdata = ( int( req_msg.data ) ^ 0x55aa_0000_0000 ) + resp_id + 1
      return WideResp72( tag, rdata )
    rdata = ( ( resp_id << 8 ) | ( int( req_msg.data ) + 1 ) ) & 0xfff
    return RespT( tag, resp_id & 0xf, rdata )
  return _fn

#-------------------------------------------------------------------------
# DelayResponder (testbench component, purely registered outputs)
#-------------------------------------------------------------------------

class DelayResponder( Component ):

  def construct( s, ReqType, RespType, resp_fn,
                 latency=1, resp_id=0, max_pending=16 ):
    assert latency >= 1, 'latency must be >= 1!'
    s.minion = MinionIfcRTL( ReqType, RespType )

    s.queue = []
    s.cycle = 0

    @update_ff
    def up_resp():
      if s.reset:
        s.queue            = []
        s.cycle            = 0
        s.minion.req.rdy  <<= 1
        s.minion.resp.val <<= 0
        s.minion.resp.msg <<= RespType()
      else:
        s.cycle += 1
        if s.minion.resp.val & s.minion.resp.rdy:
          s.queue.pop( 0 )
        if s.minion.req.val & s.minion.req.rdy:
          r = resp_fn( s.minion.req.msg, resp_id )
          s.queue.append( ( s.cycle + latency - 1, r ) )

        s.minion.req.rdy <<= ( len( s.queue ) < max_pending )
        if s.queue and s.queue[0][0] <= s.cycle:
          s.minion.resp.val <<= 1
          s.minion.resp.msg <<= s.queue[0][1]
        else:
          s.minion.resp.val <<= 0
          s.minion.resp.msg <<= RespType()

  def line_trace( s ):
    return f'{s.minion}(q={len( s.queue )})'

#-------------------------------------------------------------------------
# CaptureSink (records exact arrival order)
#-------------------------------------------------------------------------

class CaptureSink( Component ):

  def construct( s, Type, nmsgs, interval_delay=0 ):
    s.recv      = RecvIfcRTL( Type )
    s.captured  = []
    s.count     = 0
    s.done_flag = False

    @update_ff
    def up_capture():
      if s.reset:
        s.captured  = []
        s.count     = 0
        s.done_flag = False
        s.recv.rdy <<= ( nmsgs > 0 )
      else:
        if s.recv.val & s.recv.rdy:
          s.captured.append( clone_deepcopy( s.recv.msg ) )
          s.count = interval_delay
        if len( s.captured ) >= nmsgs:
          s.done_flag = True
          s.recv.rdy <<= 0
        elif s.count > 0:
          s.count -= 1
          s.recv.rdy <<= 0
        else:
          s.recv.rdy <<= 1

  def done( s ):
    return s.done_flag

  def line_trace( s ):
    return f'{s.recv}({len( s.captured )})'

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class XbarTestHarness( Component ):

  def construct( s, ReqT, RespT, num_req, num_resp,
                 src_msgs, sink_msgs, bank_latencies,
                 max_in_flight=4, in_order=False,
                 phit_nbits=None, tag_field='opaque',
                 sink_delay=0 ):
    DstT    = DstLogicSingleResp if num_resp == 1 else DstLogicAddrSlice
    SinkCls = TestSink if in_order else NetSinkRTL
    resp_fn = mk_resp_from_req( ReqT, RespT, tag_field )

    s.src  = [ TestSource( ReqT,  src_msgs[i] )
               for i in range( num_req ) ]
    s.sink = [ SinkCls( RespT, sink_msgs[i], interval_delay=sink_delay )
               for i in range( num_req ) ]
    s.dut  = ReqRespXbarRTL(
      ReqT, RespT, num_req, num_resp,
      max_req_in_flight=max_in_flight,
      in_order=in_order,
      DstLogicT=DstT,
      phit_nbits=phit_nbits,
    )
    s.resp = [
      DelayResponder( ReqT, RespT, resp_fn,
                      latency=bank_latencies[j], resp_id=j )
      for j in range( num_resp )
    ]

    for i in range( num_req ):
      s.src[i].send        //= s.dut.minion[i].req
      s.dut.minion[i].resp //= s.sink[i].recv

    for j in range( num_resp ):
      s.dut.master[j] //= s.resp[j].minion

  def done( s ):
    return ( all( m.done() for m in s.src  ) and
             all( m.done() for m in s.sink ) )

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  for in_order in ( False, True ):
    for phit_nbits in ( None, 16 ):
      dut = ReqRespXbarRTL(
        TestReq24, TestResp24, 2, 2,
        max_req_in_flight=4, in_order=in_order,
        DstLogicT=DstLogicAddrSlice, phit_nbits=phit_nbits,
      )
      dut.elaborate()
      dut.apply( DefaultPassGroup() )
      dut.sim_reset()
      dut.sim_tick()
      dut.sim_tick()

#-------------------------------------------------------------------------
# Directed end-to-end tests
#-------------------------------------------------------------------------

MSG_KINDS = {
  'std'  : ( TestReq24,      TestResp24,      'opaque' ),
  'tag'  : ( CustomTagReq24, CustomTagResp24, 'txn_id' ),
  'wide' : ( WideReq104,     WideResp72,      'opaque' ),
}

@pytest.mark.parametrize(
  'num_req, num_resp, max_infl, in_order, phit_nbits, lats, kind',
  [
    ( 1, 1, 2, False, None, [ 1 ],           'std'  ),
    ( 1, 1, 2, True,  16,   [ 1 ],           'std'  ),
    ( 4, 1, 4, False, None, [ 3 ],           'std'  ),
    ( 4, 1, 4, True,  16,   [ 3 ],           'std'  ),
    ( 1, 4, 4, False, None, [ 10, 1, 6, 2 ], 'std'  ),
    ( 1, 4, 4, True,  None, [ 10, 1, 6, 2 ], 'std'  ),
    ( 4, 2, 4, False, None, [ 12, 1 ],       'std'  ),
    ( 4, 2, 4, True,  None, [ 12, 1 ],       'std'  ),
    ( 4, 2, 4, False, 16,   [ 12, 1 ],       'std'  ),
    ( 4, 2, 4, True,  16,   [ 12, 1 ],       'std'  ),
    ( 4, 4, 4, True,  None, [ 12, 1, 8, 2 ], 'std'  ),
    ( 2, 2, 1, True,  16,   [ 5, 1 ],        'std'  ),
    ( 2, 2, 4, True,  None, [ 8, 1 ],        'tag'  ),
    ( 2, 2, 4, False, None, [ 6, 1 ],        'wide' ),
    ( 2, 2, 4, True,  32,   [ 8, 1 ],        'wide' ),
  ],
)
def test_directed_xbar(
  num_req, num_resp, max_infl, in_order, phit_nbits,
  lats, kind, cmdline_opts
):
  ReqT, RespT, tag_f = MSG_KINDS[ kind ]
  nreqs     = 8
  src_msgs  = [ [] for _ in range( num_req ) ]
  sink_msgs = [ [] for _ in range( num_req ) ]

  for i in range( num_req ):
    for k in range( nreqs ):
      # Deliberately hit slow bank 0 then fast bank 1 to trigger OoO
      bank = ( i + k ) % num_resp
      # Reuse tags modulo 4 to verify tag aliasing across slots is safe
      tag  = ( ( i << 4 ) | ( k % 4 ) ) & 0xff
      rq, rp = mk_req_resp( ReqT, RespT, tag, bank, i * 16 + k )
      src_msgs[i].append( rq )
      sink_msgs[i].append( rp )

  th = XbarTestHarness(
    ReqT, RespT, num_req, num_resp,
    src_msgs, sink_msgs, lats,
    max_in_flight=max_infl, in_order=in_order,
    phit_nbits=phit_nbits, tag_field=tag_f,
    sink_delay=1,
  )
  if tag_f != 'opaque':
    th.set_param( 'top.dut.req_adapters*.construct',  tag_field=tag_f )
    th.set_param( 'top.dut.resp_adapters*.construct', tag_field=tag_f )

  run_sim( th, cmdline_opts, max_cycles=1000 )

#-------------------------------------------------------------------------
# Proof of heterogeneous-latency OoO arrival vs. ROB strict FIFO ordering
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'phit_nbits', [ None, 16 ] )
@pytest.mark.parametrize( 'in_order',   [ False, True ] )
def test_heterogeneous_latency_reordering( in_order, phit_nbits,
                                           cmdline_opts ):
  lats    = [ 14, 1 ]
  resp_fn = mk_resp_from_req( TestReq24, TestResp24, 'opaque' )
  reqs    = []
  exp     = []

  for k in range( 8 ):
    bank   = k % 2
    tag    = 0xa0 + k
    rq, rp = mk_req_resp( TestReq24, TestResp24, tag, bank, k )
    reqs.append( rq )
    exp.append( rp )

  class OrderHarness( Component ):
    def construct( s ):
      s.src  = TestSource( TestReq24, reqs )
      s.sink = CaptureSink( TestResp24, len( exp ) )
      s.dut  = ReqRespXbarRTL(
        TestReq24, TestResp24, 1, 2,
        max_req_in_flight=4, in_order=in_order,
        DstLogicT=DstLogicAddrSlice, phit_nbits=phit_nbits,
      )
      s.resp = [
        DelayResponder( TestReq24, TestResp24, resp_fn,
                        latency=lats[j], resp_id=j )
        for j in range( 2 )
      ]
      s.src.send           //= s.dut.minion[0].req
      s.dut.minion[0].resp //= s.sink.recv
      for j in range( 2 ):
        s.dut.master[j] //= s.resp[j].minion

    def done( s ):
      return s.src.done() and s.sink.done()

    def line_trace( s ):
      return s.dut.line_trace()

  th = OrderHarness()
  run_sim( th, cmdline_opts, max_cycles=500 )

  got = th.sink.captured
  assert len( got ) == len( exp )
  if in_order:
    assert got == exp
  else:
    # Fast bank 1 overtakes slow bank 0, while all responses arrive intact
    assert got != exp
    assert sorted( got, key=lambda m: int( m.to_bits() ) ) == \
           sorted( exp, key=lambda m: int( m.to_bits() ) )

#-------------------------------------------------------------------------
# Hypothesis property-based random test
#-------------------------------------------------------------------------

@st.composite
def xbar_strategy( draw ):
  num_req    = draw( st.sampled_from([ 1, 2, 4 ]) )
  num_resp   = draw( st.sampled_from([ 1, 2, 4 ]) )
  max_infl   = draw( st.sampled_from([ 1, 2, 3, 4 ]) )
  in_order   = draw( st.booleans() )
  phit_nbits = draw( st.sampled_from([ None, 16 ]) )
  sink_delay = draw( st.integers( 0, 2 ) )
  lats       = [ draw( st.integers( 1, 10 ) ) for _ in range( num_resp ) ]
  nreqs      = draw( st.integers( 2, 8 ) )

  src_msgs  = []
  sink_msgs = []
  for i in range( num_req ):
    rqs = []
    rps = []
    for k in range( nreqs ):
      tag  = draw( st.integers( 0, 255 ) )
      bank = draw( st.integers( 0, num_resp - 1 ) )
      seq  = draw( st.integers( 0, 63 ) )
      rq, rp = mk_req_resp( TestReq24, TestResp24, tag, bank, seq )
      rqs.append( rq )
      rps.append( rp )
    src_msgs.append( rqs )
    sink_msgs.append( rps )

  return (
    num_req, num_resp, max_infl, in_order, phit_nbits,
    lats, sink_delay, src_msgs, sink_msgs,
  )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 4 if os.environ.get( 'CI' ) else 15,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=xbar_strategy() )
def test_hypothesis_reqresp_xbar( cfg, cmdline_opts ):
  ( num_req, num_resp, max_infl, in_order, phit_nbits,
    lats, sink_delay, src_msgs, sink_msgs ) = cfg

  th = XbarTestHarness(
    TestReq24, TestResp24, num_req, num_resp,
    src_msgs, sink_msgs, lats,
    max_in_flight=max_infl, in_order=in_order,
    phit_nbits=phit_nbits, sink_delay=sink_delay,
  )
  run_sim( th, cmdline_opts, max_cycles=1500 )
