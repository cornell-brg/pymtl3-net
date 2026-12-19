"""
==========================================================================
InputOutputUnitCredit_test.py
==========================================================================
Composition tests for InputUnitCreditRTL and credit-gated
OutputUnitCreditRTL.

Author : Yanghui Ou
  Date : June 22, 2019; Dec 6, 2026
"""
import pytest
from pymtl3 import *
from pymtl3.stdlib.basic_rtl import Encoder, Mux
from pymtl3.stdlib.basic_rtl.arbiters import RoundRobinArbiterEn
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL
from pymtl3.stdlib.stream.SinkRTL import SinkRTL as TestSinkRTL
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL
from pymtl3.stdlib.test_utils.test_helpers import (
  config_model_with_cmdline_opts,
  finalize_verilator,
)

from pymtl3_net.ocnlib.utils import run_sim

from ..InputUnitCreditRTL import InputUnitCreditRTL
from ..OutputUnitCreditRTL import OutputUnitCreditRTL

#-------------------------------------------------------------------------
# CreditUnitPair
#-------------------------------------------------------------------------
# Mirrors the router pattern: credit-gated arbiter/mux feeding a
# zero-arbiter OutputUnitCreditRTL -> InputUnitCreditRTL credit link.

class CreditUnitPair( Component ):

  def construct( s, Type, vc=2, credit_line=2 ):
    s.recv = [ RecvIfcRTL( Type ) for _ in range( vc ) ]
    s.send = [ SendIfcRTL( Type ) for _ in range( vc ) ]

    s.output_unit = OutputUnitCreditRTL( Type, vc=vc,
                                         credit_line=credit_line )
    s.input_unit  = InputUnitCreditRTL ( Type, vc=vc,
                                         credit_line=credit_line )

    s.output_unit.send //= s.input_unit.recv
    for i in range( vc ):
      s.input_unit.send[i] //= s.send[i]

    if vc == 1:
      s.recv[0]           //= s.output_unit.recv
      s.output_unit.vc_en //= 1
    else:
      s.arbiter = RoundRobinArbiterEn( nreqs=vc )
      s.encoder = Encoder( in_nbits=vc, out_nbits=clog2( vc ) )
      s.mux     = Mux( Type, vc )

      s.arbiter.grants //= s.encoder.in_
      s.arbiter.grants //= s.output_unit.vc_en
      s.encoder.out    //= s.mux.sel
      s.mux.out        //= s.output_unit.recv.msg

      for i in range( vc ):
        s.recv[i].msg //= s.mux.in_[i]
        s.recv[i].rdy //= lambda: s.output_unit.recv.rdy & s.arbiter.grants[i]

      @update
      def up_arb_reqs():
        for i in range( vc ):
          s.arbiter.reqs[i] @= s.recv[i].val & s.output_unit.has_credit[i]

      @update
      def up_out_val():
        s.output_unit.recv.val @= s.arbiter.grants > 0

      @update
      def up_arb_en():
        s.arbiter.en @= s.output_unit.recv.val & s.output_unit.recv.rdy

  def line_trace( s ):
    return f'{s.output_unit.line_trace()} >>> {s.input_unit.line_trace()}'

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, Type, src_msgs, sink_msgs, vc=2, credit_line=2 ):
    s.srcs  = [ TestSrcRTL ( Type, src_msgs[i]  ) for i in range( vc ) ]
    s.dut   = CreditUnitPair( Type, vc=vc, credit_line=credit_line )
    s.sinks = [ TestSinkRTL( Type, sink_msgs[i] ) for i in range( vc ) ]

    for i in range( vc ):
      s.srcs[i].send //= s.dut.recv[i]
      s.dut.send[i]  //= s.sinks[i].recv

  def line_trace( s ):
    srcs  = '|'.join([ src.line_trace()  for src  in s.srcs  ])
    sinks = '|'.join([ sink.line_trace() for sink in s.sinks ])
    return f'{srcs} >>> {s.dut.line_trace()} >>> {sinks}'

  def done( s ):
    return ( all( src.done()  for src  in s.srcs  ) and
             all( sink.done() for sink in s.sinks ) )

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
def test_simple( vc, credit_line, cmdline_opts ):
  msgs = [
    [ b32( 0x100 * ( i + 1 ) + j ) for j in range( 6 ) ]
    for i in range( vc )
  ]
  th = TestHarness( Bits32, msgs, msgs, vc=vc, credit_line=credit_line )
  run_sim( th, cmdline_opts, max_cycles=200 )

def test_backpressure( cmdline_opts ):
  msgs = [
    [ b32( 0xa000 + j ) for j in range( 8 ) ],
    [ b32( 0xb000 + j ) for j in range( 8 ) ],
  ]
  th = TestHarness( Bits32, msgs, msgs, vc=2, credit_line=2 )
  th.set_param( 'top.sinks[0].construct', initial_delay=20, interval_delay=2 )
  th.set_param( 'top.sinks[1].construct', initial_delay=5,  interval_delay=1 )
  run_sim( th, cmdline_opts, max_cycles=200 )

def test_no_hol_blocking( cmdline_opts ):
  # Stall VC 0 sink for 30 cycles while VC 1 streams freely.
  # Credit-gated arbitration must let VC 1 finish at full 1 flit/cycle
  # throughput well before VC 0's stall lifts.
  vc0_msgs = [ b32( 0x100 + j ) for j in range( 4 ) ]
  vc1_msgs = [ b32( 0x200 + j ) for j in range( 8 ) ]
  th = TestHarness( Bits32, [ vc0_msgs, vc1_msgs ], [ vc0_msgs, vc1_msgs ],
                    vc=2, credit_line=2 )
  th.set_param( 'top.sinks[0].construct', initial_delay=30 )
  th = config_model_with_cmdline_opts( th, cmdline_opts, duts=[ 'dut' ] )
  try:
    th.apply( DefaultPassGroup() )
    th.sim_reset()

    vc1_done_cycle = None
    while not th.done() and th.sim_cycle_count() < 100:
      th.sim_tick()
      if vc1_done_cycle is None and th.sinks[1].done():
        vc1_done_cycle = th.sim_cycle_count()

    assert th.done()
    assert vc1_done_cycle is not None
    assert vc1_done_cycle < 18
  finally:
    finalize_verilator( th )
