# Chrome framework directory trial

The smaller plan won under both limits. On macOS Chrome 159.0.8154.108 → 159.0.8154.113 the two plans reconstructed all 316 regular files byte for byte, including 41 changed files. We also checked the directory tree, POSIX modes and symlink target. The installer worked on disposable copies. The installed application stayed untouched.

| Basis for 1% | Limit | Peak scratch | Scratch + growth | Patch bytes |
|---|---:|---:|---:|---:|
| Changed files | 6,381,061 | 5,705,728 | 6,376,992 | 37,127,682 |
| Entire version directory | 7,843,868 | 7,172,096 | 7,843,360 | 37,131,387 |
| Entire directory, reusing the first patch | 7,843,868 | 5,705,728 | 6,376,992 | 37,127,682 |

The [results](directory.csv) charge every positive file size change, totaling 671,264 bytes, without credit for shrinkage. The denominators are 638,106,191 and 784,386,853 target bytes. The extra scratch allowed 3,721 more bytes of cross-file source reads, yet compressed transfer rose by 3,705 bytes. A source read can still require a residual and instructions. More reuse alone does not predict compressed size. Keep the smaller feasible candidate when increasing a budget.

The smaller plan saved 12,104 bytes (0.033%) over the [packed study](CHROME_PROFILES.md). Layout, scratch pooling and manifest encoding changed together. Its main advantage is that the receiver needs no packed source. The patch was 192,834 bytes (0.52%) above [Google's recorded download](CHROME.md#what-actually-downloaded-on-this-mac). Google's pipeline has a different scope and unknown scratch requirement.

## Method

The [harness](directory.py) keeps three previously verified V3 patches fixed and replans the remaining 38 files together for each allowance. Only the generator materializes two matcher inputs. Each file occupies the same logical interval in both, rounded up from the larger length to a 4 KiB boundary. This prevents growth from shifting neighboring files. No matches cross between independent groups. This search establishes no global minimum.

The [Rust adapter](extents.rs) maps block reads and writes to individual files. It calculates growth from file lengths, then opens data files on demand. Each group keeps at most 16 open data files, evicting the least recently used handle. The [decoder patch](directory.patch) applies to an isolated copy of the V3 core. One scratch file serves successive groups. Each group can use the full balance after growth.

The receiver checks and discards destination padding. For direct and saved reads, the cross-file counter intersects each read with the real bytes remaining in both files. An earlier version used the start of the output block for every read. Correcting the offset removed six padding bytes from each joint count and 166 from each seven-stream count. Transfer, scratch and reconstructed bytes stayed identical.

The 8,208-byte header includes framing and a compressed target manifest with paths, modes, lengths, SHA-256 digests, link targets, moves and group descriptors. The harness renames the disposable source files to numeric handles and assembles the target tree by renaming those same files. The target release is consulted for measurement and final verification. The receiver reads the patch from a staged file, so staging requires the listed patch size separately. The logical allowance excludes fixture provisioning, filesystem metadata, physical allocation and RAM. This trial did not measure physical disk usage or RSS.

The [synthetic tests](test_directory.py) replay 86 files under a 64-descriptor limit and check padding on direct and saved reads. They also cover swaps, growth, creation, deletion, exact renames, permissions, empty directories, symlinks and insufficient storage. Hard links and special files are unsupported. This trusted-fixture experiment excludes extended attributes, authentication, rollback and application installation.

## Replay

Use the VERSIONS and PREPARED directories from the [profile study](CHROME_PROFILES.md#replay), including its 3-0-12-273 outputs. WORK must be a fresh path outside the repository. Run from the repository root.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/test_directory.py
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/directory.py "$VERSIONS" "$PREPARED" "$WORK" > "$WORK.csv"
diff -u research/directory.csv "$WORK.csv"
```

For an independent replay, put the completed `changed` and `whole` patches in a fresh folder. The verifier builds its own receiver and uses the two original version directories. Preserve POSIX modes when copying the inputs. Compression library versions and local modes can affect the transmitted size.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/directory.py "$VERSIONS" "$PATCHES" --verify-only
```

## Planning all 41 changes together

The [joint run](directory-joint.csv) built one match index, schedule and compressed stream for all changed files. All 316 files verified in both runs and when replaying the tighter plan under the larger allowance. The four-stream patch beat both joint plans. The [adaptive search](#adaptive-grouping) below improved on it slightly.

| 1% basis | Four streams, replanned | One stream | Extra bytes for one stream |
|---|---:|---:|---:|
| Changed files | 37,127,682 | 37,508,357 | 380,675 |
| Entire version directory | 37,131,387 | 37,372,789 | 241,402 |

The extra scratch saved 135,568 bytes within the joint run. Its best patch still cost 245,107 bytes more than reusing the earlier 37,127,682-byte patch. At the tighter limit cross-file source reads increased from 743,069 to 1,246,796 bytes. Joint planning changes match selection, scheduling, alignment and compression boundaries together, so this experiment cannot assign the loss to any single cause.

Both runs used profile 3-0-12-273 and the same logical storage accounting. The generator now encodes the gated instructions directly and overlaps the two encodes. The earlier 38-file gated instructions matched the decompressed baseline streams byte for byte at both limits. To repeat the joint run, omit PREPARED and choose a fresh WORK path.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/directory.py "$VERSIONS" "$WORK" > "$WORK.csv"
diff -u research/directory-joint.csv "$WORK.csv"
```

## Adaptive grouping

The [search](grouping.py) chose seven streams under both limits. The best reduction was **6,457 bytes (0.017%)** relative to the 37,127,682-byte four-stream patch. The extra generation work bought little on this release. The smallest patch remained 186,377 bytes above Google's recorded download, with different coverage and unknown Google scratch usage.

| 1% basis | Charged storage | Patch bytes | Saved | Verified files |
|---|---:|---:|---:|---:|
| Changed files | 6,376,992 | 37,122,389 | 5,293 | 316 |
| Entire version directory | 7,843,360 | 37,121,225 | 6,457 | 316 |

The winning partition reused the framework and SwiftShader streams. It grouped 27 helper files, three small libraries and seven resources separately. The optimization library and signature index each got their own stream. The header grew by 16 bytes to 8,224 bytes. The larger allowance saved another 298 bytes on helpers and 866 bytes on the optimization library.

The generator tried merging eligible files, splitting at 1 MiB, grouping by top-level directory and combining the last two rules. A 128 MiB cap on each new matching job kept the framework separate. These are experimental search limits. The generator built 14 distinct groups for this known pair. It used the same encoder profile and scratch accounting as the earlier trial.

The selector covers each changed file once, considers both eligible scratch settings and includes compressed metadata in each score. It groups variants by ordered file rows, compressed length and padding flag before combining streams. Variants with the same descriptor share a score. If one payload fails verification, the receiver tries the others. A [ten-file regression test](test_grouping.py) exercises 1,026 combinations with just two header compressions.

The [scores](grouping.csv) cover 11 partitions per limit plus the original patch. The previous patch remains eligible until a smaller candidate passes verification. Blank verification fields indicate unverified candidates. Enumeration can still grow exponentially with distinct descriptors.

Use the tighter four-stream patch from the first trial as INCUMBENT and a fresh directory as WORK.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/test_grouping.py
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/grouping.py "$VERSIONS" "$INCUMBENT" "$WORK" > "$WORK.csv"
diff -u research/grouping.csv "$WORK.csv"
```
