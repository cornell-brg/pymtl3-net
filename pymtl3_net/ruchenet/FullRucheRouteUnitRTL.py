#=========================================================================
# FullRucheRouteUnitRTL.py
#=========================================================================
# DOR-X route unit for single-flit Full Ruche networks (both X-axis and
# Y-axis ruche channels). Supports independent `ruche_factor_x` and
# `ruche_factor_y`, fully populated and depopulated crossbars following
# Jung et al. (NOCS 2020), and all 6 static load-balancing routing
# policies applied symmetrically on X and Y:
#
#   - 'greedy'     : take ruche whenever dist >= rf (full) or dist > rf
#                    (depopulated)
#   - 'parity'     : gate axis-entry ruche on even(dist)
#   - 'src_parity' : gate axis-entry ruche on even(pos_x) / even(pos_y)
#   - 'xor_parity' : gate axis-entry ruche on even(pos ^ dst)
#   - 'block_alt'  : gate axis-entry ruche on even(dist // rf) via LUT
#   - 'thresh_2x'  : gate axis-entry ruche on dist >= 2*rf (+ depop)
#
# Local-to-ruche transitions along the same axis are prohibited (WEST/EAST
# never switch onto RWEST/REAST; NORTH/SOUTH never switch onto
# RNORTH/RSOUTH), while X-to-Y turns from WEST/EAST (and RWEST/REAST when
# depopulated=False) may enter RNORTH/RSOUTH without creating cycles.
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
  RNORTH,
  RSOUTH,
  NUM_FULL_RUCHE_PORTS,
)
from .HalfRucheRouteUnitRTL import VALID_ROUTE_ALGOS

#-------------------------------------------------------------------------
# Helper: precompute block_alt bitmask LUT
#-------------------------------------------------------------------------

