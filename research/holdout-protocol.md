# First held-out comparison

Use the twelve version pairs in holdout.txt, one per project. Keep missing, unchanged and infeasible cases visible without replacements. Choose Linux x86-64 manylinux wheels compatible with CPython 3.12, preferring cp312, then abi3, then py3. Take the largest shared-path native binary in the old wheel under the package directory, excluding bundled .libs directories. Require ELF magic. Use the same path in the new wheel.

Freeze detools 0.53.1 SAIS, 4 KiB blocks, V3, 1% of new length including growth, LZMA-alone defaults and weighted widths 1 and 16. Compare every feasible changed pair with forward and reverse on identical records. Verify full output bytes for each schedule. Count any failure separately.

Primary result = 1 − sum(weighted bytes) / sum(min(forward bytes, reverse bytes)). Also report wins, ties, worst loss, project-level median and time to generate, excluding downloads and verification. Share matching once. Charge both fixed encodes for the smaller fixed patch. Use a single timed run per schedule, rotating order by input index. Interpret timing as descriptive only.
