"""
==========================================================================
PacketizerRTL_test.py
==========================================================================
Unit tests for PacketizerRTL.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
import os

import hypothesis
from hypothesis import strategies as st
import pytest
from pymtl3 import *
from pymtl3.stdlib.stream import SinkRTL as TestSink
from pymtl3.stdlib.stream import SourceRTL as TestSource
from pymtl3.stdlib.test_utils import mk_test_case_table

from pymtl3_net.ocnlib.utils import run_sim

from .PacketizerRTL import PacketizerRTL

#-------------------------------------------------------------------------
# Test header and payload bitstructs
#-------------------------------------------------------------------------

@bitstruct
class Hdr32Plen8:
  dst_x : Bits4
  dst_y : Bits4
  opq   : Bits8
  plen  : Bits8
  pad   : Bits8

@bitstruct
class Hdr32Plen2:
  dst_x : Bits4
  dst_y : Bits4
  opq   : Bits8
  plen  : Bits2
  pad   : Bits14

@bitstruct
class Hdr32Plen3:
  dst_x : Bits4
  dst_y : Bits4
  opq   : Bits8
  plen  : Bits3
  pad   : Bits13

@bitstruct
class Hdr32CustomLen:
  dst     : Bits8
  n_flits : Bits8
  pad     : Bits16

@bitstruct
class InnerMeta:
  cmd : Bits4
  tag : Bits8

@bitstruct
class NestedPayload78:
  meta : InnerMeta
  addr : Bits32
  data : Bits34

#-------------------------------------------------------------------------
# Helper: expected phit stream from (hdr, payload) pairs
#-------------------------------------------------------------------------

def to_uint( val ):
  return val.uint() if isinstance( val, Bits ) else val.to_bits().uint()

def pack_expected_flits( HeaderType, PayloadType, pairs,
                         plen_field_name='plen', dynamic_len=False ):
  phit_nbits = HeaderType.nbits
  pld_nbits  = PayloadType.nbits
  max_nbody  = ( pld_nbits + phit_nbits - 1 ) // phit_nbits
  PhitType   = mk_bits( phit_nbits )
  PLenType   = HeaderType.get_field_type( plen_field_name )
  WidePldT   = mk_bits( max_nbody * phit_nbits )

  flits = []
  for hdr, pld in pairs:
    if dynamic_len:
      raw_plen = int( getattr( hdr, plen_field_name ) )
      eff_plen = min( raw_plen, max_nbody )
    else:
      eff_plen = max_nbody

    # Build expected stamped header
    hdr_fields = {}
    for fname in HeaderType.__bitstruct_fields__:
      if fname == plen_field_name:
        hdr_fields[ fname ] = PLenType( eff_plen )
      else:
        hdr_fields[ fname ] = getattr( hdr, fname )
    stamped_hdr = HeaderType( **hdr_fields )
    flits.append( PhitType( to_uint( stamped_hdr ) ) )

    wide_pld = WidePldT( to_uint( pld ) )
    for i in range( eff_plen ):
      flits.append( wide_pld[ i * phit_nbits : ( i + 1 ) * phit_nbits ] )

  return flits

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, HeaderType, PayloadType, pairs,
                 plen_field_name='plen', dynamic_len=False ):
    PhitType  = mk_bits( HeaderType.nbits )
    hdr_msgs  = [ h for h, _ in pairs ]
    pld_msgs  = [ p for _, p in pairs ]
    sink_msgs = pack_expected_flits(
      HeaderType, PayloadType, pairs, plen_field_name, dynamic_len
    )

    s.src_pld = TestSource( PayloadType, pld_msgs )
    s.src_hdr = TestSource( HeaderType,  hdr_msgs )
    s.dut     = PacketizerRTL( HeaderType, PayloadType,
                               plen_field_name, dynamic_len )
    s.sink    = TestSink( PhitType, sink_msgs )

    s.src_pld.send     //= s.dut.recv
    s.src_hdr.send.msg //= s.dut.recv_hdr
    s.src_hdr.send.rdy //= lambda: s.src_pld.send.val & s.dut.recv.rdy
    s.dut.send         //= s.sink.recv

  def done( s ):
    return s.src_pld.done() and s.src_hdr.done() and s.sink.done()

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Sanity check
#-------------------------------------------------------------------------

def test_sanity_check():
  for dyn in ( False, True ):
    dut = PacketizerRTL( Hdr32Plen8, NestedPayload78, dynamic_len=dyn )
    dut.elaborate()
    dut.apply( DefaultPassGroup() )
    dut.sim_reset()
    dut.sim_tick()
    dut.sim_tick()

#-------------------------------------------------------------------------
# Fixed-length packetizer tests (sub-phit, exact multiples, non-multiple,
# nested BitStruct, backpressure/bubbles, and plen width branches)
#-------------------------------------------------------------------------

def mk_bits_pairs( HdrT, PldT, n=6 ):
  mask = ( 1 << PldT.nbits ) - 1
  return [
    ( HdrT( i & 0xf, ( i + 1 ) & 0xf, i * 3, 0, 0 ),
      PldT( ( ( 0xdeadbeef_cafebabe_12345678_9abcdef0 >> ( i * 5 ) ) ^
              ( i * 0x1010101 ) ) & mask ) )
    for i in range( n )
  ]

def mk_nested_pairs( HdrT, n=6 ):
  return [
    ( HdrT( i & 0xf, ( i + 2 ) & 0xf, 0x10 + i, 0, 0 ),
      NestedPayload78(
        InnerMeta( i & 0xf, ( 0xa0 + i ) & 0xff ),
        0x80000000 + i * 0x100,
        0x3_0000_0000 + i * 0x12345,
      ) )
    for i in range( n )
  ]

fixed_case_table = mk_test_case_table([
  (                 'HdrT        PldT             src_i snk_i' ),
  [ 'subphit_16b',   Hdr32Plen8, Bits16,          0,    0     ],
  [ 'exact_32b',     Hdr32Plen8, Bits32,          0,    0     ],
  [ 'exact_96b',     Hdr32Plen8, Bits96,          0,    0     ],
  [ 'nonmult_78b',   Hdr32Plen8, Bits78,          0,    0     ],
  [ 'nested_78b',    Hdr32Plen8, NestedPayload78, 0,    0     ],
  [ 'plen2_zext',    Hdr32Plen2, NestedPayload78, 0,    0     ],
  [ 'plen3_eq',      Hdr32Plen3, NestedPayload78, 0,    0     ],
  [ 'backpressure',  Hdr32Plen8, NestedPayload78, 0,    4     ],
  [ 'src_bubbles',   Hdr32Plen8, NestedPayload78, 4,    0     ],
  [ 'both_delays',   Hdr32Plen8, NestedPayload78, 3,    3     ],
])

@pytest.mark.parametrize( **fixed_case_table )
def test_packetizer_fixed( test_params, cmdline_opts ):
  HdrT = test_params.HdrT
  PldT = test_params.PldT
  if PldT is NestedPayload78:
    pairs = mk_nested_pairs( HdrT )
  else:
    pairs = mk_bits_pairs( HdrT, PldT )

  th = TestHarness( HdrT, PldT, pairs, dynamic_len=False )
  th.set_param( 'top.src_pld.construct', interval_delay=test_params.src_i )
  th.set_param( 'top.sink.construct',    interval_delay=test_params.snk_i )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# Dynamic-length packetizer tests (0-body, partial, full, clamp, delays)
#-------------------------------------------------------------------------

def mk_dyn_pairs( HdrT, plens ):
  return [
    ( HdrT( i & 0xf, ( i + 1 ) & 0xf, 0x20 + i, p, 0 ),
      NestedPayload78(
        InnerMeta( i & 0xf, ( 0x50 + i ) & 0xff ),
        0x10000000 + i * 0x40,
        0x2_abcd_0000 + i,
      ) )
    for i, p in enumerate( plens )
  ]

dyn_case_table = mk_test_case_table([
  (                 'HdrT        plens               src_i snk_i' ),
  [ 'plen8_var',     Hdr32Plen8, [ 0, 1, 2, 3, 0, 3 ], 0,  0     ],
  [ 'plen8_clamp',   Hdr32Plen8, [ 0, 5, 1, 7, 3, 0 ], 0,  0     ],
  [ 'plen2_zext',    Hdr32Plen2, [ 0, 1, 2, 3, 2, 0 ], 0,  0     ],
  [ 'plen3_eq',      Hdr32Plen3, [ 0, 3, 6, 1, 2, 0 ], 0,  0     ],
  [ 'dyn_backpress', Hdr32Plen8, [ 0, 3, 0, 2, 1, 3 ], 0,  3     ],
  [ 'dyn_bubbles',   Hdr32Plen8, [ 3, 0, 1, 0, 2, 3 ], 3,  2     ],
])

@pytest.mark.parametrize( **dyn_case_table )
def test_packetizer_dynamic( test_params, cmdline_opts ):
  pairs = mk_dyn_pairs( test_params.HdrT, test_params.plens )
  th    = TestHarness( test_params.HdrT, NestedPayload78, pairs,
                       dynamic_len=True )
  th.set_param( 'top.src_pld.construct', interval_delay=test_params.src_i )
  th.set_param( 'top.sink.construct',    interval_delay=test_params.snk_i )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# Custom plen_field_name test
#-------------------------------------------------------------------------

def test_packetizer_custom_plen_field( cmdline_opts ):
  pairs = [
    ( Hdr32CustomLen( i, p, 0 ),
      Bits78( ( 0x123456789abcdef01234 >> i ) & ( ( 1 << 78 ) - 1 ) ) )
    for i, p in enumerate([ 0, 1, 2, 3 ])
  ]
  for dyn in ( False, True ):
    th = TestHarness( Hdr32CustomLen, Bits78, pairs,
                      plen_field_name='n_flits', dynamic_len=dyn )
    run_sim( th, cmdline_opts, max_cycles=200 )

#-------------------------------------------------------------------------
# Hypothesis property-based random tests
#-------------------------------------------------------------------------

_DYN_HDR_CACHE = {}

def mk_dyn_hdr( phit_nbits, plen_nbits ):
  key = ( phit_nbits, plen_nbits )
  if key not in _DYN_HDR_CACHE:
    meta_nbits = phit_nbits - plen_nbits
    _DYN_HDR_CACHE[ key ] = mk_bitstruct(
      f'DynHdr_{phit_nbits}_{plen_nbits}',
      {
        'meta' : mk_bits( meta_nbits ),
        'plen' : mk_bits( plen_nbits ),
      },
    )
  return _DYN_HDR_CACHE[ key ]

@st.composite
def packetizer_param_strategy( draw ):
  phit_nbits     = draw( st.integers( 8, 32 ) )
  nbody          = draw( st.integers( 1, 8 ) )
  pld_nbits      = draw( st.integers(
    ( nbody - 1 ) * phit_nbits + 1, nbody * phit_nbits
  ) )
  min_plen_nbits = clog2( nbody + 1 )
  plen_nbits     = draw( st.integers(
    min_plen_nbits, min( phit_nbits - 1, min_plen_nbits + 3 )
  ) )
  dyn            = draw( st.booleans() )
  src_init       = draw( st.integers( 0, 4 ) )
  src_intv       = draw( st.integers( 0, 4 ) )
  snk_init       = draw( st.integers( 0, 4 ) )
  snk_intv       = draw( st.integers( 0, 4 ) )
  npkts          = draw( st.integers( 1, 10 ) )

  HdrT     = mk_dyn_hdr( phit_nbits, plen_nbits )
  PldT     = mk_bits( pld_nbits )
  meta_max = ( 1 << ( phit_nbits - plen_nbits ) ) - 1
  plen_max = ( 1 << plen_nbits ) - 1
  pld_max  = ( 1 << pld_nbits ) - 1

  pairs = []
  for _ in range( npkts ):
    meta = draw( st.integers( 0, meta_max ) )
    plen = draw( st.integers( 0, plen_max ) )
    pld  = draw( st.integers( 0, pld_max  ) )
    pairs.append( ( HdrT( meta, plen ), PldT( pld ) ) )

  return HdrT, PldT, dyn, src_init, src_intv, snk_init, snk_intv, pairs

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 50,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=packetizer_param_strategy() )
def test_hypothesis_params( cfg, cmdline_opts ):
  HdrT, PldT, dyn, src_init, src_intv, snk_init, snk_intv, pairs = cfg
  th = TestHarness( HdrT, PldT, pairs, dynamic_len=dyn )
  th.set_param( 'top.src_pld.construct',
                initial_delay=src_init, interval_delay=src_intv )
  th.set_param( 'top.sink.construct',
                initial_delay=snk_init, interval_delay=snk_intv )
  run_sim( th, cmdline_opts, max_cycles=2000 )

@st.composite
def packetizer_nested_strategy( draw ):
  dyn      = draw( st.booleans() )
  src_init = draw( st.integers( 0, 5 ) )
  src_intv = draw( st.integers( 0, 5 ) )
  snk_init = draw( st.integers( 0, 5 ) )
  snk_intv = draw( st.integers( 0, 5 ) )
  npkts    = draw( st.integers( 1, 10 ) )
  pairs    = []
  for _ in range( npkts ):
    dst_x = draw( st.integers( 0, 15 ) )
    dst_y = draw( st.integers( 0, 15 ) )
    opq   = draw( st.integers( 0, 255 ) )
    plen  = draw( st.integers( 0, 5 ) )
    cmd   = draw( st.integers( 0, 15 ) )
    tag   = draw( st.integers( 0, 255 ) )
    addr  = draw( st.integers( 0, ( 1 << 32 ) - 1 ) )
    data  = draw( st.integers( 0, ( 1 << 34 ) - 1 ) )
    pairs.append((
      Hdr32Plen8( dst_x, dst_y, opq, plen, 0 ),
      NestedPayload78( InnerMeta( cmd, tag ), addr, data ),
    ))
  return dyn, src_init, src_intv, snk_init, snk_intv, pairs

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 30,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given( cfg=packetizer_nested_strategy() )
def test_hypothesis_nested( cfg, cmdline_opts ):
  dyn, src_init, src_intv, snk_init, snk_intv, pairs = cfg
  th = TestHarness( Hdr32Plen8, NestedPayload78, pairs, dynamic_len=dyn )
  th.set_param( 'top.src_pld.construct',
                initial_delay=src_init, interval_delay=src_intv )
  th.set_param( 'top.sink.construct',
                initial_delay=snk_init, interval_delay=snk_intv )
  run_sim( th, cmdline_opts, max_cycles=1000 )
