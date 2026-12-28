# A lower bound on complete V3 transfer

For a 16 MiB zero-filled file with one byte changed, the existing V3 installer needs **at least 2,358 compressed bytes**. A verified patch took **2,500 bytes**, leaving at most 142 bytes to save. This floor applies across write orders, matches, scratch assignments and encoder settings within V3 with one standard LZMA-alone stream.

The floor is weak on typical release data. Across ten known updates the schedule-independent format floor totals 3,341 bytes. Fixing the original matching fragments raises that to 18,821 bytes, only 0.424% of the 4,443,984 verified bytes. The remaining interval measures uncertainty. It gives no evidence that such savings are attainable.

| Input | V3 floor | Fixed-fragment floor | Verified patch |
|---|---:|---:|---:|
| cffi | 173 | 173 | 333 |
| uvloop | 2,243 | 14,350 | 3,494,734 |
| One byte changed in 64 KiB | 27 | 27 | 121 |
| One byte changed in 1 MiB | 164 | 164 | 278 |
| One byte changed in 16 MiB | 2,358 | 2,358 | 2,500 |

## 1. Required decoder output

For a target of $n$ bytes and $b=\lceil n/4096\rceil$ blocks, [V3](../src/main.rs) consumes one literal or residual byte per output byte. Even a perfect copy needs that many zero residuals. Add a 12-byte header, at least four control bytes per block (destination delta, slot, part count and first length) and three lengths per group. The decompressed length is at least

$$
R=n+12+4b+3\lceil b/64\rceil.
$$

## 2. Required LZMA decisions

Count binary range-decoder decisions, including direct bits. The [LZMA decoder](https://github.com/tukaani-project/xz/blob/master/src/liblzma/lzma/lzma_decoder.c) and [length constants](https://github.com/tukaani-project/xz/blob/master/src/liblzma/lzma/lzma_common.h) imply the following minima. A one-byte short repeat needs four decisions. Longer repeats need at least four before length coding. The length tree adds four, five or ten. Literals and fresh distances cannot lower these minima.

| Token output length $l$ | Minimum decisions $d$ |
|---|---:|
| 1 | 4 |
| 2–9 | 8 |
| 10–17 | 9 |
| 18–273 | 14 |

Thus $273d\ge14l$. Summing gives $D\ge\lceil14R/273\rceil$ for the total decisions.

## 3. Optional strengthening for fixed fragments

Assume each original match record emits either its entire residual or its entire literal range contiguously. Original literals stay literal. Reordering, scratch redirection and merging adjacent literals preserve this property. Splitting, rematching or transforming fragments can invalidate it.

For every internal window of $k$ bytes in a record, at least one of its literal and residual strings must occur in the decoder output. First collect distinct forced strings, then greedily select pairs disjoint from every previously used string. Each selected set requires a different string. Call this count $U_k$. This packing may underestimate the number present.

The first occurrence of a string of length $k>1$ cannot lie wholly inside a copy token. Its source would give an earlier occurrence, even with overlapping copies. Nor can it fit in a single literal token. A token of length $l$ can therefore end at most $\min(l,k-1)$ first occurrences, counting by the final byte of each window.

For $k=3,4$ the table above satisfies

$$
44(k-1)d\ge(k-1)l+343\min(l,k-1).
$$

Summing gives $D\ge\lceil((k-1)R+343U_k)/(44(k-1))\rceil$. Take the maximum of all applicable decision bounds. Never sum overlapping bounds.

## 4. From decisions to compressed bytes

The [range decoder](https://github.com/tukaani-project/xz/blob/master/src/liblzma/rangecoder/range_decoder.h) starts at a range below $2^{32}$. Its [probability model](https://github.com/tukaani-project/xz/blob/master/src/liblzma/rangecoder/range_common.h) starts at 1,024. Integer updates preserve the interval [31, 2017]. Before each decision the normalized range $r$ is at least $2^{24}$. Indeed, each branch retains at least $31\lfloor r/2048\rfloor$, enough for a single eight-bit normalization to restore that invariant.

Write $q=\lfloor r/2048\rfloor\ge8192$. Either outcome discards at least $31q$ units. Since $r<2048(q+1)$, the retained fraction is at most

$$
f=1-\frac{31\cdot8192}{2048\cdot8193},\qquad 2f^{46}<1.
$$

Direct bits shrink the range at least as fast. With $N$ normalization bytes consumed before decision $D$, the range just before that decision satisfies

$$
2^{24}\le r < 2^{32+8N-(D-1)/46}.
$$

Conservatively rounding down the strictness, adding the 13-byte LZMA-alone header and five initialization bytes yields the complete transfer floor

$$
18+\max(0,\lceil(D-1-368)/368\rceil).
$$

This intentionally ignores any additional cost of termination. It does not cover another codec, a different instruction format or an installer that skips unchanged output blocks.

## Checks and replay

The [Rust implementation](../src/bin/transfer_bound.rs) checks both token inequalities at all 273 lengths in tests and checks packing against all 128 alternatives in a small fixture. The [runner](transfer_bound.py) checks the probability invariant and contraction inequality with integer arithmetic. It verifies every patch with the Rust installer and checks the floor against actual length. The three controls use all-zero originals, one midpoint byte set to one, forward self-reads and no scratch. The [saved data](transfer-bound.csv) use the ten original filtered baselines from [the external study](EXTERNAL.md), with unchanged exclusions.

Run from the project root. Append `--cache DIR` for pinned wheels or `--fixtures DIR` for trusted prepared release directories as used in the measured run.

```sh
cargo build --locked --release --bins
cargo test --locked --bin transfer_bound
uv run --no-project --python 3.12 --with detools==0.53.1 python research/transfer_bound.py > replay.csv
diff -u research/transfer-bound.csv replay.csv
```
