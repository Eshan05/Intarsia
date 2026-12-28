"""Compare sequence prices with the filtered adaptive V3 baseline."""

import argparse
import csv
import io
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

from diagnose import blocks
from information import ROOT, B, prepare, spans, verify
from match_cost import choose, compress, encode, pack


def propose(raw, target, sequence=True):
    stream = io.BytesIO(raw)
    header = stream.read(12)
    count = struct.unpack("<III", header)[2]
    ranges = iter(spans(raw))
    rows = []
    model = bytearray()
    prev = 0
    for i, (k, slot, ops) in enumerate(blocks(stream, count)):
        if i % 64 == 0:
            diff = next(ranges)[0]
            cursor = diff.start
            model += struct.pack("<q", min(64, count - i))
        pos = k * B
        model += struct.pack("<qq", pos, len(ops))
        parts = []
        for off, n in ops:
            data = target[pos : pos + n]
            model += struct.pack("<qq", -(1 << 63) if off is None else off, n) + data
            if off is not None:
                data = raw[cursor : cursor + n]
                model += data
                cursor += n
            parts.append((off, data))
            pos += n
        rows.append((k - prev, slot, k * B, parts))
        prev = k
        if (i % 64 == 63 or i + 1 == count) and cursor != diff.stop:
            raise ValueError("residual length mismatch")
    mask = iter(
        subprocess.check_output(["target/release/sequence"], input=model)
        if sequence
        else []
    )
    gated = bytearray(header)
    chunks = iter(spans(raw))
    start = 12
    result = bytearray(header)
    dropped = 0
    for i, (delta, slot, dest, parts) in enumerate(rows):
        if i % 64 == 0:
            buffers = [bytearray() for _ in range(3)]
        keep = (
            {j for j in range(len(parts)) if next(mask)}
            if sequence
            else choose(dest, parts, target)
        )
        dropped += sum(off is not None for off, _ in parts) - len(keep)
        encode(buffers, delta, slot, dest, parts, target, keep)
        if i % 64 == 63 or i + 1 == count:
            candidate = pack(buffers)
            result += candidate
            stop = next(chunks)[1].stop
            original = raw[start:stop]
            gated += min((original, candidate), key=lambda x: len(zlib.compress(x, 1)))
            start = stop
    if next(mask, None) is not None:
        raise ValueError("trailing decisions")
    return result, dropped, gated


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(
        [
            "project",
            "baseline",
            "sequence",
            "dropped",
            "selection_s",
            "compression_s",
            "sequence_gated",
            "fragment_ungated",
        ]
    )
    wheels = (ROOT / "external-wheels.txt").read_text().splitlines()
    pairs = (ROOT / "external.txt").read_text().splitlines()
    with (ROOT / "external.csv").open() as f:
        for pair, a, b, r in zip(
            pairs, wheels[::2], wheels[1::2], csv.DictReader(f), strict=True
        ):
            if r["status"] != "verified":
                continue
            name, v1, v2 = pair.split()
            with tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                root = args.fixtures / name if args.fixtures else work
                if not args.fixtures:
                    prepare(root, name, v1, v2, a, b, args.cache)
                old, new = root / "old", root / "new"
                base = root / "baseline.v3"
                if name != r["project"] or base.stat().st_size != int(r["filtered"]):
                    raise ValueError("baseline drift")
                verify(old, new, base)
                start = time.perf_counter()
                data, dropped, gated = propose(
                    (root / "raw").read_bytes(), new.read_bytes()
                )
                if data[:12] != (root / "filtered").read_bytes()[:12]:
                    raise ValueError("schedule header drift")
                raw = work / "proposal"
                raw.write_bytes(data)
                elapsed = round(time.perf_counter() - start, 4)
                patch = work / "proposal.v3"
                duration = compress(raw, patch)
                result = verify(old, new, patch)
                fragment, _, control = propose(
                    (root / "raw").read_bytes(), new.read_bytes(), False
                )
                if control != (root / "filtered").read_bytes():
                    raise ValueError("filter mismatch")
                sizes = []
                for label, variant in (("gated", gated), ("fragment", fragment)):
                    raw.write_bytes(variant)
                    other = work / (label + ".v3")
                    compress(raw, other)
                    verify(old, new, other)
                    sizes.append(other.stat().st_size)
                print(name, result, file=sys.stderr, flush=True)
                w.writerow(
                    [
                        name,
                        r["filtered"],
                        patch.stat().st_size,
                        dropped,
                        elapsed,
                        duration,
                        *sizes,
                    ]
                )
                sys.stdout.flush()


if __name__ == "__main__":
    main()
