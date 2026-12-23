"""
==========================================================================
msg_types.py
==========================================================================
Canonical logical network message wrappers for req/resp adapters.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
from pymtl3 import *

_NET_MSG_CACHE = {}

#-------------------------------------------------------------------------
# mk_net_msg
#-------------------------------------------------------------------------
# Wraps a payload type with a flat logical destination ID (`dst`).
# Cached by `(PayloadType, num_dsts)` so adapters and networks share the
# exact same BitStruct class.

def mk_net_msg( PayloadType, num_dsts ):
  assert num_dsts >= 1, 'num_dsts must be >= 1!'
  key = ( PayloadType, num_dsts )
  if key not in _NET_MSG_CACHE:
    dst_nbits = 1 if num_dsts == 1 else clog2( num_dsts )
    cls_name  = f'ReqRespNetMsg_{num_dsts}_{PayloadType.__name__}'
    _NET_MSG_CACHE[ key ] = mk_bitstruct( cls_name, {
      'dst'     : mk_bits( dst_nbits ),
      'payload' : PayloadType,
    })
  return _NET_MSG_CACHE[ key ]
