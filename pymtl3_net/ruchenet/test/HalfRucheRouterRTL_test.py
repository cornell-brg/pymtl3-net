#=========================================================================
# HalfRucheRouterRTL_test.py
#=========================================================================
# Directed tests for HalfRucheRouterRTL verifying crossbar population
# (full vs depopulated) and 7-port DOR-X routing.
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
  NUM_HALF_RUCHE_PORTS,
)
from pymtl3_net.ruchenet.HalfRucheRouterRTL import (
  HalfRucheRouterRTL,
  XBAR_MAP_FULL,
  XBAR_MAP_DEPOP,
)

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, ncols, nrows, pos_x, pos_y,
                 ruche_factor, depopulated, route_algo,
                 src_msgs, sink_msgs,
                 src_interval=0, sink_interval=0 ):

    MeshPos   = mk_mesh_pos( ncols, nrows )
    nports    = NUM_HALF_RUCHE_PORTS
    s.dut     = HalfRucheRouterRTL(
      MsgType, MeshPos,
      ruche_factor = ruche_factor,
      depopulated  = depopulated,
      route_algo   = route_algo,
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
# Directed 7-port router traffic and crossbar population tests
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'depopulated, expected_map', [
  ( False, XBAR_MAP_FULL  ),
  ( True,  XBAR_MAP_DEPOP ),
])
def test_router_7port_routing( depopulated, expected_map, cmdline_opts ):
  ncols      = 8
  nrows      = 4
  pos_x      = 3
  pos_y      = 1
  PacketType = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1,
                            payload_nbits=16 )
  MeshPos    = mk_mesh_pos( ncols, nrows )

  # Verify exact crossbar input radix per output port (BSG Fig. 4)
  chk_dut = HalfRucheRouterRTL(
    PacketType, MeshPos,
    ruche_factor = 2,
    depopulated  = depopulated,
  )
  chk_dut.elaborate()
  for j in range( NUM_HALF_RUCHE_PORTS ):
    su = getattr( chk_dut, f'switch_unit_{j}' )
    assert su.num_inports == len( expected_map[j] )

  src_pkts  = [ [] for _ in range( NUM_HALF_RUCHE_PORTS ) ]
  sink_pkts = [ [] for _ in range( NUM_HALF_RUCHE_PORTS ) ]

  # (in_port, dst_x, dst_y, expected_out_port)
  transfers = [
    ( SELF,  6, 1, REAST ),  # long east   -> ruche east
    ( SELF,  0, 1, RWEST ),  # long west   -> ruche west
    ( SELF,  4, 1, EAST  ),  # short east  -> local east
    ( SELF,  2, 1, WEST  ),  # short west  -> local west
    ( SELF,  3, 3, NORTH ),  # same X, +Y  -> north
    ( SELF,  3, 0, SOUTH ),  # same X, -Y  -> south
    ( SELF,  3, 1, SELF  ),  # loopback    -> self
    ( WEST,  7, 1, EAST  ),  # local east continues on local east
    ( EAST,  0, 1, WEST  ),  # local west continues on local west
    ( WEST,  3, 2, NORTH ),  # turn from WEST to NORTH
    ( EAST,  3, 0, SOUTH ),  # turn from EAST to SOUTH
    ( SOUTH, 3, 2, NORTH ),  # vertical pass-through
    ( NORTH, 3, 1, SELF  ),  # eject from NORTH
    ( RWEST, 7, 1, REAST ),  # ruche east pass-through
    ( RWEST, 4, 1, EAST  ),  # ruche east hop-off to local east
    ( REAST, 0, 1, RWEST ),  # ruche west pass-through
    ( REAST, 2, 1, WEST  ),  # ruche west hop-off to local west
  ]
  if not depopulated:
    transfers.extend([
      ( RWEST, 3, 2, NORTH ),  # full xbar: turn RWEST -> NORTH
      ( REAST, 3, 0, SOUTH ),  # full xbar: turn REAST -> SOUTH
      ( RWEST, 3, 1, SELF  ),  # full xbar: eject RWEST -> SELF
    ])

  for idx, ( in_p, dx, dy, out_p ) in enumerate( transfers ):
    pkt = PacketType( pos_x, pos_y, dx, dy, idx & 0xf, 0x200 + idx )
    src_pkts[ in_p ].append( pkt )
    sink_pkts[ out_p ].append( pkt )

  th = TestHarness(
    PacketType, ncols, nrows, pos_x, pos_y, 2, depopulated, 'greedy',
    src_pkts, sink_pkts,
    src_interval  = 1,
    sink_interval = 1,
  )
  run_sim( th, cmdline_opts, max_cycles=300 )
