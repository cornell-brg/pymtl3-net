"""
==========================================================================
OutputUnitRTL_test.py
==========================================================================
Test cases for OutputUnitRTL.

Author : Yanghui Ou, Cheng Tan
  Date : June 22, 2019; Dec 5, 2026
"""
import os
import hypothesis
import pytest
from hypothesis import strategies as st

from pymtl3 import *
from pymtl3.datatypes import strategies as pst
from pymtl3.stdlib.stream.queues import (
  BypassQueueRTL,
  NormalQueueRTL,
  PipeQueueRTL,
)
from pymtl3.stdlib.stream.SinkRTL import SinkRTL as TestSinkRTL
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL
from pymtl3.stdlib.test_utils import config_model_with_cmdline_opts
from pymtl3.stdlib.test_utils.test_helpers import finalize_verilator

from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.router.OutputUnitRTL import OutputUnitRTL

from .OutputUnitCL_test import OutputUnitCL_Tests as BaseTests

#-------------------------------------------------------------------------
# Test BitStruct
#-------------------------------------------------------------------------

@bitstruct
class DummyPkt:
  src     : Bits4
  dst     : Bits4
  payload : Bits16

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, src_msgs, sink_msgs ):

    s.src  = TestSrcRTL   ( MsgType, src_msgs )
    s.dut  = OutputUnitRTL( MsgType )
    s.sink = TestSinkRTL  ( MsgType, sink_msgs )

    # Connections
    s.src.send  //= s.dut.recv
    s.dut.send  //= s.sink.recv

  def done( s ):
    return s.src.done() and s.sink.done()

  def line_trace( s ):
    return "{}>{}>{}".format(
      s.src.line_trace(),
      s.dut.line_trace(),
      s.sink.line_trace()
    )

#-------------------------------------------------------------------------
# Direct data-gating tests
#-------------------------------------------------------------------------

def test_data_gating_no_queue( cmdline_opts ):
  dut = OutputUnitRTL( Bits32, QueueType=None, data_gating=True )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  try:
    dut.apply( DefaultPassGroup( linetrace=True ) )
    dut.sim_reset()

    # Inactive: recv.val == 0 -> send.msg must be gated to 0
    dut.recv.val @= 0
    dut.recv.msg @= 0xdeadbeef
    dut.send.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 0
    assert dut.send.msg == 0
    assert dut.recv.rdy == 1
    dut.sim_tick()

    # Active under backpressure: send.val == 1, send.rdy == 0 -> no gating
    dut.recv.val @= 1
    dut.recv.msg @= 0xfaceb00c
    dut.send.rdy @= 0
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0xfaceb00c
    assert dut.recv.rdy == 0
    dut.sim_tick()

    # Active and ready: passes through
    dut.send.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0xfaceb00c
    assert dut.recv.rdy == 1
    dut.sim_tick()
  finally:
    finalize_verilator( dut )

def test_data_gating_disabled_no_queue( cmdline_opts ):
  dut = OutputUnitRTL( Bits32, QueueType=None, data_gating=False )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  try:
    dut.apply( DefaultPassGroup( linetrace=True ) )
    dut.sim_reset()

    dut.recv.val @= 0
    dut.recv.msg @= 0xdeadbeef
    dut.send.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 0
    assert dut.send.msg == 0xdeadbeef
    dut.sim_tick()
  finally:
    finalize_verilator( dut )

def test_data_gating_with_queue( cmdline_opts ):
  dut = OutputUnitRTL( Bits32, QueueType=NormalQueueRTL,
                       data_gating=True )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  try:
    dut.apply( DefaultPassGroup( linetrace=True ) )
    dut.sim_reset()

    # Empty queue: send.val == 0 -> send.msg must be gated to 0
    dut.recv.val @= 1
    dut.recv.msg @= 0x12345678
    dut.send.rdy @= 0
    dut.sim_eval_combinational()
    assert dut.send.val == 0
    assert dut.send.msg == 0
    dut.sim_tick()

    # Queue non-empty, send.rdy == 0 -> send.val == 1, msg == 0x12345678
    dut.recv.val @= 0
    dut.recv.msg @= 0
    dut.send.rdy @= 0
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0x12345678
    dut.sim_tick()

    # Dequeue
    dut.send.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0x12345678
    dut.sim_tick()

    # Empty again -> gated back to 0 even though RF still holds 0x12345678
    dut.send.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 0
    assert dut.send.msg == 0
    dut.sim_tick()
  finally:
    finalize_verilator( dut )

