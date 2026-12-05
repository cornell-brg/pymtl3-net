'''
==========================================================================
MeshRouteUnitRTLMflitXY_test.py
==========================================================================
Unit tests for the multi-flit mesh route unit.

Author : Yanghui Ou
  Date : 11 Feb, 2020; Dec 5, 2026
'''
from pymtl3 import *
from pymtl3.stdlib.stream import SourceRTL, SinkRTL
from pymtl3.stdlib.test_utils import config_model_with_cmdline_opts
from pymtl3.stdlib.test_utils.test_helpers import finalize_verilator

from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.ocnlib.test.test_srcs import MflitPacketSourceRTL as TestSource
from pymtl3_net.ocnlib.test.test_sinks import MflitPacketSinkRTL as TestSink
from pymtl3_net.ocnlib.packets import MflitPacket as Packet

from ..directions import *
from ..MeshRouteUnitRTLMflitXY import MeshRouteUnitRTLMflitXY

#-------------------------------------------------------------------------
# Helper stuff
#-------------------------------------------------------------------------

def route_unit_fl( HeaderFormat, pkt_lst, pos_x, pos_y, first_dimension='x' ):
  sink_pkts = [ [] for _ in range(5) ]
  if first_dimension == 'x':
    for pkt in pkt_lst:
      header = HeaderFormat.from_bits( pkt.flits[0] )
      if header.dst_x == pos_x and header.dst_y == pos_y:
        sink_pkts[ SELF ].append( pkt )
      elif header.dst_x < pos_x:
        sink_pkts[ WEST ].append( pkt )
      elif header.dst_x > pos_x:
        sink_pkts[ EAST ].append( pkt )
      elif header.dst_y < pos_y:
        sink_pkts[ SOUTH ].append( pkt )
      else:
        sink_pkts[ NORTH ].append( pkt )

  elif first_dimension == 'y':
    for pkt in pkt_lst:
      header = HeaderFormat.from_bits( pkt.flits[0] )
      if header.dst_x == pos_x and header.dst_y == pos_y:
        sink_pkts[ SELF ].append( pkt )
      elif header.dst_y < pos_y:
        sink_pkts[ SOUTH ].append( pkt )
      elif header.dst_y > pos_y:
        sink_pkts[ NORTH ].append( pkt )
      elif header.dst_x < pos_x:
        sink_pkts[ WEST ].append( pkt )
      else:
        sink_pkts[ EAST ].append( pkt )

  else:
    assert False

  return sink_pkts

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):
  def construct( s, HeaderFormat, PositionType, pkts, x, y ):
    PhitType = mk_bits( HeaderFormat.nbits )
    sink_pkts = route_unit_fl( HeaderFormat, pkts, x, y )

    s.src   = TestSource( HeaderFormat, pkts )
    s.dut   = MeshRouteUnitRTLMflitXY( HeaderFormat, PositionType )
    s.sink  = [ TestSink( HeaderFormat, sink_pkts[i] ) for i in range(5) ]

    s.src.send  //= s.dut.recv
    s.dut.pos   //= PositionType( x, y )

    for i in range(5):
      s.sink[i].recv //= s.dut.send[i]

  def done( s ):
    sinks_done = True
    for sink in s.sink:
      sinks_done &= sink.done()
    return s.src.done() and sinks_done

  def line_trace( s ):
    return s.dut.line_trace()

class StreamTestHarness( Component ):
  def construct( s, HeaderFormat, PositionType, src_flits, sink_flits, x, y,
                 plen_field_name='plen', src_delay=0, sink_delay=0 ):
    PhitType = mk_bits( HeaderFormat.nbits )

    s.src  = SourceRTL( PhitType, src_flits, interval_delay=src_delay )
    s.dut  = MeshRouteUnitRTLMflitXY( HeaderFormat, PositionType,
                                      plen_field_name=plen_field_name )
    s.sink = [ SinkRTL( PhitType, sink_flits[i], interval_delay=sink_delay )
               for i in range(5) ]

    s.src.send //= s.dut.recv
    s.dut.pos  //= PositionType( x, y )

    for i in range(5):
      s.sink[i].recv //= s.dut.send[i]

  def done( s ):
    return s.src.done() and all( sink.done() for sink in s.sink )

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# TestHeader
#-------------------------------------------------------------------------

