"""Check all budget cells and compute the observed storage-transfer frontier."""

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).parent
RATES = (0, 1, 5, 10, 20, 50, 100)


def read(path):
    groups = {}
    with (ROOT / "sequence-holdout.csv").open() as f, path.open() as g:
        rows = csv.DictReader(g)
        for ref in csv.DictReader(f):
            name = ref["project"]
            cells = {}
            for rate in RATES:
                row = next(rows)
                if row["project"] != name or int(row["permille"]) != rate:
                    raise ValueError("unexpected project or budget")
                status = ref["status"]
                if status != "missing":
                    n = int(ref["new"])
                    growth = max(0, n - int(ref["old"]))
                    budget = n * rate // 1000
                    if (int(row["growth"]), int(row["budget"])) != (growth, budget):
                        raise ValueError(name)
                    if status != "unchanged":
                        status = "infeasible" if growth > budget else "verified"
                if status != row["status"]:
                    raise ValueError(name)
                if status != "verified":
                    if any(row[k] for k in ("cap", "scratch", "patch", "order")):
                        raise ValueError("unexpected result")
                    continue
                cap = int(row["cap"])
                scratch = int(row["scratch"])
                size = int(row["patch"])
                if (
                    cap != (budget - growth) // 4096 * 4096
                    or not 0 <= scratch <= cap
                    or size <= 0
                ):
                    raise ValueError(name)
                if rate == 10 and (row["patch"], row["scratch"]) != (
                    ref["sequence"],
                    ref["scratch"],
                ):
                    raise ValueError("1% drift")
                cells[rate] = (growth + cap, size)
            if cells:
                groups[name] = cells
        if next(rows, None) is not None:
            raise ValueError("trailing row")
    return groups


def frontier(cells):
    best = None
    for need, size in sorted(set(cells.values())):
        if best is None or size < best:
            yield need, size
            best = size


def total(cells, rate):
    return sum(c[rate][1] for c in cells)


def best_total(cells, rate):
    return sum(min(size for k, (_, size) in c.items() if k <= rate) for c in cells)


def summary(groups):
    print("verified", sum(map(len, groups.values())))
    for start in (0, 10):
        sample = [c for c in groups.values() if start in c]
        print("fixed cohort", len(sample), "from", start, "per mille")
        print("permille eligible direct best_available savings_vs_start")
        for rate in RATES:
            if rate >= start:
                print(
                    rate,
                    sum(rate in c for c in groups.values()),
                    total(sample, rate),
                    best_total(sample, rate),
                    f"{1 - total(sample, rate) / total(sample, start):.3%}",
                )
    print("project: declared bytes incl growth / patch bytes")
    for name, c in groups.items():
        print(name, " ".join(f"{n}/{s}" for n, s in frontier(c)))


if __name__ == "__main__":
    summary(read(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "budget.csv"))
