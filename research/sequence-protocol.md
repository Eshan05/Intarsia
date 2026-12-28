# Sequence pricing holdout

Use sequence-holdout.txt in order, without replacements. Exclude projects in existing wheel manifests. For each endpoint choose a non-yanked CPython 3.12 compatible manylinux x86-64 wheel by packaging tag order (glibc 2.39 down to 2.5, including legacy aliases), then filename. Choose the largest old shared-path .so outside .libs directories, breaking ties by path. Require ELF at both ends. Record missing, identical and growth above floor(new size / 100) separately.

Primary metric is one minus pooled gated sequence bytes divided by pooled filtered adaptive bytes. Use the original sequence.propose with the zlib group check and identical V3 LZMA settings. No complete-patch fallback. Report wins, ties, losses, median per-release saving and pooled savings excluding the largest baseline. Verify both patches byte for byte and check scratch plus positive growth against the same 1% allowance. Stop on any failure. No tuning on these results.
