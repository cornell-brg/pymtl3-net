# Butterfly On-Chip Network (`pymtl3_net/bflynet`)

`pymtl3_net.bflynet` implements a parameterizable **$k$-ary $n$-fly butterfly**
multistage interconnection network (`BflyNetworkRTL`, `BflyRouterRTL`, and
`DTRBflyRouteUnitRTL`) supporting arbitrary router radix `k_ary >= 2` (both
power-of-2 and non-power-of-2 radices) and stage count `n_fly >= 1`, based on
W. J. Dally and B. Towles, *Principles and Practices of Interconnection
Networks* (Chapter 4 & Chapter 8).

<p align="center">
  <img src="docs/bflynet-topology.svg"
       alt="2-ary 3-fly Butterfly Topology and Digit-Exchange Routing"
       width="92%"/>
</p>

---

## Topology & Base-$k$ Digit-Exchange Wiring

A $k$-ary $n$-fly butterfly connects $N = k^n$ input terminals (`recv[0..N-1]`)
to $N = k^n$ output terminals (`send[0..N-1]`) across $n$ router stages, each
containing $R = k^{n-1}$ routers of radix $k \times k$:

| Structural Metric | Formula | `2`-ary `4`-fly (`N=16`) | `4`-ary `2`-fly (`N=16`) | `3`-ary `3`-fly (`N=27`) |
| :--- | :--- | ---: | ---: | ---: |
| Terminals ($N$) | $k^n$ | 16 | 16 | 27 |
| Routers per stage ($R$) | $k^{n-1}$ | 8 | 4 | 9 |
| Total routers | $n \cdot k^{n-1}$ | 32 | 8 | 27 |
| Inter-stage channels | $(n - 1) \cdot k^n$ | 48 | 16 | 54 |
| Total crossbar crosspoints | $n \cdot k^{n+1}$ | 128 | 128 | 243 |
| Zero-load latency ($L_0$) | $n + (n - 1) \cdot L_{\text{ch}}$ | 4 (`chl_lat=0`) | 2 (`chl_lat=0`) | 3 (`chl_lat=0`) |

*(Here $L_{\text{ch}}$ denotes `chl_lat`, the inter-stage channel latency in cycles.)*

### Stage Wiring Invariant

Write each router's row index $r \in [0, k^{n-1})$ in base $k$ as
$(r_{n-2}, r_{n-3}, \dots, r_0)$. Between stage $f \in [0, n - 2]$ and stage
$f + 1$, let $\text{stride} = k^{n - 2 - f}$ and
$d_{\text{old}} = \lfloor r / \text{stride} \rfloor \bmod k$:

- Output port $p \in [0, k)$ of router $(r, f)$ connects through a `ChannelRTL`
  to input port $d_{\text{old}}$ of router $(r_{\text{next}}, f + 1)$, where
  $r_{\text{next}} = r + (p - d_{\text{old}}) \cdot \text{stride}$
  (implemented as `old_d` / `next_r` in `BflyNetworkRTL`).
- Intuitively, stage $f$ replaces base-$k$ digit $n - 2 - f$ of the router row
  with the packet's stage-$f$ destination digit $d_f$. After $n - 1$ exchanges,
  the packet arrives at stage $n - 1$, row $(d_0, d_1, \dots, d_{n-2})_k$, and
  exits on output port $d_{n-1}$ to terminal
  $\text{row} \cdot k + d_{n-1} = (d_0, d_1, \dots, d_{n-1})_k$.
- **Degenerate `n_fly == 1`**: reduces cleanly to a single $k \times k$
  input-buffered crossbar router with zero inter-stage channels.
- **Routing-deadlock freedom**: because packets only advance monotonically from
  stage $f$ to stage $f + 1$, the channel dependency graph is a strict DAG —
  single-class traffic is inherently deadlock-free without virtual channels.

### Packed Base-$k$ Destination Tag (`encode_bfly_dst`)

`mk_bfly_pkt( k_ary, n_fly, ... )` sizes `pkt.dst` to
`n_fly * clog2( k_ary )` bits, packing the $n$ base-$k$ digits MSB-first
(`d_0` at the top `clog2(k)` bits through `d_{n-1}` at the bottom `clog2(k)`
bits):

