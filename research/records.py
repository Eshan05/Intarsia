"""Export trusted match records or run the Python planner on them."""

import argparse
import lzma
import mmap
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

from reference import B, encode, matches


def export(old, target, path):
    size = old.stat().st_size
    n = target.stat().st_size
    if not 0 < min(size, n) <= max(size, n) < 2**31 or n - size > n // 100:
        raise ValueError("unsupported lengths or growth exceeds budget")
    with path.open("xb") as f:
        f.write(struct.pack("<II", size, n))
        for _, src, data in matches(old, target):
            f.write(struct.pack("<iH", -1 if src is None else src, len(data)))
            f.write(data)


def python(records, target, path):
    with records.open("rb") as f, target.open("rb") as t, path.open("xb") as out:
        data = memoryview(mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ))
        size, n = struct.unpack_from("<II", data)
        groups = {}
        p = 8
        dest = 0
        while p < len(data):
            src, length = struct.unpack_from("<iH", data, p)
            p += 6
            groups.setdefault(dest // B, []).append(
                (None if src == -1 else src, data[p : p + length])
            )
            dest += length
            p += length
        with mmap.mmap(t.fileno(), 0, access=mmap.ACCESS_READ) as new:
            assert dest == len(new) == n
            encode(groups, size, new, (n // 100 - max(0, n - size)) // B, out)


def generate(old, target, patch):
    """Bridge the detools matcher and LZMA encoder to the Rust planner."""
    with tempfile.TemporaryDirectory() as tmp:
        records = Path(tmp) / "matches"
        raw = Path(tmp) / "raw"
        export(old, target, records)
        subprocess.run(["target/release/plan", records, target, raw], check=True)
        with (
            raw.open("rb") as src,
            lzma.open(patch, "xb", format=lzma.FORMAT_ALONE) as out,
        ):
            shutil.copyfileobj(src, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["export", "python", "generate"])
    for name in ("source", "target", "output"):
        parser.add_argument(name, type=Path)
    a = parser.parse_args()
    {"export": export, "python": python, "generate": generate}[a.action](
        a.source, a.target, a.output
    )
