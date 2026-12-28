"""Exact V3 search over four active blocks, fixing any unchanged prefix."""

import itertools
import lzma
import random
import struct
import subprocess
import tempfile
from pathlib import Path

from orders import verify
from reference import B, emit


def choices(sources, cap):
    for order in itertools.permutations(range(4)):
        last = {sources[k]: i for i, k in enumerate(order)}
        live = [k for i, k in enumerate(order) if last[k] > i]
        for size in range(len(live) + 1):
            for save in itertools.combinations(live, size):
                # On each step, finish all reads before saving the overwritten block.
                if all(
                    sum(order.index(j) <= i < last[j] for j in save) <= cap
                    for i in range(4)
                ):
                    yield order, save, last


def trial(work, sources, cap):
    prefix = 96 * cap
    rng = random.Random(42)
    blocks = [rng.randbytes(B) for _ in range(4)]
    old, new, records, raw, patch = (
        work / f for f in ("old", "new", "matches", "raw", "patch")
    )
    old.write_bytes(bytes(prefix * B) + b"".join(blocks))
    target = bytes(prefix * B) + b"".join(blocks[j] for j in sources)
    new.write_bytes(target)
    mapping = list(range(prefix)) + [prefix + j for j in sources]
    zero = bytes(B)
    parts = [(k, [(j * B, zero)]) for k, j in enumerate(mapping)]
    records.write_bytes(
        struct.pack("<II", len(target), len(target))
        + b"".join(struct.pack("<iH", j * B, B) + zero for j in mapping)
    )
    subprocess.run(["target/release/plan", records, new, raw], check=True)
    weighted = raw.read_bytes()
    patch.write_bytes(lzma.compress(weighted, format=lzma.FORMAT_ALONE))
    verify(old, new, patch)
    actual = patch.stat().st_size
    found = False
    sizes = []
    for order, save, last in choices(sources, cap):
        steps = parts[:prefix] + [parts[prefix + k] for k in order]
        candidate = b"".join(
            emit(
                target,
                cap,
                steps,
                {prefix + j for j in save},
                {prefix + j: prefix + i for j, i in last.items()},
            )
        )
        found |= candidate == weighted
        patch.write_bytes(lzma.compress(candidate, format=lzma.FORMAT_ALONE))
        verify(old, new, patch)
        sizes.append(patch.stat().st_size)
    if not found:
        raise ValueError("weighted plan outside enumerated set")
    print(sources, cap, len(sizes), actual, min(sizes), flush=True)


if __name__ == "__main__":
    for sources in ((1, 2, 3, 0), (2, 3, 0, 1)):
        for cap in (0, 1):
            with tempfile.TemporaryDirectory() as tmp:
                trial(Path(tmp), sources, cap)
