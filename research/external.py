"""Frozen external comparison on pinned binary releases."""

import argparse
import csv
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from competitors import compare
from holdout import ROOT, extract
from match_cost import compress, matches, prune
from orders import verify
from records import export
from xdelta import measure

COUNTS = (4, 8, 16, 32, 64)


def run(job):
    pair, a, b, cache = job
    label, v1, v2 = pair.split()
    row = {"project": label, "status": "missing"}
    if a == b == "missing":
        return row
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        old, new = work / "source", work / "target"
        for v, line, dest in ((v1, a, old), (v2, b, new)):
            extract(line, dest, cache / f"{label}-{v}.whl" if cache else None)
        m, n = old.stat().st_size, new.stat().st_size
        row.update(old=m, new=n, budget=n // 100, growth=max(0, n - m))
        if row["growth"] > row["budget"]:
            return dict(row, status="infeasible")
        if old.read_bytes() == new.read_bytes():
            return dict(row, status="unchanged")
        records = work / "records"
        export(old, new, records)
        for mode in ("weighted", "adaptive", "filtered"):
            raw = work / mode
            if mode == "filtered":
                with raw.open("xb") as f:
                    prune(
                        work / "adaptive",
                        matches(records),
                        new.read_bytes(),
                        f,
                        Counter(),
                    )
            else:
                subprocess.run(
                    ["target/release/plan", records, new, raw, mode],
                    stdout=subprocess.DEVNULL,
                    check=True,
                )
            patch = raw.with_suffix(".v3")
            compress(raw, patch)
            report = verify(old, new, patch)
            scratch = int(report.split("scratch ")[1].split(",")[0])
            if scratch + row["growth"] > row["budget"]:
                raise ValueError(report)
            row[mode] = patch.stat().st_size
            row[mode + "_scratch"] = scratch
        row["xdelta"] = measure(old, new, work)
        row.update(compare(label, old, new, work, None, COUNTS))
        return dict(row, status="verified")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    subprocess.run(
        ["shasum", "-a", "256", "-c", ROOT / "external.sha256"],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    pairs = (ROOT / "external.txt").read_text().splitlines()
    wheels = (ROOT / "external-wheels.txt").read_text().splitlines()
    jobs = [
        (p, a, b, args.cache)
        for p, a, b in zip(pairs, wheels[::2], wheels[1::2], strict=True)
    ]
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(run, jobs))
    writer = csv.DictWriter(
        sys.stdout,
        fieldnames=list(dict.fromkeys(k for r in rows for k in r)),
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()
