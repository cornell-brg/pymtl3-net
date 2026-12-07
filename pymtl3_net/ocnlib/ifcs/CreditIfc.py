"""
==========================================================================
CreditIfc.py
==========================================================================
Credit-based RTL interfaces and stream adapters.

Author : Yanghui Ou
  Date : June 10, 2019; Dec 6, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.basic_rtl import Encoder, Mux
from pymtl3.stdlib.basic_rtl.arbiters import RoundRobinArbiterEn
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL
from pymtl3.stdlib.stream.queues import BypassQueueRTL

from pymtl3_net.ocnlib.rtl import Counter

#-------------------------------------------------------------------------
# CreditRecvIfcRTL / CreditSendIfcRTL
#-------------------------------------------------------------------------
# Symmetric credit-based link interface:
# - en  : vc-bit one-hot/zero forward enable (bit i targets VC i)
# - msg : opaque payload (no vc_id field assumed inside MsgType)
# - yum : vc-bit credit return pulse (bit i returns 1 credit for VC i)

class CreditRecvIfcRTL( Interface ):

  def construct( s, MsgType, vc=1 ):
    assert vc >= 1, 'vc must be >= 1!'

    VCType    = mk_bits( vc )
    s.MsgType = MsgType
    s.vc      = vc

    s.en  = InPort ( VCType  )
    s.msg = InPort ( MsgType )
    s.yum = OutPort( VCType  )

  def __str__( s ):
    try:
      trace_len = s.trace_len
    except AttributeError:
      s.trace_len = len( str( s.MsgType() ) )
      trace_len   = s.trace_len
    en_str  = ''.join([ '*' if s.en [i] else '.' for i in range( s.vc ) ])
    yum_str = ''.join([ '$' if s.yum[i] else '.' for i in range( s.vc ) ])
    msg_str = ( f'{s.msg}'.ljust( trace_len ) if s.en > 0
                else ' '.ljust( trace_len ) )
    return f'{en_str}:{msg_str}:{yum_str}'

class CreditSendIfcRTL( Interface ):

  def construct( s, MsgType, vc=1 ):
    assert vc >= 1, 'vc must be >= 1!'

    VCType    = mk_bits( vc )
    s.MsgType = MsgType
    s.vc      = vc

    s.en  = OutPort( VCType  )
    s.msg = OutPort( MsgType )
    s.yum = InPort ( VCType  )

  def __str__( s ):
    try:
      trace_len = s.trace_len
    except AttributeError:
      s.trace_len = len( str( s.MsgType() ) )
      trace_len   = s.trace_len
    en_str  = ''.join([ '*' if s.en [i] else '.' for i in range( s.vc ) ])
    yum_str = ''.join([ '$' if s.yum[i] else '.' for i in range( s.vc ) ])
    msg_str = ( f'{s.msg}'.ljust( trace_len ) if s.en > 0
                else ' '.ljust( trace_len ) )
    return f'{en_str}:{msg_str}:{yum_str}'

#-------------------------------------------------------------------------
# RecvRTL2CreditSendRTL
#-------------------------------------------------------------------------
# Adapts per-VC val/rdy RecvIfcRTL streams to a multiplexed
# CreditSendIfcRTL with credit-gated round-robin arbitration.

class RecvRTL2CreditSendRTL( Component ):

  def construct( s, MsgType, vc=1, credit_line=1 ):
    assert vc >= 1, 'vc must be >= 1!'
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.MsgType  = MsgType
    s.vc       = vc
    CreditType = mk_bits( clog2( credit_line + 1 ) )

    # Interface
    s.recv = [ RecvIfcRTL( MsgType ) for _ in range( vc ) ]
    s.send = CreditSendIfcRTL( MsgType, vc )

    # Credit counters
    s.credit = [ Counter( CreditType, credit_line ) for _ in range( vc ) ]

    for i in range( vc ):
      s.credit[i].load       //= 0
      s.credit[i].load_value //= 0

    if vc == 1:
      s.send.msg       //= s.recv[0].msg
      s.credit[0].incr //= s.send.yum
      s.credit[0].decr //= s.send.en

      @update
      def up_rdy_1vc():
        s.recv[0].rdy @= s.credit[0].count > 0

      @update
      def up_en_1vc():
        s.send.en @= s.recv[0].val & s.recv[0].rdy

    else:
      s.arbiter = RoundRobinArbiterEn( nreqs=vc )
      s.encoder = Encoder( in_nbits=vc, out_nbits=clog2( vc ) )
      s.mux     = Mux( MsgType, vc )

      s.arbiter.grants //= s.encoder.in_
      s.arbiter.grants //= s.send.en
      s.encoder.out    //= s.mux.sel
      s.mux.out        //= s.send.msg

      for i in range( vc ):
        s.recv[i].msg    //= s.mux.in_[i]
        s.recv[i].rdy    //= s.arbiter.grants[i]
        s.credit[i].incr //= s.send.yum[i]
        s.credit[i].decr //= s.send.en[i]

      @update
      def up_arb_reqs():
        for i in range( vc ):
          s.arbiter.reqs[i] @= s.recv[i].val & ( s.credit[i].count > 0 )

      @update
      def up_arb_en():
        s.arbiter.en @= s.send.en > 0

  def line_trace( s ):
    in_trace = '|'.join([ f'{ifc}' for ifc in s.recv ])
    credits  = ','.join([ f'{c.count}' for c in s.credit ])
    return f'{in_trace}({credits}){s.send}'

#-------------------------------------------------------------------------
# CreditRecvRTL2SendRTL
#-------------------------------------------------------------------------
# Buffers incoming flits per VC from a CreditRecvIfcRTL and merges them
# onto a single val/rdy SendIfcRTL via round-robin arbitration.

class CreditRecvRTL2SendRTL( Component ):

  def construct( s, MsgType, vc=1, credit_line=1, QType=BypassQueueRTL ):
    assert vc >= 1, 'vc must be >= 1!'
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.MsgType = MsgType
    s.vc      = vc

    # Interface
    s.recv = CreditRecvIfcRTL( MsgType, vc )
    s.send = SendIfcRTL( MsgType )

    # Per-VC input queues
    s.buffers = [ QType( MsgType, num_entries=credit_line )
                  for _ in range( vc ) ]

    if vc == 1:
      s.buffers[0].recv.msg //= s.recv.msg
      s.buffers[0].recv.val //= s.recv.en
      s.buffers[0].send     //= s.send

      @update
      def up_yum_1vc():
        s.recv.yum @= s.send.val & s.send.rdy

    else:
      s.arbiter = RoundRobinArbiterEn( nreqs=vc )
      s.encoder = Encoder( in_nbits=vc, out_nbits=clog2( vc ) )
      s.mux     = Mux( MsgType, vc )

      s.arbiter.grants //= s.encoder.in_
      s.encoder.out    //= s.mux.sel
      s.mux.out        //= s.send.msg

      for i in range( vc ):
        s.buffers[i].recv.msg //= s.recv.msg
        s.buffers[i].recv.val //= s.recv.en[i]
        s.buffers[i].send.msg //= s.mux.in_[i]
        s.buffers[i].send.val //= s.arbiter.reqs[i]

      @update
      def up_send_val():
        s.send.val @= s.arbiter.grants > 0

      @update
      def up_arb_en():
        s.arbiter.en @= s.send.val & s.send.rdy

      @update
      def up_deq_and_yum():
        for i in range( vc ):
          s.buffers[i].send.rdy @= s.send.rdy & s.arbiter.grants[i]
          s.recv.yum[i]         @= (
            s.buffers[i].send.val & s.send.rdy & s.arbiter.grants[i]
          )

  def line_trace( s ):
    return f'{s.recv}(){s.send}'
