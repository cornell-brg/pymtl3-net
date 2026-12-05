"""
==========================================================================
pymtl3-net_test.py
==========================================================================
A regression test to test out all possible commands of pymtl3-net script.

Author : Shunning Jiang, Yanghui Ou
  Date : Dec 11, 2019; Dec 5, 2026
"""
import os
import re
from subprocess import check_output, CalledProcessError

import pytest

nets    = [ 'ring', 'torus', 'mesh', 'cmesh', 'bfly' ]
cl_nets = [ 'ring', 'torus', 'mesh' ]

sim_dir = os.path.dirname( os.path.abspath( __file__ ) )
sim     = sim_dir + os.path.sep + 'pymtl3-net'

def command( cmd ):
  print(" ".join(cmd))
  try:
    result = check_output( cmd ).strip()
    return result.decode( 'utf-8', errors='replace' )
  except CalledProcessError as e:
    raise Exception( "Error running simulator!\n\n"
                     "Simulator command line: {cmd}\n\n"
                     "Simulator output:\n {output}"
                     .format( cmd=' '.join(e.cmd), output=e.output ) )

def test_gen():
  for net in nets:
    filename = f"{net}.v"
    if os.path.exists( filename ):
      os.remove( filename )
    command( [ sim, 'gen', net ] )
    assert os.path.exists( filename )

def test_test():
  for net in nets:
    out = command( [ sim, 'test', net ] )
    assert "passed" in out

def test_test_vcd():
  for net in nets:

    for f in os.listdir():
      if f.endswith(".vcd"):
        os.remove(f)

    command( [ sim, 'test', net, '--dump-vcd' ] )

    found = False
    for f in os.listdir():
      if f.startswith( net ) and f.endswith(".vcd"):
        found = True
        break

    assert found, f"{net} test failed to output vcd"

def _parse_sim_stats( out ):
  stats = {}
  for line in out.splitlines():
    m = re.match( r'^(.+?)\s*:\s*([0-9.]+)', line )
    if m:
      stats[ m.group(1).strip() ] = float( m.group(2) )
  return stats

@pytest.mark.parametrize( 'net', nets )
def test_sim( net ):
  out = command( [
    sim, 'sim', net,
    '--warmup-ncycles', '20', '--measure-npackets', '20',
    '--timeout-ncycles', '1000', '--injection-rate', '10',
  ] )
  stats = _parse_sim_stats( out )
  assert stats['packets received'] > 0
  assert stats['#measure packets'] >= 20
  assert stats['average latency'] > 0.0
  assert stats['simulated cycles'] < 1000

@pytest.mark.parametrize( 'net', cl_nets )
def test_sim_cl( net ):
  out = command( [
    sim, 'sim', net, '--cl',
    '--warmup-ncycles', '20', '--measure-npackets', '20',
    '--timeout-ncycles', '1000', '--injection-rate', '10',
  ] )
  stats = _parse_sim_stats( out )
  assert stats['packets received'] > 0
  assert stats['#measure packets'] >= 20
  assert stats['average latency'] > 0.0
  assert stats['simulated cycles'] < 1000

  out_test = command( [ sim, 'test', net, '--cl' ] )
  assert "passed" in out_test
