"""Keep the smallest verified patch across nested scratch allowances."""

import argparse
import csv
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from budget import ROOT, B, build, extract, generate, verify


def checkpoints(n, growth, limit):
    if limit < growth:
        raise ValueError("positive growth exceeds budget")
    # Round down to complete scratch blocks. Two allowances with the same
    # capacity produce the same planner input, including the V3 header.
    return sorted(
        {
            growth + (x - growth) // B * B
            for x in (growth, n // 100, n // 10)
            if growth <= x <= limit
        }
    )


def select(base, old, new, limits, work):
    target = new.read_bytes()
    n = len(target)
    growth = max(0, n - old.stat().st_size)
    records = work / "records"
    bins = base / "target/release"
    runpy.run_path(str(base / "research/records.py"))["export"](
        old, new, records, max(limits)
    )
    best = None
    attempted = set()
    for limit in sorted(set(limits)):
        for need in checkpoints(n, growth, limit):
            if need in attempted:
                continue
            patch, cap, _ = generate(bins, records, new, target, need, growth)
            verify(bins, old, new, patch, need, growth, cap)
            attempted.add(need)
            candidate = (patch.stat().st_size, need, patch)
            if best is None or candidate < best:
                best = candidate
        size, need, patch = best
        verify(bins, old, new, patch, limit, growth, need - growth)
        yield limit, size, need, patch, len(attempted)


def trial(job):
    pair, a, b, rows, cache, base = job
    name, v1, v2 = pair.split()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        old, new = work / "old", work / "new"
        for line, v, path in ((a, v1, old), (b, v2, new)):
            extract(line, path, cache / f"{name}-{v}.whl" if cache else None)
        limits = [int(r["budget"]) for r in rows]
        chosen = {
            limit: (size, need, count)
            for limit, size, need, _, count in select(base, old, new, limits, work)
        }
        result = []
        previous = None
        sweep_best = None
        for row, limit in zip(rows, limits, strict=True):
            size, need, count = chosen[limit]
            if need > limit or (previous is not None and size > previous):
                raise ValueError(name)
            previous = size
            direct = int(row["patch"])
            sweep_best = min(sweep_best, direct) if sweep_best else direct
            result.append(
                [name, row["permille"], limit, need, count, size, direct, sweep_best]
            )
        print(name, count, size, sweep_best, file=sys.stderr, flush=True)
        return result


def benchmark(args, base):
    from report_budget import read

    read(ROOT / "budget.csv")
    with (ROOT / "budget.csv").open() as f:
        rows = list(csv.DictReader(f))
    pairs = (ROOT / "sequence-holdout.txt").read_text().splitlines()
    wheels = (ROOT / "sequence-wheels.txt").read_text().splitlines()
    jobs = []
    for pair, a, b in zip(pairs, wheels[::2], wheels[1::2], strict=True):
        eligible = [
            r
            for r in rows
            if r["project"] == pair.split()[0] and r["status"] == "verified"
        ]
        if eligible:
            jobs.append((pair, a, b, eligible, args.cache, base))
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(
        [
            "project",
            "permille",
            "budget",
            "required",
            "passes",
            "selected",
            "direct",
            "sweep_best",
        ]
    )
    with ProcessPoolExecutor(args.jobs) as pool:
        for result in pool.map(trial, jobs):
            w.writerows(result)
            sys.stdout.flush()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    commands = p.add_subparsers(dest="action", required=True)
    bench = commands.add_parser("benchmark")
    bench.add_argument("--jobs", type=int, default=1)
    bench.add_argument("--cache", type=Path)
    for action in ("generate", "verify"):
        command = commands.add_parser(action)
        command.add_argument("old", type=Path)
        command.add_argument("new", type=Path)
        command.add_argument("patch", type=Path)
        command.add_argument(
            "--budget",
            type=int,
            required=True,
            help="installation allowance in bytes, including growth",
        )
    args = p.parse_args()
    if args.action != "benchmark":
        n = args.new.stat().st_size
        if args.budget < max(0, n - args.old.stat().st_size):
            p.error("positive growth exceeds budget")
        args.budget = min(n, args.budget)
        if args.action == "generate" and args.patch.exists():
            p.error("output exists")
    subprocess.run(
        [
            "shasum",
            "-a",
            "256",
            "-c",
            "research/sequence.sha256",
            "research/sequence-competitors.sha256",
        ],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    subprocess.run(
        ["cargo", "build", "--release", "--locked", "--bin", "sequence"], check=True
    )
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        build(base)
        if args.action == "benchmark":
            benchmark(args, base)
        elif args.action == "verify":
            subprocess.run(
                [
                    base / "target/release/intarsia",
                    "verify",
                    args.old,
                    args.patch,
                    args.new,
                ],
                env=dict(os.environ, INTARSIA_BUDGET_BYTES=str(args.budget)),
                check=True,
            )
        else:
            for _, size, need, patch, count in select(
                base, args.old, args.new, [args.budget], base
            ):
                with patch.open("rb") as src, args.patch.open("xb") as dest:
                    shutil.copyfileobj(src, dest)
                print(
                    f"{size} patch bytes, {need} installation bytes, {count} candidates"
                )
