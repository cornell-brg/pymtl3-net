#=========================================================================
# FullRucheNetworkRTL_test.py
#=========================================================================
# Directed, Hypothesis PBRT, and Verilator tests for FullRucheNetworkRTL.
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
from pymtl3_net.ruchenet.FullRucheNetworkRTL import FullRucheNetworkRTL
from pymtl3_net.ruchenet.HalfRucheNetworkRTL import HalfRucheNetworkRTL
from pymtl3_net.ruchenet.HalfRucheRouteUnitRTL import VALID_ROUTE_ALGOS

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, ncols, nrows, rf_x, rf_y, depopulated,
                 route_algo, src_msgs, sink_msgs,
                 src_initial=0, src_interval=0,
                 sink_initial=0, sink_interval=0 ):

    MeshPos       = mk_mesh_pos( ncols, nrows )
    s.num_routers = ncols * nrows
    s.dut         = FullRucheNetworkRTL(
      MsgType, MeshPos,
      ncols          = ncols,
      nrows          = nrows,
      ruche_factor_x = rf_x,
      ruche_factor_y = rf_y,
      depopulated    = depopulated,
      route_algo     = route_algo,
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
# Directed tests: 4x4 bit-complement across (rf_x, rf_y) and crossbar mode
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'rf_x, rf_y, depopulated', [
  ( 0, 0, True  ),
  ( 2, 0, True  ),
  ( 0, 2, True  ),
  ( 2, 2, False ),
  ( 2, 2, True  ),
  ( 3, 3, False ),
  ( 3, 3, True  ),
])
def test_4x4_bit_complement( rf_x, rf_y, depopulated, cmdline_opts ):
  ncols        = 4
  nrows        = 4
  n            = ncols * nrows
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  src_packets  = [ [] for _ in range( n ) ]
  sink_packets = [ [] for _ in range( n ) ]

  for src in range( n ):
    dst = ( n - 1 ) - src
    pkt = PacketType(
      src % ncols, src // ncols, dst % ncols, dst // ncols,
      src & 0xf, 0x100 + src,
    )
    src_packets[ src ].append( pkt )
    sink_packets[ dst ].append( pkt )

  th = TestHarness(
    PacketType, ncols, nrows, rf_x, rf_y, depopulated, 'greedy',
    src_packets, sink_packets,
  )
  run_sim( th, cmdline_opts )

#-------------------------------------------------------------------------
# Independent local_channels vs ruche_channels pipelining via set_param
#-------------------------------------------------------------------------

def test_independent_local_ruche_latency( cmdline_opts ):
  # Single packet (0, 0) -> (3, 3) on 4x4 Full Ruche (rf_x=2, rf_y=2,
  # depop=True): (0,0)-RE->(2,0)-E->(3,0)-RN->(3,2)-N->(3,3)
  # = 2 ruche hops + 2 local hops.
  ncols, nrows = 4, 4
  n            = ncols * nrows
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  src_packets  = [ [] for _ in range( n ) ]
  sink_packets = [ [] for _ in range( n ) ]
  pkt          = PacketType( 0, 0, 3, 3, 0, 0x5a5a )
  src_packets[0].append( pkt )
  sink_packets[ n - 1 ].append( pkt )

  cycles = {}
  for local_lat, ruche_lat in ( ( 0, 0 ), ( 1, 0 ), ( 0, 1 ) ):
    th = TestHarness(
      PacketType, ncols, nrows, 2, 2, True, 'greedy',
      src_packets, sink_packets,
    )
    if local_lat > 0:
      th.set_param( 'top.dut.local_channels*.construct', latency=local_lat )
    if ruche_lat > 0:
      th.set_param( 'top.dut.ruche_channels*.construct', latency=ruche_lat )
    run_sim( th, cmdline_opts, max_cycles=200 )
    cycles[ ( local_lat, ruche_lat ) ] = th.sim_cycle_count()

  assert cycles[ ( 1, 0 ) ] - cycles[ ( 0, 0 ) ] == 2
  assert cycles[ ( 0, 1 ) ] - cycles[ ( 0, 0 ) ] == 2

#-------------------------------------------------------------------------
# Y-axis all-to-all across all 6 routing algorithms
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'route_algo', VALID_ROUTE_ALGOS )
@pytest.mark.parametrize( 'depopulated', [ False, True ] )
def test_1x6_y_all_to_all_north( route_algo, depopulated, cmdline_opts ):
  ncols        = 1
  nrows        = 6
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  src_packets  = [ [] for _ in range( nrows ) ]
  sink_packets = [ [] for _ in range( nrows ) ]

  payload = 1
  for src in range( nrows ):
    for dst in range( src + 1, nrows ):
      pkt = PacketType( 0, src, 0, dst, dst & 0xf, payload )
      src_packets[ src ].append( pkt )
      sink_packets[ dst ].append( pkt )
      payload += 1

  th = TestHarness(
    PacketType, ncols, nrows, 2, 2, depopulated, route_algo,
    src_packets, sink_packets,
  )
  run_sim( th, cmdline_opts )

