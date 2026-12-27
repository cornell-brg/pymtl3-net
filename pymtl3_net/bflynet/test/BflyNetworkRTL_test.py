"""
==========================================================================
BflyNetworkRTL_test.py
==========================================================================
Tests for k-ary n-fly butterfly network (`BflyNetworkRTL`).

Author : Cheng Tan, Yanghui Ou
  Date : April 8, 2019; Dec 26, 2026
"""
import os
import pytest
import hypothesis
from hypothesis import strategies as st

from pymtl3 import *
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSrcRTL
from pymtl3.stdlib.test_utils import mk_test_case_table
from pymtl3.stdlib.test_utils.test_helpers import (
  config_model_with_cmdline_opts,
  finalize_verilator,
)

from pymtl3_net.bflynet.BflyNetworkRTL import BflyNetworkRTL
from pymtl3_net.ocnlib.ifcs.packets import encode_bfly_dst, mk_bfly_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_bfly_pos
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL as TestNetSinkRTL
from pymtl3_net.ocnlib.utils import run_sim

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, MsgType, k_ary, n_fly, src_msgs, sink_msgs,
                 src_initial=0, src_interval=0,
                 sink_initial=0, sink_interval=0, chl_lat=0 ):

    BflyPos = mk_bfly_pos( k_ary, n_fly )
    s.dut   = BflyNetworkRTL( MsgType, BflyPos, k_ary, n_fly,
                              chl_lat=chl_lat )

    # Default TestNetSinkRTL full equality checks src, dst, opaque, data
    s.srcs  = [ TestSrcRTL( MsgType, src_msgs[i], src_initial, src_interval )
                for i in range( s.dut.num_terminals ) ]
    s.sinks = [ TestNetSinkRTL( MsgType, sink_msgs[i], sink_initial,
                                sink_interval )
                for i in range( s.dut.num_terminals ) ]

    for i in range( s.dut.num_terminals ):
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
# Traffic pattern helpers
#-------------------------------------------------------------------------

def arrange_pkts( k_ary, n_fly, PacketType, items ):
  num_terms = k_ary ** n_fly
  src_pkts  = [ [] for _ in range( num_terms ) ]
  sink_pkts = [ [] for _ in range( num_terms ) ]
  for src_id, dst_id, opq, pld in items:
    bf_dst = encode_bfly_dst( k_ary, n_fly, dst_id )
    pkt    = PacketType( src_id, bf_dst, opq, pld )
    src_pkts[src_id].append( pkt )
    sink_pkts[dst_id].append( pkt )
  return src_pkts, sink_pkts

def mk_complement_items( k_ary, n_fly ):
  num_terms = k_ary ** n_fly
  items     = []
  for s_id in range( num_terms ):
    d_id = num_terms - 1 - s_id
    items.append(( s_id, d_id, s_id & 0xf, 0x100 + s_id ))
  return items

def mk_all2all_items( k_ary, n_fly ):
  num_terms = k_ary ** n_fly
  items     = []
  for s_id in range( num_terms ):
    for d_id in range( num_terms ):
      pld = ( ( s_id & 0x3f ) << 6 ) | ( d_id & 0x3f )
      items.append(( s_id, d_id, ( s_id ^ d_id ) & 0xf, pld ))
  return items

def mk_hotspot_items( k_ary, n_fly ):
  num_terms = k_ary ** n_fly
  dst_id    = num_terms - 2
  items     = []
  for s_id in range( num_terms ):
    for k in range( 3 ):
      pld = ( ( s_id & 0x3f ) << 4 ) | k
      items.append(( s_id, dst_id, ( s_id + k ) & 0xf, pld ))
  return items

#-------------------------------------------------------------------------
# Sanity check (including physical/logical layout helpers)
#-------------------------------------------------------------------------

def test_sanity_check():
  for k_ary, n_fly in [ ( 2, 1 ), ( 4, 2 ), ( 3, 2 ) ]:
    BflyPos    = mk_bfly_pos( k_ary, n_fly )
    PacketType = mk_bfly_pkt( k_ary, n_fly, opaque_nbits=4, payload_nbits=12 )
    dut        = BflyNetworkRTL( PacketType, BflyPos, k_ary, n_fly )
    dut.elaborate()
    dut.elaborate_physical()
    dut.elaborate_logical()
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()
    dut.sim_tick()
    dut.sim_tick()

#-------------------------------------------------------------------------
# Directed topology, traffic, channel latency, and backpressure matrix
#-------------------------------------------------------------------------

directed_case_table = mk_test_case_table([
  (                     'msg_func             k  n  lat src_i snk_i' ),
  [ 'n1_k2_all2all',     mk_all2all_items,    2, 1, 0,  0,    0     ],
  [ 'n1_k4_all2all',     mk_all2all_items,    4, 1, 0,  0,    1     ],
  [ 'k2_n2_all2all',     mk_all2all_items,    2, 2, 0,  0,    0     ],
  [ 'k2_n3_all2all',     mk_all2all_items,    2, 3, 1,  0,    0     ],
  [ 'k4_n2_complement',  mk_complement_items, 4, 2, 0,  0,    0     ],
  [ 'k4_n2_all2all_bp',  mk_all2all_items,    4, 2, 2,  0,    2     ],
  [ 'k3_n2_all2all',     mk_all2all_items,    3, 2, 1,  0,    0     ],
  [ 'k3_n3_complement',  mk_complement_items, 3, 3, 1,  0,    0     ],
  [ 'k5_n2_complement',  mk_complement_items, 5, 2, 0,  0,    0     ],
  [ 'k2_n3_hotspot_bp',  mk_hotspot_items,    2, 3, 1,  0,    3     ],
  [ 'k3_n2_hotspot_bp',  mk_hotspot_items,    3, 2, 2,  0,    3     ],
])

