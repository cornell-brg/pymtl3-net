'''
==========================================================================
DeserializerRTL.py
==========================================================================
A generic deserializer unit with val/rdy stream interfaces.

Author : Yanghui Ou
  Date : Feb 26, 2020; Dec 5, 2026
'''
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from .Counter import Counter

class DeserializerRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, in_nbits, max_nblocks ):

    # Accept either an integer bitwidth or a PyMTL Bits/BitStruct type

    if not isinstance( in_nbits, int ):
      in_nbits = in_nbits.nbits

    assert in_nbits > 0, 'in_nbits must be positive!'
    assert max_nblocks >= 1, 'max_nblocks must be at least 1!'

    # Local parameters

    InType    = mk_bits( in_nbits )
    OutType   = mk_bits( in_nbits * max_nblocks )
    CountType = mk_bits( clog2( max_nblocks + 1 ) )

    s.STATE_IDLE  = b1(0)
    s.STATE_RECV  = b1(1)
    s.in_nbits    = in_nbits
    s.max_nblocks = max_nblocks

    # Interface

    s.recv = RecvIfcRTL( InType    )
    s.len  = InPort    ( CountType )
    s.send = SendIfcRTL( OutType   )

    # Components

    s.state      = Wire( Bits1     )
    s.state_next = Wire( Bits1     )
    s.idx        = Wire( CountType )
    s.len_r      = Wire( CountType )
    s.out_r      = [ Wire( InType ) for _ in range( max_nblocks ) ]
    s.recv_xfer  = Wire( Bits1     )
    s.send_xfer  = Wire( Bits1     )

    s.counter = Counter( CountType )
    s.counter.decr  //= 0
    s.counter.count //= s.idx

    # Handshake wires (strict val/rdy: send.val independent of send.rdy)

    s.send.val  //= lambda: ( s.state == s.STATE_RECV ) & ( s.idx == s.len_r )
    s.send_xfer //= lambda: s.send.val & s.send.rdy
    s.recv_xfer //= lambda: s.recv.val & s.recv.rdy

    # Length register

    @update_ff
    def up_len_r():
      if s.reset:
        s.len_r <<= 0
      elif ( ( s.state == s.STATE_IDLE ) & s.recv_xfer ) | \
           ( s.send_xfer & s.recv_xfer ):
        # Clamp len == 0 to 1 to avoid corrupting state/index
        s.len_r <<= s.len if s.len > 0 else 1
      elif s.state_next == s.STATE_IDLE:
        s.len_r <<= 0

    # Output register write logic

    if max_nblocks == 1:
      @update_ff
      def up_out_r_1():
        if s.reset:
          s.out_r[0] <<= 0
        elif s.send_xfer:
          if s.recv_xfer:
            s.out_r[0] <<= s.recv.msg
          else:
            s.out_r[0] <<= 0
        elif s.recv_xfer:
          s.out_r[0] <<= s.recv.msg

      s.send.msg //= s.out_r[0]

    else:
      SelType = mk_bits( clog2( max_nblocks ) )

      @update_ff
      def up_out_r():
        if s.reset:
          for i in range( max_nblocks ):
            s.out_r[i] <<= 0
        elif s.send_xfer:
          if s.recv_xfer:
            s.out_r[0] <<= s.recv.msg
          else:
            s.out_r[0] <<= 0
          for i in range( 1, max_nblocks ):
            s.out_r[i] <<= 0
        elif s.recv_xfer:
          s.out_r[ trunc( s.idx, SelType ) ] <<= s.recv.msg

      for i in range( max_nblocks ):
        s.send.msg[ i*in_nbits : (i+1)*in_nbits ] //= s.out_r[i]

    # Counter increment

    s.counter.incr //= s.recv_xfer

    # Recv ready logic

    @update
    def up_recv_rdy():
      if s.state == s.STATE_IDLE:
        s.recv.rdy @= 1
      elif s.idx < s.len_r:
        s.recv.rdy @= 1
      elif s.send_xfer:
        s.recv.rdy @= 1
      else:
        s.recv.rdy @= 0

    # State transition logic

    @update_ff
    def up_state():
      if s.reset:
        s.state <<= s.STATE_IDLE
      else:
        s.state <<= s.state_next

    @update
    def up_state_next():
      if s.state == s.STATE_IDLE:
        if s.recv_xfer:
          s.state_next         @= s.STATE_RECV
          s.counter.load       @= 1
          s.counter.load_value @= 1
        else:
          s.state_next         @= s.STATE_IDLE
          s.counter.load       @= 0
          s.counter.load_value @= 0
      else: # STATE_RECV
        if s.send_xfer:
          if s.recv_xfer:
            s.state_next         @= s.STATE_RECV
            s.counter.load       @= 1
            s.counter.load_value @= 1
          else:
            s.state_next         @= s.STATE_IDLE
            s.counter.load       @= 1
            s.counter.load_value @= 0
        else:
          s.state_next         @= s.STATE_RECV
          s.counter.load       @= 0
          s.counter.load_value @= 0

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    state = 'I' if s.state == s.STATE_IDLE else \
            'R' if s.state == s.STATE_RECV else \
            '?'
    return f'{s.recv}({state}:{s.idx}<{s.len_r}){s.send}'
