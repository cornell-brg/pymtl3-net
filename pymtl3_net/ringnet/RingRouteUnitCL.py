#=========================================================================
# RingRouteUnitCL.py
#=========================================================================
# Cycle level implementation of the route unit for ring network.
# It uses greedy routing algorithm.
#
# Author : Yanghui Ou
#   Date : May 16, 2019; Dec 5, 2026

from pymtl3 import *

from .directions import *


class RingRouteUnitCL( Component ):

  def construct( s, PacketType, PositionType, num_routers=4 ):

    # Constants

    s.num_outports = 3 # left, right, self
    s.num_routers  = num_routers

    # Interface

    s.get  = CallerIfcCL( Type=PacketType )
    s.give = [ CalleeIfcCL( Type=PacketType )
               for _ in range( s.num_outports ) ]
    s.pos  = InPort( PositionType )

    # Components

    s.rdy_lst = [ False for _ in range( s.num_outports ) ]
    s.msg     = None

    @update_once
    def ru_up_route():
      if s.msg is None and s.get.rdy():
        s.msg = s.get()

      s.rdy_lst = [ False for _ in range( s.num_outports ) ]
      if s.msg is not None:
        pos = int( s.pos )
        dst = int( s.msg.dst )
        if dst == pos:
          s.rdy_lst[SELF] = True
        else:
          if dst > pos:
            right_dist = dst - pos
            left_dist  = s.num_routers - right_dist
          else:
            left_dist  = pos - dst
            right_dist = s.num_routers - left_dist
          if left_dist < right_dist:
            s.rdy_lst[LEFT] = True
          else:
            s.rdy_lst[RIGHT] = True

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
        M( s.get ) < U( ru_up_route ) < M( s.give[i] ),
      )

  def give_method( s ):
    assert s.msg is not None
    ret = s.msg
    s.msg = None
    return ret

  # TODO: CL line trace

  def line_trace( s ):
    return "{!s:12}".format( s.msg )
