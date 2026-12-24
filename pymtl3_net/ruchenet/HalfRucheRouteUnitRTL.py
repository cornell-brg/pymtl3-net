#=========================================================================
# HalfRucheRouteUnitRTL.py
#=========================================================================
# DOR-X route unit for single-flit Half Ruche networks (X-axis ruche
# channels). Supports both fully populated and depopulated crossbars
# following Jung et al. (NOCS 2020), plus static load-balancing routing
# algorithms:
#
#   - 'greedy'     : use ruche whenever dist >= rf (full) or dist > rf
#                    (depopulated)
#   - 'parity'     : for rf == 1, route odd hop distances on local and
#                    even hop distances on ruche (BSG paper Sec. III);
#                    for rf >= 2, route on local when dist[0] == 1 at SELF
#   - 'src_parity' : at SELF, route even pos_x tiles onto ruche and odd
#                    pos_x tiles onto local when ruche is eligible
#   - 'xor_parity' : at SELF, alternate ruche/local by (pos_x ^ dst_x)[0]
#   - 'block_alt'  : at SELF, alternate ruche/local by (dist // rf)[0]
#   - 'thresh_2x'  : at SELF, only take ruche when dist >= 2*rf (full) or
#                    dist > 2*rf (depopulated)
#
# Author : Yanghui Ou
#   Date : Dec 24, 2026

from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from .directions import (
  NORTH,
  SOUTH,
  WEST,
  EAST,
  SELF,
  RWEST,
  REAST,
  NUM_HALF_RUCHE_PORTS,
)

#-------------------------------------------------------------------------
# Supported routing algorithms
#-------------------------------------------------------------------------

VALID_ROUTE_ALGOS = (
  'greedy',
  'parity',
  'src_parity',
  'xor_parity',
  'block_alt',
  'thresh_2x',
)

#-------------------------------------------------------------------------
# HalfRucheRouteUnitRTL
#-------------------------------------------------------------------------

class HalfRucheRouteUnitRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType,
                 num_outports = NUM_HALF_RUCHE_PORTS,
                 ruche_factor = 2,
                 in_port      = SELF,
                 depopulated  = True,
                 route_algo   = 'greedy' ):

    assert num_outports == NUM_HALF_RUCHE_PORTS
    assert ruche_factor >= 0
    assert route_algo in VALID_ROUTE_ALGOS, (
      f'Unknown route_algo {route_algo!r}; '
      f'expected one of {VALID_ROUTE_ALGOS}'
    )

    # Interface
    s.recv = RecvIfcRTL( PacketType )
    s.send = [ SendIfcRTL( PacketType ) for _ in range( num_outports ) ]
    s.pos  = InPort( PositionType )

    # Internal signals
    DirType    = mk_bits( clog2( num_outports ) )
    XBits      = PositionType.get_field_type( 'pos_x' )
    dist_nbits = XBits.nbits + 1
    DistType   = mk_bits( dist_nbits )
    max_dist   = ( 1 << XBits.nbits ) - 1

    s.out_dir   = Wire( DirType )
    s.send_rdy  = Wire( mk_bits( num_outports ) )
    s.dist_x    = Wire( DistType )
    s.go_east   = Wire( Bits1 )
    s.go_west   = Wire( Bits1 )
    s.can_ruche = Wire( Bits1 )

    # Depopulated crossbar requires at least 1 local hop at the end
    ruche_min_int    = ruche_factor + 1 if depopulated else ruche_factor
    ruche_2x_min_int = (
      2 * ruche_factor + 1 if depopulated else 2 * ruche_factor
    )

    use_ruche_en   = (
      ( ruche_factor > 0 ) and
      ( in_port in ( SELF, RWEST, REAST ) ) and
      ( ruche_min_int <= max_dist )
    )
    use_parity     = (
      use_ruche_en and ( in_port == SELF ) and ( route_algo == 'parity' )
    )
    use_src_parity = (
      use_ruche_en and ( in_port == SELF ) and
      ( route_algo == 'src_parity' )
    )
    use_xor_parity = (
      use_ruche_en and ( in_port == SELF ) and
      ( route_algo == 'xor_parity' )
    )
    use_block_alt  = (
      use_ruche_en and ( in_port == SELF ) and
      ( route_algo == 'block_alt' )
    )
    use_thresh_2x  = (
      use_ruche_en and ( in_port == SELF ) and
      ( route_algo == 'thresh_2x' )
    )

    ruche_min    = DistType( ruche_min_int ) if use_ruche_en else DistType(0)
    ruche_2x_ok  = ( ruche_2x_min_int <= max_dist )
    ruche_2x_min = (
      DistType( ruche_2x_min_int ) if ruche_2x_ok else DistType(0)
    )

    # Precompute block_alt eligibility bitmask to avoid integer division
    # in synthesizable RTL. Bit d is 1 when (d >= ruche_min) and
    # ((d // ruche_factor) is even).
    mask_nbits = max_dist + 1
    mask_val   = 0
    if use_block_alt:
      for d in range( mask_nbits ):
        if ( d >= ruche_min_int ) and ( ( ( d // ruche_factor ) & 1 ) == 0 ):
          mask_val |= ( 1 << d )
    block_mask   = mk_bits( mask_nbits )( mask_val )
    s.block_mask = Wire( mk_bits( mask_nbits ) )
    s.block_mask //= block_mask

    # Connections
    for i in range( num_outports ):
      s.recv.msg    //= s.send[i].msg
      s.send_rdy[i] //= s.send[i].rdy

    # DOR-X routing logic
    @update
    def up_ru_routing():
      s.go_east   @= Bits1(0)
      s.go_west   @= Bits1(0)
      s.dist_x    @= DistType(0)
      s.can_ruche @= Bits1(0)
      s.out_dir   @= DirType(0)
      for i in range( num_outports ):
        s.send[i].val @= Bits1(0)

      if s.recv.msg.dst_x > s.pos.pos_x:
        s.go_east @= Bits1(1)
        s.dist_x  @= zext( s.recv.msg.dst_x, dist_nbits ) - \
                     zext( s.pos.pos_x, dist_nbits )
      elif s.recv.msg.dst_x < s.pos.pos_x:
        s.go_west @= Bits1(1)
        s.dist_x  @= zext( s.pos.pos_x, dist_nbits ) - \
                     zext( s.recv.msg.dst_x, dist_nbits )

      if use_ruche_en:
        if use_parity:
          s.can_ruche @= ( s.dist_x >= ruche_min ) & \
                         ( s.dist_x[0] == Bits1(0) )
        elif use_src_parity:
          s.can_ruche @= ( s.dist_x >= ruche_min ) & \
                         ( s.pos.pos_x[0] == Bits1(0) )
        elif use_xor_parity:
          s.can_ruche @= ( s.dist_x >= ruche_min ) & \
                         ( ( s.pos.pos_x[0] ^ s.recv.msg.dst_x[0] ) ==
                           Bits1(0) )
        elif use_block_alt:
          s.can_ruche @= s.block_mask[ s.dist_x[0:XBits.nbits] ]
        elif use_thresh_2x:
          if ruche_2x_ok:
            s.can_ruche @= s.dist_x >= ruche_2x_min
          else:
            s.can_ruche @= Bits1(0)
        else:
          s.can_ruche @= s.dist_x >= ruche_min

      if s.recv.val:
        if   s.go_east & s.can_ruche:        s.out_dir @= REAST
        elif s.go_east:                      s.out_dir @= EAST
        elif s.go_west & s.can_ruche:        s.out_dir @= RWEST
        elif s.go_west:                      s.out_dir @= WEST
        elif s.recv.msg.dst_y > s.pos.pos_y: s.out_dir @= NORTH
        elif s.recv.msg.dst_y < s.pos.pos_y: s.out_dir @= SOUTH
        else:                                s.out_dir @= SELF
        s.send[ s.out_dir ].val @= Bits1(1)

    @update
    def up_ru_recv_rdy():
      s.recv.rdy @= s.send_rdy[ s.out_dir ]

  #-----------------------------------------------------------------------
  # line_trace
  #-----------------------------------------------------------------------

  def line_trace( s ):
    out_str = '|'.join([ str( x ) for x in s.send ])
    return f'{s.recv}({s.out_dir}){out_str}'
