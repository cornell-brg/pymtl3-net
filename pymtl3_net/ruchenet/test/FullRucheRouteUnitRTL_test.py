#=========================================================================
# FullRucheRouteUnitRTL_test.py
#=========================================================================
# Directed stream tests for FullRucheRouteUnitRTL covering 2D X/Y ruche
# boundaries, full vs depopulated crossbars, local-to-ruche constraints,
# X-to-Y ruche turns, and all static load-balancing routing algorithms.
#
# Author : Yanghui Ou
#   Date : Dec 24, 2026

import pytest

from pymtl3 import *
from pymtl3.stdlib.stream import SourceRTL, SinkRTL

from pymtl3_net.ocnlib.ifcs.packets import mk_mesh_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.ruchenet.directions import (
  NORTH,
  SOUTH,
  WEST,
  EAST,
  SELF,
  RWEST,
  REAST,
  RNORTH,
  RSOUTH,
  NUM_FULL_RUCHE_PORTS,
)
from pymtl3_net.ruchenet.FullRucheRouteUnitRTL import FullRucheRouteUnitRTL
from pymtl3_net.ruchenet.HalfRucheRouteUnitRTL import VALID_ROUTE_ALGOS

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, ncols, nrows, pos_x, pos_y,
                 ruche_factor_x, ruche_factor_y, in_port,
                 depopulated, route_algo, src_msgs, sink_msgs,
                 src_interval=0, sink_interval=0 ):

    MeshPos   = mk_mesh_pos( ncols, nrows )
    nports    = NUM_FULL_RUCHE_PORTS
    s.dut     = FullRucheRouteUnitRTL(
      MsgType, MeshPos,
      num_outports   = nports,
      ruche_factor_x = ruche_factor_x,
      ruche_factor_y = ruche_factor_y,
      in_port        = in_port,
      depopulated    = depopulated,
      route_algo     = route_algo,
    )
    s.dut.pos //= MeshPos( pos_x, pos_y )

    s.src   = SourceRTL( MsgType, src_msgs, 0, src_interval )
    s.sinks = [ SinkRTL( MsgType, sink_msgs[i], 0, sink_interval )
                for i in range( nports ) ]

    s.src.send //= s.dut.recv
    for i in range( nports ):
      s.dut.send[i] //= s.sinks[i].recv

  def done( s ):
    return s.src.done() and all( sink.done() for sink in s.sinks )

  def line_trace( s ):
    sinks_str = '|'.join( x.line_trace() for x in s.sinks )
    return f'{s.src.line_trace()} -> | {s.dut.line_trace()} | -> {sinks_str}'

#-------------------------------------------------------------------------
# Helper
#-------------------------------------------------------------------------

def run_cases( ncols, nrows, pos_x, pos_y, rf_x, rf_y, in_port,
               depopulated, route_algo, cases, cmdline_opts,
               src_interval=0, sink_interval=0 ):
  PacketType = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                            payload_nbits=16 )
  src_pkts   = []
  sink_pkts  = [ [] for _ in range( NUM_FULL_RUCHE_PORTS ) ]
  for idx, ( dst_x, dst_y, exp_dir ) in enumerate( cases ):
    pkt = PacketType( pos_x, pos_y, dst_x, dst_y, idx & 0xf, 0x100 + idx )
    src_pkts.append( pkt )
    sink_pkts[ exp_dir ].append( pkt )

  th = TestHarness(
    PacketType, ncols, nrows, pos_x, pos_y,
    rf_x, rf_y, in_port, depopulated, route_algo,
    src_pkts, sink_pkts,
    src_interval  = src_interval,
    sink_interval = sink_interval,
  )
  run_sim( th, cmdline_opts, max_cycles=200 )

#-------------------------------------------------------------------------
# Directed tests
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'depopulated, exp_e, exp_w, exp_n, exp_s', [
  ( False, REAST, RWEST, RNORTH, RSOUTH ),
  ( True,  EAST,  WEST,  NORTH,  SOUTH  ),
])
def test_greedy_2d_boundary( depopulated, exp_e, exp_w, exp_n, exp_s,
                             cmdline_opts ):
  # Positioned at (3, 3) in an 8x8 mesh with rf_x = 2, rf_y = 2
  cases = [
    ( 4, 3, EAST   ),  # dist_x 1 east  -> local EAST
    ( 5, 3, exp_e  ),  # dist_x 2 east  -> REAST (full) / EAST (depop)
    ( 6, 3, REAST  ),  # dist_x 3 east  -> REAST
    ( 2, 3, WEST   ),  # dist_x 1 west  -> local WEST
    ( 1, 3, exp_w  ),  # dist_x 2 west  -> RWEST (full) / WEST (depop)
    ( 0, 3, RWEST  ),  # dist_x 3 west  -> RWEST
    ( 3, 4, NORTH  ),  # dist_y 1 north -> local NORTH
    ( 3, 5, exp_n  ),  # dist_y 2 north -> RNORTH (full) / NORTH (depop)
    ( 3, 6, RNORTH ),  # dist_y 3 north -> RNORTH
    ( 3, 2, SOUTH  ),  # dist_y 1 south -> local SOUTH
    ( 3, 1, exp_s  ),  # dist_y 2 south -> RSOUTH (full) / SOUTH (depop)
    ( 3, 0, RSOUTH ),  # dist_y 3 south -> RSOUTH
    ( 3, 3, SELF   ),  # dst match      -> SELF
  ]
  run_cases( 8, 8, 3, 3, 2, 2, SELF, depopulated, 'greedy',
             cases, cmdline_opts, src_interval=1, sink_interval=1 )