def _mk_block_mask( max_dist, ruche_factor, ruche_min_int, enable ):
  mask_nbits = max_dist + 1
  mask_val   = 0
  if enable:
    for d in range( mask_nbits ):
      if ( d >= ruche_min_int ) and ( ( ( d // ruche_factor ) & 1 ) == 0 ):
        mask_val |= ( 1 << d )
  return mask_nbits, mk_bits( mask_nbits )( mask_val )

#-------------------------------------------------------------------------
# FullRucheRouteUnitRTL
#-------------------------------------------------------------------------

class FullRucheRouteUnitRTL( Component ):

  #-----------------------------------------------------------------------
  # construct
  #-----------------------------------------------------------------------

  def construct( s, PacketType, PositionType,
                 num_outports   = NUM_FULL_RUCHE_PORTS,
                 ruche_factor_x = 2,
                 ruche_factor_y = 2,
                 in_port        = SELF,
                 depopulated    = True,
                 route_algo     = 'greedy' ):

    assert num_outports == NUM_FULL_RUCHE_PORTS
    assert ruche_factor_x >= 0 and ruche_factor_y >= 0
    assert route_algo in VALID_ROUTE_ALGOS, (
      f'Unknown route_algo {route_algo!r}; '
      f'expected one of {VALID_ROUTE_ALGOS}'
    )

    # Interface
    s.recv = RecvIfcRTL( PacketType )
    s.send = [ SendIfcRTL( PacketType ) for _ in range( num_outports ) ]
    s.pos  = InPort( PositionType )

    # Internal signals
    DirType      = mk_bits( clog2( num_outports ) )
    XBits        = PositionType.get_field_type( 'pos_x' )
    YBits        = PositionType.get_field_type( 'pos_y' )
    dist_x_nbits = XBits.nbits + 1
    dist_y_nbits = YBits.nbits + 1
    DistXType    = mk_bits( dist_x_nbits )
    DistYType    = mk_bits( dist_y_nbits )
    max_dist_x   = ( 1 << XBits.nbits ) - 1
    max_dist_y   = ( 1 << YBits.nbits ) - 1

    s.out_dir     = Wire( DirType )
    s.send_rdy    = Wire( mk_bits( num_outports ) )
    s.dist_x      = Wire( DistXType )
    s.dist_y      = Wire( DistYType )
    s.go_east     = Wire( Bits1 )
    s.go_west     = Wire( Bits1 )
    s.go_north    = Wire( Bits1 )
    s.go_south    = Wire( Bits1 )
    s.can_ruche_x = Wire( Bits1 )
    s.can_ruche_y = Wire( Bits1 )

    # X-axis ruche eligibility (SELF enters; RWEST/REAST pass through)
    rx_min_int    = ruche_factor_x + 1 if depopulated else ruche_factor_x
    rx_2x_min_int = (
      2 * ruche_factor_x + 1 if depopulated else 2 * ruche_factor_x
    )
    use_rx_en     = (
      ( ruche_factor_x > 0 ) and
      ( in_port in ( SELF, RWEST, REAST ) ) and
      ( rx_min_int <= max_dist_x )
    )
    is_x_entry    = ( in_port == SELF )
    use_rx_par    = use_rx_en and is_x_entry and ( route_algo == 'parity' )
    use_rx_src    = use_rx_en and is_x_entry and ( route_algo == 'src_parity' )
    use_rx_xor    = use_rx_en and is_x_entry and ( route_algo == 'xor_parity' )
    use_rx_blk    = use_rx_en and is_x_entry and ( route_algo == 'block_alt' )
    use_rx_t2x    = use_rx_en and is_x_entry and ( route_algo == 'thresh_2x' )

    rx_min    = DistXType( rx_min_int ) if use_rx_en else DistXType(1)
    rx_2x_ok  = use_rx_en and ( rx_2x_min_int <= max_dist_x )
    rx_2x_min = DistXType( rx_2x_min_int ) if rx_2x_ok else DistXType(1)

    mask_x_nbits, block_mask_x = _mk_block_mask(
      max_dist_x, ruche_factor_x, rx_min_int, use_rx_blk,
    )
    s.block_mask_x   = Wire( mk_bits( mask_x_nbits ) )
    s.block_mask_x //= block_mask_x

    # Y-axis ruche eligibility (SELF/WEST/EAST enter, plus RWEST/REAST if
    # full crossbar; RNORTH/RSOUTH pass through greedily)
    y_entry_ports = (
      ( SELF, WEST, EAST ) if depopulated else
      ( SELF, WEST, EAST, RWEST, REAST )
    )
    ry_min_int    = ruche_factor_y + 1 if depopulated else ruche_factor_y
    ry_2x_min_int = (
      2 * ruche_factor_y + 1 if depopulated else 2 * ruche_factor_y
    )
    use_ry_en     = (
      ( ruche_factor_y > 0 ) and
      ( in_port in ( y_entry_ports + ( RNORTH, RSOUTH ) ) ) and
      ( ry_min_int <= max_dist_y )
    )
    is_y_entry    = ( in_port in y_entry_ports )
    use_ry_par    = use_ry_en and is_y_entry and ( route_algo == 'parity' )
    use_ry_src    = use_ry_en and is_y_entry and ( route_algo == 'src_parity' )
    use_ry_xor    = use_ry_en and is_y_entry and ( route_algo == 'xor_parity' )
    use_ry_blk    = use_ry_en and is_y_entry and ( route_algo == 'block_alt' )
    use_ry_t2x    = use_ry_en and is_y_entry and ( route_algo == 'thresh_2x' )

    ry_min    = DistYType( ry_min_int ) if use_ry_en else DistYType(1)
    ry_2x_ok  = use_ry_en and ( ry_2x_min_int <= max_dist_y )
    ry_2x_min = DistYType( ry_2x_min_int ) if ry_2x_ok else DistYType(1)

    mask_y_nbits, block_mask_y = _mk_block_mask(
      max_dist_y, ruche_factor_y, ry_min_int, use_ry_blk,
    )
    s.block_mask_y   = Wire( mk_bits( mask_y_nbits ) )
    s.block_mask_y //= block_mask_y

    # Connections
    for i in range( num_outports ):
      s.recv.msg    //= s.send[i].msg
      s.send_rdy[i] //= s.send[i].rdy

    # 2D DOR-X Full Ruche routing logic
    @update
    def up_ru_routing():
      s.go_east     @= Bits1(0)
      s.go_west     @= Bits1(0)
      s.go_north    @= Bits1(0)
      s.go_south    @= Bits1(0)
      s.dist_x      @= DistXType(0)
      s.dist_y      @= DistYType(0)
      s.can_ruche_x @= Bits1(0)
      s.can_ruche_y @= Bits1(0)
      s.out_dir     @= DirType(0)
      for i in range( num_outports ):
        s.send[i].val @= Bits1(0)

      if s.recv.msg.dst_x > s.pos.pos_x:
        s.go_east @= Bits1(1)
        s.dist_x  @= zext( s.recv.msg.dst_x, dist_x_nbits ) - \
                     zext( s.pos.pos_x, dist_x_nbits )
      elif s.recv.msg.dst_x < s.pos.pos_x:
        s.go_west @= Bits1(1)
        s.dist_x  @= zext( s.pos.pos_x, dist_x_nbits ) - \
                     zext( s.recv.msg.dst_x, dist_x_nbits )

      if s.recv.msg.dst_y > s.pos.pos_y:
        s.go_north @= Bits1(1)
        s.dist_y   @= zext( s.recv.msg.dst_y, dist_y_nbits ) - \
                      zext( s.pos.pos_y, dist_y_nbits )
      elif s.recv.msg.dst_y < s.pos.pos_y:
        s.go_south @= Bits1(1)
        s.dist_y   @= zext( s.pos.pos_y, dist_y_nbits ) - \
                      zext( s.recv.msg.dst_y, dist_y_nbits )

      if use_rx_en:
        if use_rx_par:
          s.can_ruche_x @= ( s.dist_x >= rx_min ) & \
                           ( s.dist_x[0] == Bits1(0) )
        elif use_rx_src:
          s.can_ruche_x @= ( s.dist_x >= rx_min ) & \
                           ( s.pos.pos_x[0] == Bits1(0) )
        elif use_rx_xor:
          s.can_ruche_x @= ( s.dist_x >= rx_min ) & \
                           ( ( s.pos.pos_x[0] ^ s.recv.msg.dst_x[0] ) ==
                             Bits1(0) )
        elif use_rx_blk:
          s.can_ruche_x @= s.block_mask_x[ s.dist_x[ 0:XBits.nbits ] ]
        elif use_rx_t2x:
          if rx_2x_ok:
            s.can_ruche_x @= s.dist_x >= rx_2x_min
          else:
            s.can_ruche_x @= Bits1(0)
        else:
          s.can_ruche_x @= s.dist_x >= rx_min

      if use_ry_en:
        if use_ry_par:
          s.can_ruche_y @= ( s.dist_y >= ry_min ) & \
                           ( s.dist_y[0] == Bits1(0) )
        elif use_ry_src:
          s.can_ruche_y @= ( s.dist_y >= ry_min ) & \
                           ( s.pos.pos_y[0] == Bits1(0) )
        elif use_ry_xor:
          s.can_ruche_y @= ( s.dist_y >= ry_min ) & \
                           ( ( s.pos.pos_y[0] ^ s.recv.msg.dst_y[0] ) ==
                             Bits1(0) )
        elif use_ry_blk:
          s.can_ruche_y @= s.block_mask_y[ s.dist_y[ 0:YBits.nbits ] ]
        elif use_ry_t2x:
          if ry_2x_ok:
            s.can_ruche_y @= s.dist_y >= ry_2x_min
          else:
            s.can_ruche_y @= Bits1(0)
        else:
          s.can_ruche_y @= s.dist_y >= ry_min

      if s.recv.val:
        if   s.go_east  & s.can_ruche_x: s.out_dir @= REAST
        elif s.go_east:                  s.out_dir @= EAST
        elif s.go_west  & s.can_ruche_x: s.out_dir @= RWEST
        elif s.go_west:                  s.out_dir @= WEST
        elif s.go_north & s.can_ruche_y: s.out_dir @= RNORTH
        elif s.go_north:                 s.out_dir @= NORTH
        elif s.go_south & s.can_ruche_y: s.out_dir @= RSOUTH
        elif s.go_south:                 s.out_dir @= SOUTH
        else:                            s.out_dir @= SELF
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
