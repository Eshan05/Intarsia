"""Measure the default pyxdelta patch with a separate destination."""

import argparse
import tempfile
from pathlib import Path

import pyxdelta


def measure(old, new, work):
    a, b, p, out = (work / name for name in ("old", "new", "delta", "out"))
    a.symlink_to(old.resolve())
    b.symlink_to(new.resolve())
    pyxdelta.run(str(a), str(b), str(p))
    pyxdelta.decode(str(a), str(p), str(out))
    if out.read_bytes() != new.read_bytes():
        raise ValueError("incorrect xdelta reconstruction")
    return p.stat().st_size


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        print(measure(args.old, args.new, Path(tmp)))
