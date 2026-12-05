#=========================================================================
# DORYMeshRouteUnitRTL_test.py
#=========================================================================
# Tests for DORYMeshRouteUnitRTL and DORXMeshRouteUnitRTL.
#
# Author : Yanghui Ou, Cheng Tan
#   Date : Mar 25, 2019; Dec 5, 2026

import pytest

from pymtl3 import *
from pymtl3.stdlib.stream import SourceRTL, SinkRTL

from pymtl3_net.ocnlib.ifcs.packets import mk_mesh_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.meshnet.directions import *
from pymtl3_net.meshnet.DORXMeshRouteUnitRTL import DORXMeshRouteUnitRTL
from pymtl3_net.meshnet.DORYMeshRouteUnitRTL import DORYMeshRouteUnitRTL

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, RouteUnitType, MsgType, pos_x, pos_y,
                 src_msgs, sink_msgs,
                 src_initial=0, src_interval=0,
                 sink_initial=0, sink_interval=0 ):

    ncols  = 4
    nrows  = 4
    nports = 5

    MeshPos   = mk_mesh_pos( ncols, nrows )
    s.dut     = RouteUnitType( MsgType, MeshPos, nports )
    s.dut.pos //= MeshPos( pos_x, pos_y )

    s.src   = SourceRTL( MsgType, src_msgs, src_initial, src_interval )
    s.sinks = [ SinkRTL( MsgType, sink_msgs[i], sink_initial, sink_interval )
                for i in range( nports ) ]

    s.src.send //= s.dut.recv
    for i in range( nports ):
      s.dut.send[i] //= s.sinks[i].recv

  def done( s ):
    return s.src.done() and all( sink.done() for sink in s.sinks )

  def line_trace( s ):
    return s.src.line_trace() + "-> | " + s.dut.line_trace() + \
                               " | -> " + "|".join( x.line_trace() for x in s.sinks )

#-------------------------------------------------------------------------
# Test cases
#-------------------------------------------------------------------------
# Router positioned at (1, 1) in a 4x4 mesh.
# Includes both axis-aligned and diagonal destinations so DORX (X-first)
# and DORY (Y-first) produce distinct expected output ports.

@pytest.mark.parametrize( 'src_delay, sink_delay', [
  ( 0, 0 ),
  ( 2, 0 ),
  ( 0, 3 ),
  ( 1, 2 ),
])
def test_dory_route_unit( src_delay, sink_delay, cmdline_opts ):
  PacketType = mk_mesh_pkt( 4, 4 )
  # (dst_x, dst_y, payload, expected_dir_y_first)
  cases = [
    ( 0, 0, 101, SOUTH ), # dy < 0 -> SOUTH first
    ( 0, 2, 102, NORTH ), # dy > 0 -> NORTH first
    ( 2, 2, 103, NORTH ), # dy > 0 -> NORTH first
    ( 2, 0, 104, SOUTH ), # dy < 0 -> SOUTH first
    ( 0, 1, 105, WEST  ), # dy == 0, dx < 0 -> WEST
    ( 2, 1, 106, EAST  ), # dy == 0, dx > 0 -> EAST
    ( 1, 1, 107, SELF  ), # SELF
    ( 1, 1, 108, SELF  ), # back-to-back SELF
  ]
  src_pkts  = []
  sink_pkts = [ [] for _ in range(5) ]
  for dst_x, dst_y, payload, out_dir in cases:
    pkt = PacketType( 0, 0, dst_x, dst_y, 1, payload )
    src_pkts.append( pkt )
    sink_pkts[ out_dir ].append( pkt )

  th = TestHarness( DORYMeshRouteUnitRTL, PacketType, 1, 1,
                    src_pkts, sink_pkts,
                    src_interval=src_delay, sink_interval=sink_delay )
  run_sim( th, cmdline_opts, max_cycles=100 )

@pytest.mark.parametrize( 'src_delay, sink_delay', [
  ( 0, 0 ),
  ( 2, 0 ),
  ( 0, 3 ),
  ( 1, 2 ),
])
def test_dorx_route_unit( src_delay, sink_delay, cmdline_opts ):
  PacketType = mk_mesh_pkt( 4, 4 )
  # (dst_x, dst_y, payload, expected_dir_x_first)
  cases = [
    ( 0, 0, 201, WEST  ), # dx < 0 -> WEST first
    ( 0, 2, 202, WEST  ), # dx < 0 -> WEST first
    ( 2, 2, 203, EAST  ), # dx > 0 -> EAST first
    ( 2, 0, 204, EAST  ), # dx > 0 -> EAST first
    ( 1, 0, 205, SOUTH ), # dx == 0, dy < 0 -> SOUTH
    ( 1, 2, 206, NORTH ), # dx == 0, dy > 0 -> NORTH
    ( 1, 1, 207, SELF  ), # SELF
    ( 1, 1, 208, SELF  ), # back-to-back SELF
  ]
  src_pkts  = []
  sink_pkts = [ [] for _ in range(5) ]
  for dst_x, dst_y, payload, out_dir in cases:
    pkt = PacketType( 0, 0, dst_x, dst_y, 1, payload )
    src_pkts.append( pkt )
    sink_pkts[ out_dir ].append( pkt )

  th = TestHarness( DORXMeshRouteUnitRTL, PacketType, 1, 1,
                    src_pkts, sink_pkts,
                    src_interval=src_delay, sink_interval=sink_delay )
  run_sim( th, cmdline_opts, max_cycles=100 )
