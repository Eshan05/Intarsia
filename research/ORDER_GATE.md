# When is a second write order worth compressing?

**Fast LZMA is now the default.** On 78 fresh updates it saved 61.282 seconds of generation time at a cost of 322 extra patch bytes compared with always trying both orders.

[`--fast`](SELECTION.md#replay) compares three encodings of the first write order. `--full` also tries chained carry on the [next distinct order](SELECTION.md#automatic-encoding-selection). A shortcut had to **keep at least 90% of the additional bytes saved and avoid at least 50% of the extra generation time** to replace `--full`.

## Fast LZMA

The [rule](lzma-order-protocol.md) runs a cheap version of the final compressor on both chained instruction streams. It counts the output bytes and discards them. When the second trial is no larger than the first, the selector runs the full compressor on the second order. Only finished patches compete for the final choice.

| [78 eligible updates](lzma-order.csv) | Patch bytes | Saved over fast | [Generation](lzma-order-timing.csv) | Extra over fast |
|---|---:|---:|---:|---:|
| Fast | 15,493,957 | 0 | 288.425 s | 0 |
| Full | 15,469,227 | 24,730 | 386.624 s | 98.199 s |
| **Default** | **15,469,549** | **24,408** | **325.342 s** | **36.917 s** |

**The default kept 98.70% of the savings and avoided 62.41% of the extra time.** Total generation time fell 15.85% against full. Fast still finished first. Choosing the default over fast took 12.80% longer for 0.158% fewer bytes.

The selector skipped 62 second passes. Six skips missed savings, the largest 158 bytes on Linux yara-python. Of the 16 passes it kept, 11 reduced transfer. The three largest gains came from macOS Qiskit Aer (11,528 bytes), Linux DearPyGui (8,883) and macOS nh3 (2,944).

Both trials cost time even when the choice is correct. Skipping the two Qiskit passes saved 12.37 seconds with identical patches. Keeping the second order for Linux DearPyGui cost 0.83 seconds over full. Across all 16 retained passes, the default spent 1.81 seconds more than full.

All three rounds passed, avoiding 63.00%, 64.41% and 62.33% of the extra time. Removing the biggest saving left 97.56% of the remaining savings and avoided 64.29% of the extra time. Removing the slowest full run, macOS pyvips-binary, left 98.70% and 62.47%. All 48 checks that omitted one whole project passed.

Of 126 [pinned pairs](lzma-order.tsv) from 63 projects, 28 exceeded the allowance through growth alone, 14 were unchanged and six lacked compatible libraries. The remaining 78 updates covered 48 projects. **All 702 patches reconstructed exactly within the 1% allowance.** Scratch changed once. Linux google-re2 used 12,288 of 15,416 available bytes under fast and the default. Full used zero scratch and sent one fewer byte.

Peak Python worker RSS reached 441.0 MiB for fast, 441.2 MiB for full and 449.2 MiB for the default. The largest child reached 71.9 MiB across the runs.

## Scoring the raw plan

The [first rule](order-gate-protocol.md) used the Rust planner’s level-1 zlib scores. It tried the second order when the scores were within 1% or when the block sequences were exact reversals. It could skip the second plan before writing it to disk.

| [55 eligible updates](order-gate.csv) | Patch bytes | Saved over fast | [Generation](order-gate-timing.csv) | Extra over fast |
|---|---:|---:|---:|---:|
| Fast | 6,173,290 | 0 | 147.768 s | 0 |
| Full | 6,122,703 | 50,587 | 200.827 s | 53.058 s |
| Screened | 6,132,574 | 40,716 | 178.342 s | 30.574 s |

**The rule failed both tests.** It retained 80.49% of the savings and avoided 42.38% of the extra time. Total generation time fell by 11.20% against full.

Only two of the 17 skips lost bytes. On Linux fastavro, zlib rated the second plan 1.55% larger. Its finished patch was 5.06% smaller, a 9,033-byte saving. Linux LMDB accounted for the remaining 838 bytes. Of the 38 second passes the rule kept, 25 saved nothing.

The reversal check caught 38,237 bytes on Linux cftime. Without that update the rule would have kept just 20.07% of the available savings. Excluding the longest full run, Linux obstore, cut the estimated time avoided to 27.86%. Individual rounds avoided 38.02%, 49.34% and 32.62% of the extra time.

Of 100 [pinned pairs](order-gate.tsv), 18 exceeded the storage allowance through growth alone, 12 had identical binaries and 15 lacked compatible inputs. All **495 patches** from the remaining 35 projects reconstructed the exact target. Peak scratch matched across modes for each update.

## Scoring the final instructions

The [second rule](priced-order-protocol.md) postpones the decision until sequence pricing has chosen the matches and chained carry has rewritten their residuals. It scores the two streams that would actually enter LZMA. It compresses the second one if its zlib size is at most 100.5% of the first. Even a skip pays for both scores and the second stream.

| [62 eligible updates](priced-order.csv) | Patch bytes | Saved over fast | [Generation](priced-order-timing.csv) | Extra over fast |
|---|---:|---:|---:|---:|
| Fast | 17,613,458 | 0 | 397.372 s | 0 |
| Full | 17,555,613 | 57,845 | 523.051 s | 125.679 s |
| Screened | 17,582,635 | 30,823 | 456.168 s | 58.797 s |

**The rule passed the time test and failed the transfer test.** It avoided 53.22% of the extra time, reducing total generation time by 12.79%. It kept 16 of 18 winning passes, yet only 53.29% of the available bytes.

Linux Unicorn explains most of the gap. Its second stream looked 1.61% larger to zlib, but LZMA reduced the patch from 1,414,301 to 1,387,438 bytes. The rule missed those 26,863 bytes and another 159 bytes on macOS Fiona. The other 29 skips left the patch size unchanged.

Without Unicorn, retention rose to 99.49% and the time avoided fell to 49.86%. Excluding the longest full run, Linux mypy, raised the time avoided to 58.42%. The three individual rounds avoided 57.26%, 54.62% and 58.70% of the extra time.

Of 110 [pinned pairs](priced-order.tsv), 24 exceeded the storage allowance, 11 had identical binaries and 13 lacked compatible inputs. All **558 patches** from the remaining 42 projects passed byte and storage checks. Each update used the same peak scratch across modes.

## Comparing the scores on the same updates

The [audit](report_order_gate.py) rebuilt the plans and instructions for every eligible update, including skips. It used the measured full patch size when a rule admitted the second pass and the fast size otherwise. This retrospective comparison covers bytes only.

| Updates | Available savings | Raw zlib | Priced zlib | Either zlib rule | Fast LZMA |
|---|---:|---:|---:|---:|---:|
| Earlier carry study, 20 | 24,852 B | 97.09% | 97.09% | 97.09% | 96.01% |
| Earlier two-order study, 21 | 5,996 B | 100% | 90.08% | 100% | 87.56% |
| Raw zlib trial, 55 | 50,587 B | 80.49% | 100% | 100% | 99.02% |
| Priced zlib trial, 62 | 57,845 B | 53.56% | 53.29% | 53.56% | 99.27% |
| **Fast LZMA trial, 78** | **24,730 B** | **15.50%** | **15.75%** | **17.46%** | **98.70%** |

Both zlib rules would have skipped the two largest wins on the 78 fresh updates, macOS Qiskit Aer and Linux DearPyGui. Together those two patches account for 20,411 of the 24,730 available bytes. Fast LZMA kept both while trying only 16 second passes, compared with 48 for raw zlib and 30 for priced zlib.

The [original 21 updates](SELECTION.md#fresh-release-test) show why the threshold cannot be promised on every workload. Fast LZMA would have kept 5,250 of 5,996 bytes, missing 745 bytes on macOS APSW and one on macOS Bottleneck.

Scoring later recovered fastavro and LMDB. The raw rule caught Fiona. **Both zlib rules skipped Unicorn**, so combining their recommendations kept only 75.23% across the two zlib trials. Fast LZMA caught Unicorn and retained 107,512 of 108,432 bytes (99.15%) across those 117 development cases. Only the subsequent 78 updates counted toward the fast LZMA decision.

With perfect foresight, a publisher could have tried both orders only on the winners. Summing the measured full times on those updates and fast times elsewhere would avoid 71.15% of the extra time in the raw trial, 77.24% in the priced trial and 84.72% in the fast LZMA trial. This assumes free knowledge of the final compressed lengths.

## How we measured

The two zlib rules used [20](second-order-known.csv) and [21](second-order.csv) previously measured updates for development. Replaying known outcomes, the raw rule kept 30,125 of 30,848 available bytes. Scoring the final instructions kept 29,530. The fast LZMA trial also used the 117 zlib test cases for development. Each timed test used new projects. Compare each rule with its own fast and full runs.

For each eligible update we ran three rounds, rotating the starting mode so every mode occupied each position once. Each patch ran in a fresh worker on one Apple M5 with macOS 26.6, Rust 1.100.1 and Python 3.12.16. Python used zlib 1.2.12 and liblzma 5.4.3. Linux and macOS describe the input binaries. The generator ran on the same Mac throughout.

Time starts with matching and ends after verification and patch emission. It excludes downloads, builds, worker startup and the separate replay of each saved patch. For each mode we summed the median time for each update. We used one patch length per update because repeated outputs had to be byte-identical.

$$
\text{Savings retained}=\frac{B_{\mathrm{fast}}-B_{\mathrm{screened}}}{B_{\mathrm{fast}}-B_{\mathrm{full}}}
\qquad
\text{Extra time avoided}=\frac{T_{\mathrm{full}}-T_{\mathrm{screened}}}{T_{\mathrm{full}}-T_{\mathrm{fast}}}
$$

Here $B$ counts every compressed patch byte and $T$ measures publisher time. Both denominators must be positive. We check the cutoffs before rounding. Network and receiver latency need separate measurements.

The decision uses all eligible updates. The report also shows each round separately and repeats the calculation without the largest saving and without the slowest full run. A further sensitivity check omits one project at a time, keeping related macOS and Linux releases together.

The screened patch had to match full byte for byte on an admission and fast on a skip. Every replay used a disposable copy and checked that positive growth plus peak scratch stayed within $\lfloor n/100\rfloor$ bytes for a target of length $n$. The timing files record peak RSS for the Python worker and its largest child separately. Their peaks can occur at different times.

## Reproduce

Run the [offline report](report_order_gate.py) from the repository root with Python 3.12 or newer. This validates the release list, storage charges, recorded choices, timing order and thresholds from the saved tables.

```sh
python3 research/report_order_gate.py
python3 research/report_order_gate.py --priced
python3 research/report_order_gate.py --lzma
```

The [runner](order_gate.py) restores the [raw](order-gate.patch), [priced](priced-order.patch) or [fast LZMA](lzma-order.patch) experiment in a temporary copy. Each run checks 32 source and input checksums before timing. These local checksums identify the measured versions without establishing an independent timestamp. Use Git, Rust, uv, liblzma, zlib and `shasum`.

```sh
WORK=$(mktemp -d)
trial_python() {
    uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python "$@"
}
trial_python research/order_gate.py --timing "$WORK/raw-time.csv" > "$WORK/raw.csv"
diff -u research/order-gate.csv "$WORK/raw.csv"
trial_python research/report_order_gate.py --results "$WORK/raw.csv" --timing "$WORK/raw-time.csv"
trial_python research/order_gate.py --priced --timing "$WORK/priced-time.csv" > "$WORK/priced.csv"
diff -u research/priced-order.csv "$WORK/priced.csv"
trial_python research/report_order_gate.py --priced --results "$WORK/priced.csv" --timing "$WORK/priced-time.csv"
trial_python research/order_gate.py --lzma --timing "$WORK/lzma-time.csv" > "$WORK/lzma.csv"
diff -u research/lzma-order.csv "$WORK/lzma.csv"
trial_python research/report_order_gate.py --lzma --results "$WORK/lzma.csv" --timing "$WORK/lzma-time.csv"
```

Patch bytes and schedules should match with the pinned toolchain. Timings and RSS vary. The runner reads hash-checked wheel members as data. It never installs the packages. Supply `--cache DIR` to reuse wheel archives with their original filenames.

The current CLI reproduced all 78 decisions in a separate replay. Run `trial_python research/report_order_gate.py --lzma --check-default` to repeat it. This generates a patch for each eligible input, compares its bytes with the expected `--fast` or `--full` output and replays it on a disposable copy. This check runs outside the timed experiment.

To independently check all three scores, run `trial_python research/report_order_gate.py --audit`, then run it again with `--priced` and again with `--lzma`. Each command uses the ordinary planner on the first 41 development updates and the selected test set. An optional cache must contain the wheels for all three manifests used by that command.

To audit release selection, run `trial_python research/order_gate.py --pin "$WORK/wheels"` with the same three flag choices. Compare standard output with the [raw](order-gate.tsv), [priced](priced-order.tsv) and [fast LZMA](lzma-order.tsv) manifests respectively. The [selection code](second_order_inputs.py) queries PyPI and enforces the original release cutoff. Releases can later be withdrawn, so replay uses the pinned manifests directly.
