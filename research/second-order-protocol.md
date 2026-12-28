# Second write order experiment

Freeze this rule, project list, inputs and generator before measuring transfer. Use these 20 projects in order, with no substitutions.

```text
apsw
bottleneck
cytoolz
numexpr
oracledb
pikepdf
psycopg-binary
pymssql
pyrsistent
ruamel.yaml.clib
rustworkx
scikit-learn
sentencepiece
setproctitle
simsimd
srsly
stringzilla
tree-sitter
wrapt
zope.interface
```

For each project take the two highest stable numeric releases published before 2026-01-01. Use the same versions on macOS arm64 and Linux x86-64. Exclude yanked files. Prefer CPython 3.12, then the newest compatible abi3, then py3. Accept universal2 and manylinux. Break ties by filename. Limit wheels to 16 MiB each. Use the largest common shared library by target length, breaking ties by path, with a 32 MiB limit per member at both endpoints. Include .so, versioned .so and .dylib paths. Leave missing endpoints, identical members and growth above floor(target size / 100) visible. Treat platforms of a project as related observations.

The baseline chooses the smallest complete patch from legacy, gated baseline and gated chained carry for the first order. Rank the four schedules by the existing level-1 zlib score, breaking ties in w1, w16, forward, reverse order. Skip identical block sequences. Try just gated chained carry on the second distinct schedule, if any. Replace the winner only on a strict size improvement. Keep all settings and the 1% allowance fixed. Verify both winners against every target on disposable files. Stop on a mismatch or budget violation.

Report pooled transfer reduction, wins, ties, losses, median per-pair reduction and the pooled reduction without the largest single saving. Report the second candidate's losses before fallback. Compare serial generation times including matching and verification, excluding acquisition and compilation, alternating which mode runs first. Measure separate processes. Timings are descriptive. Keep this an independent test of the frozen rule without tuning on the results.

Promote the rule if it saves transfer on at least two distinct fresh projects, the pooled saving remains positive after excluding the biggest individual win, and all winners reconstruct exactly within budget with no transfer regression. Keep the first-order selector available for faster generation. This tests transfer under a storage constraint. It does not establish an end-to-end update speedup.
