"""Exhaustive multi-source V3 microcases with actual shared-history compression."""

import csv
import itertools
import lzma
import random
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

from orders import verify
from reference import B, emit

ACTIVE = (0, 64, 128)
HALF = B // 2


def compress(data):
    return lzma.compress(data, format=lzma.FORMAT_ALONE)


def fixture(kind):
    rng = random.Random(730)
    old = bytearray(200 * B)
    target = bytearray(old)
    shared = rng.randbytes(HALF)
    for i in ACTIVE:
        old[i * B : (i + 1) * B] = rng.randbytes(B)
    parts = {}
    for i in ACTIVE:
        parts[i] = []
        for h, j in enumerate(k for k in ACTIVE if k != i):
            residual = bytes(HALF) if kind == "copy" else shared
            off = j * B + h * HALF
            dest = i * B + h * HALF
            target[dest : dest + HALF] = bytes(
                (x + y) % 256
                for x, y in zip(old[off : off + HALF], residual, strict=True)
            )
            parts[i].append((off, residual))
    return old, bytes(target), parts


def plans(target, parts, cap):
    zero = bytes(B)
    for order in itertools.permutations(ACTIVE):
        for mask in range(64):
            steps = []
            last = {}
            for pos in range(200):
                if pos not in ACTIVE:
                    steps.append((pos, [(pos * B, zero)]))
                    continue
                k = order[pos // 64]
                reads = []
                for h, (off, residual) in enumerate(parts[k]):
                    if mask & (1 << (2 * ACTIVE.index(k) + h)):
                        last[off // B] = pos
                        reads.append((off, residual))
                    else:
                        start = k * B + h * HALF
                        reads.append((-1, target[start : start + HALF]))
                steps.append((k, reads))
            peak = max(
                sum(
                    p <= t < last.get(k, -1) for p, k in zip(ACTIVE, order, strict=True)
                )
                for t in ACTIVE
            )
            if peak > cap:
                continue
            chosen = {
                k for p, k in zip(ACTIVE, order, strict=True) if last.get(k, -1) > p
            }
            yield (
                "".join(str(k // 64) for k in order),
                mask,
                list(map(bytes, emit(target, cap, steps, chosen, last))),
            )


def trial(kind, cap, work):
    source, target, parts = fixture(kind)
    old, new, patch = [work / s for s in ("old", "new", "patch")]
    old.write_bytes(source)
    new.write_bytes(target)

    @lru_cache(maxsize=96)
    def separate(group):
        return len(compress(group))

    rows = []
    for order, mask, chunks in plans(target, parts, cap):
        blob = compress(b"".join(chunks))
        patch.write_bytes(blob)
        verify(old, new, patch)
        proxy = separate(chunks[0] + chunks[1]) + sum(map(separate, chunks[2:]))
        rows.append((len(blob), proxy, order, mask))
    shared, _, order, mask = min(rows)
    reset = min(r[1] for r in rows)
    tied = [r for r in rows if r[1] == reset]
    best_reset = min(tied)
    return [
        kind,
        cap,
        len(rows),
        max(r[3].bit_count() for r in rows),
        shared,
        order,
        mask,
        reset,
        len(tied),
        best_reset[0],
        best_reset[2],
        best_reset[3],
        len({r[2] for r in rows if r[0] == shared} & {r[2] for r in tied}),
    ]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "case",
            "slots",
            "verified",
            "max_reads",
            "shared",
            "order",
            "mask",
            "reset",
            "ties",
            "reset_as_shared",
            "reset_order",
            "reset_mask",
            "common_orders",
        ]
    )
    with tempfile.TemporaryDirectory() as tmp:
        for kind in ("copy", "shared"):
            for slots in range(3):
                writer.writerow(trial(kind, slots, Path(tmp)))
                sys.stdout.flush()
