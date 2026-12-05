'''
==========================================================================
SerializerRTL.py
==========================================================================
A generic serializer unit with val/rdy stream interfaces.

Author : Yanghui Ou
  Date : Feb 25, 2020; Dec 5, 2026
'''
from pymtl3 import *
from pymtl3.stdlib.basic_rtl import Mux
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from .Counter import Counter

class SerializerRTL( Component ):

  #-----------------------------------------------------------------------
  # Construct
  #-----------------------------------------------------------------------

  def construct( s, out_nbits, max_nblocks ):

    # Accept either an integer bitwidth or a PyMTL Bits/BitStruct type

    if not isinstance( out_nbits, int ):
      out_nbits = out_nbits.nbits

    assert out_nbits > 0, 'out_nbits must be positive!'
    assert max_nblocks >= 1, 'max_nblocks must be at least 1!'

    # Local parameters

    InType    = mk_bits( out_nbits * max_nblocks )
    OutType   = mk_bits( out_nbits )
    CountType = mk_bits( clog2( max_nblocks + 1 ) )

    s.STATE_IDLE  = b1(0)
    s.STATE_SEND  = b1(1)
    s.out_nbits   = out_nbits
    s.max_nblocks = max_nblocks

    # Interface

    s.recv = RecvIfcRTL( InType    )
    s.send = SendIfcRTL( OutType   )
    s.len  = InPort    ( CountType )

    # Components

    s.state      = Wire( Bits1     )
    s.state_next = Wire( Bits1     )
    s.in_r       = Wire( InType    )
    s.len_r      = Wire( CountType )
    s.recv_xfer  = Wire( Bits1     )
    s.send_xfer  = Wire( Bits1     )

    s.counter = Counter( CountType )
    s.counter.decr //= 0

    if max_nblocks > 1:
      s.sel_nbits = clog2( max_nblocks )
      s.mux       = Mux( OutType, max_nblocks )
      for i in range( max_nblocks ):
        s.mux.in_[i] //= s.in_r[ i*out_nbits : (i+1)*out_nbits ]
      s.mux.sel //= s.counter.count[ 0:s.sel_nbits ]

    # Handshake wires

    s.recv.rdy  //= lambda: s.state == s.STATE_IDLE
    s.recv_xfer //= lambda: s.recv.val & s.recv.rdy
    s.send_xfer //= lambda: s.send.val & s.send.rdy

    # Input register

    @update_ff
    def up_in_r():
      if s.reset:
        s.in_r  <<= 0
        s.len_r <<= 0
      elif s.recv_xfer & ( s.state_next != s.STATE_IDLE ):
        s.in_r  <<= s.recv.msg
        # Clamp len == 0 to 1 to avoid underflow/wrap-around
        s.len_r <<= s.len if s.len > 0 else 1
      elif s.state_next == s.STATE_IDLE:
        s.len_r <<= 0

    # Counter control

    s.counter.load //= lambda: s.recv_xfer | ( s.state_next == s.STATE_IDLE )
    s.counter.incr //= lambda: s.send_xfer & ( s.state_next != s.STATE_IDLE )

    @update
    def up_counter_load_value():
      if ( ( s.state == s.STATE_IDLE ) & s.send_xfer &
           ( s.state_next != s.STATE_IDLE ) ):
        s.counter.load_value @= 1
      else:
        s.counter.load_value @= 0

    # Send logic (strict val/rdy: send.val/msg independent of send.rdy)

    if max_nblocks > 1:
      @update
      def up_send_msg():
        if s.state == s.STATE_IDLE:
          s.send.msg @= s.recv.msg[ 0:out_nbits ]
        else:
          s.send.msg @= s.mux.out
    else:
      @update
      def up_send_msg_1():
        if s.state == s.STATE_IDLE:
          s.send.msg @= s.recv.msg
        else:
          s.send.msg @= s.in_r

    @update
    def up_send_val():
      if s.state == s.STATE_IDLE:
        s.send.val @= s.recv.val
      else:
        s.send.val @= 1

    # State transition logic

    @update_ff
    def up_state():
      if s.reset:
        s.state <<= s.STATE_IDLE
      else:
        s.state <<= s.state_next

    if max_nblocks > 1:
      @update
      def up_state_next():
        if s.state == s.STATE_IDLE:
          # If effective len is 1 (len <= 1) and bypassed, stay IDLE
          if s.recv_xfer & ( s.len <= 1 ) & s.send_xfer:
            s.state_next @= s.STATE_IDLE
          elif s.recv_xfer:
            s.state_next @= s.STATE_SEND
          else:
            s.state_next @= s.STATE_IDLE
        else: # STATE_SEND
          if ( s.counter.count == s.len_r - 1 ) & s.send_xfer:
            s.state_next @= s.STATE_IDLE
          else:
            s.state_next @= s.STATE_SEND
    else:
      @update
      def up_state_next_1():
        if s.state == s.STATE_IDLE:
          if s.recv_xfer & s.send_xfer:
            s.state_next @= s.STATE_IDLE
          elif s.recv_xfer:
            s.state_next @= s.STATE_SEND
          else:
            s.state_next @= s.STATE_IDLE
        else: # STATE_SEND
          if s.send_xfer:
            s.state_next @= s.STATE_IDLE
          else:
            s.state_next @= s.STATE_SEND

  #-----------------------------------------------------------------------
  # line trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    state = 'I' if s.state == s.STATE_IDLE else \
            'S' if s.state == s.STATE_SEND else \
            '?'
    return f'{s.recv}({state}{s.counter.count}<{s.len_r}){s.send}'
