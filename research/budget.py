"""Budget sweep on fixed releases, using an isolated build of the V3 tools."""

import argparse
import csv
import os
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from holdout import ROOT, extract
from match_cost import compress
from sequence import B, propose

RATES = (0, 1, 5, 10, 20, 50, 100)


def build(base):
    for path in (
        "Cargo.toml",
        "Cargo.lock",
        "src/main.rs",
        "src/bin/plan.rs",
        "research/records.py",
    ):
        dest = base / path
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(path, dest)
    subprocess.run(
        ["patch", "-s", "-p1"],
        cwd=base,
        input=(ROOT / "budget.patch").read_bytes(),
        check=True,
    )
    # Keep the experimental binaries separate from the frozen 1% build.
    cache = Path("target/budget-build").resolve()
    env = dict(os.environ, CARGO_TARGET_DIR=str(cache))
    env.pop("INTARSIA_BUDGET_BYTES", None)
    subprocess.run(
        ["cargo", "build", "--locked", "--release", "--bins"],
        cwd=base,
        env=env,
        check=True,
    )
    subprocess.run(
        ["cargo", "test", "--locked", "-q"],
        cwd=base,
        env=env,
        check=True,
        stdout=sys.stderr,
    )
    dest = base / "target/release"
    dest.mkdir(parents=True, exist_ok=True)
    for binary in ("plan", "intarsia"):
        shutil.copy2(cache / "release" / binary, dest / binary)


def instructions(bins, records, new, target, budget, growth, tag=None):
    work = records.parent
    env = dict(os.environ, INTARSIA_BUDGET_BYTES=str(budget))
    raw = work / f"{budget if tag is None else tag}.raw"
    order = subprocess.check_output(
        [bins / "plan", records, new, raw, "adaptive"], env=env, text=True
    ).strip()
    _, _, candidate = propose(raw.read_bytes(), target)
    cap = struct.unpack_from("<I", candidate, 4)[0]
    if cap != (budget - growth) // B * B:
        raise ValueError("wrong allowance")
    return candidate, cap, order


def generate(bins, records, new, target, budget, growth, tag=None):
    candidate, cap, order = instructions(bins, records, new, target, budget, growth, tag)
    work = records.parent
    filtered = work / "filtered"
    filtered.write_bytes(candidate)
    patch = work / f"{budget if tag is None else tag}.v3"
    compress(filtered, patch)
    return patch, cap, order


def verify(bins, old, new, patch, budget, growth, cap):
    n = new.stat().st_size
    env = dict(os.environ, INTARSIA_BUDGET_BYTES=str(budget))
    report = subprocess.check_output(
        [bins / "intarsia", "verify", old, patch, new], env=env, text=True
    ).strip()
    scratch = int(report.split("scratch ")[1].split(",")[0])
    if (
        scratch > cap
        or report
        != f"verified {n} bytes, scratch {scratch}, growth {growth}, budget {budget}"
    ):
        raise ValueError(report)
    return scratch


def sweep(job):
    pair, a, b, ref, cache, base = job
    name, v1, v2 = pair.split()
    if name != ref["project"]:
        raise ValueError(name)
    results = []
    bins = base / "target/release"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        old, new, records = work / "old", work / "new", work / "records"
        missing = a == b == "missing"
        if not missing:
            for line, v, path in ((a, v1, old), (b, v2, new)):
                extract(line, path, cache / f"{name}-{v}.whl" if cache else None)
            target = new.read_bytes()
            n = len(target)
            growth = max(0, n - old.stat().st_size)
            unchanged = target == old.read_bytes()
        for rate in RATES:
            row = {"project": name, "permille": rate, "status": "missing"}
            results.append(row)
            if missing:
                continue
            budget = n * rate // 1000
            row.update(budget=budget, growth=growth)
            if unchanged or growth > budget:
                row["status"] = "unchanged" if unchanged else "infeasible"
                continue
            if not records.exists():
                runpy.run_path(str(base / "research/records.py"))["export"](
                    old, new, records, budget
                )
            patch, cap, order = generate(
                bins, records, new, target, budget, growth, rate
            )
            scratch = verify(bins, old, new, patch, budget, growth, cap)
            row.update(
                status="verified",
                cap=cap,
                scratch=scratch,
                order=order,
                patch=patch.stat().st_size,
            )
        check = results[RATES.index(10)]
        if any(
            str(check.get(k, "")) != ref[field]
            for k, field in (
                ("status", "status"),
                ("patch", "sequence"),
                ("scratch", "scratch"),
            )
        ):
            raise ValueError(f"1% drift on {name}")
        print(name, [r.get("patch", "-") for r in results], file=sys.stderr, flush=True)
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--cache", type=Path)
    args = p.parse_args()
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
        ["cargo", "build", "--locked", "--release", "--bin", "sequence"], check=True
    )
    pairs = (ROOT / "sequence-holdout.txt").read_text().splitlines()
    wheels = (ROOT / "sequence-wheels.txt").read_text().splitlines()
    with (ROOT / "sequence-holdout.csv").open() as f:
        refs = list(csv.DictReader(f))
    writer = csv.DictWriter(
        sys.stdout,
        fieldnames=[
            "project",
            "permille",
            "status",
            "budget",
            "growth",
            "cap",
            "scratch",
            "order",
            "patch",
        ],
        lineterminator="\n",
    )
    writer.writeheader()
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        build(base)
        jobs = [
            (*item, args.cache, base)
            for item in zip(pairs, wheels[::2], wheels[1::2], refs, strict=True)
        ]
        with ProcessPoolExecutor(args.jobs) as pool:
            for rows in pool.map(sweep, jobs):
                writer.writerows(rows)
                sys.stdout.flush()
