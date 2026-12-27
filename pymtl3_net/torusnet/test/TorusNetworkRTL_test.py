"""
==========================================================================
TorusNetworkRTL_test.py
==========================================================================
Tests for single-class TorusNetworkRTL (out-of-band 2D dateline VC
switching, backward-compatible with mk_mesh_pkt and minimal packets
without `.vc_id`, `src_x`, or `src_y`).

Author : Yanghui Ou, Cheng Tan
  Date : July 1, 2019; Dec 27, 2026
"""
import os
import pytest
import hypothesis
from hypothesis import strategies as st

from pymtl3 import *
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL

from pymtl3_net.ocnlib.ifcs.packets import mk_mesh_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL as TestNetSinkRTL
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.torusnet.TorusNetworkFL import torusnet_fl
from pymtl3_net.torusnet.TorusNetworkRTL import TorusNetworkRTL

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

  def construct( s, PktType, ncols, nrows, src_msgs, sink_msgs,
                 chl_lat=0, credit_line=2 ):

    s.nrouters = ncols * nrows
    MeshPos    = mk_mesh_pos( ncols, nrows )

    # Exact full packet equality verifies zero packet mutation
    s.srcs  = [ TestSrcRTL( PktType, src_msgs[i] )
                for i in range( s.nrouters ) ]
    s.dut   = TorusNetworkRTL( PktType, MeshPos, ncols, nrows,
                               chl_lat=chl_lat, credit_line=credit_line )
    s.sinks = [ TestNetSinkRTL( PktType, sink_msgs[i] )
                for i in range( s.nrouters ) ]

    for i in range( s.nrouters ):
      s.srcs[i].send //= s.dut.recv[i]
      s.dut.send[i]  //= s.sinks[i].recv

  def done( s ):
    return (
      all( x.done() for x in s.srcs  ) and
      all( x.done() for x in s.sinks )
    )

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Helpers
#-------------------------------------------------------------------------

def mk_src_pkts( ncols, nrows, lst ):
  src_pkts = [ [] for _ in range( ncols * nrows ) ]
  for pkt in lst:
    src_id = int( pkt.src_x ) + int( pkt.src_y ) * ncols
    src_pkts[src_id].append( pkt )
  return src_pkts

def arrange_minimal_pkts( ncols, nrows, items ):
  # items: list of (src_id, MinimalTorusPkt)
  src_pkts = [ [] for _ in range( ncols * nrows ) ]
  for src_id, pkt in items:
    src_pkts[src_id].append( pkt )
  dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
  return src_pkts, dst_pkts

#-------------------------------------------------------------------------
# Hypothesis strategy
#-------------------------------------------------------------------------

@st.composite
def torus_net_strategy( draw ):
  ncols, nrows = draw( st.sampled_from([
    ( 2, 2 ), ( 2, 3 ), ( 3, 2 ), ( 3, 3 ), ( 4, 2 ), ( 2, 4 ), ( 4, 3 ),
  ]) )
  chl_lat      = draw( st.integers( 0, 2 ) )
  crd_line     = draw( st.integers( 1, 3 ) )
  src_intv     = draw( st.integers( 0, 3 ) )
  snk_intv     = draw( st.integers( 0, 3 ) )
  npkts        = draw( st.integers( 1, 20 ) )
  items        = []
  n            = ncols * nrows
  for k in range( npkts ):
    src_id = draw( st.integers( 0, n - 1 ) )
    dx     = draw( st.integers( 0, ncols - 1 ) )
    dy     = draw( st.integers( 0, nrows - 1 ) )
    pld    = draw( st.integers( 0, 0xffff ) )
    items.append(( src_id, MinimalTorusPkt( dx, dy, k & 0x3f, pld ) ))
  return ncols, nrows, chl_lat, crd_line, src_intv, snk_intv, items

#-------------------------------------------------------------------------
# Test cases
#-------------------------------------------------------------------------

