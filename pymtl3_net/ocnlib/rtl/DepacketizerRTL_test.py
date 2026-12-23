"""
==========================================================================
DepacketizerRTL_test.py
==========================================================================
Unit, round-trip, and end-to-end mesh integration tests for
DepacketizerRTL and PacketizerRTL.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
import os

import hypothesis
import pytest
from pymtl3 import *
from pymtl3.stdlib.stream import SinkRTL as TestSink
from pymtl3.stdlib.stream import SourceRTL as TestSource
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL
from pymtl3.stdlib.test_utils import mk_test_case_table

from pymtl3_net.meshnet.MeshNetworkMflitCreditRTL import (
  MeshNetworkMflitCreditRTL,
)
from pymtl3_net.ocnlib.utils import run_sim

from .DepacketizerRTL import DepacketizerRTL
from .PacketizerRTL import PacketizerRTL
from .PacketizerRTL_test import (
  Hdr32CustomLen,
  Hdr32Plen2,
  Hdr32Plen3,
  Hdr32Plen8,
  InnerMeta,
  NestedPayload78,
  mk_bits_pairs,
  mk_dyn_pairs,
  mk_nested_pairs,
  pack_expected_flits,
  packetizer_nested_strategy,
  packetizer_param_strategy,
  to_uint,
)

#-------------------------------------------------------------------------
# Helper: expected reconstructed (hdr, payload) pairs
#-------------------------------------------------------------------------

def expected_unpacked( HeaderType, PayloadType, pairs,
                       plen_field_name='plen', dynamic_len=False ):
  phit_nbits = HeaderType.nbits
  pld_nbits  = PayloadType.nbits
  max_nbody  = ( pld_nbits + phit_nbits - 1 ) // phit_nbits
  PLenType   = HeaderType.get_field_type( plen_field_name )
  PldBitsT   = mk_bits( pld_nbits )

  out_hdrs = []
  out_plds = []
  for hdr, pld in pairs:
    if dynamic_len:
      eff_plen = min( int( getattr( hdr, plen_field_name ) ), max_nbody )
    else:
      eff_plen = max_nbody

    hdr_fields = {}
    for fname in HeaderType.__bitstruct_fields__:
      if fname == plen_field_name:
        hdr_fields[ fname ] = PLenType( eff_plen )
      else:
        hdr_fields[ fname ] = getattr( hdr, fname )
    out_hdrs.append( HeaderType( **hdr_fields ) )

    keep_bits = min( eff_plen * phit_nbits, pld_nbits )
    mask      = ( 1 << keep_bits ) - 1
    masked    = PldBitsT( to_uint( pld ) & mask )
    if issubclass( PayloadType, Bits ):
      out_plds.append( masked )
    else:
      out_plds.append( PayloadType.from_bits( masked ) )

  return out_hdrs, out_plds

#-------------------------------------------------------------------------
# Standalone DepacketizerRTL TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, HeaderType, PayloadType, pairs,
                 plen_field_name='plen', dynamic_len=False ):
    PhitType = mk_bits( HeaderType.nbits )
    flits    = pack_expected_flits(
      HeaderType, PayloadType, pairs, plen_field_name, dynamic_len
    )
    out_hdrs, out_plds = expected_unpacked(
      HeaderType, PayloadType, pairs, plen_field_name, dynamic_len
    )

    s.src      = TestSource( PhitType,    flits    )
    s.dut      = DepacketizerRTL( HeaderType, PayloadType, plen_field_name )
    s.sink_pld = TestSink( PayloadType, out_plds )
    s.sink_hdr = TestSink( HeaderType,  out_hdrs )

    s.src.send          //= s.dut.recv
    s.dut.send          //= s.sink_pld.recv
    s.dut.send_hdr      //= s.sink_hdr.recv.msg
    s.sink_hdr.recv.val //= lambda: s.dut.send.val & s.sink_pld.recv.rdy

  def done( s ):
    return s.src.done() and s.sink_pld.done() and s.sink_hdr.done()

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Round-trip TestHarness: PacketizerRTL -> DepacketizerRTL
#-------------------------------------------------------------------------

class PacketizerPairRTL( Component ):

  def construct( s, HeaderType, PayloadType,
                 plen_field_name='plen', dynamic_len=False ):
    s.recv     = RecvIfcRTL( PayloadType )
    s.recv_hdr = InPort    ( HeaderType  )
    s.send     = SendIfcRTL( PayloadType )
    s.send_hdr = OutPort   ( HeaderType  )

    s.pktzr   = PacketizerRTL  ( HeaderType, PayloadType,
                                 plen_field_name, dynamic_len )
    s.depktzr = DepacketizerRTL( HeaderType, PayloadType,
                                 plen_field_name )

    s.recv         //= s.pktzr.recv
    s.recv_hdr     //= s.pktzr.recv_hdr
    s.pktzr.send   //= s.depktzr.recv
    s.depktzr.send //= s.send
    s.send_hdr     //= s.depktzr.send_hdr

  def line_trace( s ):
    return f'{s.pktzr.line_trace()} >>> {s.depktzr.line_trace()}'

class RoundtripTestHarness( Component ):

  def construct( s, HeaderType, PayloadType, pairs,
                 plen_field_name='plen', dynamic_len=False ):
    hdr_msgs           = [ h for h, _ in pairs ]
    pld_msgs           = [ p for _, p in pairs ]
    out_hdrs, out_plds = expected_unpacked(
      HeaderType, PayloadType, pairs, plen_field_name, dynamic_len
    )

    s.src_pld  = TestSource( PayloadType, pld_msgs )
    s.src_hdr  = TestSource( HeaderType,  hdr_msgs )
    s.dut      = PacketizerPairRTL( HeaderType, PayloadType,
                                    plen_field_name, dynamic_len )
    s.sink_pld = TestSink( PayloadType, out_plds )
    s.sink_hdr = TestSink( HeaderType,  out_hdrs )

    s.src_pld.send      //= s.dut.recv
    s.src_hdr.send.msg  //= s.dut.recv_hdr
    s.src_hdr.send.rdy  //= lambda: s.src_pld.send.val & s.dut.recv.rdy
    s.dut.send          //= s.sink_pld.recv
    s.dut.send_hdr      //= s.sink_hdr.recv.msg
    s.sink_hdr.recv.val //= lambda: s.dut.send.val & s.sink_pld.recv.rdy

  def done( s ):
    return ( s.src_pld.done() and s.src_hdr.done() and
             s.sink_pld.done() and s.sink_hdr.done() )

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  dut = DepacketizerRTL( Hdr32Plen8, NestedPayload78 )
  dut.elaborate()
  dut.apply( DefaultPassGroup() )
  dut.sim_reset()
  dut.sim_tick()
  dut.sim_tick()

#-------------------------------------------------------------------------
# Standalone DepacketizerRTL tests
#-------------------------------------------------------------------------

depkt_case_table = mk_test_case_table([
  (                 'HdrT        PldT             dyn    src_i snk_i' ),
  [ 'subphit_16b',   Hdr32Plen8, Bits16,          False, 0,    0     ],
  [ 'exact_32b',     Hdr32Plen8, Bits32,          False, 0,    0     ],
  [ 'exact_96b',     Hdr32Plen8, Bits96,          False, 0,    0     ],
  [ 'nonmult_78b',   Hdr32Plen8, Bits78,          False, 0,    0     ],
  [ 'nested_78b',    Hdr32Plen8, NestedPayload78, False, 0,    0     ],
  [ 'plen2_zext',    Hdr32Plen2, NestedPayload78, True,  0,    0     ],
  [ 'plen3_eq',      Hdr32Plen3, NestedPayload78, True,  0,    0     ],
  [ 'plen8_var',     Hdr32Plen8, NestedPayload78, True,  0,    0     ],
  [ 'backpressure',  Hdr32Plen8, NestedPayload78, True,  0,    4     ],
  [ 'src_bubbles',   Hdr32Plen8, NestedPayload78, True,  4,    0     ],
  [ 'both_delays',   Hdr32Plen8, NestedPayload78, True,  3,    3     ],
])

@pytest.mark.parametrize( **depkt_case_table )
def test_depacketizer( test_params, cmdline_opts ):
  HdrT = test_params.HdrT
  PldT = test_params.PldT
  if test_params.dyn:
    pairs = mk_dyn_pairs( HdrT, [ 0, 1, 2, 3, 0, 3, 1 ] )
  elif PldT is NestedPayload78:
    pairs = mk_nested_pairs( HdrT )
  else:
    pairs = mk_bits_pairs( HdrT, PldT )

  th = TestHarness( HdrT, PldT, pairs, dynamic_len=test_params.dyn )
  th.set_param( 'top.src.construct',      interval_delay=test_params.src_i )
  th.set_param( 'top.sink_pld.construct', interval_delay=test_params.snk_i )
  run_sim( th, cmdline_opts, max_cycles=500 )

def test_depacketizer_custom_plen_field( cmdline_opts ):
  pairs = [
    ( Hdr32CustomLen( i, p, 0 ),
      Bits78( ( 0x123456789abcdef01234 >> i ) & ( ( 1 << 78 ) - 1 ) ) )
    for i, p in enumerate([ 0, 1, 2, 3 ])
  ]
  th = TestHarness( Hdr32CustomLen, Bits78, pairs,
                    plen_field_name='n_flits', dynamic_len=True )
  run_sim( th, cmdline_opts, max_cycles=200 )

#-------------------------------------------------------------------------
# Round-trip tests: PacketizerRTL -> DepacketizerRTL
#-------------------------------------------------------------------------

rt_case_table = mk_test_case_table([
  (                 'HdrT        PldT             dyn    src_i snk_i' ),
  [ 'fixed_nested',  Hdr32Plen8, NestedPayload78, False, 0,    0     ],
  [ 'fixed_exact',   Hdr32Plen8, Bits96,          False, 0,    0     ],
  [ 'dyn_var',       Hdr32Plen8, NestedPayload78, True,  0,    0     ],
  [ 'dyn_plen2',     Hdr32Plen2, NestedPayload78, True,  0,    0     ],
  [ 'dyn_backpress', Hdr32Plen8, NestedPayload78, True,  0,    4     ],
  [ 'dyn_bubbles',   Hdr32Plen8, NestedPayload78, True,  3,    2     ],
])

@pytest.mark.parametrize( **rt_case_table )
def test_roundtrip( test_params, cmdline_opts ):
  HdrT = test_params.HdrT
  PldT = test_params.PldT
  if test_params.dyn:
    plens = [ 0, 1, 3, 2, 0, 3, 1 ] if HdrT is Hdr32Plen2 else \
            [ 0, 1, 3, 2, 0, 5, 3 ]
    pairs = mk_dyn_pairs( HdrT, plens )
  elif PldT is NestedPayload78:
    pairs = mk_nested_pairs( HdrT )
  else:
    pairs = mk_bits_pairs( HdrT, PldT )

  th = RoundtripTestHarness( HdrT, PldT, pairs,
                             dynamic_len=test_params.dyn )
  th.set_param( 'top.src_pld.construct',  interval_delay=test_params.src_i )
  th.set_param( 'top.sink_pld.construct', interval_delay=test_params.snk_i )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# End-to-end integration: Packetizer -> MeshNetworkMflitCreditRTL -> Depkt
#-------------------------------------------------------------------------
# Asymmetric payload widths on VC 0 (78-bit NestedPayload78, 4 flits) and
# VC 1 (32-bit Bits32, 2 flits) sharing a single 2x2 32-bit credit mesh.

@bitstruct
class MeshPos4:
  pos_x : Bits4
  pos_y : Bits4

class MeshFramedDUT( Component ):

  def construct( s ):
    s.req_recv  = RecvIfcRTL( NestedPayload78 )
    s.req_hdr   = InPort    ( Hdr32Plen8      )
    s.req_send  = SendIfcRTL( NestedPayload78 )
    s.resp_recv = RecvIfcRTL( Bits32          )
    s.resp_hdr  = InPort    ( Hdr32Plen8      )
    s.resp_send = SendIfcRTL( Bits32          )

    s.req_pktzr    = PacketizerRTL  ( Hdr32Plen8, NestedPayload78 )
    s.req_depktzr  = DepacketizerRTL( Hdr32Plen8, NestedPayload78 )
    s.resp_pktzr   = PacketizerRTL  ( Hdr32Plen8, Bits32          )
    s.resp_depktzr = DepacketizerRTL( Hdr32Plen8, Bits32          )
    s.mesh         = MeshNetworkMflitCreditRTL(
      Hdr32Plen8, MeshPos4, ncols=2, nrows=2, vc=2, credit_line=2
    )

    # VC 0: terminal 0 (0,0) -> terminal 3 (1,1)
    s.req_recv         //= s.req_pktzr.recv
    s.req_hdr          //= s.req_pktzr.recv_hdr
    s.req_pktzr.send   //= s.mesh.recv[0][0]
    s.mesh.send[3][0]  //= s.req_depktzr.recv
    s.req_depktzr.send //= s.req_send

    # VC 1: terminal 3 (1,1) -> terminal 0 (0,0)
    s.resp_recv         //= s.resp_pktzr.recv
    s.resp_hdr          //= s.resp_pktzr.recv_hdr
    s.resp_pktzr.send   //= s.mesh.recv[3][1]
    s.mesh.send[0][1]   //= s.resp_depktzr.recv
    s.resp_depktzr.send //= s.resp_send

    # Tie off unused terminal/VC ports
    for t in range( 4 ):
      for v in range( 2 ):
        if not ( ( t == 0 and v == 0 ) or ( t == 3 and v == 1 ) ):
          s.mesh.recv[t][v].val //= 0
          s.mesh.recv[t][v].msg //= 0
        if not ( ( t == 3 and v == 0 ) or ( t == 0 and v == 1 ) ):
          s.mesh.send[t][v].rdy //= 0

  def line_trace( s ):
    return s.mesh.line_trace()

class MeshFramedHarness( Component ):

  def construct( s, req_pairs, resp_pairs ):
    s.req_src   = TestSource( NestedPayload78, [ p for _, p in req_pairs  ] )
    s.req_hsrc  = TestSource( Hdr32Plen8,      [ h for h, _ in req_pairs  ] )
    s.req_sink  = TestSink  ( NestedPayload78, [ p for _, p in req_pairs  ] )
    s.resp_src  = TestSource( Bits32,          [ p for _, p in resp_pairs ] )
    s.resp_hsrc = TestSource( Hdr32Plen8,      [ h for h, _ in resp_pairs ] )
    s.resp_sink = TestSink  ( Bits32,          [ p for _, p in resp_pairs ] )
    s.dut       = MeshFramedDUT()

    s.req_src.send      //= s.dut.req_recv
    s.req_hsrc.send.msg //= s.dut.req_hdr
    s.req_hsrc.send.rdy //= lambda: s.req_src.send.val & s.dut.req_recv.rdy
    s.dut.req_send      //= s.req_sink.recv

    s.resp_src.send      //= s.dut.resp_recv
    s.resp_hsrc.send.msg //= s.dut.resp_hdr
    s.resp_hsrc.send.rdy //= lambda: (
      s.resp_src.send.val & s.dut.resp_recv.rdy
    )
    s.dut.resp_send      //= s.resp_sink.recv

  def done( s ):
    return ( s.req_src.done() and s.req_sink.done() and
             s.resp_src.done() and s.resp_sink.done() )

  def line_trace( s ):
    return s.dut.line_trace()

def test_mesh_credit_roundtrip( cmdline_opts ):
  req_pairs = [
    ( Hdr32Plen8( 1, 1, i, 0, 0 ),
      NestedPayload78(
        InnerMeta( i & 0xf, 0x30 + i ),
        0x1000 + i * 4,
        0x1_dead_0000 + i,
      ) )
    for i in range( 6 )
  ]
  resp_pairs = [
    ( Hdr32Plen8( 0, 0, i, 0, 0 ), Bits32( 0xcafe0000 + i ) )
    for i in range( 6 )
  ]
  th = MeshFramedHarness( req_pairs, resp_pairs )
  th.set_param( 'top.dut.mesh.channels*.construct', latency=1 )
  th.set_param( 'top.req_sink.construct',  interval_delay=2 )
  th.set_param( 'top.resp_sink.construct', interval_delay=1 )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# Hypothesis property-based random tests
#-------------------------------------------------------------------------

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 50,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=packetizer_param_strategy() )
def test_hypothesis_depacketizer( cfg, cmdline_opts ):
  HdrT, PldT, dyn, src_init, src_intv, snk_init, snk_intv, pairs = cfg
  th = TestHarness( HdrT, PldT, pairs, dynamic_len=dyn )
  th.set_param( 'top.src.construct',
                initial_delay=src_init, interval_delay=src_intv )
  th.set_param( 'top.sink_pld.construct',
                initial_delay=snk_init, interval_delay=snk_intv )
  run_sim( th, cmdline_opts, max_cycles=2000 )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 50,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=packetizer_param_strategy() )
def test_hypothesis_roundtrip_params( cfg, cmdline_opts ):
  HdrT, PldT, dyn, src_init, src_intv, snk_init, snk_intv, pairs = cfg
  th = RoundtripTestHarness( HdrT, PldT, pairs, dynamic_len=dyn )
  th.set_param( 'top.src_pld.construct',
                initial_delay=src_init, interval_delay=src_intv )
  th.set_param( 'top.sink_pld.construct',
                initial_delay=snk_init, interval_delay=snk_intv )
  run_sim( th, cmdline_opts, max_cycles=2000 )

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 30,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=packetizer_nested_strategy() )
def test_hypothesis_roundtrip_nested( cfg, cmdline_opts ):
  dyn, src_init, src_intv, snk_init, snk_intv, pairs = cfg
  th = RoundtripTestHarness( Hdr32Plen8, NestedPayload78, pairs,
                             dynamic_len=dyn )
  th.set_param( 'top.src_pld.construct',
                initial_delay=src_init, interval_delay=src_intv )
  th.set_param( 'top.sink_pld.construct',
                initial_delay=snk_init, interval_delay=snk_intv )
  run_sim( th, cmdline_opts, max_cycles=1000 )
