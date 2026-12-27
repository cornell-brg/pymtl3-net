<p align="center">
  <img src="docs/pymtl3-net-logo.svg"
       alt="PyMTL3-Net Logo" width="84%"/>
</p>

<p align="center">
  <a href="https://github.com/cornell-brg/pymtl3-net/actions/workflows/python-package-ci.yml">
    <img src="https://github.com/cornell-brg/pymtl3-net/actions/workflows/python-package-ci.yml/badge.svg"
         alt="GitHub Actions CI"/>
  </a>
</p>

**`pymtl3-net`** (PyOCN) is an open-source, parameterizable on-chip network
(NoC) generator and modeling library built on
[**PyMTL3**](https://github.com/pymtl/pymtl3) by the Cornell Batten Research
Group (BRG). It provides modular **FL**, **CL**, and synthesizable **RTL**
router, channel, framing, topology, and topology-agnostic Request/Response
components, along with a unified `pymtl3-net` CLI for latency-throughput
sweeps, smoke testing, VCD waveform dumping, and SystemVerilog generation
(Verilator & EDA-ready).

<p align="center">
  <img src="docs/pymtl3-net-overview.svg"
       alt="PyMTL3-Net Layered Architecture" width="96%"/>
</p>

## Highlights

- **Modular router & link primitives**: composable `InputUnit[Credit]`,
  `RouteUnit` (`DORX`, `DORY`, multi-flit XY, ring/torus dateline, butterfly,
  crossbar), `SwitchUnit[GrantHold]`, `OutputUnit[Credit]`, pipelined
  `Channel[Credit]`, and `Serializer` / `Deserializer`.
- **Single-flit & multi-flit credit-VC meshes**: `MeshNetworkCreditRTL` and
  `MeshNetworkMflitCreditRTL` expose uniform per-terminal, per-VC `val/rdy`
  streams (`recv[t][v]`, `send[t][v]`) with structural VC selection (zero
  `.vc_id` or `.plen` payload coupling), pipelined credit links, and native
  `1×1`, `1×N`, and `N×1` grid support.
- **Arbitrary-width multi-flit framing**: `PacketizerRTL` and
  `DepacketizerRTL` frame arbitrary `@bitstruct` payloads (fixed or dynamic
  length, including 0-body header-only packets) into phit streams.
- **Topology-agnostic Request/Response NoCs**
  ([`pymtl3_net/reqresp/README.md`](pymtl3_net/reqresp/README.md)):
  `ReqRespXbarRTL` and `ReqRespMeshRTL` (single physical 2-VC credit mesh,
  `VC 0 = Req` / `VC 1 = Resp`) with `RemapTableRTL` (out-of-order) and
  pre-allocated `ReorderBufferRTL` (strict FIFO, `fill.rdy = 1`, zero reorder
  deadlock), supporting colocated or arbitrary disjoint terminal placements.
- **Unified CLI & verification**: `script/pymtl3-net` runs latency-vs-injection
  sweeps, smoke tests, VCD dumps, and pickled SystemVerilog emission across all
  supported topologies; tested with `pytest`, Hypothesis property-based random
  testing, and Verilator co-simulation.

---

## Topologies & Packages

| Package | Key Components | Models / Modes |
| :--- | :--- | :--- |
| [`reqresp/`](pymtl3_net/reqresp/README.md) | `ReqRespXbarRTL`, `ReqRespMeshRTL`, `ReqAdapterRTL`, `RespAdapterRTL`, `RemapTableRTL`, `ReorderBufferRTL` | Single-flit & multi-flit, OoO & strict FIFO ROB, colocated & disjoint |
| `meshnet/` | `MeshNetworkRTL`, `MeshNetworkCreditRTL`, `MeshNetworkMflitRTL`, `MeshNetworkMflitCreditRTL`, `MeshNetworkCL` | FL/CL/RTL, DORX/DORY, credit-VC, wormhole multi-flit |
| `xbar/` | `XbarRTL`, `XbarMflitRTL` | Single-flit & multi-flit grant-hold crossbar |
| `ringnet/` | `RingNetworkRTL`, `RingNetworkCL`, `RingNetworkFL` | FL/CL/RTL bidirectional dateline ring |
| `torusnet/` | `TorusNetworkRTL`, `TorusNetworkCL`, `TorusNetworkFL` | FL/CL/RTL 2D dateline torus |
| `cmeshnet/` | `CMeshNetworkRTL` | Concentrated 2D mesh |
| [`bflynet/`](pymtl3_net/bflynet/README.md) | `BflyNetworkRTL` | `k`-ary `n`-fly butterfly (non-destructive stage-indexed DTR) |
| `router/`, `channel/`, `ocnlib/` | `InputUnitCreditRTL`, `OutputUnitCreditRTL`, `SwitchUnit[GrantHold]RTL`, `ChannelCreditRTL`, `PacketizerRTL`, `DepacketizerRTL` | Shared synthesizable RTL primitives & `CreditIfc` adapters |

---

## Installation

Requirements: Python 3.9–3.10, `pymtl3`, and optionally `verilator` (for
SystemVerilog translation & co-simulation) and `graphviz`.

```bash
git clone https://github.com/cornell-brg/pymtl3-net.git
cd pymtl3-net

python3 -m venv .venv
source .venv/bin/activate

pip install --upgrade pip
pip install pymtl3
pip install -e .
```

If using Verilator co-simulation, make sure `verilator` is on `PATH` and
`PYMTL_VERILATOR_INCLUDE_DIR` points to Verilator's `include/` directory
(e.g., `/usr/local/share/verilator/include`).

---

## Quickstart

### 1. Command-Line Interface (`script/pymtl3-net`)

Supported topologies: `ring`, `mesh`, `mesh-credit`, `mesh-mflit`,
`mesh-mflit-credit`, `cmesh`, `torus`, `bfly`, `reqresp-xbar`, `reqresp-mesh`.

```bash
# Run a latency-vs-injection-rate sweep on a 2x2 2-VC credit mesh
./script/pymtl3-net sim mesh-credit --ncols 2 --nrows 2 --vc 2 \
  --warmup-ncycles 50 --measure-npackets 50 --sweep --sweep-step 25

# Simulate a multi-flit credit-VC mesh with pipelined channels
./script/pymtl3-net sim mesh-mflit-credit --ncols 2 --nrows 2 --vc 3 \
  --channel-lat 1 --plen 2 --injection-rate 20

# Smoke test a strict in-order multi-flit Request/Response mesh (with VCD)
./script/pymtl3-net test reqresp-mesh --ncols 2 --nrows 2 \
  --in-order --phit-nbits 16 --dump-vcd

# Emit synthesizable pickled SystemVerilog (writes reqresp_mesh.v)
./script/pymtl3-net gen reqresp-mesh --ncols 2 --nrows 2 \
  --in-order --phit-nbits 32 --channel-lat 1
```

Example sweep output (`mesh-credit`, `2×2`, `vc=2`, uniform random traffic):

```text
Topology: mesh-credit Pattern: urandom

+------+----------+-------+
| inj% | avg. lat | speed |
+------+----------+-------+
|    1 |     2.99 | 201.5 |
|   25 |     3.06 | 186.0 |
|   50 |     3.23 | 192.4 |
|   75 |     3.60 | 187.2 |
|  100 |     8.65 | 177.7 |
+------+----------+-------+
```

### 2. Python / PyMTL3 API

#### Credit-Based Multi-VC Mesh (`MeshNetworkCreditRTL`)

```python
from pymtl3 import *
from pymtl3_net.meshnet import MeshNetworkCreditRTL
from pymtl3_net.ocnlib.ifcs.packets import mk_mesh_pkt
from pymtl3_net.ocnlib.ifcs.positions import mk_mesh_pos

Pos = mk_mesh_pos( 4, 4 )
Pkt = mk_mesh_pkt( 4, 4, vc=1, payload_nbits=32 )  # no .vc_id coupling

net = MeshNetworkCreditRTL( Pkt, Pos, ncols=4, nrows=4, vc=3, credit_line=2 )
net.set_param( 'top.channels*.construct', latency=1 )
```

#### Request/Response 2D Mesh (`ReqRespMeshRTL`)

```python
from pymtl3_net.reqresp import DstLogicAddrSlice, ReqRespMeshRTL

# 3x2 mesh: 4 edge requesters -> 2 center responders, 2-VC credit mesh + ROB
mesh = ReqRespMeshRTL(
  ReqType, RespType,
  ncols=3, nrows=2,
  req_terminals=( 0, 2, 3, 5 ),
  resp_terminals=( 1, 4 ),
  max_req_in_flight=4,
  in_order=True,
  DstLogicT=DstLogicAddrSlice,
  phit_nbits=32,   # None for single-flit; int for multi-flit framing
  credit_line=2,
)
```

See [`pymtl3_net/reqresp/README.md`](pymtl3_net/reqresp/README.md) for the full
Request/Response architecture diagrams, underlying network contract, and
custom topology composition guide.

---

## Testing & Verification

```bash
# Run Python simulation test suite (unit, directed, and Hypothesis PBRT)
mkdir -p build && cd build
pytest .. -v --hypothesis-profile CI

# Run CLI regression suite (gen / test / VCD / sim across all 10 topologies)
pytest ../script/pymtl3-net_test.py -v

# Run SystemVerilog translation & Verilator co-simulation
pytest ../pymtl3_net/reqresp/test/ ../pymtl3_net/meshnet/test/ \
  --test-verilog=zeros -v
```

---

## Related Publications

- Cheng Tan, Yanghui Ou, Shunning Jiang, Peitian Pan, Christopher Torng,
  Shady Agwa, and Christopher Batten. *"PyOCN: A Unified Framework for
  Modeling, Testing, and Evaluating On-Chip Networks."* 37th IEEE
  International Conference on Computer Design (ICCD), Nov 2019.
- Shunning Jiang, Christopher Torng, and Christopher Batten. *"An Open-Source
  Python-Based Hardware Generation, Simulation, and Verification Framework."*
  First Workshop on Open-Source EDA Technology (WOSET), Nov 2018.
- Shunning Jiang, Berkin Ilbeyi, and Christopher Batten. *"Mamba: Closing the
  Performance Gap in Productive Hardware Development Frameworks."* 55th
  ACM/IEEE Design Automation Conference (DAC), Jun 2018.

---

## License

PyOCN (`pymtl3-net`) is offered under the **BSD 3-Clause License**. See
[LICENSE](LICENSE) for details.
