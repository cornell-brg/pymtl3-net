"""
==========================================================================
ReorderBufferRTL_test.py
==========================================================================
Directed and Hypothesis property-based tests for ReorderBufferRTL.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
from collections import deque
import os

import hypothesis
from hypothesis import strategies as st
import pytest
from pymtl3 import *
from pymtl3.stdlib.test_utils import config_model_with_cmdline_opts
from pymtl3.stdlib.test_utils.test_helpers import finalize_verilator

from ..ReorderBufferRTL import ReorderBufferRTL

#-------------------------------------------------------------------------
# Helper
#-------------------------------------------------------------------------

def _setup_dut( TagType, RespType, num_entries, cmdline_opts ):
  dut = ReorderBufferRTL( TagType, RespType, num_entries )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()
  return dut

#-------------------------------------------------------------------------
# Sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  for n in ( 1, 2, 3, 4 ):
    dut = ReorderBufferRTL( Bits8, Bits32, n )
    dut.elaborate()
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()
    dut.sim_tick()

#-------------------------------------------------------------------------
# Directed: full ROB reverse-order fill (deadlock-free) + FIFO retirement
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'num_entries', [ 1, 2, 3, 4, 8 ] )
def test_full_reverse_order_fill( num_entries, cmdline_opts ):
  dut = _setup_dut( Bits8, Bits32, num_entries, cmdline_opts )
  try:
    issued = []

    # Issue num_entries requests to fill ROB completely
    for k in range( num_entries ):
      dut.alloc.en   @= 0
      dut.fill.val   @= 0
      dut.retire.rdy @= 0
      dut.sim_eval_combinational()
      assert dut.alloc.rdy == 1
      assert dut.fill.rdy == 1
      assert dut.retire.val == 0
      idx = int( dut.alloc.ret )
      assert idx == k

      tag  = ( 0x10 + k ) & 0xff
      resp = 0xdead0000 + k
      issued.append( ( idx, tag, resp ) )
      dut.alloc.en  @= 1
      dut.alloc.msg @= tag
      dut.sim_tick()

    # ROB is full: alloc.rdy == 0, but fill.rdy MUST stay 1!
    dut.alloc.en   @= 0
    dut.fill.val   @= 0
    dut.retire.rdy @= 0
    dut.sim_eval_combinational()
    assert dut.alloc.rdy == 0
    assert dut.fill.rdy == 1
    assert dut.retire.val == 0

    # Fill responses in STRICT REVERSE order (tail-1 down to head=0).
    # retire.val must remain 0 until slot 0 arrives!
    for pos in range( num_entries - 1, -1, -1 ):
      idx, _, resp = issued[ pos ]
      dut.fill.val   @= 1
      dut.fill_idx   @= idx
      dut.fill.msg   @= resp
      dut.retire.rdy @= 0
      dut.sim_eval_combinational()
      assert dut.fill.rdy == 1
      assert dut.retire.val == 0
      dut.sim_tick()

    # Now all entries are ready; retire strictly in FIFO issue order
    dut.fill.val @= 0
    for idx, tag, resp in issued:
      # Hold backpressure for 1 cycle to verify stall stability
      dut.retire.rdy @= 0
      dut.sim_eval_combinational()
      assert dut.retire.val == 1
      assert int( dut.retire_tag ) == tag
      assert int( dut.retire.msg ) == resp
      dut.sim_tick()

      dut.retire.rdy @= 1
      dut.sim_eval_combinational()
      assert dut.retire.val == 1
      assert int( dut.retire_tag ) == tag
      assert int( dut.retire.msg ) == resp
      dut.sim_tick()

    dut.retire.rdy @= 0
    dut.sim_eval_combinational()
    assert dut.retire.val == 0
    assert dut.alloc.rdy == 1
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# Directed: simultaneous alloc + fill + retire on disjoint slots
#-------------------------------------------------------------------------

def test_simultaneous_alloc_fill_retire( cmdline_opts ):
  dut = _setup_dut( Bits8, Bits32, 3, cmdline_opts )
  try:
    # Cycle 1: alloc slot 0 (tag=0xA1)
    dut.alloc.en   @= 1
    dut.alloc.msg  @= 0xa1
    dut.fill.val   @= 0
    dut.retire.rdy @= 0
    dut.sim_tick()

    # Cycle 2: alloc slot 1 (tag=0xB2) + fill slot 0 (resp=0x1111)
    dut.alloc.en   @= 1
    dut.alloc.msg  @= 0xb2
    dut.fill.val   @= 1
    dut.fill_idx   @= 0
    dut.fill.msg   @= 0x1111
    dut.retire.rdy @= 0
    dut.sim_tick()

    # Cycle 3: ALL THREE AT ONCE!
    #   alloc slot 2 (tag=0xC3) + fill slot 1 (0x2222) + retire slot 0
    dut.alloc.en   @= 1
    dut.alloc.msg  @= 0xc3
    dut.fill.val   @= 1
    dut.fill_idx   @= 1
    dut.fill.msg   @= 0x2222
    dut.retire.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.alloc.rdy == 1
    assert int( dut.alloc.ret ) == 2
    assert dut.retire.val == 1
    assert int( dut.retire_tag ) == 0xa1
    assert int( dut.retire.msg ) == 0x1111
    dut.sim_tick()

    # Cycle 4: retire slot 1 + fill slot 2 (resp=0x3333)
    dut.alloc.en   @= 0
    dut.fill.val   @= 1
    dut.fill_idx   @= 2
    dut.fill.msg   @= 0x3333
    dut.retire.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.retire.val == 1
    assert int( dut.retire_tag ) == 0xb2
    assert int( dut.retire.msg ) == 0x2222
    dut.sim_tick()

    # Cycle 5: retire slot 2 (wrapped cleanly around 3-entry ROB)
    dut.fill.val   @= 0
    dut.retire.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.retire.val == 1
    assert int( dut.retire_tag ) == 0xc3
    assert int( dut.retire.msg ) == 0x3333
    dut.sim_tick()

    dut.retire.rdy @= 0
    dut.sim_eval_combinational()
    assert dut.retire.val == 0
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# Hypothesis property-based random test
#-------------------------------------------------------------------------

@st.composite
def rob_strategy( draw ):
  num_entries = draw( st.integers( 1, 8 ) )
  nsteps      = draw( st.integers( 15, 60 ) )
  ops = [
    ( draw( st.booleans() ),
      draw( st.integers( 0, 255 ) ),
      draw( st.booleans() ),
      draw( st.integers( 0, 15 ) ),
      draw( st.integers( 0, 0xffffffff ) ),
      draw( st.booleans() ) )
    for _ in range( nsteps )
  ]
  return num_entries, ops

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 50,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=rob_strategy() )
def test_hypothesis_rob( cfg, cmdline_opts ):
  num_entries, ops = cfg
  dut = _setup_dut( Bits8, Bits32, num_entries, cmdline_opts )
  try:
    # Golden FIFO of [idx, tag, resp_or_None]
    fifo = deque()
    for want_alloc, tag, want_fill, fill_choice, resp, ret_rdy in ops:
      dut.alloc.en   @= 0
      dut.fill.val   @= 0
      dut.retire.rdy @= 0
      dut.sim_eval_combinational()

      assert dut.fill.rdy == 1
      assert int( dut.alloc.rdy ) == int( len( fifo ) < num_entries )

      head_ready = ( len( fifo ) > 0 ) and ( fifo[0][2] is not None )
      assert int( dut.retire.val ) == int( head_ready )
      if head_ready:
        assert int( dut.retire_tag ) == fifo[0][1]
        assert int( dut.retire.msg ) == fifo[0][2]

      do_alloc  = want_alloc and ( len( fifo ) < num_entries )
      alloc_idx = int( dut.alloc.ret ) if do_alloc else None
      if do_alloc:
        assert all( e[0] != alloc_idx for e in fifo )

      unfilled = [ e for e in fifo if e[2] is None ]
      do_fill  = want_fill and ( len( unfilled ) > 0 )
      fill_ent = unfilled[ fill_choice % len( unfilled ) ] if do_fill else None

      do_retire = head_ready and ret_rdy

      dut.alloc.en   @= int( do_alloc )
      dut.alloc.msg  @= tag
      dut.fill.val   @= int( do_fill )
      dut.fill_idx   @= fill_ent[0] if do_fill else 0
      dut.fill.msg   @= resp
      dut.retire.rdy @= int( ret_rdy )
      dut.sim_tick()

      if do_alloc:
        fifo.append( [ alloc_idx, tag, None ] )
      if do_fill:
        fill_ent[2] = resp
      if do_retire:
        fifo.popleft()
  finally:
    finalize_verilator( dut )
