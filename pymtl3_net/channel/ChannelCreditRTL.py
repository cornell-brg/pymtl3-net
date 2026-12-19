"""
==========================================================================
ChannelCreditRTL.py
==========================================================================
Pipelined credit-based channel for connecting VC routers.

Forward flits (en, msg) and backward credit returns (yum) are each
pipelined by `latency` flip-flop stages (0 = combinational passthrough).

Author : Yanghui Ou
  Date : Dec 18, 2026
"""
from pymtl3 import *

from pymtl3_net.ocnlib.ifcs.CreditIfc import (
  CreditRecvIfcRTL,
  CreditSendIfcRTL,
)
from pymtl3_net.ocnlib.ifcs.PhysicalDimension import PhysicalDimension

#-------------------------------------------------------------------------
# ChannelCreditRTL
#-------------------------------------------------------------------------

class ChannelCreditRTL( Component ):

  def construct( s, PacketType, vc=2, latency=0 ):
    assert vc >= 1, 'vc must be >= 1!'
    assert latency >= 0, 'latency must be >= 0!'

    # Constants
    s.dim     = PhysicalDimension()
    s.vc      = vc
    s.latency = latency
    VCType    = mk_bits( vc )

    # Interface
    s.recv = CreditRecvIfcRTL( PacketType, vc=vc )
    s.send = CreditSendIfcRTL( PacketType, vc=vc )

    if latency == 0:
      s.recv //= s.send

    elif latency == 1:
      s.en_r  = Wire( VCType     )
      s.msg_r = Wire( PacketType )
      s.yum_r = Wire( VCType     )

      @update_ff
      def up_pipe_1():
        if s.reset:
          s.en_r  <<= 0
          s.yum_r <<= 0
        else:
          s.en_r  <<= s.recv.en
          s.msg_r <<= s.recv.msg
          s.yum_r <<= s.send.yum

      s.send.en  //= s.en_r
      s.send.msg //= s.msg_r
      s.recv.yum //= s.yum_r

    else:
      s.en_r  = [ Wire( VCType     ) for _ in range( latency ) ]
      s.msg_r = [ Wire( PacketType ) for _ in range( latency ) ]
      s.yum_r = [ Wire( VCType     ) for _ in range( latency ) ]

      @update_ff
      def up_pipe():
        if s.reset:
          for i in range( latency ):
            s.en_r[i]  <<= 0
            s.yum_r[i] <<= 0
        else:
          s.en_r[0]  <<= s.recv.en
          s.msg_r[0] <<= s.recv.msg
          s.yum_r[0] <<= s.send.yum
          for i in range( 1, latency ):
            s.en_r[i]  <<= s.en_r [ i - 1 ]
            s.msg_r[i] <<= s.msg_r[ i - 1 ]
            s.yum_r[i] <<= s.yum_r[ i - 1 ]

      s.send.en  //= s.en_r [ latency - 1 ]
      s.send.msg //= s.msg_r[ latency - 1 ]
      s.recv.yum //= s.yum_r[ latency - 1 ]

  def line_trace( s ):
    return f'{s.recv}({s.latency}){s.send}'

  def elaborate_physical( s ):
    s.dim.w = 250
