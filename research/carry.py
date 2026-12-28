"""Compare signed carry predictors with identical V3 matches and storage limits."""

import argparse
import contextlib
import csv
import filecmp
import lzma
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import budget
from chrome import FILES
from chrome_profiles import encode
from chrome_updater import NEW, OLD
from directory import PROFILE, inventory, layout, receiver, verify, write_patch
from grouping import unpack
from sequence import propose

MODES = ("single", "chain")


def instructions(target, raw, work, mode):
    with raw.open("rb") as src:
        subprocess.run(
            ["target/release/carry", target, mode, work / mode], stdin=src, check=True
        )
    return work / mode


def recode(target, raw, work, mode):
    stream = instructions(target, raw, work, mode)
    patch = work / (mode + ".lzma")
    encode(stream, patch, PROFILE, raw=True)
    return patch


def linux(binary, fixtures, work):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["project", "baseline", *MODES])
    with Path("research/profile-transfer.csv").open() as f:
        for ref in csv.DictReader(f):
            project = ref["project"]
            root = fixtures / project
            target = root / "new"
            with tempfile.TemporaryDirectory(dir=work) as tmp:
                folder = Path(tmp)
                raw = folder / "raw"
                raw.write_bytes(
                    propose((root / "raw").read_bytes(), target.read_bytes())[2]
                )
                base = folder / "baseline"
                encode(raw, base, PROFILE, raw=True)
                if base.stat().st_size != int(ref[PROFILE]):
                    raise ValueError("baseline drift")
                sizes = []
                n = target.stat().st_size
                for patch in [base, *(recode(target, raw, folder, m) for m in MODES)]:
                    size = patch.stat().st_size
                    shutil.copyfile(root / "old", folder / "0")
                    subprocess.run(
                        [binary, patch.resolve()],
                        cwd=folder,
                        check=True,
                        text=True,
                        input=f"{n // 100} 0 1 {size} 0 1 0 {n}",
                        capture_output=True,
                        env=dict(os.environ, TMPDIR=str(folder.resolve())),
                    )
                    filecmp.clear_cache()
                    if not filecmp.cmp(folder / "0", target, shallow=False):
                        raise ValueError(project)
                    sizes.append(size)
                writer.writerow([project, *sizes])
                sys.stdout.flush()


def chrome(binary, versions, group, work, reuse=False):
    old, new = versions / OLD, versions / NEW
    after = inventory(new)
    moves, _, limits = layout(inventory(old), after)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "basis",
            "mode",
            "framework",
            "header",
            "transfer",
            "charged",
            "verified_files",
            "selected",
        ]
    )
    raw = work / "base"
    for label, limit in zip(("changed", "whole"), limits):
        folder = work / label
        folder.mkdir()
        streams = unpack(group / label, folder, after, moves)
        index = next(
            i
            for i, (rows, _, _) in enumerate(streams)
            if rows[0][0] == FILES["framework"]
        )
        rows, base, padded = streams[index]
        if padded or len(rows) != 1:
            raise ValueError("expected standalone framework")
        if label == "changed" and not reuse:
            with lzma.open(base, "rb") as f, raw.open("xb") as dst:
                shutil.copyfileobj(f, dst, 1 << 20)
            for mode in MODES:
                recode(new / FILES["framework"], raw, work, mode)
        results = []
        for mode in ("baseline", *MODES):
            source = base if mode == "baseline" else work / (mode + ".lzma")
            streams[index] = (rows, source, False)
            patch = folder / mode
            write_patch(patch, after, moves, streams)
            if mode == "baseline" and not filecmp.cmp(
                patch, group / label, shallow=False
            ):
                raise ValueError("baseline mismatch")
            r = verify(binary, old, new, patch, limit)
            results.append(
                [label, mode, source.stat().st_size, r[4], r[5], r[3], r[-1]]
            )
        winner = min(results, key=lambda row: row[4])
        for row in results:
            writer.writerow([*row, int(row is winner)])
        sys.stdout.flush()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("work", type=Path)
    p.add_argument("--fixtures", type=Path)
    p.add_argument("--versions", type=Path)
    p.add_argument("--group", type=Path)
    args = p.parse_args()
    if not args.fixtures and not (args.versions and args.group):
        p.error("provide --fixtures or --versions and --group")
    args.work.mkdir()
    subprocess.run(
        [
            "cargo",
            "build",
            "--release",
            "--locked",
            "--bin",
            "carry",
            "--bin",
            "sequence",
        ],
        check=True,
    )
    with contextlib.redirect_stdout(sys.stderr):
        budget.build(args.work / "build")
    binary = receiver(args.work)
    if args.fixtures:
        linux(binary, args.fixtures, args.work)
    else:
        chrome(binary, args.versions, args.group, args.work)
