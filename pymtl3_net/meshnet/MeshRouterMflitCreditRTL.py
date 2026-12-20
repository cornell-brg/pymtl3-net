"""
==========================================================================
MeshRouterMflitCreditRTL.py
==========================================================================
Multi-flit, multi-VC credit-based mesh router using XY routing.

Each virtual channel maintains its own wormhole grant-hold switch per
output port (5:1 `SwitchUnitGrantHoldRTL`), while per-port credit-gated
`RecvRTL2CreditSendRTL` multiplexes ready VCs flit-by-flit onto each
physical `CreditSendIfcRTL` link.

Author : Yanghui Ou
  Date : Dec 19, 2026
"""
from pymtl3 import *

from pymtl3_net.ocnlib.ifcs.CreditIfc import (
  CreditRecvIfcRTL,
  CreditSendIfcRTL,
  RecvRTL2CreditSendRTL,
)
from pymtl3_net.router.InputUnitCreditRTL import InputUnitCreditRTL
from pymtl3_net.router.SwitchUnitGrantHoldRTL import SwitchUnitGrantHoldRTL

from .MeshRouteUnitRTLMflitXY import MeshRouteUnitRTLMflitXY

#-------------------------------------------------------------------------
# MeshRouterMflitCreditRTL
#-------------------------------------------------------------------------

class MeshRouterMflitCreditRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, Header, PositionType, vc=2, credit_line=2 ):
    assert vc >= 1, 'vc must be >= 1!'
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.num_inports  = 5
    s.num_outports = 5
    s.vc           = vc
    s.PhitType     = mk_bits( Header.nbits )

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

    s.route_units = [
      MeshRouteUnitRTLMflitXY( Header, PositionType )
      for _ in range( s.num_inports * vc )
    ]

    s.switch_units = [
      SwitchUnitGrantHoldRTL( s.PhitType, num_inports=s.num_inports )
      for _ in range( s.num_outports * vc )
    ]

    s.output_units = [
      RecvRTL2CreditSendRTL( s.PhitType, vc=vc, credit_line=credit_line )
      for _ in range( s.num_outports )
    ]

    # Connections
    for i in range( s.num_inports ):
      s.recv[i] //= s.input_units[i].recv
      for v in range( vc ):
        ru = s.route_units[ i * vc + v ]
        s.input_units[i].send[v] //= ru.recv
        s.pos                    //= ru.pos

    for i in range( s.num_inports ):
      for v in range( vc ):
        ru = s.route_units[ i * vc + v ]
        for j in range( s.num_outports ):
          su = s.switch_units[ j * vc + v ]
          ru.send[j] //= su.recv[i]
          ru.hold[j] //= su.hold[i]

    for j in range( s.num_outports ):
      for v in range( vc ):
        s.switch_units[ j * vc + v ].send //= s.output_units[j].recv[v]
      s.output_units[j].send //= s.send[j]

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    in_trace  = '|'.join([ f'{ifc}' for ifc in s.recv ])
    out_trace = '|'.join([ f'{ifc}' for ifc in s.send ])
    return f'{in_trace}({s.pos}){out_trace}'
