"""
==========================================================================
TorusNetworkMflitCreditRTL.py
==========================================================================
Multi-flit, multi-class credit-based 2D torus network with pipelined
credit channels and out-of-band 2D dateline VC switching.

Terminal ports expose per-class `val/rdy` multi-flit streams
(`recv[i][c]`, `send[i][c]`), matching `MeshNetworkMflitCreditRTL` and
`RingNetworkMflitCreditRTL` so `ReqRespTorusRTL` can compose seamlessly
over a 2D torus in multi-flit mode with zero head-of-line blocking, zero
cyclic/protocol deadlock, and strictly contiguous (non-interleaved)
multi-flit packet ejection.

Each traffic class `c` maps internally to a private dateline VC pair
`(2c, 2c + 1)`: terminal injection enters on even VC `2c`,
`TorusRouterMflitCreditRTL` promotes `2c -> 2c + 1` across Y/X datelines
and resets `2c + 1 -> 2c` on non-dateline Y-to-X turns with per-VC
wormhole grant-hold, and per-class `MflitDatelineEjectRTL` merges
`{2c, 2c + 1}` back onto `send[i][c]` atomically.

Inter-router channel latency can be configured via
`set_param( 'top.dut.channels*.construct', latency=N )`.

Author : Yanghui Ou
  Date : Dec 27, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelCreditRTL import ChannelCreditRTL
from pymtl3_net.ocnlib.ifcs.CreditIfc import RecvRTL2CreditSendRTL
from pymtl3_net.ringnet.RingNetworkMflitCreditRTL import (
  MflitDatelineEjectRTL,
)

from .directions import EAST, NORTH, SELF, SOUTH, WEST
from .TorusRouterMflitCreditRTL import TorusRouterMflitCreditRTL

#-------------------------------------------------------------------------
# TorusNetworkMflitCreditRTL
#-------------------------------------------------------------------------

class TorusNetworkMflitCreditRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, Header, PositionType, ncols=4, nrows=4,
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
    s.PhitType      = mk_bits( Header.nbits )
    s.num_channels  = s.num_routers * 4
    XType           = PositionType.get_field_type( 'pos_x' )
    YType           = PositionType.get_field_type( 'pos_y' )

    # Interface (per-terminal, per-class multi-flit val/rdy streams)
    s.recv = [ [ RecvIfcRTL( s.PhitType ) for _ in range( num_classes ) ]
               for _ in range( s.num_terminals ) ]
    s.send = [ [ SendIfcRTL( s.PhitType ) for _ in range( num_classes ) ]
               for _ in range( s.num_terminals ) ]

    # Components
    s.routers = [
      TorusRouterMflitCreditRTL( Header, PositionType,
                                 ncols=ncols, nrows=nrows,
                                 vc=s.vc, credit_line=credit_line )
      for _ in range( s.num_routers )
    ]

    s.channels = [
      ChannelCreditRTL( s.PhitType, vc=s.vc )
      for _ in range( s.num_channels )
    ]

    # Per-terminal injection: class c drives even VC 2*c on router SELF
    s.recv_adp = [
      RecvRTL2CreditSendRTL( s.PhitType, vc=num_classes,
                             credit_line=credit_line )
      for _ in range( s.num_routers )
    ]

    # Per-terminal, per-class packet-atomic ejection merging {2*c, 2*c+1}
    s.send_adp = [
      [ MflitDatelineEjectRTL( Header, credit_line=credit_line )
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
