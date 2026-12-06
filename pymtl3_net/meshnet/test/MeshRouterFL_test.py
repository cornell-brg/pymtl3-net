#=========================================================================
# MeshRouterFL_test.py
#=========================================================================
# Tests for MeshRouterFL and MeshRouterMflitFL.
#
# Author : Yanghui Ou
#   Date : Dec 5, 2026

from pymtl3 import *

from pymtl3_net.ocnlib.ifcs.packets import mk_mesh_pkt
from pymtl3_net.ocnlib.packets import MflitPacket as Packet

from ..directions import *
from ..MeshRouterFL import MeshRouterFL, MeshRouterMflitFL

#-------------------------------------------------------------------------
# TestHeader
#-------------------------------------------------------------------------

@bitstruct
class TestHeader:
  opaque : Bits12
  src_x  : Bits4
  src_y  : Bits4
  dst_x  : Bits4
  dst_y  : Bits4
  plen   : Bits4

#-------------------------------------------------------------------------
# Helper functions
#-------------------------------------------------------------------------

def mk_pkt( src_x, src_y, dst_x, dst_y, payload, opaque=0 ):
  plen        = len( payload )
  header      = TestHeader( opaque, src_x, src_y, dst_x, dst_y, plen )
  header_bits = header.to_bits()
  flits       = [ header_bits ] + payload
  return Packet( TestHeader, flits )

#-------------------------------------------------------------------------
# test_mesh_router_fl
#-------------------------------------------------------------------------
# Unit tests for MeshRouterFL arrange_src_pkts and route (X and Y DOR).

def test_mesh_router_fl():
  Pkt  = mk_mesh_pkt( 4, 4 )
  fl_x = MeshRouterFL( 1, 1, dimension='x' )

  p_east   = Pkt( 2, 1, 0, 1, 0, 1 ) # src_y == pos_y, src_x > pos_x -> EAST
  p_west   = Pkt( 0, 1, 2, 1, 0, 2 ) # WEST
  p_south  = Pkt( 1, 0, 1, 2, 0, 3 ) # SOUTH
  p_north  = Pkt( 1, 2, 1, 0, 0, 4 ) # NORTH
  p_self   = Pkt( 1, 1, 1, 1, 0, 5 ) # SELF
  arranged = fl_x.arrange_src_pkts(
    [ p_east, p_west, p_south, p_north, p_self ]
  )
  assert arranged[ EAST  ] == [ p_east  ]
  assert arranged[ WEST  ] == [ p_west  ]
  assert arranged[ SOUTH ] == [ p_south ]
  assert arranged[ NORTH ] == [ p_north ]
  assert arranged[ SELF  ] == [ p_self  ]

  routed = fl_x.route( arranged )
  assert routed[ WEST  ] == [ p_east  ]
  assert routed[ EAST  ] == [ p_west  ]
  assert routed[ NORTH ] == [ p_south ]
  assert routed[ SOUTH ] == [ p_north ]
  assert routed[ SELF  ] == [ p_self  ]

#-------------------------------------------------------------------------
# test_mesh_router_mflit_fl
#-------------------------------------------------------------------------
# Unit tests for MeshRouterMflitFL (both X and Y DOR).

def test_mesh_router_mflit_fl():
  mfl_x   = MeshRouterMflitFL( TestHeader, 1, 1, first_dimension='x' )
  mp_east = mk_pkt( 2, 1, 0, 1, [ 0xdeadbeef ] )
  mp_self = mk_pkt( 1, 1, 1, 1, [ 0xfaceb00c ] )
  m_arr   = mfl_x.arrange_src_pkts( [ mp_east, mp_self ] )
  assert m_arr[ EAST ] == [ mp_east ]
  assert m_arr[ SELF ] == [ mp_self ]

  mfl_y = MeshRouterMflitFL( TestHeader, 1, 1, first_dimension='y' )

  mp_s    = mk_pkt( 1, 1, 2, 0, [ 0x11111111 ] ) # dy < 0 -> SOUTH
  mp_n    = mk_pkt( 1, 1, 0, 2, [ 0x22222222 ] ) # dy > 0 -> NORTH
  mp_e    = mk_pkt( 1, 1, 2, 1, [ 0x33333333 ] ) # dy == 0, dx > 0 -> EAST
  mp_w    = mk_pkt( 1, 1, 0, 1, [ 0x44444444 ] ) # dy == 0, dx < 0 -> WEST
  m_y_src = mfl_y.arrange_src_pkts( [ mp_s, mp_n, mp_e, mp_w, mp_self ] )
  m_y_dst = mfl_y.route( m_y_src )
  assert m_y_dst[ SOUTH ] == [ mp_s ]
  assert m_y_dst[ NORTH ] == [ mp_n ]
  assert m_y_dst[ EAST  ] == [ mp_e ]
  assert m_y_dst[ WEST  ] == [ mp_w ]
  assert m_y_dst[ SELF  ] == [ mp_self ]
