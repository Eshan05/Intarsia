# How close is Intarsia to the recorded Chrome update?

**A longer match search cut transfer by 8.95% with the original installation plan.** Intarsia went from 40,788,344 to 37,139,786 bytes, leaving a gap of 204,938 bytes (0.55%) above Google's recorded download. That closes 94.68% of the initial numerical gap. The different scopes prevent an end-to-end ranking.

| Profile | Combined bytes | Above Google |
|---|---:|---:|
| Original | 40,788,344 | 10.43% |
| 3-0-12-128 | 38,543,123 | 4.35% |
| 3-2-8-273 | 37,335,586 | 1.08% |
| 3-0-12-273 | 37,139,786 | 0.55% |

The [full results](chrome-profiles.csv) include the losing 0-0-8-64 profile. Changing only the original match search threshold from 64 to 273 saved 8.47% at the original 8 MiB dictionary size. The smallest profile saved a further 195,800 bytes but increased [peak framework receiver RSS](chrome-profile-rss.csv) from 10.47 to 14.47 MiB across three uncapped trials per finalist. Recompressing the main framework took about 348 seconds for 3-0-12-273 in one concurrent run, excluding initial planning.

## What the comparison covers

The original [Chrome case study](CHROME.md) tested three components. The retained version directories for 159.0.8154.108 and 159.0.8154.113 contained the same 316 regular file paths, with 41 changed contents. The expanded study uses the original three V3 streams and a fourth covering the other 38 changes. Its baseline totals 40,788,344 bytes, including 7,927 bytes for a compact JSON manifest with paths, lengths and before/after hashes of those 38 files. The three original paths are fixed by the protocol.

The [packer](chrome_remainder.py) concatenates the other files in sorted relative-path order. Their old and new streams measured 52,984,957 and 53,230,476 bytes. The original patch for that stream was 2,114,744 bytes. Growth and scratch together occupied 532,239 of the allowed 532,304 bytes. Each of the four patches is subject to its own 1% limit. The 38-file test assumes a prepacked source. Converting separate installed files to that representation could itself exceed the allowance.

The scope excludes files outside the version directory, symlinks, permissions, bundle installation, authentication and rollback. This measures changed file contents. It does not establish an in-place directory update or a full Chrome updater replacement.

## Google reference

Google Updater recorded a successful 36,934,848-byte download. The [evidence reader](chrome_updater.py) joins the successful event to the offered pipeline by identifier and download size, checking the app and version pair. The matched operations were download, XZ decompression, Zucchini patching and CRX3 processing. Chromium documents these operations in its [updater protocol](https://chromium.googlesource.com/chromium/src/+/main/docs/updater/protocol_4.md). Other offered downloads were not counted. The record gives no comparable temporary storage measurement.

## Fixed-plan compression

For each candidate, the [experiment](chrome_profiles.py) decompresses the original V3 stream and re-encodes it as LZMA-alone at preset 6 with the listed overrides. Profile names give literal context bits, position bits, dictionary MiB and the match length at which the encoder can stop searching. Each profile applies to all four streams. The study compares complete file sizes, including headers. The manifest stays unchanged.

The runner compares the SHA-256 of each decompressed instruction stream against its original and runs the unmodified Rust verifier on a disposable copy. These controls hold the match selection, write order and scratch assignments fixed. A larger dictionary can consume additional receiver RAM even when scratch use is unchanged. The settings were evaluated on this one known update. The default encoder is unchanged.

## Replay

Use the parent of both local Chrome framework version directories as VERSIONS and a fresh, nonexistent working path as PREPARED. The first command regenerates the original three patches if the path is absent. The measured run reused the three previously verified inputs and patches. Keep the working files outside the repository. The original files and private updater logs are not included.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/chrome_remainder.py "$VERSIONS" "$PREPARED"
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/chrome_profiles.py "$PREPARED" "$PREPARED/profiles" > profiles.csv
diff -u research/chrome-profiles.csv profiles.csv
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/chrome_profiles.py "$PREPARED" "$PREPARED/profiles" --receiver
```

Use `--reuse` on the second command to verify existing encodes. Compression library versions can affect sizes. The recorded alternative encodes were generated with Python 3.15.2 and verified independently with the Rust installer.

## Transfer to earlier Linux updates

The last two profiles were added after inspecting the shorter searches. The [cross-check](profile_transfer.py) reuses the ten known ELF binaries and regenerates the gated sequence baseline. It checks the original patch lengths against [the earlier measurements](sequence.csv), compares decompressed instructions and verifies all 30 reconstructions.

| Profile | Total bytes | Saving | Smaller / equal / larger |
|---|---:|---:|---:|
| Original | 4,144,110 | — | — |
| 3-2-8-273 | 4,130,274 | 0.33% | 9 / 0 / 1 |
| 3-0-12-273 | 4,122,842 | 0.51% | 10 / 0 / 0 |

The 8 MiB variant increased lupa by 295 bytes. The 12 MiB variant saved 21,268 bytes across all ten pairs. These [results](profile-transfer.csv) cover a previously studied set. They do not establish a typical saving on unseen releases.

```sh
cargo build --release --locked --bins
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/profile_transfer.py > transfer.csv
diff -u research/profile-transfer.csv transfer.csv
```

The recorded run used the optional `--fixtures DIR` with the prepared [relocation inputs](RELOCATE.md). The standard command regenerates the streams from the pinned wheels.
