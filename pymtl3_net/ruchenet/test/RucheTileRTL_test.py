#=========================================================================
# RucheTileRTL_test.py
#=========================================================================
# Tests for Cornell NOCS 2020 tiled feedthrough wrappers:
#   - HalfRucheTileRTL / TiledHalfRucheNetworkRTL
#   - FullRucheTileRTL / TiledFullRucheNetworkRTL
#
# Verifies pin-level lane shifting, cycle-exact equivalence against
# HalfRucheNetworkRTL / FullRucheNetworkRTL, per-tile feedthrough
# pipelining via set_param, single-macro SV emission, Hypothesis PBRT,
# and Verilator co-simulation.
#
# Author : Yanghui Ou
#   Date : Dec 24, 2026

import os
import re

import hypothesis
from hypothesis import strategies as st
import pytest

from pymtl3 import *
from pymtl3.passes.backends.verilog import VerilogTranslationPass
from pymtl3.stdlib.stream import SourceRTL, SinkRTL

from pymtl3_net.ocnlib.ifcs.packets import mk_mesh_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.ruchenet.FullRucheNetworkRTL import FullRucheNetworkRTL
from pymtl3_net.ruchenet.FullRucheTileRTL import FullRucheTileRTL
from pymtl3_net.ruchenet.HalfRucheNetworkRTL import HalfRucheNetworkRTL
from pymtl3_net.ruchenet.HalfRucheRouteUnitRTL import VALID_ROUTE_ALGOS
from pymtl3_net.ruchenet.HalfRucheTileRTL import HalfRucheTileRTL
from pymtl3_net.ruchenet.TiledFullRucheNetworkRTL import (
  TiledFullRucheNetworkRTL,
)
from pymtl3_net.ruchenet.TiledHalfRucheNetworkRTL import (
  TiledHalfRucheNetworkRTL,
)

#-------------------------------------------------------------------------
# Network TestHarness (works for both direct and tiled networks)
#-------------------------------------------------------------------------

