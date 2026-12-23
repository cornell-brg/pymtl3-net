"""
==========================================================================
dst_logic.py
==========================================================================
Combinational destination-decoding helpers for ReqAdapterRTL.

Each destination-logic component implements the uniform 3-port interface:
  - `in_req    : InPort ( ReqType )`
  - `in_src_id : InPort ( SrcType )`
  - `out_dst   : OutPort( DstType )`

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
from pymtl3 import *

from pymtl3_net.ocnlib.utils.commons import get_field_type

#-------------------------------------------------------------------------
# DstLogicSingleResp
#-------------------------------------------------------------------------
# Routes all requests to responder 0 (default when num_responders == 1).

class DstLogicSingleResp( Component ):

  def construct( s, ReqType, SrcType, DstType ):
    s.in_req    = InPort ( ReqType )
    s.in_src_id = InPort ( SrcType )
    s.out_dst   = OutPort( DstType )

    s.out_dst //= 0

#-------------------------------------------------------------------------
# DstLogicAddrSlice
#-------------------------------------------------------------------------
# Interleaves requests across responders by slicing `DstType.nbits` bits
# starting at `lsb` from `in_req.<addr_field>` (e.g., `lsb=6` for 64-byte
# cacheline bank interleaving).

class DstLogicAddrSlice( Component ):

  def construct( s, ReqType, SrcType, DstType,
                 addr_field='addr', lsb=6 ):
    AddrType = get_field_type( ReqType, addr_field )
    assert lsb >= 0, 'lsb must be >= 0!'
    assert lsb + DstType.nbits <= AddrType.nbits, (
      f'{ReqType.__qualname__}.{addr_field} ({AddrType.nbits}b) too '
      f'narrow for slice [{lsb}:{lsb + DstType.nbits}]!'
    )

    s.in_req    = InPort ( ReqType )
    s.in_src_id = InPort ( SrcType )
    s.out_dst   = OutPort( DstType )

    s.addr_wire = Wire( AddrType )
    connect( s.addr_wire, getattr( s.in_req, addr_field ) )
    s.out_dst //= s.addr_wire[ lsb : lsb + DstType.nbits ]
