# Can relocated code replace more literal bytes?

**The additional search did not earn its cost.** On the ten [known Linux updates](EXTERNAL.md), choosing the smallest complete patch per release saved 1,819 bytes. Watchfiles alone contributed 1,448. All 30 patches reconstructed exactly. The default matcher remains unchanged.

| Search | Total patch bytes | Change vs filtered V3 | Smaller / equal / larger |
|---|---:|---:|---:|
| Filtered adaptive V3 | 4,443,984 | — | — |
| Exact anchors | 4,453,106 | +9,122 | 5 / 3 / 2 |
| Masked anchors | 4,446,177 | +2,193 | 5 / 2 / 3 |
| Smallest of three per release | 4,442,165 | −1,819 | 6 / 4 / 0 |

Allowing masked candidates on top of the baseline and exact choices adds just 367 bytes of savings. The smallest-of-three row is a retrospective comparison requiring all three encodes. This study starts from filtered adaptive V3, independently of the [schedule experiment](RATE_ORDER.md).

## Method

The [runner](relocate.py) freezes the filtered V3 write order, existing reads, scratch saves, slot assignments and final LZMA settings. It searches only literal ranges of at least 16 bytes in the new ELF .text section. There were 1,833,225 eligible bytes. Neither cffi nor greenlet had eligible literals.

The [Rust matcher](../src/bin/relocate.rs) indexes 16-byte anchors every four bytes in the old .text section. It skips all-zero anchors and retains the first occurrence, beginning of the last sampled run and last occurrence. It scans every target position until a match, extends within the source block and target literal, and advances past the chosen range. A source remains usable through its overwrite step or through the step that reuses its scratch slot. Reads precede saves.

The exact run compares unmodified bytes. The masked run uses a linear x86-64 instruction decode to zero four-byte relative displacements for direct calls, jumps, conditional branches and instruction-pointer-relative memory references in the search copies. Both versions compute actual V3 residuals from the original bytes. Linear decoding can misinterpret embedded data. A moved offset alone does not establish function identity.

A fragment must cover its estimated residual and instruction cost. A second check accepts a rewritten group only if level-one zlib compresses it smaller. Final sizes use continuous LZMA. For example, masked matching on lupa replaced 39,172 literal bytes but increased the patch by 3,555 bytes. Compact references can disrupt compression of nearby bytes, and group scores do not guarantee smaller complete streams.

## Replay

Run from the project root. The recorded trial used the optional wheel cache from the external comparison and reused the regenerated filtered streams across the two searches. The runner regenerates those streams, verifies them and checks their recorded sizes. Compare byte counts across runs. Timings are single samples and exclude baseline generation, shared setup and verification.

```sh
cargo build --release --locked --bins
cargo test --locked --bin relocate
uv run --no-project --python 3.12 --with detools==0.53.1 --with iced-x86==1.21.0 --with pyelftools==0.32 python research/test_relocate.py
uv run --no-project --python 3.12 --with detools==0.53.1 --with iced-x86==1.21.0 --with pyelftools==0.32 python research/relocate.py > replay.csv
python3 research/report_relocate.py
```

The last command checks [saved measurements](relocate.csv). Columns ending in _bytes count accepted source bytes, _changed counts the entire length of accepted spans with a nonzero residual, and _moved counts accepted bytes at different file offsets. The last two categories can overlap.

### Prepare reusable ELF fixtures

The [carry](CARRY.md#linux-replay), [profile](CHROME_PROFILES.md#transfer-to-earlier-linux-updates), [byte order](INFORMATION.md#replay), [structure](STRUCTURE.md#replay), [sequence](SEQUENCE.md) and [transfer bound](TRANSFER_BOUND.md#checks-and-replay) experiments can reuse the same ten pairs. Choose a new directory under an existing parent.

```sh
WORK=$(mktemp -d)
FIXTURES="$WORK/fixtures"
cargo build --release --locked --bins
uv run --no-project --python 3.12 --with detools==0.53.1 --with iced-x86==1.21.0 --with pyelftools==0.32 python research/relocate.py --prepare "$FIXTURES"
```

This stops before the relocation search. It checks the [wheel hashes](external-wheels.txt), exports matches, generates the adaptive plan and verifies each filtered patch against its target and [recorded size](external.csv). The destination appears only after all ten pass. Pass `--fixtures "$FIXTURES"` to the downstream runners. To reuse downloaded wheels, add `--cache DIR` with the [external survey](REPRODUCING.md#input-selection) filenames.
