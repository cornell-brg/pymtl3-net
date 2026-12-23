"""
==========================================================================
MeshNetworkCreditRTL.py
==========================================================================
Single-flit, multi-VC credit-based mesh network with pipelined credit
channels.

Terminal ports expose per-VC `val/rdy` streams (`recv[t][v]`,
`send[t][v]`), matching `MeshNetworkMflitCreditRTL` so callers can switch
between single-flit and multi-flit credit meshes with the same interface.
Inter-router channel latency can be configured via
`set_param( 'top.dut.channels*.construct', latency=N )`.

Author : Yanghui Ou
  Date : Dec 22, 2026
"""
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelCreditRTL import ChannelCreditRTL
from pymtl3_net.ocnlib.ifcs.CreditIfc import RecvRTL2CreditSendRTL
from pymtl3_net.router.InputUnitCreditRTL import InputUnitCreditRTL

from .directions import *
from .MeshRouterCreditRTL import MeshRouterCreditRTL

#-------------------------------------------------------------------------
# MeshNetworkCreditRTL
#-------------------------------------------------------------------------

class MeshNetworkCreditRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType, ncols=2, nrows=2,
                 vc=2, credit_line=2 ):
    assert ncols >= 1 and nrows >= 1, 'Mesh dimensions must be >= 1!'
    assert vc >= 1, 'vc must be >= 1!'
    assert credit_line >= 1, 'credit_line must be >= 1!'

    # Local parameters
    s.ncols        = ncols
    s.nrows        = nrows
    s.vc           = vc
    s.nterminals   = ncols * nrows
    s.num_channels = ( nrows * ( ncols - 1 ) + ncols * ( nrows - 1 ) ) * 2

    # Interface (per-terminal, per-VC val/rdy streams)
    s.recv = [ [ RecvIfcRTL( PacketType ) for _ in range( vc ) ]
               for _ in range( s.nterminals ) ]
    s.send = [ [ SendIfcRTL( PacketType ) for _ in range( vc ) ]
               for _ in range( s.nterminals ) ]

    # Components
    s.routers = [
      MeshRouterCreditRTL( PacketType, PositionType,
                           vc=vc, credit_line=credit_line )
      for _ in range( s.nterminals )
    ]

    if s.num_channels > 0:
      s.channels = [
        ChannelCreditRTL( PacketType, vc=vc )
        for _ in range( s.num_channels )
      ]

    s.recv_adp = [
      RecvRTL2CreditSendRTL( PacketType, vc=vc, credit_line=credit_line )
      for _ in range( s.nterminals )
    ]

    s.send_adp = [
      InputUnitCreditRTL( PacketType, vc=vc, credit_line=credit_line )
      for _ in range( s.nterminals )
    ]

    # Set position of each router
    for y in range( nrows ):
      for x in range( ncols ):
        s.routers[ y * ncols + x ].pos //= PositionType( x, y )

    # Connect routers via credit channels and ground exterior boundaries
    chl_id = 0
    for i in range( s.nterminals ):
      x = i %  ncols
      y = i // ncols

      if y > 0:
        s.routers[i].send[SOUTH] //= s.channels[chl_id].recv
        s.channels[chl_id].send  //= s.routers[ i - ncols ].recv[NORTH]
        chl_id += 1

      if y < nrows - 1:
        s.routers[i].send[NORTH] //= s.channels[chl_id].recv
        s.channels[chl_id].send  //= s.routers[ i + ncols ].recv[SOUTH]
        chl_id += 1

      if x > 0:
        s.routers[i].send[WEST] //= s.channels[chl_id].recv
        s.channels[chl_id].send //= s.routers[ i - 1 ].recv[EAST]
        chl_id += 1

      if x < ncols - 1:
        s.routers[i].send[EAST] //= s.channels[chl_id].recv
        s.channels[chl_id].send //= s.routers[ i + 1 ].recv[WEST]
        chl_id += 1

      # Connect per-VC terminal injection/ejection adapters
      s.recv_adp[i].send      //= s.routers[i].recv[SELF]
      s.routers[i].send[SELF] //= s.send_adp[i].recv
      for v in range( vc ):
        s.recv[i][v]          //= s.recv_adp[i].recv[v]
        s.send_adp[i].send[v] //= s.send[i][v]

      # Ground unused exterior ports
      if y == 0:
        s.routers[i].send[SOUTH].yum //= 0
        s.routers[i].recv[SOUTH].en  //= 0
        s.routers[i].recv[SOUTH].msg //= PacketType()

      if y == nrows - 1:
        s.routers[i].send[NORTH].yum //= 0
        s.routers[i].recv[NORTH].en  //= 0
        s.routers[i].recv[NORTH].msg //= PacketType()

      if x == 0:
        s.routers[i].send[WEST].yum  //= 0
        s.routers[i].recv[WEST].en   //= 0
        s.routers[i].recv[WEST].msg  //= PacketType()

      if x == ncols - 1:
        s.routers[i].send[EAST].yum  //= 0
        s.routers[i].recv[EAST].en   //= 0
        s.routers[i].recv[EAST].msg  //= PacketType()

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    in_trace  = '|'.join([
      ','.join([ f'{ifc}' for ifc in term ]) for term in s.recv
    ])
    out_trace = '|'.join([
      ','.join([ f'{ifc}' for ifc in term ]) for term in s.send
    ])
    return f'{in_trace}(){out_trace}'
