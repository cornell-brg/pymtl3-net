"""
==========================================================================
RingNetworkCreditRTL.py
==========================================================================
Multi-class credit-based ring network with pipelined credit channels and
out-of-band dateline VC switching.

Terminal ports expose per-class `val/rdy` streams (`recv[i][c]`,
`send[i][c]`), matching `MeshNetworkCreditRTL`'s 2D terminal interface so
protocol-level networks (e.g., Request/Response with `num_classes=2`) can
compose over a ring without head-of-line blocking or protocol deadlock.

Each traffic class `c` maps internally to a private dateline VC pair
`(2c, 2c + 1)`: terminal injection enters on even VC `2c`, `RingRouterRTL`
promotes `2c -> 2c + 1` out-of-band upon crossing the ring dateline, and
each per-class ejection adapter merges `{2c, 2c + 1}` back onto
`send[i][c]`. No `.vc_id` field is assumed on `PacketType`.

Inter-router channel latency can be configured via
`set_param( 'top.dut.channels*.construct', latency=N )`.

Author : Yanghui Ou
  Date : Dec 24, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelCreditRTL import ChannelCreditRTL
from pymtl3_net.ocnlib.ifcs.CreditIfc import (
  CreditRecvRTL2SendRTL,
  RecvRTL2CreditSendRTL,
)

from .directions import *
from .RingRouterRTL import RingRouterRTL

#-------------------------------------------------------------------------
# RingNetworkCreditRTL
#-------------------------------------------------------------------------

class RingNetworkCreditRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType, num_routers=4,
                 num_classes=2, credit_line=2 ):
    assert num_routers >= 2, 'num_routers must be >= 2!'
    assert num_classes >= 1, 'num_classes must be >= 1!'
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.num_routers  = num_routers
    s.num_classes  = num_classes
    s.vc           = num_classes * 2
    s.num_channels = num_routers * 2

    # Interface (per-terminal, per-class val/rdy streams)
    s.recv = [ [ RecvIfcRTL( PacketType ) for _ in range( num_classes ) ]
               for _ in range( num_routers ) ]
    s.send = [ [ SendIfcRTL( PacketType ) for _ in range( num_classes ) ]
               for _ in range( num_routers ) ]

    # Components
    s.routers = [
      RingRouterRTL( PacketType, PositionType, num_routers,
                     vc=s.vc, credit_line=credit_line )
      for _ in range( num_routers )
    ]

    s.channels = [
      ChannelCreditRTL( PacketType, vc=s.vc )
      for _ in range( s.num_channels )
    ]

    # Per-terminal injection: class c drives even VC 2*c on router SELF
    s.recv_adp = [
      RecvRTL2CreditSendRTL( PacketType, vc=num_classes,
                             credit_line=credit_line )
      for _ in range( num_routers )
    ]

    # Per-terminal, per-class ejection: merges dateline pair {2*c, 2*c+1}
    s.send_adp = [
      [ CreditRecvRTL2SendRTL( PacketType, vc=2, credit_line=credit_line )
        for _ in range( num_classes ) ]
      for _ in range( num_routers )
    ]

    # Connect routers in a bidirectional ring and wire terminal payloads
    chl_id = 0
    for i in range( num_routers ):
      next_id = ( i + 1 ) % num_routers
      s.routers[i].send[RIGHT]      //= s.channels[chl_id].recv
      s.channels[chl_id].send       //= s.routers[next_id].recv[LEFT]
      chl_id += 1

      s.routers[next_id].send[LEFT] //= s.channels[chl_id].recv
      s.channels[chl_id].send       //= s.routers[i].recv[RIGHT]
      chl_id += 1

      s.routers[i].pos         //= PositionType( i )
      s.recv_adp[i].send.msg   //= s.routers[i].recv[SELF].msg

      for c in range( num_classes ):
        s.recv[i][c]                //= s.recv_adp[i].recv[c]
        s.routers[i].send[SELF].msg //= s.send_adp[i][c].recv.msg
        s.send_adp[i][c].send       //= s.send[i][c]

    # Map class c injection <-> even VC 2*c (odd injection VCs unused)
    if num_classes == 1:
      @update
      def up_term_credit_1cls():
        for i in range( num_routers ):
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
        for i in range( num_routers ):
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
