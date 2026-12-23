"""
==========================================================================
PacketizerRTL.py
==========================================================================
Multi-flit packetizer built on SerializerRTL.

Frames a wide payload (`Bits` or `BitStruct`) with a routing header into
a stream of `HeaderType.nbits`-wide phits: `[Header, body_0, ...]`.

- When `dynamic_len=False` (default), `PacketizerRTL` automatically
  stamps `plen = ceil(PayloadType.nbits / HeaderType.nbits)` into the
  transmitted header flit and emits `1 + max_nbody` flits.
- When `dynamic_len=True`, `PacketizerRTL` uses `recv_hdr.<plen_field>`
  (`0..max_nbody`) so short packets (including 0-body header-only
  packets) transmit without trailing padding flits.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.ocnlib.utils import get_plen_type

from .SerializerRTL import SerializerRTL

#-------------------------------------------------------------------------
# PacketizerRTL
#-------------------------------------------------------------------------

class PacketizerRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, HeaderType, PayloadType,
                 plen_field_name='plen', dynamic_len=False ):

    # Local parameters
    phit_nbits    = HeaderType.nbits
    pld_nbits     = PayloadType.nbits
    max_nbody     = ( pld_nbits + phit_nbits - 1 ) // phit_nbits
    max_nblocks   = 1 + max_nbody
    total_nbits   = max_nblocks * phit_nbits
    PLenType      = get_plen_type( HeaderType, plen_field_name )
    LenType       = mk_bits( clog2( max_nblocks + 1 ) )
    PhitType      = mk_bits( phit_nbits )
    PldBitsType   = mk_bits( pld_nbits )
    WideType      = mk_bits( total_nbits )

    assert ( 1 << PLenType.nbits ) - 1 >= max_nbody, \
      f'{HeaderType.__qualname__}.{plen_field_name} ({PLenType.nbits}b) ' \
      f'cannot represent max_nbody={max_nbody}!'

    s.HeaderType  = HeaderType
    s.PayloadType = PayloadType
    s.PhitType    = PhitType
    s.max_nbody   = max_nbody
    s.max_nblocks = max_nblocks

    # Interface
    s.recv     = RecvIfcRTL( PayloadType )
    s.recv_hdr = InPort    ( HeaderType  )
    s.send     = SendIfcRTL( PhitType    )

    # Components
    s.ser        = SerializerRTL( phit_nbits, max_nblocks )
    s.hdr_packed = Wire( HeaderType  )
    s.hdr_bits   = Wire( PhitType    )
    s.pld_bits   = Wire( PldBitsType )
    s.wide_msg   = Wire( WideType    )

    # Header plen stamping & serializer length
    if dynamic_len:
      s.recv_plen = Wire( PLenType )
      s.eff_plen  = Wire( PLenType )
      s.recv_plen //= getattr( s.recv_hdr, plen_field_name )

      if max_nbody < ( 1 << PLenType.nbits ) - 1:
        @update
        def up_eff_plen():
          if s.recv_plen > max_nbody:
            s.eff_plen @= max_nbody
          else:
            s.eff_plen @= s.recv_plen
      else:
        s.eff_plen //= s.recv_plen

      for fname in HeaderType.__bitstruct_fields__:
        if fname == plen_field_name:
          connect( getattr( s.hdr_packed, fname ), s.eff_plen )
        else:
          connect( getattr( s.hdr_packed, fname ),
                   getattr( s.recv_hdr,   fname ) )

      if PLenType.nbits < LenType.nbits:
        @update
        def up_ser_len_zext():
          s.ser.len @= zext( s.eff_plen, LenType ) + LenType(1)
      elif PLenType.nbits == LenType.nbits:
        @update
        def up_ser_len_eq():
          s.ser.len @= s.eff_plen + LenType(1)
      else:
        @update
        def up_ser_len_trunc():
          s.ser.len @= trunc( s.eff_plen, LenType ) + LenType(1)

    else:
      for fname in HeaderType.__bitstruct_fields__:
        if fname == plen_field_name:
          connect( getattr( s.hdr_packed, fname ), PLenType( max_nbody ) )
        else:
          connect( getattr( s.hdr_packed, fname ),
                   getattr( s.recv_hdr,   fname ) )

      s.ser.len //= LenType( max_nblocks )

    # Pack [header, payload] into serializer input
    @update
    def up_pack():
      s.hdr_bits @= s.hdr_packed
      s.pld_bits @= s.recv.msg
      s.wide_msg @= 0
      s.wide_msg[ 0 : phit_nbits ]                       @= s.hdr_bits
      s.wide_msg[ phit_nbits : phit_nbits + pld_nbits ]  @= s.pld_bits

    s.ser.recv.val //= s.recv.val
    s.ser.recv.rdy //= s.recv.rdy
    s.ser.recv.msg //= s.wide_msg
    s.ser.send     //= s.send

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    return f'{s.recv}({s.ser.line_trace()}){s.send}'
