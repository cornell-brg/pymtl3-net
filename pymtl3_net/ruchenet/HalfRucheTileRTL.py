#=========================================================================
# HalfRucheTileRTL.py
#=========================================================================
# Cornell NOCS 2020 tiled physical design wrapper around
# `HalfRucheRouterRTL`. Exposes strictly nearest-neighbor tile boundary
# ports (local N/S/W/E plus `ruche_factor` lane-shifted X-axis ruche
# tracks) so `ncols x nrows` identical tile macros abut cleanly with zero
# top-level long wires.
#
# Eastbound lane shift across each tile (rf = ruche_factor >= 1):
#   send_reast[0]       //= router.send[REAST]     (launch onto lane 0)
#   send_reast[k + 1]   //= fwd_east[k]( recv_rwest[k] )  (feedthrough)
#   router.recv[RWEST] //= recv_rwest[rf - 1]     (deliver from lane rf-1)
#
# Feedthrough channels default to combinational wires (`latency=0`, cycle-
# identical to `HalfRucheNetworkRTL`) and can be pipelined per tile via
# `set_param( 'top.dut.tiles*.fwd_*.construct', latency=N )`.
#
# Author : Yanghui Ou
#   Date : Dec 24, 2026

from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelRTL import ChannelRTL

from .directions import NORTH, SOUTH, WEST, EAST, SELF, RWEST, REAST
from .HalfRucheRouterRTL import HalfRucheRouterRTL

#-------------------------------------------------------------------------
# HalfRucheTileRTL
#-------------------------------------------------------------------------

class HalfRucheTileRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType,
                 ruche_factor=2, depopulated=True, route_algo='greedy' ):

    assert ruche_factor >= 0, 'Ruche factor must be >= 0!'

    # Local parameters
    s.ruche_factor = ruche_factor
    s.depopulated  = depopulated
    s.route_algo   = route_algo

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

    # Interface: abutted X-axis ruche lanes (rf lanes per direction)
    if ruche_factor > 0:
      s.recv_rwest = [ RecvIfcRTL( PacketType )
                       for _ in range( ruche_factor ) ]
      s.send_reast = [ SendIfcRTL( PacketType )
                       for _ in range( ruche_factor ) ]
      s.recv_reast = [ RecvIfcRTL( PacketType )
                       for _ in range( ruche_factor ) ]
      s.send_rwest = [ SendIfcRTL( PacketType )
                       for _ in range( ruche_factor ) ]

    # Router instance
    s.router = HalfRucheRouterRTL(
      PacketType, PositionType,
      ruche_factor = ruche_factor,
      depopulated  = depopulated,
      route_algo   = route_algo,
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
    if ruche_factor > 0:
      s.router.send[REAST]             //= s.send_reast[0]
      s.router.send[RWEST]             //= s.send_rwest[0]
      s.recv_rwest[ ruche_factor - 1 ] //= s.router.recv[RWEST]
      s.recv_reast[ ruche_factor - 1 ] //= s.router.recv[REAST]

      if ruche_factor > 1:
        s.fwd_east = [ ChannelRTL( PacketType )
                       for _ in range( ruche_factor - 1 ) ]
        s.fwd_west = [ ChannelRTL( PacketType )
                       for _ in range( ruche_factor - 1 ) ]
        for k in range( ruche_factor - 1 ):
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

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    return s.router.line_trace()