- For **power-of-2 `k_ary`** (`2, 4, 8, ...`), packed base-$k$ digits are
  bit-for-bit identical to the flat binary terminal ID `0 .. k^n - 1`.
- For **non-power-of-2 `k_ary`** (`3, 5, 6, ...`),
  `encode_bfly_dst( k_ary, n_fly, dst_id )` packs each base-$k$ digit into
  `clog2(k_ary)` bits at injection, avoiding hardware dividers/modulos in
  routers.

---

## Router & Non-Destructive Stage-Indexed DTR Microarchitecture

<p align="center">
  <img src="docs/bflynet-router-uarch.svg"
       alt="BflyRouterRTL and Non-Destructive Stage-Indexed DTRBflyRouteUnitRTL"
       width="96%"/>
</p>

- **`BflyRouterRTL` (1 cycle/stage)**: composes $k$ `InputUnitRTL` FIFOs
  (`NormalQueueRTL`), $k$ `DTRBflyRouteUnitRTL` units, $k$ round-robin
  `SwitchUnitRTL` ($k$:1) arbiters/muxes, and $k$ combinational-bypass
  `OutputUnitRTL` ports. All `n_fly` stages instantiate the **same**
  `BflyRouterRTL` module, differentiated only by tied-off `pos.row` and
  `pos.stage` inputs.
- **`DTRBflyRouteUnitRTL` (non-destructive stage-indexed DTR)**:
  - **Untouched `pkt.dst`**: instead of shifting `msg.dst` in-place at each
    hop (which destroys `dst` before egress), `DTRBflyRouteUnitRTL`
    structurally unpacks `s.digits[st] //= s.recv.msg.dst[lo:hi]` (zero gates)
    and broadcasts `s.recv.msg //= s.send[i].msg` structurally.
  - **Stage selection**: selects `s.out_dir @= s.digits[s.pos.stage]` (or
    `s.digits[0]` via `up_ru_routing_1fly` when `n_fly == 1`), defaulting
    `s.out_dir @= 0` when `~s.recv.val` (zero latch inference and guaranteed
    in-bounds indexing for non-power-of-2 `k_ary`).
  - **Safe backpressure**: routes `s.recv.rdy @= s.send_rdy[s.out_dir]`, so
    ready propagates strictly from the targeted output port.

---

## Annotated Cycle-by-Cycle Line Trace

`BflyNetworkRTL.line_trace()` prints active routers each cycle in the format
`<sending routers> -> <receiving routers>`, where each router is labeled
`row:stage`.

Below is a real RTL trace on a `2`-ary `3`-fly butterfly (`N = 8`,
`chl_lat = 0`) when two packets inject simultaneously on cycle 0 into router
`R(row=2, stage=0)` and contend for the same Stage-0 output port (`d_0 = 0`):

- **Pkt B**: `src = 4 (100_2) -> dst = 0 (000_2)`, `payload = 0xdef` on `recv[4]` (`R(2,0).recv[0]`)
- **Pkt A**: `src = 5 (101_2) -> dst = 2 (010_2)`, `payload = 0xabc` on `recv[5]` (`R(2,0).recv[1]`)

```text
cyc | dut.line_trace()      | Terminal & Router Activity
----+-----------------------+------------------------------------------------------------------
  0 |      -> 2:0           | recv[4] (Pkt B, dst=000) & recv[5] (Pkt A, dst=010) -> R(2,0)
  1 |  2:0 -> 0:1           | R(2,0) RR grants Pkt B (d0=0) -> R(0,1).in[1]; Pkt A waits 1 cyc
  2 |  2:0,0:1 -> 0:1,0:2   | Pkt B: R(0,1) (d1=0) -> R(0,2); Pkt A: R(2,0) (d0=0) -> R(0,1)
  3 |  0:1,0:2 -> 1:2       | Pkt B exits send[0] (dst=000 intact, 3 cyc); Pkt A (d1=1) -> R(1,2)
  4 |  1:2 ->               | Pkt A exits send[2] (dst=010 intact, 4 cyc = 3 + 1 arb stall)
```

