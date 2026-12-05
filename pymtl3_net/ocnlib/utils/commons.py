'''
==========================================================================
commons.py
==========================================================================
Common utility functions.

Author : Yanghui Ou
  Date : Feb 9, 2020; Dec 5, 2026
'''
from pymtl3 import *
from pymtl3.datatypes import is_bitstruct_class, is_bitstruct_inst
from pymtl3.stdlib.test_utils.test_helpers import (
  config_model_with_cmdline_opts,
  finalize_verilator,
)

#-------------------------------------------------------------------------
# get_field_type
#-------------------------------------------------------------------------

def get_field_type( cls, field_name ):
  assert is_bitstruct_class( cls )
  try:
    return cls.get_field_type( field_name )
  except AttributeError:
    raise AssertionError(
      f'{cls.__qualname__} does not have field {field_name}!'
    )

#-------------------------------------------------------------------------
# get_plen_type
#-------------------------------------------------------------------------
# Returns the type of payload length field from the header format.

def get_plen_type( cls, plen_field_name='plen' ):
  return get_field_type( cls, plen_field_name )

#-------------------------------------------------------------------------
# has_field
#-------------------------------------------------------------------------

def has_field( cls, field_name ):
  assert is_bitstruct_class( cls )
  try:
    cls.get_field_type( field_name )
    return True
  except AttributeError:
    return False

#-------------------------------------------------------------------------
# bitstruct_to_slice_h
#-------------------------------------------------------------------------
# Recursive helper function

def _bitstruct_to_slices_h( cls, slices ):
  if issubclass( cls, Bits ):
    start = 0 if not slices else slices[-1].stop
    stop  = start + cls.nbits
    slices.append( slice( start, stop ) )

  else:
    assert is_bitstruct_class( cls )
    fields_lst = list( cls.__bitstruct_fields__.items() )
    # Use reverse instead of [::-1] because it is faster
    fields_lst.reverse()
    for _, ftype in fields_lst:
      _bitstruct_to_slices_h( ftype, slices )

#-------------------------------------------------------------------------
# bitstruct_to_slice
#-------------------------------------------------------------------------
# Converts a bitstruct to a list of slices

def bitstruct_to_slices( cls ):
  slices = []
  _bitstruct_to_slices_h( cls, slices )
  return slices

#-------------------------------------------------------------------------
# run_sim
#-------------------------------------------------------------------------
# A generic run_sim function delegating model configuration and teardown
# to pymtl3.stdlib.test_utils while maintaining full backward
# compatibility with existing callers (including partial cmdline_opts
# dicts and custom dut_name / max_cycles).

def run_sim(
  th,
  cmdline_opts = None,
  max_cycles   = 1000,
  line_trace   = True,
  dut_name     = 'dut',
):

  opts = {
    'dump_textwave'      : False,
    'dump_vcd'           : '',
    'test_verilog'       : '',
    'test_yosys_verilog' : '',
    'dump_vtb'           : '',
    'max_cycles'         : None,
  }
  if cmdline_opts:
    opts.update( cmdline_opts )

  # Normalize bool dump_vcd / dump_vtb values to strings expected by
  # pymtl3's config_model_with_cmdline_opts.
  if opts['dump_vcd'] is True:
    opts['dump_vcd'] = th.__class__.__name__
  elif not opts['dump_vcd']:
    opts['dump_vcd'] = ''

  if opts['dump_vtb'] is True:
    opts['dump_vtb'] = th.__class__.__name__
  elif not opts['dump_vtb']:
    opts['dump_vtb'] = ''

  eff_max_cycles = ( opts['max_cycles'] if opts['max_cycles'] is not None
                     else max_cycles )
  translation    = ( bool( opts['test_verilog'] ) or
                     bool( opts['test_yosys_verilog'] ) )
  duts           = [ dut_name ] if ( translation and dut_name ) else []

  th = config_model_with_cmdline_opts( th, opts, duts )

  try:
    th.apply( DefaultPassGroup( linetrace=line_trace ) )
    th.sim_reset()

    # Run simulation
    while not th.done() and th.sim_cycle_count() < eff_max_cycles:
      th.sim_tick()

    # Check timeout
    assert th.sim_cycle_count() < eff_max_cycles

    th.sim_tick()
    th.sim_tick()
    th.sim_tick()

  finally:
    if opts['dump_textwave']:
      th.print_textwave()
    finalize_verilator( th )
