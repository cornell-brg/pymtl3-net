"""
==========================================================================
TorusRouterRTL_test.py
==========================================================================
Tests for TorusRouterRTL covering out-of-band 2D dateline VC promotion,
Y-to-X turn VC reset, continuing-X odd-VC preservation, and multi-class
cross-class credit bypass.

Author : Yanghui Ou, Cheng Tan
  Date : June 28, 2019; Dec 27, 2026
"""
from itertools import product
import pytest

from pymtl3 import *
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL
from pymtl3.stdlib.test_utils.test_helpers import (
  config_model_with_cmdline_opts,
  finalize_verilator,
)

from pymtl3_net.ocnlib.ifcs.CreditIfc import (
  CreditRecvRTL2SendRTL,
  RecvRTL2CreditSendRTL,
)
from pymtl3_net.ocnlib.ifcs.packets import mk_mesh_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL as TestNetSinkRTL
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.torusnet.directions import EAST, NORTH, SELF, SOUTH, WEST
from pymtl3_net.torusnet.TorusRouterFL import TorusRouterFL
from pymtl3_net.torusnet.TorusRouterRTL import TorusRouterRTL

#-------------------------------------------------------------------------
# Minimal packet type (no .vc_id, src_x, or src_y fields!)
#-------------------------------------------------------------------------

@bitstruct
class TorusPkt:
  dst_x   : Bits3
  dst_y   : Bits3
  opaque  : Bits6
  payload : Bits16

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s,
    PktType   = None,
    src_msgs  = [],
    sink_msgs = [],
    ncols     = 2,
    nrows     = 2,
    pos_x     = 0,
    pos_y     = 0,
  ):
    MeshPos = mk_mesh_pos( ncols, nrows )

    s.srcs  = [ TestSrcRTL( PktType, src_msgs[i] )
                for i in range( 5 ) ]
    s.dut   = TorusRouterRTL( PktType, MeshPos, ncols=ncols, nrows=nrows )
    s.sinks = [ TestNetSinkRTL( PktType, sink_msgs[i] )
                for i in range( 5 ) ]

    s.src_adapters  = [ RecvRTL2CreditSendRTL( PktType, vc=2, credit_line=2 )
                        for _ in range( 5 ) ]
    s.sink_adapters = [ CreditRecvRTL2SendRTL( PktType, vc=2, credit_line=2 )
                        for _ in range( 5 ) ]

    for i in range( 5 ):
      s.src_adapters[i].send        //= s.dut.recv[i]
      s.dut.send[i]                 //= s.sink_adapters[i].recv
      s.sink_adapters[i].send       //= s.sinks[i].recv
      s.srcs[i].send                //= s.src_adapters[i].recv[0]
      s.src_adapters[i].recv[1].val //= 0
      s.src_adapters[i].recv[1].msg //= PktType()

    s.dut.pos //= MeshPos( pos_x, pos_y )

  def done( s ):
    return (
      all( x.done() for x in s.srcs  ) and
      all( x.done() for x in s.sinks )
    )

  def line_trace( s ):
    return f'{s.dut.line_trace()}'

#-------------------------------------------------------------------------
# mk_srcsink_pkts
#-------------------------------------------------------------------------

def mk_srcsink_pkts( pos_x, pos_y, ncols, nrows, lst ):
  router    = TorusRouterFL( pos_x, pos_y, ncols, nrows, dimension='y' )
  src_pkts  = router.arrange_src_pkts( lst )
  sink_pkts = router.route( src_pkts )
  return src_pkts, sink_pkts

#-------------------------------------------------------------------------
# Helper: single-packet VC transition probe
#-------------------------------------------------------------------------

