"""Replay trusted V3 matches against an immutable original in the same write order."""

import argparse
import csv
import filecmp
import io
import lzma
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from diagnose import blocks, matches, read_var
from orders import verify
from records import export
from reference import B, v


def immutable(raw, groups, stats):
    with raw.open("rb") as f:
        n, _, count = struct.unpack("<III", f.read(12))
        yield struct.pack("<III", n, 0, count)
        prev = 0
        ctrl, diff, lit = bytearray(), bytearray(), bytearray()
        seen = set()
        for i, (k, _, parts) in enumerate(blocks(f, count), 1):
            ctrl += v(k - prev) + v(-1) + v(len(parts))
            prev = k
            source = k * B
            for (off, length), (src, data) in zip(parts, groups[k], strict=True):
                if length != len(data):
                    raise ValueError("match length changed")
                if src < 0:
                    ctrl += v(-length)
                    lit += data
                else:
                    stats["matches"] += 1
                    if off is None:
                        if src // B not in seen:
                            raise ValueError("literal with source still available")
                        stats["lost"] += 1
                        stats["lost_bytes"] += length
                        if src // B < k:
                            stats["lost_lower"] += length
                    elif off < 0:
                        stats["scratch_reads"] += length
                    ctrl += v(length) + v(src - source)
                    source = src + length
                    diff += data
            seen.add(k)
            if i % 64 == 0 or i == count:
                yield v(len(ctrl)) + v(len(diff)) + v(len(lit)) + ctrl + diff + lit
                ctrl.clear()
                diff.clear()
                lit.clear()


def chunks(f, count):
    for start in range(0, count, 64):
        sizes = [read_var(f) for _ in range(3)]
        if min(sizes) < 0:
            raise ValueError("negative section length")
        yield min(64, count - start), [f.read(n) for n in sizes]
    if f.read(1):
        raise ValueError("trailing data")


def reconstruct(patch, old, out):
    source = old.read_bytes()
    with lzma.open(patch, "rb", format=lzma.FORMAT_ALONE) as f, out.open("xb") as dst:
        n, cap, count = struct.unpack("<III", f.read(12))
        if cap or count != (n + B - 1) // B:
            raise ValueError("invalid immutable header")
        seen = set()
        k = 0
        for size, parts in chunks(f, count):
            ctrl, diff, lit = map(io.BytesIO, parts)
            for _ in range(size):
                k += read_var(ctrl)
                if k in seen or not 0 <= k < count or read_var(ctrl) != -1:
                    raise ValueError("unexpected write or save")
                seen.add(k)
                offset = k * B
                block = bytearray()
                for _ in range(read_var(ctrl)):
                    length = read_var(ctrl)
                    if length < 0:
                        block += lit.read(-length)
                    else:
                        offset += read_var(ctrl)
                        if offset < 0 or offset + length > len(source):
                            raise ValueError("invalid source read")
                        base = source[offset : offset + length]
                        residual = diff.read(length)
                        if residual.count(0) == length:
                            block += base
                        else:
                            block.extend(
                                (a + b) & 255
                                for a, b in zip(base, residual, strict=True)
                            )
                        offset += length
                if len(block) != min(B, n - k * B):
                    raise ValueError("incomplete block")
                dst.seek(k * B)
                dst.write(block)
            if any(s.read(1) for s in (ctrl, diff, lit)):
                raise ValueError("unconsumed payload")


def measure(raw, patch, prefix, stats):
    # Use the original grouping for patch bytes. Separate encoders are diagnostic.
    codecs = [lzma.LZMACompressor(format=lzma.FORMAT_ALONE) for _ in range(3)]
    compressed = [0] * 3
    lengths = [0] * 3
    with raw.open("rb") as f, lzma.open(patch, "xb", format=lzma.FORMAT_ALONE) as out:
        header = f.read(12)
        out.write(header)
        for _, parts in chunks(f, struct.unpack("<III", header)[2]):
            out.write(b"".join(v(len(part)) for part in parts))
            for i, part in enumerate(parts):
                out.write(part)
                lengths[i] += len(part)
                compressed[i] += len(codecs[i].compress(part))
    stats[prefix] = patch.stat().st_size
    stats[prefix + "_framing"] = raw.stat().st_size - sum(lengths)
    for i, name in enumerate(("ctrl", "diff", "lit")):
        stats[prefix + "_" + name] = lengths[i]
        stats[prefix + "_" + name + "_lzma"] = compressed[i] + len(codecs[i].flush())


def trial(label, old, new, records, work):
    row = next(
        r
        for r in csv.DictReader(
            Path(__file__).with_name("selection.csv").read_text().splitlines()
        )
        if r["project"] == label
    )
    mode = row["selected"]
    stats = dict.fromkeys(
        ("matches", "lost", "lost_bytes", "lost_lower", "scratch_reads"), 0
    )
    stats = {"project": label, "order": mode, **stats}
    if not records:
        records = work / "records"
        export(old, new, records)
    raw = work / "inplace"
    subprocess.run(["target/release/plan", records, new, raw, mode], check=True)
    ref = work / "immutable"
    with ref.open("xb") as f:
        for group in immutable(raw, matches(records), stats):
            f.write(group)
    for path in (ref, raw):
        patch = path.with_suffix(".v3")
        measure(path, patch, path.name, stats)
        if path == ref:
            out = work / "output"
            reconstruct(patch, old, out)
            if not filecmp.cmp(out, new, shallow=False):
                raise ValueError("immutable output differs")
        else:
            verify(old, new, patch)
    if (
        stats["inplace"] != int(row["adaptive"])
        or stats["inplace_lit"] - stats["immutable_lit"] != stats["lost_bytes"]
    ):
        raise ValueError("baseline or accounting mismatch")
    return stats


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
