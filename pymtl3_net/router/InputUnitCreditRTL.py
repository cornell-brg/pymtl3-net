"""
==========================================================================
InputUnitCreditRTL.py
==========================================================================
An input unit with a credit-based interface.

Author : Yanghui Ou
  Date : June 22, 2019; Dec 6, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import SendIfcRTL
from pymtl3.stdlib.stream.queues import NormalQueueRTL

from pymtl3_net.ocnlib.ifcs.CreditIfc import CreditRecvIfcRTL

#-------------------------------------------------------------------------
# InputUnitCreditRTL
#-------------------------------------------------------------------------

class InputUnitCreditRTL( Component ):

  def construct( s, PacketType, QueueType=NormalQueueRTL,
                 vc=2, credit_line=2 ):
    assert vc >= 1, 'vc must be >= 1!'
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.vc = vc

    # Interface
    # FIXME: Implement ISLIP so that only one send interface is needed
    s.recv = CreditRecvIfcRTL( PacketType, vc=vc )
    s.send = [ SendIfcRTL( PacketType ) for _ in range( vc ) ]

    # Per-VC input queues
    s.buffers = [ QueueType( PacketType, num_entries=credit_line )
                  for _ in range( vc ) ]

    if vc == 1:
      s.buffers[0].recv.msg //= s.recv.msg
      s.buffers[0].recv.val //= s.recv.en
      s.buffers[0].send     //= s.send[0]

      @update
      def up_yum_1vc():
        s.recv.yum @= s.send[0].val & s.send[0].rdy

    else:
      for i in range( vc ):
        s.buffers[i].recv.msg //= s.recv.msg
        s.buffers[i].recv.val //= s.recv.en[i]
        s.buffers[i].send     //= s.send[i]

      @update
      def up_yum():
        for i in range( vc ):
          s.recv.yum[i] @= s.send[i].val & s.send[i].rdy

  def line_trace( s ):
    counts    = ','.join([ f'{s.buffers[i].count}' for i in range( s.vc ) ])
    out_trace = '|'.join([ f'{s.send[i]}'          for i in range( s.vc ) ])
    return f'{s.recv}({counts}){out_trace}'
