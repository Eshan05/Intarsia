"""Validate and summarize the streamed deployment trials using the standard library."""

import csv
import math
import sys
from itertools import product
from pathlib import Path
from statistics import median

ROOT = Path(__file__).parent
PROJECTS = ("frozenlist", "asyncpg", "kiwisolver")
TOOLS = ("sequence", "detools")
RATES = (2, 20, 0)


def read(path):
    with (ROOT / "sequence-competitors.csv").open() as f:
        refs = {r["project"]: r for r in csv.DictReader(f)}
    trials = {}
    generated = {}
    with path.open() as f:
        for r in csv.DictReader(f):
            name, tool = r["project"], r["tool"]
            rate = int(r["mbps"])
            key = (name, tool, rate, int(r["repeat"]))
            ref = refs[name]
            count = min((4, 8, 16, 32, 64), key=lambda k: int(ref[f"det{k}"]))
            if tool == "sequence":
                n = int(ref["sequence"])
                storage = int(ref["growth"]) + int(ref["scratch"])
            else:
                n = int(ref[f"det{count}"])
                storage = count * int(ref[f"segment{count}"]) - int(ref["old"])
            if (n, storage) != (
                int(r["bytes"]),
                int(r["extra"]),
            ) or not 0 <= storage <= int(ref["budget"]):
                raise ValueError(key)
            times = {
                k: float(r[k])
                for k in ("send_s", "completion_s", "generation_s", "rss_mib")
            }
            if not all(math.isfinite(x) and x > 0 for x in times.values()):
                raise ValueError(key)
            if times["completion_s"] < times["send_s"] or (
                rate and times["send_s"] + 0.000002 < n * 8 / (rate * 1e6)
            ):
                raise ValueError("timing or pacing violation")
            if (
                key in trials
                or generated.setdefault((name, tool), times["generation_s"])
                != times["generation_s"]
            ):
                raise ValueError("duplicated run or generation mismatch")
            trials[key] = times
    if set(trials) != set(product(PROJECTS, TOOLS, RATES, (1, 2, 3))):
        raise ValueError("incomplete trial matrix")
    return trials


def summarize(trials):
    for name in PROJECTS:
        gen = [trials[name, t, 2, 1]["generation_s"] for t in TOOLS]
        rss = [
            max(r["rss_mib"] for k, r in trials.items() if k[:2] == (name, t))
            for t in TOOLS
        ]
        print(name, "generation s", *gen, "peak RSS MiB", *rss)
        for rate in RATES:
            a, b = [
                median(trials[name, t, rate, i]["completion_s"] for i in (1, 2, 3))
                for t in TOOLS
            ]
            # Hypothetical serial distribution with generation once and no overlap.
            crossover = (
                max(1, math.ceil((gen[0] - gen[1]) / (b - a))) if b > a else None
            )
            print(
                rate,
                round(a, 6),
                round(b, 6),
                f"{1 - a / b:+.2%}",
                "one-off",
                round(gen[0] + a, 3),
                round(gen[1] + b, 3),
                "serial crossover",
                crossover,
            )


if __name__ == "__main__":
    summarize(read(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "deploy.csv"))
