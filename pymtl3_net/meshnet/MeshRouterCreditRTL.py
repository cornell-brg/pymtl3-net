"""
==========================================================================
MeshRouterCreditRTL.py
==========================================================================
Single-flit, multi-VC credit-based mesh router.

Uses single-stage credit-gated arbitration (`(5 * vc):1` `SwitchUnitRTL`)
paired with zero-arbiter `OutputUnitCreditRTL`. Virtual channel selection
is structural by port index (no `.vc_id` or `.plen` field is assumed on
`PacketType`).

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
from pymtl3 import *

from pymtl3_net.ocnlib.ifcs.CreditIfc import (
  CreditRecvIfcRTL,
  CreditSendIfcRTL,
)
from pymtl3_net.router.InputUnitCreditRTL import InputUnitCreditRTL
from pymtl3_net.router.OutputUnitCreditRTL import OutputUnitCreditRTL
from pymtl3_net.router.SwitchUnitRTL import SwitchUnitRTL

from .DORXMeshRouteUnitRTL import DORXMeshRouteUnitRTL

#-------------------------------------------------------------------------
# MeshRouterCreditRTL
#-------------------------------------------------------------------------

class MeshRouterCreditRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType, vc=2, credit_line=2,
                 RouteUnitType=DORXMeshRouteUnitRTL ):
    assert vc >= 1, 'vc must be >= 1!'
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.num_inports     = 5
    s.num_outports    = 5
    s.vc              = vc
    s.num_route_units = s.num_inports * vc

    # Interface
    s.pos  = InPort( PositionType )
    s.recv = [ CreditRecvIfcRTL( PacketType, vc=vc )
               for _ in range( s.num_inports ) ]
    s.send = [ CreditSendIfcRTL( PacketType, vc=vc )
               for _ in range( s.num_outports ) ]

    # Components
    s.input_units = [
      InputUnitCreditRTL( PacketType, vc=vc, credit_line=credit_line )
      for _ in range( s.num_inports )
    ]

    s.route_units = [
      RouteUnitType( PacketType, PositionType )
      for _ in range( s.num_route_units )
    ]

    s.switch_units = [
      SwitchUnitRTL( PacketType, num_inports=s.num_route_units )
      for _ in range( s.num_outports )
    ]

    s.output_units = [
      OutputUnitCreditRTL( PacketType, vc=vc, credit_line=credit_line )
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

    # Credit-gated switch requests and structural one-hot VC enable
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
      @update
      def up_credit_gate():
        for i in range( s.num_inports ):
          for v in range( vc ):
            for j in range( s.num_outports ):
              s.switch_units[j].recv[ i * vc + v ].val @= (
                s.route_units[ i * vc + v ].send[j].val &
                s.output_units[j].has_credit[v]
              )

      @update
      def up_out_vc_en():
        for j in range( s.num_outports ):
          for v in range( vc ):
            s.output_units[j].vc_en[v] @= 0
            for i in range( s.num_inports ):
              if s.switch_units[j].grants[ i * vc + v ]:
                s.output_units[j].vc_en[v] @= 1

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    in_trace  = '|'.join([ f'{ifc}' for ifc in s.recv ])
    out_trace = '|'.join([ f'{ifc}' for ifc in s.send ])
    return f'{in_trace}({s.pos}){out_trace}'
