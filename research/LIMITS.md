# How close is V3 to its minimum?

**All ten patches shrank, saving 9,385 bytes (0.211%).** The Rust optimizer evaluated 234 complete streams. All ten baselines and all ten selected patches reconstructed exactly with unchanged scratch usage. The default encoder remains unchanged.

| Cases | Filtered bytes | Best found | Lower bound in this family | Unresolved gap |
|---|---:|---:|---:|---:|
| Nine exhaustive searches | 949,250 | 946,666 | 946,666 | 0 |
| uvloop | 3,494,734 | 3,487,933 | 22,955 | 3,464,978 |

uvloop has 61 differing groups. Its prefix bound is too weak to establish proximity to the minimum. Two of the nine exact cases had identical group encodings, leaving only the three compressor settings to compare.

**Changing the LZMA settings alone saved 9,361 bytes.** Nine winning masks kept every filtered group. For the only exception, multidict, recompressing the fully filtered stream under profiles 0, 1 and 2 gave 42,726, 42,508 and 42,341 bytes. All three verified. Switching the first differing group back to its original encoding saved another 24 bytes. To repeat the control, pass the same filtered raw file as both inputs to the optimizer. This limits the search to the three profiles.

The extra group search has little value on these releases. The inexpensive alternative in candidate count is three complete encodes of the filtered stream. Measure its generation cost before enabling it by default.

## What the bound covers

Fix the old and target binaries, the adaptive write schedule, the scratch saves and the existing match records. For each 64-block group, allow either its original encoding or the output of the existing match filter. These alternatives share destination order, slot writes and block boundaries. Every retained read therefore sees the same bytes. The source cursor resets each block and the destination delta crosses group boundaries unchanged.

The encoder uses one LZMA-alone stream at preset 6 with one of three (literal context bits, position bits) settings for the entire patch. Profile 0 uses (3, 2), profile 1 uses (3, 0) and profile 2 uses (0, 0). The decoder reads the properties from the existing stream header. Every candidate includes that header and end marker. The baseline is a candidate under profile 0.

If the two encodings differ in $k$ groups, this family has $3 \cdot 2^k$ choices. Up to six differing groups the Rust search finishes every stream and takes the minimum. That minimum is exact **within this family**. A better match, write schedule, scratch decision, per-read combination or codec could beat it. The lower bound does not apply to such alternatives.

Above six differing groups the search covers all four possible prefixes of two differing groups for every profile. The upper bound is the shortest complete patch obtained by repeating those two choices through the remaining differing groups. The lower bound is the minimum number of bytes the compressor already wrote to its output vector at the end of the second differing group, without flushing. Every candidate follows one of these prefixes with identical encoder calls. Later input cannot retract bytes already written. Buffered bytes are omitted, making this bound conservative.

The [measurements](limits.csv) record the differing groups, complete encodes, lower and upper bounds in bytes, filtered baseline, winning profile and decision mask. Read mask bits from least significant first, with 1 choosing the filtered group. The gap is upper minus lower. A large gap means the search leaves considerable uncertainty.

## Replay

Use the pinned inputs from the [external comparison](EXTERNAL.md). These are now regression data. The runner regenerates and verifies the baseline, checks its recorded length, then verifies the selected patch with the unchanged Rust installer and checks scratch usage. Only the baseline and selected patch are applied per pair. Search time and generator RAM are outside the installation allowance.

```sh
cargo build --release --locked
cargo test --locked
uv run --no-project --python 3.12 --with detools==0.53.1 python research/test_limits.py
uv run --no-project --python 3.12 --with detools==0.53.1 python research/limits.py --jobs 3 > replay.csv
diff -u research/limits.csv replay.csv
python3 research/report_limits.py
```

The recorded run used the optional `--cache DIR` wheel cache. For trusted raw streams with identical schedule and scratch assignments, run `target/release/optimize ORIGINAL_RAW FILTERED_RAW OUTPUT` and `target/release/intarsia verify OLD OUTPUT EXPECTED`. The optimizer checks group framing and header equality. It relies on the paired producer for schedule compatibility.

Rust tests check malformed framing and compare a bounded search with an exhaustive answer. The Python test independently assembles 129 blocks, enumerates all 24 complete encodings with Python's LZMA interface, compares the minimum and verifies reconstruction.
