#=========================================================================
# FullRucheTileRTL.py
#=========================================================================
# Cornell NOCS 2020 tiled physical design wrapper around
# `FullRucheRouterRTL`. Exposes strictly nearest-neighbor tile boundary
# ports (local N/S/W/E plus `ruche_factor_x` X-axis and `ruche_factor_y`
# Y-axis lane-shifted ruche tracks) so `ncols x nrows` identical tile
# macros abut cleanly with zero top-level long wires.
#
# Feedthrough channels default to combinational wires (`latency=0`, cycle-
# identical to `FullRucheNetworkRTL`) and can be pipelined per tile via
# `set_param( 'top.dut.tiles*.fwd_*.construct', latency=N )`.
#
# Author : Yanghui Ou
#   Date : Dec 24, 2026

from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelRTL import ChannelRTL

from .directions import (
  NORTH,
  SOUTH,
  WEST,
  EAST,
  SELF,
  RWEST,
  REAST,
  RNORTH,
  RSOUTH,
)
from .FullRucheRouterRTL import FullRucheRouterRTL

#-------------------------------------------------------------------------
# FullRucheTileRTL
#-------------------------------------------------------------------------

class FullRucheTileRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType,
                 ruche_factor_x=2, ruche_factor_y=2,
                 depopulated=True, route_algo='greedy' ):

    assert ruche_factor_x >= 0 and ruche_factor_y >= 0, (
      'Ruche factors must be >= 0!'
    )

    # Local parameters
    s.ruche_factor_x = ruche_factor_x
    s.ruche_factor_y = ruche_factor_y
    s.depopulated    = depopulated
    s.route_algo     = route_algo

    # Interface: coordinates & local terminal
    s.pos  = InPort( PositionType )
    s.recv = RecvIfcRTL( PacketType )
    s.send = SendIfcRTL( PacketType )

    # Interface: nearest-neighbor local mesh edges
    s.recv_north = RecvIfcRTL( PacketType )
    s.send_north = SendIfcRTL( PacketType )
    s.recv_south = RecvIfcRTL( PacketType )
    s.send_south = SendIfcRTL( PacketType )
    s.recv_west  = RecvIfcRTL( PacketType )
    s.send_west  = SendIfcRTL( PacketType )
    s.recv_east  = RecvIfcRTL( PacketType )
    s.send_east  = SendIfcRTL( PacketType )

    # Interface: abutted X-axis ruche lanes
    if ruche_factor_x > 0:
      s.recv_rwest = [ RecvIfcRTL( PacketType )
                       for _ in range( ruche_factor_x ) ]
      s.send_reast = [ SendIfcRTL( PacketType )
                       for _ in range( ruche_factor_x ) ]
      s.recv_reast = [ RecvIfcRTL( PacketType )
                       for _ in range( ruche_factor_x ) ]
      s.send_rwest = [ SendIfcRTL( PacketType )
                       for _ in range( ruche_factor_x ) ]

    # Interface: abutted Y-axis ruche lanes
    if ruche_factor_y > 0:
      s.recv_rsouth = [ RecvIfcRTL( PacketType )
                        for _ in range( ruche_factor_y ) ]
      s.send_rnorth = [ SendIfcRTL( PacketType )
                        for _ in range( ruche_factor_y ) ]
      s.recv_rnorth = [ RecvIfcRTL( PacketType )
                        for _ in range( ruche_factor_y ) ]
      s.send_rsouth = [ SendIfcRTL( PacketType )
                        for _ in range( ruche_factor_y ) ]

    # Router instance
    s.router = FullRucheRouterRTL(
      PacketType, PositionType,
      ruche_factor_x = ruche_factor_x,
      ruche_factor_y = ruche_factor_y,
      depopulated    = depopulated,
      route_algo     = route_algo,
    )

    # Wire coordinates, terminal, and local N/S/W/E edges
    s.pos        //= s.router.pos
    s.recv       //= s.router.recv[SELF]
    s.send       //= s.router.send[SELF]
    s.recv_north //= s.router.recv[NORTH]
    s.send_north //= s.router.send[NORTH]
    s.recv_south //= s.router.recv[SOUTH]
    s.send_south //= s.router.send[SOUTH]
    s.recv_west  //= s.router.recv[WEST]
    s.send_west  //= s.router.send[WEST]
    s.recv_east  //= s.router.recv[EAST]
    s.send_east  //= s.router.send[EAST]

    # Wire X-axis ruche lane shift and pass-through channels
    if ruche_factor_x > 0:
      s.router.send[REAST]               //= s.send_reast[0]
      s.router.send[RWEST]               //= s.send_rwest[0]
      s.recv_rwest[ ruche_factor_x - 1 ] //= s.router.recv[RWEST]
      s.recv_reast[ ruche_factor_x - 1 ] //= s.router.recv[REAST]

      if ruche_factor_x > 1:
        s.fwd_east = [ ChannelRTL( PacketType )
                       for _ in range( ruche_factor_x - 1 ) ]
        s.fwd_west = [ ChannelRTL( PacketType )
                       for _ in range( ruche_factor_x - 1 ) ]
        for k in range( ruche_factor_x - 1 ):
          s.recv_rwest[k]    //= s.fwd_east[k].recv
          s.fwd_east[k].send //= s.send_reast[ k + 1 ]
          s.recv_reast[k]    //= s.fwd_west[k].recv
          s.fwd_west[k].send //= s.send_rwest[ k + 1 ]
    else:
      s.router.send[RWEST].rdy //= Bits1(0)
      s.router.recv[RWEST].val //= Bits1(0)
      s.router.recv[RWEST].msg //= PacketType()
      s.router.send[REAST].rdy //= Bits1(0)
      s.router.recv[REAST].val //= Bits1(0)
      s.router.recv[REAST].msg //= PacketType()

    # Wire Y-axis ruche lane shift and pass-through channels
    if ruche_factor_y > 0:
      s.router.send[RNORTH]               //= s.send_rnorth[0]
      s.router.send[RSOUTH]               //= s.send_rsouth[0]
      s.recv_rsouth[ ruche_factor_y - 1 ] //= s.router.recv[RSOUTH]
      s.recv_rnorth[ ruche_factor_y - 1 ] //= s.router.recv[RNORTH]

      if ruche_factor_y > 1:
        s.fwd_north = [ ChannelRTL( PacketType )
                        for _ in range( ruche_factor_y - 1 ) ]
        s.fwd_south = [ ChannelRTL( PacketType )
                        for _ in range( ruche_factor_y - 1 ) ]
        for k in range( ruche_factor_y - 1 ):
          s.recv_rsouth[k]    //= s.fwd_north[k].recv
          s.fwd_north[k].send //= s.send_rnorth[ k + 1 ]
          s.recv_rnorth[k]    //= s.fwd_south[k].recv
          s.fwd_south[k].send //= s.send_rsouth[ k + 1 ]
    else:
      s.router.send[RNORTH].rdy //= Bits1(0)
      s.router.recv[RNORTH].val //= Bits1(0)
      s.router.recv[RNORTH].msg //= PacketType()
      s.router.send[RSOUTH].rdy //= Bits1(0)
      s.router.recv[RSOUTH].val //= Bits1(0)
      s.router.recv[RSOUTH].msg //= PacketType()

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    return s.router.line_trace()
