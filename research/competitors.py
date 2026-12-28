"""Compare trusted release pairs. Only disposable copies are modified."""

import argparse
import csv
import shutil
import sys
import tempfile
from pathlib import Path

import bsdiff4
import detools
from detools.apply import read_header_in_place


def compare(label, old, new, work, cache, counts=(4, 8)):
    m, n = old.stat().st_size, new.stat().st_size
    limit = m + n // 100
    if n > limit:
        raise ValueError("growth exceeds budget")
    row = {"project": label, "old": m, "new": n}
    target = new.read_bytes()
    for count in counts:
        for alignment in (4096, 512, 1):
            segment = limit // count // alignment * alignment
            size = segment * count
            if size >= max(m, n):
                break
        else:
            raise ValueError("no padded layout")
        patch = work / f"{count}.det"
        source = Path(f"{cache}.{count}.det") if cache else None
        if source and source.exists():
            patch = source
        else:
            with old.open("rb") as a, new.open("rb") as b, patch.open("xb") as p:
                detools.create_patch(
                    a,
                    b,
                    p,
                    patch_type="in-place",
                    suffix_array_algorithm="sais",
                    memory_size=size,
                    segment_size=segment,
                    minimum_shift_size=segment,
                )
        image = work / "image"
        shutil.copyfile(old, image)
        with image.open("r+b") as f, patch.open("rb") as p:
            if read_header_in_place(p) != ("lzma", size, segment, segment, m, n):
                raise ValueError(f"unexpected {count} segment header")
            p.seek(0)
            f.truncate(size)
            if detools.apply_patch_in_place(f, p) != n or f.seek(0, 2) != size:
                raise ValueError("incorrect image length")
            f.truncate(n)
            f.seek(0)
            if f.read() != target:
                raise ValueError("incorrect reconstruction")
        row[f"segment{count}"] = segment
        row[f"det{count}"] = patch.stat().st_size
        print(label, count, patch.stat().st_size, file=sys.stderr, flush=True)
    source = Path(f"{cache}.patch") if cache else None
    data = old.read_bytes()
    patch = (
        source.read_bytes()
        if source and source.exists()
        else bsdiff4.diff(data, target)
    )
    if bsdiff4.patch(data, patch) != target:
        raise ValueError("incorrect BSDIFF40 reconstruction")
    row["bsdiff40"] = len(patch)
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("label")
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument(
        "--counts", type=int, nargs="+", choices=(4, 8, 16, 32, 64), default=[4, 8]
    )
    parser.add_argument("--cached-prefix", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        row = compare(
            args.label, args.old, args.new, Path(tmp), args.cached_prefix, args.counts
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=list(row), lineterminator="\n")
    writer.writeheader()
    writer.writerow(row)
