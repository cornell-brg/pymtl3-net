"""
==========================================================================
RingNetworkMflitCreditRTL_test.py
==========================================================================
Tests for multi-flit, multi-class credit-based ring network
(`RingNetworkMflitCreditRTL`) with out-of-band dateline VC switching and
packet-atomic dateline ejection.

Author : Yanghui Ou
  Date : Dec 24, 2026
"""
import os

import hypothesis
from hypothesis import strategies as st
import pytest
from pymtl3 import *
from pymtl3.stdlib.test_utils import mk_test_case_table
from pymtl3.stdlib.test_utils.test_helpers import (
  config_model_with_cmdline_opts,
  finalize_verilator,
)

from pymtl3_net.ocnlib.ifcs.positions import mk_ring_pos
from pymtl3_net.ocnlib.packets import MflitPacket as Packet
from pymtl3_net.ocnlib.test.test_sinks import MflitPacketSinkRTL as TestSink
from pymtl3_net.ocnlib.test.test_srcs import MflitPacketSourceRTL as TestSource
from pymtl3_net.ocnlib.utils import run_sim

from ..RingNetworkMflitCreditRTL import RingNetworkMflitCreditRTL

#-------------------------------------------------------------------------
# TestHeader (32-bit, no .vc_id)
#-------------------------------------------------------------------------

@bitstruct
class TestHeader:
  opaque : Bits8
  src    : Bits4
  dst    : Bits4
  plen   : Bits16

def mk_pkt( src, dst, payload=(), opaque=0 ):
  hdr   = TestHeader( opaque, src, dst, len( payload ) )
  flits = [ hdr.to_bits() ] + list( payload )
  return Packet( TestHeader, flits )

#-------------------------------------------------------------------------
# Helpers
#-------------------------------------------------------------------------

def arrange_cls_pkts( num_routers, num_classes, cls_pkts ):
  # Each item in cls_pkts is ( class_id, MflitPacket ).
  src_pkts = [ [ [] for _ in range( num_classes ) ]
               for _ in range( num_routers ) ]
  dst_pkts = [ [ [] for _ in range( num_classes ) ]
               for _ in range( num_routers ) ]
  for c, pkt in cls_pkts:
    hdr = TestHeader.from_bits( pkt.flits[0] )
    src_pkts[ int( hdr.src ) ][c].append( pkt )
    dst_pkts[ int( hdr.dst ) ][c].append( pkt )
  return src_pkts, dst_pkts

def mk_ring_shift_pkts( num_routers, num_classes ):
  pkts = []
  for i in range( num_routers ):
    for c in range( num_classes ):
      dst  = ( i + c + 1 ) % num_routers
      plen = ( i + c ) % 4
      pl   = [ 0x10000000 + c * 4096 + i * 16 + j for j in range( plen ) ]
      pkts.append( ( c, mk_pkt( i, dst, pl, opaque=c ) ) )
  return pkts

def mk_all2all_pkts( num_routers, num_classes ):
  pkts = []
  for s_id in range( num_routers ):
    for d_id in range( num_routers ):
      for c in range( num_classes ):
        plen = ( s_id + d_id + c ) % 4
        pl   = [ 0x20000000 + c * 4096 + s_id * 256 + d_id * 16 + j
                 for j in range( plen ) ]
        pkts.append( ( c, mk_pkt( s_id, d_id, pl, opaque=s_id ) ) )
  return pkts

def mk_hotspot_pkts( num_routers, num_classes ):
  pkts = []
  dst  = 0
  for s_id in range( num_routers ):
    for c in range( num_classes ):
      for k, plen in enumerate( [ 0, 3, 2 ] ):
        pl = [ 0x30000000 + c * 4096 + s_id * 256 + k * 16 + j
               for j in range( plen ) ]
        pkts.append( ( c, mk_pkt( s_id, dst, pl, opaque=( s_id << 4 ) | k ) ) )
  return pkts

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, num_routers, num_classes, credit_line,
                 src_pkts, dst_pkts ):
    s.num_routers = num_routers
    s.num_classes = num_classes
    RingPos       = mk_ring_pos( num_routers )

    s.src = [
      [ TestSource( TestHeader, src_pkts[i][c] )
        for c in range( num_classes ) ]
      for i in range( num_routers )
    ]

    s.dut = RingNetworkMflitCreditRTL(
      TestHeader, RingPos, num_routers=num_routers,
      num_classes=num_classes, credit_line=credit_line,
    )

    s.sink = [
      [ TestSink( TestHeader, dst_pkts[i][c] )
        for c in range( num_classes ) ]
      for i in range( num_routers )
    ]

    for i in range( num_routers ):
      for c in range( num_classes ):
        s.src[i][c].send //= s.dut.recv[i][c]
        s.dut.send[i][c] //= s.sink[i][c].recv

  def done( s ):
    for i in range( s.num_routers ):
      for c in range( s.num_classes ):
        if not s.src[i][c].done() or not s.sink[i][c].done():
          return False
    return True

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  RingPos = mk_ring_pos( 4 )
  dut     = RingNetworkMflitCreditRTL(
    TestHeader, RingPos, num_routers=4, num_classes=2, credit_line=2,
  )
  dut.elaborate()
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()
  dut.sim_tick()
  dut.sim_tick()

