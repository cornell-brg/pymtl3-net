'''
==========================================================================
MflitPacket_test.py
==========================================================================
Unit tests for MflitPacket and mk_mesh_mflit_header.

Author : Yanghui Ou
  Date : Jan 31, 2019; Dec 5, 2026
'''
from pymtl3 import *
from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos

from .MflitPacket import MflitPacket, mk_mesh_mflit_header

@bitstruct
class SimpleFormat:
  opaque : Bits8
  src    : Bits8
  dst    : Bits8
  plen   : Bits8

def test_add():
  # An empty packet
  pkt = MflitPacket( SimpleFormat )
  assert pkt.empty()

  header      = b32(0)
  header[0:8] = b8(3)
  pkt.add( header )
  pkt.add( b32(0xdeadbeef) )
  assert not pkt.empty()
  pkt.add( b32(0xfaceb00c) )
  assert not pkt.empty()
  pkt.add( b32(0xfeedbabe) )
  assert not pkt.empty()

  assert pkt.full()
  assert pkt.flits[1] == 0xdeadbeef
  assert pkt.flits[2] == 0xfaceb00c
  assert pkt.flits[3] == 0xfeedbabe

def test_pop():
  # A single-flit packet
  header = b32(0)
  pkt    = MflitPacket( SimpleFormat, [ header ] )
  assert not pkt.empty()
  assert pkt.full()
  assert pkt.pop() == b32(0)
  assert pkt.empty()
  assert not pkt.full()

  # A multi-flit packet
  header      = b32(0)
  header[0:8] = b8(2)
  flits       = [ header, b32(0xfaceb00c), b32(0x8badf00d) ]
  pkt         = MflitPacket( SimpleFormat, flits )

  assert not pkt.empty()
  assert pkt.full()

  assert pkt.pop() == b32(2)
  assert not pkt.full()
  assert not pkt.empty()

  assert pkt.pop() == b32(0xfaceb00c)
  assert not pkt.full()
  assert not pkt.empty()

  assert pkt.pop() == b32(0x8badf00d)
  assert not pkt.full()
  assert pkt.empty()

def test_mk_mesh_mflit_header():
  # 1x1 edge case matches mk_mesh_pos(1, 1) -> Bits1
  H1 = mk_mesh_mflit_header( 1, 1 )
  P1 = mk_mesh_pos( 1, 1 )
  assert H1.get_field_type('src_x') is P1.get_field_type('pos_x') is Bits1
  assert H1.get_field_type('dst_y') is P1.get_field_type('pos_y') is Bits1
  assert H1.get_field_type('opaque') is Bits8
  assert H1.get_field_type('plen') is Bits4
  assert H1.nbits == 1 + 1 + 1 + 1 + 8 + 4

  # 4x3 mesh header without payload
  H43 = mk_mesh_mflit_header( 4, 3, opaque_nbits=8, plen_nbits=4 )
  P43 = mk_mesh_pos( 4, 3 )
  assert H43.get_field_type('src_x') is P43.get_field_type('pos_x') is Bits2
  assert H43.get_field_type('src_y') is P43.get_field_type('pos_y') is Bits2
  assert H43.get_field_type('dst_x') is Bits2
  assert H43.get_field_type('dst_y') is Bits2
  assert H43.nbits == 2 + 2 + 2 + 2 + 8 + 4

  hdr = H43( 0, 1, 3, 2, 0xab, 2 )
  pkt = MflitPacket( H43, [ hdr.to_bits(), 0x12345, 0xabcde ] )
  assert pkt.nflits == 3
  assert pkt.full()
  assert str( hdr ) == '(0,1)>(3,2):ab:2'

  # 8x4 mesh header with inline payload
  H84p = mk_mesh_mflit_header( 8, 4, opaque_nbits=4, plen_nbits=4,
                               payload_nbits=14 )
  P84  = mk_mesh_pos( 8, 4 )
  assert H84p.get_field_type('src_x') is P84.get_field_type('pos_x') is Bits3
  assert H84p.get_field_type('src_y') is P84.get_field_type('pos_y') is Bits2
  assert H84p.get_field_type('payload') is Bits14
  assert H84p.nbits == 3 + 2 + 3 + 2 + 4 + 4 + 14 == 32
  hdr_p = H84p( 1, 2, 7, 3, 0x5, 1, 0x1234 )
  pkt_p = MflitPacket( H84p, [ hdr_p.to_bits(), 0xdeadbeef ] )
  assert pkt_p.nflits == 2
  assert pkt_p.full()
