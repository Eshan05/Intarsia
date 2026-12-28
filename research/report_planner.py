"""Recompute planner medians and check patch identities against the pipeline runs."""

import argparse
import json
import math
import re
from pathlib import Path
from statistics import median

from report_overhead import ROOT, load

TRIALS = ("rust", "python", "python", "rust", "rust", "python")


def verification(line):
    match = re.fullmatch(
        r"verified (\d+) bytes, scratch (\d+), growth (\d+), budget (\d+)", line
    )
    if not match:
        raise ValueError(f"missing verification record: {line}")
    target, scratch, growth, budget = map(int, match.groups())
    if not target or target // 100 != budget or scratch + growth > budget:
        raise ValueError(f"invalid allowance: {line}")
    return target, scratch, growth, budget


def orders(path):
    selected = {
        row["project"]: row
        for row in load(ROOT / "selection.csv")
        if row["group"] == "development"
    }
    storage = {}
    costs = {}
    for line in path.read_text().splitlines():
        name, mode, size, digest, status = line.split(" ", 4)
        record = verification(status)
        if (
            name not in selected
            or mode not in ("forward", "reverse", "weighted")
            or size != selected[name][mode]
            or not re.fullmatch("[0-9a-f]{64}", digest)
        ):
            raise ValueError(f"unexpected order result for {name} {mode}")
        if record != storage.setdefault(name, record):
            raise ValueError(f"inconsistent storage for {name}")
        key = name, mode
        if key in costs:
            raise ValueError(f"duplicate order for {name}")
        costs[key] = int(size)
    if not selected or len(costs) != 3 * len(selected):
        raise ValueError("incomplete order comparison")
    weighted = sum(costs[name, "weighted"] for name in selected)
    fixed = sum(
        min(costs[name, "forward"], costs[name, "reverse"]) for name in selected
    )
    return weighted, fixed


def medians(path):
    hashes = {}
    for line in (ROOT / "pipeline.jsonl").read_text().splitlines():
        row = json.loads(line)
        key = row["pair"], row["pipeline"]
        identity = row["patch_bytes"], row["sha256"]
        if hashes.setdefault(key, identity) != identity:
            raise ValueError(f"inconsistent pipeline patches for {key}")
    lines = iter(path.read_text().splitlines())
    results = {}
    for heading in lines:
        if not re.fullmatch(r"\[[a-z0-9.-]+\]", heading):
            raise ValueError(f"expected a project heading, got {heading}")
        name = heading[1:-1]
        if name in results:
            raise ValueError(f"duplicate samples for {name}")
        samples = {"rust": [], "python": []}
        for mode in TRIALS:
            label, seconds, peak = next(lines, "").split()
            sample = float(seconds), float(peak)
            if label != mode or not all(math.isfinite(x) and x > 0 for x in sample):
                raise ValueError(f"invalid planner trial for {name}")
            samples[mode].append(sample)
        results[name] = {}
        measurements = []
        for mode, trials in samples.items():
            measurements.append(verification(next(lines, "")))
            summary = next(lines, "")
            prefix = f"{mode} median seconds, median peak MiB, bytes, sha256 "
            if not summary.startswith(prefix):
                raise ValueError(f"missing {mode} summary for {name}")
            wall, rss, size, digest = summary[len(prefix) :].split()
            time, peak = map(median, zip(*trials, strict=True))
            if (time, peak) != (float(wall), float(rss)):
                raise ValueError(f"incorrect median for {name} {mode}")
            if hashes.get((name, mode)) != (int(size), digest):
                raise ValueError(f"patch differs from pipeline for {name} {mode}")
            results[name][mode] = time * 1000, peak, int(size)
        if measurements[0] != measurements[1]:
            raise ValueError(f"inconsistent planner storage for {name}")
    if not results:
        raise ValueError("no planner samples")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--planner", type=Path, default=ROOT / "planner.txt")
    parser.add_argument("--orders", type=Path, default=ROOT / "orders.txt")
    args = parser.parse_args()
    weighted, fixed = orders(args.orders)
    print(
        f"Weighted {weighted:,} B, best fixed {fixed:,} B, saving {1 - weighted / fixed:.2%}"
    )
    print("Input  Python_ms  Rust_ms  Python_MiB  Rust_MiB  Rust_minus_Python_bytes")
    for project, values in medians(args.planner).items():
        py, rust = values["python"], values["rust"]
        print(
            project,
            f"{py[0]:.1f} {rust[0]:.1f} {py[1]:.1f} {rust[1]:.1f} {rust[2] - py[2]:+d}",
        )
