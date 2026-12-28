# Patch size against other tools

**Filtered Intarsia saved 19.82% against the smaller of two detools in-place layouts.** It won 15 of 18 releases. Median savings were 17.48%. Removing Qt WebEngine reduces aggregate savings to 11.32%. Both Polars updates and Ruff 0.11.8 produced larger patches, by 1.63%, 1.82% and 3.35% respectively.

| Method | Total bytes | Filtered Intarsia savings | Filtered Intarsia wins |
|---|---:|---:|---:|
| detools in place, best of 4 and 8 segments | 58,964,804 | 19.82% | 15/18 |
| BSDIFF40, separate output | 49,295,175 | 4.10% | 8/18 |
| xdelta, separate output | 143,584,438 | 67.07% | 18/18 |

BSDIFF40 won more often. The median Intarsia patch was 4.42% larger relative to BSDIFF40. CatBoost alone contributed 1,978,891 of the 2,019,096 net bytes saved.

The default weighted planner used 50,057,428 bytes (15.11% below detools, 13 wins). Adaptive selection used 48,268,969 (18.14% below, 14 wins). Filtering reduced this to 47,276,079. All 72 main competitor reconstructions and 12 additional detools trials matched exactly.

## Scope

These are the same 18 changed, feasible release pairs used in the [filter study](MATCHING.md). See the [development](ORDERS.md), [first holdout](HOLDOUT.md) and [large binary](LARGE.md) studies for inputs and exclusions. All were known before this comparison. Each measurement counts the complete patch, including headers. Savings use one minus the ratio of summed patch sizes. A win requires a strictly smaller file.

**In place.** The maximum logical image length is the old length plus 1% of the target length rounded down to whole bytes. Growth consumes that allowance. Intarsia uses 4 KiB blocks. detools 0.53.1 uses SAIS, LZMA and one segment of minimum shift. For each release we give detools the smaller result from four or eight equal segments, following the original pilot. Each segment uses the largest length that fits at 4 KiB alignment, falling back to 512 bytes and then single bytes if necessary to hold both versions. The runner checks the header, applies to a disposable padded image, checks its length, truncates to the returned target size and compares every byte.

**Separate output.** bsdiff4 1.4.4 produces BSDIFF40 and reconstructs into a separate byte string. pyxdelta 0.3.0 uses its defaults and decodes into a separate file. Both keep the original readable. Each output must equal the entire target. Codec and matching choices differ across tools.

The comparison covers transfer only. It excludes patch staging, generator resources, decoder RAM and physical filesystem allocation. The Python verifier can hold entire files in memory. No timing or RAM ranking follows from these results.

## Replay

The [release replay](REPRODUCING.md#original-release-comparisons) with `--studies competitors segment-sweep` rebuilds both tables from pinned inputs, including all five tested detools layouts on the four sensitivity cases. It regenerates every patch from scratch.

Run from the repository root with trusted local inputs. The first command generates both in-place layouts and BSDIFF40. The second prints the xdelta patch length. The last joins [competitor sizes](competitors.csv) with the verified [selector](selection.csv) and [filter](match-cost.csv) results by release.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/competitors.py LABEL OLD NEW
uv run --no-project --python 3.12 --with pyxdelta==0.3.0 python research/xdelta.py OLD NEW
python3 research/report_competitors.py
```

For the ten development pairs we reused existing patches via `--cached-prefix STEM` and reapplied them. The runner looks for `STEM.4.det`, `STEM.8.det` and `STEM.patch`, generating any missing files. The xdelta measurements used fresh patches throughout.

## Sensitivity to detools settings

After seeing the initial gaps, we tried `--counts 16 32 64` on four small releases where Intarsia had a large relative lead. All twelve additional patches verified. The [extra trials](segment-sweep.csv) are a targeted diagnostic. They do not estimate the effect of tuning on the remaining releases.

| Release | Best of 4, 8 | Best of all five | Winning segment count | Filtered Intarsia |
|---|---:|---:|---:|---:|
| orjson | 30,042 | 12,303 | 16 | 8,355 |
| Shapely | 39,840 | 8,260 | 64 | 3,945 |
| NumPy | 287,805 | 97,557 | 64 | 80,860 |
| lxml | 416,701 | 308,983 | 16 | 179,187 |

The winner stayed the same on these four releases, but the margin depends heavily on the segment count. The main comparison cannot establish an advantage over optimally tuned detools.
