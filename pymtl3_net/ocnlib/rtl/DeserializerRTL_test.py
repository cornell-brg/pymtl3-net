'''
==========================================================================
DeserializerRTL_test.py
==========================================================================
Unit tests for DeserializerRTL.

Author : Yanghui Ou
  Date : Feb 26, 2020; Dec 5, 2026
'''
import os
import hypothesis
from hypothesis import strategies as st
from pymtl3 import *
from pymtl3.stdlib.stream import SinkRTL as TestSink
from pymtl3.stdlib.stream import SourceRTL as TestSource
from pymtl3.stdlib.test_utils import config_model_with_cmdline_opts
from pymtl3.stdlib.test_utils.test_helpers import finalize_verilator

from pymtl3_net.ocnlib.utils import run_sim

from .DeserializerRTL import DeserializerRTL
from .SerializerRTL import SerializerRTL

#-------------------------------------------------------------------------
# mk_msgs
#-------------------------------------------------------------------------

def mk_msgs( in_nbits, max_nblocks, msgs ):
  InType    = mk_bits( in_nbits )
  OutType   = mk_bits( in_nbits * max_nblocks )
  LenType   = mk_bits( clog2( max_nblocks + 1 ) )
  raw_sinks = [ OutType(x) for x in msgs[::2] ]
  len_lst   = [ LenType(x) for x in msgs[1::2] ]

  sink_msgs = []
  src_msgs  = []
  len_msgs  = []
  for data, length in zip( raw_sinks, len_lst ):
    eff_len = length.uint() if length.uint() > 0 else 1
    masked  = zext( data[ 0 : in_nbits * eff_len ], OutType )
    sink_msgs.append( masked )
    for i in range( eff_len ):
      src_msgs.append( masked[ i*in_nbits : (i+1)*in_nbits ] )
      len_msgs.append( length )

  return src_msgs, len_msgs, sink_msgs

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):
  def construct( s, in_nbits, max_nblocks, msgs ):
    nbits   = in_nbits if isinstance( in_nbits, int ) else in_nbits.nbits
    InType  = mk_bits( nbits )
    OutType = mk_bits( nbits * max_nblocks )
    LenType = mk_bits( clog2( max_nblocks + 1 ) )
    src_msgs, len_msgs, sink_msgs = mk_msgs( nbits, max_nblocks, msgs )

    s.src     = TestSource( InType, src_msgs )
    s.src_len = TestSource( LenType, len_msgs )
    s.dut     = DeserializerRTL( in_nbits, max_nblocks )
    s.sink    = TestSink( OutType, sink_msgs )

    s.src.send         //= s.dut.recv
    s.src_len.send.rdy //= lambda: s.src.send.val & s.dut.recv.rdy
    s.src_len.send.msg //= s.dut.len
    s.dut.send         //= s.sink.recv

  def done( s ):
    return s.src.done() and s.sink.done()

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# RoundtripTestHarness: SerializerRTL -> DeserializerRTL (dut=deser)
#-------------------------------------------------------------------------

class RoundtripTestHarness( Component ):
  def construct( s, block_nbits, max_nblocks, msgs ):
    InType   = mk_bits( block_nbits * max_nblocks )
    LenType  = mk_bits( clog2( max_nblocks + 1 ) )
    src_msgs = [ InType(x) for x in msgs[::2] ]
    len_msgs = [ LenType(x) for x in msgs[1::2] ]

    sink_msgs      = []
    deser_len_msgs = []
    for data, length in zip( src_msgs, len_msgs ):
      eff_len = length.uint() if length.uint() > 0 else 1
      sink_msgs.append( zext( data[ 0 : block_nbits*eff_len ], InType ) )
      for _ in range( eff_len ):
        deser_len_msgs.append( length )

    s.src       = TestSource( InType, src_msgs )
    s.src_len   = TestSource( LenType, len_msgs )
    s.ser       = SerializerRTL( block_nbits, max_nblocks )
    s.dut       = DeserializerRTL( block_nbits, max_nblocks )
    s.deser_len = TestSource( LenType, deser_len_msgs )
    s.sink      = TestSink( InType, sink_msgs )

    s.src.send           //= s.ser.recv
    s.src_len.send.rdy   //= lambda: s.src.send.val & s.ser.recv.rdy
    s.src_len.send.msg   //= s.ser.len
    s.ser.send           //= s.dut.recv
    s.deser_len.send.rdy //= lambda: s.ser.send.val & s.dut.recv.rdy
    s.deser_len.send.msg //= s.dut.len
    s.dut.send           //= s.sink.recv

  def done( s ):
    return s.src.done() and s.sink.done()

  def line_trace( s ):
    return f'{s.ser.line_trace()} >>> {s.dut.line_trace()}'

