"""
==========================================================================
RemapTableRTL.py
==========================================================================
Free-list-indexed transaction tag remap table.

Allocates a compact slot index on request issue, stores the original tag
(`EntryType`), and returns the stored tag when deallocated out of order
by slot index. Replaces the legacy `mmxbar/Table.py` with a combinational
free-slot scan over `valid_r` (no stale-pointer feedback loop) and safe
constant-index loops for arbitrary `num_entries >= 1`.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
from pymtl3 import *

#-------------------------------------------------------------------------
# RemapTableRTL
#-------------------------------------------------------------------------

class RemapTableRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, EntryType, num_entries=2 ):
    assert num_entries >= 1, 'num_entries must be >= 1!'

    # Local parameters
    s.EntryType   = EntryType
    s.num_entries = num_entries
    idx_nbits     = 1 if num_entries == 1 else clog2( num_entries )
    IdxType       = mk_bits( idx_nbits )

    # Interface
    s.alloc   = CalleeIfcRTL( en=True, rdy=True,
                              MsgType=EntryType, RetType=IdxType )
    s.dealloc = CalleeIfcRTL( en=True, rdy=True,
                              MsgType=IdxType,   RetType=EntryType )

    # Storage
    s.entry_r   = [ Wire( EntryType ) for _ in range( num_entries ) ]
    s.valid_r   = [ Wire( Bits1     ) for _ in range( num_entries ) ]
    s.alloc_idx = Wire( IdxType )

    # Combinational free-slot scan (depends only on registered valid_r)
    @update
    def up_alloc_scan():
      s.alloc.rdy @= 0
      s.alloc_idx @= 0
      for i in range( num_entries ):
        if ~s.valid_r[i]:
          s.alloc.rdy @= 1
          s.alloc_idx @= i

    s.alloc.ret //= s.alloc_idx

    # Out-of-order dealloc lookup by slot index
    @update
    def up_dealloc_lookup():
      s.dealloc.rdy @= 0
      s.dealloc.ret @= EntryType()
      for i in range( num_entries ):
        if s.dealloc.msg == i:
          s.dealloc.rdy @= s.valid_r[i]
          s.dealloc.ret @= s.entry_r[i]

    # Sequential update (alloc_idx != dealloc.msg whenever alloc.rdy)
    @update_ff
    def up_entries():
      if s.reset:
        for i in range( num_entries ):
          s.valid_r[i] <<= 0
          s.entry_r[i] <<= EntryType()
      else:
        for i in range( num_entries ):
          if s.alloc.en & ( s.alloc_idx == i ):
            s.valid_r[i] <<= 1
            s.entry_r[i] <<= s.alloc.msg
          elif s.dealloc.en & ( s.dealloc.msg == i ):
            s.valid_r[i] <<= 0

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    valid = ''.join([ 'v' if x else '.' for x in s.valid_r ])
    return f'{s.alloc}({valid}){s.dealloc}'
