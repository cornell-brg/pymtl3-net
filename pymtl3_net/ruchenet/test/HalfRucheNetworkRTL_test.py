#=========================================================================
# HalfRucheNetworkRTL_test.py
#=========================================================================
# Directed, Hypothesis PBRT, and Verilator tests for HalfRucheNetworkRTL.
#
# Author : Yanghui Ou
#   Date : Dec 24, 2026

import os

import hypothesis
from hypothesis import strategies as st
import pytest

from pymtl3 import *
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL

from pymtl3_net.ocnlib.ifcs.packets import mk_mesh_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL as TestNetSinkRTL
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.ruchenet.HalfRucheNetworkRTL import HalfRucheNetworkRTL
from pymtl3_net.ruchenet.HalfRucheRouteUnitRTL import VALID_ROUTE_ALGOS

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, ncols, nrows, ruche_factor, depopulated,
                 route_algo, src_msgs, sink_msgs,
                 src_initial=0, src_interval=0,
                 sink_initial=0, sink_interval=0 ):

    MeshPos       = mk_mesh_pos( ncols, nrows )
    s.num_routers = ncols * nrows
    s.dut         = HalfRucheNetworkRTL(
      MsgType, MeshPos,
      ncols        = ncols,
      nrows        = nrows,
      ruche_factor = ruche_factor,
      depopulated  = depopulated,
      route_algo   = route_algo,
    )
    cmp_fn = lambda a, b: a.payload == b.payload

    s.srcs  = [ TestSrcRTL( MsgType, src_msgs[i], src_initial,
                            src_interval )
                for i in range( s.num_routers ) ]
    s.sinks = [ TestNetSinkRTL( MsgType, sink_msgs[i], sink_initial,
                                sink_interval, cmp_fn=cmp_fn )
                for i in range( s.num_routers ) ]

    for i in range( s.num_routers ):
      s.srcs[i].send //= s.dut.recv[i]
      s.dut.send[i]  //= s.sinks[i].recv

  def done( s ):
    return all( x.done() for x in s.srcs ) and \
           all( x.done() for x in s.sinks )

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Directed tests: 4x2 mesh across ruche factors and crossbar modes
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'ruche_factor', [ 0, 1, 2, 3 ] )
@pytest.mark.parametrize( 'depopulated', [ False, True ] )
def test_4x2_bit_complement( ruche_factor, depopulated, cmdline_opts ):
  ncols        = 4
  nrows        = 2
  n            = ncols * nrows
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  src_packets  = [ [] for _ in range( n ) ]
  sink_packets = [ [] for _ in range( n ) ]

  for src in range( n ):
    dst = ( n - 1 ) - src
    pkt = PacketType(
      src % ncols, src // ncols, dst % ncols, dst // ncols,
      src, 0x100 + src,
    )
    src_packets[ src ].append( pkt )
    sink_packets[ dst ].append( pkt )

  th = TestHarness(
    PacketType, ncols, nrows, ruche_factor, depopulated, 'greedy',
    src_packets, sink_packets,
  )
  run_sim( th, cmdline_opts )

#-------------------------------------------------------------------------
# Pipelined channel latency via set_param
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'depopulated', [ False, True ] )
def test_4x2_channel_latency( depopulated, cmdline_opts ):
  ncols        = 4
  nrows        = 2
  n            = ncols * nrows
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  src_packets  = [ [] for _ in range( n ) ]
  sink_packets = [ [] for _ in range( n ) ]

  for src in range( n ):
    dst = ( n - 1 ) - src
    pkt = PacketType(
      src % ncols, src // ncols, dst % ncols, dst // ncols,
      src, 0x300 + src,
    )
    src_packets[ src ].append( pkt )
    sink_packets[ dst ].append( pkt )

  th = TestHarness(
    PacketType, ncols, nrows, 2, depopulated, 'greedy',
    src_packets, sink_packets,
    src_interval  = 1,
    sink_interval = 1,
  )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  run_sim( th, cmdline_opts )

