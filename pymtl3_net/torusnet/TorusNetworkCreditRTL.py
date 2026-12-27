"""
==========================================================================
TorusNetworkCreditRTL.py
==========================================================================
Multi-class credit-based 2D torus network with pipelined credit channels
and out-of-band 2D dateline VC switching.

Terminal ports expose per-class `val/rdy` streams (`recv[i][c]`,
`send[i][c]`), matching `MeshNetworkCreditRTL` and `RingNetworkCreditRTL`
so protocol-level networks (e.g., Request/Response with `num_classes=2`)
can compose over a 2D torus without head-of-line blocking, cyclic routing
deadlock, or protocol deadlock.

Each traffic class `c` maps internally to a private dateline VC pair
`(2c, 2c + 1)`: terminal injection enters on even VC `2c`,
`TorusRouterRTL` promotes `2c -> 2c + 1` across Y/X datelines and resets
`2c + 1 -> 2c` on non-dateline Y-to-X turns out-of-band, and each
per-class ejection adapter merges `{2c, 2c + 1}` back onto `send[i][c]`.
No `.vc_id`, `src_x`, or `src_y` field is assumed on `PacketType`.

Inter-router channel latency can be configured via
`set_param( 'top.dut.channels*.construct', latency=N )`.

Author : Yanghui Ou
  Date : Dec 27, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelCreditRTL import ChannelCreditRTL
from pymtl3_net.ocnlib.ifcs.CreditIfc import (
  CreditRecvRTL2SendRTL,
  RecvRTL2CreditSendRTL,
)

from .directions import *
from .TorusRouterRTL import TorusRouterRTL

#-------------------------------------------------------------------------
# TorusNetworkCreditRTL
#-------------------------------------------------------------------------

class TorusNetworkCreditRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType, ncols=4, nrows=4,
                 num_classes=2, credit_line=2 ):
    assert ncols >= 2,       'ncols must be >= 2!'
    assert nrows >= 2,       'nrows must be >= 2!'
    assert num_classes >= 1, 'num_classes must be >= 1!'
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.ncols         = ncols
    s.nrows         = nrows
    s.num_routers   = ncols * nrows
    s.num_terminals = s.num_routers
    s.num_classes   = num_classes
    s.vc            = num_classes * 2
    s.num_channels  = s.num_routers * 4
    XType           = PositionType.get_field_type( 'pos_x' )
    YType           = PositionType.get_field_type( 'pos_y' )

    # Interface (per-terminal, per-class val/rdy streams)
    s.recv = [ [ RecvIfcRTL( PacketType ) for _ in range( num_classes ) ]
               for _ in range( s.num_terminals ) ]
    s.send = [ [ SendIfcRTL( PacketType ) for _ in range( num_classes ) ]
               for _ in range( s.num_terminals ) ]

    # Components
    s.routers = [
      TorusRouterRTL( PacketType, PositionType,
                      ncols=ncols, nrows=nrows,
                      vc=s.vc, credit_line=credit_line )
      for _ in range( s.num_routers )
    ]

    s.channels = [
      ChannelCreditRTL( PacketType, vc=s.vc )
      for _ in range( s.num_channels )
    ]

    # Per-terminal injection: class c drives even VC 2*c on router SELF
    s.recv_adp = [
      RecvRTL2CreditSendRTL( PacketType, vc=num_classes,
                             credit_line=credit_line )
      for _ in range( s.num_routers )
    ]

    # Per-terminal, per-class ejection: merges dateline pair {2*c, 2*c+1}
    s.send_adp = [
      [ CreditRecvRTL2SendRTL( PacketType, vc=2, credit_line=credit_line )
        for _ in range( num_classes ) ]
      for _ in range( s.num_routers )
    ]

    # Connect routers in a 2D torus and wire terminal payloads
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

        s.routers[i].pos.pos_x //= XType( x )
        s.routers[i].pos.pos_y //= YType( y )
        s.recv_adp[i].send.msg //= s.routers[i].recv[SELF].msg

        for c in range( num_classes ):
          s.recv[i][c]                //= s.recv_adp[i].recv[c]
          s.routers[i].send[SELF].msg //= s.send_adp[i][c].recv.msg
          s.send_adp[i][c].send       //= s.send[i][c]

    # Map class c injection <-> even VC 2*c (odd injection VCs unused)
    if num_classes == 1:
      @update
      def up_term_credit_1cls():
        for i in range( s.num_routers ):
          s.routers[i].recv[SELF].en[0]  @= s.recv_adp[i].send.en
          s.routers[i].recv[SELF].en[1]  @= 0
          s.recv_adp[i].send.yum         @= s.routers[i].recv[SELF].yum[0]
          s.send_adp[i][0].recv.en[0]    @= s.routers[i].send[SELF].en[0]
          s.send_adp[i][0].recv.en[1]    @= s.routers[i].send[SELF].en[1]
          s.routers[i].send[SELF].yum[0] @= s.send_adp[i][0].recv.yum[0]
          s.routers[i].send[SELF].yum[1] @= s.send_adp[i][0].recv.yum[1]

    else:
      @update
      def up_term_credit():
        for i in range( s.num_routers ):
          for c in range( num_classes ):
            s.routers[i].recv[SELF].en[ 2 * c     ] @= (
              s.recv_adp[i].send.en[c]
            )
            s.routers[i].recv[SELF].en[ 2 * c + 1 ] @= 0
            s.recv_adp[i].send.yum[c]               @= (
              s.routers[i].recv[SELF].yum[ 2 * c ]
            )
            s.send_adp[i][c].recv.en[0]             @= (
              s.routers[i].send[SELF].en[ 2 * c ]
            )
            s.send_adp[i][c].recv.en[1]             @= (
              s.routers[i].send[SELF].en[ 2 * c + 1 ]
            )
            s.routers[i].send[SELF].yum[ 2 * c     ] @= (
              s.send_adp[i][c].recv.yum[0]
            )
            s.routers[i].send[SELF].yum[ 2 * c + 1 ] @= (
              s.send_adp[i][c].recv.yum[1]
            )

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    in_trace  = '|'.join([
      ','.join([ f'{ifc}' for ifc in term ]) for term in s.recv
    ])
    out_trace = '|'.join([
      ','.join([ f'{ifc}' for ifc in term ]) for term in s.send
    ])
    return f'{in_trace}(){out_trace}'
