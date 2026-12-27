"""
==========================================================================
sim_utils.py
==========================================================================
Utility functions for pyocn script.

Author: Yanghui Ou
  Date: Sep 24, 2019; Dec 23, 2026

"""
import argparse
import os
import sys
import time
from collections import defaultdict, deque
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
from random import randint, seed

# Hacky way to add pymtl3-net to path
# TODO: remove this line and use globally installed pymtl3-net
sys.path.insert(0, os.path.dirname( os.path.dirname( os.path.abspath(__file__) ) ) )

from pymtl3_net.bflynet import BflyNetworkRTL
from pymtl3_net.cmeshnet import CMeshNetworkRTL
from pymtl3_net.meshnet import (
  MeshNetworkCL,
  MeshNetworkCreditRTL,
  MeshNetworkMflitCreditRTL,
  MeshNetworkMflitRTL,
  MeshNetworkRTL,
)
from pymtl3_net.ocnlib.ifcs.packets import (
  encode_bfly_dst,
  mk_bfly_pkt,
  mk_cmesh_pkt,
  mk_mesh_pkt,
  mk_ring_pkt,
)
from pymtl3_net.ocnlib.ifcs.positions import mk_bfly_pos, mk_mesh_pos, mk_ring_pos
from pymtl3_net.ocnlib.sim.CLNetWrapper import CLNetWrapper
from pymtl3 import *
from pymtl3.passes.backends.verilog import VerilogTranslationPass
from pymtl3.passes import VcdGenerationPass
from pymtl3_net.reqresp import (
  DstLogicAddrSlice,
  DstLogicSingleResp,
  ReqRespMeshRTL,
  ReqRespXbarRTL,
)
from pymtl3_net.ringnet import RingNetworkCL, RingNetworkRTL
from pymtl3_net.torusnet import TorusNetworkCL, TorusNetworkRTL

seed( 0xfaceb00c )


#-------------------------------------------------------------------------
# module level variable
#-------------------------------------------------------------------------

verbose = False

#-------------------------------------------------------------------------
# convenience variable
#-------------------------------------------------------------------------

_green = '\33[32m'
_reset = '\033[0m'
_red   = '\033[31m'

#-------------------------------------------------------------------------
# Verbose print
#-------------------------------------------------------------------------

def vprint( msg='', value=None ):
  if verbose:
    if value is not None:
      print( msg, value )
    else:
      print( msg )

#-------------------------------------------------------------------------
# add_mesh_arg
#-------------------------------------------------------------------------

def _add_mesh_arg( p ):
  p.add_argument( '--ncols', type=int, default=2, metavar='', help='Number of columns.' )
  p.add_argument( '--nrows', type=int, default=2, metavar='', help='Number of rows.' )
  p.add_argument( '--channel-lat', type=int, default=0,  metavar='', help='Channel latency in cycles. 0 means combinational channel.' )
  p.add_argument( '--channel-bw',  type=int, default=32, metavar='', help='Channel bandwidth in bits.' )

#-------------------------------------------------------------------------
# _add_mesh_mflit_arg
#-------------------------------------------------------------------------

def _add_mesh_mflit_arg( p ):
  p.add_argument( '--ncols', type=int, default=2, metavar='',
                  help='Number of columns.' )
  p.add_argument( '--nrows', type=int, default=2, metavar='',
                  help='Number of rows.' )
  p.add_argument(
    '--channel-lat', type=int, default=0, metavar='',
    help='Channel latency in cycles. 0 means combinational channel.',
  )
  p.add_argument( '--channel-bw', type=int, default=32, metavar='',
                  help='Channel (flit) bandwidth in bits.' )
  p.add_argument(
    '--plen', type=int, default=2, metavar='',
    help='Number of payload (body) flits per packet. Default is 2.',
  )
  p.add_argument(
    '--plen-nbits', type=int, default=8, metavar='',
    help='Bitwidth of payload length field in header. Default is 8.',
  )
  p.add_argument(
    '--opaque-nbits', type=int, default=8, metavar='',
    help='Bitwidth of opaque field in header. Default is 8.',
  )

#-------------------------------------------------------------------------
# _add_mesh_credit_arg / _add_mesh_mflit_credit_arg
#-------------------------------------------------------------------------

def _add_mesh_credit_arg( p ):
  _add_mesh_arg( p )
  p.add_argument(
    '--vc', type=int, default=2, metavar='',
    help='Number of virtual channels. Default is 2.',
  )
  p.add_argument(
    '--credit-line', type=int, default=2, metavar='',
    help='Per-VC credit buffer depth. Default is 2.',
  )

def _add_mesh_mflit_credit_arg( p ):
  _add_mesh_mflit_arg( p )
  p.add_argument(
    '--vc', type=int, default=2, metavar='',
    help='Number of virtual channels. Default is 2.',
  )
  p.add_argument(
    '--credit-line', type=int, default=2, metavar='',
    help='Per-VC credit buffer depth. Default is 2.',
  )

#-------------------------------------------------------------------------
# _add_reqresp_xbar_arg / _add_reqresp_mesh_arg
#-------------------------------------------------------------------------

def _add_reqresp_xbar_arg( p ):
  p.add_argument(
    '--num-requesters', type=int, default=2, metavar='',
    help='Number of requester (minion) ports. Default is 2.',
  )
  p.add_argument(
    '--num-responders', type=int, default=2, metavar='',
    help='Number of responder (master) ports. Default is 2.',
  )
  p.add_argument(
    '--max-req-in-flight', type=int, default=4, metavar='',
    help='Max outstanding requests per requester. Default is 4.',
  )
  p.add_argument(
    '--in-order', action='store_true',
    help='Enable strict FIFO response reordering via ReorderBufferRTL.',
  )
  p.add_argument(
    '--phit-nbits', type=int, default=None, metavar='',
    help='Multi-flit phit width in bits (omit for single-flit).',
  )
  p.add_argument(
    '--data-nbits', type=int, default=32, metavar='',
    help='Request/response data payload width in bits. Default is 32.',
  )

def _add_reqresp_mesh_arg( p ):
  p.add_argument( '--ncols', type=int, default=2, metavar='',
                  help='Number of columns.' )
  p.add_argument( '--nrows', type=int, default=2, metavar='',
                  help='Number of rows.' )
  p.add_argument(
    '--max-req-in-flight', type=int, default=4, metavar='',
    help='Max outstanding requests per requester. Default is 4.',
  )
  p.add_argument(
    '--in-order', action='store_true',
    help='Enable strict FIFO response reordering via ReorderBufferRTL.',
  )
  p.add_argument(
    '--phit-nbits', type=int, default=None, metavar='',
    help='Multi-flit phit width in bits (omit for single-flit).',
  )
  p.add_argument(
    '--credit-line', type=int, default=2, metavar='',
    help='Per-VC credit buffer depth. Default is 2.',
  )
  p.add_argument(
    '--channel-lat', type=int, default=0, metavar='',
    help='Channel latency in cycles. 0 means combinational channel.',
  )
  p.add_argument(
    '--data-nbits', type=int, default=32, metavar='',
    help='Request/response data payload width in bits. Default is 32.',
  )

#-------------------------------------------------------------------------
# add_ring_arg
#-------------------------------------------------------------------------

def _add_ring_arg( p ):
  p.add_argument( '--nterminals',  type=int, default=4, metavar='', help='Number of terminals' )
  p.add_argument( '--channel-lat', type=int, default=0,  metavar='', help='Channel latency. 0 means combinational channel.' )
  p.add_argument( '--channel-bw',  type=int, default=32, metavar='', help='Channel bandwidth in bits.' )

#-------------------------------------------------------------------------
# add_torus_arg
#-------------------------------------------------------------------------

def _add_torus_arg( p ):
  p.add_argument( '--ncols', type=int, default=2, metavar='', help='Number of columns.' )
  p.add_argument( '--nrows', type=int, default=2, metavar='', help='Number of rows.' )
  p.add_argument( '--channel-lat', type=int, default=0,  metavar='', help='Channel latency. 0 means combinational channel.' )
  p.add_argument( '--channel-bw',  type=int, default=32, metavar='', help='Channel bandwidth in bits.' )


#-------------------------------------------------------------------------
# add_cmesh_arg
#-------------------------------------------------------------------------

