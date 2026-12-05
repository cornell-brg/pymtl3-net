'''
==========================================================================
commons_test.py
==========================================================================
Unit tests for common utilities.

Author : Yanghui Ou
  Date : Feb 10, 2020; Dec 5, 2026
'''
import pytest

from pymtl3 import *

from .commons import (
  bitstruct_to_slices,
  get_field_type,
  get_plen_type,
  has_field,
)

#-------------------------------------------------------------------------
# Bitstruct for unit tests
#-------------------------------------------------------------------------

@bitstruct
class Point:
  x : Bits4
  y : Bits8

@bitstruct
class PointAlt:
  x : Bits8
  y : Bits4

@bitstruct
class Nested:
  pt : Point
  z  : Bits8

@bitstruct
class SampleHeader:
  dst  : Bits4
  plen : Bits6

@bitstruct
class CustomHeader:
  dst    : Bits4
  length : Bits5

#-------------------------------------------------------------------------
# test_nbits
#-------------------------------------------------------------------------

def test_nbits():
  assert Point.nbits == 12
  assert Nested.nbits == 20

#-------------------------------------------------------------------------
# test_to_bits
#-------------------------------------------------------------------------

def test_to_bits():
  pt = Point( 0xe, 0xdc )
  nested = Nested( pt, z=0xba )
  assert pt.to_bits() == 0xedc
  assert nested.to_bits() == 0xedcba

#-------------------------------------------------------------------------
# test_to_bitstruct
#-------------------------------------------------------------------------

def test_to_bitstruct():
  bits = b12( 0xcba )
  pt1 = Point.from_bits( bits )
  assert pt1.x == 0xc
  assert pt1.y == 0xba

  pt2 = PointAlt.from_bits( bits )
  assert pt2.x == 0xcb
  assert pt2.y == 0xa

  pt3 = PointAlt.from_bits( pt1 )
  assert pt3.x == 0xcb
  assert pt3.y == 0xa

  pt4 = Point.from_bits( pt2 )
  assert pt4.x == 0xc
  assert pt4.y == 0xba

#-------------------------------------------------------------------------
# test_field_helpers
#-------------------------------------------------------------------------

def test_field_helpers():
  assert get_field_type( Point, 'x' ) is Bits4
  assert get_field_type( Point, 'y' ) is Bits8
  assert has_field( Point, 'x' )
  assert not has_field( Point, 'z' )

  assert get_plen_type( SampleHeader ) is Bits6
  assert get_plen_type( CustomHeader, 'length' ) is Bits5
  assert get_plen_type( CustomHeader, plen_field_name='length' ) is Bits5

  with pytest.raises( AssertionError ):
    get_plen_type( CustomHeader )

  slices = bitstruct_to_slices( Nested )
  assert slices == [ slice(0, 8), slice(8, 16), slice(16, 20) ]
