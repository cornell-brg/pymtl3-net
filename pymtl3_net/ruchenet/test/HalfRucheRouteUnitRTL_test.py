#=========================================================================
# HalfRucheRouteUnitRTL_test.py
#=========================================================================
# Directed stream tests for HalfRucheRouteUnitRTL covering full vs
# depopulated crossbars, ruche factors, input port constraints, and
# load-balancing routing algorithms.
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
  NUM_HALF_RUCHE_PORTS,
)
from pymtl3_net.ruchenet.HalfRucheRouteUnitRTL import (
  HalfRucheRouteUnitRTL,
  VALID_ROUTE_ALGOS,
)

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, ncols, nrows, pos_x, pos_y,
                 ruche_factor, in_port, depopulated, route_algo,
                 src_msgs, sink_msgs,
                 src_interval=0, sink_interval=0 ):

    MeshPos   = mk_mesh_pos( ncols, nrows )
    nports    = NUM_HALF_RUCHE_PORTS
    s.dut     = HalfRucheRouteUnitRTL(
      MsgType, MeshPos,
      num_outports = nports,
      ruche_factor = ruche_factor,
      in_port      = in_port,
      depopulated  = depopulated,
      route_algo   = route_algo,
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

def run_cases( ncols, nrows, pos_x, pos_y, ruche_factor, in_port,
               depopulated, route_algo, cases, cmdline_opts,
               src_interval=0, sink_interval=0 ):
  PacketType = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                            payload_nbits=16 )
  src_pkts   = []
  sink_pkts  = [ [] for _ in range( NUM_HALF_RUCHE_PORTS ) ]
  for idx, ( dst_x, dst_y, exp_dir ) in enumerate( cases ):
    pkt = PacketType( pos_x, pos_y, dst_x, dst_y, idx & 0xf, 0x100 + idx )
    src_pkts.append( pkt )
    sink_pkts[ exp_dir ].append( pkt )

  th = TestHarness(
    PacketType, ncols, nrows, pos_x, pos_y,
    ruche_factor, in_port, depopulated, route_algo,
    src_pkts, sink_pkts,
    src_interval  = src_interval,
    sink_interval = sink_interval,
  )
  run_sim( th, cmdline_opts, max_cycles=200 )

#-------------------------------------------------------------------------
# Directed tests
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'depopulated, exp_at_rf_e, exp_at_rf_w', [
  ( False, REAST, RWEST ),
  ( True,  EAST,  WEST  ),
])
def test_greedy_boundary( depopulated, exp_at_rf_e, exp_at_rf_w,
                          cmdline_opts ):
  # Positioned at (3, 1) in an 8x4 mesh with ruche_factor = 2
  cases = [
    ( 4, 1, EAST        ),  # dist 1 east  -> local EAST
    ( 5, 1, exp_at_rf_e ),  # dist 2 east  -> REAST (full) / EAST (depop)
    ( 6, 1, REAST       ),  # dist 3 east  -> REAST
    ( 2, 1, WEST        ),  # dist 1 west  -> local WEST
    ( 1, 1, exp_at_rf_w ),  # dist 2 west  -> RWEST (full) / WEST (depop)
    ( 0, 1, RWEST       ),  # dist 3 west  -> RWEST
    ( 3, 2, NORTH       ),  # dst_x match, +Y -> NORTH
    ( 3, 0, SOUTH       ),  # dst_x match, -Y -> SOUTH
    ( 3, 1, SELF        ),  # dst match       -> SELF
  ]
  run_cases( 8, 4, 3, 1, 2, SELF, depopulated, 'greedy',
             cases, cmdline_opts, src_interval=1, sink_interval=1 )

def test_rf0_always_local( cmdline_opts ):
  cases = [
    ( 7, 0, EAST  ),
    ( 4, 2, EAST  ),
    ( 0, 0, WEST  ),
    ( 2, 3, WEST  ),
    ( 3, 2, NORTH ),
    ( 3, 0, SOUTH ),
    ( 3, 1, SELF  ),
  ]
  run_cases( 8, 4, 3, 1, 0, SELF, False, 'greedy', cases, cmdline_opts )
  run_cases( 8, 4, 3, 1, 0, SELF, True,  'greedy', cases, cmdline_opts )

def test_rf1_parity_balances_even_odd( cmdline_opts ):
  # At pos_x = 0, odd distances use local EAST and even use ruche REAST
  cases = [
    ( 1, 0, EAST  ),  # dist 1 (odd)  -> local
    ( 2, 0, REAST ),  # dist 2 (even) -> ruche
    ( 3, 0, EAST  ),  # dist 3 (odd)  -> local
    ( 4, 0, REAST ),  # dist 4 (even) -> ruche
    ( 5, 0, EAST  ),  # dist 5 (odd)  -> local
    ( 6, 0, REAST ),  # dist 6 (even) -> ruche
  ]
  run_cases( 8, 1, 0, 0, 1, SELF, False, 'parity', cases, cmdline_opts )

def test_port_constraints( cmdline_opts ):
  # Fig. 4: WEST/EAST inputs never switch onto ruche channels
  run_cases(
    8, 1, 1, 0, 2, WEST, False, 'greedy',
    [ ( 3, 0, EAST ), ( 7, 0, EAST ), ( 1, 0, SELF ) ],
    cmdline_opts,
  )
  run_cases(
    8, 1, 6, 0, 2, EAST, False, 'greedy',
    [ ( 4, 0, WEST ), ( 0, 0, WEST ), ( 6, 0, SELF ) ],
    cmdline_opts,
  )
  # Arriving on RWEST must hop off onto local EAST before overshooting
  run_cases(
    8, 1, 2, 0, 2, RWEST, True, 'greedy',
    [ ( 3, 0, EAST ), ( 4, 0, EAST ), ( 5, 0, REAST ) ],
    cmdline_opts,
  )
  run_cases(
    8, 1, 2, 0, 2, RWEST, False, 'greedy',
    [ ( 3, 0, EAST ), ( 4, 0, REAST ), ( 5, 0, REAST ) ],
    cmdline_opts,
  )

@pytest.mark.parametrize( 'route_algo', VALID_ROUTE_ALGOS )
def test_all_route_algos_eject_and_turn_y( route_algo, cmdline_opts ):
  cases = [
    ( 3, 1, SELF  ),
    ( 3, 3, NORTH ),
    ( 3, 0, SOUTH ),
  ]
  run_cases( 8, 4, 3, 1, 2, SELF, True, route_algo, cases, cmdline_opts )
