'''
==========================================================================
MeshNetworkMflitRTL_test.py
==========================================================================
Test cases for multi-flit mesh.

Author : Yanghui Ou
  Date : Feb 14, 2020; Dec 6, 2026
'''
import os
import pytest
import hypothesis
from hypothesis import strategies as st
from pymtl3 import *
from pymtl3.stdlib.stream import SourceRTL
from pymtl3.stdlib.stream.queues import NormalQueueRTL
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL
from pymtl3.stdlib.test_utils import mk_test_case_table

from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.ocnlib.packets import MflitPacket as Packet
from pymtl3_net.ocnlib.rtl import SerializerRTL, DeserializerRTL
from pymtl3_net.ocnlib.test.stream_sinks import NetSinkRTL
from pymtl3_net.ocnlib.test.test_srcs import MflitPacketSourceRTL as TestSource
from pymtl3_net.ocnlib.test.test_sinks import MflitPacketSinkRTL as TestSink
from ..MeshNetworkMflitRTL import MeshNetworkMflitRTL

#-------------------------------------------------------------------------
# TestHeader
#-------------------------------------------------------------------------

@bitstruct
class TestHeader:
  opaque: Bits8
  src_x : Bits4
  src_y : Bits4
  dst_x : Bits4
  dst_y : Bits4
  plen  : Bits8

#-------------------------------------------------------------------------
# TestPosition
#-------------------------------------------------------------------------

@bitstruct
class TestPosition:
  pos_x : Bits4
  pos_y : Bits4

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, Header, Position, ncols, nrows, src_pkts, sink_pkts ):
    nterminals = ncols * nrows

    s.src  = [ TestSource( Header, src_pkts[i] ) for i in range( nterminals ) ]
    s.dut  = MeshNetworkMflitRTL( Header, Position, ncols, nrows )
    s.sink = [ TestSink( Header, sink_pkts[i] ) for i in range( nterminals ) ]

    for i in range( nterminals ):
      s.src[i].send //= s.dut.recv[i]
      s.dut.send[i] //= s.sink[i].recv

  def done( s ):
    src_done = True
    sink_done = True
    for m in s.src:
      src_done &= m.done()
    for m in s.sink:
      sink_done &= m.done()
    return src_done and sink_done

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# mk_pkt
#-------------------------------------------------------------------------

def mk_pkt( src_x, src_y, dst_x, dst_y, payload=[], opaque=0 ):
  plen        = len( payload )
  header      = TestHeader( opaque, src_x, src_y, dst_x, dst_y, plen )
  header_bits = header.to_bits()
  flits       = [ header_bits ] + payload
  return Packet( TestHeader, flits )

#-------------------------------------------------------------------------
# arrange_src_sink_pkts
#-------------------------------------------------------------------------

def arrange_src_sink_pkts( Header, ncols, nrows, pkt_lst ):
  nterminals = ncols * nrows
  src_pkts  = [ [] for _ in range( nterminals ) ]
  sink_pkts = [ [] for _ in range( nterminals ) ]

  for pkt in pkt_lst:
    header = Header.from_bits( pkt.flits[0] )
    src_id = header.src_x.uint() + header.src_y.uint() * ncols
    dst_id = header.dst_x.uint() + header.dst_y.uint() * ncols
    src_pkts [ src_id ].append( pkt )
    sink_pkts[ dst_id ].append( pkt )

  return src_pkts, sink_pkts

#-------------------------------------------------------------------------
# sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  net = MeshNetworkMflitRTL( TestHeader, TestPosition, ncols=2, nrows=2 )
  net.elaborate()
  net.apply( DefaultPassGroup() )
  net.sim_reset()
  net.sim_tick()

#-------------------------------------------------------------------------
# test case: basic
#-------------------------------------------------------------------------

def basic_pkts( ncols, nrows ):
  return [
    #       src_x    y        dst_x    y        payload
    mk_pkt(     0,   0,       ncols-1, nrows-1, [ 0x8badf00d             ] ),
    mk_pkt( ncols-1, nrows-1, 0,       0,       [ 0x8badbabe, 0xdeadbeef ] ),
  ]

#-------------------------------------------------------------------------
# test case: basic
#-------------------------------------------------------------------------

def neighbor_pkts( ncols, nrows ):
  pkts = []
  nterminals = ncols * nrows
  for i in range( nterminals ):
    src_x = i %  ncols
    src_y = i // ncols
    dst_x = ( i+1 ) %  ncols
    dst_y = ( ( i+1 ) % nterminals ) // ncols
    payload = [ x for x in range( i % 10 ) ]
    pkts.append( mk_pkt( src_x, src_y, dst_x, dst_y, payload ) )

  return pkts