@bitstruct
class TestHeader:
  opaque: Bits8
  plen  : Bits8
  src_x : Bits4
  src_y : Bits4
  dst_x : Bits4
  dst_y : Bits4

@bitstruct
class CustomPlenHeader:
  opaque : Bits8
  length : Bits8
  src_x  : Bits4
  src_y  : Bits4
  dst_x  : Bits4
  dst_y  : Bits4

#-------------------------------------------------------------------------
# TestPosition
#-------------------------------------------------------------------------

@bitstruct
class TestPosition:
  pos_x : Bits4
  pos_y : Bits4

#-------------------------------------------------------------------------
# mk_pkt
#-------------------------------------------------------------------------

def mk_pkt( dst_x, dst_y, payload=[], src_x=0, src_y=0, opaque=0 ):
  plen        = len( payload )
  header      = TestHeader( opaque, plen, src_x, src_y, dst_x, dst_y )
  header_bits = header.to_bits()
  flits       = [ header_bits ] + payload
  return Packet( TestHeader, flits )

#-------------------------------------------------------------------------
# test_1pkt
#-------------------------------------------------------------------------

def test_1pkt(cmdline_opts):
  pkts= [
    mk_pkt( 0, 1, [ 0xfaceb00c, 0x8badf00d ] ),
  ]
  th = TestHarness( TestHeader, TestPosition, pkts, 0, 0 )
  run_sim( th, cmdline_opts, max_cycles=20 )

#-------------------------------------------------------------------------
# test_4pkt
#-------------------------------------------------------------------------

def test_4pkt(cmdline_opts):
  pkts= [
    mk_pkt( 1, 0, [                                    ] ),
    mk_pkt( 1, 2, [ 0xfaceb00c, 0x8badf00d             ] ),
    mk_pkt( 0, 1, [ 0xdeadbeef                         ] ),
    mk_pkt( 2, 1, [ 0xcafef00d, 0x111edcba, 0xbaaaaaad ] ),
  ]
  th = TestHarness( TestHeader, TestPosition, pkts, 1, 1 )
  th.set_param( 'top.src.construct', packet_interval_delay = 1 )
  run_sim( th, cmdline_opts, max_cycles=20 )

#-------------------------------------------------------------------------
# test_stream_bubbles_backpressure
#-------------------------------------------------------------------------

def test_stream_bubbles_backpressure( cmdline_opts ):
  pkts = [
    mk_pkt( 1, 0, []                                     ), # SOUTH, 1 flit
    mk_pkt( 1, 2, [ 0xfaceb00c, 0x8badf00d             ] ), # NORTH, 3 flits
    mk_pkt( 0, 2, [ 0xdeadbeef                         ] ), # WEST,  2 flits
    mk_pkt( 2, 0, [ 0xcafef00d, 0x111edcba, 0xbaaaaaad ] ), # EAST,  4 flits
    mk_pkt( 1, 1, [ 0x12345678, 0x87654321             ] ), # SELF,  3 flits
  ]
  src_flits = [ b32(f) for pkt in pkts for f in pkt.flits ]
  routed    = route_unit_fl( TestHeader, pkts, 1, 1, first_dimension='x' )
  sink_flits = [ [ b32(f) for pkt in routed[i] for f in pkt.flits ]
                 for i in range(5) ]

  th = StreamTestHarness( TestHeader, TestPosition, src_flits, sink_flits,
                          1, 1, src_delay=2, sink_delay=3 )
  run_sim( th, cmdline_opts, max_cycles=200 )

