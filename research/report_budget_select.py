"""Compare verified selections with the direct and cumulative seven-rate sweep."""

import csv
import sys
from pathlib import Path

from report_budget import RATES, ROOT, read


def summarize(path):
    reference = read(ROOT / "budget.csv")
    rows = []
    passes = 0
    with path.open() as f:
        data = csv.DictReader(f)
        for name, cells in reference.items():
            last = None
            best = None
            for rate, (_, direct) in cells.items():
                item = next(data)
                r = {k: int(v) for k, v in item.items() if k != "project"}
                best = min(best, direct) if best else direct
                if (item["project"], r["permille"], r["direct"], r["sweep_best"]) != (
                    name,
                    rate,
                    direct,
                    best,
                ):
                    raise ValueError("sweep mismatch")
                if (
                    not 0 <= r["required"] <= r["budget"]
                    or not 1 <= r["passes"] <= 3
                    or r["selected"] <= 0
                ):
                    raise ValueError(name)
                if last and (
                    r["selected"] > last["selected"] or r["passes"] < last["passes"]
                ):
                    raise ValueError("nonmonotone")
                rows.append(r)
                last = r
            passes += last["passes"]
        if next(data, None) is not None:
            raise ValueError("extra results")
    print("passes", passes, "vs", len(rows), "transitions", len(rows) - len(reference))
    print("permille pairs selected direct best gap% smaller/equal/larger vs sweep best")
    for rate in (*RATES, None):
        group = [r for r in rows if rate is None or r["permille"] == rate]
        s, d, b = [
            sum(r[k] for r in group) for k in ("selected", "direct", "sweep_best")
        ]
        gaps = [r["selected"] - r["sweep_best"] for r in group]
        print(
            rate if rate is not None else "all",
            len(group),
            s,
            d,
            b,
            f"{s / b - 1:+.3%}",
            sum(x < 0 for x in gaps),
            gaps.count(0),
            sum(x > 0 for x in gaps),
        )


if __name__ == "__main__":
    summarize(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "budget-select.csv")
