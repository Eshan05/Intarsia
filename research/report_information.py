"""Compare per-release permutation thresholds with verified upper bounds."""

import csv
from pathlib import Path
from statistics import median

ROOT = Path(__file__).parent


def main():
    with (ROOT / "information.csv").open() as f:
        rows = list(csv.DictReader(f))
    with (ROOT / "external.csv").open() as f:
        pairs = [r for r in csv.DictReader(f) if r["status"] == "verified"]
    totals = [0, 0, 0]
    below = 0
    larger = 0
    for r, p in zip(rows, pairs, strict=True):
        if (r["project"], r["baseline"]) != (p["project"], p["filtered"]):
            raise ValueError(r)
        base = int(r["baseline"])
        limit = int(r["floor"])
        samples = [int(r[k]) for k in ("seed17", "seed29", "seed43")]
        below += base < limit
        larger += sum(n > base for n in samples)
        totals = [a + b for a, b in zip(totals, samples, strict=True)]
        print(
            r["project"],
            base,
            limit,
            median(samples),
            f"{median(samples) / base - 1:+.2%}",
        )
    base = sum(int(r["baseline"]) for r in rows)
    print("real below threshold", below, "shuffles larger", larger)
    print(
        "baseline",
        base,
        "shuffled totals",
        totals,
        "median change",
        f"{median(totals) / base - 1:+.2%}",
    )


if __name__ == "__main__":
    main()
