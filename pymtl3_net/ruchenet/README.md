# Ruche On-Chip Networks (`pymtl3_net/ruchenet`)

`pymtl3_net.ruchenet` implements parameterizable single-flit **Half Ruche**
(7-port X-axis) and **Full Ruche** (9-port X/Y-axis) 2D mesh networks along
with single-macro **tiled feedthrough wrappers**, based on:

- D. C. Jung, S. Davidson, C. Zhao, D. Richmond, and M. B. Taylor,
  *"Ruche Networks: Wire-Maximal, No-Fuss NoCs,"* NOCS 2020.
- Y. Ou, S. Agwa, and C. Batten,
  *"Implementing Low-Diameter On-Chip Networks for Manycore Processors Using
  a Tiled Physical Design Methodology,"* NOCS 2020.

<p align="center">
  <img src="docs/ruchenet-topology.svg"
       alt="Half Ruche 2D Mesh Topology and Full vs. Depopulated Traversal"
       width="96%"/>
</p>

---

## Architecture Overview

A **Ruche network** augments a standard 2D nearest-neighbor mesh
(`NORTH`, `SOUTH`, `WEST`, `EAST`, `SELF`) with additional full-duplex
long-range physical bypass channels that skip `ruche_factor` (`rf`) tiles
per hop:

- **`HalfRucheNetworkRTL` (7-port)**: adds X-axis ruche channels (`RWEST`,
  `REAST`) spanning `ruche_factor` hops.
- **`FullRucheNetworkRTL` (9-port)**: adds both X-axis (`RWEST`, `REAST`)
  and Y-axis (`RNORTH`, `RSOUTH`) ruche channels with independent
  `ruche_factor_x` and `ruche_factor_y` (`rf_y = 0` reduces cycle-for-cycle
  to Half Ruche; `rf_x = rf_y = 0` reduces to a 2D mesh).
- **`rf = 0`**: standard 2D mesh (no ruche links; ruche ports tied off).
- **`rf = 1`**: dual nearest-neighbor links (doubles bisection bandwidth
  when paired with `parity` or `src_parity`).
- **`rf >= 2`**: physical express links connecting tile `(x, y)` to
  `(x ± rf_x, y)` / `(x, y ± rf_y)`, amplifying bisection bandwidth by
  `(1 + rf)x` and reducing diameter to `ceil((W - 1) / rf)` at constant
  router area.

### 7-Port Half Ruche Router & Depopulated Crossbar (`HalfRucheRouterRTL`)

<p align="center">
  <img src="docs/ruchenet-router-uarch.svg"
       alt="HalfRucheRouterRTL Microarchitecture and Crossbar Depopulation"
       width="96%"/>
</p>

`HalfRucheRouterRTL` implements exact dimension-ordered (DOR-X) crossbar
connectivity matching Jung et al. (NOCS 2020, Fig. 4):

- **Local-to-ruche restriction**: packets entering on `WEST`/`EAST` never
  switch onto `RWEST`/`REAST`; only `SELF` (injection) and `RWEST`/`REAST`
  (pass-through) drive the ruche output ports.
- **Full crossbar (`depopulated=False`)**: packets on `RWEST`/`REAST` can turn
  directly into `NORTH`, `SOUTH`, or `SELF`, so ruche links are used whenever
  `dist_x >= rf`.
- **Depopulated crossbar (`depopulated=True`)**: removes the 6 crosspoints
  `(RWEST, REAST) -> (NORTH, SOUTH, SELF)`, shrinking the `NORTH`/`SOUTH`
  switch units from `6:1` to `4:1` and `SELF` from `7:1` to `5:1` (preserving
  `SELF -> SELF` loopback for degenerate `1x1` and self-addressed traffic).
  Packets must hop off onto local `EAST`/`WEST` before reaching `dst_x`
  (`dist_x > rf`).
- **SystemVerilog translation**: heterogeneous `route_unit_*` and
  `switch_unit_*` instances are bound as individually named submodule
  attributes so PyMTL3 preserves the exact depopulated crossbar widths in
  generated SystemVerilog.

---

## Full Ruche & Cornell-Style Tiled Feedthrough Wrappers

<p align="center">
  <img src="docs/ruchenet-tiled-wrapper.svg"
       alt="Cornell-Style Single-Macro Tiled Feedthrough Abutment and Full Ruche Crossbar"
       width="96%"/>
</p>

### 9-Port Full Ruche (`FullRucheRouterRTL` / `FullRucheNetworkRTL`)

