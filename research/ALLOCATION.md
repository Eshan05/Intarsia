# Does exact scratch allocation pay off?

This pilot holds the write order, match records, slot count and V3 format fixed. It changes which original 4 KiB blocks survive an overwrite. A saved block occupies one slot through its last read. The installer reads before it saves, so intervals ending at a step can share slots with intervals beginning there.

## Two objectives

1. Maximize the sum of estimated savings. For every read after overwrite, subtract the level-1 zlib length of its residual from the level-1 zlib length of the target range. Sum by source block. The [interval formulation](SELECTION.md) solves this objective exactly with minimum-cost flow. The pilot contracts timeline stretches without a useful interval endpoint.
2. Minimize the final LZMA-alone patch length, including control bytes. Only the small cases enumerate all feasible preservation sets. Each set uses the same deterministic slot assignment and emits matched residuals when available. The minimum is conditional on those choices.

The Rust planner supplies the greedy preservation set and the common write order. Both sets use the Python reference encoder to keep slot numbering consistent within the comparison. Simultaneous slot releases can differ from Rust, so these compressed sizes can differ slightly from the earlier Rust measurements. Every measured patch must reconstruct the exact target through the Rust verifier. Equal additive scores may yield different compressed sizes.

## Cases

- Small cases use Python 3.12 seeds 0 through 15 twice each. Shuffle eight 4 KiB source blocks and perturb a random prefix of each using additive residuals. Prepend 92 or 192 unchanged blocks to fund one or two slots under the 1% budget. Keep forward order and enumerate every feasible set of blocks with a later read, including negative and zero estimated gains.
- Release cases use all six comparable pairs from the [first holdout](HOLDOUT.md) and both from the [large holdout](LARGE.md). Use the adaptive order chosen for each pair. These are regression cases. The release experiment compares two policies without claiming a compressed optimum.

## Replay

Use the [release replay](REPRODUCING.md#original-release-comparisons) with `--studies allocation-releases` to test all eight real pairs from their pinned wheels. Only the synthetic cases enumerate the complete feasible set.

Build from the repository root. OR-Tools is a research dependency. The installed planner and verifier do not use it.

```sh
cargo build --locked --release
uv run --no-project --python 3.12 --with detools==0.53.1 --with ortools==9.14.6206 python research/allocation.py
uv run --no-project --python 3.12 --with detools==0.53.1 --with ortools==9.14.6206 python research/allocation.py --pair NAME OLD NEW
```

For NAME use the project label. For OLD and NEW use the extracted binaries from the linked studies. The recorded runs reused previously exported matches via `--records PATH`. Only use that option with trusted records from the same pair. Times include building and solving the flow graph, excluding the gain calculation, matching, planning, compression and verification. Concurrent runs make them indicative only.

## Findings

The [32 small cases](allocation-small.csv) covered 429 feasible assignments. Flow matched the best additive score in all 32 and the smallest compressed patch in 27. Compared with greedy, five patches shrank, one grew and 26 tied. For seed 10 with two slots, estimated savings rose by five bytes while the compressed patch grew by five bytes.

| Total patch bytes | Greedy | Flow | Best enumerated |
|---|---:|---:|---:|
| Small cases | 476,186 | 475,624 | 475,612 |
| Six smaller release pairs | 3,369,050 | 3,365,590 | — |
| Two large release pairs | 13,829,758 | 13,843,445 | — |

Across the [eight release pairs](allocation-releases.csv), flow increased estimated savings by 179,619 bytes. The actual patches grew by 10,227 bytes (0.059%). Three shrank, two grew and three tied. CatBoost alone gained 142,833 estimated bytes while growing 12,747 bytes. This discrepancy is consistent with differences between compressing individual ranges with zlib and compressing grouped instructions, residuals and literals with LZMA. The experiment does not isolate which difference matters most.

Keep the greedy policy. The small-case headroom was limited and exact optimization of this score did not yield a net transfer benefit on release data. This leaves the true compressed optimum on real binaries unknown.
