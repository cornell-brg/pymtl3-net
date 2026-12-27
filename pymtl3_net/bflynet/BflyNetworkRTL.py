"""
==========================================================================
BflyNetworkRTL.py
==========================================================================
RTL implementation of a k-ary n-fly butterfly network.

Author : Cheng Tan, Yanghui Ou
  Date : April 6, 2019; Dec 26, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelRTL import ChannelRTL
from pymtl3_net.ocnlib.ifcs.PhysicalDimension import PhysicalDimension

from .BflyRouterRTL import BflyRouterRTL

#-------------------------------------------------------------------------
# BflyNetworkRTL
#-------------------------------------------------------------------------

class BflyNetworkRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType, k_ary, n_fly, chl_lat=0 ):

    assert k_ary >= 2, 'k_ary must be >= 2!'
    assert n_fly >= 1, 'n_fly must be >= 1!'

    # Constants

    s.dim           = PhysicalDimension()
    s.k_ary         = k_ary
    s.n_fly         = n_fly
    s.r_rows        = k_ary ** ( n_fly - 1 )
    s.num_routers   = n_fly * s.r_rows
    s.num_terminals = k_ary ** n_fly
    num_channels    = ( n_fly - 1 ) * s.r_rows * k_ary

    # Interface

    s.recv = [ RecvIfcRTL( PacketType ) for _ in range( s.num_terminals ) ]
    s.send = [ SendIfcRTL( PacketType ) for _ in range( s.num_terminals ) ]

    # Components

    s.routers = [ BflyRouterRTL( PacketType, PositionType, k_ary, n_fly )
                  for _ in range( s.num_routers ) ]

    if num_channels > 0:
      s.channels = [ ChannelRTL( PacketType, latency=chl_lat )
                     for _ in range( num_channels ) ]

    # Wire router positions (row, stage)

    for r in range( s.num_routers ):
      s.routers[r].pos.row   //= r %  s.r_rows
      s.routers[r].pos.stage //= r // s.r_rows

    # Connect butterfly stages via base-k digit exchange:
    # At stage f, output port p of router (f, r) replaces digit
    # (n_fly - 2 - f) of row r with p and enters input port old_d
    # of router (f + 1, next_r).

    chl_id = 0
    for f in range( n_fly - 1 ):
      stride = k_ary ** ( n_fly - 2 - f )
      for r in range( s.r_rows ):
        old_d   = ( r // stride ) % k_ary
        rtr_src = f * s.r_rows + r
        for p in range( k_ary ):
          next_r  = r + ( p - old_d ) * stride
          rtr_dst = ( f + 1 ) * s.r_rows + next_r
          s.routers[rtr_src].send[p]  //= s.channels[chl_id].recv
          s.channels[chl_id].send     //= s.routers[rtr_dst].recv[old_d]
          chl_id += 1

    # Connect terminals to stage 0 (recv) and stage n_fly - 1 (send)

    last_stage_base = ( n_fly - 1 ) * s.r_rows
    for r in range( s.r_rows ):
      for p in range( k_ary ):
        term = r * k_ary + p
        s.recv[term] //= s.routers[r].recv[p]
        s.send[term] //= s.routers[last_stage_base + r].send[p]

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    send_lst = []
    recv_lst = []
    for r in s.routers:
      has_recv = any(
        [ r.recv[i].val & r.recv[i].rdy for i in range( s.k_ary ) ]
      )
      has_send = any(
        [ r.send[i].val & r.send[i].rdy for i in range( s.k_ary ) ]
      )
      if has_send:
        send_lst.append( f'{r.pos}' )
      if has_recv:
        recv_lst.append( f'{r.pos}' )
    send_str = ','.join( send_lst )
    recv_str = ','.join( recv_lst )
    return f' {send_str:2} -> {recv_str:2}'

  #-----------------------------------------------------------------------
  # elaborate_physical
  #-----------------------------------------------------------------------

  def elaborate_physical( s ):

    for r in s.routers:
      r.elaborate_physical()

    BOUNDARY       = 500
    INTERVAL_MINOR = 20
    INTER_ROUTER   = 1000

    router_length = s.routers[0].dim.w
    router_height = s.routers[0].dim.h

    print( 'setPlaceMode -hardFence  true' )
    print( 'setCTSMode   -honorFence true' )
    print( 'setOptMode   -honorFence true' )
    MAX_X = 0
    MAX_Y = 0

    for row in range( s.r_rows ):
      for f in range( s.n_fly ):
        r = s.routers[ row + f * s.r_rows ]

        r.dim.x = (
          BOUNDARY + row % s.k_ary * (
            s.n_fly * router_length + INTER_ROUTER +
            ( s.n_fly - 1 ) * INTERVAL_MINOR
          ) + f * ( router_length + INTERVAL_MINOR )
        )
        r.dim.y = (
          BOUNDARY + ( s.r_rows // s.k_ary - 1 - row // s.k_ary ) *
          ( router_height + INTER_ROUTER )
        )
        print(
          'createFence routers___{}  {}  {}  {}  {}'.format(
            row + f * s.r_rows, r.dim.x, r.dim.y,
            r.dim.x + router_length, r.dim.y + router_height,
          )
        )

        if r.dim.x + router_length > MAX_X:
          MAX_X = r.dim.x + router_length

        if r.dim.y + router_height > MAX_Y:
          MAX_Y = r.dim.y + router_height

    print( 'size: {},{}'.format( MAX_X + BOUNDARY, MAX_Y + BOUNDARY ) )

  #-----------------------------------------------------------------------
  # elaborate_logical
  #-----------------------------------------------------------------------

  def elaborate_logical( s ):
    link_length = s.channels[0].dim.w if s.n_fly > 1 else 0

    for i, r in enumerate( s.routers ):
      r.dim.x = i // s.r_rows * ( r.dim.w + link_length )
      r.dim.y = i %  s.r_rows * ( r.dim.h + link_length )

    s.dim.w = s.r_rows * ( r.dim.w + link_length )
    s.dim.h = s.r_rows * ( r.dim.h + link_length )
