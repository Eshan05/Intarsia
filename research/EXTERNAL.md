# New releases against a wider detools sweep

**Filtered Intarsia saved 685,308 bytes (13.36%) against the smallest detools patch per release.** It won nine of ten comparisons. Median savings were 11.05%. The watchfiles patch grew by 481 bytes (0.21%). A sensitivity check excluding uvloop, which contributed 623,122 bytes of savings, leaves 6.15% saved and eight wins in nine.

| In-place method | Total patch bytes | Savings vs best of five | Wins vs best of five |
|---|---:|---:|---:|
| detools, best of 4 and 8 segments | 5,164,925 | −0.69% | 0 |
| detools, best of 4, 8, 16, 32 and 64 | 5,129,292 | — | — |
| Default weighted | 5,118,644 | 0.21% | 7 |
| Adaptive | 4,931,490 | 3.86% | 8 |
| Filtered adaptive | 4,443,984 | 13.36% | 9 |

The filter reduced the adaptive total by 487,506 bytes (9.89%). Eight patches shrank and two tied. Extending the detools sweep reduced its total by 35,633 bytes across greenlet and cffi. Filtered savings against the earlier two settings were 13.96%.

With separate output, BSDIFF40 totaled 6,283,702 bytes and xdelta totaled 7,556,289 bytes. Filtered Intarsia saved 29.28% and 41.19% respectively, winning seven and nine comparisons.

Growth alone exceeded the allowance for rapidfuzz, psutil, yarl, blake3 and PyYAML. The selected aiohttp library was identical. All 100 patches on the ten eligible pairs reconstructed exactly (30 Intarsia, 50 detools, 10 BSDIFF40, 10 xdelta).

## Design

We pinned [16 project pairs](external.txt) and the [comparison rules](external-protocol.md) before measuring patch sizes. The [manifest](external-wheels.txt) gives the exact PyPI wheel URLs, SHA-256 digests, lengths and binary paths. The runner reads one shared ELF library per release from the archives without installing the packages. These measurements describe small Linux x86-64 binaries. The earlier Qt and CatBoost results belong to a separate study.

For each pair, detools gets the smallest patch it produced across five segment counts. Intarsia uses the existing weighted planner, adaptive selector and filtered adaptive path. The filtered path makes its decision before seeing the final compressed size. Both in-place methods charge growth against 1% of target length. The runner checks the Rust verifier's reported scratch size and the padded detools image length. BSDIFF40 and xdelta reconstruct separately. See [baseline settings](COMPETITORS.md) for codec, alignment and accounting details.

The [raw rows](external.csv) include installation allowances, scratch sizes, segment lengths and every complete patch length in bytes. Each reported saving divides total bytes saved by total baseline bytes. The median gives each release equal weight. These tests do not rank application speed, peak RAM, physical disk allocation or patch staging costs.

## Replay

Run from the repository root. The benchmark verifies the [frozen checksums](external.sha256) before fetching the pinned wheels. To reuse local downloads, append `--cache DIR` with files named `PROJECT-VERSION.whl` using the spellings in external.txt. The recorded run used cached wheels. The final command alone summarizes the saved rows.

```sh
cargo build --release --locked
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 --with pyxdelta==0.3.0 python research/external.py --jobs 4 > replay.csv
python3 research/report_external.py replay.csv
python3 research/report_external.py
```
