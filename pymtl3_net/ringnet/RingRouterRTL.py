"""
==========================================================================
RingRouterRTL.py
==========================================================================
Credit-based, multi-VC ring router with out-of-band dateline VC
switching.

Uses single-stage credit-gated arbitration (`(3 * vc):1` `SwitchUnitRTL`)
paired with zero-arbiter `OutputUnitCreditRTL`. Virtual channels are
grouped into dateline pairs `(2c, 2c + 1)` per traffic class `c`:
packets travel on even VC `2c` until crossing the ring dateline
(`pos == last_idx` going `RIGHT`, or `pos == 0` going `LEFT`), where they
are promoted out-of-band to odd VC `2c + 1`. No `.vc_id` field is
assumed or modified on `PacketType`.

Author : Yanghui Ou, Cheng Tan
  Date : June 25, 2019; Dec 24, 2026
"""
from pymtl3 import *

from pymtl3_net.ocnlib.ifcs.CreditIfc import (
  CreditRecvIfcRTL,
  CreditSendIfcRTL,
)
from pymtl3_net.router.InputUnitCreditRTL import InputUnitCreditRTL
from pymtl3_net.router.OutputUnitCreditRTL import OutputUnitCreditRTL
from pymtl3_net.router.SwitchUnitRTL import SwitchUnitRTL

from .directions import *
from .RingRouteUnitRTL import RingRouteUnitRTL

#-------------------------------------------------------------------------
# RingRouterRTL
#-------------------------------------------------------------------------

class RingRouterRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s,
    PacketType,
    PositionType,
    num_routers,
    InputUnitType  = InputUnitCreditRTL,
    RouteUnitType  = RingRouteUnitRTL,
    SwitchUnitType = SwitchUnitRTL,
    OutputUnitType = OutputUnitCreditRTL,
    vc             = 2,
    credit_line    = 2,
  ):
    assert num_routers >= 2, 'num_routers must be >= 2!'
    assert vc == 1 or ( vc >= 2 and vc % 2 == 0 ), (
      'vc must be 1 or an even number (2 dateline VCs per traffic class)!'
    )
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.num_inports     = 3
    s.num_outports    = 3
    s.vc              = vc
    s.num_route_units = s.num_inports * vc
    s.zero_idx        = PositionType( 0 )
    s.last_idx        = PositionType( num_routers - 1 )

    # Interface
    s.pos  = InPort( PositionType )
    s.recv = [ CreditRecvIfcRTL( PacketType, vc=vc )
               for _ in range( s.num_inports ) ]
    s.send = [ CreditSendIfcRTL( PacketType, vc=vc )
               for _ in range( s.num_outports ) ]

    # Components
    s.input_units = [
      InputUnitType( PacketType, vc=vc, credit_line=credit_line )
      for _ in range( s.num_inports )
    ]

    s.route_units = [
      RouteUnitType( PacketType, PositionType, num_routers )
      for _ in range( s.num_route_units )
    ]

    s.switch_units = [
      SwitchUnitType( PacketType, num_inports=s.num_route_units )
      for _ in range( s.num_outports )
    ]

    s.output_units = [
      OutputUnitType( PacketType, vc=vc, credit_line=credit_line )
      for _ in range( s.num_outports )
    ]

    # Connections
    for i in range( s.num_inports ):
      s.recv[i] //= s.input_units[i].recv
      for v in range( vc ):
        ru = s.route_units[ i * vc + v ]
        s.input_units[i].send[v] //= ru.recv
        s.pos                    //= ru.pos

    for r in range( s.num_route_units ):
      for j in range( s.num_outports ):
        s.route_units[r].send[j].msg //= s.switch_units[j].recv[r].msg
        s.route_units[r].send[j].rdy //= s.switch_units[j].recv[r].rdy

    for j in range( s.num_outports ):
      s.switch_units[j].send //= s.output_units[j].recv
      s.output_units[j].send //= s.send[j]

    # Credit-gated switch requests and out-of-band dateline VC promotion
    if vc == 1:
      for j in range( s.num_outports ):
        s.output_units[j].vc_en //= 1

      @update
      def up_credit_gate_1vc():
        for i in range( s.num_inports ):
          for j in range( s.num_outports ):
            s.switch_units[j].recv[i].val @= (
              s.route_units[i].send[j].val &
              s.output_units[j].has_credit
            )

    else:
      s.is_dateline = Wire( Bits3 )

      @update
      def up_is_dateline():
        s.is_dateline[LEFT ] @= ( s.pos == s.zero_idx )
        s.is_dateline[RIGHT] @= ( s.pos == s.last_idx )
        s.is_dateline[SELF ] @= 0

      @update
      def up_credit_gate():
        for i in range( s.num_inports ):
          for v in range( vc ):
            for j in range( s.num_outports ):
              if s.is_dateline[j]:
                s.switch_units[j].recv[ i * vc + v ].val @= (
                  s.route_units[ i * vc + v ].send[j].val &
                  s.output_units[j].has_credit[ v | 1 ]
                )
              else:
                s.switch_units[j].recv[ i * vc + v ].val @= (
                  s.route_units[ i * vc + v ].send[j].val &
                  s.output_units[j].has_credit[v]
                )

      @update
      def up_out_vc_en():
        for j in range( s.num_outports ):
          for v in range( vc ):
            s.output_units[j].vc_en[v] @= 0
          for v in range( vc ):
            for i in range( s.num_inports ):
              if s.switch_units[j].grants[ i * vc + v ]:
                if s.is_dateline[j]:
                  s.output_units[j].vc_en[ v | 1 ] @= 1
                else:
                  s.output_units[j].vc_en[v]       @= 1

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    in_trace  = '|'.join([ f'{ifc}' for ifc in s.recv ])
    out_trace = '|'.join([ f'{ifc}' for ifc in s.send ])
    return f'{in_trace}({s.pos}){out_trace}'
