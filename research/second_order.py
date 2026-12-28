"""Compare one and two write orders serially on pinned, data-only wheel members."""

import argparse
import csv
import resource
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from multiprocessing import get_context
from pathlib import Path
from statistics import median
from time import perf_counter

from holdout import ROOT, extract
from records import export
from selection import build_receiver, check_patch, generate

FIELDS = [
    "project",
    "platform",
    "old",
    "new",
    "status",
    "target",
    "growth",
    "limit",
    "first_order",
    "second_order",
    "fast",
    "second_chain",
    "chosen",
    "fast_scratch",
    "scratch",
]


def measure(old, new, work, binary, second):
    work.mkdir()
    records = work / "records"
    patch = work / "patch"
    start = perf_counter()
    export(old, new, records)
    result = generate(old, new, records, work, patch, binary, second=second)
    elapsed = perf_counter() - start
    # ru_maxrss is in bytes on Darwin and KiB on Linux. Keep the processes separate.
    scale = 1 if sys.platform == "darwin" else 1024
    rss = [
        resource.getrusage(who).ru_maxrss * scale
        for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)
    ]
    if patch.stat().st_size != min(result["sizes"].values()):
        raise ValueError("emitted size differs from winner")
    return result, [round(elapsed, 6), *rss]


def trial(pair, cache, binary, pool, timing, index):
    name, platform, first, last, a, b = pair
    row = {"project": name, "platform": platform, "old": first, "new": last}
    if "missing" in (a, b):
        return dict(row, status="missing")
    with tempfile.TemporaryDirectory() as tmp:
        w = Path(tmp)
        old, new = w / "old", w / "new"
        for line, dest in ((a, old), (b, new)):
            local = cache / Path(line.split()[0]).name if cache else None
            extract(line, dest, local)
        n = new.stat().st_size
        growth = max(0, n - old.stat().st_size)
        row.update(target=n, growth=growth, limit=n // 100)
        if growth > n // 100:
            return dict(row, status="infeasible")
        if old.read_bytes() == new.read_bytes():
            return dict(row, status="unchanged")

        results = {}
        for second in (True, False) if index % 2 else (False, True):
            mode = "two" if second else "fast"
            work = w / mode
            result, costs = pool.apply(measure, (old, new, work, binary, second))
            if timing:
                timing.writerow([name, platform, mode, *costs])
            results[mode] = result

        fast, two = results["fast"], results["two"]
        first_size = min(fast["sizes"].values())
        chosen = min(two["sizes"].values())
        for mode, result in results.items():
            checked = check_patch(binary, old, new, w / mode / "patch")
            if any(result[k] != v for k, v in checked.items()):
                raise ValueError(f"{name} {platform}: verification drift")
        if (
            two["orders"][0] != fast["order"]
            or any(two["sizes"][k] != v for k, v in fast["sizes"].items())
            or chosen > first_size
        ):
            raise ValueError(f"{name} {platform}: baseline changed")
        if (
            chosen == first_size
            and (w / "fast/patch").read_bytes() != (w / "two/patch").read_bytes()
        ):
            raise ValueError(f"{name} {platform}: tie changed the patch")
        return dict(
            row,
            status="verified",
            first_order=fast["order"],
            second_order=two["orders"][1] if len(two["orders"]) == 2 else "",
            fast=first_size,
            second_chain=two["sizes"].get("second_chain", ""),
            chosen=chosen,
            fast_scratch=fast["scratch"],
            scratch=two["scratch"],
        )


def summary(rows):
    eligible = [r for r in rows if r["status"] == "verified"]
    if not eligible:
        raise ValueError("no eligible pairs")
    fast = [int(r["fast"]) for r in eligible]
    delta = [x - int(r["chosen"]) for x, r in zip(fast, eligible)]
    largest = delta.index(max(delta))
    wins = {r["project"] for r, d in zip(eligible, delta) if d > 0}
    raw = [
        int(r["fast"]) - int(r["second_chain"])
        for r in eligible
        if r["second_chain"] != ""
    ]
    for label, values in [("second candidate", raw), ("selected", delta)]:
        print(
            label,
            "wins",
            sum(d > 0 for d in values),
            "ties",
            values.count(0),
            "losses",
            sum(d < 0 for d in values),
            file=sys.stderr,
        )
    print(
        "winning projects",
        len(wins),
        "fast",
        sum(fast),
        "two",
        sum(fast) - sum(delta),
        "saved",
        sum(delta),
        "pooled %",
        100 * sum(delta) / sum(fast),
        "median %",
        median(100 * d / f for d, f in zip(delta, fast)),
        file=sys.stderr,
    )
    if len(fast) > 1:
        print(
            "excluding largest win %",
            100 * (sum(delta) - max(delta)) / (sum(fast) - fast[largest]),
            file=sys.stderr,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--timing", type=Path)
    parser.add_argument(
        "--known", action="store_true", help="use the earlier carry pairs"
    )
    args = parser.parse_args()
    subprocess.run(
        ["shasum", "-a", "256", "-c", ROOT / "second-order.sha256"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(["cargo", "build", "--release", "--locked", "--bins"], check=True)
    manifest = ROOT / ("carry-holdout.tsv" if args.known else "second-order.tsv")
    binary = build_receiver()
    writer = csv.DictWriter(sys.stdout, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    timing_file = args.timing.open("x") if args.timing else nullcontext()
    with (
        timing_file as output,
        manifest.open() as inputs,
        get_context("spawn").Pool(1, maxtasksperchild=1) as pool,
    ):
        times = csv.writer(output, lineterminator="\n") if output else None
        if times:
            times.writerow(
                [
                    "project",
                    "platform",
                    "mode",
                    "seconds",
                    "python_peak_bytes",
                    "largest_child_bytes",
                ]
            )
        rows = []
        index = 0
        for pair in csv.reader(inputs, delimiter="\t"):
            row = trial(pair, args.cache, binary, pool, times, index)
            index += row["status"] == "verified"
            writer.writerow(row)
            sys.stdout.flush()
            rows.append(row)
        summary(rows)
