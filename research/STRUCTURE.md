# How much does local byte order matter?

Keeping 64-byte chunks intact reduced the cost of shuffling from 9.606% to 0.630% of original transfer. Whole x86-64 instructions also compressed better than equally sized chunks shifted by one byte in all 21 paired trials. The original sequence still won overall. These experiments change the target to measure structure. They establish neither savings on the original updates nor a tighter [minimum transfer bound](TRANSFER_BOUND.md).

## Results

Seven [external releases](EXTERNAL.md) contributed 3,553 runs covering 1,041,625 literal bytes. Greenlet, MarkupSafe and cffi had no qualifying runs. The Rust installer reconstructed all ten originals and all 126 altered targets exactly. The synthetic binaries were never executed.

| Unit shuffled | Whole patches, bytes | Increase | Order 1, bits/byte | Repeated 8-byte windows | Repeated 32-byte windows |
|---|---:|---:|---:|---:|---:|
| Original order | 4,426,449 | — | 4.722 | 20.71% | 2.01% |
| 1 byte | 4,851,635 | 9.606% | 6.504 | 0.00% | 0.00% |
| 4 bytes | 4,684,529 | 5.830% | 5.446 | 0.65% | 0.00% |
| 16 bytes | 4,523,613 | 2.195% | 4.917 | 11.81% | 0.02% |
| 64 bytes | 4,454,318 | 0.630% | 4.760 | 18.85% | 1.12% |
| Instruction | 4,602,602 | 3.980% | 4.855 | 5.15% | 0.00% |
| Shifted instruction boundaries | 4,651,253 | 5.079% | 5.224 | 3.49% | 0.00% |

Each column reports the median of three pooled results over the same seven releases. Patch sizes include unchanged regions. Predictive costs and windows cover only the shuffled ranges. Differences between shifted and aligned totals were 49,685, 48,381 and 48,651 bytes for seeds 17, 29 and 43. Excluding uvloop, the median difference was 24,609 bytes. Seeds reuse the same releases and provide no independent evidence about new architectures.

## Controls

The [runner](structure.py) decodes the new ELF file's .text section linearly with iced-x86. Within each filtered V3 literal it takes contiguous runs of complete valid instructions spanning at least 128 bytes. Embedded data can decode as instructions. A shifted cut can still land on a real boundary.

Every mode permutes the same ranges separately, preserving each range's histogram. Fixed widths include the short final chunk. The shifted control rotates each range left one byte, splits at the original lengths, applies the same permutation as the aligned trial and rotates back. The patch plan, residuals, source reads, scratch allowance and LZMA settings stay fixed. The [earlier shuffle](INFORMATION.md) pooled nonzero bytes across groups and held zeros fixed. Here zeros move inside runs, so the two percentage increases answer different questions.

The [statistics helper](../src/bin/structure.rs) charges a byte with prior count c in a context seen N times a cost of log2((N + 128)/(c + 0.5)) bits. The first k bytes of each run cost eight bits each for order k. Counts persist across runs within a project and trial. Order zero stayed at 6.312 bits/byte throughout. Order two cost 5.040 on the original, worse than order one. Extra context can leave too few observations to learn from. These costs measure prediction with a particular model. They cannot certify a global minimum. A repeated window has an exact earlier occurrence in the same project, allowing overlaps but never crossing a run boundary.

## Replay

Run from the repository root. The recorded run reused previously verified [fixtures](RELOCATE.md) with the optional `--fixtures DIR`. By default the runner rebuilds from pinned wheels. Use `--cache DIR` for local archives.

```sh
cargo build --release --locked --bins
cargo test --locked --bin structure
uv run --no-project --python 3.12 --with detools==0.53.1 --with iced-x86==1.21.0 --with pyelftools==0.32 python research/test_structure.py
uv run --no-project --python 3.12 --with detools==0.53.1 --with iced-x86==1.21.0 --with pyelftools==0.32 python research/structure.py > replay.csv
diff -u research/structure.csv replay.csv
python3 research/report_structure.py
```

The [report](report_structure.py) checks the [saved rows](structure.csv) against the external baseline and prints the paired gaps and pooled metrics with and without uvloop.
