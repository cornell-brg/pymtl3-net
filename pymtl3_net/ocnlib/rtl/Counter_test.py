"""
==========================================================================
 Counter_test.py
==========================================================================
Tests for simple counter.

Author : Yanghui Ou
  Date : June 13, 2019; Dec 5, 2026
"""

from pymtl3 import *
from pymtl3.stdlib.test_utils import config_model_with_cmdline_opts
from pymtl3.stdlib.test_utils.test_helpers import finalize_verilator

from .Counter import Counter

def _setup_dut( Type, reset_value, cmdline_opts ):
  dut = Counter( Type, reset_value=reset_value )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  dut.apply( DefaultPassGroup( linetrace=True ) )
  dut.sim_reset()
  return dut

def test_simple( cmdline_opts ):
  dut = _setup_dut( Bits4, 9, cmdline_opts )
  try:
    dut.incr @= 1
    dut.decr @= 0
    dut.load @= 0

    dut.sim_tick()
    assert dut.count == b4(10)
    dut.sim_tick()
    assert dut.count == b4(11)
    dut.sim_tick()
    assert dut.count == b4(12)

    dut.decr @= 1
    dut.sim_tick()
    assert dut.count == b4(12)

    dut.incr @= 0
    dut.sim_tick()
    assert dut.count == b4(11)
    dut.sim_tick()
    assert dut.count == b4(10)
    dut.sim_tick()
    assert dut.count == b4(9)
  finally:
    finalize_verilator( dut )

def test_load( cmdline_opts ):
  dut = _setup_dut( Bits4, 9, cmdline_opts )
  try:
    dut.incr       @= 1
    dut.decr       @= 0
    dut.load       @= 1
    dut.load_value @= 3
    dut.sim_tick()
    assert dut.count == b4(3)
    dut.load @= 0
    dut.sim_tick()
    assert dut.count == b4(4)
    dut.sim_tick()
    assert dut.count == b4(5)

    dut.decr @= 1
    dut.sim_tick()
    assert dut.count == b4(5)

    dut.incr @= 0
    dut.sim_tick()
    assert dut.count == b4(4)
    dut.sim_tick()
    assert dut.count == b4(3)
    dut.sim_tick()
    assert dut.count == b4(2)
  finally:
    finalize_verilator( dut )
