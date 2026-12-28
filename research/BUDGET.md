# How much storage is worth allocating?

**Increasing the allowance from 1% to 10% made five more updates feasible.** For the same 15 updates already feasible at 1%, total transfer fell just 1.04% when each update could use its smallest measured patch within the limit (5,360,764 to 5,305,103 bytes). A single run at each limit saved 0.43% (5,362,048 to 5,339,226 bytes).

## Seven installation budgets

Feasibility covers all 20 changed binaries. The transfer columns hold the population fixed at the ten that could run without growth or scratch. Direct bytes come from running the planner at the listed allowance. Best bytes sum the smallest measured patch for each update at that allowance or lower.

| Allowance | Feasible | Direct bytes | Best bytes | Best saving vs zero |
|---:|---:|---:|---:|---:|
| 0% | 10/20 | 4,313,653 | 4,313,653 | — |
| 0.1% | 14/20 | 4,312,699 | 4,312,093 | 0.04% |
| 0.5% | 14/20 | 4,308,541 | 4,308,539 | 0.12% |
| 1% | 15/20 | 4,306,471 | 4,305,196 | 0.20% |
| 2% | 16/20 | 4,306,125 | 4,301,820 | 0.27% |
| 5% | 19/20 | 4,291,113 | 4,277,127 | 0.85% |
| 10% | 20/20 | 4,300,284 | 4,266,272 | 1.10% |

The 24 [previously studied release pairs](SEQUENCE.md#frozen-test-on-new-projects) yielded 108 exact installations, 32 cases where growth alone exceeded the allowance, three unchanged binaries and one missing release. All 1% outcomes matched the earlier study, including patch sizes and scratch lengths. The sample covers selected manylinux x86-64 shared libraries.

## A higher limit can produce a larger patch

Eleven of the 19 updates feasible at 5% grew when planned directly at 10%. For propcache the planner chose forward order at zero and reverse at 10%, increasing transfer from 143,239 to 151,813 bytes. For tiktoken, transfer fell from 640,453 to 616,055 bytes. The order selector and match pricing use estimates, and even the declared scratch capacity changes the compressed header.

The [report](report_budget.py) retains a patch if it improves on every measured patch requiring less or equal space, breaking equal-size ties toward less space. This gives 56 distinct nondominated points across 20 updates. It describes the tested candidates only. Generating multiple candidates costs additional time. The default planner still generates one plan.

The installation allowance is the target length times the rate, rounded down to whole bytes. Positive growth consumes space first. Each remaining complete 4 KiB block funds a scratch slot. A patch requires growth plus the scratch capacity declared in its header, even if the installer writes fewer bytes. The [raw measurements](budget.csv) distinguish capacity from the observed logical scratch file length. Zero allowance still permits RAM and a separately staged patch. Physical disk allocation and generation cost were outside this experiment.

## Replay

The [runner](budget.py) verifies the frozen source manifests, then applies a [budget override](budget.patch) to temporary copies of the exporter, Rust planner and Rust verifier. It reuses the match records across budgets and keeps the original adaptive schedule selection, sequence scorer, group acceptance rule and LZMA codec. Every feasible patch is installed on a disposable copy and checked byte for byte. The [boundary test](test_budget.py) checks rejection at zero and acceptance at one byte for a one-byte growth case.

Run from the repository root. The sweep used the same cached wheels as the [holdout](SEQUENCE.md#replay-the-holdout) via the optional `--cache DIR` argument. Without it, the runner fetches and verifies the pinned wheel archives.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 python research/test_budget.py
uv run --no-project --python 3.12 --with detools==0.53.1 python research/budget.py --jobs 3 > sweep.csv
diff -u research/budget.csv sweep.csv
python3 research/report_budget.py sweep.csv
```

The report uses rates in parts per thousand. Its last summary column compares direct bytes with the starting budget. The final lines give each measured frontier as required installation bytes / patch bytes.

## Selecting a patch in at most three passes

The [experimental selector](budget_select.py) generated 53 candidates across 20 releases and verified the selected patch at all 108 feasible budgets. Across 88 increases in allowance, the selected patch never grew. The seven-rate sweep generated 108 candidates. This measures generation counts, not elapsed time.

| Limit | Eligible | Selected bytes | Best from full sweep | Difference |
|---:|---:|---:|---:|---:|
| 0% | 10 | 4,313,653 | 4,313,653 | 0.000% |
| 0.1% | 14 | 5,021,405 | 5,007,529 | +0.277% |
| 0.5% | 14 | 5,021,405 | 4,993,291 | +0.563% |
| 1% | 15 | 5,361,402 | 5,360,764 | +0.012% |
| 2% | 16 | 6,596,419 | 6,585,472 | +0.166% |
| 5% | 19 | 7,391,091 | 7,324,188 | +0.913% |
| 10% | 20 | 7,565,407 | 7,564,391 | +0.013% |

The selector tries positive growth alone, then allowances of 1% and 10% of target length when feasible and within the requested limit. It rounds scratch down to complete blocks and skips duplicate capacities. For fixed inputs and tools, a larger allowance can only add candidates. Taking the smallest verified file, breaking ties toward less space, therefore guarantees nonincreasing transfer. Limits above 10% add no candidates. An intermediate limit can leave usable scratch idle.

The checkpoints were chosen after seeing the sweep. Across the [108 cases](budget-select.csv), 68 matched the full sweep's best size, 36 were larger and four were smaller because growth alone can fall between the sampled rates. The pooled difference was +0.295%, counting updates repeatedly at different limits. The largest absolute miss was 23,000 bytes on PyMuPDF at 0.5%. Against running the original planner directly at each limit, pooled transfer rose 0.104%. This is a tradeoff between predictable behavior and search cost. The global minimum remains unknown.

### Generate or verify a patch

Run from the repository root on trusted inputs. The optional research command keeps the default planner unchanged. The byte limit includes file growth. The verifier uses a disposable copy. For example, with a 65,536-byte allowance and enough room for growth, run

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 python research/budget_select.py generate OLD NEW PATCH --budget 65536
uv run --no-project --python 3.12 --with detools==0.53.1 python research/budget_select.py verify OLD NEW PATCH --budget 65536
```

Each invocation builds the isolated variant using a shared dependency cache under target/budget-build. The multi-budget benchmark shares candidates within an update. Independent CLI invocations regenerate their candidates. Use the budget-aware verifier for patches above the default 1% limit.

```sh
uv run --no-project --python 3.12 --with detools==0.53.1 python research/budget_select.py benchmark --jobs 3 > selected.csv
diff -u research/budget-select.csv selected.csv
python3 research/report_budget_select.py selected.csv
```

The recorded benchmark used the same optional wheel cache as the full sweep. The [report](report_budget_select.py) checks the saved references, allowances and monotonicity before summarizing.
