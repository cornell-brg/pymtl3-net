#=========================================================================
# FullRucheRouterRTL_test.py
#=========================================================================
# Directed tests for FullRucheRouterRTL verifying 9-port crossbar
# population (45 full vs 33 depopulated crosspoints) and DOR-X routing.
#
# Author : Yanghui Ou
#   Date : Dec 24, 2026

import pytest

from pymtl3 import *
from pymtl3.stdlib.stream import SourceRTL

from pymtl3_net.ocnlib.ifcs.packets import mk_mesh_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL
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
from pymtl3_net.ruchenet.FullRucheRouterRTL import (
  FullRucheRouterRTL,
  FULL_XBAR_MAP_FULL,
  FULL_XBAR_MAP_DEPOP,
)

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, ncols, nrows, pos_x, pos_y,
                 rf_x, rf_y, depopulated, route_algo,
                 src_msgs, sink_msgs,
                 src_interval=0, sink_interval=0 ):

    MeshPos   = mk_mesh_pos( ncols, nrows )
    nports    = NUM_FULL_RUCHE_PORTS
    s.dut     = FullRucheRouterRTL(
      MsgType, MeshPos,
      ruche_factor_x = rf_x,
      ruche_factor_y = rf_y,
      depopulated    = depopulated,
      route_algo     = route_algo,
    )
    s.dut.pos //= MeshPos( pos_x, pos_y )

    cmp_fn  = lambda a, b: a.payload == b.payload
    s.srcs  = [ SourceRTL( MsgType, src_msgs[i], 0, src_interval )
                for i in range( nports ) ]
    s.sinks = [ NetSinkRTL( MsgType, sink_msgs[i], 0, sink_interval,
                            cmp_fn=cmp_fn )
                for i in range( nports ) ]

    for i in range( nports ):
      s.srcs[i].send //= s.dut.recv[i]
      s.dut.send[i]  //= s.sinks[i].recv

  def done( s ):
    return all( x.done() for x in s.srcs ) and \
           all( x.done() for x in s.sinks )

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Directed 9-port router traffic and crossbar population tests
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'depopulated, expected_map, total_xpts', [
  ( False, FULL_XBAR_MAP_FULL,  45 ),
  ( True,  FULL_XBAR_MAP_DEPOP, 33 ),
])
def test_router_9port_routing( depopulated, expected_map, total_xpts,
                               cmdline_opts ):
  ncols      = 8
  nrows      = 8
  pos_x      = 3
  pos_y      = 3
  PacketType = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                            payload_nbits=16 )
  MeshPos    = mk_mesh_pos( ncols, nrows )

  # Verify exact crossbar input radix per output port
  chk_dut = FullRucheRouterRTL(
    PacketType, MeshPos,
    ruche_factor_x = 2,
    ruche_factor_y = 2,
    depopulated    = depopulated,
  )
  chk_dut.elaborate()
  measured_xpts = 0
  for j in range( NUM_FULL_RUCHE_PORTS ):
    su = getattr( chk_dut, f'switch_unit_{j}' )
    assert su.num_inports == len( expected_map[j] )
    measured_xpts += su.num_inports
  assert measured_xpts == total_xpts

  src_pkts  = [ [] for _ in range( NUM_FULL_RUCHE_PORTS ) ]
  sink_pkts = [ [] for _ in range( NUM_FULL_RUCHE_PORTS ) ]

  # (in_port, dst_x, dst_y, expected_out_port)
  transfers = [
    ( SELF,   6, 3, REAST  ),  # long east      -> ruche east
    ( SELF,   0, 3, RWEST  ),  # long west      -> ruche west
    ( SELF,   4, 3, EAST   ),  # short east     -> local east
    ( SELF,   2, 3, WEST   ),  # short west     -> local west
    ( SELF,   3, 6, RNORTH ),  # long north     -> ruche north
    ( SELF,   3, 0, RSOUTH ),  # long south     -> ruche south
    ( SELF,   3, 4, NORTH  ),  # short north    -> local north
    ( SELF,   3, 2, SOUTH  ),  # short south    -> local south
    ( SELF,   3, 3, SELF   ),  # loopback       -> self
    ( WEST,   7, 3, EAST   ),  # local east continues on local east
    ( EAST,   0, 3, WEST   ),  # local west continues on local west
    ( WEST,   3, 6, RNORTH ),  # X-to-Y turn from WEST -> RNORTH
    ( EAST,   3, 0, RSOUTH ),  # X-to-Y turn from EAST -> RSOUTH
    ( WEST,   3, 4, NORTH  ),  # X-to-Y turn from WEST -> NORTH
    ( EAST,   3, 2, SOUTH  ),  # X-to-Y turn from EAST -> SOUTH
    ( SOUTH,  3, 7, NORTH  ),  # local north stays on local north
    ( NORTH,  3, 0, SOUTH  ),  # local south stays on local south
    ( NORTH,  3, 3, SELF   ),  # eject from NORTH
    ( RWEST,  7, 3, REAST  ),  # X-ruche east pass-through
    ( RWEST,  4, 3, EAST   ),  # X-ruche east hop-off
    ( REAST,  0, 3, RWEST  ),  # X-ruche west pass-through
    ( REAST,  2, 3, WEST   ),  # X-ruche west hop-off
    ( RSOUTH, 3, 7, RNORTH ),  # Y-ruche north pass-through
    ( RSOUTH, 3, 4, NORTH  ),  # Y-ruche north hop-off
    ( RNORTH, 3, 0, RSOUTH ),  # Y-ruche south pass-through
    ( RNORTH, 3, 2, SOUTH  ),  # Y-ruche south hop-off
  ]
  if not depopulated:
    transfers.extend([
      ( RWEST,  3, 6, RNORTH ),  # full xbar: RWEST -> RNORTH
      ( REAST,  3, 0, RSOUTH ),  # full xbar: REAST -> RSOUTH
      ( RWEST,  3, 4, NORTH  ),  # full xbar: RWEST -> NORTH
      ( REAST,  3, 2, SOUTH  ),  # full xbar: REAST -> SOUTH
      ( RWEST,  3, 3, SELF   ),  # full xbar: RWEST -> SELF
      ( RSOUTH, 3, 3, SELF   ),  # full xbar: RSOUTH -> SELF
      ( RNORTH, 3, 3, SELF   ),  # full xbar: RNORTH -> SELF
    ])

  for idx, ( in_p, dx, dy, out_p ) in enumerate( transfers ):
    pkt = PacketType( pos_x, pos_y, dx, dy, idx & 0xf, 0x200 + idx )
    src_pkts[ in_p ].append( pkt )
    sink_pkts[ out_p ].append( pkt )

  th = TestHarness(
    PacketType, ncols, nrows, pos_x, pos_y, 2, 2, depopulated, 'greedy',
    src_pkts, sink_pkts,
    src_interval  = 1,
    sink_interval = 1,
  )
  run_sim( th, cmdline_opts, max_cycles=300 )
