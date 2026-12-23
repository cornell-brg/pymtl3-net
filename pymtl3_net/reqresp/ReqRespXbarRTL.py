"""
==========================================================================
ReqRespXbarRTL.py
==========================================================================
Request/Response crossbar network supporting both single-flit (`XbarRTL`)
and multi-flit (`XbarMflitRTL` + `PacketizerRTL`/`DepacketizerRTL`)
transport, and both unordered (`in_order=False`, `RemapTableRTL`) and
strict in-order (`in_order=True`, `ReorderBufferRTL`) response delivery.

Author : Yanghui Ou
  Date : Dec 23, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import MasterIfcRTL, MinionIfcRTL

from pymtl3_net.ocnlib.rtl import DepacketizerRTL, PacketizerRTL
from pymtl3_net.xbar.XbarMflitRTL import XbarMflitRTL
from pymtl3_net.xbar.XbarRTL import XbarRTL

from .dst_logic import DstLogicSingleResp
from .msg_types import mk_net_msg
from .ReqAdapterRTL import ReqAdapterRTL
from .RespAdapterRTL import RespAdapterRTL

_XBAR_HDR_CACHE = {}

#-------------------------------------------------------------------------
# _mk_xbar_hdr
#-------------------------------------------------------------------------

def _mk_xbar_hdr( phit_nbits, num_dsts, max_nbody ):
  dst_nbits  = 1 if num_dsts == 1 else clog2( num_dsts )
  plen_nbits = clog2( max_nbody + 1 )
  used_nbits = dst_nbits + plen_nbits
  assert phit_nbits >= used_nbits, (
    f'phit_nbits ({phit_nbits}) too narrow for xbar header '
    f'({dst_nbits}b dst + {plen_nbits}b plen)!'
  )

  key = ( phit_nbits, dst_nbits, plen_nbits )
  if key not in _XBAR_HDR_CACHE:
    fields = {
      'dst'  : mk_bits( dst_nbits  ),
      'plen' : mk_bits( plen_nbits ),
    }
    rem = phit_nbits - used_nbits
    if rem > 0:
      fields[ 'pad' ] = mk_bits( rem )
    name = f'ReqRespXbarHdr_{phit_nbits}_{dst_nbits}_{plen_nbits}'
    _XBAR_HDR_CACHE[ key ] = mk_bitstruct( name, fields )
  return _XBAR_HDR_CACHE[ key ]

#-------------------------------------------------------------------------
# ReqRespXbarRTL
#-------------------------------------------------------------------------

class ReqRespXbarRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, ReqType, RespType, num_requesters, num_responders,
                 max_req_in_flight=2, in_order=False,
                 DstLogicT=DstLogicSingleResp, phit_nbits=None ):
    assert num_requesters >= 1, 'num_requesters must be >= 1!'
    assert num_responders >= 1, 'num_responders must be >= 1!'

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

    # Transport: single-flit XbarRTL or multi-flit XbarMflitRTL
    if phit_nbits is None:
      NetReq  = mk_net_msg( ReqType,  num_responders )
      NetResp = mk_net_msg( RespType, num_requesters )

      s.req_net  = XbarRTL( NetReq,  num_requesters, num_responders )
      s.resp_net = XbarRTL( NetResp, num_responders, num_requesters )

      for i in range( num_requesters ):
        s.req_adapters[i].master.req  //= s.req_net.recv[i]
        s.req_adapters[i].master.resp //= s.resp_net.send[i]

      for j in range( num_responders ):
        s.resp_adapters[j].minion.req  //= s.req_net.send[j]
        s.resp_adapters[j].minion.resp //= s.resp_net.recv[j]

    else:
      req_nbody  = ( ReqType.nbits  + phit_nbits - 1 ) // phit_nbits
      resp_nbody = ( RespType.nbits + phit_nbits - 1 ) // phit_nbits
      ReqHdr     = _mk_xbar_hdr( phit_nbits, num_responders, req_nbody  )
      RespHdr    = _mk_xbar_hdr( phit_nbits, num_requesters, resp_nbody )

      s.req_net  = XbarMflitRTL( ReqHdr,  num_requesters, num_responders )
      s.resp_net = XbarMflitRTL( RespHdr, num_responders, num_requesters )

      s.req_pktzr    = [
        PacketizerRTL( ReqHdr, ReqType )
        for _ in range( num_requesters )
      ]
      s.req_depktzr  = [
        DepacketizerRTL( ReqHdr, ReqType )
        for _ in range( num_responders )
      ]
      s.resp_pktzr   = [
        PacketizerRTL( RespHdr, RespType )
        for _ in range( num_responders )
      ]
      s.resp_depktzr = [
        DepacketizerRTL( RespHdr, RespType )
        for _ in range( num_requesters )
      ]

      has_req_pad  = 'pad' in ReqHdr.__bitstruct_fields__
      has_resp_pad = 'pad' in RespHdr.__bitstruct_fields__

      for i in range( num_requesters ):
        req_m  = s.req_adapters[i].master
        r_pkt  = s.req_pktzr[i]
        s_dpkt = s.resp_depktzr[i]

        # Req injection: ReqAdapter -> Packetizer -> req_net
        req_m.req.val         //= r_pkt.recv.val
        req_m.req.rdy         //= r_pkt.recv.rdy
        req_m.req.msg.payload //= r_pkt.recv.msg
        req_m.req.msg.dst     //= r_pkt.recv_hdr.dst
        r_pkt.recv_hdr.plen   //= 0
        if has_req_pad:
          r_pkt.recv_hdr.pad  //= 0
        r_pkt.send            //= s.req_net.recv[i]

        # Resp ejection: resp_net -> Depacketizer -> ReqAdapter
        s.resp_net.send[i]  //= s_dpkt.recv
        s_dpkt.send.val     //= req_m.resp.val
        s_dpkt.send.rdy     //= req_m.resp.rdy
        s_dpkt.send.msg     //= req_m.resp.msg.payload
        s_dpkt.send_hdr.dst //= req_m.resp.msg.dst

      for j in range( num_responders ):
        resp_m = s.resp_adapters[j].minion
        r_dpkt = s.req_depktzr[j]
        s_pkt  = s.resp_pktzr[j]

        # Req ejection: req_net -> Depacketizer -> RespAdapter
        s.req_net.send[j]   //= r_dpkt.recv
        r_dpkt.send.val     //= resp_m.req.val
        r_dpkt.send.rdy     //= resp_m.req.rdy
        r_dpkt.send.msg     //= resp_m.req.msg.payload
        r_dpkt.send_hdr.dst //= resp_m.req.msg.dst

        # Resp injection: RespAdapter -> Packetizer -> resp_net
        resp_m.resp.val         //= s_pkt.recv.val
        resp_m.resp.rdy         //= s_pkt.recv.rdy
        resp_m.resp.msg.payload //= s_pkt.recv.msg
        resp_m.resp.msg.dst     //= s_pkt.recv_hdr.dst
        s_pkt.recv_hdr.plen     //= 0
        if has_resp_pad:
          s_pkt.recv_hdr.pad    //= 0
        s_pkt.send              //= s.resp_net.recv[j]

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    minion = ' || '.join([ f'{ifc}' for ifc in s.minion ])
    master = ' || '.join([ f'{ifc}' for ifc in s.master ])
    return f'{minion}(){master}'