#-------------------------------------------------------------------------
# rf_y == 0 matches HalfRucheNetworkRTL cycle-for-cycle
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'depopulated', [ False, True ] )
def test_rf_y0_matches_half_ruche( depopulated, cmdline_opts ):
  ncols, nrows = 4, 3
  n            = ncols * nrows
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  MeshPos      = mk_mesh_pos( ncols, nrows )
  src_packets  = [ [] for _ in range( n ) ]
  sink_packets = [ [] for _ in range( n ) ]

  for src in range( n ):
    dst = ( n - 1 ) - src
    pkt = PacketType(
      src % ncols, src // ncols, dst % ncols, dst // ncols,
      src & 0xf, 0x400 + src,
    )
    src_packets[ src ].append( pkt )
    sink_packets[ dst ].append( pkt )

  th_full = TestHarness(
    PacketType, ncols, nrows, 2, 0, depopulated, 'greedy',
    src_packets, sink_packets,
  )
  run_sim( th_full, cmdline_opts )

  class HalfHarness( Component ):
    def construct( s ):
      s.dut   = HalfRucheNetworkRTL(
        PacketType, MeshPos,
        ncols=ncols, nrows=nrows, ruche_factor=2,
        depopulated=depopulated, route_algo='greedy',
      )
      cmp_fn  = lambda a, b: a.payload == b.payload
      s.srcs  = [ TestSrcRTL( PacketType, src_packets[i] )
                  for i in range( n ) ]
      s.sinks = [ TestNetSinkRTL( PacketType, sink_packets[i],
                                  cmp_fn=cmp_fn )
                  for i in range( n ) ]
      for i in range( n ):
        s.srcs[i].send //= s.dut.recv[i]
        s.dut.send[i]  //= s.sinks[i].recv

    def done( s ):
      return all( x.done() for x in s.srcs ) and \
             all( x.done() for x in s.sinks )

  th_half = HalfHarness()
  run_sim( th_half, cmdline_opts )
  assert th_full.sim_cycle_count() == th_half.sim_cycle_count()

#-------------------------------------------------------------------------
# Degenerate dimensions (1x1, 1x4, 4x1)
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'ncols, nrows', [ ( 1, 1 ), ( 1, 4 ), ( 4, 1 ) ] )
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
      src & 0xf, 0x200 + src,
    )
    src_packets[ src ].append( pkt )
    sink_packets[ dst ].append( pkt )

  th = TestHarness(
    PacketType, ncols, nrows, 2, 2, True, 'greedy',
    src_packets, sink_packets,
  )
  run_sim( th, cmdline_opts )

#-------------------------------------------------------------------------
# Hypothesis property-based random traffic test
#-------------------------------------------------------------------------

@st.composite
def full_ruche_strategy( draw ):
  ncols         = draw( st.integers( 1, 4 ) )
  nrows         = draw( st.integers( 1, 4 ) )
  rf_x          = draw( st.integers( 0, 3 ) )
  rf_y          = draw( st.integers( 0, 3 ) )
  depopulated   = draw( st.booleans() )
  route_algo    = draw( st.sampled_from( list( VALID_ROUTE_ALGOS ) ) )
  local_lat     = draw( st.integers( 0, 1 ) )
  ruche_lat     = draw( st.integers( 0, 1 ) )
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
    ncols, nrows, rf_x, rf_y, depopulated, route_algo,
    local_lat, ruche_lat, src_interval, sink_interval, pkts,
  )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 4 if os.environ.get( 'CI' ) else 15,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=full_ruche_strategy() )
def test_hypothesis_full_ruche( cfg, cmdline_opts ):
  (
    ncols, nrows, rf_x, rf_y, depopulated, route_algo,
    local_lat, ruche_lat, src_interval, sink_interval, pkts,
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
    PacketType, ncols, nrows, rf_x, rf_y, depopulated, route_algo,
    src_packets, sink_packets,
    src_interval  = src_interval,
    sink_interval = sink_interval,
  )
  has_local = ( nrows * ( ncols - 1 ) + ncols * ( nrows - 1 ) ) > 0
  has_ruche = (
    ( rf_x > 0 and ncols > rf_x ) or ( rf_y > 0 and nrows > rf_y )
  )
  if has_local and local_lat > 0:
    th.set_param( 'top.dut.local_channels*.construct', latency=local_lat )
  if has_ruche and ruche_lat > 0:
    th.set_param( 'top.dut.ruche_channels*.construct', latency=ruche_lat )
  run_sim( th, cmdline_opts, max_cycles=1500 )
