"""
=========================================================================
RingNetworkRTL_test.py
=========================================================================
Test for RingNetworkRTL

Author : Yanghui Ou, Cheng Tan
  Date : June 28, 2019; Dec 6, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL
from pymtl3_net.ocnlib.ifcs.packets import mk_ring_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_ring_pos
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL as TestNetSinkRTL
from pymtl3_net.ringnet.RingNetworkRTL import RingNetworkRTL

from ..RingNetworkFL import ringnet_fl

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, num_routers, src_msgs, sink_msgs ):

    s.num_routers = num_routers
    RingPos = mk_ring_pos( num_routers )
    cmp_fn = lambda a, b : a.payload == b.payload

    s.srcs  = [ TestSrcRTL( MsgType, src_msgs[i] )
              for i in range( num_routers ) ]
    s.dut   = RingNetworkRTL( MsgType, RingPos, num_routers )
    s.sinks = [ TestNetSinkRTL( MsgType, sink_msgs[i],
              cmp_fn = cmp_fn )
              for i in range( num_routers ) ]

    # Connections
    for i in range ( s.dut.num_routers ):
      s.srcs[i].send //= s.dut.recv[i]
      s.dut.send[i]  //= s.sinks[i].recv

  def done( s ):
    srcs_done = True
    sinks_done = True
    for i in range( s.num_routers ):
      srcs_done = srcs_done and s.srcs[i].done()
      sinks_done = sinks_done and s.sinks[i].done()
    return srcs_done and sinks_done

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# mk_src_pkts
#-------------------------------------------------------------------------

def mk_src_pkts( nterminals, lst ):
  src_pkts = [ [] for _ in range( nterminals ) ]
  src = 0
  for pkt in lst:
    if hasattr(pkt, 'fl_type'):
      if pkt.fl_type == 0:
        src = pkt.src
    else:
      src = pkt.src
    src_pkts[ src ].append( pkt )
  return src_pkts

#=========================================================================
# Test cases
#=========================================================================

class RingNetwork_Tests:

  @classmethod
  def setup_class( cls ):
    cls.DutType = RingNetworkRTL

  # Refactor common test functinos
  def _test_simple( s, translation='' ):
    nterminals = 4
    Pkt = mk_ring_pkt( nterminals )
    src_pkts = mk_src_pkts( nterminals, [
      #    src  dst opq vc payload
      Pkt( 3,   0,  0,  0, 0xfaceb00c ),
    ])
    dst_pkts = ringnet_fl( src_pkts )
    th = TestHarness( Pkt, nterminals, src_pkts, dst_pkts )
    cmdline_opts={'dump_vcd':False, 'test_verilog':translation, 'dump_vtb':False}
    run_sim( th, cmdline_opts )

  def _test_cycle( s, translation='' ):
    nterminals = 4
    Pkt = mk_ring_pkt( nterminals )
    src_pkts = mk_src_pkts( nterminals, [
      #    src  dst opq vc payload
      Pkt( 0,   1,  0,  0, 0xfaceb00c ),
      Pkt( 1,   2,  1,  0, 0xdeadbeef ),
      Pkt( 2,   3,  2,  0, 0xbaadface ),
      Pkt( 3,   0,  0,  0, 0xfaceb00c ),
    ])
    dst_pkts = ringnet_fl( src_pkts )
    th = TestHarness( Pkt, nterminals, src_pkts, dst_pkts )
    cmdline_opts={'dump_vcd':False, 'test_verilog':translation, 'dump_vtb':False}
    run_sim( th, cmdline_opts )

  def _test_anti_cycle( s, translation='' ):
    nterminals = 4
    Pkt = mk_ring_pkt( nterminals )
    src_pkts = mk_src_pkts( nterminals, [
      #    src  dst opq vc payload
      Pkt( 0,   3,  0,  0, 0xfaceb00c ),
      Pkt( 1,   0,  1,  0, 0xdeadbeef ),
      Pkt( 2,   1,  2,  0, 0xbaadface ),
      Pkt( 3,   2,  0,  0, 0xfaceb00c ),
    ])
    dst_pkts = ringnet_fl( src_pkts )
    th = TestHarness( Pkt, nterminals, src_pkts, dst_pkts )
    cmdline_opts={'dump_vcd':False, 'test_verilog':translation, 'dump_vtb':False}
    run_sim( th, cmdline_opts )

  # Run each test with two additional backends
  def test_simple( self ):
    self._test_simple()

  def test_cycle( self ):
    self._test_cycle()

  def test_anti_cycle( self ):
    self._test_anti_cycle()

  def test_simple_verilog( self ):
    self._test_simple('zeros')

  def test_cycle_verilog( self ):
    self._test_cycle('zeros')

  def test_anti_cycle_verilog( self ):
    self._test_anti_cycle('zeros')

  def test_credit_line4( s, cmdline_opts ):
    nterminals = 4
    Pkt        = mk_ring_pkt( nterminals )
    src_pkts   = mk_src_pkts( nterminals, [
      #    src  dst opq vc payload
      Pkt( 0,   2,  0,  0, 0xfaceb00c ),
      Pkt( 1,   3,  1,  0, 0xdeadbeef ),
      Pkt( 2,   0,  2,  0, 0xbaadface ),
      Pkt( 3,   1,  3,  0, 0xcafebabe ),
      Pkt( 0,   3,  4,  0, 0x11111111 ),
      Pkt( 3,   0,  5,  0, 0x22222222 ),
    ])
    dst_pkts = ringnet_fl( src_pkts )
    th       = TestHarness( Pkt, nterminals, src_pkts, dst_pkts )
    th.set_param( 'top.dut.construct', credit_line=4 )
    th.set_param( 'top.sinks*.construct', initial_delay=10 )
    run_sim( th, cmdline_opts )

  def test_channel_latency_cycles( s, cmdline_opts ):
    # 4-node ring, 0 -> 2 traverses 2 hops; each hop adds chl_lat cycles.
    nterminals = 4
    hops       = 2
    Pkt        = mk_ring_pkt( nterminals )
    src_pkts   = mk_src_pkts( nterminals, [
      Pkt( 0, 2, 0, 0, 0xfaceb00c ),
    ])
    dst_pkts   = ringnet_fl( src_pkts )

    cycles = {}
    for chl_lat in ( 0, 1, 2 ):
      th = TestHarness( Pkt, nterminals, src_pkts, dst_pkts )
      th.set_param( 'top.dut.construct', chl_lat=chl_lat )
      run_sim( th, cmdline_opts, max_cycles=100 )
      cycles[ chl_lat ] = th.sim_cycle_count()

    assert cycles[1] - cycles[0] == hops
    assert cycles[2] - cycles[0] == 2 * hops

  def test_no_vc_id_and_exact_payload( s, cmdline_opts ):
    # Verify RingNetworkRTL works with a PacketType that has no .vc_id
    # field and preserves all packet fields bit-for-bit across dateline
    # crossings (including odd non-power-of-2 ring sizes).
    @bitstruct
    class SimpleRingPkt:
      src     : Bits3
      dst     : Bits3
      opaque  : Bits6
      payload : Bits20

    for nterminals in ( 3, 5 ):
      RingPos  = mk_ring_pos( nterminals )
      src_pkts = [ [] for _ in range( nterminals ) ]
      dst_pkts = [ [] for _ in range( nterminals ) ]
      for src in range( nterminals ):
        for dst in range( nterminals ):
          pkt = SimpleRingPkt( src, dst, ( src << 3 ) | dst,
                               ( src << 12 ) | ( dst << 4 ) | 0xa )
          src_pkts[ src ].append( pkt )
          dst_pkts[ dst ].append( pkt )

      # Use exact bitstruct equality (no cmp_fn masking vc_id mutation)
      th = TestHarness( SimpleRingPkt, nterminals, src_pkts, dst_pkts )
      th.set_param( 'top.sinks*.construct', cmp_fn=lambda a, b: a == b )
      run_sim( th, cmdline_opts, max_cycles=500 )
