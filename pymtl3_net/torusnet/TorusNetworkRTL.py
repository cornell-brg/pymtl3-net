#=========================================================================
# TorusNetworkRTL.py
#=========================================================================
# Torus network implementation.
#
# Author : Cheng Tan, Yanghui Ou
#   Date : Mar 10, 2019; Dec 18, 2026

from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelCreditRTL import ChannelCreditRTL
from pymtl3_net.ocnlib.ifcs.CreditIfc import CreditRecvRTL2SendRTL
from pymtl3_net.router.OutputUnitCreditRTL import OutputUnitCreditRTL

from .directions import *
from .TorusRouterRTL import TorusRouterRTL


class TorusNetworkRTL( Component ):

  def construct( s, PacketType, PositionType,
                 ncols=4, nrows=4, chl_lat=0, vc=2, credit_line=2 ):

    # Constants

    s.ncols         = ncols
    s.nrows         = nrows
    s.vc            = vc
    s.num_routers   = ncols * nrows
    s.num_terminals = s.num_routers
    s.num_channels  = s.num_routers * 4
    XType           = mk_bits( clog2( ncols ) )
    YType           = mk_bits( clog2( nrows ) )

    # Interface

    s.recv = [ RecvIfcRTL( PacketType ) for _ in range( s.num_terminals ) ]
    s.send = [ SendIfcRTL( PacketType ) for _ in range( s.num_terminals ) ]

    # Components

    s.routers = [ TorusRouterRTL( PacketType, PositionType,
                                  ncols=ncols, nrows=nrows,
                                  vc=vc, credit_line=credit_line )
                  for _ in range( s.num_routers ) ]

    s.channels = [
      ChannelCreditRTL( PacketType, vc=vc, latency=chl_lat )
      for _ in range( s.num_channels )
    ]

    s.recv_adapters = [ OutputUnitCreditRTL( PacketType, vc=vc,
                                             credit_line=credit_line )
                        for _ in range( s.num_routers ) ]
    s.send_adapters = [ CreditRecvRTL2SendRTL( PacketType, vc=vc,
                                               credit_line=credit_line )
                        for _ in range( s.num_routers ) ]

    # Connect s.routers together in Torus via credit channels

    chl_id = 0
    for i in range( s.num_routers ):
      s_idx = ( i - ncols + s.num_routers ) % s.num_routers
      s.routers[i].send[SOUTH] //= s.channels[chl_id].recv
      s.channels[chl_id].send  //= s.routers[s_idx].recv[NORTH]
      chl_id += 1

      n_idx = ( i + ncols ) % s.num_routers
      s.routers[i].send[NORTH] //= s.channels[chl_id].recv
      s.channels[chl_id].send  //= s.routers[n_idx].recv[SOUTH]
      chl_id += 1

      w_idx = i - ( i % ncols - ( i - 1 ) % ncols )
      s.routers[i].send[WEST]  //= s.channels[chl_id].recv
      s.channels[chl_id].send  //= s.routers[w_idx].recv[EAST]
      chl_id += 1

      e_idx = i + ( i + 1 ) % ncols - i % ncols
      s.routers[i].send[EAST]  //= s.channels[chl_id].recv
      s.channels[chl_id].send  //= s.routers[e_idx].recv[WEST]
      chl_id += 1

      # Connect the self port (with Network Interface)
      s.recv[i]               //= s.recv_adapters[i].recv
      s.recv_adapters[i].send //= s.routers[i].recv[SELF]
      s.routers[i].send[SELF] //= s.send_adapters[i].recv
      s.send_adapters[i].send //= s.send[i]

    if s.vc == 1:
      for i in range( s.num_routers ):
        s.recv_adapters[i].vc_en //= 1
    else:
      @update
      def up_recv_vc_en():
        for i in range( s.num_routers ):
          for v in range( s.vc ):
            s.recv_adapters[i].vc_en[v] @= ( s.recv[i].msg.vc_id == v )

#    @update
#    def up_pos():
    for y in range( nrows ):
      for x in range( ncols ):
#          idx = y * ncols + x
#          s.routers[idx].pos = PositionType( x, y )
        s.routers[y*ncols+x].pos.pos_x //= XType(x)
        s.routers[y*ncols+x].pos.pos_y //= YType(y)

  def line_trace( s ):
      send_lst = []
      recv_lst = []
      for r in s.routers:
        has_recv = any([ r.recv[i].en for i in range(5) ])
        has_send = any([ r.send[i].en for i in range(5) ])
        if has_send:
          send_lst.append( f'{r.pos}' )
        if has_recv:
          recv_lst.append( f'{r.pos}')
      send_str = ','.join( send_lst )
      recv_str = ','.join( recv_lst )
      return f' {send_str:3} -> {recv_str:3}'


  def elaborate_physical( s ):
    # Initialize dimension for sub-modules.
    BOUNDARY = 10

    for i, r in enumerate( s.routers ):
      r.dim.x = BOUNDARY + i % s.ncols * ( r.dim.w + s.channels[0].dim.w )
      r.dim.y = BOUNDARY + i / s.ncols * ( r.dim.h + s.channels[0].dim.w )

    s.dim.w = 2 * BOUNDARY + s.ncols * ( r.dim.w + s.channels[0].dim.w )
    s.dim.h = 2 * BOUNDARY + s.nrows  * ( r.dim.h + s.channels[0].dim.w )