#-------------------------------------------------------------------------
# test case: hotspot, transpose, bit-complement, all-to-all, mixed
#-------------------------------------------------------------------------

def hotspot_pkts( ncols, nrows ):
  pkts       = []
  nterminals = ncols * nrows
  dst_x      = ncols - 1
  dst_y      = nrows - 1
  for i in range( nterminals ):
    src_x = i %  ncols
    src_y = i // ncols
    pl0   = [ 0x10000000 + i * 16 + j for j in range( i % 4 ) ]
    pl1   = [ 0x20000000 + i * 16 + j for j in range( ( i % 3 ) + 2 ) ]
    pkts.append( mk_pkt( src_x, src_y, dst_x, dst_y, pl0, opaque=i ) )
    pkts.append( mk_pkt( src_x, src_y, dst_x, dst_y, pl1, opaque=i ) )
  return pkts

def transpose_pkts( ncols, nrows ):
  assert ncols == nrows
  pkts = []
  for y in range( nrows ):
    for x in range( ncols ):
      pl = [ 0x30000000 + y * 256 + x * 16 + j
             for j in range( ( x + y ) % 4 + 1 ) ]
      pkts.append( mk_pkt( x, y, y, x, [], opaque=0 ) )
      pkts.append( mk_pkt( x, y, y, x, pl, opaque=1 ) )
  return pkts

def bit_complement_pkts( ncols, nrows ):
  pkts       = []
  nterminals = ncols * nrows
  for i in range( nterminals ):
    src_x = i %  ncols
    src_y = i // ncols
    dst_x = ncols - 1 - src_x
    dst_y = nrows - 1 - src_y
    pl    = [ 0x40000000 + i * 16 + j for j in range( ( i % 5 ) + 1 ) ]
    pkts.append( mk_pkt( src_x, src_y, dst_x, dst_y, pl, opaque=i ) )
  return pkts

def all_to_all_pkts( ncols, nrows ):
  pkts       = []
  nterminals = ncols * nrows
  for s_id in range( nterminals ):
    for d_id in range( nterminals ):
      src_x = s_id %  ncols
      src_y = s_id // ncols
      dst_x = d_id %  ncols
      dst_y = d_id // ncols
      plen  = ( s_id + d_id ) % 4
      pl    = [ 0x50000000 + s_id * 256 + d_id * 16 + j
                for j in range( plen ) ]
      pkts.append( mk_pkt( src_x, src_y, dst_x, dst_y, pl, opaque=s_id ) )
  return pkts

def mixed_zero_long_pkts( ncols, nrows ):
  pkts       = []
  nterminals = ncols * nrows
  dst_x      = ncols - 1
  dst_y      = nrows - 1
  lens       = [ 0, 5, 0, 0, 3 ]
  for i in range( nterminals ):
    src_x = i %  ncols
    src_y = i // ncols
    for k, plen in enumerate( lens ):
      pl = [ 0x60000000 + i * 256 + k * 16 + j for j in range( plen ) ]
      pkts.append( mk_pkt( src_x, src_y, dst_x, dst_y, pl, opaque=k ) )
  return pkts

#-------------------------------------------------------------------------
# test case table
#-------------------------------------------------------------------------

test_case_table = mk_test_case_table([
  (                'msg_func        ncols  nrows' ),
  [ 'basic',        basic_pkts,     2,     2      ],
  [ 'basic4x4',     basic_pkts,     4,     4      ],
  [ 'neighbor2x2',  neighbor_pkts,  2,     2      ],
  [ 'neighbor2x3',  neighbor_pkts,  2,     3      ],
  [ 'neighbor3x3',  neighbor_pkts,  3,     3      ],
  [ 'neighbor4x4',  neighbor_pkts,  4,     4      ],
])

#-------------------------------------------------------------------------
# test driver
#-------------------------------------------------------------------------

@pytest.mark.parametrize( **test_case_table )
def test_mflit_mesh( test_params, cmdline_opts ):
  ncols = test_params.ncols
  nrows = test_params.nrows
  pkts  = test_params.msg_func( ncols, nrows )

  src_pkts, dst_pkts = arrange_src_sink_pkts( TestHeader, ncols, nrows, pkts )

  th = TestHarness( TestHeader, TestPosition, ncols, nrows,
                    src_pkts, dst_pkts )
  run_sim( th, cmdline_opts )

