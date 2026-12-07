"""
==========================================================================
OutputUnitCreditRTL.py
==========================================================================
An output unit with a credit-based interface.

Author : Yanghui Ou
  Date : June 22, 2019; Dec 6, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.basic_rtl import Encoder, Mux
from pymtl3.stdlib.basic_rtl.arbiters import RoundRobinArbiterEn
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL

from pymtl3_net.ocnlib.ifcs.CreditIfc import CreditSendIfcRTL
from pymtl3_net.ocnlib.rtl import Counter

#-------------------------------------------------------------------------
# OutputUnitCreditRTL
#-------------------------------------------------------------------------

class OutputUnitCreditRTL( Component ):

  def construct( s, MsgType, vc=2, credit_line=2 ):
    assert vc >= 1, 'vc must be >= 1!'
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.MsgType  = MsgType
    s.vc       = vc
    CreditType = mk_bits( clog2( credit_line + 1 ) )

    # Interface
    s.recv = [ RecvIfcRTL( MsgType ) for _ in range( vc ) ]
    s.send = CreditSendIfcRTL( MsgType, vc=vc )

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
