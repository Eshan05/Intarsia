"""Reproduce the holdout, then apply the external comparison protocol."""

import argparse
import csv
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from external import COUNTS, compare, measure
from sequence_holdout import ROOT, trial


def run(job):
    pair, a, b, expected, cache = job
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        row = trial(work, pair, a, b, cache)
        if any(str(row.get(k, "")) != v for k, v in expected.items()):
            raise ValueError(f"holdout drift: {row}")
        if row["status"] == "verified":
            old, new = work / "old", work / "new"
            other = work / "competitors"
            other.mkdir()
            row["xdelta"] = measure(old, new, other)
            row.update(compare(row["project"], old, new, other, None, COUNTS))
        return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    subprocess.run(
        [
            "shasum",
            "-a",
            "256",
            "-c",
            "research/sequence.sha256",
            "research/external.sha256",
            "research/sequence-competitors.sha256",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    pairs = (ROOT / "sequence-holdout.txt").read_text().splitlines()
    wheels = (ROOT / "sequence-wheels.txt").read_text().splitlines()
    with (ROOT / "sequence-holdout.csv").open() as f:
        expected = list(csv.DictReader(f))
    fields = [*expected[0], "xdelta", "bsdiff40"]
    for n in COUNTS:
        fields.extend([f"segment{n}", f"det{n}"])
    writer = csv.DictWriter(sys.stdout, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    jobs = [
        (*item, args.cache)
        for item in zip(pairs, wheels[::2], wheels[1::2], expected, strict=True)
    ]
    with ProcessPoolExecutor(args.jobs) as pool:
        for row in pool.map(run, jobs):
            writer.writerow(row)
            sys.stdout.flush()
