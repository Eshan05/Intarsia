# Chrome for macOS, 159.0.8154.108 to 159.0.8154.113

**A 36.05 MiB Intarsia patch reconstructed the 515.37 MiB main framework exactly.** Positive growth consumed 425,728 bytes and scratch used 4,976,640 bytes. That left 1,641 bytes under the 5,404,009-byte allowance. All 18 streamed installations passed.

| Component | Target bytes | Patch bytes | Patch / target | Extra installation bytes | Uncapped | 20 Mbit/s |
|---|---:|---:|---:|---:|---:|---:|
| Main framework | 540,400,928 | 37,799,350 | 6.99% | 5,402,368 | 3.265 s | 15.265 s |
| SwiftShader | 21,344,800 | 725,671 | 3.40% | 212,992 | 0.072 s | 0.298 s |
| resources.pak | 23,129,987 | 140,652 | 0.61% | 0 | 0.036 s | 0.069 s |

On an Apple M5 with 24 GiB RAM, one framework generation took 523.85 seconds. The suffix array took 64.34 seconds and matching took 254.85 seconds. The generation command reported 4,484,661,248 bytes maximum RSS via /usr/bin/time -l, which does not measure simultaneous process-tree memory. Peak receiver RSS across the six framework trials was 10.47 MiB. These costs fall on different machines in a distribution scenario. Other local work overlapped generation, so the timing is illustrative.

## Scope

This case study uses three changed files from two locally retained Chrome framework versions. The SwiftShader library is a universal Mach-O binary. The resource archive and main framework exercise different kinds of payload. The [input hashes](chrome.sha256) identify the exact files. Neither release nor its patches are distributed here.

The updater under test is Intarsia's 1% sequence-pricing path. It reuses the [streaming harness](DEPLOY.md) with a disposable old file and a separate read-only verification target. Each trial checks the reconstructed bytes. Timing begins after provisioning the disposable copy and ends at verified completion. Uncapped and 20 Mbit/s results are medians of three local pipe runs each. There is no patch staging file on the receiver. The storage limit covers positive file growth and logical scratch. It excludes RAM, physical allocation overhead and test fixtures.

This covers individual files. It does not exercise Google's update protocol, update a live application, verify a bundle signature or measure the download size Chrome users receive.

## Other encoders

**Intarsia sent 26.23% fewer framework bytes than the smaller of two verified detools patches under the same 1% allowance.** The difference was 13,441,845 bytes. Across the three components, Intarsia saved 29.87% against the smaller layout per component. detools 0.53.1 uses the [four and eight segment layouts](COMPETITORS.md#scope) and the same 1% allowance. BSDIFF40 uses bsdiff4 1.4.4 with a separate output. All eight [competitor reconstructions](chrome-comparison.csv) matched. The framework trial covered only detools. More segment counts could change the result.

| Component | Intarsia | detools 4 | detools 8 | BSDIFF40 |
|---|---:|---:|---:|---:|
| Main framework | 37,799,350 | 66,179,191 | 51,241,195 | — |
| SwiftShader | 725,671 | 1,365,861 | 1,036,022 | 689,060 |
| resources.pak | 140,652 | 5,771,782 | 2,859,143 | 136,407 |

For SwiftShader and resources.pak, relative to the better tested in-place layout, Intarsia saved 29.96% and 95.08%. Relative to BSDIFF40, Intarsia sent 5.31% and 3.11% more bytes.

The framework layouts used 136,343,552 and 68,169,728 bytes per segment, consuming 5,399,008 and 5,382,624 extra bytes. Both fit within 5,404,009 bytes. Generation took 417 and 508 seconds respectively in concurrent runs. The earlier Intarsia measurement came from a different session. No generator speed advantage follows from this comparison.

## Replay

The [runner](chrome.py) requires local access to both exact version directories under Google Chrome.app/Contents/Frameworks/Google Chrome Framework.framework/Versions. Chrome may remove older versions. Run from the repository root with VERSIONS pointing to a directory holding both versions. The runner copies files into temporary storage and checks their hashes. Use the optional argument `--only swift` for a smaller run. Generation times and comparator sizes go to standard error.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/chrome.py --versions "$VERSIONS" --framework-detools > trials.csv
python3 research/report_chrome.py trials.csv
python3 research/report_chrome.py
```

The [report](report_chrome.py) expects all three components. Its default input is the [saved trials](chrome.csv). It prints patch size, fraction of target size, installation bytes, allowance, uncapped and paced completion seconds and peak receiver RSS in MiB. Timing and memory vary across runs.

### Replay archived component patches

If you have only the prepared inputs and patches, set `PREPARED` to the directory containing `framework`, `resources` and `swift`. Each needs `old`, `new` and `sequence`. This path checks the [six input hashes](chrome.sha256) and replays the saved patches on disposable copies. It can verify component installations without regenerating patches, measuring competitor encodes or reconstructing the full Chrome directory.

```sh
WORK=$(mktemp -d)
uv run --no-project --python 3.12 --with detools==0.53.1 --with bsdiff4==1.4.4 python research/chrome.py --prepared "$PREPARED" > "$WORK/components.csv"
python3 research/report_chrome.py "$WORK/components.csv"
```

The [expanded compression study](CHROME_PROFILES.md) measures all 41 changed regular files in the version directory and confirms which update pipeline ran.

## What actually downloaded on this Mac?

**Google Updater transferred fewer bytes than Intarsia needed for the main framework alone.** For 159.0.8154.108 → 159.0.8154.113 its successful Chrome download event recorded 36,934,848 bytes. Intarsia's framework patch was 864,502 bytes larger (2.34%). The three component patches together totaled 38,665,673 bytes. They cover only part of the app. The methods have different inputs and installation constraints. The Google event does not establish a scratch budget or a comparable installation time.

Homebrew's local cask record showed 158.0.8127.108 and automatic updates enabled. The installed app was 159.0.8154.113. A separate `brew fetch --cask google-chrome` into an empty cache on 2026-12-24 fetched a 291,133,112-byte full DMG. It contained .113 and all three target hashes matched after a read-only mount. DMG SHA-256 was `670a56bce0c974532c5f4e73052cf2bfe966568c0c9b9f6e632434c4ff61feb8`. The cask URL changes contents over time. The measured DMG was a separate fetch, so its size is not the historical transfer for this update.

The [local evidence reader](chrome_updater.py) accepts Google Updater history JSONL files. It requires the exact app and version pair, a single successful download event (14) and a successful update event (3) in the same report. It prints only versions, bytes and reported download milliseconds. The original device logs are private and rotate. The result is a local observation. The repository contains no raw logs, installers or Chrome patches.

```sh
python3 research/chrome_updater.py "$HOME/Library/Application Support/Google/GoogleUpdater"/updater_history.jsonl*
```
