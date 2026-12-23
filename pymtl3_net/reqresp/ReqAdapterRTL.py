"""
==========================================================================
ReqAdapterRTL.py
==========================================================================
Topology-agnostic requester-side adapter for Request/Response networks.

Bridges a requester's `MinionIfcRTL(ReqType, RespType)` to canonical
logical network messages `MasterIfcRTL(NetReq, NetResp)`:
  - Rewrites `<tag_field>` in flight to `{req_id, slot_idx}` so
    `RespAdapterRTL` can route responses back and `ReqAdapterRTL` can
    restore the requester's original tag.
  - Supports both unordered tag-matched mode (`in_order=False`, using
    `RemapTableRTL`) and strict FIFO response ordering (`in_order=True`,
    using pre-allocated `ReorderBufferRTL` for zero reorder deadlock).
  - Uses `0` tag bits for `req_id` when `num_requesters == 1` and `0`
    bits for `slot_idx` when `max_req_in_flight == 1`.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import MasterIfcRTL, MinionIfcRTL

from pymtl3_net.ocnlib.utils.commons import get_field_type

from .dst_logic import DstLogicSingleResp
from .msg_types import mk_net_msg
from .RemapTableRTL import RemapTableRTL
from .ReorderBufferRTL import ReorderBufferRTL

#-------------------------------------------------------------------------
# ReqAdapterRTL
#-------------------------------------------------------------------------

class ReqAdapterRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, ReqType, RespType, req_id,
                 num_requesters, num_responders,
                 max_req_in_flight=2, in_order=False,
                 DstLogicT=DstLogicSingleResp,
                 tag_field='opaque' ):
    assert num_requesters >= 1, 'num_requesters must be >= 1!'
    assert num_responders >= 1, 'num_responders must be >= 1!'
    assert 0 <= req_id < num_requesters, 'req_id out of range!'
    assert max_req_in_flight >= 1, 'max_req_in_flight must be >= 1!'

    TagType     = get_field_type( ReqType,  tag_field )
    RespTagType = get_field_type( RespType, tag_field )
    assert TagType == RespTagType, (
      f'{ReqType.__qualname__}.{tag_field} ({TagType}) != '
      f'{RespType.__qualname__}.{tag_field} ({RespTagType})!'
    )

    src_nbits = 0 if num_requesters == 1 else clog2( num_requesters )
    idx_nbits = 0 if max_req_in_flight == 1 else clog2( max_req_in_flight )

    assert src_nbits + idx_nbits <= TagType.nbits, (
      f'{tag_field} field of {ReqType.__qualname__} has {TagType.nbits} '
      f'bits, but {src_nbits}b src_id + {idx_nbits}b slot_idx needed!'
    )

    dst_nbits = 1 if num_responders == 1 else clog2( num_responders )
    SrcType   = Bits1 if num_requesters == 1 else mk_bits( src_nbits )
    DstType   = mk_bits( dst_nbits )
    IdxType   = Bits1 if max_req_in_flight == 1 else mk_bits( idx_nbits )

    NetReq  = mk_net_msg( ReqType,  num_responders )
    NetResp = mk_net_msg( RespType, num_requesters )

    s.in_order = in_order

    # Interface
    s.minion = MinionIfcRTL( ReqType, RespType )
    s.master = MasterIfcRTL( NetReq,  NetResp  )

    # Destination logic
    s.dst_logic = DstLogicT( ReqType, SrcType, DstType )
    s.dst_logic.in_req    //= s.minion.req.msg
    s.dst_logic.in_src_id //= SrcType( req_id )

    # Tag wires
    s.req_orig_tag  = Wire( TagType  )
    s.packed_tag    = Wire( TagType  )
    s.resp_in_tag   = Wire( TagType  )
    s.restored_tag  = Wire( TagType  )
    s.alloc_idx     = Wire( IdxType  )
    s.alloc_rdy     = Wire( Bits1    )
    s.resp_slot_idx = Wire( IdxType  )
    s.resp_out_pld  = Wire( RespType )

    connect( s.req_orig_tag, getattr( s.minion.req.msg, tag_field ) )
    connect( s.resp_in_tag,  getattr( s.master.resp.msg.payload, tag_field ) )

    # Extract slot index from returning response tag
    if idx_nbits == 0:
      s.resp_slot_idx //= 0
    else:
      s.resp_slot_idx //= s.resp_in_tag[ src_nbits : src_nbits + idx_nbits ]

    # Tracker: ReorderBufferRTL (in-order) or RemapTableRTL (unordered)
    if in_order:
      s.rob = ReorderBufferRTL( TagType, RespType, max_req_in_flight )
      s.rob.alloc.en   //= lambda: s.minion.req.val & s.minion.req.rdy
      s.rob.alloc.msg  //= s.req_orig_tag
      s.alloc_rdy      //= s.rob.alloc.rdy
      s.alloc_idx      //= s.rob.alloc.ret

      s.rob.fill.val   //= s.master.resp.val
      s.rob.fill.rdy   //= s.master.resp.rdy
      s.rob.fill.msg   //= s.master.resp.msg.payload
      s.rob.fill_idx   //= s.resp_slot_idx

      s.rob.retire.val //= s.minion.resp.val
      s.rob.retire.rdy //= s.minion.resp.rdy
      s.resp_out_pld   //= s.rob.retire.msg
      s.restored_tag   //= s.rob.retire_tag

    else:
      s.remap_table = RemapTableRTL( TagType, max_req_in_flight )
      s.remap_table.alloc.en    //= lambda: (
        s.minion.req.val & s.minion.req.rdy
      )
      s.remap_table.alloc.msg   //= s.req_orig_tag
      s.alloc_rdy               //= s.remap_table.alloc.rdy
      s.alloc_idx               //= s.remap_table.alloc.ret

      s.remap_table.dealloc.en  //= lambda: (
        s.minion.resp.val & s.minion.resp.rdy
      )
      s.remap_table.dealloc.msg //= s.resp_slot_idx
      s.minion.resp.val         //= lambda: (
        s.master.resp.val & s.remap_table.dealloc.rdy
      )
      s.master.resp.rdy         //= s.minion.resp.rdy
      s.resp_out_pld            //= s.master.resp.msg.payload
      s.restored_tag            //= s.remap_table.dealloc.ret

    # Request handshake (strict val/rdy: val independent of rdy)
    s.minion.req.rdy //= lambda: s.alloc_rdy & s.master.req.rdy
    s.master.req.val //= lambda: s.minion.req.val & s.alloc_rdy

    # Pack {req_id, slot_idx} into in-flight tag field
    if src_nbits == 0 and idx_nbits == 0:
      s.packed_tag //= 0
    elif src_nbits == 0:
      @update
      def up_pack_tag_idx():
        s.packed_tag                  @= 0
        s.packed_tag[ 0 : idx_nbits ] @= s.alloc_idx
    elif idx_nbits == 0:
      @update
      def up_pack_tag_src():
        s.packed_tag                  @= 0
        s.packed_tag[ 0 : src_nbits ] @= req_id
    else:
      @update
      def up_pack_tag():
        s.packed_tag @= 0
        s.packed_tag[ 0 : src_nbits ]                     @= req_id
        s.packed_tag[ src_nbits : src_nbits + idx_nbits ] @= s.alloc_idx

    # Structural request & response payload field forwarding
    s.master.req.msg.dst //= s.dst_logic.out_dst
    for fname in ReqType.__bitstruct_fields__:
      if fname == tag_field:
        connect( getattr( s.master.req.msg.payload, fname ), s.packed_tag )
      else:
        connect( getattr( s.master.req.msg.payload, fname ),
                 getattr( s.minion.req.msg,         fname ) )

    for fname in RespType.__bitstruct_fields__:
      if fname == tag_field:
        connect( getattr( s.minion.resp.msg, fname ), s.restored_tag )
      else:
        connect( getattr( s.minion.resp.msg, fname ),
                 getattr( s.resp_out_pld,    fname ) )

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    trk = s.rob.line_trace() if s.in_order else s.remap_table.line_trace()
    return f'{s.minion}({trk}){s.master}'
