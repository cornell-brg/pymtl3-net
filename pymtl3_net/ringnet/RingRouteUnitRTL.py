"""
==========================================================================
RingRouteUnitRTL.py
==========================================================================
Shortest-path ring route unit with val/rdy interface.

Computes output direction (LEFT, RIGHT, SELF) purely from `pos` and
`recv.msg.dst` without inspecting or mutating any `.vc_id` field on
`PacketType`. Dateline VC promotion is handled out-of-band in
`RingRouterRTL`.

Author : Yanghui Ou, Cheng Tan
  Date : April 6, 2019; Dec 24, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from .directions import *

#-------------------------------------------------------------------------
# RingRouteUnitRTL
#-------------------------------------------------------------------------

class RingRouteUnitRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType, num_routers=4 ):
    assert num_routers >= 2, 'num_routers must be >= 2!'

    # Constants
    s.num_outports = 3
    s.num_routers  = num_routers

    dst_nbits  = PacketType.get_field_type( 'dst' ).nbits
    dist_nbits = max( clog2( num_routers ), PositionType.nbits, dst_nbits )
    DistType   = mk_bits( dist_nbits )
    s.last_idx = DistType( num_routers - 1 )

    # Interface
    s.recv = RecvIfcRTL( PacketType )
    s.send = [ SendIfcRTL( PacketType ) for _ in range( s.num_outports ) ]
    s.pos  = InPort( PositionType )

    # Wires
    s.out_dir    = Wire( mk_bits( clog2( s.num_outports ) ) )
    s.send_rdy   = Wire( mk_bits( s.num_outports ) )
    s.left_dist  = Wire( DistType )
    s.right_dist = Wire( DistType )

    # Structural message and ready wiring
    for i in range( s.num_outports ):
      s.send_rdy[i] //= s.send[i].rdy
      s.send[i].msg //= s.recv.msg

    # Shortest-path distance computation (overflow- and underflow-free)
    @update
    def up_left_right_dist():
      if zext( s.recv.msg.dst, DistType ) < zext( s.pos, DistType ):
        s.left_dist  @= (
          zext( s.pos, DistType ) - zext( s.recv.msg.dst, DistType )
        )
        s.right_dist @= (
          ( s.last_idx - zext( s.pos, DistType ) ) +
          zext( s.recv.msg.dst, DistType ) + 1
        )
      else:
        s.left_dist  @= (
          ( s.last_idx - zext( s.recv.msg.dst, DistType ) ) +
          zext( s.pos, DistType ) + 1
        )
        s.right_dist @= (
          zext( s.recv.msg.dst, DistType ) - zext( s.pos, DistType )
        )

    # Output direction and valid steering
    @update
    def up_ru_routing():
      s.out_dir @= 0
      for i in range( s.num_outports ):
        s.send[i].val @= 0

      if s.recv.val:
        if zext( s.pos, DistType ) == zext( s.recv.msg.dst, DistType ):
          s.out_dir @= SELF
        elif s.left_dist < s.right_dist:
          s.out_dir @= LEFT
        else:
          s.out_dir @= RIGHT

        s.send[ s.out_dir ].val @= 1

    @update
    def up_ru_recv_rdy():
      s.recv.rdy @= s.send_rdy[ s.out_dir ]

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    out_str = '|'.join([ f'{ifc}' for ifc in s.send ])
    return f'{s.recv}({s.out_dir}){out_str}'
