"""
==========================================================================
ReqRespMeshRTL_test.py
==========================================================================
End-to-end directed, colocated & disjoint placement, heterogeneous-latency
reordering, protocol/reorder deadlock-freedom, `set_param` channel/routing
override, asymmetric multi-flit, and Hypothesis tests for ReqRespMeshRTL.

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

from pymtl3_net.meshnet.DORYMeshRouteUnitRTL import DORYMeshRouteUnitRTL
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL
from pymtl3_net.ocnlib.utils import run_sim

from ..dst_logic import DstLogicAddrSlice, DstLogicSingleResp
from ..ReqRespMeshRTL import ReqRespMeshRTL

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
    req_data  = ( ( bank + 1 ) << 40 ) | ( 0x200000 + seq )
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
# MeshTestHarness
#-------------------------------------------------------------------------

class MeshTestHarness( Component ):

  def construct( s, ReqT, RespT, ncols, nrows,
                 src_msgs, sink_msgs, bank_latencies,
                 req_terminals=None, resp_terminals=None,
                 max_in_flight=4, in_order=False,
                 phit_nbits=None, credit_line=2,
                 tag_field='opaque', sink_delay=0 ):
    num_req  = len( src_msgs )
    num_resp = len( bank_latencies )
    DstT     = DstLogicSingleResp if num_resp == 1 else DstLogicAddrSlice
    SinkCls  = TestSink if in_order else NetSinkRTL
    resp_fn  = mk_resp_from_req( ReqT, RespT, tag_field )

    s.src  = [ TestSource( ReqT,  src_msgs[i] )
               for i in range( num_req ) ]
    s.sink = [ SinkCls( RespT, sink_msgs[i], interval_delay=sink_delay )
               for i in range( num_req ) ]
    s.dut  = ReqRespMeshRTL(
      ReqT, RespT, ncols=ncols, nrows=nrows,
      req_terminals=req_terminals,
      resp_terminals=resp_terminals,
      max_req_in_flight=max_in_flight,
      in_order=in_order,
      DstLogicT=DstT,
      phit_nbits=phit_nbits,
      credit_line=credit_line,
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
      dut = ReqRespMeshRTL(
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
# Directed end-to-end mesh tests (colocated, disjoint, wide, 1D, 1x1)
#-------------------------------------------------------------------------

MSG_KINDS = {
  'std'  : ( TestReq24,  TestResp24 ),
  'wide' : ( WideReq104, WideResp72 ),
}

@pytest.mark.parametrize(
  'ncols, nrows, req_t, resp_t, max_infl, in_order, phit, lats, kind',
  [
    # Degenerate 1x1 and 1D strips
    ( 1, 1, None,        None,    2, False, None, [ 1 ],          'std'  ),
    ( 1, 1, None,        None,    2, True,  16,   [ 1 ],          'std'  ),
    ( 3, 1, None,        None,    4, True,  None, [ 8, 1, 4 ],    'std'  ),
    ( 1, 3, None,        None,    4, False, 16,   [ 8, 1, 4 ],    'std'  ),
    # Colocated 2x2 single-flit & multi-flit (OoO and strict ROB)
    ( 2, 2, None,        None,    4, False, None, [ 12,1,8,2 ],   'std'  ),
    ( 2, 2, None,        None,    4, True,  None, [ 12,1,8,2 ],   'std'  ),
    ( 2, 2, None,        None,    4, False, 16,   [ 12,1,8,2 ],   'std'  ),
    ( 2, 2, None,        None,    4, True,  16,   [ 12,1,8,2 ],   'std'  ),
    # Disjoint placement: 3 compute tiles -> 1 corner memory controller
    ( 2, 2, (0,1,2),     (3,),    4, True,  None, [ 3 ],          'std'  ),
    ( 2, 2, (0,1,2),     (3,),    4, True,  16,   [ 3 ],          'std'  ),
    # Disjoint 3x2: 4 edge compute tiles -> 2 center memory banks
    ( 3, 2, (0,2,3,5),   (1,4),   4, False, None, [ 12, 1 ],      'std'  ),
    ( 3, 2, (0,2,3,5),   (1,4),   4, True,  16,   [ 12, 1 ],      'std'  ),
    # Asymmetric wide payloads (104b req vs 72b resp): sflit & 32b mflit
    ( 2, 2, (0,2),       (1,3),   4, False, None, [ 6, 1 ],       'wide' ),
    ( 2, 2, (0,2),       (1,3),   4, True,  32,   [ 8, 1 ],       'wide' ),
  ],
)
def test_directed_mesh(
  ncols, nrows, req_t, resp_t, max_infl, in_order,
  phit, lats, kind, cmdline_opts
):
  ReqT, RespT = MSG_KINDS[ kind ]
  nterm       = ncols * nrows
  num_req     = nterm if req_t  is None else len( req_t  )
  num_resp    = nterm if resp_t is None else len( resp_t )
  nreqs       = 6

  src_msgs  = [ [] for _ in range( num_req ) ]
  sink_msgs = [ [] for _ in range( num_req ) ]
  for i in range( num_req ):
    for k in range( nreqs ):
      bank   = ( i + k ) % num_resp
      tag    = ( ( i << 4 ) | ( k % 4 ) ) & 0xff
      rq, rp = mk_req_resp( ReqT, RespT, tag, bank, i * 16 + k )
      src_msgs[i].append( rq )
      sink_msgs[i].append( rp )

  th = MeshTestHarness(
    ReqT, RespT, ncols, nrows,
    src_msgs, sink_msgs, lats,
    req_terminals=req_t, resp_terminals=resp_t,
    max_in_flight=max_infl, in_order=in_order,
    phit_nbits=phit, sink_delay=1,
  )
  run_sim( th, cmdline_opts, max_cycles=1500 )

#-------------------------------------------------------------------------
# set_param overrides: channel latency, DORY routing, custom tag_field
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'phit_nbits, chl_lat, use_dory, custom_tag',
  [
    ( None, 2, False, False ),
    ( None, 1, True,  False ),
    ( None, 1, True,  True  ),
    ( 16,   2, False, True  ),
  ],
)
def test_mesh_set_param_overrides( phit_nbits, chl_lat, use_dory,
                                   custom_tag, cmdline_opts ):
  ReqT  = CustomTagReq24  if custom_tag else TestReq24
  RespT = CustomTagResp24 if custom_tag else TestResp24
  tag_f = 'txn_id'        if custom_tag else 'opaque'
  lats  = [ 10, 1 ]

  src_msgs  = [ [] for _ in range( 2 ) ]
  sink_msgs = [ [] for _ in range( 2 ) ]
  for i in range( 2 ):
    for k in range( 6 ):
      bank   = k % 2
      tag    = ( 0x40 + i * 16 + k ) & 0xff
      rq, rp = mk_req_resp( ReqT, RespT, tag, bank, i * 8 + k )
      src_msgs[i].append( rq )
      sink_msgs[i].append( rp )

  th = MeshTestHarness(
    ReqT, RespT, ncols=2, nrows=2,
    src_msgs=src_msgs, sink_msgs=sink_msgs, bank_latencies=lats,
    req_terminals=( 0, 3 ), resp_terminals=( 1, 2 ),
    max_in_flight=4, in_order=True,
    phit_nbits=phit_nbits, tag_field=tag_f,
  )
  th.set_param( 'top.dut.net.channels*.construct', latency=chl_lat )
  if use_dory:
    th.set_param( 'top.dut.net.routers*.construct',
                  RouteUnitType=DORYMeshRouteUnitRTL )
  if custom_tag:
    th.set_param( 'top.dut.req_adapters*.construct',  tag_field=tag_f )
    th.set_param( 'top.dut.resp_adapters*.construct', tag_field=tag_f )

  run_sim( th, cmdline_opts, max_cycles=1500 )

#-------------------------------------------------------------------------
# Saturated protocol- & reorder-deadlock-freedom stress test
#-------------------------------------------------------------------------
# All 4 colocated tiles send bursts across all 4 banks under minimum
# credit_line=1, pipelined channels (latency=1), heterogeneous responder
# latencies, heavy sink backpressure, and in_order=True (ROB).

@pytest.mark.parametrize( 'phit_nbits', [ None, 16 ] )
def test_saturated_protocol_deadlock_freedom( phit_nbits, cmdline_opts ):
  lats      = [ 10, 1, 6, 2 ]
  src_msgs  = [ [] for _ in range( 4 ) ]
  sink_msgs = [ [] for _ in range( 4 ) ]

  for i in range( 4 ):
    for k in range( 12 ):
      bank   = ( i + k ) % 4
      tag    = ( ( i << 5 ) | k ) & 0xff
      rq, rp = mk_req_resp( TestReq24, TestResp24, tag, bank, i * 16 + k )
      src_msgs[i].append( rq )
      sink_msgs[i].append( rp )

  th = MeshTestHarness(
    TestReq24, TestResp24, ncols=2, nrows=2,
    src_msgs=src_msgs, sink_msgs=sink_msgs, bank_latencies=lats,
    max_in_flight=4, in_order=True,
    phit_nbits=phit_nbits, credit_line=1,
    sink_delay=3,
  )
  th.set_param( 'top.dut.net.channels*.construct', latency=1 )
  run_sim( th, cmdline_opts, max_cycles=3000 )

#-------------------------------------------------------------------------
# Proof of heterogeneous-latency OoO arrival vs. ROB strict FIFO on mesh
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'phit_nbits', [ None, 16 ] )
@pytest.mark.parametrize( 'in_order',   [ False, True ] )
def test_mesh_heterogeneous_reordering( in_order, phit_nbits,
                                        cmdline_opts ):
  lats    = [ 14, 1 ]
  resp_fn = mk_resp_from_req( TestReq24, TestResp24, 'opaque' )
  reqs    = []
  exp     = []
  for k in range( 8 ):
    bank   = k % 2
    tag    = 0xb0 + k
    rq, rp = mk_req_resp( TestReq24, TestResp24, tag, bank, k )
    reqs.append( rq )
    exp.append( rp )

  class MeshOrderHarness( Component ):
    def construct( s ):
      s.src  = TestSource( TestReq24, reqs )
      s.sink = CaptureSink( TestResp24, len( exp ) )
      s.dut  = ReqRespMeshRTL(
        TestReq24, TestResp24, ncols=2, nrows=2,
        req_terminals=( 0, ), resp_terminals=( 1, 3 ),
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

  th = MeshOrderHarness()
  run_sim( th, cmdline_opts, max_cycles=800 )

  got = th.sink.captured
  assert len( got ) == len( exp )
  if in_order:
    assert got == exp
  else:
    assert got != exp
    assert sorted( got, key=lambda m: int( m.to_bits() ) ) == \
           sorted( exp, key=lambda m: int( m.to_bits() ) )

#-------------------------------------------------------------------------
# Hypothesis property-based random test
#-------------------------------------------------------------------------

@st.composite
def mesh_strategy( draw ):
  ncols, nrows = draw( st.sampled_from([
    ( 1, 1 ), ( 2, 1 ), ( 1, 2 ), ( 2, 2 ), ( 3, 2 ),
  ]))
  nterm     = ncols * nrows
  colocated = draw( st.booleans() ) if nterm > 1 else True
  if colocated:
    req_t  = None
    resp_t = None
    nreq   = nterm
    nresp  = nterm
  else:
    all_t  = list( range( nterm ) )
    nreq   = draw( st.integers( 1, min( 4, nterm ) ) )
    nresp  = draw( st.integers( 1, min( 4, nterm ) ) )
    req_t  = tuple( draw( st.permutations( all_t ) )[ :nreq  ] )
    resp_t = tuple( draw( st.permutations( all_t ) )[ :nresp ] )

  max_infl    = draw( st.sampled_from([ 1, 2, 4 ]) )
  in_order    = draw( st.booleans() )
  phit_nbits  = draw( st.sampled_from([ None, 16 ]) )
  credit_line = draw( st.sampled_from([ 1, 2 ]) )
  chl_lat     = draw( st.sampled_from([ 0, 1 ]) )
  sink_delay  = draw( st.integers( 0, 2 ) )
  lats        = [ draw( st.integers( 1, 8 ) ) for _ in range( nresp ) ]
  nreqs       = draw( st.integers( 2, 6 ) )

  src_msgs  = []
  sink_msgs = []
  for _ in range( nreq ):
    rqs = []
    rps = []
    for _ in range( nreqs ):
      tag  = draw( st.integers( 0, 255 ) )
      bank = draw( st.integers( 0, nresp - 1 ) )
      seq  = draw( st.integers( 0, 63 ) )
      rq, rp = mk_req_resp( TestReq24, TestResp24, tag, bank, seq )
      rqs.append( rq )
      rps.append( rp )
    src_msgs.append( rqs )
    sink_msgs.append( rps )

  return (
    ncols, nrows, req_t, resp_t, max_infl, in_order, phit_nbits,
    credit_line, chl_lat, lats, sink_delay, src_msgs, sink_msgs,
  )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 4 if os.environ.get( 'CI' ) else 12,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=mesh_strategy() )
def test_hypothesis_reqresp_mesh( cfg, cmdline_opts ):
  ( ncols, nrows, req_t, resp_t, max_infl, in_order, phit_nbits,
    credit_line, chl_lat, lats, sink_delay, src_msgs, sink_msgs ) = cfg

  th = MeshTestHarness(
    TestReq24, TestResp24, ncols, nrows,
    src_msgs, sink_msgs, lats,
    req_terminals=req_t, resp_terminals=resp_t,
    max_in_flight=max_infl, in_order=in_order,
    phit_nbits=phit_nbits, credit_line=credit_line,
    sink_delay=sink_delay,
  )
  if ncols * nrows > 1:
    th.set_param( 'top.dut.net.channels*.construct', latency=chl_lat )
  run_sim( th, cmdline_opts, max_cycles=2500 )
