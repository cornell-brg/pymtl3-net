# Topology-Agnostic Request/Response NoC (`pymtl3_net/reqresp`)

`pymtl3_net.reqresp` provides modular, synthesizable PyMTL3 network-interface
(NI) primitives and ready-to-use Request/Response top-level networks supporting:

- **Single-flit and multi-flit transport**: switch between single-flit
  (`phit_nbits=None`) and multi-flit (`phit_nbits=N`, framed via
  `PacketizerRTL` / `DepacketizerRTL`) with one parameter, including
  asymmetric `ReqType` and `RespType` bit widths and flit counts.
- **Unordered or strict in-order response delivery**: choose low-overhead
  out-of-order tag matching (`in_order=False`, `RemapTableRTL`) or strict
  per-requester FIFO retirement (`in_order=True`, pre-allocated
  `ReorderBufferRTL` with zero reorder deadlock).
- **Topology-agnostic protocol adapters**: `ReqAdapterRTL` and
  `RespAdapterRTL` operate on canonical logical messages
  (`{dst, payload}`) and compose cleanly over any compliant transport fabric
  (`ReqRespXbarRTL`, `ReqRespMeshRTL`, `ReqRespRingRTL`, `ReqRespTorusRTL`,
  or custom topologies).

<p align="center">
  <img src="docs/reqresp-overview.svg"
       alt="End-to-End Topology-Agnostic Request/Response NoC Architecture"
       width="96%"/>
</p>

---

## Assumptions & Contract

The protocol layer (`ReqAdapterRTL` + `RespAdapterRTL`) decouples transaction
tracking from routing topology by relying on the following explicit contract
across the underlying network, responders, and message types.

### 1. Underlying Network (Transport) Assumptions

Any transport fabric instantiated beneath `ReqAdapterRTL` / `RespAdapterRTL`
(e.g., `XbarRTL`, `XbarMflitRTL`, `MeshNetworkCreditRTL`,
`MeshNetworkMflitCreditRTL`, or a custom ring/torus/butterfly) must satisfy:

| # | Requirement | How `ReqRespXbarRTL` / `ReqRespMeshRTL` Satisfy It |
| :-: | :--- | :--- |
| **N1** | **Reliable, lossless delivery**: every accepted request or response packet is delivered exactly once (no silent drops or duplication). | Lossless backpressured `val/rdy` (`Xbar*`) and credit-based (`MeshNetwork*CreditRTL`) links. |
| **N2** | **Protocol-deadlock freedom (Req/Resp isolation)**: responses must *never* be blocked indefinitely by stalled requests (no cyclic resource dependence `Req -> Resp -> Req`). | `ReqRespXbarRTL` uses physically separate `req_net` and `resp_net` crossbars; `ReqRespMeshRTL` uses a 2-VC credit mesh (`VC 0 = Req`, `VC 1 = Resp`); `ReqRespRingRTL` and `ReqRespTorusRTL` use 2-class (4-VC) credit rings/tori (`Class 0 = Req` on `{0, 1}`, `Class 1 = Resp` on `{2, 3}`). |
| **N3** | **Routing-deadlock freedom within each class**: packets within the request plane and within the response plane must individually make forward progress. | Single-hop round-robin crossbar (`Xbar*`), dimension-ordered routing (`DORX`/`DORY`) on the 2D mesh, or out-of-band dateline VC switching on the ring and 2D torus (plus Y-to-X turn VC reset on the 2D torus). |
| **N4** | **No network ordering requirement**: the transport *may* deliver packets out of order (across different responders, different paths, or adaptive routes). | `in_order=False` matches returning responses by `slot_idx`; `in_order=True` buffers out-of-order arrivals in `ReorderBufferRTL` and retires in strict FIFO issue order. |
| **N5** | **Bit-exact payload preservation**: the transport delivers `ReqType` and `RespType` payload bits unmodified (padding/unpadding on asymmetric widths must preserve `[0 : PayloadType.nbits]`). | Single-flit mesh zero-extends to `max(Req.nbits, Resp.nbits)` and slices on ejection; multi-flit uses `PacketizerRTL` / `DepacketizerRTL`. |
| **N6** | **Strict `val/rdy` terminal handshakes & contiguous per-VC flits**: terminal ports expose independent `RecvIfcRTL` / `SendIfcRTL` streams per class with no combinational `rdy -> val` loop. In multi-flit mode, all flits of a packet arrive contiguously on their VC without interleaving flits from another packet on the same VC. | `MeshNetwork*CreditRTL` exposes per-terminal, per-VC `recv[t][v]` / `send[t][v]` adapters and holds switch grants per VC across multi-flit packets (`SwitchUnitGrantHoldRTL`). |
| **N7** | **No payload header coupling**: the transport routes solely on its own wrapper header (`dst` or `dst_x`/`dst_y`, plus `plen` for multi-flit) and must not require `.vc_id` or `.plen` fields inside `ReqType` or `RespType`. | Structural per-VC port indexing on `MeshRouter*CreditRTL` and external header framing in `PacketizerRTL` / `DepacketizerRTL`. |

