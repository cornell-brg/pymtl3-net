"""
==========================================================================
CreditIfc_test.py
==========================================================================
Tests for credit-based RTL interfaces and stream adapters.

Author : Yanghui Ou
  Date : June 10, 2019; Dec 6, 2026
"""
import pytest
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL
from pymtl3.stdlib.stream.queues import NormalQueueRTL
from pymtl3.stdlib.test_utils.test_helpers import (
  config_model_with_cmdline_opts,
  finalize_verilator,
)

from pymtl3_net.ocnlib.ifcs.packets import mk_generic_pkt
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL as TestNetSinkRTL
from pymtl3_net.ocnlib.utils import run_sim

from .CreditIfc import CreditRecvRTL2SendRTL, RecvRTL2CreditSendRTL

#-------------------------------------------------------------------------
# CreditAdapterPair
#-------------------------------------------------------------------------

class CreditAdapterPair( Component ):

  def construct( s, Type, vc=2, credit_line=2 ):
    s.recv = [ RecvIfcRTL( Type ) for _ in range( vc ) ]
    s.send = SendIfcRTL( Type )

    s.src_adapter  = RecvRTL2CreditSendRTL( Type, vc=vc,
                                            credit_line=credit_line )
    s.sink_adapter = CreditRecvRTL2SendRTL( Type, vc=vc,
                                            credit_line=credit_line,
                                            QType=NormalQueueRTL )

    for i in range( vc ):
      s.recv[i] //= s.src_adapter.recv[i]
    s.src_adapter.send  //= s.sink_adapter.recv
    s.sink_adapter.send //= s.send

  def line_trace( s ):
    return f'{s.src_adapter.line_trace()} > {s.sink_adapter.line_trace()}'

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, Type, src_msgs, sink_msgs, vc=2, credit_line=2 ):
    s.srcs = [ TestSrcRTL( Type, src_msgs[i] ) for i in range( vc ) ]
    s.dut  = CreditAdapterPair( Type, vc=vc, credit_line=credit_line )
    s.sink = TestNetSinkRTL( Type, sink_msgs )

    for i in range( vc ):
      s.srcs[i].send //= s.dut.recv[i]
    s.dut.send //= s.sink.recv

  def line_trace( s ):
    srcs = '|'.join([ src.line_trace() for src in s.srcs ])
    return f'{srcs} > {s.dut.line_trace()} > {s.sink.line_trace()}'

  def done( s ):
    return all( src.done() for src in s.srcs ) and s.sink.done()

#-------------------------------------------------------------------------
# Test cases
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'vc, credit_line', [
  ( 1, 1 ),
  ( 1, 2 ),
  ( 2, 1 ),
  ( 2, 2 ),
  ( 4, 2 ),
  ( 4, 4 ),
])
def test_opaque_bits( vc, credit_line, cmdline_opts ):
  src_msgs  = [
    [ b32( 0x1000 * ( i + 1 ) + j ) for j in range( 6 ) ]
    for i in range( vc )
  ]
  sink_msgs = [ m for ch in src_msgs for m in ch ]
  th = TestHarness( Bits32, src_msgs, sink_msgs,
                    vc=vc, credit_line=credit_line )
  run_sim( th, cmdline_opts, max_cycles=200 )

@pytest.mark.parametrize( 'vc, credit_line', [
  ( 1, 2 ),
  ( 2, 2 ),
  ( 4, 2 ),
])
def test_backpressure( vc, credit_line, cmdline_opts ):
  src_msgs  = [
    [ b32( 0x2000 * ( i + 1 ) + j ) for j in range( 5 ) ]
    for i in range( vc )
  ]
  sink_msgs = [ m for ch in src_msgs for m in ch ]
  th = TestHarness( Bits32, src_msgs, sink_msgs,
                    vc=vc, credit_line=credit_line )
  th.set_param( 'top.sink.construct', initial_delay=15, interval_delay=2 )
  run_sim( th, cmdline_opts, max_cycles=300 )

def test_bitstruct_pkt( cmdline_opts ):
  Pkt      = mk_generic_pkt( vc=2, payload_nbits=32 )
  vc0_msgs = [
    Pkt( 0, 1, 0x04, 0, 0xdeadbabe ),
    Pkt( 0, 3, 0x03, 0, 0xdeadface ),
    Pkt( 0, 3, 0x05, 0, 0x12345678 ),
  ]
  vc1_msgs = [
    Pkt( 0, 2, 0x02, 1, 0xfaceb00c ),
    Pkt( 0, 3, 0x06, 1, 0xcafebabe ),
  ]
  th = TestHarness( Pkt, [ vc0_msgs, vc1_msgs ], vc0_msgs + vc1_msgs,
                    vc=2, credit_line=2 )
  th.set_param( 'top.sink.construct', initial_delay=10, interval_delay=1 )
  run_sim( th, cmdline_opts, max_cycles=200 )

def test_send_msg_stable_on_stall( cmdline_opts ):
  dut = CreditRecvRTL2SendRTL( Bits32, vc=2, credit_line=2 )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, duts=[] )
  try:
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()

    # Enqueue one flit into VC 0 and one into VC 1 while sink stalls.
    dut.send.rdy @= 0
    dut.recv.en  @= b2( 0b01 )
    dut.recv.msg @= b32( 0xaaaaaaaa )
    dut.sim_tick()

    dut.recv.en  @= b2( 0b10 )
    dut.recv.msg @= b32( 0xbbbbbbbb )
    dut.sim_tick()

    dut.recv.en  @= b2( 0b00 )
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    held_msg = int( dut.send.msg )

    # Verify send.val and send.msg stay constant across stalled cycles.
    for _ in range( 5 ):
      dut.sim_tick()
      dut.sim_eval_combinational()
      assert dut.send.val == 1
      assert int( dut.send.msg ) == held_msg

    # Drain both flits once sink becomes ready.
    received = []
    dut.send.rdy @= 1
    for _ in range( 4 ):
      dut.sim_eval_combinational()
      if dut.send.val:
        received.append( int( dut.send.msg ) )
      dut.sim_tick()

    assert sorted( received ) == [ 0xaaaaaaaa, 0xbbbbbbbb ]
  finally:
    finalize_verilator( dut )