def probe_vc_transition( ncols, nrows, pos_x, pos_y, vc,
                         in_port, in_vc, pkt, exp_out_port, exp_out_vc,
                         cmdline_opts ):
  MeshPos = mk_mesh_pos( ncols, nrows )
  dut     = TorusRouterRTL( TorusPkt, MeshPos, ncols=ncols, nrows=nrows,
                            vc=vc, credit_line=2 )
  dut     = config_model_with_cmdline_opts( dut, cmdline_opts, duts=[] )
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()

  try:
    dut.pos @= MeshPos( pos_x, pos_y )
    for i in range( 5 ):
      dut.recv[i].en  @= 0
      dut.recv[i].msg @= TorusPkt()
      dut.send[i].yum @= 0

    # Inject on (in_port, in_vc) for 1 cycle
    dut.recv[in_port].en  @= ( 1 << in_vc )
    dut.recv[in_port].msg @= pkt
    dut.sim_tick()

    dut.recv[in_port].en @= 0

    got_port = None
    got_vc   = None
    got_msg  = None
    for _ in range( 6 ):
      dut.sim_eval_combinational()
      for j in range( 5 ):
        en_val = int( dut.send[j].en )
        if en_val != 0:
          assert got_port is None, 'Unexpected duplicate send!'
          got_port = j
          got_vc   = en_val.bit_length() - 1
          assert en_val == ( 1 << got_vc ), 'send.en must be one-hot!'
          got_msg  = dut.send[j].msg.clone()
      if got_port is not None:
        break
      dut.sim_tick()

    assert got_port == exp_out_port
    assert got_vc   == exp_out_vc
    assert got_msg  == pkt
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# Test cases
#-------------------------------------------------------------------------