### 2. Responder & Requester Assumptions

- **R1 — 1-to-1 request/response correspondence**: every request accepted on
  `master[j].req` produces **exactly one** response on `master[j].resp` (no
  dropped requests, unsolicited responses, or multi-beat burst responses per
  single request unless wrapped externally).
- **R2 — Verbatim `<tag_field>` echo**: every responder **must** preserve the
  incoming request's `<tag_field>` (default `opaque`, overridable via
  `set_param`) unchanged on the corresponding response. `RespAdapterRTL` uses
  the low bits of this echoed tag to route the response back to `req_id`, and
  `ReqAdapterRTL` uses the upper bits (`slot_idx`) to restore the requester's
  original tag.
- **R3 — Arbitrary responder latency & reordering**: responders may have
  heterogeneous latencies and may even reply out of order internally; the
  protocol layer handles both.
- **R4 — Eventual sink progress**: requesters must eventually assert
  `minion[i].resp.rdy` to drain responses. Under `in_order=True`, the ROB
  pre-allocates storage for all `max_req_in_flight` transactions so
  `fill.rdy` is permanently `1` (a slow requester sink cannot stall the shared
  response plane for other requesters until its own ROB fills and throttles
  its own requests).

### 3. Message Type & Bit-Width Budgets

- **M1 — Matching `@bitstruct` tag field**: both `ReqType` and `RespType`
  must be `@bitstruct` types containing `<tag_field>` of identical bit width
  (`TagType == RespTagType`).
- **M2 — In-flight tag width budget**:
  ```
  src_nbits = 0 if num_requesters    == 1 else clog2( num_requesters    )
  idx_nbits = 0 if max_req_in_flight == 1 else clog2( max_req_in_flight )
  assert TagType.nbits >= src_nbits + idx_nbits
  ```
  Original requester tags may freely alias (e.g., all zeros or reused IDs
  across concurrent in-flight requests) because in-flight disambiguation uses
  the unique `slot_idx`.
- **M3 — Multi-flit header width budget**: when `phit_nbits` is set, it must
  fit the routing header plus `plen`:
  - `ReqRespXbarRTL`: `phit_nbits >= dst_nbits + clog2( max_nbody + 1 )`
  - `ReqRespMeshRTL`: `phit_nbits >= XType.nbits + YType.nbits + clog2( max_nbody + 1 )`
  - `ReqRespRingRTL`: `phit_nbits >= RingPos.nbits + clog2( max_nbody + 1 )`
  - `ReqRespTorusRTL`: `phit_nbits >= XType.nbits + YType.nbits + clog2( max_nbody + 1 )`

---

## Microarchitecture

<p align="center">
  <img src="docs/reqresp-adapter-uarch.svg"
       alt="ReqAdapterRTL Tag Remapping and ReorderBufferRTL Microarchitecture"
       width="96%"/>
</p>

### Tag Remapping (`ReqAdapterRTL` & `RespAdapterRTL`)

1. On request issue (`minion[i].req`), `ReqAdapterRTL` computes the logical
   responder ID via `DstLogicT`, allocates a tracker slot (`slot_idx`), saves
   the requester's original `<tag_field>`, and rewrites `<tag_field>` in
   flight to `{0, slot_idx, req_id}` (LSB-first).
2. Handshaking obeys strict `val/rdy` independence:
   `master.req.val = minion.req.val & alloc_rdy` and
   `minion.req.rdy = alloc_rdy & master.req.rdy` (zero combinational
   `rdy -> val` loop).
3. At the responder boundary, `RespAdapterRTL` (purely structural `//=`)
   strips `dst` on incoming requests and extracts `req_id = resp.<tag_field>[0 : src_nbits]`
   on outgoing responses to drive `minion.resp.msg.dst`.
4. When a response returns to `ReqAdapterRTL`, `slot_idx` indexes the tracker
   to recover and restore the requester's original `<tag_field>`.

