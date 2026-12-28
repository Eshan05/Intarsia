"""Rebuild the original release comparisons from pinned inputs, one pair at a time."""

import argparse
import csv
import filecmp
import hashlib
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from holdout import ROOT, extract
from records import export
from report_overhead import load
from report_planner import medians

BLENDER = {
    "4.3.1": "5efd7595024100de2589f648cb77b2aaaf32a9248a1cb42deab50cfdb83c7abe",
    "4.3.2": "23fa8e83d8152f11246d7172819baa5a00e8e1e706dbc204cc85912db3f368c4",
}
TABLES = (
    "selection",
    "match-cost",
    "overhead",
    "allocation-releases",
    "competitors",
    "segment-sweep",
    "slot-order",
)
TIMINGS = {
    "weighted_ms",
    "adaptive_ms",
    "baseline_s",
    "pruned_s",
    "filter_s",
    "solve_ms",
}


def wheel_pairs():
    """Map historical table labels to pairs without relying on local filenames."""
    pairs = {}
    for manifest in ("wheels", "order-wheels", "holdout-wheels", "large-wheels"):
        lines = (ROOT / f"{manifest}.txt").read_text().splitlines()
        for old, new in zip(lines[::2], lines[1::2], strict=True):
            if "missing" in (old, new):
                continue
            if manifest == "large-wheels":
                old, new = (line.split(" ", 1)[1] for line in (old, new))
            name, version, _ = Path(old.split()[0]).name.split("-", 2)
            name = name.lower().replace("_", "-")
            if name == "ruff" or (name == "polars" and version == "1.26.0"):
                name += version
            if name == "pyqt6-webengine-qt6":
                name = "qt"
            if name in pairs:
                raise ValueError(f"ambiguous input label {name}")
            pairs[name] = old, new
    return pairs


def check_blender(blender):
    if not blender:
        raise ValueError("the exe case requires --blender OLD NEW (see PIPELINE.md)")
    for path, (version, digest) in zip(blender, BLENDER.items(), strict=True):
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError(f"expected the Linux x64 Blender {version} executable")


def inputs(pair, work, cache):
    old, new = work / "old", work / "new"
    for line, path in zip(pair, (old, new), strict=True):
        local = cache / Path(line.split()[0]).name if cache else None
        extract(line, path, local)
    return old, new


def slot_order(name, records, new, work):
    """Isolate the slot-release rule while preserving the reference planner."""
    for source in ("reference.py", "records.py"):
        shutil.copyfile(ROOT / source, work / source)
    subprocess.run(
        ["patch", "-sf", "-p1"],
        input=(ROOT / "slot-order.patch").read_bytes(),
        cwd=work,
        check=True,
    )
    python, rust = work / "python.raw", work / "rust.raw"
    subprocess.run(
        [sys.executable, work / "records.py", "python", records, new, python],
        check=True,
    )
    subprocess.run(["target/release/plan", records, new, rust, "weighted"], check=True)
    if not filecmp.cmp(python, rust, shallow=False):
        raise ValueError(f"different raw streams on {name}")
    with rust.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return {"project": name, "raw_bytes": rust.stat().st_size, "sha256": digest}


def measure(study, group, name, old, new, records, work):
    if study == "slot-order":
        return slot_order(name, records, new, work)
    if study == "selection":
        from selection import run

        row = run(old, new, records, work)
        return dict(
            group=group, project=name, fixed=min(row["forward"], row["reverse"]), **row
        )
    if study == "match-cost":
        from match_cost import trial

        return trial(name, old, new, records, work)
    if study == "overhead":
        from overhead import trial

        return trial(name, old, new, records, work)
    if study == "allocation-releases":
        from allocation import FIELDS, trial

        values = trial(name, old, new, records, "adaptive", work)
        return dict(zip(FIELDS, values, strict=True))
    if study in ("competitors", "segment-sweep"):
        from competitors import compare

        if study == "segment-sweep":
            return compare(name, old, new, work, None, (16, 32, 64))
        from xdelta import measure as xdelta

        row = compare(name, old, new, work, None)
        row["xdelta"] = xdelta(old, new, work)
        return row
    raise ValueError(study)


def check(reference, actual):
    """Hardware-dependent durations are measurements, never equality targets."""
    for field, expected in reference.items():
        value = actual[field]
        if field in TIMINGS:
            if not math.isfinite(float(value)) or float(value) < 0:
                raise ValueError(f"invalid {field}: {value}")
        elif str(value) != expected:
            raise ValueError(f"{field}: measured {value}, recorded {expected}")


