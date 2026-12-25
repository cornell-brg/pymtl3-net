"""
==========================================================================
RingRouteUnitMflitRTL.py
==========================================================================
Shortest-path multi-flit ring route unit with grant-hold signaling.

Uses header-encoded body flit count (`plen_field_name`, default `'plen'`)
and latches `out_dir` across all body flits of a packet while asserting
`hold[out_dir]` so downstream wormhole switches preserve packet atomicity.
No `.vc_id` field is assumed or modified on `HeaderFormat`; dateline VC
promotion is handled out-of-band in `RingRouterMflitCreditRTL`.

Author : Yanghui Ou
  Date : Dec 24, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.ocnlib.rtl import Counter
from pymtl3_net.ocnlib.utils import get_plen_type

from .directions import LEFT, RIGHT, SELF

#-------------------------------------------------------------------------
# RingRouteUnitMflitRTL
#-------------------------------------------------------------------------

class RingRouteUnitMflitRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, HeaderFormat, PositionType, num_routers=4,
                 plen_field_name='plen' ):
    assert num_routers >= 2, 'num_routers must be >= 2!'

    # Local parameters
    s.num_outports = 3
    s.num_routers  = num_routers
    s.HeaderFormat = HeaderFormat
    s.PhitType     = mk_bits( HeaderFormat.nbits )
    s.STATE_HEADER = b1(0)
    s.STATE_BODY   = b1(1)

    PLenType   = get_plen_type( HeaderFormat, plen_field_name )
    DirType    = mk_bits( clog2( s.num_outports ) )
    dst_nbits  = HeaderFormat.get_field_type( 'dst' ).nbits
    dist_nbits = max( clog2( num_routers ), PositionType.nbits, dst_nbits )
    DistType   = mk_bits( dist_nbits )
    s.last_idx = DistType( num_routers - 1 )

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
    s.out_dir_r     = Wire( DirType      )
    s.out_dir       = Wire( DirType      )
    s.send_rdy      = Wire( mk_bits( s.num_outports ) )
    s.any_send_xfer = Wire( Bits1        )
    s.left_dist     = Wire( DistType     )
    s.right_dist    = Wire( DistType     )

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

    # Shortest-path distance computation (overflow- and underflow-free)
    @update
    def up_left_right_dist():
      if zext( s.header.dst, DistType ) < zext( s.pos, DistType ):
        s.left_dist  @= (
          zext( s.pos, DistType ) - zext( s.header.dst, DistType )
        )
        s.right_dist @= (
          ( s.last_idx - zext( s.pos, DistType ) ) +
          zext( s.header.dst, DistType ) + 1
        )
      else:
        s.left_dist  @= (
          ( s.last_idx - zext( s.header.dst, DistType ) ) +
          zext( s.pos, DistType ) + 1
        )
        s.right_dist @= (
          zext( s.header.dst, DistType ) - zext( s.pos, DistType )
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

    # Output direction steering and latch across body flits
    @update
    def up_out_dir():
      if ( s.state == s.STATE_HEADER ) & s.recv.val:
        if zext( s.pos, DistType ) == zext( s.header.dst, DistType ):
          s.out_dir @= SELF
        elif s.left_dist < s.right_dist:
          s.out_dir @= LEFT
        else:
          s.out_dir @= RIGHT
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