class NetHarness( Component ):

  def construct( s, NetCls, MsgType, ncols, nrows, net_kwargs,
                 src_msgs, sink_msgs, src_interval=0, sink_interval=0 ):
    MeshPos       = mk_mesh_pos( ncols, nrows )
    s.num_routers = ncols * nrows
    s.dut         = NetCls(
      MsgType, MeshPos,
      ncols = ncols,
      nrows = nrows,
      **net_kwargs,
    )
    cmp_fn  = lambda a, b: a.payload == b.payload
    s.srcs  = [ SourceRTL( MsgType, src_msgs[i], 0, src_interval )
                for i in range( s.num_routers ) ]
    s.sinks = [ NetSinkRTL( MsgType, sink_msgs[i], 0, sink_interval,
                            cmp_fn=cmp_fn )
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
# Pin-level tile lane-shifting feedthrough test (FullRucheTileRTL rf=3)
#-------------------------------------------------------------------------

class TileLaneShiftHarness( Component ):

  def construct( s, MsgType, MeshPos, rf_x, rf_y,
                 e_msgs, w_msgs, n_msgs, s_msgs ):
    s.dut = FullRucheTileRTL(
      MsgType, MeshPos,
      ruche_factor_x = rf_x,
      ruche_factor_y = rf_y,
      depopulated    = True,
    )
    s.dut.pos //= MeshPos( 2, 2 )

    # Tie off unused terminal and local N/S/W/E ports
    s.dut.recv.val       //= Bits1(0)
    s.dut.recv.msg       //= MsgType()
    s.dut.send.rdy       //= Bits1(0)
    s.dut.recv_north.val //= Bits1(0)
    s.dut.recv_north.msg //= MsgType()
    s.dut.send_north.rdy //= Bits1(0)
    s.dut.recv_south.val //= Bits1(0)
    s.dut.recv_south.msg //= MsgType()
    s.dut.send_south.rdy //= Bits1(0)
    s.dut.recv_west.val  //= Bits1(0)
    s.dut.recv_west.msg  //= MsgType()
    s.dut.send_west.rdy  //= Bits1(0)
    s.dut.recv_east.val  //= Bits1(0)
    s.dut.recv_east.msg  //= MsgType()
    s.dut.send_east.rdy  //= Bits1(0)

    # Tie off router launch (lane 0) and deliver (lane rf-1) edges
    s.dut.send_reast[0].rdy           //= Bits1(0)
    s.dut.send_rwest[0].rdy           //= Bits1(0)
    s.dut.send_rnorth[0].rdy          //= Bits1(0)
    s.dut.send_rsouth[0].rdy          //= Bits1(0)
    s.dut.recv_rwest[ rf_x - 1 ].val  //= Bits1(0)
    s.dut.recv_rwest[ rf_x - 1 ].msg  //= MsgType()
    s.dut.recv_reast[ rf_x - 1 ].val  //= Bits1(0)
    s.dut.recv_reast[ rf_x - 1 ].msg  //= MsgType()
    s.dut.recv_rsouth[ rf_y - 1 ].val //= Bits1(0)
    s.dut.recv_rsouth[ rf_y - 1 ].msg //= MsgType()
    s.dut.recv_rnorth[ rf_y - 1 ].val //= Bits1(0)
    s.dut.recv_rnorth[ rf_y - 1 ].msg //= MsgType()

    # Drive every feedthrough lane k -> k + 1 across all 4 directions
    s.src_e = [ SourceRTL( MsgType, e_msgs[k] ) for k in range( rf_x - 1 ) ]
    s.snk_e = [ SinkRTL  ( MsgType, e_msgs[k] ) for k in range( rf_x - 1 ) ]
    s.src_w = [ SourceRTL( MsgType, w_msgs[k] ) for k in range( rf_x - 1 ) ]
    s.snk_w = [ SinkRTL  ( MsgType, w_msgs[k] ) for k in range( rf_x - 1 ) ]
    s.src_n = [ SourceRTL( MsgType, n_msgs[k] ) for k in range( rf_y - 1 ) ]
    s.snk_n = [ SinkRTL  ( MsgType, n_msgs[k] ) for k in range( rf_y - 1 ) ]
    s.src_s = [ SourceRTL( MsgType, s_msgs[k] ) for k in range( rf_y - 1 ) ]
    s.snk_s = [ SinkRTL  ( MsgType, s_msgs[k] ) for k in range( rf_y - 1 ) ]

    for k in range( rf_x - 1 ):
      s.src_e[k].send             //= s.dut.recv_rwest[k]
      s.dut.send_reast[ k + 1 ]   //= s.snk_e[k].recv
      s.src_w[k].send             //= s.dut.recv_reast[k]
      s.dut.send_rwest[ k + 1 ]   //= s.snk_w[k].recv

    for k in range( rf_y - 1 ):
      s.src_n[k].send             //= s.dut.recv_rsouth[k]
      s.dut.send_rnorth[ k + 1 ]  //= s.snk_n[k].recv
      s.src_s[k].send             //= s.dut.recv_rnorth[k]
      s.dut.send_rsouth[ k + 1 ]  //= s.snk_s[k].recv

  def done( s ):
    return (
      all( x.done() for x in s.src_e + s.snk_e ) and
      all( x.done() for x in s.src_w + s.snk_w ) and
      all( x.done() for x in s.src_n + s.snk_n ) and
      all( x.done() for x in s.src_s + s.snk_s )
    )

def test_tile_feedthrough_lane_shift( cmdline_opts ):
  PacketType = mk_mesh_pkt( 8, 8, opaque_nbits=4, vc=1, payload_nbits=16 )
  MeshPos    = mk_mesh_pos( 8, 8 )
  rf_x, rf_y = 3, 3

  e_msgs = [ [ PacketType( 0, 2, 7, 2, k, 0x100 + k ) ] for k in range( 2 ) ]
  w_msgs = [ [ PacketType( 7, 2, 0, 2, k, 0x200 + k ) ] for k in range( 2 ) ]
  n_msgs = [ [ PacketType( 2, 0, 2, 7, k, 0x300 + k ) ] for k in range( 2 ) ]
  s_msgs = [ [ PacketType( 2, 7, 2, 0, k, 0x400 + k ) ] for k in range( 2 ) ]

  th = TileLaneShiftHarness(
    PacketType, MeshPos, rf_x, rf_y, e_msgs, w_msgs, n_msgs, s_msgs,
  )
  run_sim( th, cmdline_opts, max_cycles=100 )

#-------------------------------------------------------------------------
# Helper: bit-complement traffic generator
#-------------------------------------------------------------------------

def mk_bit_complement( ncols, nrows, PacketType ):
  n            = ncols * nrows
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
  return src_packets, sink_packets

#-------------------------------------------------------------------------
# Cycle-exact equivalence: TiledHalfRucheNetworkRTL == HalfRucheNetworkRTL
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'ruche_factor, depopulated, route_algo', [
  ( 0, True,  'greedy'     ),
  ( 1, False, 'parity'     ),
  ( 2, True,  'greedy'     ),
  ( 2, False, 'src_parity' ),
  ( 3, True,  'greedy'     ),
])
def test_tiled_half_matches_direct( ruche_factor, depopulated,
                                    route_algo, cmdline_opts ):
  ncols, nrows = 4, 2
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  src_pkts, sink_pkts = mk_bit_complement( ncols, nrows, PacketType )
  kwargs = dict(
    ruche_factor = ruche_factor,
    depopulated  = depopulated,
    route_algo   = route_algo,
  )

  th_tiled = NetHarness(
    TiledHalfRucheNetworkRTL, PacketType, ncols, nrows, kwargs,
    src_pkts, sink_pkts,
  )
  run_sim( th_tiled, cmdline_opts )

  th_direct = NetHarness(
    HalfRucheNetworkRTL, PacketType, ncols, nrows, kwargs,
    src_pkts, sink_pkts,
  )
  run_sim( th_direct )
  assert th_tiled.sim_cycle_count() == th_direct.sim_cycle_count()

