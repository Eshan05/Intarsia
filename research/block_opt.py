"""Replay the independent single-source block comparison."""

import argparse
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

from holdout import ROOT, extract


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    pairs = (ROOT / "external.txt").read_text().splitlines()
    wheels = (ROOT / "external-wheels.txt").read_text().splitlines()
    with (ROOT / "external.csv").open() as f:
        rows = list(csv.DictReader(f))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        ["project", "available", "relaxed", "optimum", "saves", "filtered_v3"]
    )
    for pair, a, b, r in zip(pairs, wheels[::2], wheels[1::2], rows, strict=True):
        name, v1, v2 = pair.split()
        if name != r["project"]:
            raise ValueError(pair)
        if r["status"] != "verified":
            continue
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp) / "old", Path(tmp) / "new"
            for line, v, file in ((a, v1, old), (b, v2, new)):
                extract(
                    line, file, args.cache / f"{name}-{v}.whl" if args.cache else None
                )
            available = int(r["budget"]) - int(r["growth"])
            lo, opt, saves = map(
                int,
                subprocess.check_output(
                    ["target/release/block_opt", old, new], text=True
                ).split(),
            )
            if (
                lo > opt
                or (available >= 4096 and lo != opt)
                or (available < 4096 and saves)
            ):
                raise ValueError(name)
            writer.writerow([name, available, lo, opt, saves, r["filtered"]])
            sys.stdout.flush()


if __name__ == "__main__":
    main()
