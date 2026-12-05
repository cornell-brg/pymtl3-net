'''
==========================================================================
src_sink_test.py
==========================================================================
Unit tests for multi-flit packet sources and sinks (CL and RTL).

Author : Yanghui Ou
  Date : Feb 3, 2019; Dec 5, 2026
'''
import pytest

from pymtl3 import *
from ..packets   import MflitPacket
from .test_srcs  import MflitPacketSourceCL, MflitPacketSourceRTL
from .test_sinks import (
  MflitPacketSinkCL,
  MflitPacketSinkRTL,
  PyMTLMflitTestSinkError,
)

@bitstruct
class SimpleFormat:
  opq  : Bits8
  src  : Bits8
  dst  : Bits8
  plen : Bits8

def mk_simple_pkt( src, dst, payload ):
  plen          = len(payload)
  header        = b32(0)
  header[0 :8 ] = b8(plen)
  header[8 :16] = b8(src)
  header[16:24] = b8(dst)
  flits = [ header ]
  flits.extend( [ b32(x) for x in payload ] )
  return MflitPacket( SimpleFormat, flits )

class TestHarness( Component ):

  def construct( s, Format, pkts ):
    s.src  = MflitPacketSourceCL( Format, pkts )
    s.sink = MflitPacketSinkCL  ( Format, pkts )
    connect( s.src.send, s.sink.recv )

  def done( s ):
    return s.src.done() and s.sink.done()

  def line_trace( s ):
    return f'{s.src.line_trace()} >>> {s.sink.line_trace()}'

class TestHarnessRTL( Component ):

  def construct( s, Format, src_pkts, sink_pkts=None ):
    if sink_pkts is None:
      sink_pkts = src_pkts
    s.src  = MflitPacketSourceRTL( Format, src_pkts )
    s.sink = MflitPacketSinkRTL  ( Format, sink_pkts )
    connect( s.src.send, s.sink.recv )

  def done( s ):
    return s.src.done() and s.sink.done()

  def line_trace( s ):
    return f'{s.src.line_trace()} >>> {s.sink.line_trace()}'

#-------------------------------------------------------------------------
# CL tests
#-------------------------------------------------------------------------

def test_simple():
  pkts = [
    mk_simple_pkt( 0, 1, [ 0xbeef, 0xb00c ] ),
    mk_simple_pkt( 1, 0, [ 0xf00d, 0xbabe ] ),
  ]
  th = TestHarness( SimpleFormat, pkts )
  th.elaborate()
  th.apply( DefaultPassGroup(linetrace=True) )
  th.sim_reset()
  for _ in range(10):
    th.sim_tick()

  assert th.done()

def test_src_delay():
  pkts = [
    mk_simple_pkt( 0, 1, [ 0xbeef, 0xface, 0xf00d ] ),
    mk_simple_pkt( 0, 1, [ 0xbaad, 0xc0de         ] ),
  ]

  th = TestHarness( SimpleFormat, pkts )
  th.set_param( 'top.src.construct', initial_delay=5, flit_interval_delay=2 )
  th.elaborate()
  th.apply( DefaultPassGroup(linetrace=True) )
  th.sim_reset()
  for _ in range( 25 ):
    th.sim_tick()
  assert th.done()

def test_sink_delay():
  pkts = [
    mk_simple_pkt( 0, 1, [ 0xbeef, 0xface, 0xf00d ] ),
    mk_simple_pkt( 0, 1, [ 0xbaad, 0xc0de         ] ),
  ]

  th = TestHarness( SimpleFormat, pkts )
  th.set_param( 'top.sink.construct', initial_delay=5, flit_interval_delay=2 )
  th.elaborate()
  th.apply( DefaultPassGroup(linetrace=True) )
  th.sim_reset()
  for _ in range( 25 ):
    th.sim_tick()
  assert th.done()

def test_mix_delay():
  pkts = [
    mk_simple_pkt( 0, 1, [ 0xbeef, 0xface, 0xf00d ] ),
    mk_simple_pkt( 0, 1, [ 0xbaad, 0xc0de         ] ),
    mk_simple_pkt( 1, 1, [                        ] ),
    mk_simple_pkt( 2, 1, [ 0xcba                  ] ),
  ]

  th = TestHarness( SimpleFormat, pkts )
  th.set_param( 'top.sink.construct', initial_delay=5, flit_interval_delay=2 )
  th.set_param( 'top.src.construct',  packet_interval_delay=5 )
  th.elaborate()
  th.apply( DefaultPassGroup(linetrace=True) )
  th.sim_reset()
  for _ in range( 50 ):
    th.sim_tick()
  assert th.done()

