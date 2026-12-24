"""
==========================================================================
pymtl3-net_test.py
==========================================================================
A regression test to test out all possible commands of pymtl3-net script.

Author : Shunning Jiang, Yanghui Ou
  Date : Dec 11, 2019; Dec 23, 2026
"""
import os
import re
from subprocess import check_output, CalledProcessError

import pytest

nets = [
  'ring', 'torus', 'mesh', 'mesh-credit', 'mesh-mflit',
  'mesh-mflit-credit', 'cmesh', 'bfly',
  'reqresp-xbar', 'reqresp-mesh',
]
rtl_sim_nets = [
  'ring', 'torus', 'mesh', 'mesh-credit', 'cmesh', 'bfly',
  'reqresp-xbar', 'reqresp-mesh',
]
cl_nets = [ 'ring', 'torus', 'mesh' ]

sim_dir = os.path.dirname( os.path.abspath( __file__ ) )
sim     = sim_dir + os.path.sep + 'pymtl3-net'

def command( cmd ):
  print(" ".join(cmd))
  try:
    result = check_output( cmd ).strip()
    return result.decode('utf-8', errors='replace')
  except CalledProcessError as e:
    raise Exception( "Error running simulator!\n\n"
                     "Simulator command line: {cmd}\n\n"
                     "Simulator output:\n {output}"
                     .format( cmd=' '.join(e.cmd), output=e.output ) )

def test_gen():
  for net in nets:
    mod_name = net.replace( '-', '_' )
    filename = f"{mod_name}.v"
    if os.path.exists( filename ):
      os.remove( filename )
    command( [ sim, 'gen', net ] )
    assert os.path.exists( filename )
    with open( filename ) as f:
      content = f.read()
    assert f"module {mod_name}" in content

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

@pytest.mark.parametrize( 'net', rtl_sim_nets )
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

def test_sim_mesh_mflit():
  cases = [ ( '0', '0' ), ( '2', '0' ), ( '2', '1' ), ( '4', '1' ) ]
  for plen, chl_lat in cases:
    out = command( [
      sim, 'sim', 'mesh-mflit',
      '--ncols', '2', '--nrows', '2',
      '--channel-lat', chl_lat, '--plen', plen,
      '--warmup-ncycles', '10', '--measure-npackets', '10',
      '--timeout-ncycles', '1000',
    ] )
    stats = _parse_sim_stats( out )
    assert stats['packets received'] > 0
    assert stats['#measure packets'] >= 10
    assert stats['average latency'] > 0.0
    assert stats['simulated cycles'] < 1000

  out_smoke = command( [
    sim, 'test', 'mesh-mflit',
    '--ncols', '2', '--nrows', '2', '--channel-lat', '1', '--plen', '5',
  ] )
  assert "passed" in out_smoke

def test_sim_mesh_mflit_credit():
  cases = [ ( '2', '0', '2' ), ( '2', '1', '3' ) ]
  for plen, chl_lat, vc in cases:
    out = command( [
      sim, 'sim', 'mesh-mflit-credit',
      '--ncols', '2', '--nrows', '2', '--vc', vc,
      '--channel-lat', chl_lat, '--plen', plen,
      '--warmup-ncycles', '10', '--measure-npackets', '10',
      '--timeout-ncycles', '1000',
    ] )
    stats = _parse_sim_stats( out )
    assert stats['packets received'] > 0
    assert stats['#measure packets'] >= 10
    assert stats['average latency'] > 0.0
    assert stats['simulated cycles'] < 1000

def test_reqresp_cli_modes():
  for topo in ( 'reqresp-xbar', 'reqresp-mesh' ):
    out_rob = command( [
      sim, 'test', topo, '--in-order', '--phit-nbits', '16',
    ] )
    assert 'passed' in out_rob
    out_sim = command( [
      sim, 'sim', topo, '--in-order', '--phit-nbits', '16',
      '--warmup-ncycles', '10', '--measure-npackets', '10',
      '--timeout-ncycles', '1000', '--injection-rate', '10',
    ] )
    stats = _parse_sim_stats( out_sim )
    assert stats['packets received'] > 0
    assert stats['#measure packets'] >= 10
    assert stats['average latency'] > 0.0
