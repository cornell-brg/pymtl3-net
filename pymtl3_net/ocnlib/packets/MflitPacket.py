'''
==========================================================================
MflitPacket.py
==========================================================================
A **non translatable** data type that helps testing components that use
multi-flit (single-phit flit) packets, plus header factory helpers.

Author : Yanghui Ou
  Date : Jan 31, 2019; Dec 5, 2026
'''
from pymtl3 import clog2, mk_bits, mk_bitstruct

#-------------------------------------------------------------------------
# mk_mesh_mflit_header
#-------------------------------------------------------------------------

def mk_mesh_mflit_header( ncols, nrows, opaque_nbits=8, plen_nbits=4,
                          payload_nbits=0 ):
  assert ncols > 0 and nrows > 0
  assert opaque_nbits > 0 and plen_nbits > 0 and payload_nbits >= 0

  XType    = mk_bits( max( 1, clog2( ncols ) ) )
  YType    = mk_bits( max( 1, clog2( nrows ) ) )
  OpqType  = mk_bits( opaque_nbits )
  PlenType = mk_bits( plen_nbits )

  new_name = (
    f'MeshMflitHeader_{ncols}x{nrows}_'
    f'{opaque_nbits}_{plen_nbits}_{payload_nbits}'
  )

  fields = {
    'src_x'  : XType,
    'src_y'  : YType,
    'dst_x'  : XType,
    'dst_y'  : YType,
    'opaque' : OpqType,
    'plen'   : PlenType,
  }

  if payload_nbits > 0:
    fields['payload'] = mk_bits( payload_nbits )

    def str_func( s ):
      return (
        f'({s.src_x},{s.src_y})>({s.dst_x},{s.dst_y}):'
        f'{s.opaque}:{s.plen}:{s.payload}'
      )
  else:
    def str_func( s ):
      return f'({s.src_x},{s.src_y})>({s.dst_x},{s.dst_y}):{s.opaque}:{s.plen}'

  return mk_bitstruct( new_name, fields, namespace={ '__str__': str_func } )

#-------------------------------------------------------------------------
# _get_payload_length
#-------------------------------------------------------------------------

def _get_payload_length( Format, header_flit, field_name='plen' ):
  header = Format.from_bits( header_flit )
  return getattr( header, field_name ).uint()

#-------------------------------------------------------------------------
# MflitPacket
#-------------------------------------------------------------------------

class MflitPacket:

  def __init__( s, Format, flits=None, plen_field_name='plen' ):

    s.Format     = Format
    s.plen_fname = plen_field_name
    s.PhitType   = mk_bits( Format.nbits )
    s.add_lock   = False
    s.pop_lock   = False
    s.nflits     = 0
    s.flit_idx   = 0
    s.flits      = [
      s.PhitType(f) for f in ( [] if flits is None else flits )
    ]

    # Check
    if s.flits:
      s._get_nflits()
      assert s.nflits == len( s.flits )

  def add( s, flit ):
    assert not s.pop_lock, "Packet locked by pop, cannot add any more!"

    # Adding header flit
    if s.empty():
      s.flits.append( flit )
      s._get_nflits()
    else:
      assert not s.full(), "Packet is already full"
      s.flits.append( flit )

    s.add_lock = True

  def pop( s ):
    assert not s.add_lock, "Packet locked by add, cannot pop any more!"
    assert s.flit_idx < s.nflits, \
      "Already reached the last flit of the packet!"
    # Copy the current flit
    cur_flit = s.PhitType( s.flits[ s.flit_idx ] )

    s.flit_idx += 1
    s.pop_lock  = True
    return cur_flit

  def full( s ):
    return s.nflits > 0 and s.nflits == len( s.flits ) and s.flit_idx == 0

  def empty( s ):
    return len( s.flits ) == 0 or s.flit_idx == s.nflits

  def _get_nflits( s ):
    nflits   = _get_payload_length( s.Format, s.flits[0], s.plen_fname ) + 1
    s.nflits = nflits