#-------------------------------------------------------------------------
# Cycle-exact equivalence: TiledFullRucheNetworkRTL == FullRucheNetworkRTL
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'ncols, nrows, rf_x, rf_y, depopulated', [
  ( 3, 3, 0, 0, True  ),
  ( 3, 3, 2, 0, True  ),
  ( 3, 3, 0, 2, True  ),
  ( 3, 3, 2, 2, False ),
  ( 3, 3, 2, 2, True  ),
  ( 4, 4, 3, 3, True  ),
])
def test_tiled_full_matches_direct( ncols, nrows, rf_x, rf_y,
                                    depopulated, cmdline_opts ):
  PacketType          = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                                     payload_nbits=16 )
  src_pkts, sink_pkts = mk_bit_complement( ncols, nrows, PacketType )
  kwargs = dict(
    ruche_factor_x = rf_x,
    ruche_factor_y = rf_y,
    depopulated    = depopulated,
    route_algo     = 'greedy',
  )

  th_tiled = NetHarness(
    TiledFullRucheNetworkRTL, PacketType, ncols, nrows, kwargs,
    src_pkts, sink_pkts,
  )
  run_sim( th_tiled, cmdline_opts )

  th_direct = NetHarness(
    FullRucheNetworkRTL, PacketType, ncols, nrows, kwargs,
    src_pkts, sink_pkts,
  )
  run_sim( th_direct )
  assert th_tiled.sim_cycle_count() == th_direct.sim_cycle_count()

#-------------------------------------------------------------------------
# Per-tile feedthrough pipelining via set_param (Cornell NOCS 2020)
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'rf_x, rf_y, depopulated, exp_delta', [
  # (0,0)-RE->(2,0)-E->(3,0)-RN->(3,2)-N->(3,3): 1 X-fwd + 1 Y-fwd = +2
  ( 2, 2, True,  2 ),
  # (0,0)-RE->(3,0)-RN->(3,3): 2 X-fwd + 2 Y-fwd = +4
  ( 3, 3, False, 4 ),
])
def test_tiled_feedthrough_pipelining( rf_x, rf_y, depopulated, exp_delta,
                                       cmdline_opts ):
  ncols, nrows = 4, 4
  n            = ncols * nrows
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  src_pkts     = [ [] for _ in range( n ) ]
  sink_pkts    = [ [] for _ in range( n ) ]
  pkt          = PacketType( 0, 0, 3, 3, 0, 0xbeef )
  src_pkts[0].append( pkt )
  sink_pkts[ n - 1 ].append( pkt )

  kwargs = dict(
    ruche_factor_x = rf_x,
    ruche_factor_y = rf_y,
    depopulated    = depopulated,
    route_algo     = 'greedy',
  )

  th_comb = NetHarness(
    TiledFullRucheNetworkRTL, PacketType, ncols, nrows, kwargs,
    src_pkts, sink_pkts,
  )
  run_sim( th_comb, max_cycles=200 )

  th_pipe = NetHarness(
    TiledFullRucheNetworkRTL, PacketType, ncols, nrows, kwargs,
    src_pkts, sink_pkts,
  )
  th_pipe.set_param( 'top.dut.tiles*.fwd_*.construct', latency=1 )
  run_sim( th_pipe, cmdline_opts, max_cycles=200 )

  assert th_pipe.sim_cycle_count() - th_comb.sim_cycle_count() == exp_delta

