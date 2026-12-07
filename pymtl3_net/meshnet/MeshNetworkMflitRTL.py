'''
==========================================================================
MeshNetworkMflitRTL.py
==========================================================================
Mesh network that supports multi-flit packet with parameterized channels.

Author : Yanghui Ou
  Date : Feb 13, 2020; Dec 6, 2026
'''
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.channel.ChannelRTL import ChannelRTL

from .directions import *
from .MeshRouterMflitRTL import MeshRouterMflitRTL

#-------------------------------------------------------------------------
# MeshNetworkMflitRTL
#-------------------------------------------------------------------------

class MeshNetworkMflitRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, Header, PositionType, ncols=2, nrows=2 ):

    assert ncols >= 1 and nrows >= 1, 'Mesh dimensions must be >= 1!'

    # Local parameters
    s.ncols        = ncols
    s.nrows        = nrows
    s.nterminals   = ncols * nrows
    s.PhitType     = mk_bits( Header.nbits )
    s.num_channels = ( nrows * ( ncols - 1 ) + ncols * ( nrows - 1 ) ) * 2

    # Interface
    s.recv = [ RecvIfcRTL( s.PhitType ) for _ in range( s.nterminals ) ]
    s.send = [ SendIfcRTL( s.PhitType ) for _ in range( s.nterminals ) ]

    # Components
    s.routers = [ MeshRouterMflitRTL( Header, PositionType )
                  for _ in range( s.nterminals ) ]

    if s.num_channels > 0:
      s.channels = [ ChannelRTL( s.PhitType )
                     for _ in range( s.num_channels ) ]

    # Set position of each router
    for y in range( nrows ):
      for x in range( ncols ):
        s.routers[ y * ncols + x ].pos //= PositionType( x, y )

    # Connect routers via channels and ground exterior boundaries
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

      s.recv[i] //= s.routers[i].recv[SELF]
      s.send[i] //= s.routers[i].send[SELF]

      if y == 0:
        s.routers[i].send[SOUTH].rdy //= 0
        s.routers[i].recv[SOUTH].val //= 0
        s.routers[i].recv[SOUTH].msg //= 0

      if y == nrows - 1:
        s.routers[i].send[NORTH].rdy //= 0
        s.routers[i].recv[NORTH].val //= 0
        s.routers[i].recv[NORTH].msg //= 0

      if x == 0:
        s.routers[i].send[WEST].rdy  //= 0
        s.routers[i].recv[WEST].val  //= 0
        s.routers[i].recv[WEST].msg  //= 0

      if x == ncols - 1:
        s.routers[i].send[EAST].rdy  //= 0
        s.routers[i].recv[EAST].val  //= 0
        s.routers[i].recv[EAST].msg  //= 0

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    in_trace  = '|'.join([ f'{ifc}' for ifc in s.recv ])
    out_trace = '|'.join([ f'{ifc}' for ifc in s.send ])
    return f'{in_trace}(){out_trace}'
