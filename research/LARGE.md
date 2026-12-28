# Large binary holdout

The four [version pairs](large.txt) were selected before generating patches. The [checksum list](large.sha256) pins those choices and the original [trial harness](holdout.py). Each pair uses the largest member of both Linux x86-64 wheels. The paths match within each pair, all eight files are ELF binaries and both endpoints fall within 100–500 MiB. The test covers extracted binaries only.

| Project | Versions | Target MiB | Eligibility |
|---|---|---:|---|
| llvmlite | 0.45.0 → 0.45.1 | 160.11 | Identical library |
| Qt WebEngine | 6.8.1 → 6.8.2 | 177.27 | Growth 8,192 bytes |
| JAX (jaxlib) | 0.6.1 → 0.6.2 | 306.31 | Growth 4,374,128 bytes exceeds 3,211,882-byte allowance |
| CatBoost | 1.2.7 → 1.2.8 | 283.21 | Growth 1,422,544 bytes |

## Results

All six patches reconstructed the expected files byte for byte. Reverse won both comparisons. Weighted sent 15,615,664 bytes versus 13,838,084 for the smaller fixed order per pair, a 12.85% increase. Two changed, feasible binaries cannot establish a size trend.

| Binary | Forward bytes | Reverse bytes | Weighted bytes | Weighted regression | Scratch bytes |
|---|---:|---:|---:|---:|---:|
| Qt WebEngine | 5,691,441 | 5,649,116 | 5,686,206 | 0.66% | 1,847,296 |
| CatBoost | 9,989,541 | 8,188,968 | 9,929,458 | 21.25% | 1,544,192 |

Within each pair all three schedules used the same logical scratch length. Generation across both pairs took 179.55 s for reverse alone, 186.86 s for weighted, 195.05 s for forward alone and 243.17 s for trying both fixed orders. Each total includes 131.43 s of shared matching and export. [Recorded samples](large.csv)

## Method

Use the [original settings](holdout-protocol.md) for the matcher, scratch allocation, write orders and compression. Count positive growth and scratch file length against 1% of target bytes. Within each pair, reuse the same matches. Generate and apply all three patches on disposable copies and verify the exact target. Lower patch bytes are better. The baseline takes the smaller of forward and reverse per pair and pays for both encodes.

Timing includes matching and record export once per strategy, plus the required planning and LZMA passes. Exclude download, extraction, comparison and verification. These are single-run observations. They do not measure installation speed.

## Replay

Run from the repository root. The runner checks source hashes and downloads the [pinned wheels](large-wheels.txt) without installing them. It checks SHA-256 before extracting a library. The measured run used a cache of those wheels and invoked each project separately. Use research/large.csv in place of replay.csv to recalculate the results without downloading inputs.

```sh
cargo build --release --locked
uv run --no-project --python 3.12 --with detools==0.53.1 python research/large.py > replay.csv
python3 research/report_holdout.py --large < replay.csv
```

## Why weighted lost on CatBoost

The matcher found the same source ranges for every schedule. When a source block has already been overwritten and no saved copy remains, the encoder sends the target bytes directly as literals. All three schedules started with 7,083,425 bytes of unmatched literals and had 377 available scratch slots.

| Schedule | Extra literal bytes after overwrite | Level-1 zlib bytes | Final LZMA bytes |
|---|---:|---:|---:|
| Reverse | 3,103,515 | 12,544,674 | 8,188,968 |
| Weighted | 9,116,765 | 15,646,001 | 9,929,458 |
| Forward | 20,781,141 | 16,446,873 | 9,989,541 |

The selected weighted order used 64 KiB regions. Of its extra literals, 7,357,689 bytes came from matches at lower source offsets. A descending traversal leaves those source blocks intact until the higher destination has read them. The weighted scheduler minimizes bytes at risk at the current step. The scratch allocator then decides what to preserve, so that local choice cannot guarantee a low total cost.

### Controlled replay

For every range sent literally by either reverse or weighted, force both schedules to send that range literally. Keep each original write order, scratch saves and slot numbering. This removes reads and never adds one. Compare the rewritten streams with the originals, using the same LZMA settings.

| CatBoost | Weighted bytes | Reverse bytes | Gap |
|---|---:|---:|---:|
| Original | 9,929,458 | 8,188,968 | 1,740,490 |
| Same literal ranges | 9,845,594 | 9,814,414 | 31,180 |

The gap shrank 98.2%, mostly because reverse lost its ability to reuse data. This diagnostic deliberately makes reverse worse. It shows the importance of which ranges become literals. It cannot assign an exact fraction of the gap to scratch pressure alone, since literal choices also change the compression stream.

The fast proxy ranked reverse first when given the three emitted streams. The frozen planner only scores the two weighted region widths. This makes candidate selection worth testing before changing the compressor or tuning the allocator.

To replay, extract the pinned `catboost/_catboost.so` members from the two [wheels](large-wheels.txt) as OLD and NEW. The diagnostic expects trusted inputs. It regenerates the matches unless supplied with the corresponding `--records` file.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 python research/diagnose.py OLD NEW
```

The diagnostic reproduced all three unmodified Rust streams byte for byte. All five patches, including both controlled variants, reconstructed 296,969,984 bytes using 1,544,192 scratch bytes and 1,422,544 growth bytes.