def _add_cmesh_arg( p ):
  p.add_argument( '--ncols', type=int, default=2, metavar='', help='Number of columns.' )
  p.add_argument( '--nrows', type=int, default=2, metavar='', help='Number of rows.' )
  p.add_argument( '--nterminals-each', type=int, default=2, metavar='', help='Number of terminals per router.' )
  p.add_argument( '--channel-lat', type=int, default=0,  metavar='', help='Channel latency. 0 means combinational channel.' )
  p.add_argument( '--channel-bw',  type=int, default=32, metavar='', help='Channel bandwidth in bits.' )

#-------------------------------------------------------------------------
# add_cmesh_arg
#-------------------------------------------------------------------------

def _add_bfly_arg( p ):
  p.add_argument( '--kary', type=int, default=2, metavar='', help='Radix for each router.' )
  p.add_argument( '--nfly', type=int, default=2, metavar='', help='Number of stages.' )
  p.add_argument( '--channel-lat', type=int, default=0,  metavar='', help='Channel latency. 0 means combinational channel.' )
  p.add_argument( '--channel-bw',  type=int, default=32, metavar='', help='Channel bandwidth in bits.' )


#-------------------------------------------------------------------------
# _mk_mesh_net
#-------------------------------------------------------------------------

def _mk_mesh_net( opts ):
  ncols  = opts.ncols
  nrows  = opts.nrows
  nports = opts.ncols * opts.nrows
  payload_nbits = opts.channel_bw
  channel_lat   = opts.channel_lat

  Pos = mk_mesh_pos( ncols, nrows )
  Pkt = mk_mesh_pkt( ncols, nrows, vc=1, payload_nbits=payload_nbits )
  if hasattr( opts, 'cl' ) and opts.cl:
    cl_net = MeshNetworkCL( Pkt, Pos, ncols, nrows, channel_lat )
    net    = CLNetWrapper( Pkt, cl_net, nports )
  else:
    net = MeshNetworkRTL( Pkt, Pos, ncols, nrows, channel_lat )
  return net

#-------------------------------------------------------------------------
# _mk_mesh_mflit_header / _mk_mesh_mflit_net
#-------------------------------------------------------------------------

@lru_cache( maxsize=None )
def _mk_mesh_mflit_header( ncols=2, nrows=2, channel_bw=32,
                           opaque_nbits=8, plen_nbits=8 ):
  assert ncols > 0 and nrows > 0
  XType    = mk_bits( clog2( ncols ) ) if ncols != 1 else Bits1
  YType    = mk_bits( clog2( nrows ) ) if nrows != 1 else Bits1
  OpqType  = mk_bits( opaque_nbits )
  PlenType = mk_bits( plen_nbits )

  min_nbits = 2 * XType.nbits + 2 * YType.nbits + opaque_nbits + plen_nbits
  if channel_bw < min_nbits:
    raise ValueError(
      f'channel_bw ({channel_bw}) must be >= '
      f'minimum header width ({min_nbits})'
    )

  fields = {
    'opaque': OpqType,
    'src_x':  XType,
    'src_y':  YType,
    'dst_x':  XType,
    'dst_y':  YType,
    'plen':   PlenType,
  }
  if channel_bw > min_nbits:
    fields['reserved'] = mk_bits( channel_bw - min_nbits )

  def str_func( s ):
    return f"({s.src_x},{s.src_y})>({s.dst_x},{s.dst_y}):{s.opaque}:L{s.plen}"

  new_name = (
    f"MeshMflitHeader_{ncols}x{nrows}_{channel_bw}_{opaque_nbits}_{plen_nbits}"
  )
  return mk_bitstruct( new_name, fields, namespace = { '__str__': str_func } )

def _mk_mesh_mflit_net( opts ):
  if hasattr( opts, 'cl' ) and opts.cl:
    raise ValueError( 'CL model is not supported for mesh-mflit topology.' )

  ncols        = opts.ncols
  nrows        = opts.nrows
  channel_bw   = opts.channel_bw
  channel_lat  = opts.channel_lat
  opaque_nbits = getattr( opts, 'opaque_nbits', 8 )
  plen_nbits   = getattr( opts, 'plen_nbits',   8 )

  Pos = mk_mesh_pos( ncols, nrows )
  Hdr = _mk_mesh_mflit_header(
    ncols, nrows, channel_bw, opaque_nbits, plen_nbits
  )
  net = MeshNetworkMflitRTL( Hdr, Pos, ncols, nrows )
  if ncols * nrows > 1:
    net.set_param( 'top.channels*.construct', latency=channel_lat )
  return net

#-------------------------------------------------------------------------
# _mk_mesh_credit_net / _mk_mesh_mflit_credit_net
#-------------------------------------------------------------------------

def _mk_mesh_credit_net( opts ):
  if hasattr( opts, 'cl' ) and opts.cl:
    raise ValueError(
      'CL model is not supported for mesh-credit topology.'
    )

  ncols       = opts.ncols
  nrows       = opts.nrows
  vc          = opts.vc
  credit_line = opts.credit_line
  channel_bw  = opts.channel_bw
  channel_lat = opts.channel_lat

  Pos = mk_mesh_pos( ncols, nrows )
  Pkt = mk_mesh_pkt( ncols, nrows, vc=1, payload_nbits=channel_bw )
  net = MeshNetworkCreditRTL(
    Pkt, Pos, ncols=ncols, nrows=nrows,
    vc=vc, credit_line=credit_line,
  )
  if ncols * nrows > 1:
    net.set_param( 'top.channels*.construct', latency=channel_lat )
  return net

def _mk_mesh_mflit_credit_net( opts ):
  if hasattr( opts, 'cl' ) and opts.cl:
    raise ValueError(
      'CL model is not supported for mesh-mflit-credit topology.'
    )

  ncols        = opts.ncols
  nrows        = opts.nrows
  vc           = opts.vc
  credit_line  = opts.credit_line
  channel_bw   = opts.channel_bw
  channel_lat  = opts.channel_lat
  opaque_nbits = getattr( opts, 'opaque_nbits', 8 )
  plen_nbits   = getattr( opts, 'plen_nbits',   8 )

  Pos = mk_mesh_pos( ncols, nrows )
  Hdr = _mk_mesh_mflit_header(
    ncols, nrows, channel_bw, opaque_nbits, plen_nbits
  )
  net = MeshNetworkMflitCreditRTL(
    Hdr, Pos, ncols=ncols, nrows=nrows,
    vc=vc, credit_line=credit_line,
  )
  if ncols * nrows > 1:
    net.set_param( 'top.channels*.construct', latency=channel_lat )
  return net

#-------------------------------------------------------------------------
# _mk_reqresp_types / _mk_reqresp_xbar_net / _mk_reqresp_mesh_net
#-------------------------------------------------------------------------

@lru_cache( maxsize=None )
def _mk_reqresp_types( num_req, num_resp, max_infl, data_nbits ):
  src_nbits  = 0 if num_req  == 1 else clog2( num_req  )
  idx_nbits  = 0 if max_infl == 1 else clog2( max_infl )
  dst_nbits  = 1 if num_resp == 1 else clog2( num_resp )
  tag_nbits  = max( 8,  src_nbits + idx_nbits )
  addr_nbits = max( 16, 6 + dst_nbits )

  ReqT = mk_bitstruct(
    f'ReqRespCliReq_{tag_nbits}_{addr_nbits}_{data_nbits}',
    {
      'opaque' : mk_bits( tag_nbits  ),
      'addr'   : mk_bits( addr_nbits ),
      'data'   : mk_bits( data_nbits ),
    },
  )
  RespT = mk_bitstruct(
    f'ReqRespCliResp_{tag_nbits}_{data_nbits}',
    {
      'opaque' : mk_bits( tag_nbits  ),
      'data'   : mk_bits( data_nbits ),
    },
  )
  return ReqT, RespT

def _mk_reqresp_xbar_net( opts ):
  if hasattr( opts, 'cl' ) and opts.cl:
    raise ValueError(
      'CL model is not supported for reqresp-xbar topology.'
    )

  nreq     = opts.num_requesters
  nresp    = opts.num_responders
  max_infl = opts.max_req_in_flight
  ReqT, RespT = _mk_reqresp_types( nreq, nresp, max_infl, opts.data_nbits )
  DstT = DstLogicSingleResp if nresp == 1 else DstLogicAddrSlice
  return ReqRespXbarRTL(
    ReqT, RespT, nreq, nresp,
    max_req_in_flight=max_infl,
    in_order=opts.in_order,
    DstLogicT=DstT,
    phit_nbits=opts.phit_nbits,
  )

