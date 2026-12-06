#=========================================================================
# ChannelRTL_test.py
#=========================================================================
# Test for ChannelRTL using Source and Sink
#
# Author : Cheng Tan, Yanghui Ou
#   Date : Feb 23, 2019; Dec 5, 2026

import pytest

from pymtl3_net.channel.ChannelRTL import ChannelRTL
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3 import *
from pymtl3.stdlib.stream.queues import NormalQueueRTL
from pymtl3.stdlib.stream.SinkRTL import SinkRTL as TestSinkRTL
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, src_msgs, sink_msgs ):

    s.src  = TestSrcRTL ( MsgType, src_msgs  )
    s.sink = TestSinkRTL( MsgType, sink_msgs )
    s.dut  = ChannelRTL( MsgType )

    # Connections
    s.src.send //= s.dut.recv
    s.dut.send //= s.sink.recv

  def done( s ):
    return s.src.done() and s.sink.done()

  def line_trace( s ):
    return s.src.line_trace() + "-> | " + s.dut.line_trace() + \
                               " | -> " + s.sink.line_trace()

#-------------------------------------------------------------------------
# Test cases
#-------------------------------------------------------------------------

test_msgs = [ b16(4), b16(1), b16(2), b16(3) ]

def test_passthrough( cmdline_opts ):
  th = TestHarness( Bits16, test_msgs, test_msgs )
  run_sim( th, cmdline_opts )

def test_normal1_simple( cmdline_opts ):
  th = TestHarness( Bits16, test_msgs, test_msgs )
  th.set_param( "top.dut.construct", latency=1 )
  run_sim( th, cmdline_opts )

def test_normal2_simple( cmdline_opts ):
  th = TestHarness( Bits16, test_msgs, test_msgs )
  th.set_param( "top.dut.construct", latency=2 )
  run_sim( th, cmdline_opts )

def test_normal2_backpressure( cmdline_opts ):
  th = TestHarness( Bits16, test_msgs, test_msgs )
  th.set_param( "top.dut.construct", latency=2 )
  th.set_param( "top.sink.construct", initial_delay=5, interval_delay=2 )
  run_sim( th, cmdline_opts )