#-------------------------------------------------------------------------
# test_custom_plen_field_name
#-------------------------------------------------------------------------

def test_custom_plen_field_name( cmdline_opts ):
  def mk_custom_flits( dst_x, dst_y, payload ):
    hdr = CustomPlenHeader( 0, len( payload ), 0, 0, dst_x, dst_y )
    return [ hdr.to_bits() ] + [ b32(w) for w in payload ]

  p_south = mk_custom_flits( 1, 0, [] )
  p_east  = mk_custom_flits( 2, 2, [ 0x11111111, 0x22222222 ] )
  p_self  = mk_custom_flits( 1, 1, [ 0x33333333 ] )
  p_west  = mk_custom_flits( 0, 0, [ 0x44444444, 0x55555555, 0x66666666 ] )
  p_north = mk_custom_flits( 1, 3, [ 0x77777777 ] )

  src_flits = p_south + p_east + p_self + p_west + p_north
  sink_flits = [
    p_north, # NORTH = 0
    p_south, # SOUTH = 1
    p_west,  # WEST  = 2
    p_east,  # EAST  = 3
    p_self,  # SELF  = 4
  ]

  th = StreamTestHarness( CustomPlenHeader, TestPosition,
                          src_flits, sink_flits, 1, 1,
                          plen_field_name='length',
                          src_delay=1, sink_delay=1 )
  run_sim( th, cmdline_opts, max_cycles=100 )

#-------------------------------------------------------------------------
# test_hold_backpressure_bubbles
#-------------------------------------------------------------------------
# Direct cycle-accurate test verifying hold signals, backpressure on
# header and body flits, flit bubbles mid-packet, and single-flit packets.

