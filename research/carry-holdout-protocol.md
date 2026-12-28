# Carry holdout protocol

Freeze before compression. Use jiter, rpds-py, safetensors, coverage, charset-normalizer, cbor2, bitarray, pyroaring, pyahocorasick, rtree, pyclipper, scikit-image, pywavelets, pycrdt, ormsgpack and granian. These projects are absent from the earlier Intarsia wheel manifests.

For each project take the two highest stable numeric PyPI releases published before 2026-01-01. Use those same releases on macOS arm64 and manylinux x86_64. Accept non-yanked CPython 3.12 wheels, compatible abi3 wheels and py3 wheels. Prefer cp312, then newest compatible ABI, then lexicographic filename. Accept universal2 on Mac. Limit each wheel to 30 MiB. Use the largest common shared-library path by target length, breaking ties lexicographically. Include .so, versioned .so and .dylib files. Keep missing pairs, unchanged files and positive growth above 1% of target bytes visible. No substitutions.

Compare original and chained carry on identical adaptive gated V3 plans at profile 3-0-12-273. No per-pair fallback. Primary measure is pooled compressed bytes, also report wins, ties, losses, median pair saving and totals by platform. Verify both outputs byte for byte with the same 1% logical budget. Treat platforms of one project as related observations.