Notice three properties directly visible in the trace:
1. **Digit-exchange row progression**: Pkt A enters `row = 2 (10_2)` → Stage 0
   replaces `r_1` with `d_0 = 0` (`row = 00_2`) → Stage 1 replaces `r_0` with
   `d_1 = 1` (`row = 01_2`) → Stage 2 exits port `d_2 = 0` to terminal
   `1 * 2 + 0 = 2`.
2. **Stage-0 contention & Stage-1 divergence**: Pkt B wins the round-robin
   arbiter at `R(2,0)` on cycle 1 while Pkt A stalls 1 cycle in `input_units[1]`;
   at `R(0,1)` they split cleanly on `d_1 = 0` vs. `d_1 = 1`.
3. **End-to-end `dst` preservation**: both packets arrive at their egress
   terminals with their original `dst` bits (`000_2` and `010_2`) completely
   intact.

---

## Measured RTL Sweep Results

All results below were collected from cycle-accurate `BflyNetworkRTL` and
`MeshNetworkRTL` RTL simulations (80-cycle warmup, 600+ measured packets per
point, fixed RNG seed, depth-2 `NormalQueueRTL` input buffers).

<p align="center">
  <img src="docs/bflynet-sweep.svg"
       alt="Butterfly RTL Latency vs Offered Load and Traffic Sensitivity Sweeps"
       width="98%"/>
</p>

### 1. Fixed $N = 16$ Topology & Radix Tradeoff (Uniform Random, `chl_lat = 0`)

| Topology | Stages ($n$) | Routers | Internal Channels | Total Crosspoints | $L_0$ (cyc) | Lat @ 10% | Lat @ 30% | Lat @ 50% | Peak Accepted TP |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `16`-ary `1`-fly (xbar) | 1 | 1 | 0 | 256 | 1 | 1.06 | 1.28 | 2.51 | 0.57 flits/node/cyc |
| **`4`-ary `2`-fly** | **2** | **8** | **16** | **128** | **2** | **2.08** | **2.50** | **9.72** | **0.46** flits/node/cyc |
| `2`-ary `4`-fly | 4 | 32 | 48 | 128 | 4 | 4.12 | 4.80 | 10.78 | 0.44 flits/node/cyc |
| `4×4` Mesh (`DOR-Y`) | — | 16 | 48 | 400 | 3.53 | 3.62 | 3.91 | 7.88 | 0.51 flits/node/cyc |

Key takeaways:
- **High-radix advantage (`4`-ary `2`-fly vs. `2`-ary `4`-fly)**: both fabrics
  contain the **exact same 128 total crossbar crosspoints**, yet increasing
  radix from `k=2` to `k=4` cuts zero-load latency in half (`2` vs. `4` cycles),
  uses `4×` fewer routers (`8` vs. `32`) and `3×` fewer inter-stage channels
  (`16` vs. `48`), and sustains lower latency across the entire operating range.
- **Butterfly vs. 2D Mesh (`N = 16`)**: `4`-ary `2`-fly reduces low-load
  latency by ~42% (`2.08` vs. `3.62` cycles at 10% load) with half the routers
  (`8` vs. `16`) and ~3.1× fewer crosspoints (`128` vs. `400`).
- **Single-stage HOL limit**: `16`-ary `1`-fly saturates right around the
  classic $2 - \sqrt{2} \approx 58.6$% input-queued head-of-line blocking limit
  (measured peak `0.572` at 60% load).

### 2. Zero Path Diversity: Traffic Pattern Sensitivity (`4`-ary `2`-fly, $N = 16$)

Because a $k$-ary $n$-fly butterfly provides only a **unique path** between
every `(src, dst)` pair, permutation patterns exhibit a **4× spread** in
saturation throughput on the exact same hardware:

