"""
==========================================================================
OutputUnitRTL.py
==========================================================================
RTL implementation of OutputUnit with val/rdy stream interface.

Author : Yanghui Ou, Cheng Tan
  Date : Feb 28, 2019; Dec 5, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL
from pymtl3.stdlib.stream.queues import NormalQueueRTL

class OutputUnitRTL( Component ):
  def construct( s, PacketType, QueueType=None, num_entries=2,
                 data_gating=False ):

    # Local parameter
    gating_out = PacketType()

    # Interface
    s.recv = RecvIfcRTL( PacketType )
    s.send = SendIfcRTL( PacketType )

    s.QueueType   = QueueType
    s.data_gating = data_gating

    #---------------------------------------------------------------------
    # If a queue type is assigned
    #---------------------------------------------------------------------

    if s.QueueType is not None:

      # Component
      s.queue = QueueType( PacketType, num_entries=num_entries )

      # Connections
      s.recv //= s.queue.recv
      if data_gating:
        s.send.val       //= s.queue.send.val
        s.queue.send.rdy //= s.send.rdy

        @update
        def up_gate_msg():
          s.send.msg @= s.queue.send.msg if s.send.val else gating_out
      else:
        s.queue.send //= s.send

    #---------------------------------------------------------------------
    # No output queue
    #---------------------------------------------------------------------

    else:

      if data_gating:
        s.send.val //= s.recv.val
        s.recv.rdy //= s.send.rdy
        s.send.msg //= lambda: s.recv.msg if s.send.val else gating_out
      else:
        s.send //= s.recv

  def line_trace( s ):
    if s.QueueType is not None:
      return "{}({}){}".format( s.recv, s.queue.count, s.send )
    else:
      return "{}(0){}".format( s.recv, s.send )

