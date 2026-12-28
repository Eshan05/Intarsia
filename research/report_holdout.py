"""Report byte savings and sequential generation costs for the frozen comparison."""

import argparse
import csv
import statistics
import sys
from collections import Counter
from pathlib import Path


def report(rows, manifest="holdout.txt"):
    projects = [
        line.split()[0]
        for line in Path(__file__).with_name(manifest).read_text().splitlines()
    ]
    if [r["project"] for r in rows] != projects:
        raise ValueError("unexpected or incomplete project list")
    print(Counter(r["status"] for r in rows))
    good = [r for r in rows if r["status"] == "verified"]
    fixed = weighted = 0
    savings = {}
    for row in good:
        base = min(int(row["forward"]), int(row["reverse"]))
        size = int(row["weighted"])
        fixed += base
        weighted += size
        savings[row["project"]] = 100 * (base - size) / base
        print(
            row["project"], base, size, base - size, round(savings[row["project"]], 3)
        )
    print("total", fixed, weighted, fixed - weighted, 100 * (fixed - weighted) / fixed)
    print(
        "median",
        statistics.median(savings.values()),
        "worst",
        min(savings.items(), key=lambda entry: entry[1]),
    )
    print(
        "wins",
        sum(p > 0 for p in savings.values()),
        "ties",
        sum(p == 0 for p in savings.values()),
    )
    match = sum(float(r["match_s"]) for r in good)
    times = {
        k: sum(float(r[k + "_s"]) for r in good)
        for k in ("forward", "reverse", "weighted")
    }
    print("matching and export", match, "encodes", times)
    print(
        "generation seconds",
        match + times["forward"] + times["reverse"],
        match + times["weighted"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--large", action="store_true")
    args = parser.parse_args()
    report(
        list(csv.DictReader(sys.stdin)), "large.txt" if args.large else "holdout.txt"
    )
