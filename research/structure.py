"""Controlled permutations within complete instruction runs in filtered V3 literals."""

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
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from diagnose import blocks
from iced_x86 import Decoder
from information import ROOT, B, prepare, spans, target_after, verify
from relocate import section

MODES = ("byte", "four", "sixteen", "sixtyfour", "aligned", "shifted")
WIDTH = dict(zip(MODES[:4], (1, 4, 16, 64), strict=True))


def runs(raw, base, code):
    # Store decoded lengths at instruction starts. Invalid decodes break runs.
    lengths = bytearray(len(code))
    for instr in Decoder(64, code):
        if not instr.is_invalid:
            lengths[instr.ip] = instr.len
    stream = io.BytesIO(raw)
    _, _, count = struct.unpack("<III", stream.read(12))
    groups = iter(spans(raw))
    for step, (k, _, parts) in enumerate(blocks(stream, count)):
        if step % 64 == 0:
            literal = next(groups)[1].start
        dest = k * B
        for off, n in parts:
            if off is None:
                p = max(0, dest - base)
                end = min(len(code), dest + n - base)
                while p < end:
                    if not lengths[p]:
                        p += 1
                        continue
                    start = p
                    sizes = []
                    while p < end and lengths[p] and p + lengths[p] <= end:
                        sizes.append(lengths[p])
                        p += lengths[p]
                    if p - start >= 128:
                        at = literal + base + start - dest
                        if raw[at : at + p - start] != code[start:p]:
                            raise ValueError("incorrect instruction mapping")
                        yield at, p - start, bytes(sizes)
                    if start == p:
                        break
                literal += n
            dest += n


def shuffle(data, sizes, mode, rng):
    if mode in WIDTH:
        width = WIDTH[mode]
        parts = [data[j : j + width] for j in range(0, len(data), width)]
    else:
        if mode == "shifted":
            data = data[1:] + data[:1]
        parts = []
        j = 0
        for n in sizes:
            parts.append(data[j : j + n])
            j += n
        if j != len(data):
            raise ValueError("length mismatch")
    rng.shuffle(parts)
    result = b"".join(parts)
    return result[-1:] + result[:-1] if mode == "shifted" else result


def stats(data, regions):
    buf = bytearray()
    for start, n, _ in regions:
        buf += struct.pack("<I", n) + data[start : start + n]
    return (
        subprocess.check_output(["target/release/structure"], input=buf)
        .decode()
        .split()
    )


def candidate(job):
    root, regions, seed, mode = job
    raw = (root / "filtered").read_bytes()
    data = bytearray(raw)
    rng = random.Random(seed)
    for start, n, sizes in regions:
        region = raw[start : start + n]
        result = shuffle(region, sizes, mode, rng)
        if Counter(region) != Counter(result):
            raise ValueError("histogram changed")
        data[start : start + n] = result
    with tempfile.TemporaryDirectory() as tmp:
        target, patch = Path(tmp) / "target", Path(tmp) / "patch"
        target.write_bytes(target_after((root / "new").read_bytes(), raw, data))
        patch.write_bytes(lzma.compress(data, format=lzma.FORMAT_ALONE))
        verify(root / "old", target, patch)
        return [seed, mode, patch.stat().st_size, *stats(data, regions)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "project",
            "runs",
            "bytes",
            "seed",
            "mode",
            "patch",
            "kt0",
            "kt1",
            "kt2",
            "repeat8",
            "repeat32",
        ]
    )
    pairs = (ROOT / "external.txt").read_text().splitlines()
    wheels = (ROOT / "external-wheels.txt").read_text().splitlines()
    with (ROOT / "external.csv").open() as f, ProcessPoolExecutor(args.jobs) as pool:
        for pair, a, b, r in zip(
            pairs, wheels[::2], wheels[1::2], csv.DictReader(f), strict=True
        ):
            name, v1, v2 = pair.split()
            if name != r["project"]:
                raise ValueError(name)
            if r["status"] != "verified":
                continue
            with tempfile.TemporaryDirectory() as tmp:
                root = args.fixtures / name if args.fixtures else Path(tmp)
                if not args.fixtures:
                    prepare(root, name, v1, v2, a, b, args.cache)
                baseline = root / "baseline.v3"
                raw = (root / "filtered").read_bytes()
                if (
                    baseline.stat().st_size != int(r["filtered"])
                    or lzma.decompress(baseline.read_bytes()) != raw
                ):
                    raise ValueError("baseline drift")
                verify(root / "old", root / "new", baseline)
                regions = list(runs(raw, *section(root / "new")))
                prefix = [name, len(regions), sum(n for _, n, _ in regions)]
                writer.writerow(
                    [*prefix, "", "original", r["filtered"], *stats(raw, regions)]
                )
                if regions:
                    jobs = [(root, regions, s, m) for s in (17, 29, 43) for m in MODES]
                    for sample in pool.map(candidate, jobs):
                        writer.writerow([*prefix, *sample])
                        sys.stdout.flush()
                print(*prefix, file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
