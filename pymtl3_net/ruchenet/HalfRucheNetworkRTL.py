#=========================================================================
# HalfRucheNetworkRTL.py
#=========================================================================
# Single-flit Half Ruche 2D mesh network with X-axis ruche channels.
# Supports arbitrary dimensions (including 1x1, 1xN, Nx1), ruche factors
# >= 0, fully populated and depopulated crossbars, and pluggable static
# load-balancing routing algorithms.
#
# Inter-router channel latency can be configured at elaboration time via
# `set_param( 'top.dut.channels*.construct', latency=N )`.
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
  NUM_HALF_RUCHE_PORTS,
)
from .HalfRucheRouterRTL import HalfRucheRouterRTL

#-------------------------------------------------------------------------
# HalfRucheNetworkRTL
#-------------------------------------------------------------------------

class HalfRucheNetworkRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType,
                 ncols=4, nrows=4, ruche_factor=2,
                 depopulated=True, route_algo='greedy' ):

    assert ncols >= 1 and nrows >= 1, 'Mesh dimensions must be >= 1!'
    assert ruche_factor >= 0, 'Ruche factor must be >= 0!'

    # Local parameters
    s.ncols         = ncols
    s.nrows         = nrows
    s.ruche_factor  = ruche_factor
    s.depopulated   = depopulated
    s.route_algo    = route_algo
    s.num_routers   = ncols * nrows
    s.num_terminals = s.num_routers

    num_local_chls = ( nrows * ( ncols - 1 ) + ncols * ( nrows - 1 ) ) * 2
    if ruche_factor > 0 and ncols > ruche_factor:
      num_ruche_chls = nrows * ( ncols - ruche_factor ) * 2
    else:
      num_ruche_chls = 0
    num_channels = num_local_chls + num_ruche_chls

    # Interface
    s.recv = [ RecvIfcRTL( PacketType ) for _ in range( s.num_terminals ) ]
    s.send = [ SendIfcRTL( PacketType ) for _ in range( s.num_terminals ) ]

    # Components
    s.routers = [
      HalfRucheRouterRTL(
        PacketType, PositionType,
        ruche_factor = ruche_factor,
        depopulated  = depopulated,
        route_algo   = route_algo,
      )
      for _ in range( s.num_routers )
    ]

    if num_channels > 0:
      s.channels = [ ChannelRTL( PacketType )
                     for _ in range( num_channels ) ]

    # Wire router coordinates
    for y in range( nrows ):
      for x in range( ncols ):
        s.routers[ y * ncols + x ].pos //= PositionType( x, y )

    # Connect local mesh and X-axis ruche channels
    chl_id = 0
    for i in range( s.num_routers ):
      x = i %  ncols
      y = i // ncols

      # South
      if y > 0:
        s.routers[i].send[SOUTH] //= s.channels[chl_id].recv
        s.channels[chl_id].send  //= s.routers[ i - ncols ].recv[NORTH]
        chl_id += 1
      else:
        s.routers[i].send[SOUTH].rdy //= Bits1(0)
        s.routers[i].recv[SOUTH].val //= Bits1(0)
        s.routers[i].recv[SOUTH].msg //= PacketType()

      # North
      if y < nrows - 1:
        s.routers[i].send[NORTH] //= s.channels[chl_id].recv
        s.channels[chl_id].send  //= s.routers[ i + ncols ].recv[SOUTH]
        chl_id += 1
      else:
        s.routers[i].send[NORTH].rdy //= Bits1(0)
        s.routers[i].recv[NORTH].val //= Bits1(0)
        s.routers[i].recv[NORTH].msg //= PacketType()

      # West
      if x > 0:
        s.routers[i].send[WEST] //= s.channels[chl_id].recv
        s.channels[chl_id].send //= s.routers[ i - 1 ].recv[EAST]
        chl_id += 1
      else:
        s.routers[i].send[WEST].rdy //= Bits1(0)
        s.routers[i].recv[WEST].val //= Bits1(0)
        s.routers[i].recv[WEST].msg //= PacketType()

      # East
      if x < ncols - 1:
        s.routers[i].send[EAST] //= s.channels[chl_id].recv
        s.channels[chl_id].send //= s.routers[ i + 1 ].recv[WEST]
        chl_id += 1
      else:
        s.routers[i].send[EAST].rdy //= Bits1(0)
        s.routers[i].recv[EAST].val //= Bits1(0)
        s.routers[i].recv[EAST].msg //= PacketType()

      # Ruche West
      if ruche_factor > 0 and x >= ruche_factor:
        dst_r = i - ruche_factor
        s.routers[i].send[RWEST] //= s.channels[chl_id].recv
        s.channels[chl_id].send  //= s.routers[dst_r].recv[REAST]
        chl_id += 1
      else:
        s.routers[i].send[RWEST].rdy //= Bits1(0)
        s.routers[i].recv[RWEST].val //= Bits1(0)
        s.routers[i].recv[RWEST].msg //= PacketType()

      # Ruche East
      if ruche_factor > 0 and x + ruche_factor < ncols:
        dst_r = i + ruche_factor
        s.routers[i].send[REAST] //= s.channels[chl_id].recv
        s.channels[chl_id].send  //= s.routers[dst_r].recv[RWEST]
        chl_id += 1
      else:
        s.routers[i].send[REAST].rdy //= Bits1(0)
        s.routers[i].recv[REAST].val //= Bits1(0)
        s.routers[i].recv[REAST].msg //= PacketType()

      # Terminal (SELF)
      s.recv[i] //= s.routers[i].recv[SELF]
      s.send[i] //= s.routers[i].send[SELF]

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    send_lst = []
    recv_lst = []
    for r in s.routers:
      has_recv = any([
        r.recv[i].val & r.recv[i].rdy
        for i in range( NUM_HALF_RUCHE_PORTS )
      ])
      has_send = any([
        r.send[i].val & r.send[i].rdy
        for i in range( NUM_HALF_RUCHE_PORTS )
      ])
      if has_send:
        send_lst.append( f'{r.pos}' )
      if has_recv:
        recv_lst.append( f'{r.pos}' )
    send_str = ','.join( send_lst )
    recv_str = ','.join( recv_lst )
    return f' {send_str:3} -> {recv_str:3}'
