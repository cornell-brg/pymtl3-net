"""
==========================================================================
RemapTableRTL_test.py
==========================================================================
Directed and Hypothesis property-based tests for RemapTableRTL.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
import os

import hypothesis
from hypothesis import strategies as st
import pytest
from pymtl3 import *
from pymtl3.stdlib.test_utils import config_model_with_cmdline_opts
from pymtl3.stdlib.test_utils.test_helpers import finalize_verilator

from ..RemapTableRTL import RemapTableRTL

#-------------------------------------------------------------------------
# Helper
#-------------------------------------------------------------------------

def _setup_dut( EntryType, num_entries, cmdline_opts ):
  dut = RemapTableRTL( EntryType, num_entries )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()
  return dut

#-------------------------------------------------------------------------
# Sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  for n in ( 1, 2, 3, 4 ):
    dut = RemapTableRTL( Bits8, n )
    dut.elaborate()
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()
    dut.sim_tick()

#-------------------------------------------------------------------------
# Directed: fill to full, out-of-order dealloc, simultaneous alloc+dealloc
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'num_entries', [ 1, 2, 3, 4, 8 ] )
def test_directed_ooo_and_simultaneous( num_entries, cmdline_opts ):
  dut = _setup_dut( Bits8, num_entries, cmdline_opts )
  try:
    active = {}

    # Fill table completely
    for k in range( num_entries ):
      dut.alloc.en    @= 0
      dut.dealloc.en  @= 0
      dut.dealloc.msg @= 0
      dut.sim_eval_combinational()
      assert dut.alloc.rdy == 1
      idx = int( dut.alloc.ret )
      assert 0 <= idx < num_entries
      assert idx not in active

      tag           = ( 0xa0 + k ) & 0xff
      active[ idx ] = tag
      dut.alloc.en  @= 1
      dut.alloc.msg @= tag
      dut.sim_tick()

    # Table is now full: alloc.rdy must be 0
    dut.alloc.en   @= 0
    dut.dealloc.en @= 0
    dut.sim_eval_combinational()
    assert dut.alloc.rdy == 0

    # Verify every occupied slot reports dealloc.rdy == 1 and exact tag
    for idx, tag in active.items():
      dut.dealloc.msg @= idx
      dut.sim_eval_combinational()
      assert dut.dealloc.rdy == 1
      assert int( dut.dealloc.ret ) == tag

    # Deallocate one slot (middle/first) to free space
    victim = list( active.keys() )[ num_entries // 2 ]
    dut.dealloc.en  @= 1
    dut.dealloc.msg @= victim
    dut.sim_eval_combinational()
    assert int( dut.dealloc.ret ) == active.pop( victim )
    dut.sim_tick()

    # Simultaneous alloc + dealloc when at least one slot is free
    if active:
      victim2 = list( active.keys() )[ 0 ]
      dut.alloc.en    @= 0
      dut.dealloc.en  @= 0
      dut.dealloc.msg @= victim2
      dut.sim_eval_combinational()
      assert dut.alloc.rdy == 1
      new_idx = int( dut.alloc.ret )
      assert new_idx != victim2
      assert new_idx not in active
      assert dut.dealloc.rdy == 1
      assert int( dut.dealloc.ret ) == active.pop( victim2 )

      active[ new_idx ] = 0x55
      dut.alloc.en      @= 1
      dut.alloc.msg     @= 0x55
      dut.dealloc.en    @= 1
      dut.dealloc.msg   @= victim2
      dut.sim_tick()

    # Drain all remaining slots in reverse order
    for idx in reversed( list( active.keys() ) ):
      dut.alloc.en    @= 0
      dut.dealloc.en  @= 1
      dut.dealloc.msg @= idx
      dut.sim_eval_combinational()
      assert dut.dealloc.rdy == 1
      assert int( dut.dealloc.ret ) == active.pop( idx )
      dut.sim_tick()

    # Table is empty: all indices report dealloc.rdy == 0, alloc.rdy == 1
    dut.alloc.en   @= 0
    dut.dealloc.en @= 0
    for i in range( num_entries ):
      dut.dealloc.msg @= i
      dut.sim_eval_combinational()
      assert dut.alloc.rdy == 1
      assert dut.dealloc.rdy == 0
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# BitStruct entry support
#-------------------------------------------------------------------------

@bitstruct
class TagStruct16:
  epoch : Bits4
  tid   : Bits12

def test_bitstruct_entry( cmdline_opts ):
  dut = _setup_dut( TagStruct16, 4, cmdline_opts )
  try:
    entries = [ TagStruct16( i, 0x100 + i ) for i in range( 4 ) ]
    slots   = {}
    for e in entries:
      dut.alloc.en   @= 1
      dut.alloc.msg  @= e
      dut.dealloc.en @= 0
      dut.sim_eval_combinational()
      assert dut.alloc.rdy == 1
      slots[ int( dut.alloc.ret ) ] = e
      dut.sim_tick()

    for idx in reversed( list( slots.keys() ) ):
      dut.alloc.en    @= 0
      dut.dealloc.en  @= 1
      dut.dealloc.msg @= idx
      dut.sim_eval_combinational()
      assert dut.dealloc.rdy == 1
      assert dut.dealloc.ret == slots[ idx ]
      dut.sim_tick()
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# Hypothesis property-based random test
#-------------------------------------------------------------------------

@st.composite
def remap_strategy( draw ):
  num_entries = draw( st.integers( 1, 8 ) )
  nsteps      = draw( st.integers( 10, 50 ) )
  # Each step: (want_alloc, tag, want_dealloc, dealloc_choice)
  ops = [
    ( draw( st.booleans() ),
      draw( st.integers( 0, 255 ) ),
      draw( st.booleans() ),
      draw( st.integers( 0, 15 ) ) )
    for _ in range( nsteps )
  ]
  return num_entries, ops

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 50,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=remap_strategy() )
def test_hypothesis_remap_table( cfg, cmdline_opts ):
  num_entries, ops = cfg
  dut = _setup_dut( Bits8, num_entries, cmdline_opts )
  try:
    ref = {}
    for want_alloc, tag, want_dealloc, choice in ops:
      dut.alloc.en   @= 0
      dut.dealloc.en @= 0
      dut.sim_eval_combinational()

      expected_alloc_rdy = int( len( ref ) < num_entries )
      assert int( dut.alloc.rdy ) == expected_alloc_rdy

      do_alloc   = want_alloc and ( len( ref ) < num_entries )
      do_dealloc = want_dealloc and ( len( ref ) > 0 )

      alloc_idx = None
      if do_alloc:
        alloc_idx = int( dut.alloc.ret )
        assert 0 <= alloc_idx < num_entries
        assert alloc_idx not in ref

      dealloc_idx = None
      if do_dealloc:
        keys        = sorted( ref.keys() )
        dealloc_idx = keys[ choice % len( keys ) ]
        dut.dealloc.msg @= dealloc_idx
        dut.sim_eval_combinational()
        assert dut.dealloc.rdy == 1
        assert int( dut.dealloc.ret ) == ref[ dealloc_idx ]

      dut.alloc.en    @= int( do_alloc )
      dut.alloc.msg   @= tag
      dut.dealloc.en  @= int( do_dealloc )
      dut.dealloc.msg @= dealloc_idx if do_dealloc else 0
      dut.sim_tick()

      if do_alloc:
        ref[ alloc_idx ] = tag
      if do_dealloc:
        del ref[ dealloc_idx ]
  finally:
    finalize_verilator( dut )