def test_hold_backpressure_bubbles( cmdline_opts ):
  dut = MeshRouteUnitRTLMflitXY( TestHeader, TestPosition )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, duts=[] )
  try:
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()

    def set_inputs( recv_val=0, recv_msg=0, send_rdy=(1,1,1,1,1) ):
      dut.pos      @= TestPosition( 1, 1 )
      dut.recv.val @= recv_val
      dut.recv.msg @= recv_msg
      for i in range(5):
        dut.send[i].rdy @= send_rdy[i]
      dut.sim_eval_combinational()

    def assert_hold( expected_dir=None ):
      for i in range(5):
        exp = 1 if i == expected_dir else 0
        assert dut.hold[i] == exp, f'hold[{i}]={dut.hold[i]} != {exp}'

    def assert_send_val( expected_dir=None ):
      for i in range(5):
        exp = 1 if i == expected_dir else 0
        assert dut.send[i].val == exp, \
          f'send[{i}].val={dut.send[i].val} != {exp}'

    # Idle right after reset (verifies out_dir_r reset under xinit=ones)
    set_inputs( recv_val=0, recv_msg=0, send_rdy=(1,1,1,1,1) )
    assert_hold( None )
    assert_send_val( None )
    assert dut.recv.rdy == 1
    dut.sim_tick()

    # 3-flit packet heading EAST: (1,1) -> (2,1), plen=2
    hdr_east = TestHeader( 0, 2, 1, 1, 2, 1 ).to_bits()

    # Header with backpressure (send[EAST].rdy == 0)
    set_inputs( recv_val=1, recv_msg=hdr_east, send_rdy=(1,1,1,0,1) )
    assert dut.recv.rdy == 0
    assert_send_val( EAST )
    assert dut.send[EAST].msg == hdr_east
    assert_hold( None )
    dut.sim_tick()

    # Header accepted (send[EAST].rdy == 1)
    set_inputs( recv_val=1, recv_msg=hdr_east, send_rdy=(1,1,1,1,1) )
    assert dut.recv.rdy == 1
    assert_send_val( EAST )
    assert dut.send[EAST].msg == hdr_east
    assert_hold( None )
    dut.sim_tick()

    # Mid-packet bubble (recv.val == 0): hold[EAST] MUST remain asserted
    set_inputs( recv_val=0, recv_msg=0, send_rdy=(1,1,1,1,1) )
    assert_send_val( None )
    assert_hold( EAST )
    dut.sim_tick()

    # Body flit 1 with backpressure (send[EAST].rdy == 0)
    set_inputs( recv_val=1, recv_msg=0xdeadbeef, send_rdy=(1,1,1,0,1) )
    assert dut.recv.rdy == 0
    assert_send_val( EAST )
    assert dut.send[EAST].msg == 0xdeadbeef
    assert_hold( EAST )
    dut.sim_tick()

    # Body flit 1 accepted
    set_inputs( recv_val=1, recv_msg=0xdeadbeef, send_rdy=(1,1,1,1,1) )
    assert dut.recv.rdy == 1
    assert_send_val( EAST )
    assert dut.send[EAST].msg == 0xdeadbeef
    assert_hold( EAST )
    dut.sim_tick()

    # Second bubble before tail flit: hold[EAST] still asserted
    set_inputs( recv_val=0, recv_msg=0, send_rdy=(0,0,0,0,0) )
    assert_send_val( None )
    assert_hold( EAST )
    dut.sim_tick()

    # Body flit 2 (tail) accepted
    set_inputs( recv_val=1, recv_msg=0xcafebabe, send_rdy=(0,0,0,1,0) )
    assert dut.recv.rdy == 1
    assert_send_val( EAST )
    assert dut.send[EAST].msg == 0xcafebabe
    assert_hold( EAST )
    dut.sim_tick()

    # Back in HEADER state: single-flit packet (plen=0) heading SOUTH
    hdr_south = TestHeader( 0, 0, 1, 1, 1, 0 ).to_bits()
    set_inputs( recv_val=1, recv_msg=hdr_south, send_rdy=(0,1,0,0,0) )
    assert dut.recv.rdy == 1
    assert_send_val( SOUTH )
    assert dut.send[SOUTH].msg == hdr_south
    assert_hold( None )
    dut.sim_tick()

    # Still in HEADER after single-flit pkt; next 2-flit pkt to SELF
    hdr_self = TestHeader( 0, 1, 1, 1, 1, 1 ).to_bits()
    set_inputs( recv_val=1, recv_msg=hdr_self, send_rdy=(0,0,0,0,1) )
    assert dut.recv.rdy == 1
    assert_send_val( SELF )
    assert_hold( None )
    dut.sim_tick()

    set_inputs( recv_val=1, recv_msg=0x12345678, send_rdy=(0,0,0,0,1) )
    assert dut.recv.rdy == 1
    assert_send_val( SELF )
    assert dut.send[SELF].msg == 0x12345678
    assert_hold( SELF )
    dut.sim_tick()

    # Back to HEADER state: no hold
    set_inputs( recv_val=0, recv_msg=0, send_rdy=(1,1,1,1,1) )
    assert_hold( None )
    assert_send_val( None )
    dut.sim_tick()
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# test_route_unit_fl_y_dim
#-------------------------------------------------------------------------

def test_route_unit_fl_y_dim():
  pkts = [
    mk_pkt( 0, 0 ), # y < 1 -> SOUTH
    mk_pkt( 2, 2 ), # y > 1 -> NORTH
    mk_pkt( 0, 1 ), # y == 1, x < 1 -> WEST
    mk_pkt( 2, 1 ), # y == 1, x > 1 -> EAST
    mk_pkt( 1, 1 ), # SELF
  ]
  routed = route_unit_fl( TestHeader, pkts, 1, 1, first_dimension='y' )
  assert routed[ SOUTH ] == [ pkts[0] ]
  assert routed[ NORTH ] == [ pkts[1] ]
  assert routed[ WEST  ] == [ pkts[2] ]
  assert routed[ EAST  ] == [ pkts[3] ]
  assert routed[ SELF  ] == [ pkts[4] ]
