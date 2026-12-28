"""Frozen paired carry comparison. Read wheel members as data only."""

import argparse
import contextlib
import csv
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import budget
from carry import recode
from chrome_profiles import encode
from directory import PROFILE, receiver
from holdout import ROOT, extract
from records import export
from sequence import propose


def trial(row, binary, cache):
    name, platform, first, last, a, b = row
    result = {
        "project": name,
        "platform": platform,
        "old": first,
        "new": last,
        "status": "missing",
    }
    if "missing" in (a, b):
        return result
    with tempfile.TemporaryDirectory() as tmp:
        w = Path(tmp)
        old, new = w / "old", w / "new"
        for line, path in ((a, old), (b, new)):
            local = cache / Path(line.split()[0]).name if cache else None
            extract(line, path, local)
        target = new.read_bytes()
        n = len(target)
        growth = max(0, n - old.stat().st_size)
        limit = n // 100
        result.update(target=n, growth=growth, limit=limit)
        if growth > limit:
            return dict(result, status="infeasible")
        if old.read_bytes() == target:
            return dict(result, status="unchanged")
        export(old, new, w / "records")
        subprocess.run(
            ["target/release/plan", w / "records", new, w / "raw", "adaptive"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        gated = w / "gated"
        gated.write_bytes(propose((w / "raw").read_bytes(), target)[2])
        base = w / "baseline"
        encode(gated, base, PROFILE, raw=True)
        chain = recode(new, gated, w, "chain")
        for patch in (base, chain):
            size = patch.stat().st_size
            shutil.copyfile(old, w / "0")
            out = subprocess.check_output(
                [binary, patch],
                cwd=w,
                text=True,
                input=f"{limit} 0 1 {size} 0 1 0 {n}",
                env=dict(os.environ, TMPDIR=tmp),
            )
            charged, scratch, _ = map(int, out.split())
            if (
                (w / "0").read_bytes() != target
                or charged != growth
                or growth + scratch > limit
                or result.get("scratch", scratch) != scratch
            ):
                raise ValueError((name, platform, out))
            result["scratch"] = scratch
        return dict(
            result,
            status="verified",
            baseline=base.stat().st_size,
            chain=chain.stat().st_size,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path)
    args = p.parse_args()
    subprocess.run(
        ["shasum", "-a", "256", "-c", ROOT / "carry-holdout.sha256"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        [
            "cargo",
            "build",
            "--release",
            "--locked",
            "--bin",
            "carry",
            "--bin",
            "plan",
            "--bin",
            "sequence",
        ],
        check=True,
    )
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        with contextlib.redirect_stdout(sys.stderr):
            budget.build(work / "build")
        binary = receiver(work)
        writer = csv.DictWriter(
            sys.stdout,
            fieldnames=[
                "project",
                "platform",
                "old",
                "new",
                "status",
                "target",
                "growth",
                "limit",
                "scratch",
                "baseline",
                "chain",
            ],
            lineterminator="\n",
        )
        writer.writeheader()
        with (ROOT / "carry-holdout.tsv").open() as f, ThreadPoolExecutor(3) as pool:
            for row in pool.map(
                lambda r: trial(r, binary, args.cache), csv.reader(f, delimiter="\t")
            ):
                writer.writerow(row)
                sys.stdout.flush()