#-------------------------------------------------------------------------
# Topology, class count, credit_line, and channel latency matrix
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'num_routers, num_classes, credit_line, chl_lat',
  [
    ( 2, 1, 2, 0 ),
    ( 2, 2, 1, 1 ),
    ( 3, 2, 2, 1 ),
    ( 4, 1, 2, 1 ),
    ( 4, 2, 1, 0 ),
    ( 4, 2, 2, 0 ),
    ( 4, 2, 2, 1 ),
    ( 4, 2, 2, 2 ),
    ( 5, 2, 2, 1 ),
    ( 6, 2, 2, 1 ),
  ],
)
def test_mflit_ring_matrix( num_routers, num_classes, credit_line,
                            chl_lat, cmdline_opts ):
  pkts               = mk_ring_shift_pkts( num_routers, num_classes )
  src_pkts, dst_pkts = arrange_cls_pkts( num_routers, num_classes, pkts )
  th = TestHarness( num_routers, num_classes, credit_line,
                    src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# Concurrent pre-dateline + post-dateline multi-flit ejection atomicity
#-------------------------------------------------------------------------

def test_concurrent_dateline_eject_no_interleave( cmdline_opts ):
  # At node 0 (4-node ring), node 1 sends 5-flit packets LEFT (no dateline
  # crossing -> VC 0) while node 3 sends 5-flit packets RIGHT (crosses
  # dateline 3->0 -> VC 1) simultaneously on class 0 under flit bubbles
  # and sink backpressure. MflitDatelineEjectRTL must deliver every packet
  # contiguously with zero flit interleaving.
  num_routers, num_classes = 4, 1
  pkts = []
  for k in range( 3 ):
    pkts.append((
      0, mk_pkt( 1, 0, [ 0xa0000000 + k * 16 + j for j in range( 4 ) ],
                 opaque=k ),
    ))
    pkts.append((
      0, mk_pkt( 3, 0, [ 0xb0000000 + k * 16 + j for j in range( 4 ) ],
                 opaque=0x80 + k ),
    ))
  src_pkts, dst_pkts = arrange_cls_pkts( num_routers, num_classes, pkts )
  th = TestHarness( num_routers, num_classes, 2, src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  th.set_param( 'top.src*.construct',  flit_interval_delay=2 )
  th.set_param( 'top.sink*.construct', flit_interval_delay=2 )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# Exact per-hop ChannelCreditRTL latency cycle-count check
#-------------------------------------------------------------------------

def test_channel_latency_cycles( cmdline_opts ):
  # 6-node ring, 5 -> 1 crosses dateline (5 -> 0 -> 1, 2 hops).
  num_routers = 6
  hops        = 2
  pkts        = [
    ( 1, mk_pkt( 5, 1, [ 0xdeadbeef, 0xcafebabe ], opaque=1 ) ),
  ]
  src_pkts, dst_pkts = arrange_cls_pkts( num_routers, 2, pkts )

  cycles = {}
  for chl_lat in ( 0, 1, 2 ):
    th = TestHarness( num_routers, 2, 6, src_pkts, dst_pkts )
    th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
    run_sim( th, cmdline_opts, max_cycles=100 )
    cycles[ chl_lat ] = th.sim_cycle_count()

  assert cycles[1] - cycles[0] == hops
  assert cycles[2] - cycles[0] == 2 * hops

#-------------------------------------------------------------------------
# Mid-packet cross-class bypass (zero HoL blocking across dateline)
#-------------------------------------------------------------------------

def test_mid_packet_cross_class_bypass( cmdline_opts ):
  # Node 3 sends an 8-flit packet on class 0 and a 4-flit packet on class
  # 1 to node 1 along the same dateline-crossing path (3 -> 0 -> 1).
  # Class 0's sink at node 1 stalls for 40 cycles so class 0 freezes
  # mid-packet across the ring; class 1 must completely bypass it and
  # finish before cycle 30, after which class 0 drains intact.
  num_routers, num_classes, credit_line = 4, 2, 2
  cls0_pkt = mk_pkt( 3, 1, [ 0xa0000000 + j for j in range( 7 ) ],
                     opaque=0 )
  cls1_pkt = mk_pkt( 3, 1, [ 0xb0000000 + j for j in range( 3 ) ],
                     opaque=1 )
  src_pkts, dst_pkts = arrange_cls_pkts(
    num_routers, num_classes, [ ( 0, cls0_pkt ), ( 1, cls1_pkt ) ],
  )

  th = TestHarness( num_routers, num_classes, credit_line,
                    src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  th.set_param( 'top.sink[1][0].construct', initial_delay=40 )
  th = config_model_with_cmdline_opts( th, cmdline_opts, duts=[ 'dut' ] )
  try:
    th.apply( DefaultPassGroup() )
    th.sim_reset()

    cls1_done = None
    while not th.done() and th.sim_cycle_count() < 150:
      th.sim_tick()
      if cls1_done is None and th.sink[1][1].done():
        cls1_done = th.sim_cycle_count()

    assert th.done()
    assert cls1_done is not None and cls1_done < 30
    assert th.sim_cycle_count() > 45
  finally:
    finalize_verilator( th )

#-------------------------------------------------------------------------
# Directed cyclic-deadlock, bubble, and contention stress tests
#-------------------------------------------------------------------------

stress_case_table = mk_test_case_table([
  (                    'msg_func         n   cls crd lat src_f snk_f' ),
  [ 'all2all_n4_crd1',  mk_all2all_pkts, 4,  2,  1,  1,  0,    2     ],
  [ 'all2all_n5_crd2',  mk_all2all_pkts, 5,  2,  2,  1,  1,    2     ],
  [ 'hotspot_n4_cls2',  mk_hotspot_pkts, 4,  2,  1,  1,  1,    3     ],
  [ 'hotspot_n4_cls3',  mk_hotspot_pkts, 4,  3,  2,  1,  1,    2     ],
])

@pytest.mark.parametrize( **stress_case_table )
def test_mflit_ring_stress( test_params, cmdline_opts ):
  n                  = test_params.n
  cls                = test_params.cls
  pkts               = test_params.msg_func( n, cls )
  src_pkts, dst_pkts = arrange_cls_pkts( n, cls, pkts )

  th = TestHarness( n, cls, test_params.crd, src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=test_params.lat )
  th.set_param( 'top.src*.construct',  flit_interval_delay=test_params.src_f )
  th.set_param( 'top.sink*.construct', flit_interval_delay=test_params.snk_f )
  run_sim( th, cmdline_opts, max_cycles=3000 )

#-------------------------------------------------------------------------
# Hypothesis property-based random test
#-------------------------------------------------------------------------

hex_words = [ 0x8badf00d, 0xdeadbeef, 0xfaceb00c, 0xdeadc0de ]

@st.composite
def cls_pkt_strat( draw, num_routers, num_classes, max_plen=6 ):
  c       = draw( st.integers( 0, num_classes - 1 ) )
  payload = draw(
    st.lists( st.sampled_from( hex_words ), min_size=0, max_size=max_plen )
  )
  src = draw( st.integers( 0, num_routers - 1 ) )
  dst = draw( st.integers( 0, num_routers - 1 ) )
  return ( c, mk_pkt( src, dst, payload, opaque=c ) )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 20,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given(
  num_routers = st.integers( 2, 5 ),
  num_classes = st.integers( 1, 3 ),
  chl_lat     = st.integers( 0, 2 ),
  src_fdelay  = st.integers( 0, 2 ),
  sink_fdelay = st.integers( 0, 3 ),
  pkts        = st.data(),
)
def test_hypothesis_mflit_ring( num_routers, num_classes, chl_lat,
                                src_fdelay, sink_fdelay, pkts,
                                cmdline_opts ):
  cls_pkts = pkts.draw(
    st.lists( cls_pkt_strat( num_routers, num_classes ),
              min_size=1, max_size=20 )
  )
  src_pkts, dst_pkts = arrange_cls_pkts( num_routers, num_classes, cls_pkts )
  th = TestHarness( num_routers, num_classes, 2, src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  th.set_param( 'top.src*.construct',  flit_interval_delay=src_fdelay  )
  th.set_param( 'top.sink*.construct', flit_interval_delay=sink_fdelay )
  run_sim( th, cmdline_opts, max_cycles=5000 )
