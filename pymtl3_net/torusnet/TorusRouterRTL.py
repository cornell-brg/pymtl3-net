"""
==========================================================================
TorusRouterRTL.py
==========================================================================
Credit-based, multi-VC 2D torus router with out-of-band dateline VC
switching and Y-to-X turn VC reset.

Uses single-stage credit-gated arbitration (`(5 * vc):1` `SwitchUnitRTL`)
paired with zero-arbiter `OutputUnitCreditRTL`. Virtual channels are
grouped into dateline pairs `(2c, 2c + 1)` per traffic class `c`:
- Crossing any ring dateline (`pos_y == last_y` going `NORTH`,
  `pos_y == 0` going `SOUTH`, `pos_x == last_x` going `EAST`, or
  `pos_x == 0` going `WEST`) promotes out-of-band to odd VC `2c + 1`.
- Turning from Y onto X (`inport in {NORTH, SOUTH}` ->
  `outport in {WEST, EAST}`) on a non-dateline X hop resets VC
  out-of-band back to even VC `2c`, keeping the 2D DOR-Y channel
  dependency graph a strict DAG with only 2 VCs per class.
- Continuing within the same dimension or ejecting (`SELF`) preserves VC.

No `.vc_id`, `src_x`, or `src_y` field is assumed or modified on
`PacketType`.

Author : Yanghui Ou, Cheng Tan
  Date : June 30, 2019; Dec 27, 2026
"""
from pymtl3 import *

from pymtl3_net.ocnlib.ifcs.CreditIfc import (
  CreditRecvIfcRTL,
  CreditSendIfcRTL,
)
from pymtl3_net.ocnlib.ifcs.PhysicalDimension import PhysicalDimension
from pymtl3_net.router.InputUnitCreditRTL import InputUnitCreditRTL
from pymtl3_net.router.OutputUnitCreditRTL import OutputUnitCreditRTL
from pymtl3_net.router.SwitchUnitRTL import SwitchUnitRTL

from .directions import *
from .DORYTorusRouteUnitRTL import DORYTorusRouteUnitRTL

#-------------------------------------------------------------------------
# TorusRouterRTL
#-------------------------------------------------------------------------

class TorusRouterRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s,
    PacketType,
    PositionType,
    InputUnitType  = InputUnitCreditRTL,
    RouteUnitType  = DORYTorusRouteUnitRTL,
    SwitchUnitType = SwitchUnitRTL,
    OutputUnitType = OutputUnitCreditRTL,
    ncols          = 2,
    nrows          = 2,
    vc             = 2,
    credit_line    = 2,
  ):
    assert ncols >= 2, 'ncols must be >= 2!'
    assert nrows >= 2, 'nrows must be >= 2!'
    assert vc == 1 or ( vc >= 2 and vc % 2 == 0 ), (
      'vc must be 1 or an even number (2 dateline VCs per traffic class)!'
    )
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.dim             = PhysicalDimension()
    s.num_inports     = 5
    s.num_outports    = 5
    s.ncols           = ncols
    s.nrows           = nrows
    s.vc              = vc
    s.num_route_units = s.num_inports * vc

    XPosType = PositionType.get_field_type( 'pos_x' )
    YPosType = PositionType.get_field_type( 'pos_y' )
    s.zero_x = XPosType( 0         )
    s.last_x = XPosType( ncols - 1 )
    s.zero_y = YPosType( 0         )
    s.last_y = YPosType( nrows - 1 )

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
      RouteUnitType( PacketType, PositionType, ncols=ncols, nrows=nrows )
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

    # Credit-gated switch requests and out-of-band dateline VC switching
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
      VcIdxType   = mk_bits( clog2( vc ) )
      s.odd_mask  = VcIdxType( 1 )
      s.even_mask = VcIdxType( ( 1 << clog2( vc ) ) - 2 )

      s.is_dateline = Wire( Bits5 )

      @update
      def up_is_dateline():
        s.is_dateline[0] @= ( s.pos.pos_y == s.last_y )  # NORTH
        s.is_dateline[1] @= ( s.pos.pos_y == s.zero_y )  # SOUTH
        s.is_dateline[2] @= ( s.pos.pos_x == s.zero_x )  # WEST
        s.is_dateline[3] @= ( s.pos.pos_x == s.last_x )  # EAST
        s.is_dateline[4] @= 0                            # SELF

      @update
      def up_credit_gate():
        for i in range( s.num_inports ):
          for v in range( vc ):
            for j in range( s.num_outports ):
              if s.is_dateline[j]:
                s.switch_units[j].recv[ i * vc + v ].val @= (
                  s.route_units[ i * vc + v ].send[j].val &
                  s.output_units[j].has_credit[ v | s.odd_mask ]
                )
              elif ( ( ( i == 0 ) | ( i == 1 ) ) &
                     ( ( j == 2 ) | ( j == 3 ) ) ):
                s.switch_units[j].recv[ i * vc + v ].val @= (
                  s.route_units[ i * vc + v ].send[j].val &
                  s.output_units[j].has_credit[ v & s.even_mask ]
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
                  s.output_units[j].vc_en[ v | s.odd_mask  ] @= 1
                elif ( ( ( i == 0 ) | ( i == 1 ) ) &
                       ( ( j == 2 ) | ( j == 3 ) ) ):
                  s.output_units[j].vc_en[ v & s.even_mask ] @= 1
                else:
                  s.output_units[j].vc_en[v]                 @= 1

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    in_trace  = '|'.join([ f'{ifc}' for ifc in s.recv ])
    out_trace = '|'.join([ f'{ifc}' for ifc in s.send ])
    return f'{in_trace}({s.pos}){out_trace}'

  #-----------------------------------------------------------------------
  # elaborate_physical
  #-----------------------------------------------------------------------

  def elaborate_physical( s ):
    s.dim.w = 50
    s.dim.h = 50
