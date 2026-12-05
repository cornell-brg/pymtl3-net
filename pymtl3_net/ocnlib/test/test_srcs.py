'''
==========================================================================
test_srcs.py
==========================================================================
A collection of test sources for multi-flit packets.

Author : Yanghui Ou
  Date : Feb 2, 2020; Dec 5, 2026
'''
from collections import deque
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import SendIfcRTL


#-------------------------------------------------------------------------
# MflitPacketSourceCL
#-------------------------------------------------------------------------
# pkts                  : a list of MflitPacket objects.
# initial_delay         : number of cycles before sending the first flit.
# flit_interval_delay   : number of cycles between each flit in a packet.
# packet_interval_delay : number of cycles between each packet.

class MflitPacketSourceCL( Component ):

  def construct( s, Format, pkts, initial_delay=0, flit_interval_delay=0,
                 packet_interval_delay=0 ):

    # Interface

    PhitType = mk_bits( Format.nbits )
    s.send = CallerIfcCL( Type=PhitType )

    # Metadata

    s.pkts    = deque( pkts )
    s.cur_pkt = None
    s.count   = initial_delay
    s.f_delay = flit_interval_delay
    s.p_delay = packet_interval_delay

    # Update block

    @update_once
    def up_src_send():
      if s.count > 0:
        s.count -= 1
      elif not s.reset:
        # pop a packet to send
        if not s.cur_pkt and s.pkts:
          s.cur_pkt = s.pkts.popleft()
          assert not s.cur_pkt.empty()

        if s.send.rdy() and s.cur_pkt:
          s.send( s.cur_pkt.pop() )

          if s.cur_pkt.empty():
            s.cur_pkt = None
            s.count   = s.p_delay
          else:
            s.count   = s.f_delay

  def done( s ):
    return not s.pkts and not s.cur_pkt

  def line_trace( s ):
    return f'({s.count}){s.send}'


#-------------------------------------------------------------------------
# MflitPacketSourceRTL
#-------------------------------------------------------------------------
# Native val/rdy stream test source for multi-flit packets.
# Registered outputs guarantee send.val never depends combinationally on
# send.rdy.

class MflitPacketSourceRTL( Component ):

  def construct( s, Format, pkts, initial_delay=0, flit_interval_delay=0,
                 packet_interval_delay=0, cmp_fn=lambda a, b : a.flits == b.flits ):

    PhitType = mk_bits( Format.nbits )

    # Interface

    s.send = SendIfcRTL( PhitType )

    # Flatten packets into (flit, is_last_flit_of_pkt) pairs without
    # mutating caller-owned MflitPacket instances.

    s.flit_seq = []
    for pkt in pkts:
      assert len( pkt.flits ) > 0, \
        'MflitPacketSourceRTL received an empty packet!'
      last_i = len( pkt.flits ) - 1
      for idx, flit in enumerate( pkt.flits ):
        s.flit_seq.append( ( PhitType( flit ), idx == last_i ) )

    s.idx   = 0
    s.count = 0

    @update_ff
    def up_src():
      if s.reset:
        s.idx   = 0
        s.count = initial_delay
        s.send.val <<= 0
        s.send.msg <<= 0

      else:
        if s.send.val & s.send.rdy:
          _, is_last = s.flit_seq[ s.idx ]
          s.idx += 1
          s.count = packet_interval_delay if is_last else flit_interval_delay

        if s.count > 0:
          s.count -= 1
          s.send.val <<= 0

        else: # s.count == 0
          if s.idx < len( s.flit_seq ):
            s.send.val <<= 1
            s.send.msg <<= s.flit_seq[ s.idx ][0]
          else:
            s.send.val <<= 0

  def done( s ):
    return s.idx >= len( s.flit_seq )

  def line_trace( s ):
    return f'{s.send}'
