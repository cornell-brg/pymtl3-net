"""
==========================================================================
measure_packets.py
==========================================================================
Packets for network measurement.

Author : Yanghui Ou
  Date : Sep 24, 2019; Dec 5, 2026
"""
from pymtl3 import *

#-------------------------------------------------------------------------
# mk_ring_pkt
#-------------------------------------------------------------------------

def mk_ring_pkt( nrouters=4, vc=2, payload_nbits=32 ):
  id_type = mk_bits( clog2( nrouters ) )
  v_type  = mk_bits( clog2( vc ) )
  p_type  = mk_bits( payload_nbits )
  new_name = f'RingMeasurePkt_{nrouters}_{vc}_{payload_nbits}'

  def str_func( s ):
    return f"{s.src}>{s.dst}:{s.vc_id}:{'M' if s.measure else ' '}:{s.payload}"

  return mk_bitstruct( new_name, {
      'src':     id_type,
      'dst':     id_type,
      'vc_id':   v_type,
      'measure': Bits1,
      'payload': p_type,
    },
    namespace = { '__str__': str_func }
  )

#-------------------------------------------------------------------------
# mk_mesh_pkt
#-------------------------------------------------------------------------

def mk_mesh_pkt( ncols=2, nrows=2, vc=1, payload_nbits=32 ):
  x_type = mk_bits( clog2( ncols ) ) if ncols != 1 else Bits1
  y_type = mk_bits( clog2( nrows ) ) if nrows != 1 else Bits1
  p_type = mk_bits( payload_nbits  )

  new_name = f'MeshMeasurePkt_{ncols}_{nrows}_{vc}_{payload_nbits}'

  if vc > 1:
    v_type = mk_bits( clog2( vc ) )

    def str_func( s ):
      m = 'M' if s.measure else ' '
      return (
        f"({s.src_x},{s.src_y})>({s.dst_x},{s.dst_y}):"
        f"{s.vc_id}:{m}:{s.payload}"
      )

    return mk_bitstruct( new_name, {
        'src_x':   x_type,
        'src_y':   y_type,
        'dst_x':   x_type,
        'dst_y':   y_type,
        'vc_id':   v_type,
        'measure': Bits1,
        'payload': p_type,
      },
      namespace = { '__str__': str_func }
    )
  else:
    def str_func( s ):
      m = 'M' if s.measure else ' '
      return (
        f"({s.src_x},{s.src_y})>({s.dst_x},{s.dst_y}):"
        f"{m}:{s.payload}"
      )

    return mk_bitstruct( new_name, {
        'src_x':   x_type,
        'src_y':   y_type,
        'dst_x':   x_type,
        'dst_y':   y_type,
        'measure': Bits1,
        'payload': p_type,
      },
      namespace = { '__str__': str_func }
    )