#-------------------------------------------------------------------------
# Channel latency, 1D mesh, and router queue configuration tests
#-------------------------------------------------------------------------

@pytest.mark.parametrize( 'ncols, nrows, chl_lat', [
  ( 2, 2, 0 ),
  ( 2, 2, 1 ),
  ( 2, 2, 2 ),
  ( 3, 2, 1 ),
  ( 1, 3, 1 ),
  ( 3, 1, 1 ),
  ( 1, 1, 0 ),
])
def test_mflit_mesh_channels( ncols, nrows, chl_lat, cmdline_opts ):
  pkts = neighbor_pkts( ncols, nrows )
  if ncols == 1 and nrows == 1:
    pkts = [ mk_pkt( 0, 0, 0, 0, [ 0xdeadbeef, 0xcafebabe ] ) ]
  src_pkts, dst_pkts = arrange_src_sink_pkts( TestHeader, ncols, nrows, pkts )

  th = TestHarness( TestHeader, TestPosition, ncols, nrows,
                    src_pkts, dst_pkts )
  if ncols * nrows > 1:
    th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  run_sim( th, cmdline_opts, max_cycles=500 )

def test_mflit_mesh_router_config( cmdline_opts ):
  ncols, nrows = 2, 2
  pkts = neighbor_pkts( ncols, nrows ) + basic_pkts( ncols, nrows )
  src_pkts, dst_pkts = arrange_src_sink_pkts( TestHeader, ncols, nrows, pkts )

  th = TestHarness( TestHeader, TestPosition, ncols, nrows,
                    src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=1 )
  th.set_param( 'top.dut.routers*.input_units*.queue.construct',
                num_entries=4 )
  th.set_param( 'top.dut.routers*.output_units*.construct',
                QueueType=NormalQueueRTL )
  th.set_param( 'top.dut.routers*.output_units*.queue.construct',
                num_entries=3 )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# Exact per-hop channel latency cycle-count check
#-------------------------------------------------------------------------

def test_mflit_mesh_channel_latency_cycles( cmdline_opts ):
  ncols, nrows = 3, 2
  hops         = ( ncols - 1 ) + ( nrows - 1 )
  pkts         = [ mk_pkt( 0, 0, ncols - 1, nrows - 1,
                           [ 0xdeadbeef, 0xcafebabe ] ) ]
  src_pkts, dst_pkts = arrange_src_sink_pkts( TestHeader, ncols, nrows, pkts )

  cycles = {}
  for chl_lat in ( 0, 1, 2 ):
    th = TestHarness( TestHeader, TestPosition, ncols, nrows,
                      src_pkts, dst_pkts )
    th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
    run_sim( th, cmdline_opts, max_cycles=100 )
    cycles[ chl_lat ] = th.sim_cycle_count()

  assert cycles[1] - cycles[0] == hops
  assert cycles[2] - cycles[0] == 2 * hops

#-------------------------------------------------------------------------
# Directed contention and backpressure stress tests
#-------------------------------------------------------------------------

stress_case_table = mk_test_case_table([
  (                   'msg_func             ncols nrows lat src_f src_p snk_f snk_p' ),
  [ 'hotspot_lat0_bp', hotspot_pkts,        3,    3,    0,  0,    0,    3,    2     ],
  [ 'hotspot_lat1_bp', hotspot_pkts,        3,    3,    1,  0,    0,    3,    2     ],
  [ 'hotspot_lat2_bp', hotspot_pkts,        3,    3,    2,  0,    0,    2,    2     ],
  [ 'hotspot_bubbles', hotspot_pkts,        3,    3,    1,  2,    1,    2,    1     ],
  [ 'bitcomp_4x4',     bit_complement_pkts, 4,    4,    1,  0,    0,    2,    0     ],
  [ 'transpose_3x3',   transpose_pkts,      3,    3,    2,  1,    0,    2,    1     ],
  [ 'all2all_2x2_bp',  all_to_all_pkts,     2,    2,    1,  1,    1,    3,    1     ],
  [ 'all2all_3x3',     all_to_all_pkts,     3,    3,    1,  0,    0,    1,    0     ],
  [ 'mixed_zlong_bp',  mixed_zero_long_pkts,2,    2,    1,  1,    0,    2,    0     ],
])

