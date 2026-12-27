"""
==========================================================================
TorusNetworkRTL.py
==========================================================================
Single-class 2D torus network with val/rdy terminal ports and credit-based
dateline VC channels internally.

All terminal traffic injects on VC 0; `TorusRouterRTL` handles 2D dateline
VC promotion (`0 -> 1`) and Y-to-X turn VC reset (`1 -> 0`) out-of-band
(no `.vc_id`, `src_x`, or `src_y` field required on `PacketType`).

Author : Cheng Tan, Yanghui Ou
  Date : Mar 10, 2019; Dec 27, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelCreditRTL import ChannelCreditRTL
from pymtl3_net.ocnlib.ifcs.CreditIfc import CreditRecvRTL2SendRTL
from pymtl3_net.ocnlib.ifcs.PhysicalDimension import PhysicalDimension
from pymtl3_net.router.OutputUnitCreditRTL import OutputUnitCreditRTL

from .directions import *
from .TorusRouterRTL import TorusRouterRTL

#-------------------------------------------------------------------------
# TorusNetworkRTL
#-------------------------------------------------------------------------

class TorusNetworkRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s,
    PacketType,
    PositionType,
    ncols       = 4,
    nrows       = 4,
    chl_lat     = 0,
    vc          = 2,
    credit_line = 2,
  ):
    assert ncols >= 2, 'ncols must be >= 2!'
    assert nrows >= 2, 'nrows must be >= 2!'
    assert vc == 1 or ( vc >= 2 and vc % 2 == 0 ), (
      'vc must be 1 or an even number!'
    )
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Constants
    s.dim           = PhysicalDimension()
    s.ncols         = ncols
    s.nrows         = nrows
    s.vc            = vc
    s.num_routers   = ncols * nrows
    s.num_terminals = s.num_routers
    s.num_channels  = s.num_routers * 4
    XType           = PositionType.get_field_type( 'pos_x' )
    YType           = PositionType.get_field_type( 'pos_y' )
    VCType          = mk_bits( vc )

    # Interface
    s.recv = [ RecvIfcRTL( PacketType ) for _ in range( s.num_terminals ) ]
    s.send = [ SendIfcRTL( PacketType ) for _ in range( s.num_terminals ) ]

    # Components
    s.routers = [
      TorusRouterRTL( PacketType, PositionType,
                      ncols=ncols, nrows=nrows,
                      vc=vc, credit_line=credit_line )
      for _ in range( s.num_routers )
    ]

    s.channels = [
      ChannelCreditRTL( PacketType, vc=vc, latency=chl_lat )
      for _ in range( s.num_channels )
    ]

    s.recv_adapters = [
      OutputUnitCreditRTL( PacketType, vc=vc, credit_line=credit_line )
      for _ in range( s.num_routers )
    ]
    s.send_adapters = [
      CreditRecvRTL2SendRTL( PacketType, vc=vc, credit_line=credit_line )
      for _ in range( s.num_routers )
    ]

    # Connect routers in a 2D torus via credit channels
    chl_id = 0
    for y in range( nrows ):
      for x in range( ncols ):
        i     = y * ncols + x
        s_idx = ( ( y - 1 ) % nrows ) * ncols + x
        n_idx = ( ( y + 1 ) % nrows ) * ncols + x
        w_idx = y * ncols + ( ( x - 1 ) % ncols )
        e_idx = y * ncols + ( ( x + 1 ) % ncols )

        s.routers[i].send[SOUTH] //= s.channels[chl_id].recv
        s.channels[chl_id].send  //= s.routers[s_idx].recv[NORTH]
        chl_id += 1

        s.routers[i].send[NORTH] //= s.channels[chl_id].recv
        s.channels[chl_id].send  //= s.routers[n_idx].recv[SOUTH]
        chl_id += 1

        s.routers[i].send[WEST]  //= s.channels[chl_id].recv
        s.channels[chl_id].send  //= s.routers[w_idx].recv[EAST]
        chl_id += 1

        s.routers[i].send[EAST]  //= s.channels[chl_id].recv
        s.channels[chl_id].send  //= s.routers[e_idx].recv[WEST]
        chl_id += 1

        # Wire router coordinates and terminal self ports (inject on VC 0)
        s.routers[i].pos.pos_x     //= XType( x )
        s.routers[i].pos.pos_y     //= YType( y )
        s.recv[i]                  //= s.recv_adapters[i].recv
        s.recv_adapters[i].vc_en   //= VCType( 1 )
        s.recv_adapters[i].send    //= s.routers[i].recv[SELF]
        s.routers[i].send[SELF]    //= s.send_adapters[i].recv
        s.send_adapters[i].send    //= s.send[i]

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    send_lst = []
    recv_lst = []
    for r in s.routers:
      has_recv = any([ r.recv[i].en for i in range( 5 ) ])
      has_send = any([ r.send[i].en for i in range( 5 ) ])
      if has_send:
        send_lst.append( f'{r.pos}' )
      if has_recv:
        recv_lst.append( f'{r.pos}' )
    send_str = ','.join( send_lst )
    recv_str = ','.join( recv_lst )
    return f' {send_str:3} -> {recv_str:3}'

  #-----------------------------------------------------------------------
  # elaborate_physical
  #-----------------------------------------------------------------------

  def elaborate_physical( s ):
    BOUNDARY = 10

    for i, r in enumerate( s.routers ):
      r.dim.x = BOUNDARY + ( i %  s.ncols ) * ( r.dim.w + s.channels[0].dim.w )
      r.dim.y = BOUNDARY + ( i // s.ncols ) * ( r.dim.h + s.channels[0].dim.w )

    s.dim.w = 2 * BOUNDARY + s.ncols * ( r.dim.w + s.channels[0].dim.w )
    s.dim.h = 2 * BOUNDARY + s.nrows * ( r.dim.h + s.channels[0].dim.w )
