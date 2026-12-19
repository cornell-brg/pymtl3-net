#=========================================================================
# TorusNetworkRTL_test.py
#=========================================================================
# Test for TorusNetworkRTL
#
# Author : Yanghui Ou, Cheng Tan
#   Date : July 1, 2019; Dec 18, 2026

import os
import pytest
import hypothesis
from hypothesis import strategies as st

from pymtl3_net.ocnlib.ifcs.packets import mk_mesh_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL as TestNetSinkRTL
from pymtl3 import *
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL
from pymtl3_net.torusnet.TorusNetworkFL import torusnet_fl
from pymtl3_net.torusnet.TorusNetworkRTL import TorusNetworkRTL

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, PktType, ncols, nrows, src_msgs, sink_msgs ):

    s.nrouters = ncols * nrows
    MeshPos = mk_mesh_pos( ncols, nrows )
    cmp_fn = lambda a, b : a.payload == b.payload

    s.srcs  = [ TestSrcRTL   ( PktType, src_msgs[i] )
                for i in range ( s.nrouters ) ]
    s.dut   = TorusNetworkRTL( PktType, MeshPos, ncols, nrows )
    s.sinks = [ TestNetSinkRTL  ( PktType, sink_msgs[i], cmp_fn =cmp_fn )
                for i in range ( s.nrouters ) ]

    # Connections
    for i in range ( s.nrouters ):
      s.srcs[i].send //= s.dut.recv[i]
      s.dut.send[i]  //= s.sinks[i].recv

  def done( s ):
    srcs_done  = True
    sinks_done = True
    for i in range( s.nrouters ):
      if not s.srcs[i].done():
        srcs_done = False
        break
      if not s.sinks[i].done():
        sinks_done = False
        break
    return srcs_done and sinks_done

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# mk_src_pkts
#-------------------------------------------------------------------------

def mk_src_pkts( ncols, nrows, lst ):
  nterminals = nrows * ncols
  src_pkts = [ [] for _ in range( nterminals ) ]
  for pkt in lst:
    src_id = int(pkt.src_x) + int(pkt.src_y) * ncols
    src_pkts[ src_id ].append( pkt )
  return src_pkts

#-------------------------------------------------------------------------
# mk_src_pkts
#-------------------------------------------------------------------------

@st.composite
def torus_pkt_strat( draw, ncols, nrows ):
  src_x = draw( st.integers(0, ncols-1), label="src_x" )
  src_y = draw( st.integers(0, nrows-1), label="src_y" )
  dst_x = draw( st.integers(0, ncols-1), label="dst_x" )
  dst_y = draw( st.integers(0, nrows-1), label="dst_y" )
  payload = draw( st.sampled_from([ 0xdeadface, 0xfaceb00c, 0xdeadbabe ]) )
  Pkt = mk_mesh_pkt( ncols, nrows, vc=2 )
  return Pkt( src_x, src_y, dst_x, dst_y, 0, 0, payload )

#=========================================================================
# Test cases
#=========================================================================