class TorusRouterRTL_Tests:

  @pytest.mark.parametrize(
    'pos_x, pos_y',
    product( [ 0, 1, 2, 3 ], [ 0, 1, 2, 3 ] ),
  )
  def test_simple_4x4( s, pos_x, pos_y, cmdline_opts ):
    ncols, nrows = 4, 4
    Pkt = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=2, payload_nbits=12 )

    src_pkts, sink_pkts = mk_srcsink_pkts( pos_x, pos_y, ncols, nrows, [
      Pkt( 0, 0, 1, 1, 0, 0, 0x101 ),
      Pkt( 0, 0, 0, 0, 1, 0, 0x202 ),
      Pkt( 1, 0, 1, 0, 2, 0, 0x303 ),
      Pkt( 0, 2, 3, 3, 3, 0, 0x404 ),
    ])

    th = TestHarness( Pkt, src_pkts, sink_pkts, ncols, nrows, pos_x, pos_y )
    run_sim( th, cmdline_opts )

  @pytest.mark.parametrize(
    'pos_x, pos_y, in_port, in_vc, dst_x, dst_y, exp_port, exp_vc',
    [
      # Non-dateline NORTH/SOUTH/WEST/EAST preserve even VC 0
      ( 1, 1, SELF,  0, 1, 2, NORTH, 0 ),
      ( 1, 2, SELF,  0, 1, 1, SOUTH, 0 ),
      ( 1, 1, SELF,  0, 0, 1, WEST,  0 ),
      ( 1, 1, SELF,  0, 2, 1, EAST,  0 ),
      # Dateline crossings on all 4 borders promote VC 0 -> VC 1
      ( 1, 3, SOUTH, 0, 1, 0, NORTH, 1 ),
      ( 1, 0, NORTH, 0, 1, 3, SOUTH, 1 ),
      ( 0, 1, EAST,  0, 3, 1, WEST,  1 ),
      ( 3, 1, WEST,  0, 0, 1, EAST,  1 ),
      # Continuing X after X-dateline keeps odd VC 1 (no src_x needed!)
      ( 0, 2, WEST,  1, 1, 2, EAST,  1 ),
      ( 3, 2, EAST,  1, 2, 2, WEST,  1 ),
      # Y-to-X turn on non-dateline X hop resets odd VC 1 -> even VC 0!
      ( 2, 2, SOUTH, 1, 3, 2, EAST,  0 ),
      ( 2, 2, NORTH, 1, 1, 2, WEST,  0 ),
      # Y-to-X turn ON X-dateline immediately promotes to odd VC 1!
      ( 3, 2, SOUTH, 0, 0, 2, EAST,  1 ),
      ( 3, 2, NORTH, 1, 0, 2, EAST,  1 ),
      ( 0, 2, SOUTH, 0, 3, 2, WEST,  1 ),
      ( 0, 2, NORTH, 1, 3, 2, WEST,  1 ),
      # Ejection (SELF) preserves arriving VC (0 or 1)
      ( 2, 2, WEST,  0, 2, 2, SELF,  0 ),
      ( 2, 2, WEST,  1, 2, 2, SELF,  1 ),
    ],
  )
  def test_outofband_vc_transitions_2vc( s, pos_x, pos_y, in_port, in_vc,
                                         dst_x, dst_y, exp_port, exp_vc,
                                         cmdline_opts ):
    pkt = TorusPkt( dst_x, dst_y, 0x7, 0x1234 )
    probe_vc_transition(
      4, 4, pos_x, pos_y, 2,
      in_port, in_vc, pkt, exp_port, exp_vc, cmdline_opts,
    )

  @pytest.mark.parametrize(
    'pos_x, pos_y, in_port, in_vc, dst_x, dst_y, exp_port, exp_vc',
    [
      # Class 1 (VCs {2, 3}): dateline promotes 2 -> 3, Y->X resets 3 -> 2
      ( 3, 1, WEST,  2, 0, 1, EAST,  3 ),
      ( 1, 3, SOUTH, 2, 1, 0, NORTH, 3 ),
      ( 2, 2, SOUTH, 3, 3, 2, EAST,  2 ),
      ( 0, 2, NORTH, 3, 3, 2, WEST,  3 ),
      ( 0, 2, WEST,  3, 1, 2, EAST,  3 ),
      # Class 0 (VCs {0, 1}) stays isolated from Class 1
      ( 3, 1, WEST,  0, 0, 1, EAST,  1 ),
      ( 2, 2, NORTH, 1, 1, 2, WEST,  0 ),
    ],
  )
  def test_outofband_vc_transitions_4vc( s, pos_x, pos_y, in_port, in_vc,
                                         dst_x, dst_y, exp_port, exp_vc,
                                         cmdline_opts ):
    pkt = TorusPkt( dst_x, dst_y, 0x9, 0x5678 )
    probe_vc_transition(
      4, 4, pos_x, pos_y, 4,
      in_port, in_vc, pkt, exp_port, exp_vc, cmdline_opts,
    )

  def test_cross_class_credit_bypass( s, cmdline_opts ):
    # Verify Class 1 (VC 2 -> 3 across EAST dateline) makes forward
    # progress when Class 0's output credits (VC 1) are exhausted.
    ncols, nrows = 4, 4
    MeshPos = mk_mesh_pos( ncols, nrows )
    dut     = TorusRouterRTL( TorusPkt, MeshPos, ncols=ncols, nrows=nrows,
                              vc=4, credit_line=1 )
    dut     = config_model_with_cmdline_opts( dut, cmdline_opts, duts=[] )
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()

    try:
      dut.pos @= MeshPos( 3, 1 )
      for i in range( 5 ):
        dut.recv[i].en  @= 0
        dut.recv[i].msg @= TorusPkt()
        dut.send[i].yum @= 0

      p0_a = TorusPkt( 0, 1, 0x1, 0xaaaa )
      p0_b = TorusPkt( 0, 1, 0x2, 0xbbbb )
      p1   = TorusPkt( 0, 1, 0x3, 0xcccc )

      # Send p0_a on Class 0 (VC 0) -> consumes sole EAST VC 1 credit
      dut.recv[WEST].en  @= 0b0001
      dut.recv[WEST].msg @= p0_a
      dut.sim_tick()
      dut.recv[WEST].en  @= 0
      dut.sim_eval_combinational()
      assert int( dut.send[EAST].en ) == 0b0010
      assert dut.send[EAST].msg       == p0_a
      dut.sim_tick()

      # Now EAST VC 1 has 0 credits. Inject p0_b (Class 0, stalled) and
      # p1 (Class 1, VC 2 -> EAST VC 3 has 1 credit -> MUST bypass!).
      dut.recv[WEST].en  @= 0b0001
      dut.recv[WEST].msg @= p0_b
      dut.recv[SELF].en  @= 0b0100
      dut.recv[SELF].msg @= p1
      dut.sim_tick()
      dut.recv[WEST].en  @= 0
      dut.recv[SELF].en  @= 0

      dut.sim_eval_combinational()
      assert int( dut.send[EAST].en ) == 0b1000
      assert dut.send[EAST].msg       == p1
      dut.sim_tick()

      # Return 1 credit on EAST VC 1 -> stalled p0_b now drains cleanly!
      dut.send[EAST].yum @= 0b0010
      dut.sim_tick()
      dut.send[EAST].yum @= 0
      dut.sim_eval_combinational()
      assert int( dut.send[EAST].en ) == 0b0010
      assert dut.send[EAST].msg       == p0_b
      dut.sim_tick()
    finally:
      finalize_verilator( dut )
