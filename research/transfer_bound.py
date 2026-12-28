"""Audit LZMA assumptions, compute byte floors and verify feasible V3 patches."""

import argparse
import csv
import lzma
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from holdout import ROOT, extract
from orders import verify
from records import export
from reference import B, emit


def assumptions():
    # Before normalization, either interval has width >= 8192*31.
    p = 31 * 8192
    q = 2048 * 8193
    if not (2 * (q - p) ** 46 < q**46 and p * 256 >= 2**24):
        raise ValueError("invalid range bound")
    for probability in range(31, 2018):
        if (
            probability - (probability >> 5) < 31
            or probability + ((2048 - probability) >> 5) > 2017
        ):
            raise ValueError("invalid probability invariant")


def measure(name, w):
    old, new, records, patch = [w / s for s in ("old", "new", "records", "baseline.v3")]
    verify(old, new, patch)
    values = subprocess.check_output(
        ["target/release/transfer_bound", records, new], text=True
    )
    raw, k3, k4, universal, fixed = map(int, values.split())
    upper = patch.stat().st_size
    decoded = lzma.decompress(patch.read_bytes(), format=lzma.FORMAT_ALONE)
    if not (raw <= len(decoded) and 18 <= universal <= fixed <= upper):
        raise ValueError(name)
    return [name, new.stat().st_size, raw, k3, k4, universal, fixed, upper]


def control(w, blocks):
    # A single changed byte, with one read per block and no scratch.
    n = blocks * B
    old = bytes(n)
    target = bytearray(old)
    target[n // 2] = 1
    (w / "old").write_bytes(old)
    (w / "new").write_bytes(target)
    steps = []
    with (w / "records").open("wb") as rec:
        rec.write(struct.pack("<II", n, n))
        for i in range(blocks):
            residual = target[i * B : (i + 1) * B]
            steps.append((i, [(i * B, residual)]))
            rec.write(struct.pack("<iH", i * B, B) + residual)
    with lzma.open(w / "baseline.v3", "wb", format=lzma.FORMAT_ALONE) as out:
        for group in emit(target, 0, steps, set(), {}):
            out.write(group)
    return measure(f"one-byte-{blocks}", w)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--fixtures",
        type=Path,
        help="trusted per-project directories from relocate.prepare",
    )
    parser.add_argument("--cache", type=Path, help="optional pinned wheel cache")
    args = parser.parse_args()
    assumptions()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "project",
            "target",
            "raw_min",
            "triples",
            "quads",
            "universal",
            "fixed",
            "verified",
        ]
    )
    pairs = (ROOT / "external.txt").read_text().splitlines()
    wheels = (ROOT / "external-wheels.txt").read_text().splitlines()
    with (ROOT / "external.csv").open() as f:
        for pair, a, b, r in zip(
            pairs, wheels[::2], wheels[1::2], csv.DictReader(f), strict=True
        ):
            name, v1, v2 = pair.split()
            if r["project"] != name:
                raise ValueError(pair)
            if r["status"] != "verified":
                continue
            with tempfile.TemporaryDirectory() as tmp:
                w = Path(tmp)
                if args.fixtures:
                    w = args.fixtures / name
                else:
                    from collections import Counter

                    from match_cost import compress, matches, prune

                    for key, line, v in [("old", a, v1), ("new", b, v2)]:
                        extract(
                            line,
                            w / key,
                            args.cache / f"{name}-{v}.whl" if args.cache else None,
                        )
                    export(w / "old", w / "new", w / "records")
                    subprocess.run(
                        [
                            "target/release/plan",
                            w / "records",
                            w / "new",
                            w / "raw",
                            "adaptive",
                        ],
                        check=True,
                        stdout=subprocess.DEVNULL,
                    )
                    with (w / "filtered").open("xb") as out:
                        prune(
                            w / "raw",
                            matches(w / "records"),
                            (w / "new").read_bytes(),
                            out,
                            Counter(),
                        )
                    compress(w / "filtered", w / "baseline.v3")
                row = measure(name, w)
                if row[-1] != int(r["filtered"]):
                    raise ValueError("baseline drift")
                writer.writerow(row)
    with tempfile.TemporaryDirectory() as tmp:
        for blocks in (16, 256, 4096):
            writer.writerow(control(Path(tmp), blocks))


if __name__ == "__main__":
    main()
