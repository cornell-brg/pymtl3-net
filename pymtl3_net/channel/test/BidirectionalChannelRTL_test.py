'''
==========================================================================
BidirectionalChannelRTL_test.py
==========================================================================
Unit tests for BidirectionalChannelRTL.

Author : Yanghui Ou
  Date : Dec 5, 2026
'''
import pytest

from pymtl3 import *
from pymtl3.stdlib.stream.queues import (
  BypassQueueRTL,
  NormalQueueRTL,
  PipeQueueRTL,
)
from pymtl3.stdlib.stream.SinkRTL import SinkRTL as TestSinkRTL
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL
from pymtl3.stdlib.test_utils import mk_test_case_table

from pymtl3_net.channel.BidirectionalChannelRTL import BidirectionalChannelRTL
from pymtl3_net.ocnlib.utils import run_sim

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, src_msgs, sink_msgs, latency=[0, 0],
                 QueueType=NormalQueueRTL ):

    s.srcs  = [ TestSrcRTL ( MsgType, src_msgs[i]  ) for i in range(2) ]
    s.dut   = BidirectionalChannelRTL( MsgType, latency=latency,
                                       QueueType=QueueType )
    s.sinks = [ TestSinkRTL( MsgType, sink_msgs[i] ) for i in range(2) ]

    for i in range(2):
      s.srcs[i].send //= s.dut.recv[i]
      s.dut.send[i]  //= s.sinks[i].recv

  def done( s ):
    return all( m.done() for m in s.srcs ) and all( m.done() for m in s.sinks )

  def line_trace( s ):
    return f'{s.srcs[0]}|{s.srcs[1]} > {s.dut} > {s.sinks[0]}|{s.sinks[1]}'

#-------------------------------------------------------------------------
# Test messages
#-------------------------------------------------------------------------

msgs_dir0 = [ b16(0x1001), b16(0x2002), b16(0x3003), b16(0x4004), b16(0x5005) ]
msgs_dir1 = [ b16(0xdead), b16(0xbeef), b16(0xcafe), b16(0xbabe), b16(0xf00d) ]

#-------------------------------------------------------------------------
# Test case table
#-------------------------------------------------------------------------

test_case_table = mk_test_case_table([
  (                 'latency  qtype           src_init src_intv sink_init sink_intv' ),
  [ 'lat_int_0',     0,       NormalQueueRTL, 0,       0,       0,        0          ],
  [ 'lat_int_1',     1,       NormalQueueRTL, 0,       0,       0,        0          ],
  [ 'lat_0_0',       [0, 0],  NormalQueueRTL, 0,       0,       0,        0          ],
  [ 'lat_1_1',       [1, 1],  NormalQueueRTL, 0,       0,       0,        0          ],
  [ 'lat_0_2',       [0, 2],  NormalQueueRTL, 0,       0,       0,        0          ],
  [ 'lat_2_1',       [2, 1],  NormalQueueRTL, 0,       0,       0,        0          ],
  [ 'lat_2_1_bp',    [2, 1],  NormalQueueRTL, 2,       1,       5,        3          ],
  [ 'lat_0_2_bp',    [0, 2],  NormalQueueRTL, 0,       2,       4,        2          ],
  [ 'lat_1_1_pipe',  [1, 1],  PipeQueueRTL,   1,       0,       3,        1          ],
  [ 'lat_1_1_byp',   [1, 1],  BypassQueueRTL, 1,       0,       3,        1          ],
])

@pytest.mark.parametrize( **test_case_table )
def test_bidirectional_channel( test_params, cmdline_opts ):
  msgs = [ msgs_dir0, msgs_dir1 ]
  th = TestHarness( Bits16, msgs, msgs,
                    latency=test_params.latency,
                    QueueType=test_params.qtype )
  th.set_param( 'top.srcs*.construct',
                initial_delay=test_params.src_init,
                interval_delay=test_params.src_intv )
  th.set_param( 'top.sinks*.construct',
                initial_delay=test_params.sink_init,
                interval_delay=test_params.sink_intv )
  run_sim( th, cmdline_opts )
