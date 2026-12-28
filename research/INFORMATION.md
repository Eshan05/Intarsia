# How much do changed-byte frequencies tell us?

**Six of ten real patches are smaller than the random-permutation threshold.** Byte counts alone do not justify a stronger deterministic bound on these releases. The verified real patches totaled 4,443,984 bytes. The three shuffled totals were 9,669,921, 9,690,104 and 9,683,824 bytes, a median increase of 117.91%. All 30 controls and ten original patches reconstructed exactly. Twenty-seven controls grew and three tied, all on cffi.

| Release | Original | Uniform-model threshold | Median shuffled patch |
|---|---:|---:|---:|
| uvloop | 3,494,734 | 6,503,897 | 8,167,521 |
| multidict | 42,726 | 69,004 | 119,038 |
| msgspec | 45,793 | 43,733 | 64,571 |
| cffi | 333 | 2 | 333 |

The threshold is a property of an assumed distribution. The cffi value even falls below the unconditional format floor of 173 bytes. The shuffles test the effect of byte ordering on a fixed encoder, not how well a fresh matcher could encode each altered target.

## Controlled permutation

Start with the [ten filtered V3 patches](EXTERNAL.md). Freeze the original file, write order, source addresses, scratch saves, group boundaries, instruction bytes and all zero positions. Pool the nonzero residuals across groups and permute them. Independently permute the nonzero literals. These are payload changes relative to the selected source reads. They need not coincide with differences at equal offsets between the two releases.

For a fixed plan, each payload position maps to one distinct output position. Its value is either copied directly or added modulo 256 to a fixed old byte. Every such map is bijective. Changing one payload byte cannot affect a later original read because the V3 verifier forbids reads from overwritten blocks except through saved original copies. Consequently distinct payload permutations give distinct target files under the same installation allowance.

The [runner](information.py) constructs each expected target by adding the payload differences to the original target at the corresponding offsets. It checks both histograms, recompresses the altered stream with the original LZMA settings and verifies reconstruction through the Rust installer. The seeded shuffles are deterministic controls. The counting argument below concerns an ideal uniform draw. The original release may have much more structure than a draw from that model.

## A probabilistic lower bound

For each stream $s$ (residual or literal), let $n_{sb}$ count nonzero byte value $b$ and let $N_s$ be their sum. The support contains

$$
M=\prod_s \frac{N_s!}{\prod_{b=1}^{255}n_{sb}!}
$$

different targets. The runner computes a conservative integer $H\le\log_2 M$ by expressing each multinomial as a product of binomial coefficients and summing the floor of each base-two logarithm using integer bit lengths. This avoids rounding up. Let

$$
L=\max(0,\lfloor (H-32)/8\rfloor).
$$

With the old file and installer fixed, every valid patch decodes to one target. There are at most $(256^L-1)/255$ byte strings shorter than $L$, including the empty string. Under a uniform draw from the support, the probability that **any** patch shorter than $L$ exists is therefore below $2^{-32}$, even if the encoder can change the matches and schedule. For $L=0$ the event is empty.

This probability is conditional on the source model. The threshold cannot replace the [deterministic V3 floor](TRANSFER_BOUND.md) on an individual release. A histogram constrains counts while allowing predictable order, repetitions, address patterns and other structure. The permutation experiment disrupts those relationships together and cannot isolate which one matters most.

## Replay

Use the repository root and Python 3.12. The recorded run reused the previously verified [relocation fixtures](RELOCATE.md) via the optional `--fixtures DIR` argument. The standard command regenerates the filtered streams from the pinned releases. Append `--cache DIR` for local wheel archives.

```sh
cargo build --release --locked --bins
uv run --no-project --python 3.12 --with detools==0.53.1 python research/test_information.py
uv run --no-project --python 3.12 --with detools==0.53.1 python research/information.py > replay.csv
diff -u research/information.csv replay.csv
python3 research/report_information.py
```

The last command checks the saved baseline lengths and summarizes the [recorded rows](information.csv). Residual and literal columns count nonzero bytes. Seed columns are complete patch lengths. The floor column records the conditional threshold $L$. Tests cover exact small support enumeration, the counting inequality, modular wraparound, zero positions and traversal across group boundaries.