#-------------------------------------------------------------------------
# All load-balancing routing algorithms on 1x8 unidirectional all-to-all
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'route_algo', VALID_ROUTE_ALGOS )
@pytest.mark.parametrize( 'ruche_factor', [ 1, 2, 3 ] )
@pytest.mark.parametrize( 'depopulated', [ False, True ] )
def test_1x8_all_to_all_east( route_algo, ruche_factor, depopulated,
                              cmdline_opts ):
  ncols        = 8
  nrows        = 1
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  src_packets  = [ [] for _ in range( ncols ) ]
  sink_packets = [ [] for _ in range( ncols ) ]

  payload = 1
  for src in range( ncols ):
    for dst in range( src + 1, ncols ):
      pkt = PacketType( src, 0, dst, 0, dst & 0xf, payload )
      src_packets[ src ].append( pkt )
      sink_packets[ dst ].append( pkt )
      payload += 1

  th = TestHarness(
    PacketType, ncols, nrows, ruche_factor, depopulated, route_algo,
    src_packets, sink_packets,
  )
  run_sim( th, cmdline_opts )

#-------------------------------------------------------------------------
# Degenerate dimensions (1x1, 1x3, 3x1)
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'ncols, nrows', [ ( 1, 1 ), ( 1, 3 ), ( 3, 1 ) ] )
def test_degenerate_dims( ncols, nrows, cmdline_opts ):
  n            = ncols * nrows
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  src_packets  = [ [] for _ in range( n ) ]
  sink_packets = [ [] for _ in range( n ) ]

  for src in range( n ):
    dst = ( src + 1 ) % n
    pkt = PacketType(
      src % ncols, src // ncols, dst % ncols, dst // ncols,
      src, 0x200 + src,
    )
    src_packets[ src ].append( pkt )
    sink_packets[ dst ].append( pkt )

  th = TestHarness(
    PacketType, ncols, nrows, 2, True, 'greedy',
    src_packets, sink_packets,
  )
  run_sim( th, cmdline_opts )

#-------------------------------------------------------------------------
# Hypothesis property-based random traffic test
#-------------------------------------------------------------------------

@st.composite
def half_ruche_strategy( draw ):
  ncols         = draw( st.integers( 1, 6 ) )
  nrows         = draw( st.integers( 1, 4 ) )
  ruche_factor  = draw( st.integers( 0, 3 ) )
  depopulated   = draw( st.booleans() )
  route_algo    = draw( st.sampled_from( list( VALID_ROUTE_ALGOS ) ) )
  chl_lat       = draw( st.integers( 0, 1 ) )
  src_interval  = draw( st.integers( 0, 2 ) )
  sink_interval = draw( st.integers( 0, 2 ) )
  npkts         = draw( st.integers( 1, 24 ) )
  pkts          = []
  for _ in range( npkts ):
    sx      = draw( st.integers( 0, ncols - 1 ) )
    sy      = draw( st.integers( 0, nrows - 1 ) )
    dx      = draw( st.integers( 0, ncols - 1 ) )
    dy      = draw( st.integers( 0, nrows - 1 ) )
    payload = draw( st.integers( 0, 0xffff ) )
    pkts.append( ( sx, sy, dx, dy, payload ) )
  return (
    ncols, nrows, ruche_factor, depopulated, route_algo,
    chl_lat, src_interval, sink_interval, pkts,
  )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 4 if os.environ.get( 'CI' ) else 15,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=half_ruche_strategy() )
def test_hypothesis_half_ruche( cfg, cmdline_opts ):
  (
    ncols, nrows, ruche_factor, depopulated, route_algo,
    chl_lat, src_interval, sink_interval, pkts,
  ) = cfg
  n            = ncols * nrows
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  src_packets  = [ [] for _ in range( n ) ]
  sink_packets = [ [] for _ in range( n ) ]

  for idx, ( sx, sy, dx, dy, payload ) in enumerate( pkts ):
    src = sy * ncols + sx
    dst = dy * ncols + dx
    pkt = PacketType( sx, sy, dx, dy, idx & 0xf, payload )
    src_packets[ src ].append( pkt )
    sink_packets[ dst ].append( pkt )

  th = TestHarness(
    PacketType, ncols, nrows, ruche_factor, depopulated, route_algo,
    src_packets, sink_packets,
    src_interval  = src_interval,
    sink_interval = sink_interval,
  )
  if n > 1 and chl_lat > 0:
    th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  run_sim( th, cmdline_opts, max_cycles=1500 )
