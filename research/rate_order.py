"""Experimental V3 generation with priced dependencies and whole-stream selection."""

import argparse
import csv
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from time import perf_counter

from holdout import ROOT, extract
from match_cost import B, compress, cost, length, matches, prune
from orders import verify
from records import export
from reference import evaluate


def proposals(groups, target):
    lines = [str(len(groups))]
    for i, parts in groups.items():
        pos = i * B
        for off, data in parts:
            j = off // B
            end = pos + len(data)
            if 0 <= j < len(groups) and i != j:
                gain = cost(target[pos:end]) - cost(data) - length(off - i * B)
                if gain > 0:
                    lines.append(f"{i} {j} {gain}")
            pos = end
    out = subprocess.check_output(
        ["target/release/rate_order"], input="\n".join(lines), text=True
    )
    orders = [list(map(int, s.split())) for s in out.splitlines()]
    if len(orders) != 2 or any(
        sorted(seq) != list(range(len(groups))) for seq in orders
    ):
        raise ValueError("invalid schedule")
    return orders


def generate(old, new, work, label, output=None):
    row = {"project": label}
    start = perf_counter()
    records = work / "records"
    export(old, new, records)
    groups = matches(records)
    target = new.read_bytes()
    budget = len(target) // 100
    growth = max(0, len(target) - old.stat().st_size)
    cap = (budget - growth) // B
    row["prepare_s"] = round(perf_counter() - start, 4)

    def encode(mode, order=None):
        start = perf_counter()
        raw, filtered, patch = [work / (mode + s) for s in (".raw", ".filtered", ".v3")]
        if order is None:
            subprocess.run(
                ["target/release/plan", records, new, raw, "adaptive"],
                stdout=subprocess.DEVNULL,
                check=True,
            )
        else:
            with raw.open("xb") as f:
                f.writelines(evaluate(target, cap, [(k, groups[k]) for k in order]))
        with filtered.open("xb") as f:
            prune(raw, groups, target, f, Counter())
        compress(filtered, patch)
        row[mode + "_s"] = round(perf_counter() - start, 4)
        report = verify(old, new, patch)
        scratch = int(report.split("scratch ")[1].split(",")[0])
        if scratch + growth > budget:
            raise ValueError(report)
        row[mode] = patch.stat().st_size
        row[mode + "_scratch"] = scratch

    encode("baseline")
    start = perf_counter()
    greedy, regional = proposals(groups, target)
    row["order_s"] = round(perf_counter() - start, 4)
    encode("greedy", greedy)
    encode("regional", regional)
    winner = min(("baseline", "greedy", "regional"), key=row.get)
    row.update(winner=winner, selected=row[winner])
    if output:
        with (work / (winner + ".v3")).open("rb") as src, output.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    return row


def benchmark(cache):
    subprocess.run(
        ["shasum", "-a", "256", "-c", ROOT / "external.sha256"],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    pairs = (ROOT / "external.txt").read_text().splitlines()
    wheels = (ROOT / "external-wheels.txt").read_text().splitlines()
    with (ROOT / "external.csv").open() as f:
        rows = list(csv.DictReader(f))
    for pair, a, b, r in zip(pairs, wheels[::2], wheels[1::2], rows, strict=True):
        name, v1, v2 = pair.split()
        if name != r["project"]:
            raise ValueError(pair)
        if r["status"] != "verified":
            continue
        with tempfile.TemporaryDirectory() as tmp:
            w = Path(tmp)
            old, new = w / "old", w / "new"
            for line, v, path in ((a, v1, old), (b, v2, new)):
                extract(line, path, cache / f"{name}-{v}.whl" if cache else None)
            row = generate(old, new, w, name)
            if row["baseline"] != int(r["filtered"]):
                raise ValueError("baseline drift")
            yield row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument(
        "--generate", nargs=3, type=Path, metavar=("OLD", "NEW", "PATCH")
    )
    args = parser.parse_args()
    if args.generate:
        old, new, output = args.generate
        with tempfile.TemporaryDirectory() as tmp:
            print(generate(old, new, Path(tmp), "local", output))
    else:
        for i, row in enumerate(benchmark(args.cache)):
            if i == 0:
                writer = csv.DictWriter(
                    sys.stdout, fieldnames=list(row), lineterminator="\n"
                )
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
