"""
==========================================================================
DORYTorusRouteUnitRTL.py
==========================================================================
Shortest-path dimension-ordered (DOR-Y) route unit for a 2D torus with
val/rdy interfaces.

Computes output direction (NORTH, SOUTH, WEST, EAST, SELF) purely from
`pos` and `recv.msg.(dst_x, dst_y)` without inspecting or mutating any
`.vc_id`, `src_x`, or `src_y` field on `PacketType`. Out-of-band 2D
dateline VC promotion and Y-to-X turn VC reset are handled in
`TorusRouterRTL`.

Author : Yanghui Ou, Cheng Tan
  Date : June 29, 2019; Dec 27, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from .directions import *

#-------------------------------------------------------------------------
# DORYTorusRouteUnitRTL
#-------------------------------------------------------------------------

class DORYTorusRouteUnitRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType, ncols=2, nrows=2 ):
    assert ncols >= 2, 'ncols must be >= 2!'
    assert nrows >= 2, 'nrows must be >= 2!'

    # Constants
    s.num_outports = 5
    s.ncols        = ncols
    s.nrows        = nrows

    pos_x_nbits  = PositionType.get_field_type( 'pos_x' ).nbits
    pos_y_nbits  = PositionType.get_field_type( 'pos_y' ).nbits
    dst_x_nbits  = PacketType.get_field_type( 'dst_x' ).nbits
    dst_y_nbits  = PacketType.get_field_type( 'dst_y' ).nbits
    x_dist_nbits = max( clog2( ncols + 1 ), pos_x_nbits, dst_x_nbits )
    y_dist_nbits = max( clog2( nrows + 1 ), pos_y_nbits, dst_y_nbits )
    XDistType    = mk_bits( x_dist_nbits )
    YDistType    = mk_bits( y_dist_nbits )

    s.last_col_id = XDistType( ncols - 1 )
    s.last_row_id = YDistType( nrows - 1 )

    # Interface
    s.recv = RecvIfcRTL( PacketType )
    s.send = [ SendIfcRTL( PacketType ) for _ in range( s.num_outports ) ]
    s.pos  = InPort( PositionType )

    # Wires
    s.out_dir    = Wire( Bits3     )
    s.send_rdy   = Wire( Bits5     )
    s.north_dist = Wire( YDistType )
    s.south_dist = Wire( YDistType )
    s.west_dist  = Wire( XDistType )
    s.east_dist  = Wire( XDistType )

    # Structural message and ready wiring
    for i in range( s.num_outports ):
      s.send_rdy[i] //= s.send[i].rdy
      s.send[i].msg //= s.recv.msg

    # Shortest-path Y-axis distance (overflow- and underflow-free)
    @update
    def up_ns_dist():
      if zext( s.recv.msg.dst_y, YDistType ) < zext( s.pos.pos_y, YDistType ):
        s.south_dist @= (
          zext( s.pos.pos_y, YDistType ) -
          zext( s.recv.msg.dst_y, YDistType )
        )
        s.north_dist @= (
          ( s.last_row_id - zext( s.pos.pos_y, YDistType ) ) +
          zext( s.recv.msg.dst_y, YDistType ) + 1
        )
      else:
        s.south_dist @= (
          ( s.last_row_id - zext( s.recv.msg.dst_y, YDistType ) ) +
          zext( s.pos.pos_y, YDistType ) + 1
        )
        s.north_dist @= (
          zext( s.recv.msg.dst_y, YDistType ) -
          zext( s.pos.pos_y, YDistType )
        )

    # Shortest-path X-axis distance (overflow- and underflow-free)
    @update
    def up_we_dist():
      if zext( s.recv.msg.dst_x, XDistType ) < zext( s.pos.pos_x, XDistType ):
        s.west_dist @= (
          zext( s.pos.pos_x, XDistType ) -
          zext( s.recv.msg.dst_x, XDistType )
        )
        s.east_dist @= (
          ( s.last_col_id - zext( s.pos.pos_x, XDistType ) ) +
          zext( s.recv.msg.dst_x, XDistType ) + 1
        )
      else:
        s.west_dist @= (
          ( s.last_col_id - zext( s.recv.msg.dst_x, XDistType ) ) +
          zext( s.pos.pos_x, XDistType ) + 1
        )
        s.east_dist @= (
          zext( s.recv.msg.dst_x, XDistType ) -
          zext( s.pos.pos_x, XDistType )
        )

    # Output direction and valid steering (DOR-Y: Y first, then X)
    @update
    def up_ru_routing():
      s.out_dir @= 0
      for i in range( s.num_outports ):
        s.send[i].val @= 0

      if s.recv.val:
        if ( ( zext( s.pos.pos_x, XDistType ) ==
               zext( s.recv.msg.dst_x, XDistType ) ) &
             ( zext( s.pos.pos_y, YDistType ) ==
               zext( s.recv.msg.dst_y, YDistType ) ) ):
          s.out_dir @= SELF
        elif ( zext( s.recv.msg.dst_y, YDistType ) !=
               zext( s.pos.pos_y, YDistType ) ):
          s.out_dir @= NORTH if s.north_dist < s.south_dist else SOUTH
        else:
          s.out_dir @= WEST if s.west_dist < s.east_dist else EAST

        s.send[ s.out_dir ].val @= 1

    @update
    def up_ru_recv_rdy():
      s.recv.rdy @= s.send_rdy[ s.out_dir ]

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    out_str = '|'.join([ f'{ifc}' for ifc in s.send ])
    dir_str = (
      'N' if s.out_dir == NORTH else
      'S' if s.out_dir == SOUTH else
      'W' if s.out_dir == WEST  else
      'E' if s.out_dir == EAST  else
      'L'
    )
    return f'{s.recv}({dir_str}){out_str}'
