'''
==========================================================================
SwitchUnitNullRTL.py
==========================================================================
A null switch unit that is used for single input router.

Author : Yanghui Ou
  Date : Feb 21, 2020; Dec 5, 2026
'''
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

class SwitchUnitNullRTL( Component ):

  def construct( s, Type, num_inports=1, has_hold=True ):

    assert num_inports == 1, 'Null switch unit can only be used for single-input router!'

    s.has_hold = has_hold

    # Interface

    s.recv = [ RecvIfcRTL( Type ) for _ in range( num_inports ) ]
    if has_hold:
      s.hold = InPort( num_inports )
    s.send = SendIfcRTL( Type )

    connect( s.send, s.recv[0] )

  def line_trace( s ):
    in_trace  = '|'.join( [ str(p) for p in s.recv ] )
    out_trace = f'{s.send}'
    if s.has_hold:
      hold = ''.join([ '^' if h else '.' for h in s.hold ])
      return f'{in_trace}({hold}){out_trace}'
    return f'{in_trace}(){out_trace}'