@pytest.mark.parametrize( 'qtype', [ None, NormalQueueRTL ] )
def test_data_gating_bitstruct( qtype, cmdline_opts ):
  pkts = [
    DummyPkt( 1, 2, 0xaaaa ),
    DummyPkt( 3, 4, 0xbbbb ),
    DummyPkt( 5, 6, 0xcccc ),
  ]
  th = TestHarness( DummyPkt, pkts, pkts )
  th.set_param( 'top.dut.construct', QueueType=qtype, data_gating=True )
  th.set_param( 'top.sink.construct', initial_delay=3, interval_delay=1 )
  run_sim( th, cmdline_opts )

#-------------------------------------------------------------------------
# Test cases
#-------------------------------------------------------------------------

class OutputUnitRTL_Tests( BaseTests ):

  @classmethod
  def setup_class( cls ):
    cls.TestHarness = TestHarness
    cls.qtypes      = [ NormalQueueRTL, PipeQueueRTL, BypassQueueRTL ]

  def test_normal2_simple( s, cmdline_opts ):
    test_msgs = [ b16( 4 ), b16( 1 ), b16( 2 ), b16( 3 ) ]
    th        = s.TestHarness( Bits16, test_msgs, test_msgs )
    run_sim( th, cmdline_opts )

  @pytest.mark.parametrize( 'qtype,num_entries,data_gating', [
    ( None,           None, False ),
    ( None,           None, True  ),
    ( NormalQueueRTL, 1,    True  ),
    ( NormalQueueRTL, 4,    False ),
    ( PipeQueueRTL,   4,    True  ),
    ( BypassQueueRTL, 4,    True  ),
  ] )
  def test_configs( s, qtype, num_entries, data_gating, cmdline_opts ):
    test_msgs = [ b16( i + 10 ) for i in range( 8 ) ]
    th        = s.TestHarness( Bits16, test_msgs, test_msgs )
    th.set_param( 'top.dut.construct',
                  QueueType=qtype, data_gating=data_gating )
    if qtype is not None:
      th.set_param( 'top.dut.queue.construct', num_entries=num_entries )
    th.set_param( 'top.sink.construct', initial_delay=3, interval_delay=1 )
    run_sim( th, cmdline_opts )

  def test_hypothesis( s, cmdline_opts ):
    max_ex = 5 if ( 'CI' in os.environ or
                    cmdline_opts['test_verilog'] ) else 50
    @hypothesis.settings(
      deadline=None,
      max_examples=max_ex,
      suppress_health_check=[ hypothesis.HealthCheck.function_scoped_fixture ],
    )
    @hypothesis.given(
      qsize     = st.integers(1, 16),
      dwid      = st.integers(1, 32),
      sink_init = st.integers(0, 20),
      qtype     = st.sampled_from( s.qtypes ),
      test_msgs = st.data(),
    )
    def actual_test( dwid, qsize, qtype, sink_init, test_msgs ):
      msgs = test_msgs.draw(
        st.lists( pst.bits( dwid ), min_size=1, max_size=100 )
      )
      th = s.TestHarness( mk_bits( dwid ), msgs, msgs )
      th.set_param( "top.sink.construct", initial_delay=sink_init )
      th.set_param( "top.dut.construct", QueueType=qtype )
      th.set_param( "top.dut.queue.construct", num_entries=qsize )
      run_sim( th, cmdline_opts, max_cycles=5000 )
    actual_test()