- **Exact 9-port DOR-X crossbars** (Jung et al., NOCS 2020 Fig. 4):
  - **Full crossbar (`depopulated=False`, 45 crosspoints)**: `N/S` `7:1`,
    `W/E` `3:1`, `SELF` `9:1`, `RW/RE` `2:1`, `RN/RS` `6:1`.
  - **Depopulated crossbar (`depopulated=True`, 33 crosspoints)**: `N/S`
    `5:1`, `W/E` `3:1`, `SELF` `5:1`, `RW/RE` `2:1`, `RN/RS` `4:1`
    (`-12` crosspoints, `-27%`).
  - X-to-Y turns from `WEST`/`EAST` (and `RWEST`/`REAST` when
    `depopulated=False`) may enter `RNORTH`/`RSOUTH` without creating cycles
    (`X-ruche -> X-local -> Y-ruche -> Y-local -> SELF` is a strict DAG).
- **Independent channel pipelining**: `FullRucheNetworkRTL` separates
  `local_channels` and `ruche_channels` so long ruche hops can be pipelined
  independently via `set_param`.

### Tiled Feedthrough Wrappers (`*RucheTileRTL` / `Tiled*RucheNetworkRTL`)

Following Ou, Agwa, and Batten (NOCS 2020), `HalfRucheTileRTL` and
`FullRucheTileRTL` wrap the clean 7-/9-port routers with **lane-shifting
passive feedthrough channels** so `ncols × nrows` identical tile macros abut
with **exclusively nearest-neighbor top-level connections** (zero long
inter-tile wires):

- Across each tile on an axis with ruche factor `rf >= 1`:
  - `send_r*[0]` ← router ruche output (launch onto lane `0`).
  - `send_r*[k + 1]` ← `fwd_*[k]( recv_r*[k] )` for `k = 0 .. rf - 2`
    (passive bypass across intermediate tiles; never enters the crossbar).
  - router ruche input ← `recv_r*[rf - 1]` (deliver after `rf` tiles).
- `TiledHalfRucheNetworkRTL` and `TiledFullRucheNetworkRTL` are drop-in
  compatible with `HalfRucheNetworkRTL` / `FullRucheNetworkRTL` and emit a
  **single identical tile module** instantiated `ncols × nrows` times in
  SystemVerilog.
- Feedthrough channels default to combinational wires (`latency=0`,
  cycle-exact with the direct networks) and can be pipelined per tile via
  `set_param( 'top.tiles*.fwd_*.construct', latency=N )` (or
  `'top.dut.tiles*.fwd_*.construct'` inside a test harness), independently of
  `local_channels`.

---

## Static Load-Balancing Routing Policies (`route_algo`)

`HalfRucheRouteUnitRTL` and `FullRucheRouteUnitRTL` support six compile-time
static routing policies at axis entry (`SELF` on X; `SELF`/`WEST`/`EAST`,
plus `RWEST`/`REAST` when full, on Y), while ruche pass-through ports always
stay on ruche until `dist < r_min` (`r_min = rf` for full, `rf + 1` for
depopulated):

| `route_algo` | Eligibility Gate at Axis Entry | Notes |
| :--- | :--- | :--- |
| `greedy` | `dist >= r_min` | BSG baseline; minimizes unloaded hop count for `rf >= 2`, but starves local links at `rf = 1`. |
| `parity` | `dist >= r_min` and `even(dist)` | BSG Sec. III `rf = 1` optimization: routes odd distances on local, even on ruche (~50/50 split). |
| `src_parity` | `dist >= r_min` and `even(pos)` | Splits traffic by source coordinate parity; reduces injection head-of-line blocking at `rf = 1`. |
| `xor_parity` | `dist >= r_min` and `even(pos ^ dst)` | Checkerboard split across both source and destination parity. |
| `block_alt` | `dist >= r_min` and `even(dist // rf)` | Alternates by ruche stride block using a synthesizable bitmask LUT (zero hardware divider). |
| `thresh_2x` | `dist >= 2 * rf + depop` | Keeps short multi-hop flows (`< 2 * rf`) on local links; yields ~50/50 balance at `rf = 2` (depop). |

---

## BSG Paper Reproduction Results

Evaluated on unidirectional X-axis all-to-all traffic (`0 <= src < dst < W`),
with bit-exact per-tile `EAST`/`REAST` flit counts verified against
cycle-accurate `HalfRucheNetworkRTL` simulation across all 48
`(depopulated, rf, route_algo)` configurations at `W = 16`.

### Unloaded Sum of Flit Latencies (BSG Fig. 5)

