"""Compare restricted exact V3 search with the frozen external baseline."""

import argparse
import csv
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from holdout import ROOT, extract
from match_cost import compress, matches, prune
from orders import verify
from records import export


def trial(job):
    pair, a, b, row, cache = job
    name, v1, v2 = pair.split()
    if name != row["project"]:
        raise ValueError(pair)
    if row["status"] != "verified":
        return None
    with tempfile.TemporaryDirectory() as tmp:
        w = Path(tmp)
        old, new, records, orig, filt, patch = [
            w / s for s in ("old", "new", "records", "orig", "filtered", "patch")
        ]
        for line, v, dest in ((a, v1, old), (b, v2, new)):
            extract(line, dest, cache / f"{name}-{v}.whl" if cache else None)
        export(old, new, records)
        subprocess.run(
            ["target/release/plan", records, new, orig, "adaptive"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        with filt.open("xb") as out:
            prune(orig, matches(records), new.read_bytes(), out, Counter())
        baseline = w / "baseline"
        compress(filt, baseline)
        verify(old, new, baseline)
        size = baseline.stat().st_size
        if size != int(row["filtered"]):
            raise ValueError("baseline mismatch")
        fields = subprocess.check_output(
            ["target/release/optimize", orig, filt, patch], text=True
        )
        choices, paths, lower, profile, mask = map(int, fields.split())
        report = verify(old, new, patch)
        scratch = int(report.split("scratch ")[1].split(",")[0])
        upper = patch.stat().st_size
        if not (
            0 <= lower <= upper <= size and scratch == int(row["filtered_scratch"])
        ):
            raise ValueError((name, lower, upper, size, report))
        print(name, size, lower, upper, file=sys.stderr, flush=True)
        return {
            "project": name,
            "choices": choices,
            "paths": paths,
            "lower": lower,
            "upper": upper,
            "baseline": size,
            "profile": profile,
            "mask": mask,
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    subprocess.run(
        ["shasum", "-a", "256", "-c", ROOT / "external.sha256"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    pairs = (ROOT / "external.txt").read_text().splitlines()
    wheels = (ROOT / "external-wheels.txt").read_text().splitlines()
    with (ROOT / "external.csv").open() as f:
        jobs = [
            (p, a, b, r, args.cache)
            for p, a, b, r in zip(
                pairs, wheels[::2], wheels[1::2], csv.DictReader(f), strict=True
            )
        ]
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = [r for r in pool.map(trial, jobs) if r]
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()
