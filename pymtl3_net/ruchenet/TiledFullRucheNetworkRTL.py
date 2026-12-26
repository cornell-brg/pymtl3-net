#=========================================================================
# TiledFullRucheNetworkRTL.py
#=========================================================================
# Single-macro abutted Full Ruche 2D network built exclusively from
# identical `FullRucheTileRTL` instances with nearest-neighbor-only
# inter-tile connections along both X and Y axes (Cornell NOCS 2020 tiled
# physical design methodology).
#
# Drop-in compatible with `FullRucheNetworkRTL` (`recv[i]` / `send[i]`).
#
# Author : Yanghui Ou
#   Date : Dec 24, 2026

from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelRTL import ChannelRTL

from .directions import NUM_FULL_RUCHE_PORTS
from .FullRucheTileRTL import FullRucheTileRTL

#-------------------------------------------------------------------------
# TiledFullRucheNetworkRTL
#-------------------------------------------------------------------------

class TiledFullRucheNetworkRTL( Component ):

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

    # Interface
    s.recv = [ RecvIfcRTL( PacketType ) for _ in range( s.num_terminals ) ]
    s.send = [ SendIfcRTL( PacketType ) for _ in range( s.num_terminals ) ]

    # Identical abutted tile instances
    s.tiles = [
      FullRucheTileRTL(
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

    # Wire tile coordinates and local terminals
    for y in range( nrows ):
      for x in range( ncols ):
        idx = y * ncols + x
        s.tiles[idx].pos  //= PositionType( x, y )
        s.recv[idx]       //= s.tiles[idx].recv
        s.tiles[idx].send //= s.send[idx]

    # Connect ONLY nearest-neighbor tile edges and ground chip perimeter
    l_id = 0
    for i in range( s.num_routers ):
      x = i %  ncols
      y = i // ncols

      # South local edge + South chip-perimeter Y-ruche tie-off
      if y > 0:
        s.tiles[i].send_south       //= s.local_channels[l_id].recv
        s.local_channels[l_id].send //= s.tiles[ i - ncols ].recv_north
        l_id += 1
      else:
        s.tiles[i].send_south.rdy //= Bits1(0)
        s.tiles[i].recv_south.val //= Bits1(0)
        s.tiles[i].recv_south.msg //= PacketType()
        for k in range( ruche_factor_y ):
          s.tiles[i].send_rsouth[k].rdy //= Bits1(0)
          s.tiles[i].recv_rsouth[k].val //= Bits1(0)
          s.tiles[i].recv_rsouth[k].msg //= PacketType()

      # North local edge + adjacent tile Y-ruche abutment / North tie-off
      if y < nrows - 1:
        s.tiles[i].send_north       //= s.local_channels[l_id].recv
        s.local_channels[l_id].send //= s.tiles[ i + ncols ].recv_south
        l_id += 1
        for k in range( ruche_factor_y ):
          s.tiles[i].send_rnorth[k]           //= \
            s.tiles[ i + ncols ].recv_rsouth[k]
          s.tiles[ i + ncols ].send_rsouth[k] //= \
            s.tiles[i].recv_rnorth[k]
      else:
        s.tiles[i].send_north.rdy //= Bits1(0)
        s.tiles[i].recv_north.val //= Bits1(0)
        s.tiles[i].recv_north.msg //= PacketType()
        for k in range( ruche_factor_y ):
          s.tiles[i].send_rnorth[k].rdy //= Bits1(0)
          s.tiles[i].recv_rnorth[k].val //= Bits1(0)
          s.tiles[i].recv_rnorth[k].msg //= PacketType()

      # West local edge + West chip-perimeter X-ruche tie-off
      if x > 0:
        s.tiles[i].send_west        //= s.local_channels[l_id].recv
        s.local_channels[l_id].send //= s.tiles[ i - 1 ].recv_east
        l_id += 1
      else:
        s.tiles[i].send_west.rdy //= Bits1(0)
        s.tiles[i].recv_west.val //= Bits1(0)
        s.tiles[i].recv_west.msg //= PacketType()
        for k in range( ruche_factor_x ):
          s.tiles[i].send_rwest[k].rdy //= Bits1(0)
          s.tiles[i].recv_rwest[k].val //= Bits1(0)
          s.tiles[i].recv_rwest[k].msg //= PacketType()

      # East local edge + adjacent tile X-ruche abutment / East tie-off
      if x < ncols - 1:
        s.tiles[i].send_east        //= s.local_channels[l_id].recv
        s.local_channels[l_id].send //= s.tiles[ i + 1 ].recv_west
        l_id += 1
        for k in range( ruche_factor_x ):
          s.tiles[i].send_reast[k]       //= s.tiles[ i + 1 ].recv_rwest[k]
          s.tiles[ i + 1 ].send_rwest[k] //= s.tiles[i].recv_reast[k]
      else:
        s.tiles[i].send_east.rdy //= Bits1(0)
        s.tiles[i].recv_east.val //= Bits1(0)
        s.tiles[i].recv_east.msg //= PacketType()
        for k in range( ruche_factor_x ):
          s.tiles[i].send_reast[k].rdy //= Bits1(0)
          s.tiles[i].recv_reast[k].val //= Bits1(0)
          s.tiles[i].recv_reast[k].msg //= PacketType()

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    send_lst = []
    recv_lst = []
    for t in s.tiles:
      r = t.router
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
