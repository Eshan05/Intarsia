"""Validate published selector rows and paired serial measurements."""

import argparse
import csv
from collections import Counter
from math import isfinite
from pathlib import Path
from statistics import median

from second_order import summary

ROOT = Path(__file__).parent
ORDERS = {"w1", "w16", "forward", "reverse"}


def read(manifest, results):
    with manifest.open() as inputs, results.open() as file:
        rows = list(csv.DictReader(file))
        for pair, r in zip(csv.reader(inputs, delimiter="\t"), rows, strict=True):
            name, platform, _, _, a, b = pair
            if [r[k] for k in ("project", "platform", "old", "new")] != pair[:4]:
                raise ValueError("release pair or order changed")
            if "missing" in (a, b):
                expected = "missing"
            else:
                m, n = int(a.split()[-1]), int(b.split()[-1])
                growth, limit = max(0, n - m), n // 100
                if [int(r[k]) for k in ("target", "growth", "limit")] != [
                    n,
                    growth,
                    limit,
                ]:
                    raise ValueError(f"{name} {platform}: storage mismatch")
                expected = "infeasible" if growth > limit else "verified"
                if m == n and r["status"] == "unchanged":
                    expected = "unchanged"
            if r["status"] != expected:
                raise ValueError(f"{name} {platform}: incorrect status")
            if expected != "verified":
                if any(
                    r[k]
                    for k in (
                        "fast",
                        "second_chain",
                        "chosen",
                        "scratch",
                        "fast_scratch",
                    )
                ):
                    raise ValueError("unexpected measurements")
                continue
            fast, chosen = int(r["fast"]), int(r["chosen"])
            if (
                r["first_order"] not in ORDERS
                or r["second_order"] not in ORDERS | {""}
                or bool(r["second_order"]) != bool(r["second_chain"])
                or r["first_order"] == r["second_order"]
            ):
                raise ValueError("inconsistent second order")
            if not 0 < chosen == min(fast, int(r["second_chain"] or fast)):
                raise ValueError("wrong winner")
            if chosen == fast and r["scratch"] != r["fast_scratch"]:
                raise ValueError("unchanged patch used different scratch")
            for k in ("scratch", "fast_scratch"):
                if int(r[k]) % 4096 or not 0 <= int(r[k]) <= limit - growth:
                    raise ValueError("invalid scratch length")
    return rows


def timing(rows, path):
    modes = {"fast": [], "two": []}
    peaks = {"fast": [0, 0], "two": [0, 0]}
    with path.open() as file:
        costs = csv.DictReader(file)
        for i, row in enumerate(rows):
            for mode in ("two", "fast") if i % 2 else ("fast", "two"):
                entry = next(costs, None)
                if (
                    not entry
                    or entry["mode"] != mode
                    or any(entry[k] != row[k] for k in ("project", "platform"))
                ):
                    raise ValueError("missing or misordered timing")
                seconds = float(entry["seconds"])
                if not isfinite(seconds) or seconds <= 0:
                    raise ValueError("invalid elapsed time")
                modes[mode].append(seconds)
                for j, field in enumerate(("python_peak_bytes", "largest_child_bytes")):
                    if int(entry[field]) <= 0:
                        raise ValueError("invalid memory measurement")
                    peaks[mode][j] = max(peaks[mode][j], int(entry[field]))
        if next(costs, None) is not None:
            raise ValueError("extra timing")
    fast, two = modes.values()
    print("maximum per-process RSS in bytes [Python, child]", peaks)
    print(
        "seconds",
        round(sum(fast), 3),
        round(sum(two), 3),
        "pooled increase %",
        100 * (sum(two) / sum(fast) - 1),
        "median paired increase %",
        median(100 * (b / a - 1) for a, b in zip(fast, two, strict=True)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "second-order.csv")
    parser.add_argument("--timing", type=Path, default=ROOT / "second-order-timing.csv")
    args = parser.parse_args()
    rows = read(ROOT / "second-order.tsv", args.results)
    print(dict(Counter(r["status"] for r in rows)))
    summary(rows)
    eligible = [r for r in rows if r["status"] == "verified"]
    print("eligible projects", len({r["project"] for r in eligible}))
    print("changed scratch", sum(r["scratch"] != r["fast_scratch"] for r in eligible))
    timing(eligible, args.timing)
