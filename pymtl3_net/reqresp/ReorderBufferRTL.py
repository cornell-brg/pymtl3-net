"""
==========================================================================
ReorderBufferRTL.py
==========================================================================
Circular-FIFO pre-allocated Reorder Buffer (ROB) for strict in-order
response retirement.

- `alloc`: allocates the `tail` slot on request issue, saves the
  requester's original tag (`TagType`), and returns the slot index.
- `fill` / `fill_idx`: accepts arriving responses in any order into
  their pre-allocated slot. `fill.rdy` is always 1 so responses never
  backpressure the response network (zero reorder deadlock).
- `retire` / `retire_tag`: retires completed entries strictly in issue
  order from `head` with their saved `TagType`.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

#-------------------------------------------------------------------------
# ReorderBufferRTL
#-------------------------------------------------------------------------

class ReorderBufferRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, TagType, RespType, num_entries=2 ):
    assert num_entries >= 1, 'num_entries must be >= 1!'

    # Local parameters
    s.TagType     = TagType
    s.RespType    = RespType
    s.num_entries = num_entries
    idx_nbits     = 1 if num_entries == 1 else clog2( num_entries )
    IdxType       = mk_bits( idx_nbits )

    # Interface
    s.alloc      = CalleeIfcRTL( en=True, rdy=True,
                                 MsgType=TagType, RetType=IdxType )
    s.fill       = RecvIfcRTL( RespType )
    s.fill_idx   = InPort    ( IdxType  )
    s.retire     = SendIfcRTL( RespType )
    s.retire_tag = OutPort   ( TagType  )

    # Storage
    s.tag_r         = [ Wire( TagType  ) for _ in range( num_entries ) ]
    s.resp_r        = [ Wire( RespType ) for _ in range( num_entries ) ]
    s.alloc_valid_r = [ Wire( Bits1    ) for _ in range( num_entries ) ]
    s.resp_valid_r  = [ Wire( Bits1    ) for _ in range( num_entries ) ]

    s.head_r     = Wire( IdxType )
    s.tail_r     = Wire( IdxType )
    s.head_next  = Wire( IdxType )
    s.tail_next  = Wire( IdxType )
    s.fill_xfer  = Wire( Bits1   )
    s.ret_xfer   = Wire( Bits1   )

    # Pre-allocated slots guarantee fill is always ready (deadlock-free)
    s.fill.rdy  //= 1
    s.fill_xfer //= lambda: s.fill.val & s.fill.rdy
    s.ret_xfer  //= lambda: s.retire.val & s.retire.rdy
    s.alloc.ret //= s.tail_r

    # Alloc readiness at tail_r
    @update
    def up_alloc_rdy():
      s.alloc.rdy @= 0
      for i in range( num_entries ):
        if s.tail_r == i:
          s.alloc.rdy @= ~s.alloc_valid_r[i]

    # Retire outputs at head_r
    @update
    def up_retire():
      s.retire.val @= 0
      s.retire.msg @= RespType()
      s.retire_tag @= TagType()
      for i in range( num_entries ):
        if s.head_r == i:
          s.retire.val @= s.alloc_valid_r[i] & s.resp_valid_r[i]
          s.retire.msg @= s.resp_r[i]
          s.retire_tag @= s.tag_r[i]

    # Circular pointer wrap (supports arbitrary num_entries >= 1)
    if num_entries == 1:
      s.head_next //= 0
      s.tail_next //= 0
    else:
      last_idx = IdxType( num_entries - 1 )

      @update
      def up_ptrs_next():
        if s.head_r == last_idx:
          s.head_next @= 0
        else:
          s.head_next @= s.head_r + 1

        if s.tail_r == last_idx:
          s.tail_next @= 0
        else:
          s.tail_next @= s.tail_r + 1

    # Sequential updates (alloc, fill, and retire touch disjoint slots)
    @update_ff
    def up_rob():
      if s.reset:
        s.head_r <<= 0
        s.tail_r <<= 0
        for i in range( num_entries ):
          s.alloc_valid_r[i] <<= 0
          s.resp_valid_r[i]  <<= 0
          s.tag_r[i]         <<= TagType()
          s.resp_r[i]        <<= RespType()
      else:
        if s.alloc.en:
          s.tail_r <<= s.tail_next
        if s.ret_xfer:
          s.head_r <<= s.head_next

        for i in range( num_entries ):
          if s.alloc.en & ( s.tail_r == i ):
            s.alloc_valid_r[i] <<= 1
            s.resp_valid_r[i]  <<= 0
            s.tag_r[i]         <<= s.alloc.msg
          elif s.ret_xfer & ( s.head_r == i ):
            s.alloc_valid_r[i] <<= 0
            s.resp_valid_r[i]  <<= 0
          elif s.fill_xfer & ( s.fill_idx == i ):
            s.resp_valid_r[i]  <<= 1
            s.resp_r[i]        <<= s.fill.msg

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    slots = ''.join([
      'R' if ( a and r ) else 'a' if a else '.'
      for a, r in zip( s.alloc_valid_r, s.resp_valid_r )
    ])
    return f'{s.alloc}(h{s.head_r}t{s.tail_r}|{slots}){s.retire}'
