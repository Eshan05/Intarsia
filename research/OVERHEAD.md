# What does overwriting the source cost?

The [selector trial](SELECTION.md) chose an order for each of 18 release pairs. This diagnostic fixes those orders and the original match records. It compares two compressed streams per release.

- **In place.** Use the Rust planner with the recorded order and original one-percent installation budget. If a write has destroyed a source range and no saved copy remains, the encoder sends target bytes literally.
- **Immutable source.** Keep the original file available and write a separate target. Reuse every initial match, remove scratch saves and use original source offsets. Keep the same destination order, 4 KiB boundaries, 64-block grouping, V3 instruction encoding and LZMA-alone settings.

The immutable stream is a diagnostic for a different installer with extra disk space. Its size is neither a lower bound nor a direct measurement of how much a better matcher would save. The difference includes scratch references, forced literals and changes to compression caused by the altered stream.

## Results

All 36 reconstructions matched their targets. Each in-place patch length matched the selector study. Positive differences mean that requiring in-place writes increased transfer.

| Set | In-place bytes | Immutable bytes | Difference |
|---|---:|---:|---:|
| Development (10) | 31,060,733 | 28,700,794 | +8.22% |
| First holdout (6) | 3,370,152 | 3,371,171 | −0.03% |
| Large (2) | 13,838,084 | 13,943,184 | −0.75% |
| Total (18) | 48,268,969 | 46,015,149 | +4.90% |

The two Ruff pairs, two Polars pairs and uv account for 2,347,666 extra bytes. The other 13 pairs together saved 93,846 bytes in place. The immutable run retained 95.33% of the in-place transfer volume overall. That fraction includes the cost of match choices, instructions and compression. This experiment cannot isolate a matcher-only cost.

Of 1,763,885 matched ranges, 306,505 became literals during in-place replay. That moved 21,989,398 uncompressed bytes from residuals to literals. Another 22,943,080 bytes could still use preserved source data. CatBoost sent 3,103,515 more raw literal bytes, yet its final patch shrank by 52,874 bytes.

| In-place component | Before compression | Compressed independently |
|---|---:|---:|
| Residuals | 1,023,410,518 | 26,385,072 |
| Literals | 44,375,964 | 16,094,175 |
| Instructions | 8,213,911 | 4,691,092 |

The independent streams sum to 47,170,339 bytes. Adding 27,207 bytes of original framing and three hypothetical 64-bit lengths per patch yields 47,197,978 bytes. That would save 2.22% overall and 1.45% across the eight later pairs. This is an accounting estimate. The three streams were compressed for measurement only. A real installer must also access them in write order without exceeding the storage budget.

## Accounting

The [measurements](overhead.csv) record complete patch sizes in bytes. Each matched range ends at a match or block boundary. A lost range was encoded as a literal after overwrite. Lost bytes count target positions, so repeated source reads can contribute more than once. Scratch reads count residual bytes reconstructed using a saved source.

Each row also includes raw framing, control, residual and literal sizes. Control contains destination and source deltas, slot indexes, counts and lengths. Framing contains the header and group sizes. Residuals are byte differences modulo 256.

Columns ending in `_lzma` measure three separate LZMA streams per configuration. They show which payload compresses to the most bytes in isolation. Their sum need not equal the complete patch because they have separate dictionaries, omit group framing and lose interactions between payloads. Only the full streams determine transfer cost.

## Replay

To regenerate [all 18 measurements](overhead.csv), use the [release replay](REPRODUCING.md#original-release-comparisons) with `--studies overhead`.

Use the project labels from [selection.csv](selection.csv) and the corresponding trusted inputs from the [development](ORDERS.md), [first holdout](HOLDOUT.md) or [large](LARGE.md) studies. The experiment reused the exact matching records via `--records PATH`. Without that option the runner regenerates them.

```sh
cargo build --locked --release
uv run --no-project --python 3.12 --with detools==0.53.1 python research/test_overhead.py
uv run --no-project --python 3.12 --with detools==0.53.1 python research/overhead.py LABEL OLD NEW
python3 research/report_overhead.py
```

The Python decoder reads the immutable patch into a new disposable file and compares it byte for byte with the expected target. The Rust verifier checks the corresponding in-place patch. The runner rejects a different in-place patch length from the recorded trial. The final command summarizes the saved rows and checks both the increase in literal bytes and the corresponding decrease in residual bytes.
