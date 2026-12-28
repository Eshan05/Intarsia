"""Controlled byte permutations of trusted filtered V3 streams."""

import argparse
import csv
import io
import lzma
import random
import struct
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from diagnose import blocks, read_var
from holdout import ROOT, extract
from match_cost import compress, matches, prune
from orders import verify
from records import export
from reference import B


def spans(raw):
    """Return (residual, literal) byte ranges, excluding group control."""
    f = io.BytesIO(raw)
    _, _, count = struct.unpack("<III", f.read(12))
    pairs = []
    for _ in range(0, count, 64):
        m, d, l = (read_var(f) for _ in range(3))
        start = f.tell() + m
        pairs.append((slice(start, start + d), slice(start + d, start + d + l)))
        f.seek(start + d + l)
    if f.tell() != len(raw):
        raise ValueError("group framing mismatch")
    return pairs


def permute(raw, seed):
    data = bytearray(raw)
    rng = random.Random(seed)
    pairs = spans(raw)
    for which in range(2):
        ranges = [pair[which] for pair in pairs]
        values = bytearray().join(raw[r].replace(b"\0", b"") for r in ranges)
        rng.shuffle(values)
        it = iter(values)
        for r in ranges:
            data[r] = bytes(next(it) if b else 0 for b in raw[r])
        if next(it, None) is not None:
            raise ValueError("unconsumed bytes")
    return data


def target_after(original, raw, changed):
    """Translate payload differences to output indices without reading any sources."""
    target = bytearray(original)
    f = io.BytesIO(raw)
    size, _, count = struct.unpack("<III", f.read(12))
    if size != len(target):
        raise ValueError("wrong target")
    groups = iter(spans(raw))
    for i, (k, _, parts) in enumerate(blocks(f, count)):
        if i % 64 == 0:
            bounds = next(groups)
            cursor = [s.start for s in bounds]
        dest = k * B
        for off, n in parts:
            j = int(off is None)
            p = cursor[j]
            if raw[p : p + n] != changed[p : p + n]:
                target[dest : dest + n] = bytes(
                    (x + y - z) & 255
                    for x, y, z in zip(
                        original[dest : dest + n],
                        changed[p : p + n],
                        raw[p : p + n],
                        strict=True,
                    )
                )
            dest += n
            cursor[j] += n
        if (i % 64 == 63 or i + 1 == count) and cursor != [s.stop for s in bounds]:
            raise ValueError("payload length mismatch")
    return target


def histogram(raw):
    pairs = spans(raw)
    return [Counter(b"".join(raw[p[j]] for p in pairs)) for j in range(2)]


def trial(name, root, work):
    old = root / "old"
    original = (root / "new").read_bytes()
    raw = (root / "filtered").read_bytes()
    baseline = root / "baseline.v3"
    verify(old, root / "new", baseline)
    if lzma.decompress(baseline.read_bytes(), format=lzma.FORMAT_ALONE) != raw:
        raise ValueError("baseline stream mismatch")
    hist = histogram(raw)
    values = [name, baseline.stat().st_size]
    for h in hist:
        values.append(sum(h.values()) - h[0])
    for seed in (17, 29, 43):
        data = permute(raw, seed)
        if histogram(data) != hist:
            raise ValueError("frequency drift")
        target = work / "permuted"
        patch = work / "permuted.v3"
        target.write_bytes(target_after(original, raw, data))
        patch.write_bytes(lzma.compress(data, format=lzma.FORMAT_ALONE))
        verify(old, target, patch)
        values.append(patch.stat().st_size)
    return values, hist


def prepare(root, name, v1, v2, a, b, cache):
    old, new = root / "old", root / "new"
    for v, line, path in ((v1, a, old), (v2, b, new)):
        extract(line, path, cache / f"{name}-{v}.whl" if cache else None)
    records = root / "records"
    export(old, new, records)
    subprocess.run(
        ["target/release/plan", records, new, root / "raw", "adaptive"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    with (root / "filtered").open("xb") as out:
        prune(root / "raw", matches(records), new.read_bytes(), out, Counter())
    compress(root / "filtered", root / "baseline.v3")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--fixtures", type=Path)
    args = parser.parse_args()
    pairs = (ROOT / "external.txt").read_text().splitlines()
    wheels = (ROOT / "external-wheels.txt").read_text().splitlines()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "project",
            "baseline",
            "residual",
            "literal",
            "seed17",
            "seed29",
            "seed43",
            "floor",
        ]
    )
    with (ROOT / "external.csv").open() as f:
        for pair, a, b, r in zip(
            pairs, wheels[::2], wheels[1::2], csv.DictReader(f), strict=True
        ):
            name, v1, v2 = pair.split()
            if name != r["project"]:
                raise ValueError(name)
            if r["status"] != "verified":
                continue
            with tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                root = args.fixtures / name if args.fixtures else work
                if not args.fixtures:
                    prepare(root, name, v1, v2, a, b, args.cache)
                row, hist = trial(name, root, work)
                if row[1] != int(r["filtered"]):
                    raise ValueError("baseline drift")
                writer.writerow([*row, floor(hist)])
                sys.stdout.flush()


def floor(hist):
    # Conservative integral log2 bound via dyadic lower bounds on binomials.
    import math

    bits = 0
    for h in hist:
        total = 0
        for n in sorted((v for k, v in h.items() if k), reverse=True):
            bits += math.comb(total + n, n).bit_length() - 1
            total += n
    return max(0, (bits - 32) // 8)


if __name__ == "__main__":
    main()