@pytest.mark.parametrize( **stress_case_table )
def test_mflit_mesh_stress( test_params, cmdline_opts ):
  ncols = test_params.ncols
  nrows = test_params.nrows
  pkts  = test_params.msg_func( ncols, nrows )
  src_pkts, dst_pkts = arrange_src_sink_pkts( TestHeader, ncols, nrows, pkts )

  th = TestHarness( TestHeader, TestPosition, ncols, nrows,
                    src_pkts, dst_pkts )
  th.set_param( 'top.dut.channels*.construct', latency=test_params.lat )
  th.set_param( 'top.src*.construct',
                flit_interval_delay=test_params.src_f,
                packet_interval_delay=test_params.src_p )
  th.set_param( 'top.sink*.construct',
                flit_interval_delay=test_params.snk_f,
                packet_interval_delay=test_params.snk_p )
  run_sim( th, cmdline_opts, max_cycles=2000 )

#-------------------------------------------------------------------------
# End-to-end SerDes + MeshNetworkMflitRTL integration test
#-------------------------------------------------------------------------

class SerDesMeshNet( Component ):
  def construct( s, Header, PositionType, ncols, nrows, max_nblocks=4 ):
    nterminals = ncols * nrows
    phit_nbits = Header.nbits
    WideType   = mk_bits( phit_nbits * max_nblocks )
    CountType  = mk_bits( clog2( max_nblocks + 1 ) )

    s.recv = [ RecvIfcRTL( WideType ) for _ in range( nterminals ) ]
    s.send = [ SendIfcRTL( WideType ) for _ in range( nterminals ) ]

    s.ser   = [ SerializerRTL  ( phit_nbits, max_nblocks )
                for _ in range( nterminals ) ]
    s.net   = MeshNetworkMflitRTL( Header, PositionType, ncols, nrows )
    s.deser = [ DeserializerRTL( phit_nbits, max_nblocks )
                for _ in range( nterminals ) ]

    s.tx_hdr = [ Wire( Header ) for _ in range( nterminals ) ]
    s.rx_hdr = [ Wire( Header ) for _ in range( nterminals ) ]

    for i in range( nterminals ):
      s.recv[i]         //= s.ser[i].recv
      s.ser[i].send     //= s.net.recv[i]
      s.net.send[i]     //= s.deser[i].recv
      s.deser[i].send   //= s.send[i]

    @update
    def up_serdes_len():
      for i in range( nterminals ):
        s.tx_hdr[i]    @= s.recv[i].msg[ 0:phit_nbits ]
        s.ser[i].len   @= trunc( s.tx_hdr[i].plen, CountType ) + CountType(1)
        s.rx_hdr[i]    @= s.net.send[i].msg
        s.deser[i].len @= trunc( s.rx_hdr[i].plen, CountType ) + CountType(1)

  def line_trace( s ):
    return s.net.line_trace()

class SerDesMeshTestHarness( Component ):
  def construct( s, Header, PositionType, ncols, nrows, max_nblocks,
                 src_msgs, sink_msgs ):
    nterminals = ncols * nrows
    WideType   = mk_bits( Header.nbits * max_nblocks )

    s.src  = [ SourceRTL( WideType, src_msgs[i] )
               for i in range( nterminals ) ]
    s.dut  = SerDesMeshNet( Header, PositionType, ncols, nrows,
                            max_nblocks=max_nblocks )
    s.sink = [ NetSinkRTL( WideType, sink_msgs[i] )
               for i in range( nterminals ) ]

    for i in range( nterminals ):
      s.src[i].send //= s.dut.recv[i]
      s.dut.send[i] //= s.sink[i].recv

  def done( s ):
    return all( m.done() for m in s.src ) and all( m.done() for m in s.sink )

  def line_trace( s ):
    return s.dut.line_trace()

