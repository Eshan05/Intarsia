"""Check selector decisions, budgets and recorded filtered V3 baselines."""

import csv
from pathlib import Path
from statistics import median

ROOT = Path(__file__).parent


def main():
    with (ROOT / "external.csv").open() as f:
        baseline = [r for r in csv.DictReader(f) if r["status"] == "verified"]
    with (ROOT / "rate-order.csv").open() as f:
        rows = list(csv.DictReader(f))
    modes = ("baseline", "greedy", "regional")
    for r, ref in zip(rows, baseline, strict=True):
        if r["project"] != ref["project"] or r["baseline"] != ref["filtered"]:
            raise ValueError(r)
        winner = min(modes, key=lambda m: int(r[m]))
        if r["winner"] != winner or r["selected"] != r[winner]:
            raise ValueError(r)
        if any(
            not 0 <= int(r[m + "_scratch"]) <= int(ref["budget"]) - int(ref["growth"])
            for m in modes
        ):
            raise ValueError(r)
        print(r["project"], winner, int(r["baseline"]) - int(r["selected"]))
    largest = max(rows, key=lambda r: int(r["baseline"]))
    for subset in (rows, [r for r in rows if r != largest]):
        base = sum(int(r["baseline"]) for r in subset)
        print(len(subset), "pairs", base)
        for key in ("greedy", "regional", "selected"):
            gains = [int(r["baseline"]) - int(r[key]) for r in subset]
            print(
                key,
                base - sum(gains),
                f"{sum(gains) / base:+.3%}",
                sum(x > 0 for x in gains),
                "wins",
                gains.count(0),
                "ties",
            )
        original = [float(r["prepare_s"]) + float(r["baseline_s"]) for r in subset]
        extra = [
            sum(float(r[m + "_s"]) for m in ("order", "greedy", "regional"))
            for r in subset
        ]
        print(
            "baseline, combined, median extra seconds",
            sum(original),
            sum(original) + sum(extra),
            median(extra),
        )


if __name__ == "__main__":
    main()
