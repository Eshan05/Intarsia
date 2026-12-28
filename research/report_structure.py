"""Summarize paired shuffles. No-op releases are counted only as exclusions."""

import csv
from collections import defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).parent
SEEDS = ("17", "29", "43")
MODES = ("byte", "four", "sixteen", "sixtyfour", "aligned", "shifted")


def load():
    with (ROOT / "external.csv").open() as f:
        refs = {
            r["project"]: r["filtered"]
            for r in csv.DictReader(f)
            if r["status"] == "verified"
        }
    groups = defaultdict(dict)
    with (ROOT / "structure.csv").open() as f:
        for r in csv.DictReader(f):
            g = groups[r["project"]]
            key = r["mode"], r["seed"]
            if key in g:
                raise ValueError("duplicate trial")
            g[key] = r
    if groups.keys() != refs.keys():
        raise ValueError("incomplete comparison")
    for name, g in groups.items():
        base = g["original", ""]
        keys = {("original", "")}
        if int(base["bytes"]):
            keys.update((m, s) for m in MODES for s in SEEDS)
        if g.keys() != keys or base["patch"] != refs[name]:
            raise ValueError(name)
        for r in g.values():
            if (
                r["runs"] != base["runs"]
                or r["bytes"] != base["bytes"]
                or abs(float(r["kt0"]) - float(base["kt0"])) > 0.002
            ):
                raise ValueError("inconsistent support")
    return {n: g for n, g in groups.items() if int(g["original", ""]["bytes"])}


def report(groups):
    n = sum(int(g["original", ""]["bytes"]) for g in groups.values())
    runs = sum(int(g["original", ""]["runs"]) for g in groups.values())
    original = sum(int(g["original", ""]["patch"]) for g in groups.values())
    print(len(groups), "projects", runs, "runs", n, "bytes")
    totals = {}
    for mode in ("original", *MODES):
        rows = [
            [g[mode, s] for g in groups.values()]
            for s in (("",) if mode == "original" else SEEDS)
        ]

        def metric(field, rows=rows):
            return median(sum(float(r[field]) for r in sample) for sample in rows)

        totals[mode] = [sum(int(r["patch"]) for r in sample) for sample in rows]
        print(
            mode,
            totals[mode],
            f"{metric('patch') / original - 1:+.3%}",
            *[round(metric("kt" + str(i)) / n, 3) for i in range(3)],
            *[
                round(100 * metric("repeat" + str(k)) / (n - (k - 1) * runs), 2)
                for k in (8, 32)
            ],
        )
    gaps = [x - y for x, y in zip(totals["shifted"], totals["aligned"], strict=True)]
    print("paired shift minus aligned", gaps, "median", median(gaps))


if __name__ == "__main__":
    groups = load()
    for name, g in groups.items():
        print(
            name,
            g["original", ""]["bytes"],
            [
                int(g["shifted", s]["patch"]) - int(g["aligned", s]["patch"])
                for s in SEEDS
            ],
        )
    report(groups)
    report({n: g for n, g in groups.items() if n != "uvloop"})
