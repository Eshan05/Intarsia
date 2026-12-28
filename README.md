# Intarsia

**In-place binary updates with a 1% workspace budget.**

Intarsia takes two releases and builds a patch that rewrites the old file in place. The hard part is deciding what to overwrite first. A block you erase now might contain the cheapest way to reconstruct a block you need later.

[Competitive results](#competitive-results) · [How it works](#how-it-works) · [Try it](#try-it) · [Chrome](#chrome-on-macos) · [Research findings](#research-findings) · [Reproduce](research/REPRODUCING.md)

## Competitive results

**Intarsia produced the smallest patch on 13 of 15 Linux updates and beat detools on all 15.** Both in-place tools had the same 1% allowance. For each update, we gave detools its best result across five segment counts.

![Total patch sizes across 15 updates. Intarsia 5.11 MiB, detools 6.25 MiB, BSDIFF40 7.40 MiB and xdelta 12.21 MiB.](docs/comparison.svg)

| Method | Installation | Total patch bytes | Intarsia saved | Intarsia wins |
|---|---|---:|---:|---:|
| **Intarsia** | In place | **5,362,048** | — | — |
| detools | In place | 6,548,387 | 18.12% | 15/15 |
| BSDIFF40 | Separate output | 7,761,587 | 30.92% | 13/15 |
| xdelta | Separate output | 12,802,137 | 58.12% | 13/15 |

**All 135 reconstructions matched byte for byte.** Intarsia and detools updated files in place. BSDIFF40 and xdelta wrote separate outputs. The [benchmark](research/SEQUENCE_COMPETITORS.md) used Intarsia’s sequence pricing before the carry selector was introduced.

### How often did the advantage hold?

| Comparison with detools | Transfer saved | Baseline per update |
|---|---:|---|
| [18 development and regression pairs](research/COMPETITORS.md) | 19.82% | Best of two layouts |
| [10 new Linux updates](research/EXTERNAL.md) | 13.36% | Best of five layouts |
| [15 further Linux updates](research/SEQUENCE_COMPETITORS.md) | **18.12%** | Best of five layouts |
| [Chrome framework binary on macOS](research/CHROME.md#other-encoders) | 26.23% | Best of two layouts |

Each row reports total transfer savings for a separate experiment. The [Chrome directory trial](#chrome-on-macos) covered all 316 files with **6.08 MiB** of workspace and a **32.70 MiB** patch.

> [!IMPORTANT]
> The 1% budget covers file growth and peak logical scratch space. Patch staging, RAM, filesystem overhead and the verifier’s disposable copy are separate. Use trusted inputs on disposable files. This prototype provides no authentication or crash recovery.

## How it works

Imagine rotating three blocks from **ABC** to **CAB**. Writing C first destroys A before it can move. Save C in one 4 KiB slot, move B and A one position to the right, then restore C.

![One scratch slot lets the receiver rotate three blocks from ABC to CAB without losing C.](docs/rotation.svg)

Real updates have thousands of overlapping reads. On [eight of ten studied releases](research/FRONTIER.md), **no write order could preserve every original match** within the budget under V3’s whole-block rules. Intarsia can give up a match and send those bytes directly. Sometimes that also makes the patch smaller.

| Decision | How the planner makes it |
|---|---|
| Which bytes can we reuse? | [Find matches](research/records.py) with detools and split reads at 4 KiB boundaries. |
| Which block goes next? | [Compare write orders](src/bin/plan.rs). Weighted scheduling favors regions with fewer old bytes still needed elsewhere. |
| Which reads earn their place? | [Price neighboring reads together](research/SEQUENCE.md). A short match can cost more to describe than its bytes cost to send. |
| How can we compress the difference? | [Predict arithmetic carries](research/CARRY.md). When `ff 00` increments to `00 01`, the residual can become `01 00` instead of `01 01`. |
| Which patch ships? | [Compare finished patches](research/SELECTION.md#automatic-encoding-selection) and verify the smallest on a disposable copy. |

Rust schedules writes, scores plans, predicts carries and verifies reconstruction. Python coordinates matching, compression and experiments. The generator can try four candidates. The receiver applies one patch.

## Try it

Run from the repository root on 64-bit macOS or Linux with Rust, uv, a C toolchain and development files for zlib and liblzma. The Python command downloads six [pinned wheels](research/wheels.txt), verifies their hashes and extracts three pairs of binaries without installing or executing them.

```sh
cargo test --locked
cargo build --release --locked
uv run --no-project --python 3.12 --with detools==0.53.1 python research/check.py
```

| Reference replay | Versions | Patch bytes |
|---|---|---:|
| pydantic-core | 2.33.1 → 2.33.2 | 470,428 |
| lxml etree | 5.3.1 → 5.3.2 | 179,183 |
| orjson | 3.10.17 → 3.10.18 | 9,255 |

### Generate and verify a patch

Replace `OLD` and `NEW` with trusted binaries and `PATCH` with a fresh output path. The [selector](research/SELECTION.md#automatic-encoding-selection) prints each candidate’s compressed size and checks the winner on a disposable copy before writing the patch. The second command verifies that saved patch independently.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/selection.py OLD NEW --patch PATCH
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/selection.py OLD NEW --verify PATCH
```

### Choosing a generation mode

The first write order gets three encodings. A second order can save more bytes, but compressing it takes time. The default runs a fast LZMA trial on both orders and pays for full compression of the second only when its trial is at least as small.

| Mode | When to use it | Total patch bytes | Generation time |
|---|---|---:|---:|
| `--fast` | Minimize generation time | 15,493,957 | **288.425 s** |
| **Default** | Screen the second order before committing to it | 15,469,549 | 325.342 s |
| `--full` | Always try a second distinct order | **15,469,227** | 386.624 s |

Across [78 eligible updates](research/ORDER_GATE.md#fast-lzma), the default kept **98.70% of the extra bytes saved** by `--full` and avoided **62.41% of its extra time** relative to `--fast`. All 702 trial patches reconstructed exactly within budget.

Use `--legacy` with `--patch PATCH` for the original V3 receiver. Chained carry requires the experimental receiver built by `--verify`. The reference planner accepts nonempty files below 2 GiB and requires signed 32-bit offset deltas.

## Benchmarks

### Savings by library

Of [24 selected release pairs](research/sequence-competitors.csv), five exceeded the allowance through growth alone, three were unchanged and one release was missing. Across the remaining 15, the median saving against detools was **21.21%**. Excluding asyncpg, the largest detools patch, left **14.94%** pooled savings.

![Bytes and percentages saved against detools for all 15 libraries, from 570,815 bytes on asyncpg to 1,020 bytes on PyMongo.](docs/savings.svg)

### Which optimizations held up on new releases?

| Experiment | Measured result |
|---|---|
| [Sequence pricing · 15 unseen updates](research/SEQUENCE.md#frozen-test-on-new-projects) | **4.77% fewer bytes** than pricing each match independently |
| [Chained carry · 20 unseen binaries](research/CARRY.md#unseen-projects) | **62,085 bytes saved** across 13 projects, a 2.17% reduction |
| [Second write order · 21 fresh updates](research/second-order.csv) | **5,996 bytes saved** with unchanged scratch usage on every update |
| [Fast LZMA · 78 fresh updates](research/ORDER_GATE.md#fast-lzma) | **15.85% less generation time** than always trying both orders, retaining 98.70% of the additional savings |
| [Prepared patches · nine paced transfers](research/DEPLOY.md) | **9/9 faster verified installs** than detools, up to 23.51% faster at 2 Mbit/s, excluding patch generation |

Each experiment uses its own baseline. The linked studies include per-release results and trade-offs.

On the [20 known releases](research/SELECTION.md#earlier-releases), the first-order selector sent 2,798,338 bytes versus 3,247,680 for the original selector, **13.84% less**. That difference includes sequence pricing and LZMA settings. The second order saved a further 24,852 bytes on those releases.

### What does more workspace buy?

![Of 20 changed binaries, 10 fit at zero extra space, 14 at 0.1% and 0.5%, 15 at 1%, 16 at 2%, 19 at 5% and 20 at 10%.](docs/budget.svg)

For a single target of length $n$, the receiver can use $\lfloor n/100 \rfloor$ extra bytes by default. Growth comes first. Every remaining 4,096 bytes buys one scratch slot. If growth alone exceeds the allowance, no write order can make the update fit.

Going from 1% to 10% made five more updates feasible. For the 15 that already fit, the best measured transfer fell **1.04%**. All 108 feasible installations passed. A [three-pass search](research/BUDGET.md#selecting-a-patch-in-at-most-three-passes) generated 53 candidates instead of 108 and finished within 0.30% of the exhaustive sweep’s total transfer. [Budget study](research/BUDGET.md)

## Chrome on macOS

**159.0.8154.108 → 159.0.8154.113** · 41 changed files · 316 regular files verified

The [directory receiver](research/DIRECTORY.md) had **6,381,061 bytes** to update the 41 changed files under the tighter limit. It finished with **4,069 bytes to spare**, less than one scratch block.

The winning plan split the changes across seven streams sharing one scratch file. Predicting carries in the main framework cut **2,829,308 bytes** from the download without increasing workspace. The verifier checked all 316 files, POSIX modes, directory structure and symlink targets on a disposable copy.

| Budget based on | Growth + scratch | Seven streams | With chained carry |
|---|---:|---:|---:|
| Changed files | 6,376,992 B | 37,122,389 B | **34,293,081 B** |
| Entire version directory | 7,843,360 B | 37,121,225 B | **34,291,917 B** |

The tighter limit saved 1,466,368 bytes of workspace for just 1,164 extra transfer bytes. Both patches include the manifest. [Six verified replays](research/carry-chrome.csv)

> [!NOTE]
> The smallest patch measured **7.16% below** [Google Updater’s recorded 36,934,848-byte download](research/CHROME.md#what-actually-downloaded-on-this-mac). Intarsia covered the versioned framework directory. Google’s pipeline has a different scope and unknown scratch usage. An end-to-end comparison remains open.

<details>
<summary>Earlier Chrome experiments and what changed</summary>

The [individual framework test](research/CHROME.md) sent 36.05 MiB for a 515.37 MiB binary using 5.15 MiB of growth and scratch. Its patch was 26.23% smaller than the better of two detools layouts. All 18 component installations passed. The main framework took a median 15.26 seconds to verify at a simulated 20 Mbit/s.

A [longer LZMA match search](research/CHROME_PROFILES.md) saved 8.95% on the earlier packed experiment. Peak framework receiver RSS rose from 10.47 to 14.47 MiB. [Planning all 41 changes together](research/DIRECTORY.md#planning-all-41-changes-together) cost at least 245,107 bytes more than the best four-stream plan. [Adaptive grouping](research/DIRECTORY.md#adaptive-grouping) saved at most 6,457 bytes over four streams. [Carry prediction](research/CARRY.md) made the largest subsequent difference.

</details>

## Research findings

### Why optimize compressed bytes directly?

Intarsia’s greedy allocator sent **10,227 fewer bytes** than the [exact solver](research/ALLOCATION.md) across eight releases. The solver optimized a zlib estimate for individual ranges. The final LZMA encoder compresses whole groups, so neighboring instructions can change which plan wins.

### How close is the patch to the minimum?

| Question | Established result |
|---|---|
| Can one slot be enough? | [Yes, under a restricted model](research/BLOCK_OPT.md) with at most one old source block per write and independent record costs. The exact solver jointly chooses sources, saves and order. |
| Can every match survive? | [Eight of ten updates](research/FRONTIER.md) require dropping some frozen reads under the 1% budget, regardless of write order. |
| Can we prove a minimum? | [Nine of ten searches](research/LIMITS.md) proved the minimum within a limited family of encodings and settings. The uvloop gap remains open. |
| How tight is the general V3 bound? | A one-byte change in 16 MiB of zeros came within [142 bytes of optimal](research/TRANSFER_BOUND.md). On ten real updates the fixed-fragment lower bound covers only 0.424% of verified transfer. |

The global minimum for real updates remains unknown. A schedule can preserve more matches yet compress worse because each instruction changes the compressor’s history.

<details>
<summary>Scheduling, allocation and match selection</summary>

| Study | Finding |
|---|---|
| [Write order](research/ORDERS.md) | Weighted scheduling saved 15.88% over the better fixed direction on ten development pairs. |
| [First holdout](research/HOLDOUT.md) and [large binaries](research/LARGE.md) | Weighted scheduling saved 1.97% across six eligible updates. On both large binaries, the selector picked the smaller reverse-order patch. |
| [Exact allocation](research/ALLOCATION.md) | Matched the best estimated score in all 32 small cases and the smallest compressed patch in 27. |
| [Overwrite cost](research/OVERHEAD.md) | In-place patches were 4.90% larger than read-only source patches across 18 pairs. |
| [Filtering](research/MATCHING.md) | Removing 142,823 reads saved 992,890 bytes across 18 pairs. |
| [Earlier comparisons](research/COMPETITORS.md) and [external releases](research/EXTERNAL.md) | Filtering and selection saved 19.82% against detools on 18 known updates. Filtering saved 13.36% on ten new Linux updates. |
| [Compression-aware scheduling](research/RATE_ORDER.md) | Saved another 0.29% on ten known updates. Generation rose from 35.4 to 67.5 seconds. |
| [Relocated code](research/RELOCATE.md) | Trying both exact and address-masked matching saved 0.041% with per-file selection. |
| [Byte order](research/INFORMATION.md) and [code structure](research/STRUCTURE.md) | Shuffling nonzero bytes raised median transfer by 117.91%. Preserving instruction boundaries beat shifted cuts in 21 of 21 trials. |

</details>

<details>
<summary>Rust planner performance and complete generation time</summary>

Both planners read identical match records. The Rust planner schedules writes, assigns scratch slots and emits V3 instructions. Run the comparison on the three pinned release pairs with the following command.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 python research/check.py --bench
```

| Input | Python ms | Rust ms | Python peak MiB | Rust peak MiB | Patch change in bytes |
|---|---:|---:|---:|---:|---:|
| orjson | 94.5 | 9.5 | 29.8 | 3.1 | 0 |
| pydantic-core | 320.6 | 149.4 | 44.7 | 11.3 | −7 |
| lxml | 186.3 | 70.4 | 44.8 | 14.7 | −14 |
| Blender executable | 1,570.9 | 879.2 | 251.2 | 188.8 | +264 |

Each column reports the median of [three separate planner processes](research/planner.txt) on Apple Silicon. Wall time includes startup, imports, record parsing, scoring and raw output. Startup matters especially for orjson. Peak RSS includes mapped pages. Matching, final LZMA compression and verification run separately. The generation bridge needs temporary server space for both records and raw instructions.

All eight patches reconstructed the exact target. Python releases simultaneous scratch slots in set iteration order. Rust uses first-read order. [Giving Python the same order](research/PIPELINE.md#isolating-slot-release-order) produced identical raw streams on all four inputs.

Blender is a separate local test using the Linux x64 executable from 4.3.1 and 4.3.2. For that pair or other trusted binaries, keep inputs immutable and use a fresh records path.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 python research/records.py export OLD NEW RECORDS
uv run --no-project --python 3.12 --with detools==0.53.1 python research/bench.py OLD NEW RECORDS
```

### Complete patch generation

**The faster standalone planner did not produce a consistent end-to-end speedup.** On Blender, the Rust planner saved 0.53 s inside the pipeline. Exporting records took 0.24 s, and matching plus compression took about 42 s. Both pipelines peaked near 1,038 MiB in the parent process.

| Input | Python | Rust planner pipeline | Wall time change |
|---|---:|---:|---:|
| orjson | 0.179 s | 0.180 s | +0.5% |
| pydantic-core | 2.059 s | 2.088 s | +1.4% |
| lxml | 1.981 s | 2.038 s | +2.9% |
| Blender executable | 43.071 s | 43.063 s | −0.02% |

Medians from three fresh processes per pipeline and pair on an Apple M5, macOS 26.6, Python 3.12.16 and detools 0.53.1. All 24 outputs reconstructed exactly. Small timing differences can fall within run-to-run variation. The Python reference plans in the same process as the matcher, avoiding the separate interpreter startup in the standalone benchmark.

[Methods and rerun commands](research/PIPELINE.md) · [Verified samples](research/pipeline.jsonl)

</details>

## Reproduce the results

Check the published charts and headline figures offline with Python 3.12 from the repository root.

```sh
python3 research/figures.py
python3 research/report_sequence_competitors.py
python3 research/report_order_gate.py --lzma
```

The [reproduction guide](research/REPRODUCING.md) covers full benchmark runs, pinned input hashes, the planner comparison and the Chrome archives needed for directory replay.
