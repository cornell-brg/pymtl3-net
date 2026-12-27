"""
==========================================================================
DTRBflyRouteUnitRTL.py
==========================================================================
Non-destructive stage-indexed destination tag routing (DTR) unit for a
k-ary n-fly butterfly network.

The packet `dst` field packs `n_fly` base-`k` digits (each `clog2(k)`
bits wide, MSB = stage 0 .. LSB = stage `n_fly - 1`). Each stage selects
its digit using `s.pos.stage` without mutating `recv.msg`, preserving
`dst` end-to-end.

Author : Yanghui Ou, Cheng Tan
  Date : April 6, 2019; Dec 26, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

#-------------------------------------------------------------------------
# DTRBflyRouteUnitRTL
#-------------------------------------------------------------------------

class DTRBflyRouteUnitRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType, num_outports, n_fly=3 ):

    assert num_outports >= 2, 'num_outports (k_ary) must be >= 2!'
    assert n_fly >= 1,        'n_fly must be >= 1!'

    # Constants

    s.num_outports = num_outports
    digit_nbits    = clog2( s.num_outports )
    OutType        = mk_bits( digit_nbits )

    dst_nbits = PacketType.get_field_type( 'dst' ).nbits
    assert dst_nbits == digit_nbits * n_fly, (
      f'Expected PacketType.dst width {digit_nbits * n_fly}, '
      f'got {dst_nbits}'
    )

    # Interface

    s.recv = RecvIfcRTL( PacketType )
    s.send = [ SendIfcRTL( PacketType ) for _ in range( s.num_outports ) ]
    s.pos  = InPort( PositionType )

    # Components

    s.out_dir  = Wire( OutType )
    s.send_rdy = Wire( mk_bits( s.num_outports ) )
    s.digits   = [ Wire( OutType ) for _ in range( n_fly ) ]

    # Structural connections

    for st in range( n_fly ):
      lo = ( n_fly - 1 - st ) * digit_nbits
      hi = lo + digit_nbits
      s.digits[st] //= s.recv.msg.dst[ lo : hi ]

    for i in range( s.num_outports ):
      s.recv.msg    //= s.send[i].msg
      s.send_rdy[i] //= s.send[i].rdy

    # Routing logic

    if n_fly == 1:

      @update
      def up_ru_routing_1fly():
        s.out_dir @= OutType(0)
        for i in range( s.num_outports ):
          s.send[i].val @= b1(0)

        if s.recv.val:
          s.out_dir               @= s.digits[0]
          s.send[ s.out_dir ].val @= b1(1)

    else:

      @update
      def up_ru_routing():
        s.out_dir @= OutType(0)
        for i in range( s.num_outports ):
          s.send[i].val @= b1(0)

        if s.recv.val:
          s.out_dir               @= s.digits[ s.pos.stage ]
          s.send[ s.out_dir ].val @= b1(1)

    @update
    def up_ru_recv_rdy():
      s.recv.rdy @= s.send_rdy[ s.out_dir ]

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    out_str = "|".join( [ str( x ) for x in s.send ] )
    return f"{s.recv}({s.out_dir}){out_str}"
