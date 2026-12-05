'''
==========================================================================
test_sinks.py
==========================================================================
A collection of test sinks for multi-flit packets.

Author : Yanghui Ou
  Date : Feb 3, 2020; Dec 5, 2026
'''
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL

from ..packets import MflitPacket as Packet

class PyMTLMflitTestSinkError( Exception ):
  pass

#-------------------------------------------------------------------------
# MflitPacketSinkCL
#-------------------------------------------------------------------------

class MflitPacketSinkCL( Component ):

  def construct( s, Format, pkts, initial_delay=0, flit_interval_delay=0,
                 packet_interval_delay = 0,
                 cmp_fn                = lambda a, b : a.flits == b.flits,
                 plen_field_name       = None ):

    s.PhitType   = mk_bits( Format.nbits )
    s.recv.Type  = s.PhitType
    s.Format     = Format
    s.plen_fname = (
      plen_field_name if plen_field_name is not None else
      pkts[0].plen_fname if len( pkts ) > 0 else 'plen'
    )

    s.cur_pkt  = Packet( Format, plen_field_name=s.plen_fname )
    s.ref_pkts = list( pkts )
    s.count    = initial_delay

    s.cmp_fn    = cmp_fn
    s.error_msg = ''

    s.all_received = False
    s.done_flag    = False
    s.recv_called  = False

    @update_once
    def up_sink_count():
      # Raise exception at the start of next cycle so that the errored
      # line trace gets printed out
      if s.error_msg:
        raise PyMTLMflitTestSinkError( s.error_msg )

      # Tick one more cycle after message is received so that the
      # exception gets thrown
      if s.all_received:
        s.done_flag = True

      if len( s.ref_pkts ) == 0:
        s.all_received = True

      # If recv was called in previous cycle
      if s.recv_called:
        if s.cur_pkt.empty():
          s.count = packet_interval_delay
        else:
          s.count = flit_interval_delay

      elif s.count != 0:
        s.count -= 1

      else:
        s.count = 0

      s.recv_called = False

    # Constraints

    s.add_constraints(
      U( up_sink_count ) < M( s.recv     ),
      U( up_sink_count ) < M( s.recv.rdy ),
    )

  @non_blocking( lambda s: s.count == 0 )
  def recv( s, flit ):
    assert s.count == 0
    s.recv_called = True

    # Received more packets than expected
    if len( s.ref_pkts ) == 0:
      s.error_msg = (
        f'Test sink {s} received more flits than expected!\n'
        f'Received : {flit}'
      )
      return

    # Assemble packet
    s.cur_pkt.add( s.PhitType( flit ) )

    # If a packet is assembled, check if it exists in the reference
    if s.cur_pkt.full():

      # Check
      flag = False
      for i, pkt in enumerate( s.ref_pkts ):
        if s.cmp_fn( s.cur_pkt, pkt ):
          flag = True
          s.ref_pkts.pop( i )
          break

      if not flag:
        s.error_msg = (
          f'Test sink {s} received unexpected packet!\n'
          f'Received : {s.cur_pkt.flits}\n'
          f'Expecting: {[ p.flits for p in s.ref_pkts ]}'
        )

      # Reset current packet to empty
      s.cur_pkt = Packet( s.Format, plen_field_name=s.plen_fname )

  def done( s ):
    return s.done_flag

  def line_trace( s ):
    return f'{s.recv}({s.count})'

#-------------------------------------------------------------------------
# MflitPacketSinkRTL
#-------------------------------------------------------------------------
# Native val/rdy stream test sink for multi-flit packets.
# Registered recv.rdy guarantees zero combinational val <-> rdy coupling.

class MflitPacketSinkRTL( Component ):

  def construct( s, Format, pkts, initial_delay=0, flit_interval_delay=0,
                 packet_interval_delay = 0,
                 cmp_fn                = lambda a, b : a.flits == b.flits,
                 plen_field_name       = None ):

    s.PhitType   = mk_bits( Format.nbits )
    s.Format     = Format
    s.plen_fname = (
      plen_field_name if plen_field_name is not None else
      pkts[0].plen_fname if len( pkts ) > 0 else 'plen'
    )

    # Interface

    s.recv = RecvIfcRTL( s.PhitType )

    # State

    s.orig_pkts    = list( pkts )
    s.cur_pkt      = Packet( s.Format, plen_field_name=s.plen_fname )
    s.ref_pkts     = list( pkts )
    s.count        = initial_delay
    s.cmp_fn       = cmp_fn
    s.error_msg    = ''
    s.all_received = False
    s.done_flag    = False

    @update_ff
    def up_sink():
      # Raise exception at the start of next cycle so that the errored
      # line trace gets printed out
      if s.error_msg:
        raise PyMTLMflitTestSinkError( s.error_msg )

      if s.reset:
        s.cur_pkt      = Packet( s.Format, plen_field_name=s.plen_fname )
        s.ref_pkts     = list( s.orig_pkts )
        s.count        = initial_delay
        s.error_msg    = ''
        s.all_received = ( len( s.ref_pkts ) == 0 )
        s.done_flag    = False
        s.recv.rdy   <<= ( s.count == 0 )

      else:
        # Tick one more cycle after all packets are received so any
        # error gets thrown
        if s.all_received:
          s.done_flag = True

        if s.recv.val & s.recv.rdy:
          flit = s.PhitType( s.recv.msg )

          if len( s.ref_pkts ) == 0:
            s.error_msg = (
              f'Test sink {s} received more flits than expected!\n'
              f'Received : {flit}'
            )
          else:
            s.cur_pkt.add( flit )
            if s.cur_pkt.full():
              matched = False
              for i, pkt in enumerate( s.ref_pkts ):
                if s.cmp_fn( s.cur_pkt, pkt ):
                  matched = True
                  s.ref_pkts.pop( i )
                  break

              if not matched:
                s.error_msg = (
                  f'Test sink {s} received unexpected packet!\n'
                  f'Received : {s.cur_pkt.flits}\n'
                  f'Expecting: {[ p.flits for p in s.ref_pkts ]}'
                )

              s.cur_pkt = Packet( s.Format, plen_field_name=s.plen_fname )
              s.count   = packet_interval_delay
            else:
              s.count   = flit_interval_delay

          if len( s.ref_pkts ) == 0:
            s.all_received = True

        if s.count > 0:
          s.count -= 1
          s.recv.rdy <<= 0
        else:
          s.recv.rdy <<= 1

  def done( s ):
    return s.done_flag

  def line_trace( s ):
    return f'{s.recv}({s.count})'
