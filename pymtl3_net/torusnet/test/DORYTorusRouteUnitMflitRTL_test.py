"""
==========================================================================
DORYTorusRouteUnitMflitRTL_test.py
==========================================================================
Tests for DORYTorusRouteUnitMflitRTL (shortest-path DOR-Y multi-flit
routing, body-flit `out_dir` latching, and wormhole `hold` signaling).

Author : Yanghui Ou
  Date : Dec 27, 2026
"""
import os
import pytest
import hypothesis
from hypothesis import strategies as st

from pymtl3 import *
from pymtl3.stdlib.stream.SourceRTL import SourceRTL as TestSource
from pymtl3.stdlib.stream.SinkRTL import SinkRTL as TestSink

from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ocnlib.utils import run_sim
from pymtl3_net.torusnet.directions import EAST, NORTH, SELF, SOUTH, WEST
from pymtl3_net.torusnet.DORYTorusRouteUnitMflitRTL import (
  DORYTorusRouteUnitMflitRTL,
)

#-------------------------------------------------------------------------
# Header format (16-bit phit, no .vc_id / src_x / src_y)
#-------------------------------------------------------------------------

@bitstruct
class TorusMflitHdr:
  dst_x  : Bits3
  dst_y  : Bits3
  plen   : Bits4
  opaque : Bits6

def ref_dor_y_dir( ncols, nrows, pos_x, pos_y, dst_x, dst_y ):
  if pos_x == dst_x and pos_y == dst_y:
    return int( SELF )
  if dst_y != pos_y:
    n_dist = dst_y - pos_y if dst_y > pos_y else dst_y + nrows - pos_y
    s_dist = pos_y - dst_y if dst_y < pos_y else pos_y + nrows - dst_y
    return int( NORTH ) if n_dist < s_dist else int( SOUTH )
  w_dist = pos_x - dst_x if dst_x < pos_x else pos_x + ncols - dst_x
  e_dist = dst_x - pos_x if dst_x > pos_x else dst_x + ncols - pos_x
  return int( WEST ) if w_dist < e_dist else int( EAST )

def mk_mflit_pkt( dst_x, dst_y, opq, body_vals ):
  hdr = TorusMflitHdr( dst_x, dst_y, len( body_vals ), opq ).to_bits()
  return [ hdr ] + [ Bits16( v ) for v in body_vals ]

#-------------------------------------------------------------------------
# TestHarness
#-------------------------------------------------------------------------

class TestHarness( Component ):

  def construct( s, Header, PositionType, ncols, nrows, pos_x, pos_y,
                 src_flits, sink_flits ):
    PhitT = mk_bits( Header.nbits )
    s.src = TestSource( PhitT, src_flits )
    s.dut = DORYTorusRouteUnitMflitRTL( Header, PositionType,
                                        ncols=ncols, nrows=nrows )
    s.snk = [ TestSink( PhitT, sink_flits[i] ) for i in range( 5 ) ]

    s.dut.pos  //= PositionType( pos_x, pos_y )
    s.src.send //= s.dut.recv
    for i in range( 5 ):
      s.dut.send[i] //= s.snk[i].recv

  def done( s ):
    return s.src.done() and all( snk.done() for snk in s.snk )

  def line_trace( s ):
    return s.dut.line_trace()

#-------------------------------------------------------------------------
# Directed multi-flit tests
#-------------------------------------------------------------------------

@pytest.mark.parametrize(
  'ncols, nrows, pos_x, pos_y, snk_intv',
  [
    ( 2, 4, 0, 0, 0 ),
    ( 2, 4, 1, 3, 2 ),
    ( 4, 2, 3, 0, 0 ),
    ( 4, 2, 0, 1, 2 ),
    ( 3, 3, 1, 1, 1 ),
  ],
)
def test_mflit_dor_y_directed( ncols, nrows, pos_x, pos_y, snk_intv,
                               cmdline_opts ):
  MeshPos   = mk_mesh_pos( ncols, nrows )
  src_flits = []
  snk_flits = [ [] for _ in range( 5 ) ]

  idx = 0
  for dy in range( nrows ):
    for dx in range( ncols ):
      plen  = idx % 4
      body  = [ ( ( idx + 1 ) << 8 ) | b for b in range( plen ) ]
      flits = mk_mflit_pkt( dx, dy, idx & 0x3f, body )
      d     = ref_dor_y_dir( ncols, nrows, pos_x, pos_y, dx, dy )
      src_flits.extend( flits )
      snk_flits[d].extend( flits )
      idx += 1

  th = TestHarness( TorusMflitHdr, MeshPos, ncols, nrows, pos_x, pos_y,
                    src_flits, snk_flits )
  th.set_param( 'top.snk*.construct', interval_delay=snk_intv )
  run_sim( th, cmdline_opts, max_cycles=500 )

#-------------------------------------------------------------------------
# Hypothesis property-based test
#-------------------------------------------------------------------------

@hypothesis.settings(
  deadline              = None,
  max_examples          = 5 if os.environ.get( 'CI' ) else 20,
  suppress_health_check = [ hypothesis.HealthCheck.function_scoped_fixture ],
)
@hypothesis.given(
  ncols = st.integers( 2, 5 ),
  nrows = st.integers( 2, 5 ),
  data  = st.data(),
)
def test_hypothesis_mflit_ru( ncols, nrows, data, cmdline_opts ):
  pos_x     = data.draw( st.integers( 0, ncols - 1 ) )
  pos_y     = data.draw( st.integers( 0, nrows - 1 ) )
  src_intv  = data.draw( st.integers( 0, 2 ) )
  snk_intv  = data.draw( st.integers( 0, 2 ) )
  npkts     = data.draw( st.integers( 1, 8 ) )
  src_flits = []
  snk_flits = [ [] for _ in range( 5 ) ]

  for k in range( npkts ):
    dx    = data.draw( st.integers( 0, ncols - 1 ) )
    dy    = data.draw( st.integers( 0, nrows - 1 ) )
    plen  = data.draw( st.integers( 0, 4 ) )
    body  = [ data.draw( st.integers( 0, 0xffff ) ) for _ in range( plen ) ]
    flits = mk_mflit_pkt( dx, dy, k & 0x3f, body )
    d     = ref_dor_y_dir( ncols, nrows, pos_x, pos_y, dx, dy )
    src_flits.extend( flits )
    snk_flits[d].extend( flits )

  MeshPos = mk_mesh_pos( ncols, nrows )
  th = TestHarness( TorusMflitHdr, MeshPos, ncols, nrows, pos_x, pos_y,
                    src_flits, snk_flits )
  th.set_param( 'top.src.construct',  interval_delay=src_intv )
  th.set_param( 'top.snk*.construct', interval_delay=snk_intv )
  run_sim( th, cmdline_opts, max_cycles=500 )
