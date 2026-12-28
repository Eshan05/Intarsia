# Complete patch generation

Run from the project root on 64-bit macOS or Linux. Build the release binaries first. For the pinned wheels, the harness downloads the inputs outside the timed region and checks their hashes.

```sh
cargo build --locked --release
uv run --no-project --python 3.12 --with detools==0.53.1 python research/check.py --pipeline > wheels.jsonl
python3 research/summarize.py < wheels.jsonl
```

For Blender use the Linux x64 archives in the [Blender 4.3 release directory](https://download.blender.org/release/Blender4.3/). Check each archive against its published SHA-256 manifest. Extract only the executable at `blender-VERSION-linux-x64/blender`. Pass the 4.3.1 and 4.3.2 executable paths as OLD and NEW.

| Release | Executable SHA-256 |
|---|---|
| 4.3.1 | `5efd7595024100de2589f648cb77b2aaaf32a9248a1cb42deab50cfdb83c7abe` |
| 4.3.2 | `23fa8e83d8152f11246d7172819baa5a00e8e1e706dbc204cc85912db3f368c4` |

### Blender inputs

Use a fresh `WORK` directory. This fetches about 703 MiB of compressed data. It verifies each archive before reading the executable as data. The [release runner](replay.py) checks the extracted SHA-256 values above before starting the Blender case.

```sh
WORK=$(mktemp -d)
(
    set -e
    cd "$WORK"
    base=https://download.blender.org/release/Blender4.3
    for version in 4.3.1 4.3.2
    do
        archive="blender-$version-linux-x64.tar.xz"
        curl -fLO "$base/blender-$version.sha256"
        curl -fLO "$base/$archive"
        awk -v name="$archive" '$2 == name' "blender-$version.sha256" | shasum -a 256 -c -
        tar -xOf "$archive" "blender-$version-linux-x64/blender" > "$version.bin"
        shasum -a 256 "$version.bin"
    done
)
```

For the full pipeline, substitute `"$WORK/4.3.1.bin"` and `"$WORK/4.3.2.bin"` for OLD and NEW.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 python research/pipeline.py OLD NEW --label exe > blender.jsonl
python3 research/summarize.py < blender.jsonl
```

### Isolating slot release order

The [standalone samples](planner.txt) time three fresh processes per planner on identical match records. Run `python3 research/report_planner.py` to recalculate medians and check each compressed patch against [pipeline.jsonl](pipeline.jsonl). These samples exclude matching and final compression.

When several slots become free at the same step, Python iterates a set and Rust releases slots in first-read order. The [control patch](slot-order.patch) changes just those two lines in a temporary copy of the Python reference. The runner compares the uncompressed instruction streams byte for byte and checks their lengths and SHA-256 values against [slot-order.csv](slot-order.csv).

```sh
cargo build --release --locked --bins
uv run --no-project --python 3.12 --with detools==0.53.1 python research/replay.py "$WORK/control" --studies planner slot-order --blender "$WORK/4.3.1.bin" "$WORK/4.3.2.bin"
python3 research/report_planner.py --planner "$WORK/control/planner.txt"
```

Add `--projects orjson lxml pydantic-core` and omit `--blender` for the three wheel pairs. The write-order totals in this report use the [saved records](orders.txt) unless you also supply `--orders`.

## Reading the samples

Each pair gets three trials per pipeline, in Python/Rust, Rust/Python, Python/Rust order. Each worker runs in a fresh process. The harness records a sample only after the Rust verifier reconstructs the exact target on a disposable copy. The summary checks that repeated patch hashes agree within each pipeline.

- **Wall** covers process startup, imports, matching, planning, compression, output and worker shutdown. Verification and hashing follow the timer. No cache flush or durability barrier is requested.
- **Match** includes suffix array construction and bsdiff matching. The suffix and diff columns are components of match. Both pipelines use the same detools matcher.
- **Export** covers splitting matches and writing records after deducting matcher time. The Rust planning interval includes child startup, reading records and writing raw instructions. The Python interval covers scheduling and encoding after deducting LZMA writes. Its input grouping runs separately.
- **LZMA** covers writes and close, including the final flush. Reading the Rust raw file, other setup and cleanup remain in wall time. Independent stage medians need not sum to the median wall time.
- **RSS** is the per-process high-water mark from getrusage. The parent runs matching and compression. The Rust child runs between them. Their peaks may occur at different times. No synchronized process-tree peak was measured.
- **Disk** counts logical temporary lengths on the generator. The detools 0.53.1 mmap path simultaneously holds a suffix array of 4 × (old length + 1) bytes and a difference buffer of target length + 1. The bridge column counts the measured lengths of records and raw instructions after planning. Those files reach full size after the matcher closes its temporary files. The final patch and inputs are separate. The installer's one-percent allowance applies only during reconstruction.

## Recorded run

Run `python3 research/summarize.py < research/pipeline.jsonl` to calculate the medians. Compute wall time change as 100 × (Rust pipeline median / Python median − 1).

| Blender stage | Python | Rust planner pipeline |
|---|---:|---:|
| Matching | 28.853 s | 29.181 s |
| Record export | — | 0.242 s |
| Planning and encoding | 1.406 s | 0.876 s |
| LZMA writes and close | 12.589 s | 12.643 s |
| Total wall time | 43.071 s | 43.063 s |

The matcher required 711.77 MiB of logical temporary files in both pipelines. The subsequent Rust handoff used 285.45 MiB. Median peak RSS was 1,038.45 MiB for the reference and 1,038.50 MiB for the Python parent with a Rust planner. The Rust child peaked at 188.64 MiB.

A [separate rerun](pipeline-replay.jsonl) using freshly downloaded wheels reproduced all 18 patch hashes. The pydantic-core timing changed direction (2.185 s Python, 2.098 s with Rust), illustrating why the small differences in the first run are inconclusive. Recalculate those medians with `python3 research/summarize.py < research/pipeline-replay.jsonl`. The [replay tests](test_replay.py) compare the size and SHA-256 of every corresponding patch.
