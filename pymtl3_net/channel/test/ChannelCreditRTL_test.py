"""
==========================================================================
ChannelCreditRTL_test.py
==========================================================================
Tests for ChannelCreditRTL pipelined credit-based channel.

Author : Yanghui Ou
  Date : Dec 18, 2026
"""
import pytest
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL
from pymtl3.stdlib.stream.SinkRTL import SinkRTL as TestSinkRTL
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL

from pymtl3_net.ocnlib.ifcs.CreditIfc import RecvRTL2CreditSendRTL
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.router.InputUnitCreditRTL import InputUnitCreditRTL

from ..ChannelCreditRTL import ChannelCreditRTL

#-------------------------------------------------------------------------
# CreditChannelLink
#-------------------------------------------------------------------------

class CreditChannelLink( Component ):

  def construct( s, Type, vc=2, credit_line=2, latency=0 ):
    s.recv = [ RecvIfcRTL( Type ) for _ in range( vc ) ]
    s.send = [ SendIfcRTL( Type ) for _ in range( vc ) ]

    s.tx  = RecvRTL2CreditSendRTL( Type, vc=vc, credit_line=credit_line )
    s.chl = ChannelCreditRTL     ( Type, vc=vc, latency=latency )
    s.rx  = InputUnitCreditRTL   ( Type, vc=vc, credit_line=credit_line )

    for i in range( vc ):
      s.recv[i]    //= s.tx.recv[i]
      s.rx.send[i] //= s.send[i]

    s.tx.send  //= s.chl.recv
    s.chl.send //= s.rx.recv

  def line_trace( s ):
    return f'{s.tx.line_trace()} > {s.chl.line_trace()} > {s.rx.line_trace()}'

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, Type, src_msgs, sink_msgs, vc=2, credit_line=2,
                 latency=0 ):
    s.srcs  = [ TestSrcRTL ( Type, src_msgs[i]  ) for i in range( vc ) ]
    s.dut   = CreditChannelLink( Type, vc=vc, credit_line=credit_line,
                                 latency=latency )
    s.sinks = [ TestSinkRTL( Type, sink_msgs[i] ) for i in range( vc ) ]

    for i in range( vc ):
      s.srcs[i].send //= s.dut.recv[i]
      s.dut.send[i]  //= s.sinks[i].recv

  def done( s ):
    return ( all( src.done()  for src  in s.srcs  ) and
             all( sink.done() for sink in s.sinks ) )

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Test cases
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'vc, credit_line, latency', [
  ( 1, 2, 0 ),
  ( 1, 2, 1 ),
  ( 1, 4, 2 ),
  ( 2, 2, 0 ),
  ( 2, 2, 1 ),
  ( 2, 2, 2 ),
  ( 2, 4, 3 ),
  ( 4, 2, 1 ),
  ( 4, 4, 2 ),
])
def test_credit_channel( vc, credit_line, latency, cmdline_opts ):
  msgs = [
    [ b32( 0x100 * ( i + 1 ) + j ) for j in range( 8 ) ]
    for i in range( vc )
  ]
  th = TestHarness( Bits32, msgs, msgs, vc=vc, credit_line=credit_line,
                    latency=latency )
  run_sim( th, cmdline_opts, max_cycles=300 )

@pytest.mark.parametrize( 'latency', [ 0, 1, 2 ] )
def test_credit_channel_backpressure( latency, cmdline_opts ):
  msgs = [
    [ b32( 0xa000 + j ) for j in range( 8 ) ],
    [ b32( 0xb000 + j ) for j in range( 8 ) ],
  ]
  th = TestHarness( Bits32, msgs, msgs, vc=2, credit_line=2,
                    latency=latency )
  th.set_param( 'top.sinks[0].construct', initial_delay=15, interval_delay=3 )
  th.set_param( 'top.sinks[1].construct', initial_delay=3,  interval_delay=1 )
  run_sim( th, cmdline_opts, max_cycles=300 )

def test_credit_channel_latency_cycles( cmdline_opts ):
  msgs   = [ [ b32( 0xdeadbeef ) ], [] ]
  cycles = {}
  for lat in ( 0, 1, 2 ):
    th = TestHarness( Bits32, msgs, msgs, vc=2, credit_line=2, latency=lat )
    run_sim( th, cmdline_opts, max_cycles=50 )
    cycles[ lat ] = th.sim_cycle_count()

  assert cycles[1] - cycles[0] == 1
  assert cycles[2] - cycles[0] == 2