#-------------------------------------------------------------------------
# test case: sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  dut = DeserializerRTL( in_nbits=16, max_nblocks=4 )
  dut.elaborate()
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()
  dut.sim_tick()
  dut.sim_tick()

  th = TestHarness( 16, 8, [] )
  th.elaborate()
  th.apply( DefaultPassGroup() )
  th.sim_reset()
  th.sim_tick()
  th.sim_tick()

#-------------------------------------------------------------------------
# test case: basic
#-------------------------------------------------------------------------

def test_basic( cmdline_opts ):
  msgs = [
    0xfaceb00c,         2,
    0xdeadbeef,         1,
    0xcafebabefa11deaf, 4,
    0xace3ace2ace1ace0, 3,
  ]
  th = TestHarness( 16, 4, msgs )
  run_sim( th, cmdline_opts, max_cycles=40 )

#-------------------------------------------------------------------------
# test case: type parameter compatibility
#-------------------------------------------------------------------------

def test_flit_type_arg( cmdline_opts ):
  msgs = [
    0xfaceb00c,         2,
    0xdeadbeef,         1,
    0xcafebabefa11deaf, 4,
  ]
  th = TestHarness( Bits16, 4, msgs )
  run_sim( th, cmdline_opts, max_cycles=40 )

#-------------------------------------------------------------------------
# test case: backpressure
#-------------------------------------------------------------------------

def test_backpressure( cmdline_opts ):
  msgs = [
    0xfaceb00c,         2,
    0xdeadbeef,         1,
    0xcafebabefa11deaf, 4,
    0xace3ace2ace1ace0, 3,
  ]
  th = TestHarness( 16, 4, msgs )
  th.set_param( 'top.sink.construct', initial_delay=10, interval_delay=2 )
  run_sim( th, cmdline_opts, max_cycles=80 )

#-------------------------------------------------------------------------
# test case: src delay
#-------------------------------------------------------------------------

def test_src_delay( cmdline_opts ):
  msgs = [
    0xdeadbeef_faceb00c,                   2,
    0xbad0bad0_deadbeef,                   1,
    0xcafebabe_fa11deaf_deadc0de_faceb00c, 4,
    0xace5ace4_ace3ace2_ace1ace0,          3,
  ]
  th = TestHarness( 32, 9, msgs )
  th.set_param( 'top.src*.construct', initial_delay=10, interval_delay=2 )
  run_sim( th, cmdline_opts, max_cycles=200 )

#-------------------------------------------------------------------------
# test case: stream
#-------------------------------------------------------------------------

def test_stream( cmdline_opts ):
  msgs = [
    0xdeadbeef, 1,
    0xbad0bad0, 1,
    0xcafebabe, 1,
    0xace5ace4, 1,
    0xfaceb00c_ace5ace4, 2,
    0x8badf00d_ace5ace4, 2,
    0x8badc0de_ace5ace4, 2,
    0xfeedbabe_ace5ace4, 2,
  ]
  th = TestHarness( 32, 4, msgs )
  run_sim( th, cmdline_opts, max_cycles=40 )

#-------------------------------------------------------------------------
# test case: max_nblocks == 1
#-------------------------------------------------------------------------

def test_max_nblocks_1( cmdline_opts ):
  msgs = [
    0xface, 1,
    0xb00c, 1,
    0xdead, 0,
    0xbeef, 1,
  ]
  th = TestHarness( 16, 1, msgs )
  th.set_param( 'top.sink.construct', initial_delay=3, interval_delay=2 )
  th.set_param( 'top.src*.construct', initial_delay=1, interval_delay=1 )
  run_sim( th, cmdline_opts, max_cycles=60 )

