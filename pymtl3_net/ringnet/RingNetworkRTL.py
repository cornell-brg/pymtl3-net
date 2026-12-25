"""
==========================================================================
RingNetworkRTL.py
==========================================================================
Single-class ring network with val/rdy terminal ports and credit-based
dateline VC channels internally.

All terminal traffic injects on VC 0; `RingRouterRTL` promotes VC 0 to
VC 1 out-of-band when crossing the dateline (no `.vc_id` field required
on `PacketType`).

Author : Yanghui Ou, Cheng Tan
  Date : June 22, 2019; Dec 24, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelCreditRTL import ChannelCreditRTL
from pymtl3_net.ocnlib.ifcs.CreditIfc import CreditRecvRTL2SendRTL
from pymtl3_net.router.OutputUnitCreditRTL import OutputUnitCreditRTL

from .directions import *
from .RingRouterRTL import RingRouterRTL

#-------------------------------------------------------------------------
# RingNetworkRTL
#-------------------------------------------------------------------------

class RingNetworkRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s,
    PacketType,
    PositionType,
    num_routers = 4,
    chl_lat     = 0,
    vc          = 2,
    credit_line = 2,
  ):
    assert num_routers >= 2, 'num_routers must be >= 2!'
    assert vc == 1 or ( vc >= 2 and vc % 2 == 0 ), (
      'vc must be 1 or an even number!'
    )
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Constants
    s.num_routers  = num_routers
    s.vc           = vc
    s.num_channels = num_routers * 2
    VCType         = mk_bits( vc )

    # Interface
    s.recv = [ RecvIfcRTL( PacketType ) for _ in range( s.num_routers ) ]
    s.send = [ SendIfcRTL( PacketType ) for _ in range( s.num_routers ) ]

    # Components
    s.routers = [
      RingRouterRTL( PacketType, PositionType, num_routers,
                     vc=vc, credit_line=credit_line )
      for _ in range( num_routers )
    ]

    s.channels = [
      ChannelCreditRTL( PacketType, vc=vc, latency=chl_lat )
      for _ in range( s.num_channels )
    ]

    s.recv_adp = [
      OutputUnitCreditRTL( PacketType, vc=vc, credit_line=credit_line )
      for _ in range( num_routers )
    ]

    s.send_adp = [
      CreditRecvRTL2SendRTL( PacketType, vc=vc, credit_line=credit_line )
      for _ in range( num_routers )
    ]

    # Connect routers in a bidirectional ring via credit channels
    chl_id = 0
    for i in range( s.num_routers ):
      next_id = ( i + 1 ) % num_routers
      s.routers[i].send[RIGHT]      //= s.channels[chl_id].recv
      s.channels[chl_id].send       //= s.routers[next_id].recv[LEFT]
      chl_id += 1

      s.routers[next_id].send[LEFT] //= s.channels[chl_id].recv
      s.channels[chl_id].send       //= s.routers[i].recv[RIGHT]
      chl_id += 1

      # Structural router position and terminal adapters (inject on VC 0)
      s.routers[i].pos        //= PositionType( i )
      s.recv[i]               //= s.recv_adp[i].recv
      s.recv_adp[i].vc_en     //= VCType( 1 )
      s.recv_adp[i].send      //= s.routers[i].recv[SELF]
      s.routers[i].send[SELF] //= s.send_adp[i].recv
      s.send_adp[i].send      //= s.send[i]

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s, level='1pkt' ):
    if level == 'simple':
      in_trace  = '|'.join([ f'{ifc}' for ifc in s.recv ])
      out_trace = '|'.join([ f'{ifc}' for ifc in s.send ])
      return f'{in_trace}(){out_trace}'

    send_lst = []
    recv_lst = []
    for r in s.routers:
      has_recv = any([ r.recv[i].en for i in range( 3 ) ])
      has_send = any([ r.send[i].en for i in range( 3 ) ])
      if has_send:
        send_lst.append( f'{r.pos}' )
      if has_recv:
        recv_lst.append( f'{r.pos}' )
    send_str = ','.join( send_lst )
    recv_str = ','.join( recv_lst )
    return f' {send_str:2} -> {recv_str:2}'
