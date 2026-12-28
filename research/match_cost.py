"""Experimental rate-aware pruning of V3 matches in a fixed Rust schedule."""

import argparse
import csv
import lzma
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from collections import Counter
from pathlib import Path

from diagnose import blocks, matches
from orders import verify
from records import export
from reference import B, v


def cost(data):
    # Standalone deflate, bounded by uncompressed length. Zero residuals are
    # common across a group and cheap to encode as part of a longer zero run.
    if not any(data):
        return 0
    return min(len(data), len(zlib.compress(data, 1)) - 6)


def length(value):
    return max(1, ((value * 2 if value >= 0 else -1 - 2 * value).bit_length() + 6) // 7)


def choose(dest, parts, target):
    """Shortest path through retained reads. Each skipped run is one literal."""
    # State: cost, next source cursor, output position, predecessor, part index.
    states = [(0, dest, dest, None, None)]
    pos = dest
    for index, (off, data) in enumerate(parts):
        end = pos + len(data)
        if off is not None:
            best = None
            for j, (score, source, prev, _, _) in enumerate(states):
                delta = off - source
                if not -(1 << 31) <= delta < (1 << 31):
                    continue
                candidate = (
                    score + length(delta) + (length(prev - pos) if prev < pos else 0)
                )
                if best is None or candidate < best[0]:
                    best = candidate, j
            if best is not None:
                # Subtract the literal price common to every path.
                score = best[0] + length(len(data)) + cost(data) - cost(target[pos:end])
                states.append((score, off + len(data), end, best[1], index))
        pos = end
    _, j = min(
        (score + (length(prev - pos) if prev < pos else 0), j)
        for j, (score, _, prev, _, _) in enumerate(states)
    )
    keep = set()
    while j:
        _, _, _, j, index = states[j]
        keep.add(index)
    return keep


def encode(buffers, delta, slot, dest, parts, target, keep):
    ctrl, diff, lit = buffers
    meta = bytearray()
    base = pos = dest
    pending = 0
    count = 0
    for i, (off, data) in enumerate(parts):
        n = len(data)
        if off is None or (keep is not None and i not in keep):
            lit += target[pos : pos + n]
            pending += n
            if keep is None:
                meta += v(-pending)
                count += 1
                pending = 0
        else:
            if pending:
                meta += v(-pending)
                count += 1
                pending = 0
            meta += v(n) + v(off - base)
            count += 1
            diff += data
            base = off + n
        pos += n
    if pending:
        meta += v(-pending)
        count += 1
    ctrl += v(delta) + v(slot) + v(count) + meta


def pack(buffers):
    return b"".join(v(len(b)) for b in buffers) + b"".join(buffers)


def prune(raw, groups, target, out, stats):
    with raw.open("rb") as f, raw.open("rb") as check:
        header = f.read(12)
        out.write(header)
        check.read(12)
        count = struct.unpack("<III", header)[2]
        prev = 0
        for i, (k, slot, ops) in enumerate(blocks(f, count)):
            if i % 64 == 0:
                original = [bytearray() for _ in range(3)]
                candidate = [bytearray() for _ in range(3)]
                dropped = removed = 0
            parts = []
            for (off, n), (_, data) in zip(ops, groups[k], strict=True):
                if len(data) != n:
                    raise ValueError("match length mismatch")
                parts.append((off, data))
            dest = k * B
            keep = choose(dest, parts, target)
            for index, (off, data) in enumerate(parts):
                if off is not None and index not in keep:
                    dropped += 1
                    removed += len(data)
            encode(original, k - prev, slot, dest, parts, target, None)
            encode(candidate, k - prev, slot, dest, parts, target, keep)
            prev = k
            if i % 64 == 63 or i + 1 == count:
                a, b = pack(original), pack(candidate)
                if a != check.read(len(a)):
                    raise ValueError("baseline bytes differ")
                stats["groups"] += 1
                if a != b and len(zlib.compress(b, 1)) < len(zlib.compress(a, 1)):
                    stats["changed"] += 1
                    stats["dropped"] += dropped
                    stats["literal_bytes_added"] += removed
                    stats["control_bytes_saved"] += len(original[0]) - len(candidate[0])
                    out.write(b)
                else:
                    out.write(a)
        if check.read(1):
            raise ValueError("trailing bytes")


def compress(raw, patch):
    start = time.perf_counter()
    with raw.open("rb") as src, lzma.open(patch, "xb", format=lzma.FORMAT_ALONE) as dst:
        shutil.copyfileobj(src, dst)
    return round(time.perf_counter() - start, 4)


def trial(label, old, new, records, work):
    row = next(
        r
        for r in csv.DictReader(
            Path(__file__).with_name("selection.csv").read_text().splitlines()
        )
        if r["project"] == label
    )
    if not records:
        records = work / "matches"
        export(old, new, records)
    raw = work / "raw"
    subprocess.run(
        ["target/release/plan", records, new, raw, row["selected"]], check=True
    )
    stats = Counter(
        {
            k: 0
            for k in (
                "groups",
                "changed",
                "dropped",
                "literal_bytes_added",
                "control_bytes_saved",
            )
        }
    )
    candidate = work / "candidate"
    start = time.perf_counter()
    with candidate.open("xb") as out:
        prune(raw, matches(records), new.read_bytes(), out, stats)
    stats["filter_s"] = round(time.perf_counter() - start, 4)
    for key, path in (("baseline", raw), ("pruned", candidate)):
        patch = work / (key + ".v3")
        stats[key + "_s"] = compress(path, patch)
        verify(old, new, patch)
        stats[key] = patch.stat().st_size
    if stats["baseline"] != int(row["adaptive"]):
        raise ValueError("recorded baseline differs")
    return {"project": label, **stats}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("label")
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--records", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = trial(args.label, args.old, args.new, args.records, Path(tmp))
        writer = csv.DictWriter(
            sys.stdout, fieldnames=list(result), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerow(result)
