"""
==========================================================================
RingRouterMflitCreditRTL.py
==========================================================================
Multi-flit, multi-VC credit-based ring router with wormhole grant-hold
switching and out-of-band dateline VC promotion.

Virtual channels are grouped into dateline pairs `(2c, 2c + 1)` per
traffic class `c`:
- Even output VC `2c` has a dedicated 3:1 `SwitchUnitGrantHoldRTL` fed by
  `(inport, 2c)` route units on non-dateline links (`~is_dateline[j]`).
- Odd output VC `2c + 1` has a dedicated 6:1 `SwitchUnitGrantHoldRTL` fed
  by `(inport, 2c)` on dateline crossings (`is_dateline[j]`) and by
  `(inport, 2c + 1)` unconditionally.
- Per-port `RecvRTL2CreditSendRTL` multiplexes ready VCs flit-by-flit
  onto `CreditSendIfcRTL` with independent per-VC credit gating.

Guarantees packet-atomic, zero-interleaving wormhole forwarding on every
output VC and zero `.vc_id` coupling on `HeaderFormat`.

Author : Yanghui Ou
  Date : Dec 24, 2026
"""
from pymtl3 import *

from pymtl3_net.ocnlib.ifcs.CreditIfc import (
  CreditRecvIfcRTL,
  CreditSendIfcRTL,
  RecvRTL2CreditSendRTL,
)
from pymtl3_net.router.InputUnitCreditRTL import InputUnitCreditRTL
from pymtl3_net.router.SwitchUnitGrantHoldRTL import SwitchUnitGrantHoldRTL

from .directions import LEFT, RIGHT, SELF
from .RingRouteUnitMflitRTL import RingRouteUnitMflitRTL

#-------------------------------------------------------------------------
# RingRouterMflitCreditRTL
#-------------------------------------------------------------------------

class RingRouterMflitCreditRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, Header, PositionType, num_routers=4,
                 vc=2, credit_line=2 ):
    assert num_routers >= 2, 'num_routers must be >= 2!'
    assert vc == 1 or ( vc >= 2 and vc % 2 == 0 ), (
      'vc must be 1 or an even number (2 dateline VCs per traffic class)!'
    )
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.num_inports  = 3
    s.num_outports = 3
    s.num_routers  = num_routers
    s.vc           = vc
    s.PhitType     = mk_bits( Header.nbits )
    s.zero_idx     = PositionType( 0 )
    s.last_idx     = PositionType( num_routers - 1 )

    # Interface
    s.pos  = InPort( PositionType )
    s.recv = [ CreditRecvIfcRTL( s.PhitType, vc=vc )
               for _ in range( s.num_inports ) ]
    s.send = [ CreditSendIfcRTL( s.PhitType, vc=vc )
               for _ in range( s.num_outports ) ]

    # Components
    s.input_units = [
      InputUnitCreditRTL( s.PhitType, vc=vc, credit_line=credit_line )
      for _ in range( s.num_inports )
    ]

    s.output_units = [
      RecvRTL2CreditSendRTL( s.PhitType, vc=vc, credit_line=credit_line )
      for _ in range( s.num_outports )
    ]

    for i in range( s.num_inports ):
      s.recv[i] //= s.input_units[i].recv

    for j in range( s.num_outports ):
      s.output_units[j].send //= s.send[j]

    # Per-VC wormhole grant-hold switches with dateline VC promotion
    if vc == 1:
      s.route_units  = [
        RingRouteUnitMflitRTL( Header, PositionType, num_routers )
        for _ in range( s.num_inports )
      ]
      s.switch_units = [
        SwitchUnitGrantHoldRTL( s.PhitType, num_inports=s.num_inports )
        for _ in range( s.num_outports )
      ]
      for i in range( s.num_inports ):
        s.input_units[i].send[0] //= s.route_units[i].recv
        s.pos                    //= s.route_units[i].pos
        for j in range( s.num_outports ):
          s.route_units[i].send[j] //= s.switch_units[j].recv[i]
          s.route_units[i].hold[j] //= s.switch_units[j].hold[i]
      for j in range( s.num_outports ):
        s.switch_units[j].send //= s.output_units[j].recv[0]

    else:
      num_classes   = vc // 2
      s.is_dateline = Wire( Bits3 )

      @update
      def up_is_dateline():
        s.is_dateline[LEFT ] @= ( s.pos == s.zero_idx )
        s.is_dateline[RIGHT] @= ( s.pos == s.last_idx )
        s.is_dateline[SELF ] @= 0

      # Separate even-VC and odd-VC route-unit arrays so structural wiring
      # of odd-VC RUs never shares a PyMTL3 array with up_dateline_steer.
      s.ru_even = [
        RingRouteUnitMflitRTL( Header, PositionType, num_routers )
        for _ in range( s.num_inports * num_classes )
      ]
      s.ru_odd  = [
        RingRouteUnitMflitRTL( Header, PositionType, num_routers )
        for _ in range( s.num_inports * num_classes )
      ]

      # Homogeneous 3:1 switches for even VCs (2*c) and 6:1 for odd VCs
      # (2*c + 1) so PyMTL3 translates cleanly to SystemVerilog.
      s.su_even = [
        SwitchUnitGrantHoldRTL( s.PhitType, num_inports=s.num_inports )
        for _ in range( s.num_outports * num_classes )
      ]
      s.su_odd  = [
        SwitchUnitGrantHoldRTL( s.PhitType, num_inports=s.num_inports * 2 )
        for _ in range( s.num_outports * num_classes )
      ]

      # Connect input units <-> even/odd route units
      for i in range( s.num_inports ):
        for c in range( num_classes ):
          ru_e = s.ru_even[ i * num_classes + c ]
          ru_o = s.ru_odd [ i * num_classes + c ]
          s.input_units[i].send[ 2 * c     ] //= ru_e.recv
          s.input_units[i].send[ 2 * c + 1 ] //= ru_o.recv
          s.pos                              //= ru_e.pos
          s.pos                              //= ru_o.pos

      # Structural message & odd-VC wiring
      for j in range( s.num_outports ):
        for c in range( num_classes ):
          su_e = s.su_even[ j * num_classes + c ]
          su_o = s.su_odd [ j * num_classes + c ]
          su_e.send //= s.output_units[j].recv[ 2 * c ]
          su_o.send //= s.output_units[j].recv[ 2 * c + 1 ]

          for i in range( s.num_inports ):
            ru_e = s.ru_even[ i * num_classes + c ]
            ru_o = s.ru_odd [ i * num_classes + c ]

            # Structural payload wiring (val, rdy, and hold are steered
            # below inside up_dateline_steer)
            ru_e.send[j].msg //= su_e.recv[i].msg
            ru_e.send[j].msg //= su_o.recv[i].msg
            ru_o.send[j].msg //= su_o.recv[ s.num_inports + i ].msg

      nin = s.num_inports

      @update
      def up_dateline_steer():
        for j in range( s.num_outports ):
          for c in range( num_classes ):
            for i in range( nin ):
              # Odd input VC always targets su_odd[nin + i]
              s.su_odd[ j * num_classes + c ].recv[ nin + i ].val @= (
                s.ru_odd[ i * num_classes + c ].send[j].val
              )
              s.su_odd[ j * num_classes + c ].hold[ nin + i ]     @= (
                s.ru_odd[ i * num_classes + c ].hold[j]
              )
              s.ru_odd[ i * num_classes + c ].send[j].rdy         @= (
                s.su_odd[ j * num_classes + c ].recv[ nin + i ].rdy
              )

              if s.is_dateline[j]:
                s.su_even[ j * num_classes + c ].recv[i].val @= 0
                s.su_even[ j * num_classes + c ].hold[i]     @= 0
                s.su_odd [ j * num_classes + c ].recv[i].val @= (
                  s.ru_even[ i * num_classes + c ].send[j].val
                )
                s.su_odd [ j * num_classes + c ].hold[i]     @= (
                  s.ru_even[ i * num_classes + c ].hold[j]
                )
                s.ru_even[ i * num_classes + c ].send[j].rdy @= (
                  s.su_odd [ j * num_classes + c ].recv[i].rdy
                )
              else:
                s.su_even[ j * num_classes + c ].recv[i].val @= (
                  s.ru_even[ i * num_classes + c ].send[j].val
                )
                s.su_even[ j * num_classes + c ].hold[i]     @= (
                  s.ru_even[ i * num_classes + c ].hold[j]
                )
                s.su_odd [ j * num_classes + c ].recv[i].val @= 0
                s.su_odd [ j * num_classes + c ].hold[i]     @= 0
                s.ru_even[ i * num_classes + c ].send[j].rdy @= (
                  s.su_even[ j * num_classes + c ].recv[i].rdy
                )

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    in_trace  = '|'.join([ f'{ifc}' for ifc in s.recv ])
    out_trace = '|'.join([ f'{ifc}' for ifc in s.send ])
    return f'{in_trace}({s.pos}){out_trace}'
