"""Time a screened second schedule against one and two orders, serially."""

import argparse
import csv
import os
import resource
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from time import perf_counter_ns

from holdout import ROOT, extract
from records import export
from second_order_inputs import pairs
from selection import build_receiver, check_patch, generate

MODES = ("fast", "full", "screened")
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
    "first_score",
    "second_score",
    "reason",
    "fast",
    "full",
    "screened",
    "fast_scratch",
    "full_scratch",
    "screened_scratch",
]


def projects():
    text = (ROOT / "order-gate-protocol.md").read_text()
    return text.split("```text\n")[1].split("```")[0].split()


def pin(cache):
    cache.mkdir(parents=True, exist_ok=True)
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    with ThreadPoolExecutor(3) as pool:
        for rows in pool.map(lambda name: pairs(name, cache), projects()):
            writer.writerows(rows)
            sys.stdout.flush()


def rotate(index, trial):
    offset = (index + trial) % len(MODES)
    return MODES[offset:] + MODES[:offset]


def measure(old, new, root, binary, mode):
    # Each worker handles one patch. Keep only the emitted patch for replay.
    patch = root / mode
    with tempfile.TemporaryDirectory(dir=root) as folder:
        work = Path(folder)
        records = work / "records"
        start = perf_counter_ns()
        export(old, new, records)
        result = generate(
            old,
            new,
            records,
            work,
            patch,
            binary,
            second={"fast": False, "full": True, "screened": None}[mode],
        )
        elapsed = perf_counter_ns() - start
        scale = 1 if sys.platform == "darwin" else 1024
        rss = [
            resource.getrusage(who).ru_maxrss * scale
            for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)
        ]
    if patch.stat().st_size != min(result["sizes"].values()):
        raise ValueError("patch size differs from winning candidate")
    return result, [elapsed, *rss]


def compare(results, patches):
    fast, full, trial = (results[m] for m in MODES)
    decision = trial["screen"]
    admitted = decision["reason"] in ("close", "reverse", "keep")
    expected = "full" if admitted else "fast"
    orders = [fast["order"]]
    if "second" in decision:
        orders.append(decision["second"])
    if (
        full["orders"] != orders
        or trial["orders"] != (orders if admitted else orders[:1])
        or any(full["sizes"][k] != v for k, v in fast["sizes"].items())
        or trial["sizes"] != results[expected]["sizes"]
        or trial["scratch"] != results[expected]["scratch"]
        or patches["screened"] != patches[expected]
        or (
            len(patches["full"]) == len(patches["fast"])
            and patches["full"] != patches["fast"]
        )
    ):
        raise ValueError("ranking, candidate or patch drift")
    return {
        "first_order": orders[0],
        "second_order": decision.get("second", ""),
        "first_score": decision["first_score"],
        "second_score": decision.get("second_score", ""),
        "reason": decision["reason"],
        **{m: len(patches[m]) for m in MODES},
        **{m + "_scratch": results[m]["scratch"] for m in MODES},
    }


def trial(pair, cache, binary, pool, index, timing):
    row = dict(zip(FIELDS[:4], pair[:4], strict=True))
    if "missing" in pair[4:]:
        return dict(row, status="missing")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        old, new = root / "old", root / "new"
        for meta, output in zip(pair[4:], (old, new), strict=True):
            local = cache / Path(meta.split()[0]).name if cache else None
            extract(meta, output, local)
        size = new.stat().st_size
        growth = max(0, size - old.stat().st_size)
        row.update(target=size, growth=growth, limit=size // 100)
        if growth > size // 100:
            return dict(row, status="infeasible")
        if old.read_bytes() == new.read_bytes():
            return dict(row, status="unchanged")

        reference = None
        for i in range(len(MODES)):
            run = root / str(i)
            run.mkdir()
            results, patches = {}, {}
            for mode in rotate(index, i):
                result, costs = pool.apply(measure, (old, new, run, binary, mode))
                patch = run / mode
                checked = check_patch(binary, old, new, patch)
                if any(result[k] != v for k, v in checked.items()):
                    raise ValueError("independent verification drift")
                results[mode] = result
                patches[mode] = patch.read_bytes()
                timing.writerow([*pair[:2], i + 1, mode, *costs])
            if reference is None:
                row.update(compare(results, patches))
                reference = results, patches
            elif (results, patches) != reference:
                raise ValueError("non-deterministic generation")
        return dict(row, status="verified")


def run(cache, timing):
    subprocess.run(
        ["shasum", "-a", "256", "-c", ROOT / "order-gate.sha256"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(["cargo", "build", "--release", "--locked", "--bins"], check=True)
    binary = build_receiver()
    out = csv.DictWriter(sys.stdout, fieldnames=FIELDS, lineterminator="\n")
    out.writeheader()
    with (
        (ROOT / "order-gate.tsv").open() as manifest,
        timing.open("x") as output,
        get_context("spawn").Pool(1, maxtasksperchild=1) as pool,
    ):
        times = csv.writer(output, lineterminator="\n")
        times.writerow(
            [
                "project",
                "platform",
                "round",
                "mode",
                "ns",
                "python_peak_bytes",
                "largest_child_bytes",
            ]
        )
        index = 0
        for pair in csv.reader(manifest, delimiter="\t"):
            row = trial(pair, cache, binary, pool, index, times)
            index += row["status"] == "verified"
            out.writerow(row)
            output.flush()
            sys.stdout.flush()


def prepare(destination, study):
    """Restore the measured generator and its checksums outside the checkout."""
    source = ROOT.resolve().parent
    for name in ("Cargo.toml", "Cargo.lock"):
        shutil.copyfile(source / name, destination / name)
    for name in ("src", "tests", "research"):
        shutil.copytree(
            source / name,
            destination / name,
            ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"),
        )
    # A user can put TMPDIR inside a checkout. Git would then interpret new
    # files relative to the parent repository and skip the checksum manifest.
    subprocess.run(
        ["git", "apply", f"research/{study}.patch"],
        cwd=destination,
        env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(destination.resolve().parent)),
        check=True,
    )
    if not (destination / "research" / f"{study}.sha256").is_file():
        raise ValueError("experiment restoration did not produce a checksum manifest")


if __name__ == "__main__":
    from report_order_gate import add_study_flags

    parser = argparse.ArgumentParser(description=__doc__)
    add_study_flags(parser)
    parser.add_argument("--cache", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--pin", type=Path, help="recreate the manifest using a wheel cache"
    )
    action.add_argument(
        "--timing", type=Path, help="new timing CSV for a full benchmark"
    )
    args = parser.parse_args()
    if args.timing and args.timing.exists():
        parser.error("--timing requires a new file")
    with tempfile.TemporaryDirectory() as folder:
        dest = Path(folder)
        prepare(dest, args.study)
        command = [sys.executable, "research/order_gate.py"]
        if args.pin:
            command.extend(["--pin", args.pin.resolve()])
        else:
            command.extend(["--timing", args.timing.resolve()])
            if args.cache:
                command.extend(["--cache", args.cache.resolve()])
        subprocess.run(command, cwd=dest, check=True)
