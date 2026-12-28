# Selecting a write order

The [Rust planner](../src/bin/plan.rs) ranks four schedules using level-1 zlib. It breaks ties in this order — 4 KiB weighted regions, 64 KiB weighted regions, forward, reverse. Two schedules can produce the same block sequence. The planner compares the sequences directly so a duplicate cannot take the second slot. Equal zlib sizes alone do not imply identical schedules.

The standalone `plan` binary still defaults to the original two weighted orders. The [patch generator](selection.py) uses all four to choose which orders to encode.

## Automatic encoding selection

Zlib ranks the schedules cheaply, but the receiver downloads an LZMA patch. The best schedule can change after sequence pricing, carry prediction and compression. The selector compares complete patch lengths.

| Order | Candidate | Encoding |
|---|---|---|
| First | `legacy` | Original V3 instructions and LZMA settings |
| First | `baseline` | Gated sequence pricing and profile 3-0-12-273 |
| First | `chain` | Gated sequence pricing and [chained carry](CARRY.md) on the same profile |
| Second distinct | `second_chain` | Gated sequence pricing and chained carry again, using the alternate schedule |

By default, the selector scores both chained instruction streams with [fast LZMA](ORDER_GATE.md#fast-lzma) and discards the trial bytes. It completes the fourth candidate only if the second score is no larger than the first. A single distinct order needs no trial. The JSON `screen` field reports `keep`, `skip` or `single` and the scores when available. The `sizes` field lists only completed patches.

A tie in final size keeps the earlier row. Before writing the patch, the selector verifies the winner byte for byte on a disposable copy and checks positive growth plus peak scratch. A verification failure stops generation. The receiver processes one stream regardless of how many candidates the generator tested.

## Fresh release test

**The second order saved 5,996 bytes (0.147%) across 21 eligible updates.** Seven patches shrank, 14 tied and none grew. All 42 emitted patches reconstructed the target byte for byte. Peak logical scratch was identical within each pair. The median saving was zero.

| [Release pairs](second-order.csv) | Compared | First order (`--fast`) | Two orders (`--full`) | Saved |
|---|---:|---:|---:|---:|
| macOS arm64 | 13 | 1,927,972 B | 1,925,183 B | 2,789 B |
| Linux x86-64 | 8 | 2,150,965 B | 2,147,758 B | 3,207 B |
| **Total** | **21** | **4,078,937 B** | **4,072,941 B** | **5,996 B** |

The [protocol](second-order-protocol.md) fixed 20 new projects and two platforms per project. Of 40 pairs, nine exceeded the growth allowance, eight selected identical libraries and two lacked a compatible pair. The 21 comparisons covered 14 projects. The two platforms for one project are related observations.

Seven different projects improved. Linux tree-sitter saved the most, shrinking from 61,835 to 59,223 bytes (4.22%). Excluding that update left a pooled saving of 0.084%. The extra candidate alone lost 14 times, including a 15,428-byte increase on Linux APSW. Keeping the first winner prevented each regression.

### Generation cost

The clean replay downloaded the pinned inputs again and reproduced all 40 result rows exactly. Generation time varied. For a single installation, use `--fast` to skip the extra compression pass.

| Run | Fast | Full | Total time increase | Median per-pair increase |
|---|---:|---:|---:|---:|
| [First run](second-order-timing.csv) | 86.15 s | 105.38 s | 22.3% | 29.4% |
| [Clean replay](second-order-replay-timing.csv) | 94.62 s | 110.55 s | 16.8% | 27.5% |

Each run measured both modes serially on an Apple M5 with macOS 26.6 and Python 3.12.16. Each measurement used a fresh Python process. The starting mode alternated between eligible pairs. Timing covers matching through verified patch emission. It excludes downloads, builds and the second verification of saved patches.

Across both runs, peak Python process RSS reached 272.3 MiB in fast mode and 301.5 MiB in full mode. The largest child reached 53.7 MiB in each mode. These peaks are measured separately and can occur at different times.

The [input manifest](second-order.tsv) pins the releases. The [current checksums](second-order.sha256) cover the replay code. The [historical sources](#historical-sources) include the checksums from the original run. Local checksums do not provide an independent timestamp.

The two-order rule met the original transfer and correctness criteria. In [three follow-up experiments](ORDER_GATE.md), only fast LZMA kept at least 90% of the savings and cut the extra generation time in half. It became the default after passing both tests on 78 fresh updates.

## Earlier releases

The [first-order replay](selection-carry.csv) reused the 20 eligible carry study cases. The selector chose chain 18 times and baseline for macOS coverage and Linux pyahocorasick, avoiding losses of one and two bytes. All 20 emitted patches passed separate reconstruction checks with unchanged scratch usage. These are regression checks on known data.

| Encoding | Total bytes |
|---|---:|
| Legacy | 3,247,680 |
| Gated baseline | 2,860,426 |
| Always chain | 2,798,341 |
| First order | 2,798,338 |
| With the second order | 2,773,486 |

The first order saved 13.84% against legacy, combining sequence pricing and different LZMA settings. The [second order](second-order-known.csv) saved a further 24,852 bytes (0.89%) across seven updates. The first order won the other 13 comparisons. The two largest gains came from Linux scikit-image and macOS pyroaring. These results informed the new rule.

## Write-order measurements

All 18 pairs had already been examined. These are regression checks. Each row sums compressed bytes. Fixed takes the smaller of forward and reverse per pair. Best takes the smallest final LZMA size across all four candidates.

| Pairs | Fixed | Weighted | Adaptive | Best |
|---|---:|---:|---:|---:|
| Development (10) | 36,931,089 | 31,065,726 | 31,060,733 | 31,058,189 |
| First holdout (6) | 3,443,792 | 3,376,038 | 3,370,152 | 3,360,104 |
| Large (2) | 13,838,084 | 15,615,664 | 13,838,084 | 13,838,084 |

Adaptive chose the smallest patch 14 times. It improved six weighted results and tied twelve. CatBoost accounted for 1,740,490 of the 1,788,459 bytes saved. Even perfect ranking would save only 12,592 more bytes across the 18 pairs. The next useful experiment is to change which patches can be generated.

[Per-pair results](selection.csv) include individual planner wall times. These are single observations with other benchmarks running concurrently. They exclude matching, LZMA and verification. CatBoost used separate timed invocations, with selected streams compared byte for byte against the verified diagnostic streams. Every distinct candidate reconstructed exactly. The Rust integration test also checks that adaptive emits its announced candidate and default output stays weighted.

## Replay

For all 18 rows of [selection.csv](selection.csv), use the [release replay](REPRODUCING.md#original-release-comparisons) with `--studies selection`. For the carry and two-order results on known projects, [report_carry.py](report_carry.py) joins the two studies by release and checks the first-order winners.

Build the Rust binaries from the repository root. Choose trusted OLD and NEW files as described in the [development](ORDERS.md), [first holdout](HOLDOUT.md) and [large binary](LARGE.md) studies. Use a fresh PATCH path.

```sh
WORK=$(mktemp -d)
cargo build --release --locked
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/selection.py OLD NEW --patch PATCH
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/selection.py OLD NEW --verify PATCH
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/selection_replay.py > "$WORK/selection.csv"
diff -u research/selection-carry.csv "$WORK/selection.csv"
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/selection.py OLD NEW
```

Add `--fast` to skip the second order or `--full` to always try it when available. Both bypass trial scoring. Use `--legacy` for the original selector and frozen V3 receiver. These options are mutually exclusive and require `--patch PATCH`.

Tagged patches require `--verify PATCH`. With neither action, the diagnostic checks the selected stream against the standalone candidate, compresses every distinct raw stream and verifies each reconstruction. Supply `--records FILE` to reuse the matching stage for the same inputs. Only use records generated from that pair.

### Replay the two-order comparison

Choose a fresh WORK directory outside the repository. The [runner](second_order.py) downloads pinned wheels, checks hashes and reads the selected members as data. To reuse verified wheel archives, add `--cache DIR` with the original filenames. The [report](report_second_order.py) validates the published rows by default. Pass the two paths below to summarize your own run. Timing and peak RSS vary by machine.

```sh
mkdir -p "$WORK"
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/second_order.py --timing "$WORK/timing.csv" > "$WORK/fresh.csv"
diff -u research/second-order.csv "$WORK/fresh.csv"
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/second_order.py --known > "$WORK/known.csv"
diff -u research/second-order-known.csv "$WORK/known.csv"
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/report_second_order.py --results "$WORK/fresh.csv" --timing "$WORK/timing.csv"
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/report_second_order.py --timing research/second-order-replay-timing.csv
```

To audit input selection separately, run `python3 research/second_order_inputs.py "$WORK/wheels" > "$WORK/inputs.tsv"` and compare with `research/second-order.tsv`. This step queries the current PyPI catalog, where releases can be withdrawn. The pinned manifest is the reference for replay.

### Historical sources

The active manifests check the current code. In a **separate copy**, apply the [two-order restoration](restore-two-order.patch) to inspect the original unscreened selector and its checksums. Continue with the [first-order restoration](restore-first-order.patch) to reach the version before the second-order experiment and directory corrections. Rebuild after restoring the desired version.

```sh
git apply research/restore-two-order.patch
shasum -a 256 -c research/second-order.sha256 research/carry-holdout.sha256

# Optional first-order selector
git apply research/restore-first-order.patch
shasum -a 256 -c research/carry-holdout.sha256 research/external.sha256 research/sequence.sha256 research/sequence-competitors.sha256 research/holdout.sha256 research/large.sha256

# Optional earlier weighted planner
git apply research/restore-weighted.patch
shasum -a 256 -c research/holdout.sha256
shasum -a 256 -c research/large.sha256
```

## Where the next gain could come from

Choosing among four schedules can never beat the smallest patch they produce. To measure whether the scratch allocator leaves more room, hold write order fixed. Each preserved block occupies one slot from its overwrite step until the step of its final read. Reads precede saves within a step, so these intervals are half-open.

For block $j$, let $s_j$ denote its overwrite step, $e_j$ its last later read, and $g_j$ the estimated bytes saved by preserving it. The current heuristic ranks competing intervals by $g_j/(e_j-s_j)$. For $K$ available slots, the exact additive optimization is

$$
\max_{x_j\in\{0,1\}}\sum_j g_j x_j
\quad\text{subject to}\quad
\sum_{j:s_j\le t<e_j} x_j\le K \quad\forall t.
$$

Send $K$ units of flow along a timeline with capacity $K$ and cost zero on each consecutive edge. Add a capacity-one edge from $s_j$ to $e_j$ with cost $-g_j$ for each candidate. Each flow path describes one slot and skips the time it is occupied. Conversely, any feasible interval set can be assigned to slots in start order, reusing slots when their last read finishes. The minimum-cost flow therefore maximizes the additive estimate.

This model assumes that a preserved block stays until its last read. It cannot predict all LZMA interactions. Before implementing a large solver, compare the heuristic and exact choices on small cases and measure actual compressed bytes.

A one-slot example shows why the current ranking can fail even for additive gains. Block A saves 100 bytes over steps [0, 10). Block B saves 15 bytes over [1, 2). The greedy ratio prefers B at 15 bytes per step over A at 10. If no other blocks arrive, preserving A saves 85 more bytes. This example establishes a possible failure, not its frequency on real binaries.