class TorusNetwork_Tests:

  def test_simple( s, cmdline_opts ):
    ncols = 2
    nrows = 2

    Pkt = mk_mesh_pkt( ncols, nrows, vc=2 )

    src_pkts = mk_src_pkts( ncols, nrows, [
      #    src_x  y  dst_x  y   opq vc payload
      Pkt(     1, 0,     0, 1,  0,  0, 0xfaceb00c ),
      Pkt(     1, 1,     1, 0,  0,  0, 0xdeadface ),
    ])
    dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
    th = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts )
    run_sim( th, cmdline_opts )

  def test_simple_2x4( s, cmdline_opts ):
    ncols = 2
    nrows = 4

    Pkt = mk_mesh_pkt( ncols, nrows, vc=2 )

    # Single-hop packets exercising SOUTH/NORTH wraparound and
    # non-wraparound on a rectangular 2x4 torus (1-hop < 10 cycles).

    src_pkts = mk_src_pkts( ncols, nrows, [
      #    src_x  y  dst_x  y   opq vc payload
      Pkt(     0, 0,     0, 3,  0,  0, 0xfaceb00c ),
      Pkt(     1, 3,     1, 0,  0,  0, 0xdeadface ),
      Pkt(     1, 2,     1, 1,  0,  0, 0xdeadbabe ),
      Pkt(     0, 1,     0, 2,  0,  0, 0xcafebabe ),
    ])
    dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
    th       = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts )
    run_sim( th, cmdline_opts, max_cycles=10 )

  def test_simple_4x2( s, cmdline_opts ):
    ncols = 4
    nrows = 2

    Pkt = mk_mesh_pkt( ncols, nrows, vc=2 )

    # Single-hop packets exercising SOUTH/EAST/WEST wraparound and
    # non-wraparound on a rectangular 4x2 torus (1-hop < 10 cycles).

    src_pkts = mk_src_pkts( ncols, nrows, [
      #    src_x  y  dst_x  y   opq vc payload
      Pkt(     0, 0,     0, 1,  0,  0, 0xfaceb00c ),
      Pkt(     1, 1,     1, 0,  0,  0, 0xdeadface ),
      Pkt(     3, 0,     0, 0,  0,  0, 0xdeadbabe ),
      Pkt(     0, 1,     3, 1,  0,  0, 0xcafebabe ),
    ])
    dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
    th       = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts )
    run_sim( th, cmdline_opts, max_cycles=10 )

  def test_credit_line4( s, cmdline_opts ):
    ncols, nrows = 2, 2
    Pkt          = mk_mesh_pkt( ncols, nrows, vc=2 )
    src_pkts     = mk_src_pkts( ncols, nrows, [
      #    src_x  y  dst_x  y   opq vc payload
      Pkt(     0, 0,     1, 1,  0,  0, 0xfaceb00c ),
      Pkt(     1, 0,     0, 1,  1,  0, 0xdeadface ),
      Pkt(     0, 1,     1, 0,  2,  0, 0xdeadbabe ),
      Pkt(     1, 1,     0, 0,  3,  0, 0xcafebabe ),
      Pkt(     0, 0,     1, 1,  4,  0, 0x11111111 ),
      Pkt(     1, 1,     0, 0,  5,  0, 0x22222222 ),
    ])
    dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
    th       = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts )
    th.set_param( 'top.dut.construct', credit_line=4 )
    th.set_param( 'top.sinks*.construct', initial_delay=10 )
    run_sim( th, cmdline_opts )

  def test_channel_latency_cycles( s, cmdline_opts ):
    # 3x3 torus, (0,0) -> (1,1) traverses 2 hops; each hop adds chl_lat.
    ncols, nrows = 3, 3
    hops         = 2
    Pkt          = mk_mesh_pkt( ncols, nrows, vc=2 )
    src_pkts     = mk_src_pkts( ncols, nrows, [
      Pkt( 0, 0, 1, 1, 0, 0, 0xfaceb00c ),
    ])
    dst_pkts     = torusnet_fl( ncols, nrows, src_pkts )

    cycles = {}
    for chl_lat in ( 0, 1, 2 ):
      th = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts )
      th.set_param( 'top.dut.construct', chl_lat=chl_lat )
      run_sim( th, cmdline_opts, max_cycles=100 )
      cycles[ chl_lat ] = th.sim_cycle_count()

    assert cycles[1] - cycles[0] == hops
    assert cycles[2] - cycles[0] == 2 * hops

  def test_simple_3x3( s, cmdline_opts ):
    ncols = 3
    nrows = 3

    Pkt = mk_mesh_pkt( ncols, nrows, vc=2 )

    src_pkts = mk_src_pkts( ncols, nrows, [
      #    src_x  y  dst_x  y   opq vc payload
      Pkt(     1, 0,     0, 2,  0,  0, 0xfaceb00c ),
      #Pkt(     1, 1,     1, 0,  0,  0, 0xdeadface ),
    ])
    dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
    th = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts )
    run_sim( th, cmdline_opts )

  @pytest.mark.skipif('CI' in os.environ, reason='too long on CI')
  def test_simple_5x5( s, cmdline_opts ):
    ncols = 5
    nrows = 5

    Pkt = mk_mesh_pkt( ncols, nrows, vc=2 )

    src_pkts = mk_src_pkts( ncols, nrows, [
      #    src_x  y  dst_x  y   opq vc payload
      Pkt(     1, 0,     0, 4,  0,  0, 0xfaceb00c ),
      #Pkt(     1, 1,     1, 0,  0,  0, 0xdeadface ),
    ])
    dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
    th = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts )
    run_sim( th, cmdline_opts )

  @pytest.mark.skipif('CI' in os.environ, reason='too long on CI')
  def test_simple_8x8( s, cmdline_opts ):
    ncols = 8
    nrows = 8

    Pkt = mk_mesh_pkt( ncols, nrows, vc=2 )

    src_pkts = mk_src_pkts( ncols, nrows, [
      #    src_x  y  dst_x  y   opq vc payload
      Pkt(     1, 0,     0, 7,  0,  0, 0xfaceb00c ),
      #Pkt(     1, 1,     1, 0,  0,  0, 0xdeadface ),
    ])
    dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
    th = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts )
    run_sim( th, cmdline_opts )

  @pytest.mark.skipif('CI' in os.environ, reason='too long on CI')
  # FIXME: figure out a way to work around the health check
  @hypothesis.settings(
    deadline=None,
    max_examples=5,
    suppress_health_check=[ hypothesis.HealthCheck.function_scoped_fixture ],
  )
  # @hypothesis.reproduce_failure('4.24.4', 'AAMDAQEAAAQAAA==') #(1:0)>(0:4)
  @hypothesis.given(
    ncols = st.integers(2, 8),
    nrows = st.integers(2, 8),
    pkts  = st.data(),
  )
  def test_hypothesis( s, ncols, nrows, pkts, cmdline_opts ):
    Pkt = mk_mesh_pkt( ncols, nrows, vc=2 )

    pkts_lst = pkts.draw(
      st.lists( torus_pkt_strat( ncols, nrows ), max_size=4 ),
      label= "pkts"
    )

    src_pkts = mk_src_pkts( ncols, nrows, pkts_lst )
    dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
    th = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts )
    run_sim( th, cmdline_opts, max_cycles=5000 )