@pytest.mark.parametrize( 'chl_lat, src_delay, sink_delay', [
  ( 0, 0, 0 ),
  ( 1, 0, 0 ),
  ( 1, 1, 3 ),
])
def test_serdes_mflit_mesh_e2e( chl_lat, src_delay, sink_delay,
                                cmdline_opts ):
  ncols, nrows, max_nblocks = 2, 2, 4
  nterminals = ncols * nrows
  phit_nbits = TestHeader.nbits
  WideType   = mk_bits( phit_nbits * max_nblocks )

  def mk_wide_pkt( src_x, src_y, dst_x, dst_y, payload, opaque=0 ):
    assert len( payload ) <= max_nblocks - 1
    hdr = TestHeader( opaque, src_x, src_y, dst_x, dst_y, len( payload ) )
    val = int( hdr.to_bits() )
    for idx, word in enumerate( payload ):
      val |= ( word & ( (1 << phit_nbits) - 1 ) ) << ( (idx + 1) * phit_nbits )
    return WideType( val )

  pkts = [
    # (src_x, src_y, dst_x, dst_y, payload, opaque) -- plen 0..3 + hotspot
    ( 0, 0, 1, 1, [],                                       0x01 ),
    ( 0, 0, 1, 0, [ 0xdeadbeef ],                           0x02 ),
    ( 1, 0, 0, 1, [ 0x11111111, 0x22222222 ],               0x03 ),
    ( 1, 1, 0, 0, [ 0xaaaaaaaa, 0xbbbbbbbb, 0xcccccccc ],   0x04 ),
    ( 0, 1, 1, 1, [ 0xfaceb00c, 0x8badf00d ],               0x05 ),
    ( 1, 1, 1, 1, [ 0x12345678 ],                           0x06 ),
    ( 0, 1, 0, 0, [],                                       0x07 ),
    ( 1, 0, 1, 1, [ 0xfeedface, 0xcafebabe, 0x0badc0de ],   0x08 ),
    ( 0, 0, 1, 1, [ 0x01020304, 0x05060708, 0x090a0b0c ],   0x09 ),
    ( 1, 1, 1, 1, [],                                       0x0a ),
  ]

  src_msgs  = [ [] for _ in range( nterminals ) ]
  sink_msgs = [ [] for _ in range( nterminals ) ]
  for sx, sy, dx, dy, pl, opq in pkts:
    msg = mk_wide_pkt( sx, sy, dx, dy, pl, opq )
    src_msgs [ sy * ncols + sx ].append( msg )
    sink_msgs[ dy * ncols + dx ].append( msg )

  th = SerDesMeshTestHarness( TestHeader, TestPosition, ncols, nrows,
                              max_nblocks, src_msgs, sink_msgs )
  th.set_param( 'top.dut.net.channels*.construct', latency=chl_lat )
  th.set_param( 'top.src*.construct',  interval_delay=src_delay  )
  th.set_param( 'top.sink*.construct', interval_delay=sink_delay )
  run_sim( th, cmdline_opts, max_cycles=1000 )

#-------------------------------------------------------------------------
# packet strategy
#-------------------------------------------------------------------------

hex_words = [ 0x8badf00d, 0xdeadbeef, 0xfaceb00c, 0xdeadc0de ]

@st.composite
def pkt_strat( draw, ncols, nrows, max_plen=15 ):
  payload = draw( st.lists( st.sampled_from( hex_words ), min_size=0, max_size=max_plen ) )
  src_x   = draw( st.integers(0, ncols-1) )
  src_y   = draw( st.integers(0, nrows-1) )
  dst_x   = draw( st.integers(0, ncols-1) )
  dst_y   = draw( st.integers(0, nrows-1) )
  return mk_pkt( src_x, src_y, dst_x, dst_y, payload )

#-------------------------------------------------------------------------
# pyh2 test
#-------------------------------------------------------------------------

# FIXME: figure out a way to work around the health check
@hypothesis.settings(
  deadline=None,
  max_examples=50 if 'CI' not in os.environ else 5,
  suppress_health_check=[ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given(
  ncols       = st.integers( 1, 4 ),
  nrows       = st.integers( 1, 4 ),
  chl_lat     = st.integers( 0, 2 ),
  src_fdelay  = st.integers( 0, 2 ),
  sink_fdelay = st.integers( 0, 3 ),
  pkts        = st.data(),
)
def test_pyh2( ncols, nrows, chl_lat, src_fdelay, sink_fdelay,
               pkts, cmdline_opts ):
  pkts = pkts.draw(
    st.lists( pkt_strat( ncols, nrows, max_plen=10 ),
              min_size=1, max_size=40 )
  )
  src_pkts, dst_pkts = arrange_src_sink_pkts( TestHeader, ncols, nrows, pkts )
  th = TestHarness( TestHeader, TestPosition, ncols, nrows,
                    src_pkts, dst_pkts )
  if ncols * nrows > 1:
    th.set_param( 'top.dut.channels*.construct', latency=chl_lat )
  th.set_param( 'top.src*.construct',  flit_interval_delay=src_fdelay  )
  th.set_param( 'top.sink*.construct', flit_interval_delay=sink_fdelay )
  run_sim( th, cmdline_opts, max_cycles=5000 )
