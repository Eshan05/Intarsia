"""Check carry and selector results against the same frozen release pairs."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import median

from report_overhead import ROOT, load
from report_second_order import read as read_orders


def compare(carry, selection, second):
    orders = read_orders(ROOT / "carry-holdout.tsv", second)
    eligible = []
    for row, known in zip(load(carry), orders, strict=True):
        if any(
            row[k] != known[k]
            for k in (
                "project",
                "platform",
                "old",
                "new",
                "status",
                "target",
                "growth",
                "limit",
            )
        ):
            raise ValueError("inconsistent carry cohort")
        if row["status"] != "verified":
            if any(row[k] for k in ("scratch", "baseline", "chain")):
                raise ValueError("measurements for an excluded pair")
            continue
        if row["scratch"] != known["fast_scratch"]:
            raise ValueError("inconsistent scratch usage")
        eligible.append(row | {"fast": known["fast"], "chosen": known["chosen"]})

    for row, first in zip(eligible, load(selection), strict=True):
        if any(
            row[k] != first[k] for k in ("project", "platform", "baseline", "chain")
        ):
            raise ValueError("selector candidates differ from carry study")
        sizes = {key: int(first[key]) for key in ("legacy", "baseline", "chain")}
        winner = min(sizes, key=sizes.get)
        if (
            sizes[winner] <= 0
            or first["selected"] != winner
            or int(first["bytes"]) != sizes[winner]
            or row["fast"] != first["bytes"]
        ):
            raise ValueError("inconsistent first-order winner")
        row.update(legacy=first["legacy"], selected=winner)
    return eligible, Counter(row["status"] for row in orders)


def report(rows, statuses):
    print(dict(statuses), len({r["project"] for r in rows}), "eligible projects")
    for platform in ("mac", "linux", "total"):
        group = [r for r in rows if platform == "total" or platform == r["platform"]]
        original = sum(int(r["baseline"]) for r in group)
        chain = sum(int(r["chain"]) for r in group)
        saved = [1 - int(r["chain"]) / int(r["baseline"]) for r in group]
        wins, ties = sum(v > 0 for v in saved), saved.count(0)
        print(
            platform,
            f"{wins}/{ties}/{len(group) - wins - ties} smaller/tied/larger",
            f"{original:,} to {chain:,} B, saved {original - chain:,} B",
            f"({1 - chain / original:.2%} pooled, {median(saved):.2%} median)",
        )
    largest = max(rows, key=lambda r: int(r["baseline"]))
    others = [r for r in rows if r is not largest]
    base = sum(int(r["baseline"]) for r in others)
    print(
        "Excluding",
        largest["project"],
        largest["platform"],
        f"{1 - sum(int(r['chain']) for r in others) / base:.2%}",
    )
    legacy, fast, chosen = (
        sum(int(r[k]) for r in rows) for k in ("legacy", "fast", "chosen")
    )
    print(
        "First order",
        dict(Counter(r["selected"] for r in rows)),
        f"{fast:,} B, {1 - fast / legacy:.2%} below {legacy:,} B",
    )
    print("Two orders", f"{chosen:,} B, saved a further {fast - chosen:,} B")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--carry", type=Path, default=ROOT / "carry-holdout.csv")
    parser.add_argument("--selection", type=Path, default=ROOT / "selection-carry.csv")
    parser.add_argument("--second", type=Path, default=ROOT / "second-order-known.csv")
    args = parser.parse_args()
    report(*compare(args.carry, args.selection, args.second))
