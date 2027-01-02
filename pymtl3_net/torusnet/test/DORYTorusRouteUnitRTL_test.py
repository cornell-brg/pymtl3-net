"""
==========================================================================
DORYTorusRouteUnitRTL_test.py
==========================================================================
Tests for DORYTorusRouteUnitRTL (pure shortest-path DOR-Y routing without
`.vc_id`, `src_x`, or `src_y` coupling).

Author : Yanghui Ou
  Date : June 28, 2019; Dec 27, 2026
"""
from itertools import product
import os
import pytest
import hypothesis
from hypothesis import strategies as st

from pymtl3 import *
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL
from pymtl3.stdlib.test_utils.test_helpers import (
  config_model_with_cmdline_opts,
  finalize_verilator,
)

from pymtl3_net.ocnlib.ifcs.packets import mk_mesh_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL as TestNetSinkRTL
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.torusnet.directions import EAST, NORTH, SELF, SOUTH, WEST
from pymtl3_net.torusnet.DORYTorusRouteUnitRTL import DORYTorusRouteUnitRTL
from pymtl3_net.torusnet.RouteUnitDorFL import RouteUnitDorFL

#-------------------------------------------------------------------------
# Minimal packet type (no .vc_id, src_x, or src_y fields!)
#-------------------------------------------------------------------------

@bitstruct
class MinimalTorusPkt:
  dst_x   : Bits3
  dst_y   : Bits3
  opaque  : Bits6
  payload : Bits16

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, PktType, src_msgs, sink_msgs,
                 ncols=2, nrows=2, pos_x=0, pos_y=0 ):

    outports = 5
    MeshPos  = mk_mesh_pos( ncols, nrows )

    # Exact full packet equality verifies zero packet mutation
    s.src   = TestSrcRTL( PktType, src_msgs )
    s.dut   = DORYTorusRouteUnitRTL( PktType, MeshPos,
                                     ncols=ncols, nrows=nrows )
    s.sinks = [ TestNetSinkRTL( PktType, sink_msgs[i] )
                for i in range( outports ) ]

    s.src.send //= s.dut.recv
    for i in range( outports ):
      s.dut.send[i] //= s.sinks[i].recv

    s.dut.pos //= MeshPos( pos_x, pos_y )

  def done( s ):
    return s.src.done() and all( x.done() for x in s.sinks )

  def line_trace( s ):
    return f'{s.dut.line_trace()}'

#-------------------------------------------------------------------------
# Helper
#-------------------------------------------------------------------------

def mk_dst_pkts( pos_x, pos_y, ncols, nrows, src_pkts ):
  route_unit = RouteUnitDorFL( pos_x, pos_y, ncols, nrows, dimension='y' )
  return route_unit.route( src_pkts )

#-------------------------------------------------------------------------
# Directed tests
#-------------------------------------------------------------------------

class RouteUnitDorRTL_Tests:

  @pytest.mark.parametrize(
    'pos_x, pos_y',
    product( [ 0, 1, 2, 3 ], [ 0, 1, 2, 3 ] ),
  )
  def test_simple_4x4( s, pos_x, pos_y, cmdline_opts ):
    ncols, nrows = 4, 4
    Pkt = mk_mesh_pkt(
      ncols, nrows, opaque_nbits=4, vc=2, payload_nbits=12
    )

    src_pkts = [
      Pkt( 0, 0, 1, 1, 0, 0, 0x101 ),
      Pkt( 0, 0, 0, 0, 1, 1, 0x202 ),
      Pkt( 0, 0, 1, 0, 2, 0, 0x303 ),
      Pkt( 0, 0, 3, 3, 3, 1, 0x404 ),
    ]
    dst_pkts = mk_dst_pkts( pos_x, pos_y, ncols, nrows, src_pkts )
    th       = TestHarness( Pkt, src_pkts, dst_pkts, ncols, nrows,
                            pos_x, pos_y )
    run_sim( th, cmdline_opts )

  @pytest.mark.parametrize(
    'ncols, nrows, pos_x, pos_y',
    [
      ( 2, 4, 0, 0 ),
      ( 2, 4, 1, 3 ),
      ( 4, 2, 3, 0 ),
      ( 4, 2, 0, 1 ),
      ( 3, 5, 1, 2 ),
      ( 5, 3, 4, 2 ),
    ],
  )
  def test_minimal_pkt_no_vc_no_src( s, ncols, nrows, pos_x, pos_y,
                                     cmdline_opts ):
    src_pkts = [
      MinimalTorusPkt( dx, dy, ( dx * nrows + dy ) & 0x3f,
                       ( dx << 8 ) | dy )
      for dx in range( ncols )
      for dy in range( nrows )
    ]
    dst_pkts = mk_dst_pkts( pos_x, pos_y, ncols, nrows, src_pkts )
    th = TestHarness( MinimalTorusPkt, src_pkts, dst_pkts,
                      ncols, nrows, pos_x, pos_y )
    run_sim( th, cmdline_opts )

  def test_standalone_recv_rdy( s, cmdline_opts ):
    ncols, nrows = 4, 4
    MeshPos = mk_mesh_pos( ncols, nrows )
    dut     = DORYTorusRouteUnitRTL( MinimalTorusPkt, MeshPos,
                                     ncols=ncols, nrows=nrows )
    dut     = config_model_with_cmdline_opts( dut, cmdline_opts, duts=[] )
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()

    try:
      # pos=(0,0), dst=(0,3) -> shortest Y is SOUTH (1 hop wraparound)
      pkt = MinimalTorusPkt( 0, 3, 0x5, 0xabcd )
      dut.pos      @= MeshPos( 0, 0 )
      dut.recv.val @= 1
      dut.recv.msg @= pkt
      for j in range( 5 ):
        dut.send[j].rdy @= 0 if j == SOUTH else 1
      dut.sim_eval_combinational()

      assert dut.send[SOUTH].val == 1
      assert dut.recv.rdy        == 0
      assert dut.send[SOUTH].msg == pkt

      dut.send[SOUTH].rdy @= 1
      dut.sim_eval_combinational()
      assert dut.recv.rdy == 1
      dut.sim_tick()
    finally:
      finalize_verilator( dut )

  @hypothesis.settings(
    deadline              = None,
    max_examples          = 5 if os.environ.get( 'CI' ) else 25,
    suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
  )
  @hypothesis.given(
    ncols = st.integers( 2, 6 ),
    nrows = st.integers( 2, 6 ),
    data  = st.data(),
  )
  def test_hypothesis_dor_y( s, ncols, nrows, data, cmdline_opts ):
    pos_x    = data.draw( st.integers( 0, ncols - 1 ) )
    pos_y    = data.draw( st.integers( 0, nrows - 1 ) )
    npkts    = data.draw( st.integers( 1, 12 ) )
    src_pkts = []
    for k in range( npkts ):
      dx  = data.draw( st.integers( 0, ncols - 1 ) )
      dy  = data.draw( st.integers( 0, nrows - 1 ) )
      pld = data.draw( st.integers( 0, 0xffff ) )
      src_pkts.append( MinimalTorusPkt( dx, dy, k & 0x3f, pld ) )

    dst_pkts = mk_dst_pkts( pos_x, pos_y, ncols, nrows, src_pkts )
    th = TestHarness( MinimalTorusPkt, src_pkts, dst_pkts,
                      ncols, nrows, pos_x, pos_y )
    run_sim( th, cmdline_opts, max_cycles=200 )
