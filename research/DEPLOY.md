# Does a smaller patch shorten an update?

**Prepared Intarsia patches reached verified completion sooner in all nine comparisons.** Adding generation time reversed all nine results for a single installation. Both installers completed all 54 trials within the same logical storage allowance. Neither required staging a complete patch on the receiver.

| Update | Channel | Intarsia seconds | detools seconds | Time saved |
|---|---|---:|---:|---:|
| frozenlist | 2 Mbit/s | 0.635 | 0.807 | 21.26% |
| asyncpg | 2 Mbit/s | 7.434 | 9.719 | 23.51% |
| kiwisolver | 2 Mbit/s | 1.509 | 1.530 | 1.35% |
| frozenlist | 20 Mbit/s | 0.064 | 0.082 | 21.69% |
| asyncpg | 20 Mbit/s | 0.750 | 1.283 | 41.58% |
| kiwisolver | 20 Mbit/s | 0.153 | 0.156 | 1.98% |
| frozenlist | Uncapped | 0.011 | 0.068 | 83.26% |
| asyncpg | Uncapped | 0.128 | 1.274 | 89.92% |
| kiwisolver | Uncapped | 0.033 | 0.080 | 59.25% |

The strongest practical case here is distributing a prepared asyncpg patch. At 2 Mbit/s it saved 2.29 seconds per receiver. The kiwisolver saving was only 21 milliseconds. Both tools fit, so these trials demonstrate a time benefit without establishing exclusive feasibility.

| Update | Generation seconds, Intarsia / detools | Maximum receiver RSS MiB, Intarsia / detools | Serial crossover at 2 Mbit/s |
|---|---:|---:|---:|
| frozenlist | 1.81 / 0.42 | 3.11 / 35.17 | 9 installs |
| asyncpg | 12.68 / 7.52 | 10.33 / 48.98 | 3 installs |
| kiwisolver | 4.00 / 3.05 | 7.84 / 48.98 | 47 installs |

The crossover estimates how many sequential installations offset the extra generation time. It divides the generation difference by the median time saved per receiver and rounds up. It assumes one generation and no overlap across receivers. Parallel rollouts, simultaneous bandwidth sharing and monetary costs require separate analysis. With three trials per timing cell, small differences should be interpreted cautiously.

## Experiment

The [runner](deploy.py) extracts one ELF library from each pair of [pinned wheels](sequence-wheels.txt) without installing or executing the libraries. This is a local file update on an Apple M5 running macOS 26.6. The three known examples include the largest absolute win against detools (asyncpg), the narrowest percentage win (kiwisolver) and a smaller growing file (frozenlist). They illustrate specific cases and cannot estimate how often a deployment will benefit.

Intarsia runs the adaptive V3 planner with sequence pricing at 1%. This is the single-budget path from the [transfer comparison](SEQUENCE_COMPETITORS.md). The optional three-pass selector is outside this test. detools 0.53.1 uses the previously smallest of five layouts, generating only that layout. Patch sizes must match the prior study. Each generator runs once per pair, Intarsia first, after extraction and compilation. Generation timings include matching, encoding and compression. They are single observations subject to warmup and cache effects.

Each receiver starts in a fresh process with a disposable copy of the installed file. After a ready signal, the sender feeds a local pipe in chunks of up to 4 KiB. At 2 and 20 decimal Mbit/s each chunk waits until its cumulative transmission deadline. Uncapped runs retain pipe backpressure. There is no receiver-side patch file. Transfer, decompression and writes can overlap. The timer ends when the receiver confirms the entire output matches the reference byte for byte. Rates rotate across three repetitions. Tables use medians.

This models a prepared update on a bandwidth-limited channel. It excludes process startup, initial fixture copying, network latency, packet loss, authentication, durable flush, restart and recovery. The expected binary is a read-only test oracle outside the installation allowance. Neither the reference copy nor the sender's buffers are required as additional installed files. The test does not measure a physical network or prove successful boot after installation.

## Storage and memory accounting

The allowance is 1% of target bytes rounded down, including positive growth. Intarsia checks the declared scratch capacity and bounds scratch addresses and destination writes. A temporary verifier build changes the patch input to stdin and adds the ready signal. detools checks the padded image length before applying the patch and the harness bounds writes to that length. Both methods check final size and contents. No volume quota was applied. Logical sizes exclude filesystem allocation granularity, page cache and copy-on-write effects.

| Update | Allowance | Intarsia extra bytes | detools extra bytes |
|---|---:|---:|---:|
| frozenlist | 7,898 | 4,328 | 7,008 |
| asyncpg | 89,491 | 86,016 | 79,200 |
| kiwisolver | 57,288 | 56,120 | 37,064 |

The [raw rows](deploy.csv) record sender completion, verified completion and receiver process high-water RSS from wait4. RSS includes startup, verification buffers and the runtime. The Rust verifier and Python detools harness have different runtime costs. Uncapped timing and RSS comparisons apply only to these implementations.

## Replay

Run from the repository root on macOS. The recorded run used Python 3.12 and cached archives with the optional `--cache DIR` argument described in the [holdout](SEQUENCE.md#replay-the-holdout). The default fetches the pinned archives. Timing and memory vary between runs.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 python research/test_deploy.py
uv run --no-project --python 3.12 --with detools==0.53.1 python research/deploy.py > trials.csv
python3 research/report_deploy.py trials.csv
python3 research/report_deploy.py
```

The [report](report_deploy.py) checks trial coverage, patch lengths, logical storage, timing order and pacing. The first value on each timing line is Mbit/s, with zero denoting uncapped. Intarsia appears first in each pair. The last command reads the recorded trials.
