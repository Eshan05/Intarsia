# Reproducing Intarsia results

Run from the repository root. Start with the saved measurements to check the published arithmetic. To test collection, regenerate the relevant rows from the pinned inputs and run the report on those rows. Use fresh paths for all generated data. Never apply an experiment to a live installation.

## Check the saved evidence

These commands use Python 3.12 and the files in this repository. They need no downloads or Rust build.

```sh
python3 research/figures.py
python3 research/report_sequence_competitors.py
python3 research/report_budget.py
python3 research/report_budget_select.py
python3 research/report_planner.py
python3 research/summarize.py < research/pipeline.jsonl
python3 research/summarize.py < research/pipeline-replay.jsonl
python3 research/report_order_gate.py --lzma
```

[figures.py](figures.py) checks the four README SVGs byte for byte. It draws the rotation example and renders [tool totals and per-update savings](sequence-competitors.csv) and [feasibility by budget](budget.csv) from the validated tables. Use `--output DIR` to write a separate set. The planner report recomputes the medians of [24 process samples](planner.txt), checks the final patch identities and totals the [30 verified schedule results](orders.txt).

## Build and test

Use 64-bit macOS or Linux with a Rust toolchain supporting edition 2024, a C toolchain, zlib and liblzma development files, Git, `patch`, `shasum` and uv. The release replay was exercised with Rust 1.100.1 and CPython 3.12.16. The function below collects the Python dependencies for the studies on this page. The individual guides give smaller dependency sets.

```sh
WORK=$(mktemp -d)
run_research() {
    uv run --no-project --python 3.12 \
        --with detools==0.53.1 --with bsdiff4==1.4.4 --with pyxdelta==0.3.0 \
        --with ortools==9.14.6206 --with packaging==26.4 \
        --with iced-x86==1.21.0 --with pyelftools==0.32 python "$@"
}
cargo build --release --locked --bins
cargo test --locked
run_research -m unittest discover -s research -p 'test_*.py'
shasum -a 256 -c research/holdout.sha256 research/large.sha256 \
    research/external.sha256 research/sequence.sha256 research/sequence-competitors.sha256 \
    research/carry-holdout.sha256 research/second-order.sha256
```

