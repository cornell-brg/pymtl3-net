"""
==========================================================================
DORYTorusRouteUnitMflitRTL.py
==========================================================================
Shortest-path multi-flit DOR-Y 2D torus route unit with grant-hold
signaling.

Uses header-encoded body flit count (`plen_field_name`, default `'plen'`)
and latches `out_dir` across all body flits of a packet while asserting
`hold[out_dir]` so downstream wormhole switches preserve packet atomicity.
No `.vc_id`, `src_x`, or `src_y` field is assumed or modified on
`HeaderFormat`; out-of-band 2D dateline VC promotion and Y-to-X turn VC
reset are handled in `TorusRouterMflitCreditRTL`.

Author : Yanghui Ou
  Date : Dec 27, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.ocnlib.rtl import Counter
from pymtl3_net.ocnlib.utils import get_plen_type

from .directions import EAST, NORTH, SELF, SOUTH, WEST

#-------------------------------------------------------------------------
# DORYTorusRouteUnitMflitRTL
#-------------------------------------------------------------------------

class DORYTorusRouteUnitMflitRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, HeaderFormat, PositionType, ncols=2, nrows=2,
                 plen_field_name='plen' ):
    assert ncols >= 2, 'ncols must be >= 2!'
    assert nrows >= 2, 'nrows must be >= 2!'

    # Local parameters
    s.num_outports = 5
    s.ncols        = ncols
    s.nrows        = nrows
    s.HeaderFormat = HeaderFormat
    s.PhitType     = mk_bits( HeaderFormat.nbits )
    s.STATE_HEADER = b1(0)
    s.STATE_BODY   = b1(1)

    PLenType     = get_plen_type( HeaderFormat, plen_field_name )
    pos_x_nbits  = PositionType.get_field_type( 'pos_x' ).nbits
    pos_y_nbits  = PositionType.get_field_type( 'pos_y' ).nbits
    dst_x_nbits  = HeaderFormat.get_field_type( 'dst_x' ).nbits
    dst_y_nbits  = HeaderFormat.get_field_type( 'dst_y' ).nbits
    x_dist_nbits = max( clog2( ncols + 1 ), pos_x_nbits, dst_x_nbits )
    y_dist_nbits = max( clog2( nrows + 1 ), pos_y_nbits, dst_y_nbits )
    XDistType    = mk_bits( x_dist_nbits )
    YDistType    = mk_bits( y_dist_nbits )

    s.last_col_id = XDistType( ncols - 1 )
    s.last_row_id = YDistType( nrows - 1 )

    # Interface
    s.recv = RecvIfcRTL( s.PhitType )
    s.pos  = InPort( PositionType )
    s.send = [ SendIfcRTL( s.PhitType ) for _ in range( s.num_outports ) ]
    s.hold = [ OutPort( Bits1 ) for _ in range( s.num_outports ) ]

    # Internal wires & body-flit counter
    s.header        = Wire( HeaderFormat )
    s.header_plen   = Wire( PLenType     )
    s.state         = Wire( Bits1        )
    s.state_next    = Wire( Bits1        )
    s.out_dir_r     = Wire( Bits3        )
    s.out_dir       = Wire( Bits3        )
    s.send_rdy      = Wire( Bits5        )
    s.any_send_xfer = Wire( Bits1        )
    s.north_dist    = Wire( YDistType    )
    s.south_dist    = Wire( YDistType    )
    s.west_dist     = Wire( XDistType    )
    s.east_dist     = Wire( XDistType    )

    s.header_plen //= getattr( s.header, plen_field_name )

    s.counter = m = Counter( PLenType )
    m.incr       //= 0
    m.load_value //= s.header_plen

    @update
    def up_header_cast():
      s.header @= s.recv.msg

    for i in range( s.num_outports ):
      s.recv.msg    //= s.send[i].msg
      s.send_rdy[i] //= s.send[i].rdy

    @update
    def up_recv_rdy():
      s.recv.rdy @= s.send_rdy[ s.out_dir ]

    @update
    def up_any_send_xfer():
      s.any_send_xfer @= 0
      for i in range( s.num_outports ):
        if s.send[i].val & s.send[i].rdy:
          s.any_send_xfer @= 1

    # Shortest-path Y-axis distance (overflow- and underflow-free)
    @update
    def up_ns_dist():
      if zext( s.header.dst_y, YDistType ) < zext( s.pos.pos_y, YDistType ):
        s.south_dist @= (
          zext( s.pos.pos_y, YDistType ) -
          zext( s.header.dst_y, YDistType )
        )
        s.north_dist @= (
          ( s.last_row_id - zext( s.pos.pos_y, YDistType ) ) +
          zext( s.header.dst_y, YDistType ) + 1
        )
      else:
        s.south_dist @= (
          ( s.last_row_id - zext( s.header.dst_y, YDistType ) ) +
          zext( s.pos.pos_y, YDistType ) + 1
        )
        s.north_dist @= (
          zext( s.header.dst_y, YDistType ) -
          zext( s.pos.pos_y, YDistType )
        )

    # Shortest-path X-axis distance (overflow- and underflow-free)
    @update
    def up_we_dist():
      if zext( s.header.dst_x, XDistType ) < zext( s.pos.pos_x, XDistType ):
        s.west_dist @= (
          zext( s.pos.pos_x, XDistType ) -
          zext( s.header.dst_x, XDistType )
        )
        s.east_dist @= (
          ( s.last_col_id - zext( s.pos.pos_x, XDistType ) ) +
          zext( s.header.dst_x, XDistType ) + 1
        )
      else:
        s.west_dist @= (
          ( s.last_col_id - zext( s.header.dst_x, XDistType ) ) +
          zext( s.pos.pos_x, XDistType ) + 1
        )
        s.east_dist @= (
          zext( s.header.dst_x, XDistType ) -
          zext( s.pos.pos_x, XDistType )
        )

    # Packet header/body FSM
    @update_ff
    def up_state_r():
      if s.reset:
        s.state <<= s.STATE_HEADER
      else:
        s.state <<= s.state_next

    @update
    def up_state_next():
      if s.state == s.STATE_HEADER:
        if s.any_send_xfer & ( s.header_plen > 0 ):
          s.state_next @= s.STATE_BODY
        else:
          s.state_next @= s.STATE_HEADER
      else:
        if ( s.counter.count == 1 ) & s.any_send_xfer:
          s.state_next @= s.STATE_HEADER
        else:
          s.state_next @= s.STATE_BODY

    @update
    def up_counter_ctrl():
      if s.state == s.STATE_HEADER:
        s.counter.load @= ( s.state_next == s.STATE_BODY )
        s.counter.decr @= 0
      else:
        s.counter.load @= 0
        s.counter.decr @= s.any_send_xfer

    # Output direction steering and latch across body flits (DOR-Y)
    @update
    def up_out_dir():
      if ( s.state == s.STATE_HEADER ) & s.recv.val:
        if ( ( zext( s.pos.pos_x, XDistType ) ==
               zext( s.header.dst_x, XDistType ) ) &
             ( zext( s.pos.pos_y, YDistType ) ==
               zext( s.header.dst_y, YDistType ) ) ):
          s.out_dir @= SELF
        elif ( zext( s.header.dst_y, YDistType ) !=
               zext( s.pos.pos_y, YDistType ) ):
          s.out_dir @= NORTH if s.north_dist < s.south_dist else SOUTH
        else:
          s.out_dir @= WEST if s.west_dist < s.east_dist else EAST
      else:
        s.out_dir @= s.out_dir_r

    @update_ff
    def up_out_dir_r():
      if s.reset:
        s.out_dir_r <<= 0
      else:
        s.out_dir_r <<= s.out_dir

    @update
    def up_send_val_hold():
      for i in range( s.num_outports ):
        s.send[i].val @= ( i == s.out_dir ) & s.recv.val
        s.hold[i]     @= ( i == s.out_dir ) & ( s.state == s.STATE_BODY )

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    send_trace = '|'.join([ f'{ifc}' for ifc in s.send ])
    hold       = ''.join([ '^' if h else '.' for h in s.hold ])
    state      = 'H' if s.state == s.STATE_HEADER else 'B'
    cnt        = s.counter.count
    return f'{s.recv}({s.pos}[{state}{cnt}]{s.out_dir}{hold}){send_trace}'
