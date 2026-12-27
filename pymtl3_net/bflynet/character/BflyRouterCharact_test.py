"""
==========================================================================
BflyRouterCharact_test.py
==========================================================================
Characterization test for BflyRouterRTL across k-ary n-fly parameters.

Author : Cheng Tan, Yanghui Ou
  Date : June 16, 2019; Dec 26, 2026
"""
import random
import pytest

from pymtl3 import *
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL

from pymtl3_net.bflynet.BflyRouterRTL import BflyRouterRTL
from pymtl3_net.ocnlib.ifcs.packets import encode_bfly_dst, mk_bfly_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_bfly_pos
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL as TestNetSinkRTL
from pymtl3_net.ocnlib.utils import run_sim

random.seed( 'deadbeef' )

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s,
    MsgType       = None,
    k_ary         = 2,
    n_fly         = 2,
    pos_r         = 0,
    pos_f         = 0,
    src_msgs      = [],
    sink_msgs     = [],
    src_initial   = 0,
    src_interval  = 0,
    sink_initial  = 0,
    sink_interval = 0,
  ):

    BflyPos = mk_bfly_pos( k_ary, n_fly )
    s.dut   = BflyRouterRTL( MsgType, BflyPos, k_ary, n_fly )

    s.srcs  = [ TestSrcRTL( MsgType, src_msgs[i], src_initial, src_interval )
                for i in range( k_ary ) ]
    s.sinks = [ TestNetSinkRTL( MsgType, sink_msgs[i], sink_initial,
                                sink_interval )
                for i in range( k_ary ) ]

    for i in range( s.dut.num_outports ):
      s.srcs[i].send //= s.dut.recv[i]
      s.dut.send[i]  //= s.sinks[i].recv

    s.dut.pos //= BflyPos( pos_r, pos_f )

  def done( s ):
    return (
      all( x.done() for x in s.srcs  ) and
      all( x.done() for x in s.sinks )
    )

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Test cases
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'src_number', list( range( 5 ) ) )
def test_random( src_number, cmdline_opts ):

  k_ary       = 10
  n_fly       = 1
  payload_wid = 12
  PacketType  = mk_bfly_pkt( k_ary, n_fly, opaque_nbits=4,
                             payload_nbits=payload_wid )
  src_packets  = [ [] for _ in range( k_ary ) ]
  sink_packets = [ [] for _ in range( k_ary ) ]

  src   = src_number
  pkt_n = 25
  for _ in range( pkt_n // k_ary ):
    for di in range( k_ary ):
      dst     = di * ( k_ary ** ( n_fly - 1 ) )
      bf_dst  = encode_bfly_dst( k_ary, n_fly, dst )
      payload = random.randint( 0, ( 1 << payload_wid ) - 1 )
      pkt     = PacketType( src, bf_dst, 0, payload )
      src_packets[ src % k_ary ].append( pkt )
      sink_packets[di].append( pkt )

  th = TestHarness( PacketType, k_ary, n_fly, 0, 0,
                    src_packets, sink_packets, 0, 0, 0, 0 )
  run_sim( th, cmdline_opts )

#-------------------------------------------------------------------------
# test_char
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'k_ary, n_fly',
  [
    ( 2, 6 ), ( 3, 4 ), ( 4, 3 ),
    ( 5, 2 ), ( 5, 3 ), ( 6, 2 ), ( 6, 3 ), ( 8, 2 ),
  ],
)
def test_char( k_ary, n_fly, cmdline_opts ):

  payload_wid  = 8
  PacketType   = mk_bfly_pkt( k_ary, n_fly, opaque_nbits=4,
                              payload_nbits=payload_wid )
  src_packets  = [ [] for _ in range( k_ary ) ]
  sink_packets = [ [] for _ in range( k_ary ) ]

  src   = 0
  pkt_n = 25
  for _ in range( pkt_n ):
    for di in range( k_ary ):
      dst     = di * ( k_ary ** ( n_fly - 1 ) )
      bf_dst  = encode_bfly_dst( k_ary, n_fly, dst )
      payload = random.randint( 0, ( 1 << payload_wid ) - 1 )
      pkt     = PacketType( src, bf_dst, 0, payload )
      src_packets[ src % k_ary ].append( pkt )
      sink_packets[di].append( pkt )

  th = TestHarness( PacketType, k_ary, n_fly, 1, 0,
                    src_packets, sink_packets, 0, 0, 0, 0 )

  opts = dict( cmdline_opts )
  opts.setdefault( 'test_verilog', 'zeros' )
  run_sim( th, cmdline_opts=opts )
