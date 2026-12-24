"""
==========================================================================
RingRouterRTL_test.py
==========================================================================
Pin-level unit tests for RingRouterRTL out-of-band dateline VC switching
and credit gating.

Author : Yanghui Ou
  Date : Dec 24, 2026
"""
import pytest
from pymtl3 import *
from pymtl3.stdlib.test_utils.test_helpers import (
  config_model_with_cmdline_opts,
  finalize_verilator,
)

from pymtl3_net.ocnlib.ifcs.positions import mk_ring_pos
from pymtl3_net.ringnet.directions import LEFT, RIGHT, SELF
from pymtl3_net.ringnet.RingRouterRTL import RingRouterRTL

#-------------------------------------------------------------------------
# Packet type without .vc_id (32-bit total)
#-------------------------------------------------------------------------

@bitstruct
class NoVcRingPkt32:
  dst     : Bits4
  opaque  : Bits8
  payload : Bits20

#-------------------------------------------------------------------------
# Pin-level dateline VC promotion check (vc=2 and vc=4)
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'num_routers, pos, dst, in_port, vc, in_vc, exp_dir, exp_out_vc',
  [
    # Non-dateline RIGHT keeps even VC
    ( 4, 1, 2, SELF,  2, 0, RIGHT, 0 ),
    # Dateline RIGHT at pos == num_routers - 1 promotes 0 -> 1
    ( 4, 3, 0, SELF,  2, 0, RIGHT, 1 ),
    # Dateline LEFT at pos == 0 promotes 0 -> 1
    ( 4, 0, 3, SELF,  2, 0, LEFT,  1 ),
    # Non-dateline LEFT keeps even VC
    ( 4, 2, 1, SELF,  2, 0, LEFT,  0 ),
    # Post-dateline odd VC stays on odd VC across non-dateline hop
    ( 4, 1, 2, LEFT,  2, 1, RIGHT, 1 ),
    # Ejection to SELF preserves pre-dateline (0) and post-dateline (1)
    ( 4, 0, 0, LEFT,  2, 1, SELF,  1 ),
    ( 4, 3, 3, RIGHT, 2, 0, SELF,  0 ),
    # Multi-class (vc=4): class 0 promotes 0 -> 1, class 1 promotes 2 -> 3
    ( 4, 3, 0, SELF,  4, 0, RIGHT, 1 ),
    ( 4, 3, 0, SELF,  4, 2, RIGHT, 3 ),
    ( 4, 0, 3, SELF,  4, 0, LEFT,  1 ),
    ( 4, 0, 3, SELF,  4, 2, LEFT,  3 ),
    ( 4, 1, 2, SELF,  4, 2, RIGHT, 2 ),
    ( 4, 2, 1, RIGHT, 4, 3, LEFT,  3 ),
    # Non-power-of-2 ring (n=5): dateline at pos=4 RIGHT / pos=0 LEFT
    ( 5, 4, 0, SELF,  4, 2, RIGHT, 3 ),
    ( 5, 0, 4, SELF,  4, 2, LEFT,  3 ),
    ( 5, 3, 4, SELF,  4, 2, RIGHT, 2 ),
  ],
)
def test_dateline_vc_promotion( num_routers, pos, dst, in_port, vc,
                                in_vc, exp_dir, exp_out_vc,
                                cmdline_opts ):
  RingPos = mk_ring_pos( num_routers )
  dut = RingRouterRTL( NoVcRingPkt32, RingPos, num_routers,
                       vc=vc, credit_line=2 )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, duts=[] )
  try:
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()

    pkt = NoVcRingPkt32( dst, 0x5a, 0x12345 )
    dut.pos @= pos
    for p in range( 3 ):
      dut.recv[p].en  @= 0
      dut.recv[p].msg @= NoVcRingPkt32()
      dut.send[p].yum @= 0

    # Cycle 1: enqueue single flit into InputUnitCreditRTL
    dut.recv[ in_port ].en  @= 1 << in_vc
    dut.recv[ in_port ].msg @= pkt
    dut.sim_tick()

    # Cycle 2: flit issues out of exp_dir on exp_out_vc and returns credit
    dut.recv[ in_port ].en @= 0
    dut.sim_eval_combinational()
    assert dut.send[ exp_dir ].en  == ( 1 << exp_out_vc )
    assert dut.send[ exp_dir ].msg == pkt
    assert dut.recv[ in_port ].yum == ( 1 << in_vc )
    for p in range( 3 ):
      if p != exp_dir:
        assert dut.send[p].en == 0
    dut.sim_tick()

    # Cycle 3: idle outputs once drained
    dut.sim_eval_combinational()
    for p in range( 3 ):
      assert dut.send[p].en == 0
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# Credit gating checks promoted target VC on dateline crossing
#-------------------------------------------------------------------------

def test_dateline_credit_gating( cmdline_opts ):
  # At pos == 3 going RIGHT, even VC 0 promotes to VC 1, so credit gating
  # must consume and check VC 1 credits (not VC 0 credits).
  RingPos = mk_ring_pos( 4 )
  dut = RingRouterRTL( NoVcRingPkt32, RingPos, num_routers=4,
                       vc=2, credit_line=1 )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, duts=[] )
  try:
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()

    dut.pos @= 3
    for p in range( 3 ):
      dut.recv[p].en  @= 0
      dut.recv[p].msg @= NoVcRingPkt32()
      dut.send[p].yum @= 0

    # Cycle 1: enqueue pkt0 on VC 0 crossing dateline
    pkt0 = NoVcRingPkt32( 0, 1, 0x11111 )
    dut.recv[SELF].en  @= 0b01
    dut.recv[SELF].msg @= pkt0
    dut.sim_tick()

    # Cycle 2: pkt0 issues on VC 1 (consuming VC 1's only credit) and
    # returns VC 0 credit via yum
    dut.recv[SELF].en @= 0
    dut.sim_eval_combinational()
    assert dut.send[RIGHT].en  == 0b10
    assert dut.send[RIGHT].msg == pkt0
    assert dut.recv[SELF].yum  == 0b01
    dut.sim_tick()

    # Cycle 3: VC 0 buffer is now free; enqueue pkt1 on VC 0
    pkt1 = NoVcRingPkt32( 0, 2, 0x22222 )
    dut.recv[SELF].en  @= 0b01
    dut.recv[SELF].msg @= pkt1
    dut.sim_tick()

    # Cycle 4: VC 1 has 0 credits (while VC 0 still has 1 credit).
    # pkt1 waiting on VC 0 crossing dateline must stall (en == 0).
    dut.recv[SELF].en @= 0
    dut.sim_eval_combinational()
    assert dut.send[RIGHT].en == 0

    # Return 1 credit on VC 1 -> registered on this edge
    dut.send[RIGHT].yum @= 0b10
    dut.sim_tick()

    # Cycle 5: VC 1 has 1 credit again -> buffered pkt1 now issues on VC 1
    dut.send[RIGHT].yum @= 0
    dut.sim_eval_combinational()
    assert dut.send[RIGHT].en  == 0b10
    assert dut.send[RIGHT].msg == pkt1
    assert dut.recv[SELF].yum  == 0b01
    dut.sim_tick()
  finally:
    finalize_verilator( dut )
