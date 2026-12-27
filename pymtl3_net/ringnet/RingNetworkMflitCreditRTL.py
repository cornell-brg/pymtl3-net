"""
==========================================================================
RingNetworkMflitCreditRTL.py
==========================================================================
Multi-flit, multi-class credit-based ring network with pipelined credit
channels and out-of-band dateline VC switching.

Terminal ports expose per-class `val/rdy` multi-flit streams (`recv[i][c]`,
`send[i][c]`), matching `MeshNetworkMflitCreditRTL`'s 2D terminal
interface so `ReqRespRingRTL` can compose seamlessly over a ring in
multi-flit mode with zero head-of-line blocking, zero protocol deadlock,
and strictly contiguous (non-interleaved) multi-flit packet ejection.

Each traffic class `c` maps internally to a private dateline VC pair
`(2c, 2c + 1)`: terminal injection enters on even VC `2c`,
`RingRouterMflitCreditRTL` promotes `2c -> 2c + 1` out-of-band across the
ring dateline with per-VC wormhole grant-hold, and per-class
`MflitDatelineEjectRTL` merges `{2c, 2c + 1}` back onto `send[i][c]` with
packet-atomic grant-hold arbitration.

Inter-router channel latency can be configured via
`set_param( 'top.dut.channels*.construct', latency=N )`.

Author : Yanghui Ou
  Date : Dec 24, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelCreditRTL import ChannelCreditRTL
from pymtl3_net.ocnlib.ifcs.CreditIfc import (
  CreditRecvIfcRTL,
  RecvRTL2CreditSendRTL,
)
from pymtl3_net.ocnlib.rtl import Counter
from pymtl3_net.ocnlib.utils import get_plen_type
from pymtl3_net.router.InputUnitCreditRTL import InputUnitCreditRTL
from pymtl3_net.router.SwitchUnitGrantHoldRTL import SwitchUnitGrantHoldRTL

from .directions import LEFT, RIGHT, SELF
from .RingRouterMflitCreditRTL import RingRouterMflitCreditRTL

#-------------------------------------------------------------------------
# MflitDatelineEjectRTL
#-------------------------------------------------------------------------
# Merges a class's dateline VC pair `{2c, 2c + 1}` from a 2-VC credit
# stream onto a single packet-atomic multi-flit `SendIfcRTL` using a 2:1
# `SwitchUnitGrantHoldRTL` so concurrent pre-dateline and post-dateline
# multi-flit packets never interleave at terminal ejection.

class MflitDatelineEjectRTL( Component ):

  def construct( s, Header, credit_line=2, plen_field_name='plen' ):
    assert credit_line >= 1, 'credit_line must be >= 1!'

    s.PhitType     = mk_bits( Header.nbits )
    s.STATE_HEADER = b1(0)
    s.STATE_BODY   = b1(1)
    PLenType       = get_plen_type( Header, plen_field_name )

    # Interface
    s.recv = CreditRecvIfcRTL( s.PhitType, vc=2 )
    s.send = SendIfcRTL( s.PhitType )

    # Per-VC input queues + packet-atomic 2:1 grant-hold switch
    s.in_unit     = InputUnitCreditRTL( s.PhitType, vc=2,
                                        credit_line=credit_line )
    s.switch_unit = SwitchUnitGrantHoldRTL( s.PhitType, num_inports=2 )

    s.recv             //= s.in_unit.recv
    s.switch_unit.send //= s.send

    # Per-VC body-flit trackers driving registered grant-hold
    s.hdr      = [ Wire( Header   ) for _ in range( 2 ) ]
    s.hdr_plen = [ Wire( PLenType ) for _ in range( 2 ) ]
    s.state    = [ Wire( Bits1    ) for _ in range( 2 ) ]
    s.state_n  = [ Wire( Bits1    ) for _ in range( 2 ) ]
    s.xfer     = [ Wire( Bits1    ) for _ in range( 2 ) ]
    s.cnt      = [ Counter( PLenType ) for _ in range( 2 ) ]

    for v in range( 2 ):
      s.in_unit.send[v]    //= s.switch_unit.recv[v]
      s.hdr_plen[v]        //= getattr( s.hdr[v], plen_field_name )
      s.cnt[v].incr        //= 0
      s.cnt[v].load_value  //= s.hdr_plen[v]

    @update
    def up_hdr_xfer():
      for v in range( 2 ):
        s.hdr[v]  @= s.in_unit.send[v].msg
        s.xfer[v] @= s.in_unit.send[v].val & s.switch_unit.recv[v].rdy

    @update_ff
    def up_state_r():
      for v in range( 2 ):
        if s.reset:
          s.state[v] <<= s.STATE_HEADER
        else:
          s.state[v] <<= s.state_n[v]

    @update
    def up_fsm():
      for v in range( 2 ):
        if s.state[v] == s.STATE_HEADER:
          if s.xfer[v] & ( s.hdr_plen[v] > 0 ):
            s.state_n[v] @= s.STATE_BODY
          else:
            s.state_n[v] @= s.STATE_HEADER
          s.cnt[v].load         @= ( s.state_n[v] == s.STATE_BODY )
          s.cnt[v].decr         @= 0
          s.switch_unit.hold[v] @= 0
        else:
          if ( s.cnt[v].count == 1 ) & s.xfer[v]:
            s.state_n[v] @= s.STATE_HEADER
          else:
            s.state_n[v] @= s.STATE_BODY
          s.cnt[v].load         @= 0
          s.cnt[v].decr         @= s.xfer[v]
          s.switch_unit.hold[v] @= 1

  def line_trace( s ):
    return f'{s.recv}(){s.send}'

#-------------------------------------------------------------------------
# RingNetworkMflitCreditRTL
#-------------------------------------------------------------------------

class RingNetworkMflitCreditRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, Header, PositionType, num_routers=4,
                 num_classes=2, credit_line=2 ):
    assert num_routers >= 2, 'num_routers must be >= 2!'
    assert num_classes >= 1, 'num_classes must be >= 1!'
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.num_routers  = num_routers
    s.num_classes  = num_classes
    s.vc           = num_classes * 2
    s.PhitType     = mk_bits( Header.nbits )
    s.num_channels = num_routers * 2

    # Interface (per-terminal, per-class multi-flit val/rdy streams)
    s.recv = [ [ RecvIfcRTL( s.PhitType ) for _ in range( num_classes ) ]
               for _ in range( num_routers ) ]
    s.send = [ [ SendIfcRTL( s.PhitType ) for _ in range( num_classes ) ]
               for _ in range( num_routers ) ]

    # Components
    s.routers = [
      RingRouterMflitCreditRTL( Header, PositionType, num_routers,
                                vc=s.vc, credit_line=credit_line )
      for _ in range( num_routers )
    ]

    s.channels = [
      ChannelCreditRTL( s.PhitType, vc=s.vc )
      for _ in range( s.num_channels )
    ]

    # Per-terminal injection: class c drives even VC 2*c on router SELF
    s.recv_adp = [
      RecvRTL2CreditSendRTL( s.PhitType, vc=num_classes,
                             credit_line=credit_line )
      for _ in range( num_routers )
    ]

    # Per-terminal, per-class packet-atomic ejection merging {2*c, 2*c+1}
    s.send_adp = [
      [ MflitDatelineEjectRTL( Header, credit_line=credit_line )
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
