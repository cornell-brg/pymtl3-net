"""
==========================================================================
ReqRespTorusRTL.py
==========================================================================
Request/Response 2D torus network over a single physical 2-class (4-VC)
credit-based 2D torus (Class 0 = Req using dateline VCs {0, 1}; Class 1
= Resp using dateline VCs {2, 3}) for zero cyclic routing deadlock or
protocol deadlock without doubling router/link area.

- Single-flit (`phit_nbits=None`, default): uses `TorusNetworkCreditRTL`
  (single-stage credit-gated arbitration + out-of-band 2D dateline VC
  promotion and Y-to-X turn VC reset).
- Multi-flit (`phit_nbits=N`): uses `TorusNetworkMflitCreditRTL` paired
  with `PacketizerRTL` and `DepacketizerRTL` (asymmetric Req/Resp flit
  counts and packet-atomic dateline ejection supported automatically).
- Terminal placement defaults to colocated tiles (`0..ncols*nrows-1`),
  and supports arbitrary disjoint placements via `req_terminals` and
  `resp_terminals` tuples.
- Channel latency (`net.channels*.construct`, `latency=...`) and custom
  tag fields (`req_adapters*.construct`, `resp_adapters*.construct`,
  `tag_field=...`) stay configurable via `set_param`.

Author : Yanghui Ou
  Date : Dec 27, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import MasterIfcRTL, MinionIfcRTL

from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ocnlib.rtl import DepacketizerRTL, PacketizerRTL
from pymtl3_net.torusnet.TorusNetworkCreditRTL import TorusNetworkCreditRTL
from pymtl3_net.torusnet.TorusNetworkMflitCreditRTL import (
  TorusNetworkMflitCreditRTL,
)

from .dst_logic import DstLogicSingleResp
from .ReqAdapterRTL import ReqAdapterRTL
from .RespAdapterRTL import RespAdapterRTL

_TORUS_PKT_CACHE = {}
_TORUS_HDR_CACHE = {}

#-------------------------------------------------------------------------
# Cached packet / header builders
#-------------------------------------------------------------------------

def _mk_torus_sflit_pkt( XType, YType, pld_nbits ):
  key = ( XType.nbits, YType.nbits, pld_nbits )
  if key not in _TORUS_PKT_CACHE:
    name = f'ReqRespTorusPkt_{XType.nbits}_{YType.nbits}_{pld_nbits}'
    _TORUS_PKT_CACHE[ key ] = mk_bitstruct( name, {
      'dst_x'   : XType,
      'dst_y'   : YType,
      'payload' : mk_bits( pld_nbits ),
    })
  return _TORUS_PKT_CACHE[ key ]

def _mk_torus_mflit_hdr( phit_nbits, XType, YType, max_nbody ):
  plen_nbits = clog2( max_nbody + 1 )
  used_nbits = XType.nbits + YType.nbits + plen_nbits
  assert phit_nbits >= used_nbits, (
    f'phit_nbits ({phit_nbits}) too narrow for torus header '
    f'({XType.nbits}b dst_x + {YType.nbits}b dst_y + {plen_nbits}b plen)!'
  )

  key = ( phit_nbits, XType.nbits, YType.nbits, plen_nbits )
  if key not in _TORUS_HDR_CACHE:
    fields = {
      'dst_x' : XType,
      'dst_y' : YType,
      'plen'  : mk_bits( plen_nbits ),
    }
    rem = phit_nbits - used_nbits
    if rem > 0:
      fields[ 'pad' ] = mk_bits( rem )
    name = (
      f'ReqRespTorusHdr_{phit_nbits}_{XType.nbits}_'
      f'{YType.nbits}_{plen_nbits}'
    )
    _TORUS_HDR_CACHE[ key ] = mk_bitstruct( name, fields )
  return _TORUS_HDR_CACHE[ key ]

#-------------------------------------------------------------------------
# ReqRespTorusRTL
#-------------------------------------------------------------------------

class ReqRespTorusRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, ReqType, RespType, ncols=2, nrows=2,
                 req_terminals=None, resp_terminals=None,
                 max_req_in_flight=2, in_order=False,
                 DstLogicT=DstLogicSingleResp,
                 phit_nbits=None, credit_line=2 ):
    assert ncols >= 2 and nrows >= 2, 'Torus dimensions must be >= 2!'
    nterminals = ncols * nrows

    if req_terminals is None:
      req_terminals = tuple( range( nterminals ) )
    else:
      req_terminals = tuple( req_terminals )

    if resp_terminals is None:
      resp_terminals = tuple( range( nterminals ) )
    else:
      resp_terminals = tuple( resp_terminals )

    num_requesters = len( req_terminals  )
    num_responders = len( resp_terminals )
    assert num_requesters >= 1, 'req_terminals must be non-empty!'
    assert num_responders >= 1, 'resp_terminals must be non-empty!'
    assert len( set( req_terminals  ) ) == num_requesters, \
      'req_terminals must not contain duplicates!'
    assert len( set( resp_terminals ) ) == num_responders, \
      'resp_terminals must not contain duplicates!'
    assert all( 0 <= t < nterminals for t in req_terminals  ), \
      'req_terminals out of range!'
    assert all( 0 <= t < nterminals for t in resp_terminals ), \
      'resp_terminals out of range!'

    MeshPos = mk_mesh_pos( ncols, nrows )
    XType   = MeshPos.get_field_type( 'pos_x' )
    YType   = MeshPos.get_field_type( 'pos_y' )

    # Interface
    s.minion = [ MinionIfcRTL( ReqType, RespType )
                 for _ in range( num_requesters ) ]
    s.master = [ MasterIfcRTL( ReqType, RespType )
                 for _ in range( num_responders ) ]

    # Protocol adapters (tag_field overridable via set_param)
    s.req_adapters = [
      ReqAdapterRTL( ReqType, RespType, i,
                     num_requesters, num_responders,
                     max_req_in_flight=max_req_in_flight,
                     in_order=in_order, DstLogicT=DstLogicT )
      for i in range( num_requesters )
    ]

    s.resp_adapters = [
      RespAdapterRTL( ReqType, RespType, j,
                      num_requesters, num_responders )
      for j in range( num_responders )
    ]

    for i in range( num_requesters ):
      s.req_adapters[i].minion //= s.minion[i]
    for j in range( num_responders ):
      s.resp_adapters[j].master //= s.master[j]

    # Logical-ID -> (x, y) coordinate LUTs
    s.resp_x_lut = [ Wire( XType ) for _ in range( num_responders ) ]
    s.resp_y_lut = [ Wire( YType ) for _ in range( num_responders ) ]
    for j, t in enumerate( resp_terminals ):
      s.resp_x_lut[j] //= XType( t %  ncols )
      s.resp_y_lut[j] //= YType( t // ncols )

    s.req_x_lut = [ Wire( XType ) for _ in range( num_requesters ) ]
    s.req_y_lut = [ Wire( YType ) for _ in range( num_requesters ) ]
    for i, t in enumerate( req_terminals ):
      s.req_x_lut[i] //= XType( t %  ncols )
      s.req_y_lut[i] //= YType( t // ncols )

    s.req_dst_x  = [ Wire( XType ) for _ in range( num_requesters ) ]
    s.req_dst_y  = [ Wire( YType ) for _ in range( num_requesters ) ]
    s.resp_dst_x = [ Wire( XType ) for _ in range( num_responders ) ]
    s.resp_dst_y = [ Wire( YType ) for _ in range( num_responders ) ]

    @update
    def up_coord_luts():
      for i in range( num_requesters ):
        s.req_dst_x[i] @= 0
        s.req_dst_y[i] @= 0
        for j in range( num_responders ):
          if s.req_adapters[i].master.req.msg.dst == j:
            s.req_dst_x[i] @= s.resp_x_lut[j]
            s.req_dst_y[i] @= s.resp_y_lut[j]

      for j in range( num_responders ):
        s.resp_dst_x[j] @= 0
        s.resp_dst_y[j] @= 0
        for i in range( num_requesters ):
          if s.resp_adapters[j].minion.resp.msg.dst == i:
            s.resp_dst_x[j] @= s.req_x_lut[i]
            s.resp_dst_y[j] @= s.req_y_lut[i]

    # Single physical 2-class (4-VC) credit 2D torus: Req = 0, Resp = 1
    if phit_nbits is None:
      pld_nbits    = max( ReqType.nbits, RespType.nbits )
      TorusPktType = _mk_torus_sflit_pkt( XType, YType, pld_nbits )
      PldBitsT     = mk_bits( pld_nbits      )
      ReqBitsT     = mk_bits( ReqType.nbits  )
      RespBitsT    = mk_bits( RespType.nbits )

      s.net = TorusNetworkCreditRTL(
        TorusPktType, MeshPos, ncols=ncols, nrows=nrows,
        num_classes=2, credit_line=credit_line,
      )

      s.req_in_bits   = [ Wire( ReqBitsT  ) for _ in range( num_requesters ) ]
      s.resp_in_bits  = [ Wire( RespBitsT ) for _ in range( num_responders ) ]
      s.req_in_pld    = [ Wire( PldBitsT  ) for _ in range( num_requesters ) ]
      s.resp_in_pld   = [ Wire( PldBitsT  ) for _ in range( num_responders ) ]
      s.req_out_bits  = [ Wire( ReqBitsT  ) for _ in range( num_responders ) ]
      s.resp_out_bits = [ Wire( RespBitsT ) for _ in range( num_requesters ) ]

      for i, t in enumerate( req_terminals ):
        req_m = s.req_adapters[i].master

        # Class 0 injection (Req)
        req_m.req.val   //= s.net.recv[t][0].val
        req_m.req.rdy   //= s.net.recv[t][0].rdy
        s.req_dst_x[i]  //= s.net.recv[t][0].msg.dst_x
        s.req_dst_y[i]  //= s.net.recv[t][0].msg.dst_y
        s.req_in_pld[i] //= s.net.recv[t][0].msg.payload

        # Class 1 ejection (Resp)
        s.net.send[t][1].val //= req_m.resp.val
        s.net.send[t][1].rdy //= req_m.resp.rdy
        req_m.resp.msg.dst   //= 0
        s.resp_out_bits[i]   //= (
          s.net.send[t][1].msg.payload[ 0 : RespType.nbits ]
        )

      for j, t in enumerate( resp_terminals ):
        resp_m = s.resp_adapters[j].minion

        # Class 0 ejection (Req)
        s.net.send[t][0].val //= resp_m.req.val
        s.net.send[t][0].rdy //= resp_m.req.rdy
        resp_m.req.msg.dst   //= 0
        s.req_out_bits[j]    //= (
          s.net.send[t][0].msg.payload[ 0 : ReqType.nbits ]
        )

        # Class 1 injection (Resp)
        resp_m.resp.val  //= s.net.recv[t][1].val
        resp_m.resp.rdy  //= s.net.recv[t][1].rdy
        s.resp_dst_x[j]  //= s.net.recv[t][1].msg.dst_x
        s.resp_dst_y[j]  //= s.net.recv[t][1].msg.dst_y
        s.resp_in_pld[j] //= s.net.recv[t][1].msg.payload

      @update
      def up_bitstruct_conv():
        for i in range( num_requesters ):
          s.req_in_bits[i] @= s.req_adapters[i].master.req.msg.payload
          s.req_in_pld[i]  @= 0
          s.req_in_pld[i][ 0 : ReqType.nbits ]      @= s.req_in_bits[i]
          s.req_adapters[i].master.resp.msg.payload @= s.resp_out_bits[i]
        for j in range( num_responders ):
          s.resp_in_bits[j] @= s.resp_adapters[j].minion.resp.msg.payload
          s.resp_in_pld[j]  @= 0
          s.resp_in_pld[j][ 0 : RespType.nbits ]    @= s.resp_in_bits[j]
          s.resp_adapters[j].minion.req.msg.payload @= s.req_out_bits[j]

      # Ground unused terminal/class ports
      req_set  = set( req_terminals  )
      resp_set = set( resp_terminals )
      for t in range( nterminals ):
        if t not in req_set:
          s.net.recv[t][0].val //= 0
          s.net.recv[t][0].msg //= TorusPktType()
          s.net.send[t][1].rdy //= 0
        if t not in resp_set:
          s.net.send[t][0].rdy //= 0
          s.net.recv[t][1].val //= 0
          s.net.recv[t][1].msg //= TorusPktType()

    else:
      max_pld   = max( ReqType.nbits, RespType.nbits )
      max_nbody = ( max_pld + phit_nbits - 1 ) // phit_nbits
      TorusHdr  = _mk_torus_mflit_hdr( phit_nbits, XType, YType, max_nbody )
      has_pad   = 'pad' in TorusHdr.__bitstruct_fields__

      s.net = TorusNetworkMflitCreditRTL(
        TorusHdr, MeshPos, ncols=ncols, nrows=nrows,
        num_classes=2, credit_line=credit_line,
      )

      s.req_pktzr    = [
        PacketizerRTL( TorusHdr, ReqType )
        for _ in range( num_requesters )
      ]
      s.req_depktzr  = [
        DepacketizerRTL( TorusHdr, ReqType )
        for _ in range( num_responders )
      ]
      s.resp_pktzr   = [
        PacketizerRTL( TorusHdr, RespType )
        for _ in range( num_responders )
      ]
      s.resp_depktzr = [
        DepacketizerRTL( TorusHdr, RespType )
        for _ in range( num_requesters )
      ]

      for i, t in enumerate( req_terminals ):
        req_m  = s.req_adapters[i].master
        r_pkt  = s.req_pktzr[i]
        s_dpkt = s.resp_depktzr[i]

        # Class 0 injection (Req -> Packetizer -> net.recv[t][0])
        req_m.req.val         //= r_pkt.recv.val
        req_m.req.rdy         //= r_pkt.recv.rdy
        req_m.req.msg.payload //= r_pkt.recv.msg
        s.req_dst_x[i]        //= r_pkt.recv_hdr.dst_x
        s.req_dst_y[i]        //= r_pkt.recv_hdr.dst_y
        r_pkt.recv_hdr.plen   //= 0
        if has_pad:
          r_pkt.recv_hdr.pad  //= 0
        r_pkt.send            //= s.net.recv[t][0]

        # Class 1 ejection (net.send[t][1] -> Depacketizer -> ReqAdapter)
        s.net.send[t][1]   //= s_dpkt.recv
        s_dpkt.send.val    //= req_m.resp.val
        s_dpkt.send.rdy    //= req_m.resp.rdy
        s_dpkt.send.msg    //= req_m.resp.msg.payload
        req_m.resp.msg.dst //= 0

      for j, t in enumerate( resp_terminals ):
        resp_m = s.resp_adapters[j].minion
        r_dpkt = s.req_depktzr[j]
        s_pkt  = s.resp_pktzr[j]

        # Class 0 ejection (net.send[t][0] -> Depacketizer -> RespAdapter)
        s.net.send[t][0]   //= r_dpkt.recv
        r_dpkt.send.val    //= resp_m.req.val
        r_dpkt.send.rdy    //= resp_m.req.rdy
        r_dpkt.send.msg    //= resp_m.req.msg.payload
        resp_m.req.msg.dst //= 0

        # Class 1 injection (Resp -> Packetizer -> net.recv[t][1])
        resp_m.resp.val         //= s_pkt.recv.val
        resp_m.resp.rdy         //= s_pkt.recv.rdy
        resp_m.resp.msg.payload //= s_pkt.recv.msg
        s.resp_dst_x[j]         //= s_pkt.recv_hdr.dst_x
        s.resp_dst_y[j]         //= s_pkt.recv_hdr.dst_y
        s_pkt.recv_hdr.plen     //= 0
        if has_pad:
          s_pkt.recv_hdr.pad    //= 0
        s_pkt.send              //= s.net.recv[t][1]

      # Ground unused terminal/class ports
      req_set  = set( req_terminals  )
      resp_set = set( resp_terminals )
      for t in range( nterminals ):
        if t not in req_set:
          s.net.recv[t][0].val //= 0
          s.net.recv[t][0].msg //= 0
          s.net.send[t][1].rdy //= 0
        if t not in resp_set:
          s.net.send[t][0].rdy //= 0
          s.net.recv[t][1].val //= 0
          s.net.recv[t][1].msg //= 0

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    minion = ' || '.join([ f'{ifc}' for ifc in s.minion ])
    master = ' || '.join([ f'{ifc}' for ifc in s.master ])
    return f'{minion}(){master}'