def _mk_reqresp_mesh_net( opts ):
  if hasattr( opts, 'cl' ) and opts.cl:
    raise ValueError(
      'CL model is not supported for reqresp-mesh topology.'
    )

  ncols    = opts.ncols
  nrows    = opts.nrows
  nterm    = ncols * nrows
  max_infl = opts.max_req_in_flight
  ReqT, RespT = _mk_reqresp_types(
    nterm, nterm, max_infl, opts.data_nbits
  )
  DstT = DstLogicSingleResp if nterm == 1 else DstLogicAddrSlice
  net  = ReqRespMeshRTL(
    ReqT, RespT, ncols=ncols, nrows=nrows,
    max_req_in_flight=max_infl,
    in_order=opts.in_order,
    DstLogicT=DstT,
    phit_nbits=opts.phit_nbits,
    credit_line=opts.credit_line,
  )
  if nterm > 1:
    net.set_param( 'top.net.channels*.construct',
                   latency=opts.channel_lat )
  return net

#-------------------------------------------------------------------------
# _mk_ring_net
#-------------------------------------------------------------------------

def _mk_ring_net( opts ):
  nterminals    = opts.nterminals
  payload_nbits = opts.channel_bw
  channel_lat   = opts.channel_lat

  Pos = mk_ring_pos( nterminals )
  Pkt = mk_ring_pkt( nterminals, vc=2, payload_nbits=payload_nbits )
  if hasattr( opts, 'cl' ) and opts.cl:
    cl_net = RingNetworkCL( Pkt, Pos, nterminals, channel_lat )
    net    = CLNetWrapper( Pkt, cl_net, nterminals )
  else:
    net = RingNetworkRTL(
      Pkt, Pos, nterminals, channel_lat, vc=2, credit_line=2
    )
  return net

#-------------------------------------------------------------------------
# _mk_torus_net
#-------------------------------------------------------------------------

def _mk_torus_net( opts ):
  ncols         = opts.ncols
  nrows         = opts.nrows
  nports        = ncols * nrows
  payload_nbits = opts.channel_bw
  channel_lat   = opts.channel_lat

  Pos = mk_mesh_pos( ncols, nrows )
  Pkt = mk_mesh_pkt( ncols, nrows, vc=2, payload_nbits=payload_nbits )
  if hasattr( opts, 'cl' ) and opts.cl:
    cl_net = TorusNetworkCL( Pkt, Pos, ncols, nrows, channel_lat )
    net    = CLNetWrapper( Pkt, cl_net, nports )
  else:
    net = TorusNetworkRTL(
      Pkt, Pos, ncols, nrows, channel_lat, vc=2, credit_line=2
    )
  return net

#-------------------------------------------------------------------------
# _mk_cmesh_net
#-------------------------------------------------------------------------

def _mk_cmesh_net( opts ):
  if hasattr( opts, 'cl' ) and opts.cl:
    raise NotImplementedError( 'CL simulation is not supported for cmesh' )
  ncols = opts.ncols
  nrows = opts.nrows
  payload_nbits = opts.channel_bw
  channel_lat   = opts.channel_lat
  router_ninports  = opts.nterminals_each + 4
  router_noutports = opts.nterminals_each + 4

  Pos = mk_mesh_pos( ncols, nrows )
  Pkt = mk_cmesh_pkt( ncols, nrows, router_ninports, router_noutports,
                      vc=1, payload_nbits=payload_nbits )
  net = CMeshNetworkRTL( Pkt, Pos, ncols, nrows, opts.nterminals_each, channel_lat )
  return net

#-------------------------------------------------------------------------
# _mk_bfly_net
#-------------------------------------------------------------------------

def _mk_bfly_net( opts ):
  if hasattr( opts, 'cl' ) and opts.cl:
    raise NotImplementedError( 'CL simulation is not supported for bfly' )
  kary = opts.kary
  nfly = opts.nfly
  payload_nbits = opts.channel_bw
  channel_lat   = opts.channel_lat

  Pos = mk_bfly_pos( kary, nfly )
  Pkt = mk_bfly_pkt( kary, nfly, vc=1, payload_nbits=payload_nbits )
  net = BflyNetworkRTL( Pkt, Pos, kary, nfly, channel_lat )
  # net.set_param( "top.routers*.construct", k_ary=kary )
  # net.set_param( "top.routers*.route_units*.construct", n_fly=nfly )

  return net

#-------------------------------------------------------------------------
# _gen_dst_id
#-------------------------------------------------------------------------

