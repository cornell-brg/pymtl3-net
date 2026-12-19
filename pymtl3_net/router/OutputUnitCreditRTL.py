"""
==========================================================================
OutputUnitCreditRTL.py
==========================================================================
An output unit with a credit-based interface.

Maintains per-VC credit counters and exposes `has_credit` so upstream
switch arbitration can qualify requests before granting (zero internal
arbiter or data mux, and no vc_id field assumed inside MsgType).

Author : Yanghui Ou
  Date : June 22, 2019; Dec 6, 2026
"""
from pymtl3 import *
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
    VCType     = mk_bits( vc )
    CreditType = mk_bits( clog2( credit_line + 1 ) )

    # Interface
    s.recv       = RecvIfcRTL( MsgType )
    s.vc_en      = InPort ( VCType )
    s.has_credit = OutPort( VCType )
    s.send       = CreditSendIfcRTL( MsgType, vc=vc )

    # Credit counters
    s.credit = [ Counter( CreditType, credit_line ) for _ in range( vc ) ]

    s.send.msg //= s.recv.msg

    for i in range( vc ):
      s.credit[i].load       //= 0
      s.credit[i].load_value //= 0

    if vc == 1:
      s.credit[0].incr //= s.send.yum
      s.credit[0].decr //= s.send.en

      @update
      def up_has_credit_1vc():
        s.has_credit @= s.credit[0].count > 0

      @update
      def up_credit_send_1vc():
        s.recv.rdy @= s.vc_en & s.has_credit
        s.send.en  @= s.recv.val & s.recv.rdy

    else:
      for i in range( vc ):
        s.credit[i].incr //= s.send.yum[i]
        s.credit[i].decr //= s.send.en[i]

      @update
      def up_has_credit():
        for i in range( vc ):
          s.has_credit[i] @= s.credit[i].count > 0

      @update
      def up_credit_send():
        s.recv.rdy @= ( s.vc_en & s.has_credit ) > 0
        for i in range( vc ):
          s.send.en[i] @= s.recv.val & s.vc_en[i] & s.has_credit[i]

  def line_trace( s ):
    credits = ','.join([ f'{c.count}' for c in s.credit ])
    return f'{s.recv}({credits}){s.send}'