def test_tiled_half_fwd_and_local_pipelining( cmdline_opts ):
  # Single packet (0, 0) -> (3, 1) on 4x2 TiledHalfRucheNetworkRTL
  # (rf=3, full): (0,0)-RE->(3,0)-N->(3,1) = 2 X-fwd + 1 local N hop.
  ncols, nrows = 4, 2
  n            = ncols * nrows
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  src_pkts     = [ [] for _ in range( n ) ]
  sink_pkts    = [ [] for _ in range( n ) ]
  pkt          = PacketType( 0, 0, 3, 1, 0, 0xcafe )
  src_pkts[0].append( pkt )
  sink_pkts[ n - 1 ].append( pkt )

  kwargs = dict( ruche_factor=3, depopulated=False, route_algo='greedy' )

  th_base = NetHarness(
    TiledHalfRucheNetworkRTL, PacketType, ncols, nrows, kwargs,
    src_pkts, sink_pkts,
  )
  run_sim( th_base, max_cycles=200 )

  th_fwd = NetHarness(
    TiledHalfRucheNetworkRTL, PacketType, ncols, nrows, kwargs,
    src_pkts, sink_pkts,
  )
  th_fwd.set_param( 'top.dut.tiles*.fwd_*.construct', latency=1 )
  run_sim( th_fwd, cmdline_opts, max_cycles=200 )

  th_loc = NetHarness(
    TiledHalfRucheNetworkRTL, PacketType, ncols, nrows, kwargs,
    src_pkts, sink_pkts,
  )
  th_loc.set_param( 'top.dut.local_channels*.construct', latency=1 )
  run_sim( th_loc, cmdline_opts, max_cycles=200 )

  assert th_fwd.sim_cycle_count() - th_base.sim_cycle_count() == 2
  assert th_loc.sim_cycle_count() - th_base.sim_cycle_count() == 1

#-------------------------------------------------------------------------
# Degenerate dimensions (1x1, 1x4, 4x1)
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'ncols, nrows', [ ( 1, 1 ), ( 1, 4 ), ( 4, 1 ) ] )
def test_tiled_degenerate_dims( ncols, nrows, cmdline_opts ):
  n          = ncols * nrows
  PacketType = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                            payload_nbits=16 )
  src_pkts   = [ [] for _ in range( n ) ]
  sink_pkts  = [ [] for _ in range( n ) ]
  for src in range( n ):
    dst = ( src + 1 ) % n
    pkt = PacketType(
      src % ncols, src // ncols, dst % ncols, dst // ncols,
      src & 0xf, 0x200 + src,
    )
    src_pkts[ src ].append( pkt )
    sink_pkts[ dst ].append( pkt )

  th = NetHarness(
    TiledFullRucheNetworkRTL, PacketType, ncols, nrows,
    dict( ruche_factor_x=2, ruche_factor_y=2, depopulated=True ),
    src_pkts, sink_pkts,
  )
  run_sim( th, cmdline_opts )

