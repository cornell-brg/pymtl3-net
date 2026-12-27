"""
==========================================================================
DTRBflyRouteUnitRTL_test.py
==========================================================================
Unit tests for non-destructive stage-indexed destination tag routing in
DTRBflyRouteUnitRTL.

Author : Yanghui Ou
  Date : Dec 26, 2026
"""
import pytest

from pymtl3 import *
from pymtl3.stdlib.stream import SourceRTL, SinkRTL
from pymtl3.stdlib.test_utils.test_helpers import (
  config_model_with_cmdline_opts,
  finalize_verilator,
)

from pymtl3_net.bflynet.DTRBflyRouteUnitRTL import DTRBflyRouteUnitRTL
from pymtl3_net.ocnlib.ifcs.packets import encode_bfly_dst, mk_bfly_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_bfly_pos
from pymtl3_net.ocnlib.utils import run_sim

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, k_ary, n_fly, stage, src_msgs, sink_msgs,
                 src_interval=0, sink_interval=0 ):

    BflyPos   = mk_bfly_pos( k_ary, n_fly )
    s.dut     = DTRBflyRouteUnitRTL( MsgType, BflyPos, k_ary, n_fly=n_fly )
    s.dut.pos //= BflyPos( 0, stage )

    s.src   = SourceRTL( MsgType, src_msgs, 0, src_interval )
    s.sinks = [ SinkRTL( MsgType, sink_msgs[i], 0, sink_interval )
                for i in range( k_ary ) ]

    s.src.send //= s.dut.recv
    for i in range( k_ary ):
      s.dut.send[i] //= s.sinks[i].recv

  def done( s ):
    return s.src.done() and all( sink.done() for sink in s.sinks )

  def line_trace( s ):
    sinks_str = '|'.join( [ x.line_trace() for x in s.sinks ] )
    return f'{s.src.line_trace()} -> | {s.dut.line_trace()} | -> {sinks_str}'

#-------------------------------------------------------------------------
# Stage-indexed routing and dst preservation tests
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'k_ary, n_fly, stage',
  [
    ( 2, 1, 0 ),
    ( 4, 1, 0 ),
    ( 2, 3, 0 ),
    ( 2, 3, 1 ),
    ( 2, 3, 2 ),
    ( 4, 2, 0 ),
    ( 4, 2, 1 ),
    ( 3, 3, 0 ),
    ( 3, 3, 1 ),
    ( 3, 3, 2 ),
    ( 5, 2, 0 ),
    ( 5, 2, 1 ),
  ],
)
def test_stage_routing( k_ary, n_fly, stage, cmdline_opts ):
  PacketType = mk_bfly_pkt( k_ary, n_fly, opaque_nbits=4, payload_nbits=12 )
  num_terms  = k_ary ** n_fly
  stride     = k_ary ** ( n_fly - 1 - stage )

  src_pkts  = []
  sink_pkts = [ [] for _ in range( k_ary ) ]

  for dst_id in range( num_terms ):
    bf_dst  = encode_bfly_dst( k_ary, n_fly, dst_id )
    exp_dir = ( dst_id // stride ) % k_ary
    pkt     = PacketType( dst_id % num_terms, bf_dst, dst_id & 0xf,
                          0x100 + dst_id )
    src_pkts.append( pkt )
    # Full packet equality in SinkRTL verifies dst is NOT shifted/zeroed
    sink_pkts[exp_dir].append( pkt )

  th = TestHarness( PacketType, k_ary, n_fly, stage, src_pkts, sink_pkts )
  run_sim( th, cmdline_opts, max_cycles=200 )

#-------------------------------------------------------------------------
# Backpressure stream test
#-------------------------------------------------------------------------

def test_backpressure_stream( cmdline_opts ):
  k_ary, n_fly, stage = 3, 3, 1
  PacketType = mk_bfly_pkt( k_ary, n_fly, opaque_nbits=4, payload_nbits=12 )
  num_terms  = k_ary ** n_fly
  stride     = k_ary ** ( n_fly - 1 - stage )

  src_pkts  = []
  sink_pkts = [ [] for _ in range( k_ary ) ]

  for dst_id in range( num_terms ):
    bf_dst  = encode_bfly_dst( k_ary, n_fly, dst_id )
    exp_dir = ( dst_id // stride ) % k_ary
    pkt     = PacketType( 0, bf_dst, dst_id & 0xf, 0x200 + dst_id )
    src_pkts.append( pkt )
    sink_pkts[exp_dir].append( pkt )

  th = TestHarness( PacketType, k_ary, n_fly, stage, src_pkts, sink_pkts,
                    src_interval=0, sink_interval=3 )
  run_sim( th, cmdline_opts, max_cycles=400 )

#-------------------------------------------------------------------------
# Standalone recv.rdy and idle out-of-bounds safety test
#-------------------------------------------------------------------------

def test_standalone_recv_rdy_backpressure( cmdline_opts ):
  k_ary, n_fly = 3, 2
  BflyPos    = mk_bfly_pos( k_ary, n_fly )
  PacketType = mk_bfly_pkt( k_ary, n_fly, opaque_nbits=4, payload_nbits=12 )

  dut = DTRBflyRouteUnitRTL( PacketType, BflyPos, k_ary, n_fly=n_fly )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, duts=[] )
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()

  try:
    # Stage 0, dst_id = 5 -> base-3 digits (1, 2), so stage 0 picks port 1
    bf_dst = encode_bfly_dst( k_ary, n_fly, 5 )
    pkt    = PacketType( 2, bf_dst, 0xa, 0x321 )

    dut.pos      @= BflyPos( 0, 0 )
    dut.recv.val @= 1
    dut.recv.msg @= pkt

    # Port 1 blocked while ports 0 and 2 are ready -> recv.rdy MUST be 0
    dut.send[0].rdy @= 1
    dut.send[1].rdy @= 0
    dut.send[2].rdy @= 1
    dut.sim_eval_combinational()

    assert dut.send[0].val == 0
    assert dut.send[1].val == 1
    assert dut.send[2].val == 0
    assert dut.recv.rdy    == 0
    assert dut.send[1].msg == pkt

    # Only port 1 ready -> recv.rdy MUST be 1
    dut.send[0].rdy @= 0
    dut.send[1].rdy @= 1
    dut.send[2].rdy @= 0
    dut.sim_eval_combinational()

    assert dut.send[1].val == 1
    assert dut.recv.rdy    == 1
    assert dut.send[1].msg == pkt

    # Stage 1 selects digit 2 -> port 2
    dut.pos         @= BflyPos( 0, 1 )
    dut.send[0].rdy @= 1
    dut.send[1].rdy @= 1
    dut.send[2].rdy @= 0
    dut.sim_eval_combinational()

    assert dut.send[2].val == 1
    assert dut.recv.rdy    == 0
    assert dut.send[2].msg == pkt

    # Idle cycle with all-1s dst (digit 3 >= k_ary=3) must stay safe
    dut.recv.val    @= 0
    dut.recv.msg    @= PacketType( 0, Bits4(0xf), 0, 0 )
    dut.send[0].rdy @= 1
    dut.send[1].rdy @= 1
    dut.send[2].rdy @= 1
    dut.sim_eval_combinational()

    assert dut.send[0].val == 0
    assert dut.send[1].val == 0
    assert dut.send[2].val == 0

    dut.sim_tick()
  finally:
    finalize_verilator( dut )
