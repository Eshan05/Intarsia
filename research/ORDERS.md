# Does write order reduce transfer?

For each binary pair, all three schedules receive the same detools 0.53.1 SAIS matches, split at 4 KiB boundaries. Forward and reverse write in increasing and decreasing destination order. Weighted prioritizes the region with the fewest source bytes still needed elsewhere. It compares 4 KiB and 64 KiB regions using a level-1 zlib size estimate. All three use the same scratch selection rule, V3 encoder and final LZMA-alone compressor.

Measure complete compressed bytes. Each run applies the patch to a disposable copy and compares the entire result to the target. The budget is one percent of target length rounded down, including positive growth. Scratch is the logical high-water length of the installer's temporary file. It can exceed the number of simultaneously live bytes because the allocator uses high slots first.

The smaller of forward and reverse for each pair is a strong baseline. A generator can achieve it by producing both patches. This comparison charges transfer bytes alone. It does not price the additional server work. The cases have already informed development. Treat them as regression data.

## Run

Build from the project root. The wheel run uses the [three original pairs](wheels.txt) and [seven additional pairs](order-wheels.txt). Ruff 0.12.4 → 0.12.5 grows by 4,610,336 bytes against a 308,527-byte budget and is infeasible for all schedules.

```sh
cargo build --release --locked
uv run --no-project --python 3.12 --with detools==0.53.1 python research/check.py --orders
uv run --no-project --python 3.12 --with detools==0.53.1 python research/orders.py OLD NEW --label blender-4.3.1
uv run --no-project --python 3.12 --with detools==0.53.1 python research/cycles.py
```

Use the [Blender executables](PIPELINE.md) as OLD and NEW. Each release row prints the input label, schedule, patch bytes, SHA-256 and verifier output.

Run `python3 research/report_planner.py` to check the [30 saved verifier records](orders.txt) and recompute the pooled saving. The [release replay](REPRODUCING.md#original-release-comparisons) with `--studies orders` regenerates those records using the short project labels in [selection.csv](selection.csv).

## Exact checks on small cycles

The search fixes the matches and V3 format. For each of 24 permutations of four active blocks, enumerate all subsets of overwritten blocks needed later that fit the slot limit. A slot becomes free after its final read, before the same step saves a block. Verify every candidate and check that the Rust weighted stream belongs to the enumerated set.

Four blocks alone permit zero full slots. Adding 96 unchanged blocks gives exactly one slot under the same budget. Those prefix writes stay fixed in ascending order. The minimum applies only to this constrained search.

| Dependency pattern | Slots | Candidates | Weighted bytes | Minimum bytes |
|---|---:|---:|---:|---:|
| One four-block rotation | 0 | 24 | 4,238 | 4,238 |
| One four-block rotation | 1 | 96 | 202 | 202 |
| Two swaps | 0 | 24 | 8,380 | 8,378 |
| Two swaps | 1 | 80 | 205 | 204 |

## Release results

Labels give the starting version. All sizes are bytes. Savings use the smaller fixed-order patch for each pair. The three schedules reached identical logical scratch lengths on each pair.

| Input | Forward | Reverse | Weighted | Savings | Scratch | Growth | Budget |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ruff 0.11.8 | 3,672,482 | 3,936,503 | **2,920,356** | 20.48% | 151,552 | 117,536 | 271,276 |
| uv 0.7.12 | 5,655,252 | 5,880,313 | **4,552,600** | 19.50% | 319,488 | 33,072 | 353,395 |
| Polars 1.30.0 | 12,182,479 | 13,660,305 | **9,828,887** | 19.32% | 913,408 | 0 | 915,719 |
| Polars 1.26.0 | 9,740,687 | 8,888,901 | **7,405,897** | 16.68% | 913,408 | 0 | 915,355 |
| Ruff 0.9.8 | 2,195,287 | 1,917,444 | **1,736,215** | 9.45% | 262,144 | 240 | 265,203 |
| lxml 5.3.1 | 179,944 | 179,466 | **179,169** | 0.17% | 73,728 | 16,528 | 94,262 |
| DuckDB 1.3.1 | 1,829,971 | **1,822,353** | 1,824,181 | -0.10% | 507,904 | 24,432 | 532,695 |
| Blender 4.3.1 | 2,144,957 | **2,136,480** | 2,138,745 | -0.11% | 1,490,944 | 0 | 1,492,689 |
| pydantic-core 2.33.1 | **467,877** | 889,698 | 470,421 | -0.54% | 40,960 | 0 | 41,535 |
| orjson 3.10.17 | 9,180 | **8,355** | 9,255 | -10.77% | 4,096 | 0 | 5,332 |

Total weighted transfer was 31,065,726 bytes against 36,931,089 for the smaller fixed order per pair. Always using forward took 38,078,116 bytes and always using reverse took 39,319,818. The four weighted losses cost 7,537 bytes combined. Five pairs across Ruff, Polars and uv account for nearly all savings. This is a byte-weighted result on a development corpus.
