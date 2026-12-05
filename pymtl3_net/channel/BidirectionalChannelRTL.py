'''
==========================================================================
BidirectionalChannelRTL.py
==========================================================================
Bi-directional channel composed of two uni-directional channels with
latency-insensitive val/rdy stream interfaces.

Author : Yanghui Ou
  Date : July 28, 2020; Dec 5, 2026
'''
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL
from pymtl3.stdlib.stream.queues import NormalQueueRTL

from pymtl3_net.channel.ChannelRTL import ChannelRTL

#-------------------------------------------------------------------------
# BidirectionalChannelRTL
#-------------------------------------------------------------------------

class BidirectionalChannelRTL( Component ):

  def construct( s, PacketType, latency=[0, 0], QueueType=NormalQueueRTL ):

    if isinstance( latency, int ):
      lat = [ latency, latency ]
    else:
      lat = list( latency )
    assert len( lat ) == 2, \
      'BidirectionalChannelRTL requires 2 latencies (or an int)!'
    assert lat[0] >= 0 and lat[1] >= 0, 'Channel latency must be non-negative!'

    # Interface
    s.recv = [ RecvIfcRTL( PacketType ) for _ in range(2) ]
    s.send = [ SendIfcRTL( PacketType ) for _ in range(2) ]

    # Components
    s.chnl0 = ChannelRTL( PacketType, QueueType=QueueType, latency=lat[0] )
    s.chnl1 = ChannelRTL( PacketType, QueueType=QueueType, latency=lat[1] )

    # Connections
    s.recv[0] //= s.chnl0.recv
    s.send[0] //= s.chnl0.send
    s.recv[1] //= s.chnl1.recv
    s.send[1] //= s.chnl1.send

  def line_trace( s ):
    return f'{s.recv[0]}|{s.recv[1]}(){s.send[0]}|{s.send[1]}'
