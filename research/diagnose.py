"""Compare V3 schedules with the same literal ranges. Trusted local streams only."""

import argparse
import lzma
import struct
import subprocess
import tempfile
import zlib
from collections import Counter
from pathlib import Path

from orders import verify
from records import export
from reference import B, v, weighted


def read_var(f):
    x = 0
    for shift in range(0, 32, 7):
        b = f.read(1)[0]
        x |= (b & 127) << shift
        if b < 128:
            return (x >> 1) ^ -(x & 1)
    raise ValueError("invalid V3 integer")


def blocks(f, count):
    """Decode one control group at a time. Payload comes from the shared matches."""
    k = 0
    for start in range(0, count, 64):
        control, diff, lit = (read_var(f) for _ in range(3))
        end = f.tell() + control
        for _ in range(min(64, count - start)):
            k += read_var(f)
            slot = read_var(f)
            source = k * B
            parts = []
            for _ in range(read_var(f)):
                size = read_var(f)
                if size > 0:
                    source += read_var(f)
                    parts.append((source, size))
                    source += size
                else:
                    parts.append((None, -size))
            yield k, slot, parts
        if f.tell() != end:
            raise ValueError("control length mismatch")
        f.seek(diff + lit, 1)


def matches(path):
    data = memoryview(path.read_bytes())
    groups = {}
    p = 8
    dest = 0
    while p < len(data):
        src, length = struct.unpack_from("<iH", data, p)
        p += 6
        groups.setdefault(dest // B, []).append((src, data[p : p + length]))
        p += length
        dest += length
    return groups


def analyze(raw, groups):
    seen = set()
    order = []
    literals = set()
    stats = Counter()
    with raw.open("rb") as f:
        _, cap, count = struct.unpack("<III", f.read(12))
        stats["slots"] = cap // B
        for k, slot, parts in blocks(f, count):
            order.append(k)
            stats["saves"] += slot >= 0
            pos = k * B
            for (off, size), (src, data) in zip(parts, groups[k], strict=True):
                if size != len(data):
                    raise ValueError("match boundaries differ")
                if off is None:
                    literals.add(pos)
                    if src < 0:
                        stats["original_literals"] += size
                    elif src // B in seen:
                        stats["fallback_literals"] += size
                        stats["fallback_from_lower_offsets"] += size if src < pos else 0
                    else:
                        raise ValueError("unexpected literal")
                elif off < 0:
                    stats["scratch_reads"] += size
                pos += size
            seen.add(k)
    stats["width"] = next(
        (w for w in (1, 16) if list(weighted(groups, w)) == order), None
    )
    return literals, dict(stats)


def rewrite(raw, target, groups, forced):
    """Keep Rust's slot assignments and write order. Only drop reads, never add one."""
    with raw.open("rb") as f:
        header = f.read(12)
        yield header
        count = struct.unpack("<III", header)[2]
        prev = 0
        ctrl, diff, lit = bytearray(), bytearray(), bytearray()
        for i, (k, slot, parts) in enumerate(blocks(f, count), 1):
            ctrl += v(k - prev) + v(slot) + v(len(parts))
            prev = k
            pos = base = k * B
            for (off, size), (_, data) in zip(parts, groups[k], strict=True):
                if off is None or pos in forced:
                    ctrl += v(-size)
                    lit += target[pos : pos + size]
                else:
                    ctrl += v(size) + v(off - base)
                    base = off + size
                    diff += data
                pos += size
            if i % 64 == 0 or i == count:
                yield v(len(ctrl)) + v(len(diff)) + v(len(lit)) + ctrl + diff + lit
                ctrl.clear()
                diff.clear()
                lit.clear()


def diagnose(work, old, new, records):
    groups = matches(records)
    target = new.read_bytes()
    forced = set()
    modes = ("weighted", "reverse", "forward")
    for mode in modes:
        raw = work / mode
        subprocess.run(["target/release/plan", records, new, raw, mode], check=True)
        literals, stats = analyze(raw, groups)
        if mode != "forward":
            forced.update(literals)
        print(mode, stats, flush=True)
    for mode in modes:
        raw = work / mode
        for shared in (False, True) if mode != "forward" else (False,):
            proxy = zlib.compressobj(1)
            size = 0
            patch = work / f"{mode}-{shared}.v3"
            with (
                raw.open("rb") as original,
                lzma.open(patch, "xb", format=lzma.FORMAT_ALONE) as out,
            ):
                for block in rewrite(raw, target, groups, forced if shared else set()):
                    if not shared and original.read(len(block)) != block:
                        raise ValueError("unaltered stream differs from Rust")
                    size += len(proxy.compress(block))
                    out.write(block)
                if not shared and original.read(1):
                    raise ValueError("incomplete stream")
            print(
                mode,
                "shared" if shared else "original",
                size + len(proxy.flush()),
                patch.stat().st_size,
                verify(old, new, patch),
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("old", "new"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--records", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        records = args.records or work / "matches"
        if not args.records:
            export(args.old, args.new, records)
        diagnose(work, args.old, args.new, records)
