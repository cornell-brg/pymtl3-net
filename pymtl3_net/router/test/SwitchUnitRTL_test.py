"""
=========================================================================
SwitchUnitRTL_test.py
=========================================================================
Test for SwitchUnitRTL.

 Author : Yanghui Ou, Cheng Tan
   Date : June 22, 2019; Dec 5, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.test_utils import config_model_with_cmdline_opts
from pymtl3.stdlib.test_utils.test_helpers import finalize_verilator

from pymtl3_net.router.SwitchUnitRTL import SwitchUnitRTL

def _setup_dut( Type, num_inports, cmdline_opts ):
  dut = SwitchUnitRTL( Type, num_inports=num_inports )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  dut.apply( DefaultPassGroup( linetrace=True ) )
  dut.sim_reset()
  return dut

#-------------------------------------------------------------------------
# Test cases
#-------------------------------------------------------------------------

def test_idle_and_backpressure( cmdline_opts ):
  dut = _setup_dut( Bits32, 5, cmdline_opts )
  try:
    for i in range(5):
      dut.recv[i].val @= 0
      dut.recv[i].msg @= 0x1000 + i

    # Idle with send.rdy == 1: no recv port may assert rdy
    dut.send.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 0
    assert dut.grants == 0
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 0, 0, 0, 0, 0 ]
    dut.sim_tick()

    # Active requests with send.rdy == 0: send.val == 1, all recv.rdy == 0
    dut.recv[1].val @= 1
    dut.recv[1].msg @= 0xdeadbeef
    dut.recv[3].val @= 1
    dut.recv[3].msg @= 0xfaceb00c
    dut.send.rdy    @= 0
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert int( dut.grants ) in ( 1 << 1, 1 << 3 )
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 0, 0, 0, 0, 0 ]
    dut.sim_tick()
  finally:
    finalize_verilator( dut )

def test_switch_unit_simple( cmdline_opts ):
  dut = _setup_dut( Bits32, 5, cmdline_opts )
  try:
    port_msgs = {
      0: b32( 0xfaceb00c ),
      1: b32( 0xdeadface ),
      4: b32( 0xbaadbeef ),
    }
    for idx, msg in port_msgs.items():
      dut.recv[idx].val @= 1
      dut.recv[idx].msg @= msg

    dut.send.rdy @= 0
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 0, 0, 0, 0, 0 ]
    dut.sim_tick()

    seen = set()
    for _ in range( 3 ):
      dut.send.rdy @= 1
      dut.sim_eval_combinational()

      assert dut.send.val == 1
      rdys = [ int(dut.recv[j].rdy) for j in range(5) ]
      assert sum( rdys ) == 1
      winner = rdys.index( 1 )
      assert dut.grants == ( 1 << winner )
      assert winner in port_msgs
      assert dut.send.msg == port_msgs[ winner ]
      seen.add( winner )
      dut.sim_tick()

    assert seen == { 0, 1, 4 }
  finally:
    finalize_verilator( dut )