def test_rf_zero_axes( cmdline_opts ):
  # rf_x = 0, rf_y = 2 -> local only along X, ruche along Y
  run_cases(
    8, 8, 3, 3, 0, 2, SELF, True, 'greedy',
    [ ( 7, 3, EAST ), ( 0, 3, WEST ), ( 3, 6, RNORTH ), ( 3, 0, RSOUTH ) ],
    cmdline_opts,
  )
  # rf_x = 2, rf_y = 0 -> ruche along X, local only along Y (Half Ruche)
  run_cases(
    8, 8, 3, 3, 2, 0, SELF, True, 'greedy',
    [ ( 7, 3, REAST ), ( 0, 3, RWEST ), ( 3, 6, NORTH ), ( 3, 0, SOUTH ) ],
    cmdline_opts,
  )

def test_port_constraints_and_xy_ruche_turn( cmdline_opts ):
  # Local WEST never enters X-ruche, but may turn into Y-ruche (RN/RS)
  run_cases(
    8, 8, 3, 3, 2, 2, WEST, True, 'greedy',
    [
      ( 7, 3, EAST   ),  # local-to-ruche X forbidden
      ( 3, 6, RNORTH ),  # X-to-Y turn enters Y-ruche (dist_y=3 > rf_y)
      ( 3, 5, NORTH  ),  # depop: dist_y=2 == rf_y -> local NORTH
      ( 3, 0, RSOUTH ),  # X-to-Y turn enters Y-ruche south
      ( 3, 3, SELF   ),
    ],
    cmdline_opts,
  )
  # Local SOUTH never enters Y-ruche (RNORTH)
  run_cases(
    8, 8, 3, 1, 2, 2, SOUTH, False, 'greedy',
    [ ( 3, 3, NORTH ), ( 3, 7, NORTH ), ( 3, 1, SELF ) ],
    cmdline_opts,
  )
  # RSOUTH pass-through hops off onto NORTH before overshooting (depop)
  run_cases(
    8, 8, 3, 2, 2, 2, RSOUTH, True, 'greedy',
    [ ( 3, 3, NORTH ), ( 3, 4, NORTH ), ( 3, 5, RNORTH ) ],
    cmdline_opts,
  )
  # Full crossbar allows RWEST -> RNORTH directly when dst_x matches
  run_cases(
    8, 8, 3, 3, 2, 2, RWEST, False, 'greedy',
    [ ( 3, 5, RNORTH ), ( 3, 1, RSOUTH ), ( 3, 3, SELF ) ],
    cmdline_opts,
  )

def test_y_parity_balances_even_odd( cmdline_opts ):
  cases = [
    ( 0, 1, NORTH  ),  # dist_y 1 (odd)  -> local
    ( 0, 2, RNORTH ),  # dist_y 2 (even) -> ruche
    ( 0, 3, NORTH  ),  # dist_y 3 (odd)  -> local
    ( 0, 4, RNORTH ),  # dist_y 4 (even) -> ruche
    ( 0, 5, NORTH  ),  # dist_y 5 (odd)  -> local
    ( 0, 6, RNORTH ),  # dist_y 6 (even) -> ruche
  ]
  run_cases( 1, 8, 0, 0, 1, 1, SELF, False, 'parity', cases, cmdline_opts )

@pytest.mark.parametrize( 'route_algo', VALID_ROUTE_ALGOS )
def test_all_route_algos_eject_and_local( route_algo, cmdline_opts ):
  cases = [
    ( 3, 3, SELF  ),
    ( 4, 3, EAST  ),
    ( 2, 3, WEST  ),
    ( 3, 4, NORTH ),
    ( 3, 2, SOUTH ),
  ]
  run_cases( 8, 8, 3, 3, 2, 2, SELF, True, route_algo, cases, cmdline_opts )

def test_route_algos_x_and_y_selection( cmdline_opts ):
  # src_parity: even pos_x/pos_y takes ruche, odd takes local (rf=2)
  run_cases(
    8, 8, 2, 2, 2, 2, SELF, False, 'src_parity',
    [ ( 5, 2, REAST ), ( 2, 5, RNORTH ) ], cmdline_opts,
  )
  run_cases(
    8, 8, 3, 3, 2, 2, SELF, False, 'src_parity',
    [ ( 6, 3, EAST ), ( 3, 6, NORTH ) ], cmdline_opts,
  )
  # xor_parity on Y-entry turn from WEST at (2, 2): even (2 ^ dst_y) -> RN
  run_cases(
    8, 8, 2, 2, 2, 2, WEST, False, 'xor_parity',
    [ ( 2, 4, RNORTH ), ( 2, 5, NORTH ), ( 2, 6, RNORTH ) ], cmdline_opts,
  )
  # block_alt (rf=2, full): dist 2,3 -> block 1 (local); 4,5 -> block 2
  run_cases(
    8, 8, 1, 1, 2, 2, SELF, False, 'block_alt',
    [
      ( 3, 1, EAST   ),  # dist_x=2 -> block 1 (odd)  -> local
      ( 5, 1, REAST  ),  # dist_x=4 -> block 2 (even) -> ruche
      ( 1, 4, NORTH  ),  # dist_y=3 -> block 1 (odd)  -> local
      ( 1, 6, RNORTH ),  # dist_y=5 -> block 2 (even) -> ruche
    ],
    cmdline_opts,
  )
  # thresh_2x (rf=2, depop=True -> min = 2*2 + 1 = 5)
  run_cases(
    8, 8, 1, 1, 2, 2, SELF, True, 'thresh_2x',
    [
      ( 5, 1, EAST   ),  # dist_x=4 < 5  -> local
      ( 6, 1, REAST  ),  # dist_x=5 >= 5 -> ruche
      ( 1, 5, NORTH  ),  # dist_y=4 < 5  -> local
      ( 1, 6, RNORTH ),  # dist_y=5 >= 5 -> ruche
    ],
    cmdline_opts,
  )
