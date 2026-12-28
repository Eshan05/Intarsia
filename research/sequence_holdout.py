"""Replay frozen group acceptance for both scorers on new projects."""

import argparse
import csv
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from statistics import median

from holdout import ROOT, extract
from match_cost import compress, matches, prune
from orders import verify
from records import export
from sequence import propose


def trial(work, pair, a, b, cache):
    name, v1, v2 = pair.split()
    row = {"project": name, "status": "missing"}
    if a == b == "missing":
        return row
    old, new = work / "old", work / "new"
    for line, v, path in ((a, v1, old), (b, v2, new)):
        extract(line, path, cache / f"{name}-{v}.whl" if cache else None)
        with path.open("rb") as f:
            if f.read(4) != b"\x7fELF":
                raise ValueError("expected ELF")
    m, n = old.stat().st_size, new.stat().st_size
    row.update(old=m, new=n, growth=max(0, n - m), budget=n // 100)
    if row["growth"] > row["budget"]:
        return dict(row, status="infeasible")
    target = new.read_bytes()
    if old.read_bytes() == target:
        return dict(row, status="unchanged")
    records, raw, baseline, sequence = [
        work / x for x in ("records", "raw", "baseline", "sequence")
    ]
    export(old, new, records)
    subprocess.run(
        ["target/release/plan", records, new, raw, "adaptive"],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    with baseline.open("xb") as f:
        prune(raw, matches(records), target, f, Counter())
    _, _, candidate = propose(raw.read_bytes(), target)
    sequence.write_bytes(candidate)
    for path in (baseline, sequence):
        patch = path.with_suffix(".v3")
        compress(path, patch)
        report = verify(old, new, patch)
        scratch = int(report.split("scratch ")[1].split(",")[0])
        if scratch + row["growth"] > row["budget"] or scratch != row.setdefault(
            "scratch", scratch
        ):
            raise ValueError(report)
        row[path.name] = patch.stat().st_size
    return dict(row, status="verified")


def summary(rows):
    eligible = [r for r in rows if r["status"] == "verified"]
    print(Counter(r["status"] for r in rows), file=sys.stderr)
    if not eligible:
        return
    largest = max(eligible, key=lambda r: int(r["baseline"]))
    for sample in (eligible, [r for r in eligible if r is not largest]):
        if not sample:
            continue
        a, b = ([int(r[key]) for r in sample] for key in ("baseline", "sequence"))
        gains = [1 - y / x for x, y in zip(a, b, strict=True)]
        print(
            len(sample),
            sum(a),
            sum(b),
            f"saved {1 - sum(b) / sum(a):.3%}, median {median(gains):.3%}",
            sum(g > 0 for g in gains),
            gains.count(0),
            sum(g < 0 for g in gains),
            file=sys.stderr,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path)
    p.add_argument("--report", type=Path)
    args = p.parse_args()
    if args.report:
        with args.report.open() as f:
            summary(list(csv.DictReader(f)))
        sys.exit()
    subprocess.run(
        ["shasum", "-a", "256", "-c", "research/sequence.sha256"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    pairs = (ROOT / "sequence-holdout.txt").read_text().splitlines()
    wheels = (ROOT / "sequence-wheels.txt").read_text().splitlines()
    writer = csv.DictWriter(
        sys.stdout,
        fieldnames=[
            "project",
            "status",
            "old",
            "new",
            "growth",
            "budget",
            "scratch",
            "baseline",
            "sequence",
        ],
    )
    writer.writeheader()
    rows = []
    for pair, a, b in zip(pairs, wheels[::2], wheels[1::2], strict=True):
        with tempfile.TemporaryDirectory() as tmp:
            row = trial(Path(tmp), pair, a, b, args.cache)
            rows.append(row)
            writer.writerow(row)
            sys.stdout.flush()
    summary(rows)
