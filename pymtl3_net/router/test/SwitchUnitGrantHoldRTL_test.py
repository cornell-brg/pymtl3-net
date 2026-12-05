'''
==========================================================================
SwitchUnitGrantHoldRTL_test.py
==========================================================================

Author : Yanghui Ou
  Date : Jan 28, 2020; Dec 5, 2026
'''
from pymtl3 import *
from pymtl3.stdlib.test_utils import config_model_with_cmdline_opts
from pymtl3.stdlib.test_utils.test_helpers import finalize_verilator

from ..SwitchUnitGrantHoldRTL import SwitchUnitGrantHoldRTL

def _setup_dut( Type, num_inports, cmdline_opts, linetrace=True ):
  dut = SwitchUnitGrantHoldRTL( Type, num_inports=num_inports )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, [] )
  dut.apply( DefaultPassGroup( linetrace=linetrace ) )
  dut.sim_reset()
  return dut

def test_sanity_check( cmdline_opts ):
  dut = _setup_dut( Bits16, 5, cmdline_opts )
  try:
    dut.sim_tick()
  finally:
    finalize_verilator( dut )

def test_idle_rdy( cmdline_opts ):
  dut = _setup_dut( Bits16, 5, cmdline_opts )
  try:
    for i in range(5):
      dut.recv[i].val @= 0
      dut.recv[i].msg @= 0x1000 + i
    dut.hold @= 0

    dut.send.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 0
    for i in range(5):
      assert dut.recv[i].rdy == 0, f'Idle recv[{i}].rdy must be 0!'
    dut.sim_tick()

    dut.send.rdy @= 0
    dut.sim_eval_combinational()
    assert dut.send.val == 0
    for i in range(5):
      assert dut.recv[i].rdy == 0
    dut.sim_tick()
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# test_adhoc
#-------------------------------------------------------------------------
# A simple adhoc test. Port0 sends 2 packets, [ face, b00c, 8bad, f00d ]
# and [ c001 ]; while port1 sends one packet [ dead, beef ].

def test_adhoc( cmdline_opts ):
  dut = _setup_dut( Bits16, 5, cmdline_opts )
  try:
    # Cycle 1 - first flit, no competitor
    dut.recv[0].val @= 1
    dut.recv[0].msg @= 0xface
    dut.hold        @= 0b00000
    dut.send.rdy    @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0xface
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 1, 0, 0, 0, 0 ]
    dut.sim_tick()

    # Cycle 2 - second flit, set hold logic, another flit comes in
    dut.recv[0].val @= 1
    dut.recv[0].msg @= 0xb00c
    dut.recv[1].val @= 1
    dut.recv[1].msg @= 0x0001
    dut.hold        @= 0b00001
    dut.send.rdy    @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0xb00c
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 1, 0, 0, 0, 0 ]
    dut.sim_tick()

    # Cycle 3 - third flit from port0
    dut.recv[0].val @= 1
    dut.recv[0].msg @= 0x8bad
    dut.recv[1].val @= 1
    dut.recv[1].msg @= 0xdead
    dut.hold        @= 0b00001
    dut.send.rdy    @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0x8bad
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 1, 0, 0, 0, 0 ]
    dut.sim_tick()

    # Cycle 4 - last flit from port0
    dut.recv[0].val @= 1
    dut.recv[0].msg @= 0xf00d
    dut.recv[1].val @= 1
    dut.recv[1].msg @= 0xdead
    dut.hold        @= 0b00001
    dut.send.rdy    @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0xf00d
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 1, 0, 0, 0, 0 ]
    dut.sim_tick()

    # Cycle 5 - arbitrate header: round-robin grants port1
    dut.recv[0].val @= 1
    dut.recv[0].msg @= 0xc001
    dut.recv[1].val @= 1
    dut.recv[1].msg @= 0xdead
    dut.hold        @= 0b00000
    dut.send.rdy    @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0xdead
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 0, 1, 0, 0, 0 ]
    dut.sim_tick()

    # Cycle 6 - body flit from port1 (held)
    dut.recv[0].val @= 1
    dut.recv[0].msg @= 0xc001
    dut.recv[1].val @= 1
    dut.recv[1].msg @= 0xbeef
    dut.hold        @= 0b00010
    dut.send.rdy    @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0xbeef
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 0, 1, 0, 0, 0 ]
    dut.sim_tick()

    # Cycle 7 - single flit packet from port0
    dut.recv[0].val @= 1
    dut.recv[0].msg @= 0xc001
    dut.recv[1].val @= 0
    dut.recv[1].msg @= 0xbeef
    dut.hold        @= 0b00000
    dut.send.rdy    @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0xc001
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 1, 0, 0, 0, 0 ]
    dut.sim_tick()
  finally:
    finalize_verilator( dut )

def test_backpressure_and_bubbles( cmdline_opts ):
  dut = _setup_dut( Bits16, 5, cmdline_opts )
  try:
    # Cycle 1: port 2 header stalled by send.rdy = 0
    dut.recv[2].val @= 1
    dut.recv[2].msg @= 0x2000
    dut.hold        @= 0b00000
    dut.send.rdy    @= 0
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0x2000
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 0, 0, 0, 0, 0 ]
    dut.sim_tick()

    # Cycle 2: release backpressure -> port 2 header transfers
    dut.send.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0x2000
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 0, 0, 1, 0, 0 ]
    dut.sim_tick()

    # Cycle 3: bubble on port 2 (val=0) with hold[2]=1 and port 0 active
    dut.recv[2].val @= 0
    dut.recv[0].val @= 1
    dut.recv[0].msg @= 0x0001
    dut.hold        @= 0b00100
    dut.send.rdy    @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 0
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 0, 0, 1, 0, 0 ]
    dut.sim_tick()

    # Cycle 4: port 2 body flit arrives, stalled by send.rdy = 0
    dut.recv[2].val @= 1
    dut.recv[2].msg @= 0x2001
    dut.hold        @= 0b00100
    dut.send.rdy    @= 0
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0x2001
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 0, 0, 0, 0, 0 ]
    dut.sim_tick()

    # Cycle 5: release backpressure -> port 2 body flit transfers
    dut.send.rdy @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0x2001
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 0, 0, 1, 0, 0 ]
    dut.sim_tick()

    # Cycle 6: hold cleared, port 2 idle -> port 0 wins
    dut.recv[2].val @= 0
    dut.hold        @= 0b00000
    dut.send.rdy    @= 1
    dut.sim_eval_combinational()
    assert dut.send.val == 1
    assert dut.send.msg == 0x0001
    assert [ int(dut.recv[i].rdy) for i in range(5) ] == [ 1, 0, 0, 0, 0 ]
    dut.sim_tick()
  finally:
    finalize_verilator( dut )
