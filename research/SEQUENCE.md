# Pricing a match in context

The [Rust scorer](../src/bin/sequence.rs) reduced complete patch transfer by **299,874 bytes (6.75%)** across ten known updates with the existing group acceptance rule. Six patches shrank, two tied and two grew. All 40 installations reproduced the requested file exactly within the original 1% budget. The [external set](EXTERNAL.md) also contains five infeasible updates and one unchanged file, all excluded here.

| Prices | Group acceptance | Total patch bytes | Saved vs baseline |
|---|---|---:|---:|
| Fragment | DEFLATE check | 4,443,984 | — |
| Fragment | Always | 4,442,775 | 1,209 |
| Sequence | DEFLATE check | 4,144,110 | 299,874 |
| Sequence | Always | 4,144,408 | 299,576 |

The median release saved 0.76% with the check. uvloop accounted for 279,353 bytes of the gain. Excluding it, total transfer fell from 949,250 to 928,729 bytes (2.16%). The losses were multidict (+116 bytes) and MarkupSafe (+48 bytes). Keeping the smaller complete patch per release would save 300,038 bytes and require both encodes. See the [per-release measurements](sequence.csv).

## Method

The [earlier controls](STRUCTURE.md) showed that preserving local order helps compression. Here every target stays fixed. The [runner](sequence.py) reuses the adaptive schedule, source candidates, scratch assignments and V3 LZMA settings. It checks that the [fragment filter](MATCHING.md) reproduces the baseline stream byte for byte. The DEFLATE check accepts a proposed group only when level 1 zlib makes it strictly smaller than the unfiltered group. Final transfer uses a single continuous LZMA-alone stream.

For each group of up to 64 blocks, score two hypothetical byte streams in write order. One contains all target bytes, the other all available read residuals. In each stream a greedy parser checks the most recent candidate in a four-byte hash bucket for an exact match of 4 to 273 bytes. It spreads a proxy cost across each matched phrase, charging a flag bit, the distance bit width and an Elias gamma length. Other bytes pay the order-one predictive cost from the structure experiment. Separate byte counts persist across groups, while match histories reset.

A shortest path per block trades the estimated residual cost against the literal cost, including signed lengths, source deltas and intervening literal runs. It can discard a read but cannot introduce a new source. Tests enumerate every subset on small cases. The path is optimal only for those fixed prices. Dropping reads changes the actual compression history, and the approximation omits changes to operation counts and group framing. The result gives a smaller feasible transfer size, with no proof of global optimality.

One serial run spent 1.68 seconds preparing and selecting sequence proposals and 7.30 seconds compressing the unconditional proposals. Selection includes Python framing, file I/O, the Rust subprocess and the group check. Timings exclude matching, schedule construction, verification and other encodes. This research harness holds whole streams in generator memory. The installer is unchanged.

## Replay

Run from the repository root. The recorded run reused verified [relocation fixtures](RELOCATE.md) via `--fixtures DIR`. The standard command rebuilds them from pinned wheels. Append `--cache DIR` for a local wheel cache.

```sh
cargo build --release --locked --bins
cargo test --locked --bin sequence
shasum -a 256 -c research/external.sha256
uv run --no-project --python 3.12 --with detools==0.53.1 python research/sequence.py > replay.csv
diff -u <(cut -d, -f1-4,7-8 research/sequence.csv) <(cut -d, -f1-4,7-8 replay.csv)
```

The comparison skips timing columns. The dropped count covers reads omitted before the group check. These releases informed development. Test the unchanged rule on unseen updates before adopting it by default.

## Frozen test on new projects

**Transfer fell 4.77% across 15 eligible updates from previously unused projects.** The two scorers produced 5,630,620 and 5,362,048 bytes respectively, saving 268,572 bytes. The median per-update saving was 2.445%. Eleven patches shrank, two tied and two grew. All 30 reconstructions matched the requested binaries byte for byte with the same scratch usage per pair.

The [protocol](sequence-protocol.md) fixed the [24 pairs](sequence-holdout.txt), selection rules and primary comparison before measuring patch sizes. Both methods used the same group check. Every sequence patch counted, even when larger. The [wheel manifest](sequence-wheels.txt) pins the inputs. No project or wheel digest overlapped prior wheel manifests. Local checksums capture the tested code and inputs without providing an independently timestamped registration.

| Comparison | Filtered adaptive | Sequence | Saved |
|---|---:|---:|---:|
| All eligible | 5,630,620 | 5,362,048 | 4.77% |
| Excluding asyncpg, the largest baseline | 3,597,857 | 3,505,248 | 2.57% |
| asyncpg alone | 2,032,763 | 1,856,800 | 8.66% |

The two regressions were kiwisolver (+1,728 bytes) and simplejson (+9 bytes). PyMongo and contourpy tied. Growth alone exceeded the budget for hiredis, msgpack, python-rapidjson, pycares and SQLAlchemy. The selected binaries for httptools, websockets and lz4 were unchanged. PyPI returned 404 for pysimdjson 6.0.3. The [results](sequence-holdout.csv) retain all 24 rows.

This supports transfer savings on unseen manylinux x86-64 extensions under the tested 1% allowance. The study covers one shared library per pair. It leaves other formats, architectures, budget levels and generator resource tradeoffs open.

### Replay the holdout

Run from the repository root. The [runner](sequence_holdout.py) checks the frozen inputs before generation. The last command summarizes the recorded results and excludes the largest baseline for the second line.

```sh
cargo build --release --locked --bins
shasum -a 256 -c research/sequence.sha256
uv run --no-project --python 3.12 --with detools==0.53.1 python research/sequence_holdout.py > holdout-replay.csv
diff -u research/sequence-holdout.csv holdout-replay.csv
uv run --no-project --python 3.12 --with detools==0.53.1 python research/sequence_holdout.py --report research/sequence-holdout.csv
```