| Width `W` | Mesh (`rf=0`) | Depop Opt `rf` (Hops) | Full Opt `rf` (Hops) | Express Cubes Opt `f` (Hops) |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 680 | **3** (380) | **4** (308) | **3** (370) |
| 32 | 5,456 | **5** (2,232) | **5** (1,884) | **4** (2,432) |
| 64 | 43,680 | **7** (12,936) | **7** (11,370) | **5** (14,888) |
| 128 | 349,504 | **9** (74,208) | **10** (67,426) | **7** (90,106) |

Matches Jung et al. Sec. IV exactly: at `W = 16`, depopulated and Express
Cubes minimize latency at `rf = 3`, while full crossbar peaks at `rf = 4`
(308 hops vs. 310 at `rf = 3`, a 2-cycle delta); at `W = 128`, optima match
`9 / 10 / 7`.

### Load Balance & RTL Completion Time (`W = 16`, 120 Flits, BSG Fig. 6)

| Mode | `rf` | `route_algo` | Total Hops | Ruche % | Peak `RE` | Peak `E` | RTL Cycles |
| :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: |
| depop | 1 | `greedy` | 680 | 82.4% | 56 | 15 | 87 |
| depop | 1 | `parity` | 680 | 41.2% | 28 | 36 | 63 |
| depop | 1 | `src_parity` | 680 | 45.3% | 32 | 36 | **51** |
| depop | 2 | `greedy` | 428 | 58.9% | 28 | 21 | **38** |
| depop | 2 | `thresh_2x` | 453 | 50.1% | 26 | 23 | 47 |
| depop | 3 | `greedy` | 380 | 39.5% | 18 | 27 | 46 |
| full | 1 | `greedy` | 680 | 100.0% | 64 | 0 | 98 |
| full | 1 | `parity` | 680 | 49.4% | 32 | 32 | 53 |
| full | 1 | `src_parity` | 680 | 54.7% | 36 | 32 | **48** |
| full | 2 | `greedy` | 372 | 82.8% | 32 | 8 | 42 |
| full | 3 | `greedy` | 310 | 59.7% | 21 | 15 | **27** |
| full | 4 | `greedy` | 308 | 40.3% | 16 | 21 | 28 |

---

## Usage & Testing

```python
from pymtl3_net.ocnlib.ifcs.packets import mk_mesh_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos
from pymtl3_net.ruchenet import (
  HalfRucheNetworkRTL,
  FullRucheNetworkRTL,
  TiledFullRucheNetworkRTL,
)

ncols, nrows = 4, 4
PktType = mk_mesh_pkt( ncols, nrows, opaque_nbits=4, vc=1, payload_nbits=32 )
PosType = mk_mesh_pos( ncols, nrows )

# Direct Full Ruche with independent local/ruche channel pipelining
net = FullRucheNetworkRTL(
  PktType, PosType,
  ncols          = ncols,
  nrows          = nrows,
  ruche_factor_x = 2,
  ruche_factor_y = 2,
  depopulated    = True,
  route_algo     = 'greedy',
)
net.set_param( 'top.local_channels*.construct', latency=0 )
net.set_param( 'top.ruche_channels*.construct', latency=1 )

# Single-macro abutted Tiled Full Ruche with per-tile feedthrough pipelining
tiled = TiledFullRucheNetworkRTL(
  PktType, PosType,
  ncols          = ncols,
  nrows          = nrows,
  ruche_factor_x = 2,
  ruche_factor_y = 2,
  depopulated    = True,
  route_algo     = 'greedy',
)
tiled.set_param( 'top.tiles*.fwd_*.construct', latency=1 )
```

Run Python and Verilator tests:

```bash
# Python simulation
pytest pymtl3_net/ruchenet/test/ -v

# SystemVerilog translation + Verilator co-simulation
mkdir -p build_ruche && cd build_ruche
pytest ../pymtl3_net/ruchenet/test/ --test-verilog=zeros -v
```

---

## Future Extensions

`HalfRucheRouterRTL` and `FullRucheRouterRTL` parameterize `InputUnitType`,
`SwitchUnitType`, and `OutputUnitType` cleanly to support:

1. **Multi-flit wormhole / credit-VC Ruche** using `InputUnitCreditRTL`,
   `SwitchUnitGrantHoldRTL`, and `OutputUnitCreditRTL`.
2. **External/internal concentration (`mesh-c4r2`)** pairing concentrated
   routers with ruche channels as explored in Ou, Agwa, and Batten (NOCS 2020).