#-------------------------------------------------------------------------
# Single-macro SystemVerilog verification (1 identical tile definition)
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'NetCls, tile_prefix, net_kwargs', [
  ( TiledHalfRucheNetworkRTL, 'HalfRucheTileRTL',
    dict( ruche_factor=2 ) ),
  ( TiledFullRucheNetworkRTL, 'FullRucheTileRTL',
    dict( ruche_factor_x=2, ruche_factor_y=2 ) ),
])
def test_single_macro_verilog_structure( NetCls, tile_prefix, net_kwargs,
                                         tmp_path ):
  ncols, nrows = 3, 3
  PacketType   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                              payload_nbits=16 )
  MeshPos      = mk_mesh_pos( ncols, nrows )
  dut          = NetCls(
    PacketType, MeshPos,
    ncols=ncols, nrows=nrows, **net_kwargs,
  )
  dut.elaborate()
  dut.set_metadata( VerilogTranslationPass.enable, True )
  sv_path = tmp_path / f'{tile_prefix.lower()}_net.v'
  dut.set_metadata(
    VerilogTranslationPass.explicit_file_name, str( sv_path ),
  )
  dut.apply( VerilogTranslationPass() )

  sv        = sv_path.read_text()
  tile_defs = re.findall( rf'^module\s+({tile_prefix}\w*)', sv, re.M )
  assert len( tile_defs ) == 1
  tile_mod  = tile_defs[0]
  tile_inst = re.findall( rf'^\s*{tile_mod}\s+tiles__\d+', sv, re.M )
  assert len( tile_inst ) == ncols * nrows
  assert 'ruche_channels' not in sv

#-------------------------------------------------------------------------
# Hypothesis property-based random traffic test (TiledFullRucheNetworkRTL)
#-------------------------------------------------------------------------

@st.composite
def tiled_full_ruche_strategy( draw ):
  ncols        = draw( st.integers( 1, 4 ) )
  nrows        = draw( st.integers( 1, 4 ) )
  rf_x         = draw( st.integers( 0, 3 ) )
  rf_y         = draw( st.integers( 0, 3 ) )
  depopulated  = draw( st.booleans() )
  route_algo   = draw( st.sampled_from( list( VALID_ROUTE_ALGOS ) ) )
  fwd_lat      = draw( st.integers( 0, 1 ) )
  src_interval = draw( st.integers( 0, 2 ) )
  snk_interval = draw( st.integers( 0, 2 ) )
  npkts        = draw( st.integers( 1, 20 ) )
  pkts         = []
  for _ in range( npkts ):
    sx      = draw( st.integers( 0, ncols - 1 ) )
    sy      = draw( st.integers( 0, nrows - 1 ) )
    dx      = draw( st.integers( 0, ncols - 1 ) )
    dy      = draw( st.integers( 0, nrows - 1 ) )
    payload = draw( st.integers( 0, 0xffff ) )
    pkts.append( ( sx, sy, dx, dy, payload ) )
  return (
    ncols, nrows, rf_x, rf_y, depopulated, route_algo,
    fwd_lat, src_interval, snk_interval, pkts,
  )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 4 if os.environ.get( 'CI' ) else 12,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=tiled_full_ruche_strategy() )
def test_hypothesis_tiled_full_ruche( cfg, cmdline_opts ):
  (
    ncols, nrows, rf_x, rf_y, depopulated, route_algo,
    fwd_lat, src_interval, snk_interval, pkts,
  ) = cfg
  n          = ncols * nrows
  PacketType = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                            payload_nbits=16 )
  src_pkts   = [ [] for _ in range( n ) ]
  sink_pkts  = [ [] for _ in range( n ) ]

  for idx, ( sx, sy, dx, dy, payload ) in enumerate( pkts ):
    src = sy * ncols + sx
    dst = dy * ncols + dx
    pkt = PacketType( sx, sy, dx, dy, idx & 0xf, payload )
    src_pkts[ src ].append( pkt )
    sink_pkts[ dst ].append( pkt )

  th = NetHarness(
    TiledFullRucheNetworkRTL, PacketType, ncols, nrows,
    dict(
      ruche_factor_x = rf_x,
      ruche_factor_y = rf_y,
      depopulated    = depopulated,
      route_algo     = route_algo,
    ),
    src_pkts, sink_pkts,
    src_interval  = src_interval,
    sink_interval = snk_interval,
  )
  if fwd_lat > 0 and ( rf_x > 1 or rf_y > 1 ):
    th.set_param( 'top.dut.tiles*.fwd_*.construct', latency=fwd_lat )
  run_sim( th, cmdline_opts, max_cycles=1500 )
