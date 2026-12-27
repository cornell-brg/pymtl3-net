"""
==========================================================================
RingRouteUnitMflitRTL_test.py
==========================================================================
Unit tests for RingRouteUnitMflitRTL shortest-path multi-flit steering
and grant-hold behavior.

Author : Yanghui Ou
  Date : Dec 24, 2026
"""
import pytest
from pymtl3 import *

from pymtl3_net.ocnlib.ifcs.positions import mk_ring_pos
from pymtl3_net.ocnlib.packets import MflitPacket as Packet
from pymtl3_net.ocnlib.test.test_sinks import MflitPacketSinkRTL as TestSink
from pymtl3_net.ocnlib.test.test_srcs import MflitPacketSourceRTL as TestSource
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.ringnet.directions import LEFT, RIGHT, SELF
from pymtl3_net.ringnet.RingRouteUnitMflitRTL import RingRouteUnitMflitRTL

#-------------------------------------------------------------------------
# Header format (32-bit, no .vc_id)
#-------------------------------------------------------------------------

@bitstruct
class TestHeader:
  opaque : Bits8
  src    : Bits4
  dst    : Bits4
  plen   : Bits16

def mk_pkt( src, dst, payload=(), opaque=0 ):
  hdr   = TestHeader( opaque, src, dst, len( payload ) )
  flits = [ hdr.to_bits() ] + list( payload )
  return Packet( TestHeader, flits )

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, num_routers, pos, src_pkts, dst_pkts ):
    RingPos   = mk_ring_pos( num_routers )
    s.dut     = RingRouteUnitMflitRTL( TestHeader, RingPos, num_routers )
    s.dut.pos //= RingPos( pos )
    s.src     = TestSource( TestHeader, src_pkts )
    s.sinks   = [ TestSink( TestHeader, dst_pkts[i] ) for i in range( 3 ) ]

    s.src.send //= s.dut.recv
    for i in range( 3 ):
      s.dut.send[i] //= s.sinks[i].recv

  def done( s ):
    return s.src.done() and all( sink.done() for sink in s.sinks )

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Directed tests
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'num_routers, pos, cases', [
  ( 4, 0, [
    ( 0, [],                       SELF  ),
    ( 1, [ 0x11111111 ],           RIGHT ),
    ( 2, [ 0x22222222, 0x33333333 ], RIGHT ),
    ( 3, [ 0x44444444, 0x55555555, 0x66666666 ], LEFT ),
  ]),
  ( 5, 4, [
    ( 4, [ 0xaaaa0000 ],           SELF  ),
    ( 0, [ 0xbbbb0001, 0xbbbb0002 ], RIGHT ),
    ( 1, [],                       RIGHT ),
    ( 2, [ 0xcccc0001, 0xcccc0002 ], LEFT  ),
    ( 3, [ 0xdddd0001 ],           LEFT  ),
  ]),
])
def test_ring_ru_mflit( num_routers, pos, cases, cmdline_opts ):
  src_pkts = []
  dst_pkts = [ [], [], [] ]
  for idx, ( dst, payload, exp_dir ) in enumerate( cases ):
    pkt = mk_pkt( pos, dst, payload, opaque=idx )
    src_pkts.append( pkt )
    dst_pkts[ exp_dir ].append( pkt )

  th = TestHarness( num_routers, pos, src_pkts, dst_pkts )
  th.set_param( 'top.src.construct',    flit_interval_delay=1 )
  th.set_param( 'top.sinks*.construct', flit_interval_delay=2 )
  run_sim( th, cmdline_opts, max_cycles=200 )
