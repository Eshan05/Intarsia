# Scheduling by the cost of losing a read

The smallest verified patch across three schedules saved **12,828 bytes (0.289%)** over filtered adaptive V3 on ten known updates. Six shrank and four kept the baseline. Generation time rose from 35.40 to 67.53 seconds in one serial run. The default planner remains unchanged.

| Schedule | Total bytes | Savings vs baseline | Smaller / equal / larger |
|---|---:|---:|---:|
| Filtered adaptive | 4,443,984 | — | — |
| Greedy by estimated savings | 4,697,530 | −5.705% | 3 / 2 / 5 |
| Regional search | 4,487,662 | −0.983% | 6 / 2 / 2 |
| Smallest of all three | 4,431,156 | 0.289% | 6 / 4 / 0 |

The regional order lost 56,059 bytes on uvloop. Excluding uvloop, selection saved 1.351%. On watchfiles the regional patch measured 221,055 bytes against 224,636 for filtered adaptive and 224,155 for the smallest of five detools layouts. This comparison reuses the [external releases](EXTERNAL.md) after inspecting their results. It cannot establish performance on unseen inputs.

## Method

The [generator](rate_order.py) prices each cross-block read by the estimated compressed cost of sending the target fragment directly, minus the estimated residual cost and signed offset length relative to the destination block. The fragment estimate uses the [existing filter](MATCHING.md). Only positive estimates enter the ordering graph. Other reads remain available to the encoder.

The [Rust scheduler](../src/bin/rate_order.rs) produces two orders. Greedy repeatedly overwrites the block with the least remaining incoming value. Regional uses that rule between contiguous regions of up to 16 blocks, then solves the internal order exactly for the additive estimate. Appending block $i$ after set $S$ loses its outgoing edges into $S$. A subset table minimizes the sum of these losses over all choices of the last block. Tests cross-check 72 generated graphs of two through seven blocks against every permutation.

This objective assumes that overwritten sources are lost. Actual scratch reuse and shared compression history can reverse the ranking. Each proposed order therefore goes through the reference scratch allocator, the same match filter and one continuous LZMA-alone stream. The baseline uses the frozen Rust adaptive planner and the same filter and codec. The selector compares complete patch sizes and favors the baseline on ties. It searches three orders with conditional read decisions. It does not solve the global joint optimization problem.

All 30 patches reconstructed byte for byte within the 1% allowance. All baseline sizes matched the frozen measurements. The [recorded times](rate-order.csv) include matching and record loading once, then candidate generation and compression. Additional time sums graph pricing and ordering plus both new encodes. The median additional time was 0.60 seconds. Verification, downloads and final export are excluded. The Python reference encodes the new orders, so these timings describe the prototype end to end and cannot isolate the cost of the Rust optimization.

## Replay

Run from the repository root. The benchmark uses the pinned external wheels. Append `--cache DIR` to reuse local wheels as in the recorded trial. Compare sizes only across runs.

```sh
cargo build --release --locked --bins
cargo test --locked --bin rate_order
uv run --no-project --python 3.12 --with detools==0.53.1 python research/rate_order.py > replay.csv
python3 research/report_rate.py
```

The last command checks the saved table. To generate a patch for a trusted feasible pair, supply a fresh output path. The verifier works on a disposable copy.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 python research/rate_order.py --generate OLD NEW PATCH
target/release/intarsia verify OLD PATCH NEW
```
