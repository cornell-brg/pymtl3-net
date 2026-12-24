#=========================================================================
# FullRucheNetworkRTL.py
#=========================================================================
# Single-flit Full Ruche 2D mesh network with both X-axis and Y-axis
# ruche channels. Supports arbitrary dimensions (including 1x1, 1xN, Nx1),
# independent ruche_factor_x / ruche_factor_y >= 0, fully populated and
# depopulated crossbars, and pluggable static load-balancing routing.
#
# Local and ruche channels are instantiated in separate arrays so their
# pipeline latency can be configured independently at elaboration time:
#   `set_param( 'top.dut.local_channels*.construct', latency=L )`
#   `set_param( 'top.dut.ruche_channels*.construct', latency=R )`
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
  NUM_FULL_RUCHE_PORTS,
)
from .FullRucheRouterRTL import FullRucheRouterRTL

#-------------------------------------------------------------------------
# FullRucheNetworkRTL
#-------------------------------------------------------------------------

class FullRucheNetworkRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType,
                 ncols=4, nrows=4,
                 ruche_factor_x=2, ruche_factor_y=2,
                 depopulated=True, route_algo='greedy' ):

    assert ncols >= 1 and nrows >= 1, 'Mesh dimensions must be >= 1!'
    assert ruche_factor_x >= 0 and ruche_factor_y >= 0, (
      'Ruche factors must be >= 0!'
    )

    # Local parameters
    s.ncols          = ncols
    s.nrows          = nrows
    s.ruche_factor_x = ruche_factor_x
    s.ruche_factor_y = ruche_factor_y
    s.depopulated    = depopulated
    s.route_algo     = route_algo
    s.num_routers    = ncols * nrows
    s.num_terminals  = s.num_routers

    num_local_chls = ( nrows * ( ncols - 1 ) + ncols * ( nrows - 1 ) ) * 2
    num_rx_chls    = (
      nrows * ( ncols - ruche_factor_x ) * 2
      if ruche_factor_x > 0 and ncols > ruche_factor_x else 0
    )
    num_ry_chls    = (
      ncols * ( nrows - ruche_factor_y ) * 2
      if ruche_factor_y > 0 and nrows > ruche_factor_y else 0
    )
    num_ruche_chls = num_rx_chls + num_ry_chls

    # Interface
    s.recv = [ RecvIfcRTL( PacketType ) for _ in range( s.num_terminals ) ]
    s.send = [ SendIfcRTL( PacketType ) for _ in range( s.num_terminals ) ]

    # Components
    s.routers = [
      FullRucheRouterRTL(
        PacketType, PositionType,
        ruche_factor_x = ruche_factor_x,
        ruche_factor_y = ruche_factor_y,
        depopulated    = depopulated,
        route_algo     = route_algo,
      )
      for _ in range( s.num_routers )
    ]

    if num_local_chls > 0:
      s.local_channels = [ ChannelRTL( PacketType )
                           for _ in range( num_local_chls ) ]

    if num_ruche_chls > 0:
      s.ruche_channels = [ ChannelRTL( PacketType )
                           for _ in range( num_ruche_chls ) ]

    # Wire router coordinates
    for y in range( nrows ):
      for x in range( ncols ):
        s.routers[ y * ncols + x ].pos //= PositionType( x, y )

    # Connect local mesh and X/Y-axis ruche channels
    l_id = 0
    r_id = 0
    for i in range( s.num_routers ):
      x = i %  ncols
      y = i // ncols

      # South
      if y > 0:
        s.routers[i].send[SOUTH]    //= s.local_channels[l_id].recv
        s.local_channels[l_id].send //= s.routers[ i - ncols ].recv[NORTH]
        l_id += 1
      else:
        s.routers[i].send[SOUTH].rdy //= Bits1(0)
        s.routers[i].recv[SOUTH].val //= Bits1(0)
        s.routers[i].recv[SOUTH].msg //= PacketType()

      # North
      if y < nrows - 1:
        s.routers[i].send[NORTH]    //= s.local_channels[l_id].recv
        s.local_channels[l_id].send //= s.routers[ i + ncols ].recv[SOUTH]
        l_id += 1
      else:
        s.routers[i].send[NORTH].rdy //= Bits1(0)
        s.routers[i].recv[NORTH].val //= Bits1(0)
        s.routers[i].recv[NORTH].msg //= PacketType()

      # West
      if x > 0:
        s.routers[i].send[WEST]     //= s.local_channels[l_id].recv
        s.local_channels[l_id].send //= s.routers[ i - 1 ].recv[EAST]
        l_id += 1
      else:
        s.routers[i].send[WEST].rdy //= Bits1(0)
        s.routers[i].recv[WEST].val //= Bits1(0)
        s.routers[i].recv[WEST].msg //= PacketType()

      # East
      if x < ncols - 1:
        s.routers[i].send[EAST]     //= s.local_channels[l_id].recv
        s.local_channels[l_id].send //= s.routers[ i + 1 ].recv[WEST]
        l_id += 1
      else:
        s.routers[i].send[EAST].rdy //= Bits1(0)
        s.routers[i].recv[EAST].val //= Bits1(0)
        s.routers[i].recv[EAST].msg //= PacketType()

      # Ruche West
      if ruche_factor_x > 0 and x >= ruche_factor_x:
        dst_r = i - ruche_factor_x
        s.routers[i].send[RWEST]    //= s.ruche_channels[r_id].recv
        s.ruche_channels[r_id].send //= s.routers[dst_r].recv[REAST]
        r_id += 1
      else:
        s.routers[i].send[RWEST].rdy //= Bits1(0)
        s.routers[i].recv[RWEST].val //= Bits1(0)
        s.routers[i].recv[RWEST].msg //= PacketType()

      # Ruche East
      if ruche_factor_x > 0 and x + ruche_factor_x < ncols:
        dst_r = i + ruche_factor_x
        s.routers[i].send[REAST]    //= s.ruche_channels[r_id].recv
        s.ruche_channels[r_id].send //= s.routers[dst_r].recv[RWEST]
        r_id += 1
      else:
        s.routers[i].send[REAST].rdy //= Bits1(0)
        s.routers[i].recv[REAST].val //= Bits1(0)
        s.routers[i].recv[REAST].msg //= PacketType()

      # Ruche South
      if ruche_factor_y > 0 and y >= ruche_factor_y:
        dst_r = i - ruche_factor_y * ncols
        s.routers[i].send[RSOUTH]   //= s.ruche_channels[r_id].recv
        s.ruche_channels[r_id].send //= s.routers[dst_r].recv[RNORTH]
        r_id += 1
      else:
        s.routers[i].send[RSOUTH].rdy //= Bits1(0)
        s.routers[i].recv[RSOUTH].val //= Bits1(0)
        s.routers[i].recv[RSOUTH].msg //= PacketType()

      # Ruche North
      if ruche_factor_y > 0 and y + ruche_factor_y < nrows:
        dst_r = i + ruche_factor_y * ncols
        s.routers[i].send[RNORTH]   //= s.ruche_channels[r_id].recv
        s.ruche_channels[r_id].send //= s.routers[dst_r].recv[RSOUTH]
        r_id += 1
      else:
        s.routers[i].send[RNORTH].rdy //= Bits1(0)
        s.routers[i].recv[RNORTH].val //= Bits1(0)
        s.routers[i].recv[RNORTH].msg //= PacketType()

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
        for i in range( NUM_FULL_RUCHE_PORTS )
      ])
      has_send = any([
        r.send[i].val & r.send[i].rdy
        for i in range( NUM_FULL_RUCHE_PORTS )
      ])
      if has_send:
        send_lst.append( f'{r.pos}' )
      if has_recv:
        recv_lst.append( f'{r.pos}' )
    send_str = ','.join( send_lst )
    recv_str = ','.join( recv_lst )
    return f' {send_str:3} -> {recv_str:3}'
