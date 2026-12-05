'''
==========================================================================
GrantHoldArbiter_test.py
==========================================================================

Author : Yanghui Ou
  Date : Jan 22, 2020; Dec 5, 2026
'''
from pymtl3 import *
from pymtl3.stdlib.test_utils import config_model_with_cmdline_opts
from pymtl3.stdlib.test_utils.test_helpers import finalize_verilator

from .GrantHoldArbiter import GrantHoldArbiter

def _setup_arb( nreqs, cmdline_opts ):
  arb = GrantHoldArbiter( nreqs=nreqs )
  arb = config_model_with_cmdline_opts( arb, cmdline_opts, [] )
  arb.apply( DefaultPassGroup() )
  arb.sim_reset()
  return arb

def test_simple( cmdline_opts ):
  arb = _setup_arb( 4, cmdline_opts )
  try:
    arb.reqs @= 0b0011
    arb.hold @= 0
    arb.en   @= 1
    arb.sim_eval_combinational()
    g0 = arb.grants.clone()
    assert g0 in ( b4(0b0001), b4(0b0010) )
    arb.sim_tick()

    arb.sim_eval_combinational()
    g1 = arb.grants.clone()
    assert g1 in ( b4(0b0001), b4(0b0010) )
    assert g1 != g0
    arb.sim_tick()

    # Hold preserves g1 even when reqs drops or changes
    arb.reqs @= 0b1100
    arb.hold @= 1
    arb.en   @= 0
    arb.sim_eval_combinational()
    assert arb.grants == g1
    arb.sim_tick()

    arb.reqs @= 0b0000
    arb.hold @= 1
    arb.sim_eval_combinational()
    assert arb.grants == g1
    arb.sim_tick()
  finally:
    finalize_verilator( arb )

def test_reset_last_r_and_en( cmdline_opts ):
  arb = _setup_arb( 4, cmdline_opts )
  try:
    # Immediately after reset, last_r must be 0 even under
    # --test-verilog=ones
    arb.reqs @= 0b1111
    arb.hold @= 1
    arb.en   @= 0
    arb.sim_eval_combinational()
    assert arb.grants == 0
    arb.sim_tick()

    # With hold=0, en=0: priority does not rotate across cycles
    arb.reqs @= 0b0101
    arb.hold @= 0
    arb.en   @= 0
    arb.sim_eval_combinational()
    g0 = arb.grants.clone()
    assert g0 in ( b4(0b0001), b4(0b0100) )
    arb.sim_tick()

    arb.sim_eval_combinational()
    assert arb.grants == g0
    arb.en @= 1
    arb.sim_tick()

    # After en=1, priority rotates to the other requester
    arb.sim_eval_combinational()
    assert arb.grants != g0
    assert arb.grants in ( b4(0b0001), b4(0b0100) )
    arb.sim_tick()
  finally:
    finalize_verilator( arb )