#-------------------------------------------------------------------------
# test case: len == 0 clamped safely (no idx/state corruption)
#-------------------------------------------------------------------------

def test_len_zero( cmdline_opts ):
  msgs = [
    0xfaceb00c,         0,
    0xcafebabefa11deaf, 4,
    0xdeadbeef,         0,
    0xace3ace2ace1ace0, 2,
  ]
  th = TestHarness( 16, 4, msgs )
  run_sim( th, cmdline_opts, max_cycles=40 )

def test_len_zero_backpressure( cmdline_opts ):
  msgs = [
    0xfaceb00c,         0,
    0xcafebabefa11deaf, 3,
    0xdeadbeef,         0,
    0x12345678,         2,
  ]
  th = TestHarness( 16, 4, msgs )
  th.set_param( 'top.sink.construct', initial_delay=5, interval_delay=2 )
  th.set_param( 'top.src*.construct', initial_delay=1, interval_delay=1 )
  run_sim( th, cmdline_opts, max_cycles=100 )

#-------------------------------------------------------------------------
# test case: strict val/rdy (send.val independent of send.rdy)
#-------------------------------------------------------------------------

def test_val_independent_of_rdy( cmdline_opts ):
  dut = DeserializerRTL( 16, 4 )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  try:
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()

    # Feed 1-block packet, then check send.val with send.rdy == 0
    dut.recv.val @= 1
    dut.recv.msg @= 0xbeef
    dut.len      @= 1
    dut.send.rdy @= 0
    dut.sim_eval_combinational()
    assert dut.recv.rdy == 1
    assert dut.send.val == 0
    dut.sim_tick()

    dut.recv.val @= 0
    dut.send.rdy @= 0
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0xbeef
    assert dut.recv.rdy == 0

    # Release backpressure -> recv.rdy becomes 1 (pipelined)
    dut.send.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.recv.rdy == 1
    dut.sim_tick()

    # Returned to IDLE with recv.val == 0 -> len_r must be 0
    dut.sim_eval_combinational()
    assert dut.send.val == 0
    assert dut.recv.rdy == 1
    if not cmdline_opts['test_verilog']:
      assert dut.state == 0
      assert dut.len_r == 0
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# test case: roundtrip SerializerRTL -> DeserializerRTL
#-------------------------------------------------------------------------

def test_roundtrip_serdes( cmdline_opts ):
  msgs = [
    0xfaceb00c,         2,
    0xdeadbeef,         1,
    0x12345678,         0,
    0xcafebabefa11deaf, 4,
    0xace3ace2ace1ace0, 3,
  ]
  th = RoundtripTestHarness( 16, 4, msgs )
  th.set_param( 'top.src.construct',     initial_delay=2, interval_delay=1 )
  th.set_param( 'top.src_len.construct', initial_delay=2, interval_delay=1 )
  th.set_param( 'top.sink.construct',    initial_delay=5, interval_delay=2 )
  run_sim( th, cmdline_opts, max_cycles=120 )

#-------------------------------------------------------------------------
# test case: pyh2
#-------------------------------------------------------------------------

# FIXME: figure out a way to work around the health check
@hypothesis.settings(
  deadline=None,
  max_examples=100 if 'CI' not in os.environ else 5,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given(
  in_nbits    = st.integers(1, 64),
  max_nblocks = st.integers(1, 15),
  data        = st.data(),
)
def test_pyh2( in_nbits, max_nblocks, data, cmdline_opts ):
  len_msgs = data.draw( st.lists( st.integers(1, max_nblocks), min_size=1, max_size=100 ) )
  src_msgs = [ data.draw( st.integers(0, 2**(x*in_nbits)-1) ) for x in len_msgs ]

  msgs = []
  for x, l in zip( src_msgs, len_msgs ):
    msgs.append( x )
    msgs.append( l )

  th = TestHarness( in_nbits, max_nblocks, msgs )
  run_sim( th, cmdline_opts )
