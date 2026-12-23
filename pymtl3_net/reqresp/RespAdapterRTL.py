"""
==========================================================================
RespAdapterRTL.py
==========================================================================
Topology-agnostic responder-side adapter for Request/Response networks.

Strips logical network routing headers on incoming requests and extracts
the originating requester ID from the echoed `<tag_field>` on outgoing
responses to populate `minion.resp.msg.dst`. Purely structural (`//=`
only).

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import MasterIfcRTL, MinionIfcRTL

from pymtl3_net.ocnlib.utils.commons import get_field_type

from .msg_types import mk_net_msg

#-------------------------------------------------------------------------
# RespAdapterRTL
#-------------------------------------------------------------------------

class RespAdapterRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, ReqType, RespType, resp_id,
                 num_requesters, num_responders,
                 tag_field='opaque' ):
    assert num_requesters >= 1, 'num_requesters must be >= 1!'
    assert num_responders >= 1, 'num_responders must be >= 1!'
    assert 0 <= resp_id < num_responders, 'resp_id out of range!'

    TagType     = get_field_type( ReqType,  tag_field )
    RespTagType = get_field_type( RespType, tag_field )
    assert TagType == RespTagType, (
      f'{ReqType.__qualname__}.{tag_field} ({TagType}) != '
      f'{RespType.__qualname__}.{tag_field} ({RespTagType})!'
    )

    src_nbits = 0 if num_requesters == 1 else clog2( num_requesters )
    assert src_nbits <= TagType.nbits, (
      f'{tag_field} field of {RespType.__qualname__} has {TagType.nbits} '
      f'bits, but {src_nbits}b src_id needed!'
    )

    NetReq  = mk_net_msg( ReqType,  num_responders )
    NetResp = mk_net_msg( RespType, num_requesters )

    s.resp_id = resp_id

    # Interface
    s.minion = MinionIfcRTL( NetReq,  NetResp  )
    s.master = MasterIfcRTL( ReqType, RespType )

    # Request path: strip logical dst header
    s.master.req.val //= s.minion.req.val
    s.minion.req.rdy //= s.master.req.rdy
    s.master.req.msg //= s.minion.req.msg.payload

    # Response path: route back using src_id packed in echoed tag_field
    s.minion.resp.val         //= s.master.resp.val
    s.master.resp.rdy         //= s.minion.resp.rdy
    s.minion.resp.msg.payload //= s.master.resp.msg

    if src_nbits == 0:
      s.minion.resp.msg.dst //= 0
    else:
      s.resp_tag = Wire( TagType )
      connect( s.resp_tag, getattr( s.master.resp.msg, tag_field ) )
      s.minion.resp.msg.dst //= s.resp_tag[ 0 : src_nbits ]

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    return f'{s.minion}({s.resp_id}){s.master}'
