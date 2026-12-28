# First held-out release comparison

The [protocol](holdout-protocol.md), [release pairs](holdout.txt) and planner sources were hashed before measurement. All [frozen checksums](holdout.sha256) matched afterward. These projects were absent from the original development set. This test covers one native binary per wheel on Linux x86-64, not entire packages.

**Weighted scheduling saved 67,754 bytes in total (1.97%), but won only two of six comparisons.** Median savings across projects were −0.07%. Removing grpcio as a sensitivity check leaves a 15,860-byte increase (0.64%). The aggregate gain depends on that one project.

| Project | Smaller fixed order | Fixed bytes | Weighted bytes | Savings |
|---|---|---:|---:|---:|
| grpcio | Forward | 946,574 | 862,960 | 8.83% |
| NumPy | Reverse | 80,834 | 80,865 | −0.04% |
| pandas | Reverse | 380,359 | 389,811 | −2.49% |
| Shapely | Reverse | 4,019 | 3,945 | 1.84% |
| PyArrow | Forward | 1,486,073 | 1,491,959 | −0.40% |
| regex | Reverse | 545,933 | 546,498 | −0.10% |
| **Total** | | **3,443,792** | **3,376,038** | **1.97%** |

All 18 generated patches reconstructed their targets byte for byte within budget. No ties. Six of the twelve planned pairs were outside the comparison.

- Pillow, tokenizers and zstandard grew by 192,856, 144,840 and 240,784 bytes, exceeding allowances of 34,312, 90,868 and 121,383 bytes.
- SciPy and Matplotlib had byte-identical selected binaries.
- PyPI returned HTTP 404 for CMake 3.31.5. No substitute was selected.

## Cost

One sequential run on Apple M5 with Python 3.12 and detools 0.53.1. Matching and record export took 22.37 s across six pairs. Adding planning, raw file I/O and compression gave 36.31 s for weighted, 34.64 s for forward alone, 36.69 s for reverse alone and 48.97 s for trying both fixed orders and keeping the smaller patch. These totals reuse the matching measurement once per strategy and exclude downloads, setup and verification. Timing differences are descriptive.

## Replay

Run from the repository root. The runner downloads the [pinned wheels](holdout-wheels.txt), checks their hashes and extracts the selected binaries without executing them. The original run used a local cache of the downloaded wheels. A missing pair stays missing.

```sh
cargo build --locked --release
uv run --no-project --python 3.12 --with detools==0.53.1 python research/holdout.py > replay.csv
python3 research/report_holdout.py < replay.csv
```

To summarize the [recorded samples](holdout.csv) without downloads, run `python3 research/report_holdout.py < research/holdout.csv`. The hash check applies to the frozen experiment sources, so preserve this source version when changing the planner.
