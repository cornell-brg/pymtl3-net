#=========================================================================
# FullRucheRouterRTL.py
#=========================================================================
# 9-port Full Ruche router (N, S, W, E, SELF, RW, RE, RN, RS) with exact
# DOR-X crossbar population matching Jung et al. (NOCS 2020) Fig. 4:
#   - Full crossbar        : 45 crosspoints (N/S:7, W/E:3, SELF:9,
#                            RW/RE:2, RN/RS:6)
#   - Depopulated crossbar : 33 crosspoints (N/S:5, W/E:3, SELF:5,
#                            RW/RE:2, RN/RS:4)
#
# Author : Yanghui Ou
#   Date : Dec 24, 2026

from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from pymtl3_net.router.InputUnitRTL import InputUnitRTL
from pymtl3_net.router.OutputUnitRTL import OutputUnitRTL
from pymtl3_net.router.SwitchUnitRTL import SwitchUnitRTL

from .directions import (
  NORTH,
  SOUTH,
  WEST,
  EAST,
  SELF,
  RWEST,
  REAST,
  RNORTH,
  RSOUTH,
  NUM_FULL_RUCHE_PORTS,
)
from .FullRucheRouteUnitRTL import FullRucheRouteUnitRTL

#-------------------------------------------------------------------------
# Crossbar connectivity maps (out_port -> tuple of legal in_ports)
#-------------------------------------------------------------------------

FULL_XBAR_MAP_FULL = {
  NORTH  : ( SOUTH, WEST, EAST, SELF, RWEST, REAST, RSOUTH ),
  SOUTH  : ( NORTH, WEST, EAST, SELF, RWEST, REAST, RNORTH ),
  WEST   : ( EAST,  SELF, REAST ),
  EAST   : ( WEST,  SELF, RWEST ),
  SELF   : ( NORTH, SOUTH, WEST, EAST, SELF, RWEST, REAST, RNORTH, RSOUTH ),
  RWEST  : ( SELF,  REAST ),
  REAST  : ( SELF,  RWEST ),
  RNORTH : ( WEST,  EAST, SELF, RWEST, REAST, RSOUTH ),
  RSOUTH : ( WEST,  EAST, SELF, RWEST, REAST, RNORTH ),
}

FULL_XBAR_MAP_DEPOP = {
  NORTH  : ( SOUTH, WEST, EAST, SELF, RSOUTH ),
  SOUTH  : ( NORTH, WEST, EAST, SELF, RNORTH ),
  WEST   : ( EAST,  SELF, REAST ),
  EAST   : ( WEST,  SELF, RWEST ),
  SELF   : ( NORTH, SOUTH, WEST, EAST, SELF ),
  RWEST  : ( SELF,  REAST ),
  REAST  : ( SELF,  RWEST ),
  RNORTH : ( WEST,  EAST, SELF, RSOUTH ),
  RSOUTH : ( WEST,  EAST, SELF, RNORTH ),
}

#-------------------------------------------------------------------------
# FullRucheRouterRTL
#-------------------------------------------------------------------------

class FullRucheRouterRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType,
                 ruche_factor_x = 2,
                 ruche_factor_y = 2,
                 depopulated    = True,
                 route_algo     = 'greedy',
                 InputUnitType  = InputUnitRTL,
                 SwitchUnitType = SwitchUnitRTL,
                 OutputUnitType = OutputUnitRTL ):

    # Local parameters
    num_ports      = NUM_FULL_RUCHE_PORTS
    s.num_inports  = num_ports
    s.num_outports = num_ports
    s.xbar_map     = (
      FULL_XBAR_MAP_DEPOP if depopulated else FULL_XBAR_MAP_FULL
    )

    # Interface
    s.pos  = InPort( PositionType )
    s.recv = [ RecvIfcRTL( PacketType ) for _ in range( num_ports ) ]
    s.send = [ SendIfcRTL( PacketType ) for _ in range( num_ports ) ]

    # Components
    s.input_units = [ InputUnitType( PacketType )
                      for _ in range( num_ports ) ]

    # Store heterogeneous route_units and switch_units as individually
    # named attributes so PyMTL3 Verilog translation preserves the exact
    # depopulated crossbar widths without requiring uniform array types.
    route_units  = []
    switch_units = []
    for i in range( num_ports ):
      ru = FullRucheRouteUnitRTL(
        PacketType, PositionType,
        num_outports   = num_ports,
        ruche_factor_x = ruche_factor_x,
        ruche_factor_y = ruche_factor_y,
        in_port        = i,
        depopulated    = depopulated,
        route_algo     = route_algo,
      )
      setattr( s, f'route_unit_{i}', ru )
      route_units.append( ru )

    for j in range( num_ports ):
      su = SwitchUnitType( PacketType, len( s.xbar_map[j] ) )
      setattr( s, f'switch_unit_{j}', su )
      switch_units.append( su )

    s.output_units = [ OutputUnitType( PacketType )
                       for _ in range( num_ports ) ]

    # Connections
    for i in range( num_ports ):
      s.recv[i]             //= s.input_units[i].recv
      s.input_units[i].send //= route_units[i].recv
      s.pos                 //= route_units[i].pos

    # Connect only legal (in_port, out_port) crossbar entries; tie off
    # depopulated route-unit outputs so no signal is left dangling.
    for j in range( num_ports ):
      legal_ins = s.xbar_map[j]
      for k, i in enumerate( legal_ins ):
        route_units[i].send[j] //= switch_units[j].recv[k]
      for i in range( num_ports ):
        if i not in legal_ins:
          route_units[i].send[j].rdy //= Bits1(0)

    for j in range( num_ports ):
      switch_units[j].send   //= s.output_units[j].recv
      s.output_units[j].send //= s.send[j]

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    in_trace  = '|'.join([ f'{x}' for x in s.recv ])
    out_trace = '|'.join([ f'{x}' for x in s.send ])
    return f'{in_trace}({s.pos}){out_trace}'
