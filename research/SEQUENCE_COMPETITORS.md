# Sequence pricing against other patch generators

**Intarsia sent 18.12% fewer bytes than detools in place and produced the smaller patch on all 15 eligible updates.** Excluding asyncpg, the largest detools patch, leaves 14.94% saved. The narrowest relative win was 1.31% on kiwisolver.

| Reference | Output | Total bytes | Intarsia savings | Median saving | Intarsia wins |
|---|---|---:|---:|---:|---:|
| detools, best of five layouts per update | In place | 6,548,387 | 18.12% | 21.21% | 15/15 |
| BSDIFF40 | Separate | 7,761,587 | 30.92% | 21.55% | 13/15 |
| xdelta | Separate | 12,802,137 | 58.12% | 45.39% | 13/15 |

Sequence pricing produced 5,362,048 bytes. The earlier filtered planner already beat detools on all 15, with 5,630,620 bytes (14.02% saved). Sequence pricing saved another 268,572 bytes across the set. Both separate-output tools beat Intarsia on PyMongo and contourpy.

All 135 reconstructions matched exactly across two Intarsia paths, five detools layouts and two separate-output tools per update. Of the original 24 pairs, five exceeded the growth allowance, three had identical selected binaries and one lacked a requested release. Results apply to these Linux x86-64 libraries and the tested settings.

## Comparison rules

The [runner](sequence_competitors.py) regenerates both Intarsia patches for the [same holdout](SEQUENCE.md#frozen-test-on-new-projects) and requires every field to match the earlier measurements. It then runs the [existing comparison](COMPETITORS.md#scope) with the five layouts from the [external protocol](external-protocol.md). These results reuse known releases. There was no additional tuning or choice between complete Intarsia patches.

For each update, the in-place methods get the old file length plus 1% of target length rounded down. Intarsia charges positive growth and peak logical scratch. detools uses SAIS, LZMA and a minimum shift of one segment. We count its smallest complete patch across 4, 8, 16, 32 and 64 segments, checking that every padded image fits the allowance. Intarsia also uses detools as a source of matches. The comparison measures the resulting patch pipelines.

BSDIFF40 and default pyxdelta keep the original readable while writing separate output. They provide transfer references under different storage constraints. The measurements cover complete patch files, including headers. They exclude patch staging, physical filesystem allocation, RAM, time and recovery after interruption.

## Replay

Run from the repository root. The command checks the source manifests and reads the [pinned wheels](sequence-wheels.txt) without installing them. The measured run used cached downloads via `--cache DIR`, named `PROJECT-VERSION.whl` using [these spellings](sequence-holdout.txt). Omit that option to fetch the archives.

```sh
cargo build --release --locked --bins
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 --with pyxdelta==0.3.0 python research/sequence_competitors.py --jobs 3 > comparison.csv
diff -u research/sequence-competitors.csv comparison.csv
python3 research/report_sequence_competitors.py comparison.csv
```

Run the [report](report_sequence_competitors.py) without arguments to summarize the [recorded rows](sequence-competitors.csv). Each per-release line gives the project, winning segment count, detools bytes, sequence bytes, bytes saved and percentage saved. Summary lines give the reference total, savings in bytes and percent, median savings and Intarsia wins, ties and losses.
