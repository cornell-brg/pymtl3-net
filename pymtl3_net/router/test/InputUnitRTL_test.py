"""
==========================================================================
InputUnitRTL_test.py
==========================================================================
Test cases for InputUnitRTL.

Author: Yanghui Ou
  Date: Mar 24, 2019; Dec 5, 2026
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
from pymtl3.stdlib.test_utils import TestVectorSimulator

from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.router.InputUnitRTL import InputUnitRTL

from .InputUnitCL_test import InputUnitCL_Tests as BaseTests

#-------------------------------------------------------------------------
# TestVectorSimulator test
#-------------------------------------------------------------------------

def run_tv_test( dut, test_vectors, cmdline_opts ):

  # Define input/output functions

  def tv_in( dut, tv ):
    dut.recv.val  @= tv[0]
    dut.recv.msg  @= tv[2]
    dut.send.rdy  @= tv[3]

  def tv_out( dut, tv ):
    if tv[1] != '?': assert dut.recv.rdy == tv[1]
    if tv[4] != '?': assert dut.send.val == tv[4]
    if tv[5] != '?': assert dut.send.msg == tv[5]

  # Run the test

  sim = TestVectorSimulator( dut, test_vectors, tv_in, tv_out )
  sim.run_test( cmdline_opts )

def test_pipe_Bits( cmdline_opts ):

  run_tv_test( InputUnitRTL( Bits32 ), [
    #  enq.val  enq.rdy  enq.msg   deq.rdy  deq.val deq.msg
    [   1,      1,       123,      0,       0,      '?'  ],
    [   1,      1,       345,      0,       1,      123  ],
    [   0,      0,       567,      0,       1,      123  ],
    [   0,      0,       567,      1,       1,      123  ],
    [   0,      1,       567,      1,       1,      345  ],
    [   1,      1,       567,      0,       0,      '?'  ],
    [   1,      1,       0  ,      1,       1,      567  ],
    [   1,      1,       1  ,      1,       1,      0    ],
    [   1,      1,       2  ,      1,       1,      1    ],
    [   0,      1,       2  ,      1,       1,      2    ],
  ], cmdline_opts )

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, src_msgs, sink_msgs ):

    s.src  = TestSrcRTL  ( MsgType, src_msgs )
    s.dut  = InputUnitRTL( MsgType )
    s.sink = TestSinkRTL ( MsgType, sink_msgs )

    # Connections
    s.src.send //= s.dut.recv
    s.dut.send //= s.sink.recv

  def done( s ):
    return s.src.done() and s.sink.done()

  def line_trace( s ):
    return "{} >>> {} >>> {}".format(
      s.src.line_trace(),
      s.dut.line_trace(),
      s.sink.line_trace(),
    )

#-------------------------------------------------------------------------
# Test cases
#-------------------------------------------------------------------------

class InputUnitRTL_Tests( BaseTests ):

  @classmethod
  def setup_class( cls ):
    cls.TestHarness = TestHarness
    cls.qtypes      = [ NormalQueueRTL, BypassQueueRTL, PipeQueueRTL ]

  def test_normal2_simple( s, cmdline_opts ):
    test_msgs = [ b16( 4 ), b16( 1 ), b16( 2 ), b16( 3 ) ]
    th        = s.TestHarness( Bits16, test_msgs, test_msgs )
    run_sim( th, cmdline_opts )

  @pytest.mark.parametrize( 'qtype,num_entries', [
    ( NormalQueueRTL, 1 ),
    ( NormalQueueRTL, 4 ),
    ( BypassQueueRTL, 4 ),
    ( PipeQueueRTL,   4 ),
  ] )
  def test_custom_num_entries( s, qtype, num_entries, cmdline_opts ):
    test_msgs = [ b16( i + 10 ) for i in range( 8 ) ]
    th        = s.TestHarness( Bits16, test_msgs, test_msgs )
    th.set_param( 'top.dut.construct', QueueType=qtype )
    th.set_param( 'top.dut.queue.construct', num_entries=num_entries )
    th.set_param( 'top.sink.construct', initial_delay=4, interval_delay=1 )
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