class TorusNetwork_Tests:

  def test_simple( s, cmdline_opts ):
    ncols = 2
    nrows = 2
    Pkt   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=2,
                         payload_nbits=12 )
    src_pkts = mk_src_pkts( ncols, nrows, [
      Pkt( 1, 0, 0, 1, 0, 0, 0x101 ),
      Pkt( 1, 1, 1, 0, 1, 0, 0x202 ),
    ])
    dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
    th       = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts )
    run_sim( th, cmdline_opts )

  def test_simple_2x4( s, cmdline_opts ):
    ncols = 2
    nrows = 4
    Pkt   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=2,
                         payload_nbits=12 )
    src_pkts = mk_src_pkts( ncols, nrows, [
      Pkt( 0, 0, 0, 3, 0, 0, 0x101 ),
      Pkt( 1, 3, 1, 0, 1, 0, 0x202 ),
      Pkt( 1, 2, 1, 1, 2, 0, 0x303 ),
      Pkt( 0, 1, 0, 2, 3, 0, 0x404 ),
    ])
    dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
    th       = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts )
    run_sim( th, cmdline_opts, max_cycles=20 )

  def test_simple_4x2( s, cmdline_opts ):
    ncols = 4
    nrows = 2
    Pkt   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=2,
                         payload_nbits=12 )
    src_pkts = mk_src_pkts( ncols, nrows, [
      Pkt( 0, 0, 0, 1, 0, 0, 0x101 ),
      Pkt( 1, 1, 1, 0, 1, 0, 0x202 ),
      Pkt( 3, 0, 0, 0, 2, 0, 0x303 ),
      Pkt( 0, 1, 3, 1, 3, 0, 0x404 ),
    ])
    dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
    th       = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts )
    run_sim( th, cmdline_opts, max_cycles=20 )

  def test_minimal_pkt_no_vc_all2all_3x3( s, cmdline_opts ):
    ncols, nrows = 3, 3
    items = []
    for sy in range( nrows ):
      for sx in range( ncols ):
        s_id = sy * ncols + sx
        for dy in range( nrows ):
          for dx in range( ncols ):
            pld = ( s_id << 8 ) | ( dy * ncols + dx )
            items.append(( s_id, MinimalTorusPkt( dx, dy, s_id & 0x3f, pld ) ))
    src_pkts, dst_pkts = arrange_minimal_pkts( ncols, nrows, items )
    th = TestHarness( MinimalTorusPkt, ncols, nrows, src_pkts, dst_pkts,
                      chl_lat=1, credit_line=1 )
    th.set_param( 'top.sinks*.construct', interval_delay=2 )
    run_sim( th, cmdline_opts, max_cycles=1500 )

  def test_credit_line4( s, cmdline_opts ):
    ncols = 2
    nrows = 2
    Pkt   = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=2,
                         payload_nbits=12 )
    src_pkts = mk_src_pkts( ncols, nrows, [
      Pkt( 0, 0, 1, 1, 0, 0, 0x101 ),
      Pkt( 1, 0, 0, 1, 1, 0, 0x202 ),
      Pkt( 0, 1, 1, 0, 2, 0, 0x303 ),
      Pkt( 1, 1, 0, 0, 3, 0, 0x404 ),
      Pkt( 0, 0, 1, 1, 4, 0, 0x505 ),
      Pkt( 1, 1, 0, 0, 5, 0, 0x606 ),
    ])
    dst_pkts = torusnet_fl( ncols, nrows, src_pkts )
    th       = TestHarness( Pkt, ncols, nrows, src_pkts, dst_pkts,
                            credit_line=4 )
    th.set_param( 'top.sinks*.construct', initial_delay=10 )
    run_sim( th, cmdline_opts )

  def test_channel_latency_cycles( s, cmdline_opts ):
    # 3x3 torus, (0,0) -> (1,1) traverses 2 hops; each hop adds chl_lat.
    ncols, nrows = 3, 3
    hops         = 2
    src_pkts, dst_pkts = arrange_minimal_pkts( ncols, nrows, [
      ( 0, MinimalTorusPkt( 1, 1, 0, 0xabcd ) ),
    ])

    cycles = {}
    for chl_lat in ( 0, 1, 2 ):
      th = TestHarness( MinimalTorusPkt, ncols, nrows, src_pkts, dst_pkts,
                        chl_lat=chl_lat )
      run_sim( th, cmdline_opts, max_cycles=100 )
      cycles[chl_lat] = th.sim_cycle_count()

    assert cycles[1] - cycles[0] == hops
    assert cycles[2] - cycles[0] == 2 * hops

  def test_deadlock_stress_credit_line1( s, cmdline_opts ):
    # Dense 2D wraparound traffic (every node sends across both Y and X
    # datelines) with credit_line=1 and slow sinks to prove zero deadlock.
    ncols, nrows = 4, 3
    items = []
    for sy in range( nrows ):
      for sx in range( ncols ):
        s_id = sy * ncols + sx
        for k in range( 3 ):
          dx = ( sx + ncols - 1 ) % ncols
          dy = ( sy + nrows - 1 ) % nrows
          items.append((
            s_id, MinimalTorusPkt( dx, dy, k, ( s_id << 8 ) | k )
          ))
          dx2 = ( sx + 1 ) % ncols
          dy2 = ( sy + 1 ) % nrows
          items.append((
            s_id, MinimalTorusPkt( dx2, dy2, k + 8, ( s_id << 8 ) | ( k + 8 ) )
          ))
    src_pkts, dst_pkts = arrange_minimal_pkts( ncols, nrows, items )
    th = TestHarness( MinimalTorusPkt, ncols, nrows, src_pkts, dst_pkts,
                      chl_lat=1, credit_line=1 )
    th.set_param( 'top.sinks*.construct', interval_delay=3 )
    run_sim( th, cmdline_opts, max_cycles=2000 )

  @hypothesis.settings(
    deadline              = None,
    max_examples          = 5 if os.environ.get( 'CI' ) else 25,
    suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
  )
  @hypothesis.given( cfg=torus_net_strategy() )
  def test_hypothesis( s, cfg, cmdline_opts ):
    ncols, nrows, chl_lat, crd_line, src_intv, snk_intv, items = cfg
    src_pkts, dst_pkts = arrange_minimal_pkts( ncols, nrows, items )
    th = TestHarness( MinimalTorusPkt, ncols, nrows, src_pkts, dst_pkts,
                      chl_lat=chl_lat, credit_line=crd_line )
    th.set_param( 'top.srcs*.construct',  interval_delay=src_intv )
    th.set_param( 'top.sinks*.construct', interval_delay=snk_intv )
    run_sim( th, cmdline_opts, max_cycles=1500 )