def test_cl_extra_flit_error():
  src_pkts  = [ mk_simple_pkt( 0, 1, [] ) ]
  sink_pkts = []

  class ErrHarness( Component ):
    def construct( s ):
      s.src  = MflitPacketSourceCL( SimpleFormat, src_pkts )
      s.sink = MflitPacketSinkCL  ( SimpleFormat, sink_pkts )
      s.src.send //= s.sink.recv

  th = ErrHarness()
  th.elaborate()
  th.apply( DefaultPassGroup() )
  th.sim_reset()
  with pytest.raises( PyMTLMflitTestSinkError,
                      match='more flits than expected' ):
    for _ in range( 5 ):
      th.sim_tick()

#-------------------------------------------------------------------------
# RTL tests
#-------------------------------------------------------------------------

def test_simple_rtl():
  pkts = [
    mk_simple_pkt( 0, 1, [ 0xbeef, 0xb00c ] ),
    mk_simple_pkt( 1, 0, [ 0xf00d, 0xbabe ] ),
  ]
  th = TestHarnessRTL( SimpleFormat, pkts )
  th.elaborate()
  th.apply( DefaultPassGroup(linetrace=True) )
  th.sim_reset()
  for _ in range(10):
    th.sim_tick()

  assert th.done()

def test_src_delay_rtl():
  pkts = [
    mk_simple_pkt( 0, 1, [ 0xbeef, 0xface, 0xf00d ] ),
    mk_simple_pkt( 0, 1, [ 0xbaad, 0xc0de         ] ),
  ]
  th = TestHarnessRTL( SimpleFormat, pkts )
  th.set_param( 'top.src.construct', initial_delay=5, flit_interval_delay=2 )
  th.elaborate()
  th.apply( DefaultPassGroup() )
  th.sim_reset()
  for _ in range( 30 ):
    th.sim_tick()
  assert th.done()

def test_sink_delay_rtl():
  pkts = [
    mk_simple_pkt( 0, 1, [ 0xbeef, 0xface, 0xf00d ] ),
    mk_simple_pkt( 0, 1, [ 0xbaad, 0xc0de         ] ),
  ]
  th = TestHarnessRTL( SimpleFormat, pkts )
  th.set_param( 'top.sink.construct', initial_delay=5, flit_interval_delay=2 )
  th.elaborate()
  th.apply( DefaultPassGroup() )
  th.sim_reset()
  for _ in range( 30 ):
    th.sim_tick()
  assert th.done()

def test_mix_delay_rtl():
  pkts = [
    mk_simple_pkt( 0, 1, [ 0xbeef, 0xface, 0xf00d ] ),
    mk_simple_pkt( 0, 1, [ 0xbaad, 0xc0de         ] ),
    mk_simple_pkt( 1, 1, []                       ),
    mk_simple_pkt( 2, 1, [ 0xcba                  ] ),
  ]
  th = TestHarnessRTL( SimpleFormat, pkts )
  th.set_param( 'top.sink.construct', initial_delay=5,
                flit_interval_delay=2, packet_interval_delay=3 )
  th.set_param( 'top.src.construct',  initial_delay=2,
                flit_interval_delay=1, packet_interval_delay=4 )
  th.elaborate()
  th.apply( DefaultPassGroup() )
  th.sim_reset()
  for _ in range( 80 ):
    th.sim_tick()
  assert th.done()

def test_rtl_val_independent_of_rdy():
  pkts = [ mk_simple_pkt( 0, 1, [ 0xbeef ] ) ]
  src  = MflitPacketSourceRTL( SimpleFormat, pkts )
  src.elaborate()
  src.apply( DefaultPassGroup() )
  src.sim_reset()

  # Keep send.rdy == 0; send.val MUST still assert!
  src.send.rdy @= 0
  src.sim_tick()
  src.sim_eval_combinational()
  assert src.send.val == 1
  assert src.send.msg == pkts[0].flits[0]

  # Toggling send.rdy must not drop send.val
  src.send.rdy @= 1
  src.sim_eval_combinational()
  assert src.send.val == 1
  src.sim_tick()

  src.send.rdy @= 0
  src.sim_eval_combinational()
  assert src.send.val == 1
  assert src.send.msg == pkts[0].flits[1]

def test_rtl_extra_flit_error():
  src_pkts  = [ mk_simple_pkt( 0, 1, [] ) ]
  sink_pkts = []
  th        = TestHarnessRTL( SimpleFormat, src_pkts, sink_pkts )
  th.elaborate()
  th.apply( DefaultPassGroup() )
  th.sim_reset()
  with pytest.raises( PyMTLMflitTestSinkError,
                      match='more flits than expected' ):
    for _ in range( 5 ):
      th.sim_tick()
