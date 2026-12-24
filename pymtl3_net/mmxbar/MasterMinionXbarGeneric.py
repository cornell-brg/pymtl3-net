"""
==========================================================================
MasterMinionXbarGeneric.py
==========================================================================
Backward-compatible wrapper around `ReqRespXbarRTL` for a generic
master-minion crossbar parameterized by:
  - type of request message
  - type of response message
  - number of requesters
  - number of responders
  - destination logic (if there are multiple responders)

Author : Yanghui Ou
  Date : Apr 15, 2020; Dec 23, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import MasterIfcRTL, MinionIfcRTL

from pymtl3_net.reqresp.ReqRespXbarRTL import ReqRespXbarRTL

from .adapters import DstLogicSingleResp

#-------------------------------------------------------------------------
# MasterMinionXbarGeneric
#-------------------------------------------------------------------------

class MasterMinionXbarGeneric( Component ):

  def construct( s, Req, Resp, num_requesters, num_responders,
                 max_req_in_flight=2, DstLogicT=DstLogicSingleResp ):

    # Interface
    s.minion = [ MinionIfcRTL( Req, Resp )
                 for _ in range( num_requesters ) ]
    s.master = [ MasterIfcRTL( Req, Resp )
                 for _ in range( num_responders ) ]

    # Delegate to ReqRespXbarRTL
    s.xbar = ReqRespXbarRTL(
      Req, Resp, num_requesters, num_responders,
      max_req_in_flight=max_req_in_flight,
      in_order=False,
      DstLogicT=DstLogicT,
    )

    for i in range( num_requesters ):
      s.minion[i] //= s.xbar.minion[i]
    for j in range( num_responders ):
      s.xbar.master[j] //= s.master[j]

  def line_trace( s ):
    return s.xbar.line_trace()