| Traffic Pattern | Max Stage-0 Channel Load | Theoretical Cap | Lat @ 10% | Lat @ 25% | Lat @ 40% | Peak Accepted TP |
| :--- | :---: | :---: | ---: | ---: | ---: | ---: |
| **Bit-Reversal** (`dst = bitrev(src)`) | **1×** (conflict-free) | 100.0% | **2.00** | **2.00** | **2.00** | **0.93** (@ 95% load, 2.00 cyc) |
| **Uniform Random** | random | ~50% | 2.08 | 2.31 | 3.06 | 0.46 |
| **Neighbor (`+1`)** (`dst = (src+1) % 16`) | **3×** (3 of 4 inputs collide) | 33.3% | 2.11 | 2.65 | 17.99 | 0.31 |
| **Complement** (`dst = 15 - src`) | **4×** (all 4 inputs collide) | 25.0% | 2.22 | 6.16 | 70.15 | 0.23 |

- Under **Bit-Reversal**, every input `d_1` of Stage-0 router `d_0` exits on a
  distinct output port `rev_2(d_1)`, yielding zero internal conflicts and exact
  `2.00`-cycle latency all the way to 95% offered load.
- Under **Complement**, all 4 inputs `{4r..4r+3}` of Stage-0 router `r` share
  the same MSB digit `3 - r` and collapse onto a single Stage-0 output channel
  (4× load concentration → saturates right at 25%).

### 3. Non-Power-of-2 Radices & Channel Latency Scaling (`urandom`)

| Config `(k_ary, n_fly)` | `chl_lat` | Terminals ($N$) | Routers | Crosspoints | Exact $L_0$ | Measured @ 10% | Measured @ 30% |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `(2, 2)` | 0 | 4 | 4 | 16 | 2 | 2.05 | 2.25 |
| `(2, 3)` | 0 | 8 | 12 | 48 | 3 | 3.07 | 3.50 |
| `(3, 2)` *(non-pow2)* | 0 | 9 | 6 | 54 | 2 | 2.08 | 2.50 |
| `(3, 3)` *(non-pow2)* | 0 | 27 | 27 | 243 | 3 | 3.13 | 3.58 |
| `(5, 2)` *(non-pow2)* | 0 | 25 | 10 | 250 | 2 | 2.11 | 2.48 |
| `(4, 2)` | 0 | 16 | 8 | 128 | 2 | 2.08 | 2.50 |
| `(4, 2)` | 1 | 16 | 8 | 128 | 3 | 3.08 | 3.45 |
| `(4, 2)` | 2 | 16 | 8 | 128 | 4 | 4.08 | 4.43 |
| `(2, 4)` | 1 | 16 | 32 | 128 | 7 | 7.12 | 7.70 |

---

## Usage & Testing

### Python Instantiation

```python
from pymtl3_net.bflynet import BflyNetworkRTL
from pymtl3_net.ocnlib.ifcs.packets import encode_bfly_dst, mk_bfly_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_bfly_pos

k_ary, n_fly = 3, 2  # Works for both power-of-2 and non-power-of-2 radices!
PktType = mk_bfly_pkt( k_ary, n_fly, opaque_nbits=4, vc=1, payload_nbits=32 )
PosType = mk_bfly_pos( k_ary, n_fly )

net = BflyNetworkRTL( PktType, PosType, k_ary, n_fly )
net.set_param( 'top.channels*.construct', latency=1 )

# Encode a packet from terminal 0 -> terminal 7 (base-3 digits 2, 1)
pkt = PktType( 0, encode_bfly_dst( k_ary, n_fly, 7 ), 0x1, 0xdeadbeef )
```

### Command-Line Interface (`script/pymtl3-net`)

```bash
# Generate synthesizable SystemVerilog
./script/pymtl3-net gen bfly --kary 4 --nfly 2

# Run smoke test (works for non-power-of-2 radices as well)
./script/pymtl3-net test bfly --kary 3 --nfly 2 --trace

# Run latency/throughput simulation
./script/pymtl3-net sim bfly --kary 4 --nfly 2 --pattern urandom --injection-rate 20
```

### Unit, Directed, Hypothesis & Verilator Tests

```bash
# Python simulation (route unit, directed matrix, zero-load latency, Hypothesis PBRT)
pytest pymtl3_net/bflynet -v

# SystemVerilog translation + Verilator co-simulation
mkdir -p build_bfly && cd build_bfly
pytest ../pymtl3_net/bflynet --test-verilog=zeros -v
```