def run(args, groups):
    # The saved tables define membership and row order for each study.
    tables = {}
    for study in args.studies:
        if study in TABLES:
            key = "case" if study == "allocation-releases" else "project"
            rows = load(ROOT / f"{study}.csv")
            tables[study] = {row[key]: row for row in rows}
            if (
                len(tables[study]) != len(rows)
                or not tables[study].keys() <= groups.keys()
            ):
                raise ValueError(f"invalid cohort for {study}")
    members = {study: list(rows) for study, rows in tables.items()}
    if "planner" in args.studies:
        members["planner"] = ["orjson", "pydantic-core", "lxml", "exe"]
    if "orders" in args.studies:
        members["orders"] = [name for name in groups if groups[name] == "development"]
    jobs = {
        name: [study for study, labels in members.items() if name in labels]
        for name in groups
        if name in args.projects
    }
    jobs = {name: studies for name, studies in jobs.items() if studies}
    if not jobs:
        raise ValueError("no matching study and project")
    if "exe" in jobs:
        check_blender(args.blender)
    pairs = wheel_pairs()
    args.work.mkdir()
    results = {study: {} for study in tables}
    for name, studies in jobs.items():
        with tempfile.TemporaryDirectory(dir=args.work) as tmp:
            folder = Path(tmp)
            print(name, *studies, file=sys.stderr, flush=True)
            old, new = (
                args.blender
                if name == "exe"
                else inputs(pairs[name], folder, args.cache)
            )
            records = folder / "records"
            if any(study not in ("competitors", "segment-sweep") for study in studies):
                export(old, new, records)
            for study in studies:
                if study in ("planner", "orders"):
                    with (args.work / f"{study}.txt").open("a") as log:
                        if study == "planner":
                            print(f"[{name}]", file=log, flush=True)
                            cmd = ["research/bench.py", old, new, records]
                        else:
                            cmd = [
                                "research/orders.py",
                                old,
                                new,
                                "--records",
                                records,
                                "--label",
                                name,
                            ]
                        subprocess.run([sys.executable, *cmd], stdout=log, check=True)
                    continue
                with tempfile.TemporaryDirectory(dir=folder) as trial:
                    row = measure(
                        study, groups[name], name, old, new, records, Path(trial)
                    )
                try:
                    check(tables[study][name], row)
                except ValueError as exc:
                    raise ValueError(f"{study} on {name}, {exc}") from exc
                results[study][name] = row
    if "planner" in members:
        expected = set(members["planner"]) & jobs.keys()
        if expected and medians(args.work / "planner.txt").keys() != expected:
            raise ValueError("incomplete planner comparison")
    if "orders" in members:
        expected = set(members["orders"]) & jobs.keys()
        recorded = (ROOT / "orders.txt").read_text().splitlines()
        rows = [line for line in recorded if line.split()[0] in expected]
        if expected and (args.work / "orders.txt").read_text().splitlines() != rows:
            raise ValueError("write-order results differ from orders.txt")
    for study, rows in results.items():
        if not rows:
            continue
        fields = list(next(iter(tables[study].values())))
        with (args.work / f"{study}.csv").open("x") as f:
            writer = csv.DictWriter(
                f, fields, lineterminator="\n", extrasaction="ignore"
            )
            writer.writeheader()
            writer.writerows(rows[name] for name in members[study] if name in rows)
        print(study, len(rows), "rows matched, excluding timings")


if __name__ == "__main__":
    cases = load(ROOT / "selection.csv")
    groups = {row["project"]: row["group"] for row in cases}
    if len(groups) != len(cases):
        raise ValueError("duplicate selection label")
    studies = (*TABLES, "planner", "orders")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "work", type=Path, help="new directory for the comparison outputs"
    )
    parser.add_argument(
        "--studies",
        nargs="+",
        choices=studies,
        default=studies,
        metavar="STUDY",
        help="default all of " + ", ".join(studies),
    )
    parser.add_argument(
        "--projects",
        nargs="+",
        choices=groups,
        default=list(groups),
        metavar="LABEL",
        help="default all of " + ", ".join(groups),
    )
    parser.add_argument(
        "--blender",
        type=Path,
        nargs=2,
        metavar=("OLD", "NEW"),
        help="Linux x64 executables for the exe case (see PIPELINE.md)",
    )
    parser.add_argument(
        "--cache", type=Path, help="local wheels with their original filenames"
    )
    args = parser.parse_args()
    try:
        run(args, groups)
    except (ValueError, FileExistsError, FileNotFoundError) as exc:
        parser.error(str(exc))
