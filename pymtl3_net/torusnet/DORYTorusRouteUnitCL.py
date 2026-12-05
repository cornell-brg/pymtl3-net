#=========================================================================
# DORYTorusRouteUnitCL.py
#=========================================================================
# A DOR route unit with get/give interface for Torus topology in CL.
#
# Author : Cheng Tan, Yanghui Ou
#   Date : May 20, 2019; Dec 5, 2026

from pymtl3 import *

from .directions import *


class DORYTorusRouteUnitCL( Component ):

  def construct( s,
                 PacketType,
                 PositionType,
                 num_outports,
                 cols=2,
                 rows=2 ):

    # Constants
    s.num_outports = num_outports
    s.cols = cols
    s.rows = rows

    # Interface

    s.get  = CallerIfcCL( Type=PacketType )
    s.give = [ CalleeIfcCL( Type=PacketType )
               for _ in range( s.num_outports ) ]
    s.pos  = InPort( PositionType )

    # Components

    s.rdy_lst = [ False for _ in range( s.num_outports ) ]
    s.msg     = None

    # Routing logic

    @update_once
    def up_ru_routing():

      if s.msg is None and s.get.rdy():
        s.msg = s.get()

      s.rdy_lst = [ False for _ in range( s.num_outports ) ]
      if s.msg is not None:
        pos_x = int( s.pos.pos_x )
        pos_y = int( s.pos.pos_y )
        dst_x = int( s.msg.dst_x )
        dst_y = int( s.msg.dst_y )
        if pos_x == dst_x and pos_y == dst_y:
          s.rdy_lst[SELF] = True
        elif dst_y != pos_y:
          if dst_y < pos_y:
            south_dist = pos_y - dst_y
            north_dist = s.rows - south_dist
          else:
            north_dist = dst_y - pos_y
            south_dist = s.rows - north_dist
          if north_dist < south_dist:
            s.rdy_lst[NORTH] = True
          else:
            s.rdy_lst[SOUTH] = True
        else:
          if dst_x < pos_x:
            west_dist = pos_x - dst_x
            east_dist = s.cols - west_dist
          else:
            east_dist = dst_x - pos_x
            west_dist = s.cols - east_dist
          if west_dist < east_dist:
            s.rdy_lst[WEST] = True
          else:
            s.rdy_lst[EAST] = True

    # Assign method and ready

    for i in range( s.num_outports ):
      def gen_give_rdy( s, port_id ):
        def give_rdy():
          if s.msg is not None:
            return s.rdy_lst[port_id]
          else:
            return False
        return give_rdy

      s.give[i].rdy.method = gen_give_rdy( s, i )
      s.give[i].method.method = s.give_method

    for i in range( s.num_outports ):
      s.add_constraints(
        M( s.get ) < U( up_ru_routing ) < M( s.give[i] ),
      )

  def give_method( s ):
    assert s.msg is not None
    ret = s.msg
    s.msg = None
    return ret

   # TODO: CL line trace

  def line_trace( s ):
    out_str = "|".join([ str(s.give[i]) for i in range( s.num_outports ) ])
    return f"{s.get}(){out_str}"
