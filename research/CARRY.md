# Predicting carries in binary patches

A one-byte increment can change two bytes. For example, the little-endian value `ff 00` becomes `00 01`. V3 stores byte differences modulo 256, so it sends `01 01`. Predicting the carry turns this into `01 00`. Long runs of zeros can compress more cheaply.

The [Rust recoder](../src/bin/carry.rs) reads an existing V3 instruction stream and the target file. It recovers each source byte by subtracting the original difference from the target. No matching or scheduling runs again. The new stream keeps all source references, literals, scratch slots and write order. The only changes are two mode bits in the block count and the difference bytes. The [experimental decoder](carry.patch) accepts tagged and original streams. The frozen V3 installer only accepts original streams.

## Prediction rule

For each source byte, subtract the incoming carry from the original residual modulo 256. The [decoder](../src/carry_codec.rs) interprets this encoded byte as signed, adds the incoming carry, then adds the resulting step to the source byte modulo 256. Both sides compute the next carry by adding the step to the source byte and taking the arithmetic right shift by eight.

Single mode wraps the step to signed eight bits before computing the next carry. Chain mode keeps the wider step. Both start with zero at each group of up to 64 blocks and advance only on residual bytes. Literal bytes leave the carry untouched. The Rust unit test exhausts all 393,216 combinations of mode, incoming carry, source byte and target byte. Unrelated adjacent residuals can make prediction worse. The runner keeps the original patch eligible.

## Chrome directory replay

**Chain mode saved 2,829,308 bytes (7.62%) under both limits.** Only the framework stream changed. The [six complete patches](carry-chrome.csv) each reconstructed 316 files byte for byte on disposable copies of macOS Chrome 159.0.8154.108 → 159.0.8154.113. All used the same 8,224-byte header length. Each baseline matched its earlier seven-stream patch byte for byte.

| 1% basis | Growth + scratch | Original transfer | Single | Chain |
|---|---:|---:|---:|---:|
| Changed files | 6,376,992 | 37,122,389 | 34,308,100 | 34,293,081 |
| Entire version directory | 7,843,360 | 37,121,225 | 34,306,936 | 34,291,917 |

The tighter limit costs only 1,164 more transfer bytes and saves 1,466,368 bytes of logical workspace. Both patches measure below the [36,934,848 bytes recorded for Google Updater](CHROME.md#what-actually-downloaded-on-this-mac). The smallest is 7.16% below that download. Intarsia covers the versioned framework directory. The Google pipeline has different installation scope and unknown scratch usage. This comparison cannot establish an end-to-end win. The predictor was selected after inspecting samples from this release.

## Linux cross-check

Across [ten previously studied ELF updates](carry-linux.csv), single mode reduced total transfer from 4,122,842 to 4,102,456 bytes (0.49%). Chain mode used 4,102,567 bytes. Both beat the baseline on all ten pairs. Multidict saved 8,476 bytes in single mode (21.65%), while uvloop saved 4,898 (0.15%). All 30 reconstructions matched exactly at the original per-file 1% allowance. These are known releases. The study used the same gated sequence plans and LZMA profile 3-0-12-273 throughout.

## Unseen projects

Chained carry saved **62,085 bytes (2.17%)** across 20 eligible binaries from 13 projects. Median pair saving was 1.41%. Removing the largest baseline, Linux pyroaring, left 1.89% pooled savings. This last check measures sensitivity to one large update.

| Build | Eligible | Smaller / tied / larger | Original bytes | Chain bytes | Saved |
|---|---:|---:|---:|---:|---:|
| macOS | 11 | 10 / 0 / 1 | 1,174,595 | 1,160,167 | 1.23% |
| Linux | 9 | 8 / 0 / 1 | 1,685,831 | 1,638,174 | 2.83% |
| Total | 20 | 18 / 0 / 2 | 2,860,426 | 2,798,341 | 2.17% |

The [protocol](carry-holdout-protocol.md) fixed 16 projects and two platforms before compression. The [wheel manifest](carry-holdout.tsv) pins the inputs. Of 32 pairs, eight exceeded the 1% allowance through growth alone, three lacked a qualifying common binary and one was unchanged. The [full results](carry-holdout.csv) include all exclusions. Each pair represents one shared library. Platforms for the same project are related observations.

The [runner](carry_holdout.py) compared chain directly with the unmodified gated plan. Both modes used identical scratch and produced exact outputs in all 20 comparisons. Coverage on macOS grew from 216 to 217 bytes and pyahocorasick on Linux grew from 329 to 331. A second run reproduced the CSV exactly after style-only edits to the runner. These results support offering chain as a candidate. They do not establish a universal advantage or a comparison against other updaters.

Replay from the repository root. The runner downloads the pinned wheels as data or reads original wheel filenames from an optional `--cache DIR`. The [input audit](REPRODUCING.md#input-selection) repeats the historical selection against the current catalog.

```sh
WORK=$(mktemp -d)
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/carry_holdout.py > "$WORK/carry.csv"
diff -u research/carry-holdout.csv "$WORK/carry.csv"
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/report_carry.py --carry "$WORK/carry.csv"
```

The [report](report_carry.py) checks exclusions, storage, both candidates and the winner against the [first-order](selection-carry.csv) and [two-order](second-order-known.csv) tables. Omit `--carry` to use the recorded rows. To check three new runs together, also supply `--selection` and `--second` with the corresponding [selector outputs](SELECTION.md#replay).

## Replay

Run from the repository root with fresh output paths. The receiver reads a staged patch. The logical limit covers growth and peak scratch, excluding patch staging, RAM and physical filesystem overhead.

### Linux replay

First build the release binaries and [prepare the ELF fixtures](RELOCATE.md#prepare-reusable-elf-fixtures). Keep `WORK` and `FIXTURES` from that step. The Linux run needs no Chrome inputs.

```sh
cargo test --locked --bin carry
ELF_WORK="$WORK/elf"
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/carry.py "$ELF_WORK" --fixtures "$FIXTURES" > "$ELF_WORK.csv"
diff -u research/carry-linux.csv "$ELF_WORK.csv"
```

### Chrome replay

Set `VERSIONS` to the archived version directories' parent and `GROUP` to the directory containing both selected [adaptive grouping patches](DIRECTORY.md#adaptive-grouping).

```sh
CHROME_WORK="$(mktemp -d)/chrome"
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/carry.py "$CHROME_WORK" --versions "$VERSIONS" --group "$GROUP" > "$CHROME_WORK.csv"
diff -u research/carry-chrome.csv "$CHROME_WORK.csv"
```
