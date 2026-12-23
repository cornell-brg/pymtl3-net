"""
==========================================================================
DepacketizerRTL.py
==========================================================================
Multi-flit depacketizer built on DeserializerRTL.

Reassembles a stream of `HeaderType.nbits`-wide phits (`[Header,
body_0, ...]`) into a reconstructed `(send_hdr, send.msg)` packet.
Reads `1 + header.<plen_field>` from flit 0 to determine packet length,
supporting both fixed-length and variable-length (including 0-body)
packets.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.ocnlib.utils import get_plen_type

from .DeserializerRTL import DeserializerRTL

#-------------------------------------------------------------------------
# DepacketizerRTL
#-------------------------------------------------------------------------

class DepacketizerRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, HeaderType, PayloadType, plen_field_name='plen' ):

    # Local parameters
    phit_nbits  = HeaderType.nbits
    pld_nbits   = PayloadType.nbits
    max_nbody   = ( pld_nbits + phit_nbits - 1 ) // phit_nbits
    max_nblocks = 1 + max_nbody
    PLenType    = get_plen_type( HeaderType, plen_field_name )
    LenType     = mk_bits( clog2( max_nblocks + 1 ) )
    PhitType    = mk_bits( phit_nbits )

    assert ( 1 << PLenType.nbits ) - 1 >= max_nbody, \
      f'{HeaderType.__qualname__}.{plen_field_name} ({PLenType.nbits}b) ' \
      f'cannot represent max_nbody={max_nbody}!'

    s.HeaderType  = HeaderType
    s.PayloadType = PayloadType
    s.PhitType    = PhitType
    s.max_nbody   = max_nbody
    s.max_nblocks = max_nblocks

    # Interface
    s.recv     = RecvIfcRTL( PhitType    )
    s.send     = SendIfcRTL( PayloadType )
    s.send_hdr = OutPort   ( HeaderType  )

    # Components
    s.deser       = DeserializerRTL( phit_nbits, max_nblocks )
    s.in_hdr      = Wire( HeaderType )
    s.in_hdr_plen = Wire( PLenType   )

    s.in_hdr_plen //= getattr( s.in_hdr, plen_field_name )

    # Decode header plen on flit 0 (DeserializerRTL latches len on flit 0)
    @update
    def up_in_hdr():
      s.in_hdr @= s.recv.msg

    s.eff_plen = Wire( PLenType )
    if max_nbody < ( 1 << PLenType.nbits ) - 1:
      @update
      def up_eff_plen():
        if s.in_hdr_plen > max_nbody:
          s.eff_plen @= max_nbody
        else:
          s.eff_plen @= s.in_hdr_plen
    else:
      s.eff_plen //= s.in_hdr_plen

    if PLenType.nbits < LenType.nbits:
      @update
      def up_deser_len_zext():
        s.deser.len @= zext( s.eff_plen, LenType ) + LenType(1)
    elif PLenType.nbits == LenType.nbits:
      @update
      def up_deser_len_eq():
        s.deser.len @= s.eff_plen + LenType(1)
    else:
      @update
      def up_deser_len_trunc():
        s.deser.len @= trunc( s.eff_plen, LenType ) + LenType(1)

    # Unpack [header, payload] from deserializer output
    @update
    def up_unpack():
      s.send_hdr @= s.deser.send.msg[ 0 : phit_nbits ]
      s.send.msg @= s.deser.send.msg[ phit_nbits : phit_nbits + pld_nbits ]

    s.recv           //= s.deser.recv
    s.deser.send.val //= s.send.val
    s.deser.send.rdy //= s.send.rdy

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    return f'{s.recv}({s.deser.line_trace()}){s.send}'
