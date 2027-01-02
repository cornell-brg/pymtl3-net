"""
==========================================================================
TorusRouterMflitCreditRTL.py
==========================================================================
Multi-flit, multi-VC credit-based 2D torus router with wormhole
grant-hold switching, out-of-band 2D dateline VC promotion, and Y-to-X
turn VC reset.

Virtual channels are grouped into dateline pairs `(2c, 2c + 1)` per
traffic class `c`:
- Even output VC `2c` uses a 7:1 `SwitchUnitGrantHoldRTL` fed by
  `(inport, 2c)` on non-dateline links (`~is_dateline[j]`) and by
  `(inport in {NORTH, SOUTH}, 2c + 1)` on non-dateline Y-to-X turns
  (`j in {WEST, EAST}`), resetting Y's dateline VC back to X's even VC.
- Odd output VC `2c + 1` uses a 10:1 `SwitchUnitGrantHoldRTL` fed by
  `(inport, 2c)` on dateline crossings (`is_dateline[j]`) and by
  `(inport, 2c + 1)` on all non-resetting hops.
- Per-port `RecvRTL2CreditSendRTL` multiplexes ready VCs flit-by-flit
  onto `CreditSendIfcRTL` with independent per-VC credit gating.

Guarantees packet-atomic, zero-interleaving wormhole forwarding on every
output VC with zero `.vc_id`, `src_x`, or `src_y` coupling on
`HeaderFormat`.

Author : Yanghui Ou
  Date : Dec 27, 2026
"""
from pymtl3 import *

from pymtl3_net.ocnlib.ifcs.CreditIfc import (
  CreditRecvIfcRTL,
  CreditSendIfcRTL,
  RecvRTL2CreditSendRTL,
)
from pymtl3_net.router.InputUnitCreditRTL import InputUnitCreditRTL
from pymtl3_net.router.SwitchUnitGrantHoldRTL import SwitchUnitGrantHoldRTL

from .DORYTorusRouteUnitMflitRTL import DORYTorusRouteUnitMflitRTL

#-------------------------------------------------------------------------
# TorusRouterMflitCreditRTL
#-------------------------------------------------------------------------

class TorusRouterMflitCreditRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, Header, PositionType, ncols=2, nrows=2,
                 vc=2, credit_line=2 ):
    assert ncols >= 2, 'ncols must be >= 2!'
    assert nrows >= 2, 'nrows must be >= 2!'
    assert vc == 1 or ( vc >= 2 and vc % 2 == 0 ), (
      'vc must be 1 or an even number (2 dateline VCs per traffic class)!'
    )
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.num_inports  = 5
    s.num_outports = 5
    s.ncols        = ncols
    s.nrows        = nrows
    s.vc           = vc
    s.PhitType     = mk_bits( Header.nbits )

    XPosType = PositionType.get_field_type( 'pos_x' )
    YPosType = PositionType.get_field_type( 'pos_y' )
    s.zero_x = XPosType( 0         )
    s.last_x = XPosType( ncols - 1 )
    s.zero_y = YPosType( 0         )
    s.last_y = YPosType( nrows - 1 )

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

    # Per-VC wormhole grant-hold switches with 2D dateline VC switching
    if vc == 1:
      s.route_units  = [
        DORYTorusRouteUnitMflitRTL( Header, PositionType,
                                    ncols=ncols, nrows=nrows )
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
      s.is_dateline = Wire( Bits5 )

      @update
      def up_is_dateline():
        s.is_dateline[0] @= ( s.pos.pos_y == s.last_y )  # NORTH
        s.is_dateline[1] @= ( s.pos.pos_y == s.zero_y )  # SOUTH
        s.is_dateline[2] @= ( s.pos.pos_x == s.zero_x )  # WEST
        s.is_dateline[3] @= ( s.pos.pos_x == s.last_x )  # EAST
        s.is_dateline[4] @= 0                            # SELF

      # Separate even-VC and odd-VC route-unit arrays so structural wiring
      # never shares a PyMTL3 array with up_dateline_steer.
      s.ru_even = [
        DORYTorusRouteUnitMflitRTL( Header, PositionType,
                                    ncols=ncols, nrows=nrows )
        for _ in range( s.num_inports * num_classes )
      ]
      s.ru_odd  = [
        DORYTorusRouteUnitMflitRTL( Header, PositionType,
                                    ncols=ncols, nrows=nrows )
        for _ in range( s.num_inports * num_classes )
      ]

      # Homogeneous 7:1 switches for even VCs (slots 0..4 = ru_even[0..4],
      # slots 5..6 = ru_odd[NORTH, SOUTH] for Y->X turn reset) and 10:1
      # switches for odd VCs (slots 0..4 = ru_even, slots 5..9 = ru_odd).
      s.su_even = [
        SwitchUnitGrantHoldRTL( s.PhitType, num_inports=s.num_inports + 2 )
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

      # Structural payload wiring (val, rdy, and hold steered below)
      nin = s.num_inports
      for j in range( s.num_outports ):
        for c in range( num_classes ):
          su_e = s.su_even[ j * num_classes + c ]
          su_o = s.su_odd [ j * num_classes + c ]
          su_e.send //= s.output_units[j].recv[ 2 * c ]
          su_o.send //= s.output_units[j].recv[ 2 * c + 1 ]

          for i in range( nin ):
            ru_e = s.ru_even[ i * num_classes + c ]
            ru_o = s.ru_odd [ i * num_classes + c ]

            ru_e.send[j].msg //= su_e.recv[i].msg
            ru_e.send[j].msg //= su_o.recv[i].msg
            ru_o.send[j].msg //= su_o.recv[ nin + i ].msg
            if i < 2:
              ru_o.send[j].msg //= su_e.recv[ nin + i ].msg

      @update
      def up_dateline_steer():
        for j in range( s.num_outports ):
          for c in range( num_classes ):
            for i in range( nin ):
              if s.is_dateline[j]:
                # Dateline crossing: both even & odd VCs target su_odd
                s.su_even[ j * num_classes + c ].recv[i].val       @= 0
                s.su_even[ j * num_classes + c ].hold[i]           @= 0
                s.su_odd [ j * num_classes + c ].recv[i].val       @= (
                  s.ru_even[ i * num_classes + c ].send[j].val
                )
                s.su_odd [ j * num_classes + c ].hold[i]           @= (
                  s.ru_even[ i * num_classes + c ].hold[j]
                )
                s.ru_even[ i * num_classes + c ].send[j].rdy       @= (
                  s.su_odd [ j * num_classes + c ].recv[i].rdy
                )

                if i < 2:
                  s.su_even[ j * num_classes + c ].recv[ nin + i ].val @= 0
                  s.su_even[ j * num_classes + c ].hold[ nin + i ]     @= 0
                s.su_odd [ j * num_classes + c ].recv[ nin + i ].val @= (
                  s.ru_odd[ i * num_classes + c ].send[j].val
                )
                s.su_odd [ j * num_classes + c ].hold[ nin + i ]     @= (
                  s.ru_odd[ i * num_classes + c ].hold[j]
                )
                s.ru_odd [ i * num_classes + c ].send[j].rdy         @= (
                  s.su_odd[ j * num_classes + c ].recv[ nin + i ].rdy
                )

              elif ( ( i < 2 ) & ( ( j == 2 ) | ( j == 3 ) ) ):
                # Non-dateline Y->X turn: both VCs reset to su_even
                s.su_even[ j * num_classes + c ].recv[i].val       @= (
                  s.ru_even[ i * num_classes + c ].send[j].val
                )
                s.su_even[ j * num_classes + c ].hold[i]           @= (
                  s.ru_even[ i * num_classes + c ].hold[j]
                )
                s.su_odd [ j * num_classes + c ].recv[i].val       @= 0
                s.su_odd [ j * num_classes + c ].hold[i]           @= 0
                s.ru_even[ i * num_classes + c ].send[j].rdy       @= (
                  s.su_even[ j * num_classes + c ].recv[i].rdy
                )

                s.su_even[ j * num_classes + c ].recv[ nin + i ].val @= (
                  s.ru_odd[ i * num_classes + c ].send[j].val
                )
                s.su_even[ j * num_classes + c ].hold[ nin + i ]     @= (
                  s.ru_odd[ i * num_classes + c ].hold[j]
                )
                s.su_odd [ j * num_classes + c ].recv[ nin + i ].val @= 0
                s.su_odd [ j * num_classes + c ].hold[ nin + i ]     @= 0
                s.ru_odd [ i * num_classes + c ].send[j].rdy         @= (
                  s.su_even[ j * num_classes + c ].recv[ nin + i ].rdy
                )

              else:
                # Non-dateline same-dimension or SELF: preserve VC
                s.su_even[ j * num_classes + c ].recv[i].val       @= (
                  s.ru_even[ i * num_classes + c ].send[j].val
                )
                s.su_even[ j * num_classes + c ].hold[i]           @= (
                  s.ru_even[ i * num_classes + c ].hold[j]
                )
                s.su_odd [ j * num_classes + c ].recv[i].val       @= 0
                s.su_odd [ j * num_classes + c ].hold[i]           @= 0
                s.ru_even[ i * num_classes + c ].send[j].rdy       @= (
                  s.su_even[ j * num_classes + c ].recv[i].rdy
                )

                if i < 2:
                  s.su_even[ j * num_classes + c ].recv[ nin + i ].val @= 0
                  s.su_even[ j * num_classes + c ].hold[ nin + i ]     @= 0
                s.su_odd [ j * num_classes + c ].recv[ nin + i ].val @= (
                  s.ru_odd[ i * num_classes + c ].send[j].val
                )
                s.su_odd [ j * num_classes + c ].hold[ nin + i ]     @= (
                  s.ru_odd[ i * num_classes + c ].hold[j]
                )
                s.ru_odd [ i * num_classes + c ].send[j].rdy         @= (
                  s.su_odd[ j * num_classes + c ].recv[ nin + i ].rdy
                )

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    in_trace  = '|'.join([ f'{ifc}' for ifc in s.recv ])
    out_trace = '|'.join([ f'{ifc}' for ifc in s.send ])
    return f'{in_trace}({s.pos}){out_trace}'