def _gen_dst_id( pattern, nports, src_id ):
  if pattern == 'urandom':
    return randint( 0, nports-1 )
  elif pattern == 'partition':
    return randint( 0, nports-1 ) & ( nports//2 - 1 ) | ( src_id & ( nports//2 ) )
  elif pattern == 'opposite':
    return ( src_id + nports//2 ) % nports
  elif pattern == 'neighbor':
    return ( src_id + 1 ) % nports
  elif pattern == 'complement':
    return ( nports-1 ) - src_id
  else:
    raise Exception( f'Unkonwn traffic pattern {pattern}' )

#-------------------------------------------------------------------------
# _gen_mesh_net
#-------------------------------------------------------------------------

def _gen_mesh_pkt( opts, timestamp, src_id ):
  ncols = opts.ncols
  nrows = opts.nrows
  payload_nbits = opts.channel_bw
  nports = ncols * nrows

  x_type = mk_bits( clog2( opts.ncols ) ) if opts.ncols != 1 else Bits1
  y_type = mk_bits( clog2( opts.nrows ) ) if opts.nrows != 1 else Bits1

  pkt = mk_mesh_pkt( ncols, nrows, vc=1, payload_nbits=payload_nbits )()
  pkt.payload = timestamp

  dst_id    = _gen_dst_id( opts.pattern, nports, src_id )
  pkt.src_x = x_type( src_id %  ncols )
  pkt.src_y = y_type( src_id // ncols )
  pkt.dst_x = x_type( dst_id %  ncols )
  pkt.dst_y = y_type( dst_id // ncols )

  return pkt

#-------------------------------------------------------------------------
# _gen_mesh_mflit_pkt
#-------------------------------------------------------------------------

def _gen_mesh_mflit_pkt( opts, timestamp, src_id ):
  ncols        = opts.ncols
  nrows        = opts.nrows
  channel_bw   = opts.channel_bw
  plen         = getattr( opts, 'plen', 2 )
  plen_nbits   = getattr( opts, 'plen_nbits', 8 )
  opaque_nbits = getattr( opts, 'opaque_nbits', 8 )
  nports       = ncols * nrows

  if plen < 0 or plen >= ( 1 << plen_nbits ):
    max_plen = ( 1 << plen_nbits ) - 1
    raise ValueError( f'plen ({plen}) must be in [0, {max_plen}]' )

  x_type = mk_bits( clog2( ncols ) ) if ncols != 1 else Bits1
  y_type = mk_bits( clog2( nrows ) ) if nrows != 1 else Bits1
  p_type = mk_bits( channel_bw )
  Hdr    = _mk_mesh_mflit_header(
    ncols, nrows, channel_bw, opaque_nbits, plen_nbits
  )

  dst_id = _gen_dst_id( opts.pattern, nports, src_id )
  ts_int = int( timestamp )

  hdr = Hdr()
  hdr.src_x = x_type( src_id %  ncols )
  hdr.src_y = y_type( src_id // ncols )
  hdr.dst_x = x_type( dst_id %  ncols )
  hdr.dst_y = y_type( dst_id // ncols )
  hdr.plen  = mk_bits( plen_nbits )( plen )

  if plen > 0:
    hdr.opaque = mk_bits( opaque_nbits )( 0 )
    body       = [ p_type( ts_int, trunc_int=True ) ]
    for k in range( 1, plen ):
      body.append( p_type( 0xface0000 + k, trunc_int=True ) )
    return [ hdr.to_bits() ] + body
  else:
    if hasattr( hdr, 'reserved' ):
      res_type     = Hdr.get_field_type( 'reserved' )
      hdr.reserved = res_type( ts_int, trunc_int=True )
    else:
      hdr.opaque = mk_bits( opaque_nbits )( ts_int, trunc_int=True )
    return [ hdr.to_bits() ]

#-------------------------------------------------------------------------
# _gen_ring_net
#-------------------------------------------------------------------------

def _gen_ring_pkt( opts, timestamp, src_id ):
  payload_nbits = opts.channel_bw
  nports = opts.nterminals

  id_type = mk_bits( clog2( nports ) )

  pkt = mk_ring_pkt( nports, vc=2, payload_nbits=payload_nbits )()
  pkt.payload = timestamp

  dst_id  = _gen_dst_id( opts.pattern, nports, src_id )
  pkt.src = id_type( src_id )
  pkt.dst = id_type( dst_id )

  return pkt

#-------------------------------------------------------------------------
# _gen_torus_net
#-------------------------------------------------------------------------

def _gen_torus_pkt( opts, timestamp, src_id ):
  ncols = opts.ncols
  nrows = opts.nrows
  payload_nbits = opts.channel_bw
  nports = ncols * nrows

  x_type = mk_bits( clog2( opts.ncols ) ) if opts.ncols != 1 else Bits1
  y_type = mk_bits( clog2( opts.nrows ) ) if opts.nrows != 1 else Bits1

  pkt = mk_mesh_pkt( ncols, nrows, vc=2, payload_nbits=payload_nbits )()
  pkt.payload = timestamp

  dst_id    = _gen_dst_id( opts.pattern, nports, src_id )
  pkt.src_x = x_type( src_id %  ncols )
  pkt.src_y = y_type( src_id // ncols )
  pkt.dst_x = x_type( dst_id %  ncols )
  pkt.dst_y = y_type( dst_id // ncols )
  pkt.vc_id = b1(0)

  return pkt

#-------------------------------------------------------------------------
# _gen_cmesh_net
#-------------------------------------------------------------------------

def _gen_cmesh_pkt( opts, timestamp, src_id ):
  ncols = opts.ncols
  nrows = opts.nrows
  nterminals_each = opts.nterminals_each
  payload_nbits   = opts.channel_bw
  nports          = ncols * nrows * nterminals_each

  router_ninports  = opts.nterminals_each + 4
  router_noutports = opts.nterminals_each + 4

  x_type = mk_bits( clog2( ncols ) ) if ncols != 1 else Bits1
  y_type = mk_bits( clog2( nrows ) ) if nrows != 1 else Bits1
  t_type = ( mk_bits( clog2( nterminals_each ) )
             if nterminals_each != 1 else Bits1 )

  pkt = mk_cmesh_pkt( ncols, nrows, router_ninports, router_noutports,
                      vc=1, payload_nbits=payload_nbits )()
  pkt.payload = timestamp

  dst_id      = _gen_dst_id( opts.pattern, nports, src_id )
  pkt.src_x   = x_type( ( src_id//nterminals_each ) %  ncols )
  pkt.src_y   = y_type( ( src_id//nterminals_each ) // ncols )
  pkt.dst_x   = x_type( ( dst_id//nterminals_each ) %  ncols )
  pkt.dst_y   = y_type( ( dst_id//nterminals_each ) // ncols )
  pkt.dst_ter = t_type( dst_id % nterminals_each )

  return pkt

#-------------------------------------------------------------------------
# _gen_bfly_net
#-------------------------------------------------------------------------

def _gen_bfly_pkt( opts, timestamp, src_id ):
  kary          = opts.kary
  nfly          = opts.nfly
  payload_nbits = opts.channel_bw
  nports        = opts.kary ** opts.nfly

  id_type = mk_bits( clog2( nports ) )

  pkt = mk_bfly_pkt( kary, nfly, vc=1, payload_nbits=payload_nbits )()
  pkt.payload = timestamp

  dst_id  = _gen_dst_id( opts.pattern, nports, src_id )
  pkt.src = id_type( src_id )
  pkt.dst = encode_bfly_dst( kary, nfly, dst_id )

  return pkt

#-------------------------------------------------------------------------
# dictionaries
#-------------------------------------------------------------------------

_mflit_topos     = { 'mesh-mflit',  'mesh-mflit-credit' }
_credit_vc_topos = { 'mesh-credit', 'mesh-mflit-credit' }
_reqresp_topos   = { 'reqresp-xbar', 'reqresp-mesh' }

_net_arg_dict = {
  'mesh'              : _add_mesh_arg,
  'mesh-credit'       : _add_mesh_credit_arg,
  'mesh-mflit'        : _add_mesh_mflit_arg,
  'mesh-mflit-credit' : _add_mesh_mflit_credit_arg,
  'ring'              : _add_ring_arg,
  'torus'             : _add_torus_arg,
  'cmesh'             : _add_cmesh_arg,
  'bfly'              : _add_bfly_arg,
  'reqresp-xbar'      : _add_reqresp_xbar_arg,
  'reqresp-mesh'      : _add_reqresp_mesh_arg,
}

_net_inst_dict = {
  'mesh'              : _mk_mesh_net,
  'mesh-credit'       : _mk_mesh_credit_net,
  'mesh-mflit'        : _mk_mesh_mflit_net,
  'mesh-mflit-credit' : _mk_mesh_mflit_credit_net,
  'ring'              : _mk_ring_net,
  'torus'             : _mk_torus_net,
  'cmesh'             : _mk_cmesh_net,
  'bfly'              : _mk_bfly_net,
  'reqresp-xbar'      : _mk_reqresp_xbar_net,
  'reqresp-mesh'      : _mk_reqresp_mesh_net,
}

_net_nports_dict = {
  'mesh'              : lambda opts: opts.ncols * opts.nrows,
  'mesh-credit'       : lambda opts: opts.ncols * opts.nrows,
  'mesh-mflit'        : lambda opts: opts.ncols * opts.nrows,
  'mesh-mflit-credit' : lambda opts: opts.ncols * opts.nrows,
  'ring'              : lambda opts: opts.nterminals,
  'torus'             : lambda opts: opts.ncols * opts.nrows,
  'cmesh'             : lambda opts: opts.ncols * opts.nrows * opts.nterminals_each,
  'bfly'              : lambda opts: opts.kary ** opts.nfly,
  'reqresp-xbar'      : lambda opts: opts.num_requesters,
  'reqresp-mesh'      : lambda opts: opts.ncols * opts.nrows,
}

_pkt_gen_dict = {
  'mesh'              : _gen_mesh_pkt,
  'mesh-credit'       : _gen_mesh_pkt,
  'mesh-mflit'        : _gen_mesh_mflit_pkt,
  'mesh-mflit-credit' : _gen_mesh_mflit_pkt,
  'ring'              : _gen_ring_pkt,
  'torus'             : _gen_torus_pkt,
  'cmesh'             : _gen_cmesh_pkt,
  'bfly'              : _gen_bfly_pkt,
}

#-------------------------------------------------------------------------
# mk_net_arg_parser
#-------------------------------------------------------------------------

def mk_net_arg_parser( topo ):
  if not topo in _net_arg_dict:
    raise Exception( f'Unknown network topology {topo}' )

  p = argparse.ArgumentParser(
    # description = f'{topo}',
    usage = f'./pymtl3-net sim {topo} [<flags>]',
  )
  _net_arg_dict[ topo ]( p )
  return p

#-------------------------------------------------------------------------
# mk_net_inst
#-------------------------------------------------------------------------

def mk_net_inst( topo, opts ):
  if not topo in _net_arg_dict:
    raise Exception( f'Unknown network topology {topo}' )
  return _net_inst_dict[ topo ]( opts )

#-------------------------------------------------------------------------
# get_nports
#-------------------------------------------------------------------------

def get_nports( topo,  opts ):
  if not topo in _net_arg_dict:
    raise Exception( f'Unknown network topology {topo}' )
  return _net_nports_dict[ topo ]( opts )

#-------------------------------------------------------------------------
# SimResult
#-------------------------------------------------------------------------

@dataclass
class SimResult:
  injection_rate  : int   = 0
  avg_latency     : float = 0.0
  total_generated : int   = 0
  mpkt_received   : int   = 0
  total_received  : int   = 0
  sim_ncycles     : int   = 0
  elapsed_time    : float = 0.0
  timeout         : bool  = False

  def print_result( self ):
    print( f'injection_rate    : {self.injection_rate} %' )
    print( f'average latency   : {self.avg_latency:.2f}'   )
    print( f'simulated cycles  : {self.sim_ncycles}'       )
    print( f'packets generated : {self.total_generated}'   )
    print( f'packets received  : {self.total_received}'    )
    print( f'#measure packets  : {self.mpkt_received}'     )
    print( f'elapsed time      : {self.elapsed_time:.2f} sec'  )

  def to_row( self ):
    speed = ( self.sim_ncycles / self.elapsed_time
              if self.elapsed_time > 0 else 0.0 )
    return (
      f'| {self.injection_rate:4} | {self.avg_latency:8.2f} | '
      f'{speed:5.1f} |'
    )

#-------------------------------------------------------------------------
# _sim_reqresp
#-------------------------------------------------------------------------

def _sim_reqresp( topo, opts ):
  nreq     = ( opts.num_requesters if topo == 'reqresp-xbar'
               else opts.ncols * opts.nrows )
  nresp    = ( opts.num_responders if topo == 'reqresp-xbar'
               else opts.ncols * opts.nrows )
  max_infl = opts.max_req_in_flight
  ReqT, RespT = _mk_reqresp_types( nreq, nresp, max_infl, opts.data_nbits )
  TagT        = ReqT.get_field_type( 'opaque' )
  DataT       = ReqT.get_field_type( 'data'   )

  vprint( f' - instantiating {topo} ({nreq} req x {nresp} resp)' )
  net = mk_net_inst( topo, opts )

  if opts.dump_vcd:
    vprint( ' - enabling vcd dumping' )
    net.set_metadata(
      VcdGenerationPass.vcd_file_name, f'{topo}-{nreq}-test'
    )

  vprint( f' - elaborating {topo}' )
  net.elaborate()
  net.apply( DefaultPassGroup() )

  vprint( ' - resetting network' )
  net.sim_reset()
  net.sim_tick()

  src_q  = [ deque() for _ in range( nreq  ) ]
  resp_q = [ deque() for _ in range( nresp ) ]
  seq    = [ 0       for _ in range( nreq  ) ]

  warmup_ncycles   = opts.warmup_ncycles
  measure_npackets = opts.measure_npackets * 2
  timeout_ncycles  = opts.timeout_ncycles
  injection_rate   = opts.injection_rate

  ncycles         = 0
  total_generated = 0
  mpkt_generated  = 0
  mpkt_received   = 0
  total_received  = 0
  total_latency   = 0

  for i in range( nreq ):
    net.minion[i].resp.rdy @= 1

  start_time = time.monotonic()

  while True:
    # Generate requests into per-requester source queues
    for i in range( nreq ):
      if randint( 1, 100 ) <= injection_rate:
        if ncycles <= warmup_ncycles:
          ts = 0
        elif mpkt_generated < measure_npackets:
          ts = ncycles
          mpkt_generated += 1
        else:
          ts = 0

        bank = _gen_dst_id( opts.pattern, nresp, i % nresp )
        tag  = TagT( seq[i], trunc_int=True )
        seq[i] += 1
        addr = ( bank << 6 ) | ( i & 0x3f )
        req  = ReqT( tag, addr, DataT( ts, trunc_int=True ) )
        src_q[i].append( req )
        total_generated += 1

    # Drive minion.req and master.req.rdy / master.resp
    for i in range( nreq ):
      if src_q[i]:
        net.minion[i].req.msg @= src_q[i][0]
        net.minion[i].req.val @= 1
      else:
        net.minion[i].req.val @= 0

    for j in range( nresp ):
      net.master[j].req.rdy @= int( len( resp_q[j] ) < 64 )
      if resp_q[j]:
        net.master[j].resp.msg @= resp_q[j][0]
        net.master[j].resp.val @= 1
      else:
        net.master[j].resp.val @= 0

    net.sim_eval_combinational()

    # Observe handshakes
    for i in range( nreq ):
      if net.minion[i].req.val and net.minion[i].req.rdy:
        src_q[i].popleft()
      if net.minion[i].resp.val:
        total_received += 1
        ts = int( net.minion[i].resp.msg.data )
        if ts > 0:
          total_latency += ( ncycles - ts )
          mpkt_received += 1

    new_resps = []
    for j in range( nresp ):
      if net.master[j].resp.val and net.master[j].resp.rdy:
        resp_q[j].popleft()
      if net.master[j].req.val and net.master[j].req.rdy:
        m_req = net.master[j].req.msg
        new_resps.append(
          ( j, RespT( int( m_req.opaque ), int( m_req.data ) ) )
        )

    for j, r in new_resps:
      resp_q[j].append( r )

    if ( mpkt_received >= opts.measure_npackets and
         mpkt_generated == measure_npackets ):
      elapsed_time = time.monotonic() - start_time
      avg_lat = ( float( total_latency ) / mpkt_received
                  if mpkt_received > 0 else 0.0 )
      return SimResult(
        injection_rate=injection_rate,
        avg_latency=avg_lat,
        total_generated=total_generated,
        mpkt_received=mpkt_received,
        total_received=total_received,
        sim_ncycles=ncycles,
        elapsed_time=elapsed_time,
        timeout=False,
      )

    elif ncycles >= timeout_ncycles:
      elapsed_time = time.monotonic() - start_time
      avg_lat = ( float( total_latency ) / mpkt_received
                  if mpkt_received > 0 else 0.0 )
      vprint( ' - TIMEOUT!' )
      return SimResult(
        injection_rate=injection_rate,
        avg_latency=avg_lat,
        total_generated=total_generated,
        mpkt_received=mpkt_received,
        total_received=total_received,
        sim_ncycles=ncycles,
        elapsed_time=elapsed_time,
        timeout=True,
      )

    if opts.trace:
      print( f'{ncycles:3}: {net.line_trace()}' )

    net.sim_tick()
    ncycles += 1

#-------------------------------------------------------------------------
# net_simulate
#-------------------------------------------------------------------------
# TODO: dump vcd

def net_simulate( topo, opts ):
  if not topo in _net_arg_dict:
    raise Exception( f'Unknown network topology {topo}' )

  if topo in _reqresp_topos:
    return _sim_reqresp( topo, opts )

  # Metadata
  nports       = get_nports( topo, opts )
  p_type       = mk_bits( opts.channel_bw )
  is_mflit     = topo in _mflit_topos
  is_credit_vc = topo in _credit_vc_topos
  vc           = opts.vc if is_credit_vc else 1

  if is_mflit:
    Hdr = _mk_mesh_mflit_header(
      opts.ncols, opts.nrows, opts.channel_bw,
      getattr( opts, 'opaque_nbits', 8 ),
      getattr( opts, 'plen_nbits',   8 ),
    )
    if is_credit_vc:
      rx_rem = [ [ 0 for _ in range( vc ) ] for _ in range( nports ) ]
      rx_ts  = [ [ 0 for _ in range( vc ) ] for _ in range( nports ) ]
    else:
      rx_rem = [ 0 for _ in range( nports ) ]
      rx_ts  = [ 0 for _ in range( nports ) ]
    mflit_tx_ts = defaultdict( deque )

  # Instantiate network instance
  vprint( f' - instantiating {topo} with {nports} terminals')
  net = mk_net_inst( topo, opts )

  # Infinite source queues
  if is_credit_vc:
    src_q = [ [ deque() for _ in range( vc ) ] for _ in range( nports ) ]
  else:
    src_q = [ deque() for _ in range( nports ) ]

  if opts.dump_vcd:
    vprint( f' - enabling vcd dumping' )
    net.set_metadata( VcdGenerationPass.vcd_file_name, f'{topo}-{nports}-test' )

  # Elaborating network instance
  vprint( f' - elaborating {topo}' )
  net.elaborate()
  net.apply( DefaultPassGroup() )

  vprint( f' - resetting network')
  net.sim_reset()
  net.sim_tick()

  # Constants

  warmup_ncycles   = opts.warmup_ncycles
  measure_npackets = opts.measure_npackets * 2
  timeout_ncycles  = opts.timeout_ncycles


  vprint( f' - simulation starts' )
  vprint( f' - #measure generated / #measure injected / total generated ---- #measure received / total received')

  injection_rate  = opts.injection_rate
  ncycles         = 0
  total_generated = 0
  mpkt_generated  = 0
  mpkt_received   = 0
  total_received  = 0
  total_latency   = 0
  all_received    = 0
  mpkt_injected   = 0

  for i in range( nports ):
    if is_credit_vc:
      for v in range( vc ):
        net.send[i][v].rdy @= 1
    else:
      net.send[i].rdy @= 1 # Always ready

  # Run simulation

  start_time = time.monotonic()

  while True:

    # Generate packets into source queues

    for i in range( nports ):
      if randint( 1, 100 ) <= injection_rate:

        # Warmup phase - inject non-measure packet

        if ncycles <= warmup_ncycles:
          is_measure = False
          pkt        = _pkt_gen_dict[ topo ]( opts, p_type(0), i )

        # Sample phase - inject measure packet

        elif mpkt_generated < measure_npackets:
          is_measure = True
          pkt = _pkt_gen_dict[ topo ](
            opts, p_type( ncycles, trunc_int=True ), i
          )
          mpkt_generated += 1

        # Drain phase - just inject

        else:
          is_measure = False
          pkt        = _pkt_gen_dict[ topo ]( opts, p_type(0), i )

        total_generated += 1
        if is_credit_vc:
          v = randint( 0, vc - 1 )
          if is_mflit:
            hdr = Hdr.from_bits( pkt[0] )
            key = ( v, hdr.src_x.uint(), hdr.src_y.uint(),
                    hdr.dst_x.uint(), hdr.dst_y.uint() )
            mflit_tx_ts[ key ].append( ncycles if is_measure else 0 )
            src_q[i][v].append( ( pkt[0], is_measure ) )
            for flit in pkt[1:]:
              src_q[i][v].append( ( flit, False ) )
          else:
            src_q[i][v].append( pkt )
        elif is_mflit:
          hdr = Hdr.from_bits( pkt[0] )
          key = ( hdr.src_x.uint(), hdr.src_y.uint(),
                  hdr.dst_x.uint(), hdr.dst_y.uint() )
          mflit_tx_ts[ key ].append( ncycles if is_measure else 0 )
          src_q[i].append( ( pkt[0], is_measure ) )
          for flit in pkt[1:]:
            src_q[i].append( ( flit, False ) )
        else:
          src_q[i].append( pkt )

    # Drive all input ports independent of rdy

    for i in range( nports ):
      if is_credit_vc:
        for v in range( vc ):
          if len( src_q[i][v] ) > 0:
            net.recv[i][v].msg @= (
              src_q[i][v][0][0] if is_mflit else src_q[i][v][0]
            )
            net.recv[i][v].val @= 1
          else:
            net.recv[i][v].val @= 0
      elif len( src_q[i] ) > 0:
        net.recv[i].msg @= src_q[i][0][0] if is_mflit else src_q[i][0]
        net.recv[i].val @= 1
      else:
        net.recv[i].val @= 0

    # Settle combinational logic before observing val/rdy handshakes

    net.sim_eval_combinational()

    # Observe input and output handshakes

    for i in range( nports ):
      if is_credit_vc:
        for v in range( vc ):
          if net.recv[i][v].val and net.recv[i][v].rdy:
            if is_mflit:
              _, is_measure_head = src_q[i][v].popleft()
              if is_measure_head:
                mpkt_injected += 1
            else:
              recv_pkt = src_q[i][v].popleft()
              if int( recv_pkt.payload ) > 0:
                mpkt_injected += 1

          if net.send[i][v].val:
            if is_mflit:
              if rx_rem[i][v] == 0:
                hdr  = Hdr.from_bits( net.send[i][v].msg )
                plen = hdr.plen.uint()
                key  = ( v, hdr.src_x.uint(), hdr.src_y.uint(),
                         hdr.dst_x.uint(), hdr.dst_y.uint() )
                assert ( i == hdr.dst_y.uint() * opts.ncols +
                              hdr.dst_x.uint() )
                tx_ts = mflit_tx_ts[ key ].popleft()
                if plen == 0:
                  total_received += 1
                  if tx_ts > 0:
                    total_latency += ( ncycles - tx_ts )
                    mpkt_received += 1
                else:
                  rx_rem[i][v] = plen
                  rx_ts[i][v]  = tx_ts
              else:
                rx_rem[i][v] -= 1
                if rx_rem[i][v] == 0:
                  total_received += 1
                  if rx_ts[i][v] > 0:
                    total_latency += ( ncycles - rx_ts[i][v] )
                    mpkt_received += 1
            else:
              total_received += 1
              if int( net.send[i][v].msg.payload ) > 0:
                timestamp      = int( net.send[i][v].msg.payload )
                total_latency += ( ncycles - timestamp )
                mpkt_received += 1
      else:
        if net.recv[i].val and net.recv[i].rdy:
          if is_mflit:
            _, is_measure_head = src_q[i].popleft()
            if is_measure_head:
              mpkt_injected += 1
          else:
            recv_pkt = src_q[i].popleft()
            if int( recv_pkt.payload ) > 0:
              mpkt_injected += 1

        if net.send[i].val:
          if is_mflit:
            if rx_rem[i] == 0:
              hdr  = Hdr.from_bits( net.send[i].msg )
              plen = hdr.plen.uint()
              key  = ( hdr.src_x.uint(), hdr.src_y.uint(),
                       hdr.dst_x.uint(), hdr.dst_y.uint() )
              assert i == hdr.dst_y.uint() * opts.ncols + hdr.dst_x.uint()
              tx_ts = mflit_tx_ts[ key ].popleft()
              if plen == 0:
                total_received += 1
                if tx_ts > 0:
                  total_latency += ( ncycles - tx_ts )
                  mpkt_received += 1
              else:
                rx_rem[i] = plen
                rx_ts[i]  = tx_ts
            else:
              rx_rem[i] -= 1
              if rx_rem[i] == 0:
                total_received += 1
                if rx_ts[i] > 0:
                  total_latency += ( ncycles - rx_ts[i] )
                  mpkt_received += 1
          else:
            total_received += 1
            if int( net.send[i].msg.payload ) > 0:
              timestamp      = int( net.send[i].msg.payload )
              total_latency += ( ncycles - timestamp )
              mpkt_received += 1

    # Check finish

    if ( mpkt_received >= opts.measure_npackets and
         mpkt_generated == measure_npackets ):
      elapsed_time = time.monotonic() - start_time
      avg_lat = ( float( total_latency ) / mpkt_received
                  if mpkt_received > 0 else 0.0 )
      result = SimResult()
      result.injection_rate  = injection_rate
      result.avg_latency     = avg_lat
      result.total_generated = total_generated
      result.mpkt_received   = mpkt_received
      result.total_received  = total_received
      result.sim_ncycles     = ncycles
      result.elapsed_time    = elapsed_time
      return result

    elif ncycles >= timeout_ncycles:
      elapsed_time = time.monotonic() - start_time
      avg_lat = ( float( total_latency ) / mpkt_received
                  if mpkt_received > 0 else 0.0 )
      result = SimResult()
      result.injection_rate  = injection_rate
      result.avg_latency     = avg_lat
      result.total_generated = total_generated
      result.mpkt_received   = mpkt_received
      result.total_received  = total_received
      result.sim_ncycles     = ncycles
      result.elapsed_time    = elapsed_time
      result.timeout         = True
      vprint( ' - TIMEOUT!' )
      return result

    # Advance simulation

    if opts.trace:
      print( f'{ncycles:3}: {net.line_trace()}' )

    if opts.verbose and ncycles % 100 == 1:
      print( f'{ncycles:4}: gen {mpkt_generated}/{mpkt_injected}/{total_generated} recv {mpkt_received}/{total_received}' )

    net.sim_tick()
    ncycles += 1

#-------------------------------------------------------------------------
# net_simulate_cl
#-------------------------------------------------------------------------

def net_simulate_cl( topo, opts ):
  if not topo in _net_arg_dict:
    raise Exception( f'Unknown network topology {topo}' )

  # Metadata
  nports = get_nports( topo, opts )
  p_type = mk_bits( opts.channel_bw )

  # Instantiate network instance
  vprint( f' - instantiating {topo} with {nports} terminals')
  net = mk_net_inst( topo, opts )

  # Infinite source queues
  src_q = [ deque() for _ in range( nports ) ]

  # Elaborating network instance
  vprint( f' - elaborating {topo}' )
  net.elaborate()
  net.apply( DefaultPassGroup() )

  vprint( f' - resetting network')
  net.sim_reset()
  net.sim_tick()

  # Constants

  warmup_ncycles   = opts.warmup_ncycles
  measure_npackets = opts.measure_npackets * 2
  timeout_ncycles  = opts.timeout_ncycles

  vprint( f' - simulation starts' )
  vprint( f' - #measure generated / #measure injected / total generated  #measure received / total received')
  injection_rate  = max( 1, opts.injection_rate )
  ncycles         = 0
  total_generated = 0
  mpkt_generated  = 0
  mpkt_received   = 0
  total_received  = 0
  total_latency   = 0
  all_received    = 0
  mpkt_injected   = 0

  # Run simulation

  start_time = time.monotonic()

  while True:
    for i in range( nports ):

      # Inject packets to source queue
      if randint(1,100) <= injection_rate:

        # TODO: use number of packets
        # Warmup phase - inject non-measure packet
        if ncycles <= warmup_ncycles:
          # FIXME: we may want to convert ncycles to bits
          pkt = _pkt_gen_dict[ topo ]( opts, p_type(0), i )

        # Sample phase - inject measure packet
        elif mpkt_generated < measure_npackets:
          pkt = _pkt_gen_dict[ topo ](
            opts, p_type( ncycles, trunc_int=True ), i
          )
          mpkt_generated += 1

        # Drain phase - just inject
        else:
          pkt = _pkt_gen_dict[ topo ]( opts, p_type(0), i )

        total_generated += 1
        src_q[i].append( pkt )

      # Inject packets from source queue to network
      if len( src_q[i] ) > 0 and net.recv[i].rdy():
        recv_pkt = src_q[i].popleft()
        net.recv[i]( recv_pkt )
        if int(recv_pkt.payload) > 0:
          mpkt_injected += 1

      # Receive packets from network
      if net.give[i].rdy():
        total_received += 1
        recv_pkt = net.give[i]()
        if int(recv_pkt.payload) > 0:
          timestamp = int(recv_pkt.payload)
          total_latency += ( ncycles - timestamp )
          mpkt_received += 1

      # Check finish

      if ( mpkt_received >= opts.measure_npackets and
           mpkt_generated == measure_npackets ):
        elapsed_time = time.monotonic() - start_time
        avg_lat = ( float( total_latency ) / mpkt_received
                    if mpkt_received > 0 else 0.0 )
        result = SimResult()
        result.injection_rate  = injection_rate
        result.avg_latency     = avg_lat
        result.total_generated = total_generated
        result.mpkt_received   = mpkt_received
        result.total_received  = total_received
        result.sim_ncycles     = ncycles
        result.elapsed_time    = elapsed_time
        return result

      elif ncycles >= timeout_ncycles:
        elapsed_time = time.monotonic() - start_time
        avg_lat = ( float( total_latency ) / mpkt_received
                    if mpkt_received > 0 else 0.0 )
        result = SimResult()
        result.injection_rate  = injection_rate
        result.avg_latency     = avg_lat
        result.total_generated = total_generated
        result.mpkt_received   = mpkt_received
        result.total_received  = total_received
        result.sim_ncycles     = ncycles
        result.elapsed_time    = elapsed_time
        result.timeout         = True
        vprint( ' - TIMEOUT!' )
        return result

    # Advance simulation

    if opts.trace:
      print( f'{ncycles:3}: {net.line_trace()}' )

    if opts.verbose and ncycles % 100 == 1:
      print( f'{ncycles:4}: gen {mpkt_generated}/{mpkt_injected}/{total_generated} recv {mpkt_received}/{total_received}' )

    net.sim_tick()
    ncycles += 1

#-------------------------------------------------------------------------
# net_simulate_sweep
#-------------------------------------------------------------------------

def net_simulate_sweep( topo, opts ):

  print( f'Topology: {topo} Pattern: {opts.pattern}' )

  result_lst = []

  cur_inj       = 0
  pre_inj       = 0
  cur_avg_lat   = 0.0
  pre_avg_lat   = 0.0
  zero_load_lat = 0.0
  slope         = 0.0
  step          = opts.sweep_step
  threshold    = opts.sweep_thresh

  sim_func = net_simulate if not opts.cl else net_simulate_cl

  while cur_avg_lat <= threshold and cur_inj <= 100:
    new_opts = deepcopy( opts )
    new_opts.injection_rate = max( 1, cur_inj )

    vprint()
    vprint( '-'*74 )
    vprint( f'injection_rate : {cur_inj} %' )
    vprint( '-'*74 )
    vprint()

    result = sim_func( topo, new_opts )
    result_lst.append( result )

    if opts.verbose:
      result.print_result()

    cur_avg_lat = result.avg_latency

    if cur_inj == 0:
      zero_load_lat = cur_avg_lat

    else:
      slope = ( cur_avg_lat - pre_avg_lat ) / ( cur_inj - pre_inj )
      if slope >= 1.0:
        step = max( 1, step // 2 )

    pre_inj =  cur_inj
    cur_inj += step
    pre_avg_lat = cur_avg_lat

  # Print table TODO: more informative?

  print()
  print( '+------+----------+-------+' )
  print( '| inj% | avg. lat | speed |' )
  print( '+------+----------+-------+' )

  for r in result_lst:
    print( f'{r.to_row()}' )

  print( '+------+----------+-------+' )

#-------------------------------------------------------------------------
# gen_verilog
#-------------------------------------------------------------------------

def gen_verilog( topo, opts ):
  mod_name = topo.replace( '-', '_' )
  os.system(f'[ ! -e {mod_name}.sv ] || rm {mod_name}.sv')

  vprint( f' - instantiating {topo}')
  net = mk_net_inst( topo, opts )

  vprint( f' - elaborating {topo}')
  net.elaborate()

  vprint( f' - applying translation pass' )
  net.set_metadata( VerilogTranslationPass.enable, True )
  net.set_metadata( VerilogTranslationPass.explicit_module_name, mod_name )
  net.apply( VerilogTranslationPass() )

  translated_top_module = net.get_metadata( VerilogTranslationPass.translated_top_module )
  os.system(f'mv {translated_top_module}__pickled.v {mod_name}.v')

#-------------------------------------------------------------------------
# _smoke_reqresp
#-------------------------------------------------------------------------

def _smoke_reqresp( topo, opts ):
  nreq     = ( opts.num_requesters if topo == 'reqresp-xbar'
               else opts.ncols * opts.nrows )
  nresp    = ( opts.num_responders if topo == 'reqresp-xbar'
               else opts.ncols * opts.nrows )
  max_infl = opts.max_req_in_flight
  ReqT, RespT = _mk_reqresp_types( nreq, nresp, max_infl, opts.data_nbits )

  vprint( f' - instantiating {topo} ({nreq} req x {nresp} resp)' )
  net = mk_net_inst( topo, opts )

  if opts.dump_vcd:
    vprint( ' - enabling vcd dumping' )
    net.set_metadata(
      VcdGenerationPass.vcd_file_name, f'{topo}-{nreq}-test'
    )

  vprint( f' - elaborating {topo}' )
  net.elaborate()
  net.apply( DefaultPassGroup() )
  net.sim_reset()
  net.sim_tick()

  dst_bank = nresp - 1
  reqs     = [
    ReqT( 0xa5, ( dst_bank << 6 ) | 0x1, 0x1024 ),
    ReqT( 0x5a, 0x2,                     0x2048 ),
  ]
  exp      = [ RespT( 0xa5, 0x1024 ), RespT( 0x5a, 0x2048 ) ]
  resp_q   = [ deque() for _ in range( nresp ) ]
  got      = []
  tx_idx   = 0
  ncycles  = 0

  for i in range( nreq ):
    net.minion[i].resp.rdy @= 1
    if i > 0:
      net.minion[i].req.val @= 0

  while len( got ) < len( exp ) and ncycles < 1000:
    if tx_idx < len( reqs ):
      net.minion[0].req.msg @= reqs[ tx_idx ]
      net.minion[0].req.val @= 1
    else:
      net.minion[0].req.val @= 0

    for j in range( nresp ):
      net.master[j].req.rdy @= 1
      if resp_q[j]:
        net.master[j].resp.msg @= resp_q[j][0]
        net.master[j].resp.val @= 1
      else:
        net.master[j].resp.val @= 0

    net.sim_eval_combinational()

    if net.minion[0].req.val and net.minion[0].req.rdy:
      tx_idx += 1
    if net.minion[0].resp.val:
      m_rp = net.minion[0].resp.msg
      got.append( RespT( int( m_rp.opaque ), int( m_rp.data ) ) )

    new_resps = []
    for j in range( nresp ):
      if net.master[j].resp.val and net.master[j].resp.rdy:
        resp_q[j].popleft()
      if net.master[j].req.val and net.master[j].req.rdy:
        m_rq = net.master[j].req.msg
        new_resps.append(
          ( j, RespT( int( m_rq.opaque ), int( m_rq.data ) ) )
        )
    for j, r in new_resps:
      resp_q[j].append( r )

    if opts.trace:
      print( f'{ncycles:3}: {net.line_trace()}' )
    net.sim_tick()
    ncycles += 1

  ok = ( got == exp if opts.in_order
         else sorted( got, key=lambda m: int( m.opaque ) ) ==
              sorted( exp, key=lambda m: int( m.opaque ) ) )
  if ok:
    print( f' - [{_green}passed{_reset}]' )
  else:
    print( f' - [{_red}FAILED{_reset}]' )
    sys.exit( 1 )

  net.sim_tick()
  net.sim_tick()
  net.sim_tick()

#-------------------------------------------------------------------------
# smoke_test
#-------------------------------------------------------------------------

def smoke_test( topo, opts ):
  if not topo in _net_arg_dict:
    raise Exception( f'Unknown network topology {topo}' )

  if topo in _reqresp_topos:
    _smoke_reqresp( topo, opts )
    return

  # Metadata
  nports       = get_nports( topo, opts )
  p_type       = mk_bits( opts.channel_bw )
  is_mflit     = topo in _mflit_topos
  is_credit_vc = topo in _credit_vc_topos
  vc           = opts.vc if is_credit_vc else 1
  is_cl        = getattr( opts, 'cl', False )

  # Instantiate network instance
  vprint( f' - instantiating {topo} with {nports} terminals')
  net = mk_net_inst( topo, opts )

  if opts.dump_vcd:
    vprint( f' - enabling vcd dumping' )
    net.set_metadata( VcdGenerationPass.vcd_file_name, f'{topo}-{nports}-test' )

  # Elaborating network instance
  vprint( f' - elaborating {topo}' )
  net.elaborate()
  net.apply( DefaultPassGroup() )

  vprint( f' - resetting network')
  net.sim_reset()
  net.sim_tick()

  vprint( f' - simulation starts' )
  ncycles    = 0
  max_cycles = 1000

  pkt_opts = deepcopy( opts )
  pkt_opts.pattern = 'complement'

  if is_cl:
    pkt      = _pkt_gen_dict[ topo ]( pkt_opts, p_type(1024), 0 )
    sent     = False
    recv_pkt = None
    while recv_pkt is None and ncycles < max_cycles:
      if not sent and net.recv[0].rdy():
        net.recv[0]( pkt )
        sent = True
      if net.give[ nports-1 ].rdy():
        recv_pkt = net.give[ nports-1 ]()
      if opts.trace:
        print( f'{ncycles:3}: {net.line_trace()}' )
      net.sim_tick()
      ncycles += 1

    if recv_pkt is not None and recv_pkt.payload == p_type(1024):
      print( f' - [{_green}passed{_reset}]' )
    else:
      print( f' - [{_red}FAILED{_reset}]' )
      sys.exit( 1 )

  elif is_credit_vc and is_mflit:
    for i in range( nports ):
      for v in range( vc ):
        net.send[i][v].rdy @= 1

    sent_flits = [
      _pkt_gen_dict[ topo ]( pkt_opts, p_type( 1024 + v ), 0 )
      for v in range( vc )
    ]
    recv_flits = [ [] for _ in range( vc ) ]
    tx_idx     = [ 0  for _ in range( vc ) ]

    while ( any( len( recv_flits[v] ) < len( sent_flits[v] )
                 for v in range( vc ) ) and ncycles < max_cycles ):
      for v in range( vc ):
        if tx_idx[v] < len( sent_flits[v] ):
          net.recv[0][v].msg @= sent_flits[v][ tx_idx[v] ]
          net.recv[0][v].val @= 1
        else:
          net.recv[0][v].val @= 0

      net.sim_eval_combinational()

      for v in range( vc ):
        if net.recv[0][v].val and net.recv[0][v].rdy:
          tx_idx[v] += 1
        if net.send[ nports - 1 ][v].val:
          recv_flits[v].append( p_type( net.send[ nports - 1 ][v].msg ) )

      if opts.trace:
        print( f'{ncycles:3}: {net.line_trace()}' )
      net.sim_tick()
      ncycles += 1

    for v in range( vc ):
      net.recv[0][v].val @= 0

    if recv_flits == sent_flits:
      print( f' - [{_green}passed{_reset}]' )
    else:
      print( f' - [{_red}FAILED{_reset}]' )
      sys.exit( 1 )

  elif is_credit_vc:
    for i in range( nports ):
      for v in range( vc ):
        net.send[i][v].rdy @= 1

    sent_pkts = [
      _pkt_gen_dict[ topo ]( pkt_opts, p_type( 1024 + v ), 0 )
      for v in range( vc )
    ]
    sent_done = [ False for _ in range( vc ) ]
    got_pld   = [ None  for _ in range( vc ) ]

    while any( p is None for p in got_pld ) and ncycles < max_cycles:
      for v in range( vc ):
        if not sent_done[v]:
          net.recv[0][v].msg @= sent_pkts[v]
          net.recv[0][v].val @= 1
        else:
          net.recv[0][v].val @= 0

      net.sim_eval_combinational()

      for v in range( vc ):
        if net.recv[0][v].val and net.recv[0][v].rdy:
          sent_done[v] = True
        if net.send[ nports - 1 ][v].val:
          got_pld[v] = int( net.send[ nports - 1 ][v].msg.payload )

      if opts.trace:
        print( f'{ncycles:3}: {net.line_trace()}' )
      net.sim_tick()
      ncycles += 1

    for v in range( vc ):
      net.recv[0][v].val @= 0

    if got_pld == [ 1024 + v for v in range( vc ) ]:
      print( f' - [{_green}passed{_reset}]' )
    else:
      print( f' - [{_red}FAILED{_reset}]' )
      sys.exit( 1 )

  elif is_mflit:
    for i in range( nports ):
      net.send[i].rdy @= 1 # Always ready

    sent_flits = _pkt_gen_dict[ topo ]( pkt_opts, p_type(1024), 0 )
    recv_flits = []
    tx_idx     = 0

    while len( recv_flits ) < len( sent_flits ) and ncycles < max_cycles:
      if tx_idx < len( sent_flits ):
        net.recv[0].msg @= sent_flits[ tx_idx ]
        net.recv[0].val @= 1
      else:
        net.recv[0].val @= 0

      net.sim_eval_combinational()

      if net.recv[0].val and net.recv[0].rdy:
        tx_idx += 1

      if net.send[ nports-1 ].val:
        recv_flits.append( p_type( net.send[ nports-1 ].msg ) )

      if opts.trace:
        print( f'{ncycles:3}: {net.line_trace()}' )
      net.sim_tick()
      ncycles += 1

    net.recv[0].val @= 0

    if recv_flits == sent_flits:
      print( f' - [{_green}passed{_reset}]' )
    else:
      print( f' - [{_red}FAILED{_reset}]' )
      sys.exit( 1 )

  else:
    for i in range( nports ):
      net.send[i].rdy @= 1 # Always ready

    # Inject a packet to port 0

    pkt = _pkt_gen_dict[ topo ]( pkt_opts, p_type(1024), 0 )
    net.recv[0].msg @= pkt
    net.recv[0].val @= 1
    net.sim_eval_combinational()
    while not net.recv[0].rdy and ncycles < max_cycles:
      if opts.trace:
        print( f'{ncycles:3}: {net.line_trace()}' )
      net.sim_tick()
      ncycles += 1
      net.sim_eval_combinational()

    # Tick one cycle and stop injecting

    if opts.trace:
      print( f'{ncycles:3}: {net.line_trace()}' )
    net.sim_tick()
    ncycles += 1
    net.recv[0].val @= 0
    net.sim_eval_combinational()

    # Wait until packet arrives

    while not net.send[ nports-1 ].val and ncycles < max_cycles:
      if opts.trace:
        print( f'{ncycles:3}: {net.line_trace()}' )
      net.sim_tick()
      ncycles += 1
      net.sim_eval_combinational()

    if ( net.send[ nports-1 ].val and
         net.send[ nports-1 ].msg.payload == p_type(1024) ):
      print( f' - [{_green}passed{_reset}]' )
    else:
      print( f' - [{_red}FAILED{_reset}]' )
      sys.exit( 1 )

  # Extra ticks to improve waveform
  net.sim_tick()
  net.sim_tick()
  net.sim_tick()
