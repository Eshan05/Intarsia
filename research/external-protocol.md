# External release test

Use external.txt without replacements. Choose the first compatible manylinux x86-64 wheel in CPython 3.12 packaging tag order, filename as tie breaker. Take the largest old .so member shared by path, excluding .libs directories. Require ELF at both endpoints. Include only changed binaries with growth at most floor(target bytes / 100). Record missing, unchanged and infeasible cases. Stop on a verification failure.

Primary endpoint is one minus total filtered Intarsia patch bytes divided by the sum of the smallest detools in-place patch per pair across 4, 8, 16, 32 and 64 segments. Retain the previous alignment and minimum shift rules. Report pair wins, median savings, default weighted and adaptive, and the prior 4/8 comparison. Repeat BSDIFF40 and default pyxdelta as separate-output references. Use the existing V3 filter on the adaptive schedule, unchanged codec and 1% installation budget. Verify every reconstruction. This is a transfer comparison only.