@pytest.mark.parametrize( **directed_case_table )
def test_bfly_directed( test_params, cmdline_opts ):
  k_ary      = test_params.k
  n_fly      = test_params.n
  PacketType = mk_bfly_pkt( k_ary, n_fly, opaque_nbits=4, payload_nbits=12 )
  items      = test_params.msg_func( k_ary, n_fly )
  src_pkts, sink_pkts = arrange_pkts( k_ary, n_fly, PacketType, items )

  th = TestHarness(
    PacketType, k_ary, n_fly, src_pkts, sink_pkts,
    src_interval  = test_params.src_i,
    sink_interval = test_params.snk_i,
    chl_lat       = test_params.lat,
  )
  run_sim( th, cmdline_opts, max_cycles=1500 )

#-------------------------------------------------------------------------
# Exact zero-load latency and dst preservation test
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'k_ary, n_fly, chl_lat',
  [
    ( 2, 1, 0 ),
    ( 2, 3, 0 ),
    ( 2, 3, 2 ),
    ( 3, 2, 1 ),
    ( 4, 2, 1 ),
  ],
)
def test_zero_load_latency( k_ary, n_fly, chl_lat, cmdline_opts ):
  BflyPos    = mk_bfly_pos( k_ary, n_fly )
  PacketType = mk_bfly_pkt( k_ary, n_fly, opaque_nbits=4, payload_nbits=12 )
  num_terms  = k_ary ** n_fly
  # Pick a dst with non-uniform base-k digits when possible
  dst_id     = num_terms - 2 if num_terms > 2 else num_terms - 1

  dut = BflyNetworkRTL( PacketType, BflyPos, k_ary, n_fly )
  if n_fly > 1:
    dut.set_param( 'top.channels*.construct', latency=chl_lat )
  dut = config_model_with_cmdline_opts( dut, cmdline_opts, duts=[] )
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()

  try:
    for i in range( num_terms ):
      dut.recv[i].val @= 0
      dut.send[i].rdy @= 1

    bf_dst = encode_bfly_dst( k_ary, n_fly, dst_id )
    pkt    = PacketType( 0, bf_dst, 0x5, 0xabc )

    # Inject on cycle 0
    dut.recv[0].msg @= pkt
    dut.recv[0].val @= 1
    dut.sim_eval_combinational()
    assert dut.recv[0].rdy == 1
    dut.sim_tick()

    dut.recv[0].val @= 0
    exp_lat = n_fly + ( n_fly - 1 ) * chl_lat

    got_cycle = None
    got_msg   = None
    for cyc in range( 1, exp_lat + 5 ):
      dut.sim_eval_combinational()
      for i in range( num_terms ):
        if dut.send[i].val:
          assert i == dst_id
          got_cycle = cyc
          got_msg   = dut.send[i].msg.clone()
      if got_cycle is not None:
        break
      dut.sim_tick()

    assert got_cycle == exp_lat
    assert got_msg   == pkt
  finally:
    finalize_verilator( dut )

#-------------------------------------------------------------------------
# Hypothesis property-based random test
#-------------------------------------------------------------------------

@st.composite
def bfly_strategy( draw ):
  k_ary, n_fly = draw( st.sampled_from([
    ( 2, 1 ), ( 2, 2 ), ( 2, 3 ),
    ( 3, 1 ), ( 3, 2 ),
    ( 4, 1 ), ( 4, 2 ),
  ]) )
  num_terms = k_ary ** n_fly
  chl_lat   = draw( st.integers( 0, 2 ) )
  src_intv  = draw( st.integers( 0, 3 ) )
  snk_intv  = draw( st.integers( 0, 3 ) )
  npkts     = draw( st.integers( 1, 24 ) )
  items     = []
  for k in range( npkts ):
    src_id = draw( st.integers( 0, num_terms - 1 ) )
    dst_id = draw( st.integers( 0, num_terms - 1 ) )
    pld    = draw( st.integers( 0, 0xfff ) )
    items.append(( src_id, dst_id, k & 0xf, pld ))
  return k_ary, n_fly, chl_lat, src_intv, snk_intv, items

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 25,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=bfly_strategy() )
def test_hypothesis_bfly( cfg, cmdline_opts ):
  k_ary, n_fly, chl_lat, src_intv, snk_intv, items = cfg
  PacketType = mk_bfly_pkt( k_ary, n_fly, opaque_nbits=4, payload_nbits=12 )
  src_pkts, sink_pkts = arrange_pkts( k_ary, n_fly, PacketType, items )

  th = TestHarness(
    PacketType, k_ary, n_fly, src_pkts, sink_pkts,
    src_interval  = src_intv,
    sink_interval = snk_intv,
    chl_lat       = chl_lat,
  )
  run_sim( th, cmdline_opts, max_cycles=1000 )
