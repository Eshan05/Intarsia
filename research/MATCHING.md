# When does a source read pay for itself?

**Discarding 142,823 reads saved 992,890 compressed bytes (2.06%).** The median pair saved 0.91%. All 36 reconstructions matched. The original planner remains unchanged.

| Known release pairs | Baseline bytes | Filtered bytes | Saved | Smaller / equal / larger |
|---|---:|---:|---:|---:|
| Development | 31,060,733 | 30,521,134 | 1.74% | 8 / 1 / 1 |
| First holdout | 3,370,152 | 3,248,134 | 3.62% | 5 / 1 / 0 |
| Large binaries | 13,838,084 | 13,506,811 | 2.39% | 2 / 0 / 0 |
| **All** | **48,268,969** | **47,276,079** | **2.06%** | **15 / 2 / 1** |

The filter replaced 8,793,319 residual bytes with the same number of target bytes and removed 1,101,811 raw control bytes. It changed 1,409 of 4,084 groups. CatBoost and both Polars releases supplied 71.25% of the net savings. Regex had the largest proportional gain (12.74%). The only loss was 18 bytes on lxml.

Median extra generation time was 2.19 seconds. CatBoost took about 55 extra seconds to save 312,157 bytes. The next experiment should isolate how much a cheaper rule can recover before investing in a new matcher.

## Method

Each pair uses the [recorded selector choice](selection.csv), the same match records, write order, scratch saves, growth allowance and LZMA settings. The experiment can discard a read and send the target bytes directly. It cannot discover another source range or reassign a freed slot. All 18 releases informed earlier work, so this is a regression study.

Within each 4 KiB block, a shortest path chooses which reads to keep. Each edge pays for the source delta from the previous retained read, the read length and one signed length for any intervening run of literals. Dropping a read can change the next source delta. The search takes quadratic time in the number of reads per block.

The payload estimate charges each original fragment separately. It uses the smaller of raw size and level-one zlib size minus the six wrapper bytes, with zero cost for all-zero fragments. The search omits the instruction count and group framing. A second check includes them by compressing the entire proposed group of up to 64 blocks with level-one zlib. Only strictly smaller groups pass. The final measurement uses one continuous LZMA stream per patch, so the group check can choose poorly.

The runner checks its original encoding against the Rust byte stream and each compressed baseline length against the earlier selector result. The Rust verifier applies both patches to disposable copies and compares every output byte with the target.

## Replay

To regenerate [all 18 measurements](match-cost.csv), use the [release replay](REPRODUCING.md#original-release-comparisons) with `--studies match-cost`.

Use a project label from [selection.csv](selection.csv) and its trusted inputs from the [development](ORDERS.md), [first holdout](HOLDOUT.md) or [large](LARGE.md) study. Append `--records PATH` to reuse cached matches as in the recorded run. Otherwise the runner regenerates matches.

```sh
cargo build --locked --release
uv run --no-project --python 3.12 --with detools==0.53.1 python research/test_match_cost.py
uv run --no-project --python 3.12 --with detools==0.53.1 python research/match_cost.py LABEL OLD NEW
python3 research/report_matching.py
```

The last command checks and summarizes [saved rows](match-cost.csv). The unit tests compare the estimated cost with exhaustive selection on 60 small blocks, check signed integer lengths and exercise merged literals across a scratch read.

`changed` counts accepted groups. `dropped` counts discarded reads in those groups. Literal and control byte changes refer to uncompressed streams. Estimated extra wall time is `filter_s + pruned_s - baseline_s`. Filtering includes loading records, rebuilding the baseline for validation and writing the candidate. Matching, scheduling and verification are outside the timer. Each pair ran once with up to six jobs at a time. Timings describe this Python experiment and include contention.