### `RemapTableRTL` vs. `ReorderBufferRTL`

- **`in_order=False` (`RemapTableRTL`)**: compact free-list-indexed tag table
  (`num_entries = max_req_in_flight`) storing only `TagType` (no response
  payload storage). Responses exit immediately as they arrive (potentially
  out of order) with original tags restored.
- **`in_order=True` (`ReorderBufferRTL`)**: circular-FIFO pre-allocated ROB
  storing `(alloc_valid_r, resp_valid_r, tag_r, resp_r)` per slot. Slots are
  reserved at `tail_r` on request issue, filled out of order at `fill_idx`
  with **`fill.rdy = 1` unconditionally** (preventing reorder deadlock on the
  response network), and retired strictly in FIFO order from `head_r` once
  `alloc_valid_r[head_r] & resp_valid_r[head_r]` is set.

### Top-Level Networks

- **`ReqRespXbarRTL`**: dual `XbarRTL` (single-flit) or dual `XbarMflitRTL`
  + `PacketizerRTL`/`DepacketizerRTL` (multi-flit). Also backs the legacy
  `pymtl3_net.mmxbar.MasterMinionXbarGeneric` wrapper.
- **`ReqRespMeshRTL`**: single physical 2-VC credit mesh
  (`MeshNetworkCreditRTL` or `MeshNetworkMflitCreditRTL`), mapping logical
  requester/responder IDs to `(x, y)` router coordinates via structural LUTs.
  Supports colocated defaults (`0..ncols*nrows-1`), arbitrary disjoint/edge
  placements (`req_terminals`, `resp_terminals`), and `1×1` / `1×N` / `N×1`
  degenerate grids.
- **`ReqRespRingRTL`**: single physical 2-class (4-VC) credit ring
  (`RingNetworkCreditRTL` or `RingNetworkMflitCreditRTL`, Class `0` = Req on
  dateline VCs `{0, 1}`, Class `1` = Resp on dateline VCs `{2, 3}`), mapping
  logical requester/responder IDs to ring node positions via structural LUTs
  with packet-atomic dateline ejection in multi-flit mode.
- **`ReqRespTorusRTL`**: single physical 2-class (4-VC) credit 2D torus
  (`TorusNetworkCreditRTL` or `TorusNetworkMflitCreditRTL`, Class `0` = Req
  on dateline VCs `{0, 1}`, Class `1` = Resp on dateline VCs `{2, 3}`),
  mapping logical requester/responder IDs to `(x, y)` coordinates via
  structural LUTs with out-of-band 2D dateline promotion, Y-to-X turn VC
  reset, and packet-atomic dateline ejection in multi-flit mode.

---

## Module Map

| File | Role |
| :--- | :--- |
| `RemapTableRTL.py` | Free-list-indexed tag remap table (`in_order=False`). |
| `ReorderBufferRTL.py` | Pre-allocated circular-FIFO ROB (`in_order=True`, `fill.rdy == 1`). |
| `ReqAdapterRTL.py` | Requester-side NI (`MinionIfcRTL` ↔ canonical `NetReq`/`NetResp`). |
| `RespAdapterRTL.py` | Responder-side NI (strips `dst`, extracts `req_id` from echoed tag). |
| `dst_logic.py` | Combinational destination decoders (`DstLogicSingleResp`, `DstLogicAddrSlice`). |
| `msg_types.py` | Cached canonical `mk_net_msg( PayloadType, num_dsts )` builder. |
| `ReqRespXbarRTL.py` | Single- & multi-flit Request/Response crossbar top-level. |
| `ReqRespMeshRTL.py` | Single- & multi-flit 2-VC credit Request/Response 2D mesh top-level. |
| `ReqRespRingRTL.py` | Single- & multi-flit 2-class (4-VC) credit Request/Response ring top-level. |
| `ReqRespTorusRTL.py` | Single- & multi-flit 2-class (4-VC) credit Request/Response 2D torus top-level. |

---

## Usage Examples

### Crossbar (`ReqRespXbarRTL`)

```python
from pymtl3_net.reqresp import DstLogicAddrSlice, ReqRespXbarRTL

# 4 requesters x 2 memory banks, multi-flit 32b phits, strict FIFO ROB
xbar = ReqRespXbarRTL(
  ReqType, RespType,
  num_requesters=4, num_responders=2,
  max_req_in_flight=4, in_order=True,
  DstLogicT=DstLogicAddrSlice, phit_nbits=32,
)
```