The manifests identify the sources and inputs frozen for particular experiments. The [historical selector](SELECTION.md#historical-sources) and [order trials](ORDER_GATE.md#reproduce) have separate restoration steps. The Chrome hashes require external binaries.

## Regenerate the README benchmarks

For the three data figures, fetch pinned wheel members, generate patches and compare every row before checking the charts. The archives are read as data. The experiment never imports or executes their contents.

```sh
run_research research/sequence_competitors.py --jobs 2 > "$WORK/comparison.csv"
diff -u research/sequence-competitors.csv "$WORK/comparison.csv"
python3 research/report_sequence_competitors.py "$WORK/comparison.csv"
run_research research/budget.py --jobs 2 > "$WORK/budget.csv"
diff -u research/budget.csv "$WORK/budget.csv"
python3 research/report_budget.py "$WORK/budget.csv"
python3 research/figures.py --output "$WORK/figures"
diff -ru docs "$WORK/figures"
```

The [tool comparison](SEQUENCE_COMPETITORS.md) retains all 24 rows, including nine exclusions. The [budget sweep](BUDGET.md) tests seven limits per pair. These runs should reproduce 15 wins against detools, 18.12% pooled savings and 108 feasible installations. The three-pass search has its own [benchmark](BUDGET.md#selecting-a-patch-in-at-most-three-passes).

## Original release comparisons

[replay.py](replay.py) replaces the per-machine batch commands. It maps each project to the [initial](wheels.txt), [write-order](order-wheels.txt), [holdout](holdout-wheels.txt) and [large](large-wheels.txt) manifests or the Blender executable pair. The published tables specify which cases to run and how to check the new measurements. The runner generates new match records, patches and reconstructions in disposable directories. Only compact results remain in the requested output directory.

For a quick end-to-end check, run two small pairs. This skips Blender and the largest wheels.

```sh
run_research research/replay.py "$WORK/small" --projects orjson shapely
```

For the full run, first follow [Blender inputs](PIPELINE.md#blender-inputs) and keep its `WORK` variable. Allow several GiB of temporary space and substantial CPU time for Qt, CatBoost and Blender. Add `--studies` or `--projects` to restrict the run. Use `--help` to list the accepted labels. The optional `--cache DIR` expects the original PyPI filenames.

```sh
run_research research/replay.py "$WORK/full" --blender "$WORK/4.3.1.bin" "$WORK/4.3.2.bin"
python3 research/report_planner.py --planner "$WORK/full/planner.txt" --orders "$WORK/full/orders.txt"
```

| Study argument | Recorded evidence | What to compare |
|---|---|---|
| `selection` | [18 schedule choices](selection.csv) | [Candidate sizes and chosen order](SELECTION.md#write-order-measurements) |
| `match-cost` and `overhead` | [Match filtering](match-cost.csv) and [source overwrites](overhead.csv) | Read counts, literal bytes and compressed sizes on all 18 pairs |
| `allocation-releases` | [Eight allocation comparisons](allocation-releases.csv) | Estimated gains and verified patch lengths. [Small exact cases](ALLOCATION.md#replay) run separately. |
| `competitors` and `segment-sweep` | [18 comparisons](competitors.csv) and [four extra sweeps](segment-sweep.csv) | New detools, BSDIFF40 and xdelta outputs under the [original rules](COMPETITORS.md#scope) |
| `orders` | [Ten pairs, three orders](orders.txt) | Exact sizes, SHA-256, target, growth, scratch and budget |
| `planner` and `slot-order` | [Planner trials](planner.txt) and [four raw streams](slot-order.csv) | Recomputed medians, patch identity and [byte equality after aligning slot release order](PIPELINE.md#isolating-slot-release-order) |

The runner checks all deterministic table fields. Timings and peak RSS vary. Measure them on an otherwise idle machine. A fresh run checks the current machine's results against recorded byte counts. It cannot recover the original machine's timing conditions. The [complete generation benchmark](PIPELINE.md) includes matching and compression, which the standalone planner timing excludes.

## Input selection

Replaying a study uses its committed manifest. To audit how that manifest was selected, query PyPI again and compare the output below. The catalog can change. Investigate a mismatch before replacing a pin. The [picker](pin_inputs.py) checks archive length and SHA-256 before inspecting members.

```sh
for study in holdout large external sequence
do
    run_research research/pin_inputs.py "$study" "$WORK/$study-wheels" > "$WORK/$study.txt"
    diff -u "research/$study-wheels.txt" "$WORK/$study.txt"
done
run_research research/pin_inputs.py carry "$WORK/carry-wheels" > "$WORK/carry.tsv"
diff -u research/carry-holdout.tsv "$WORK/carry.tsv"
```

The four Linux studies use `PROJECT-VERSION.whl` cache names from their version lists. Carry uses the original filenames. The [input tests](test_pin_inputs.py) check that the sequence and carry holdouts share no projects or wheel hashes with earlier cohorts. Later [second-order](SELECTION.md#replay-the-two-order-comparison) and [screening](ORDER_GATE.md#reproduce) studies supply their own selection scripts.

## Other evidence and required inputs

| Claim | How to reproduce it |
|---|---|
| Carry and selector savings on 20 binaries | [Replay carry](CARRY.md#unseen-projects) and [both selector runs](SELECTION.md#replay). `run_research research/report_carry.py` cross-checks the saved tables. |
| Earlier Linux comparisons | [Prepare the ten ELF fixtures](RELOCATE.md#prepare-reusable-elf-fixtures) once for [carry](CARRY.md#linux-replay), [profiles](CHROME_PROFILES.md#transfer-to-earlier-linux-updates), [byte order](INFORMATION.md#replay), [structure](STRUCTURE.md#replay), [sequence pricing](SEQUENCE.md#replay) and [transfer bounds](TRANSFER_BOUND.md#checks-and-replay). |
| Latency, generation and second-pass trade-offs | [Paced installs](DEPLOY.md), [complete pipeline](PIPELINE.md) and [order trials](ORDER_GATE.md#reproduce) include the runners and measured samples. |
| Chrome | [Saved component measurements](chrome.csv) and [directory results](carry-chrome.csv) are readable without Chrome. Rebuilding requires authorized, preserved copies of both exact macOS version trees, 159.0.8154.108 and 159.0.8154.113. Follow [components](CHROME.md#replay), [profiles](CHROME_PROFILES.md#replay), [directory planning and grouping](DIRECTORY.md), then [carry](CARRY.md#chrome-replay). |

With only [archived component patches](CHROME.md#replay-archived-component-patches), you can still repeat the 18 installation trials. The [Google Updater download](CHROME.md#what-actually-downloaded-on-this-mac) is a separate historical observation. Rechecking it requires the original local event history. New downloads cannot establish what was transferred then. Neither the proprietary binaries nor private machine logs are distributed here.
