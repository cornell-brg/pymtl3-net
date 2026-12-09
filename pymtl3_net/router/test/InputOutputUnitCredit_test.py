"""
==========================================================================
InputOutputUnitCredit_test.py
==========================================================================
Composition tests for InputUnitCreditRTL and OutputUnitCreditRTL.

Author : Yanghui Ou
  Date : June 22, 2019; Dec 6, 2026
"""
import pytest
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL
from pymtl3.stdlib.stream.SinkRTL import SinkRTL as TestSinkRTL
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

class CreditUnitPair( Component ):

  def construct( s, Type, vc=2, credit_line=2 ):
    s.recv = [ RecvIfcRTL( Type ) for _ in range( vc ) ]
    s.send = [ SendIfcRTL( Type ) for _ in range( vc ) ]

    s.output_unit = OutputUnitCreditRTL( Type, vc=vc,
                                         credit_line=credit_line )
    s.input_unit  = InputUnitCreditRTL ( Type, vc=vc,
                                         credit_line=credit_line )

    for i in range( vc ):
      s.recv[i]             //= s.output_unit.recv[i]
      s.input_unit.send[i]  //= s.send[i]
    s.output_unit.send //= s.input_unit.recv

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
  # VC 1 must finish before VC 0's stall even lifts.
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
    assert vc1_done_cycle < 25
  finally:
    finalize_verilator( th )