### 2D Mesh (`ReqRespMeshRTL`) with Disjoint Placement & `set_param`

```python
from pymtl3_net.meshnet.DORYMeshRouteUnitRTL import DORYMeshRouteUnitRTL
from pymtl3_net.reqresp import DstLogicAddrSlice, ReqRespMeshRTL

# 3x2 mesh: 4 edge compute tiles -> 2 center memory banks, single physical 2-VC mesh
mesh = ReqRespMeshRTL(
  ReqType, RespType,
  ncols=3, nrows=2,
  req_terminals=( 0, 2, 3, 5 ),
  resp_terminals=( 1, 4 ),
  max_req_in_flight=4,
  in_order=True,
  DstLogicT=DstLogicAddrSlice,
  phit_nbits=None,   # None = single-flit; int (e.g. 16 or 32) = multi-flit
  credit_line=2,
)

# Lower-level options remain clean via set_param (not constructor bloat):
mesh.set_param( 'top.net.channels*.construct',      latency=2 )
mesh.set_param( 'top.net.routers*.construct',       RouteUnitType=DORYMeshRouteUnitRTL )
mesh.set_param( 'top.req_adapters*.construct',      tag_field='txn_id' )
mesh.set_param( 'top.resp_adapters*.construct',     tag_field='txn_id' )
```

### Ring (`ReqRespRingRTL`) with Disjoint Placement

```python
from pymtl3_net.reqresp import DstLogicAddrSlice, ReqRespRingRTL

# 6-node ring: 3 requesters (nodes 0, 2, 4) -> 3 responders (nodes 1, 3, 5)
# Single physical 2-class (4-VC) credit ring with multi-flit 32b phits
ring = ReqRespRingRTL(
  ReqType, RespType,
  num_routers=6,
  req_terminals=( 0, 2, 4 ),
  resp_terminals=( 1, 3, 5 ),
  max_req_in_flight=4,
  in_order=True,
  DstLogicT=DstLogicAddrSlice,
  phit_nbits=32,
  credit_line=2,
)
ring.set_param( 'top.net.channels*.construct', latency=1 )
```

### 2D Torus (`ReqRespTorusRTL`) with Disjoint Placement

```python
from pymtl3_net.reqresp import DstLogicAddrSlice, ReqRespTorusRTL

# 3x2 torus: 4 edge compute tiles -> 2 center memory banks
# Single physical 2-class (4-VC) credit 2D torus with multi-flit 32b phits
torus = ReqRespTorusRTL(
  ReqType, RespType,
  ncols=3, nrows=2,
  req_terminals=( 0, 2, 3, 5 ),
  resp_terminals=( 1, 4 ),
  max_req_in_flight=4,
  in_order=True,
  DstLogicT=DstLogicAddrSlice,
  phit_nbits=32,
  credit_line=2,
)
torus.set_param( 'top.net.channels*.construct', latency=1 )
```

### Custom `DstLogic`

Any combinational component exposing the uniform 3-port interface plugs
directly into `DstLogicT`:

```python
class MyDstLogic( Component ):
  def construct( s, ReqType, SrcType, DstType ):
    s.in_req    = InPort ( ReqType )
    s.in_src_id = InPort ( SrcType )
    s.out_dst   = OutPort( DstType )
    # Drive s.out_dst combinationally from s.in_req / s.in_src_id
```

### Composing a New Topology

To add another Request/Response topology (e.g., `ReqRespRingRTL`):
1. Instantiate `ReqAdapterRTL[i]` (`0..num_requesters-1`) and
   `RespAdapterRTL[j]` (`0..num_responders-1`).
2. Instantiate an isolated transport satisfying **N1–N7** (either dual
   request/response networks or a 2-VC credit network with `VC 0 = Req` and
   `VC 1 = Resp`).
3. Map logical `dst` IDs to topology routing coordinates via structural wire
   LUTs if needed.
4. Wire `master.req` / `minion.resp` directly (single-flit) or through
   `PacketizerRTL` / `DepacketizerRTL` (multi-flit).
5. Ground any unused terminal/VC ports.

---

## Verification

```bash
# Python simulation suite (primitives, adapters, xbar, mesh, Hypothesis PBRT)
pytest pymtl3_net/reqresp pymtl3_net/mmxbar -v

# SystemVerilog translation & Verilator co-simulation (zeros & ones)
pytest pymtl3_net/reqresp/test/ --test-verilog=zeros -v
pytest pymtl3_net/reqresp/test/ --test-verilog=ones  -v
```
