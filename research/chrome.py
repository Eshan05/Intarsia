"""Replay a local Chrome component update from two version directories."""

import argparse
import csv
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from competitors import compare
from deploy import ROOT, build, detools, generate, run

FILES = {
    "swift": "Libraries/libvk_swiftshader.dylib",
    "resources": "Resources/resources.pak",
    "framework": "Google Chrome Framework",
}


def check_inputs(work, name):
    manifest = dict(
        reversed(line.split())
        for line in (ROOT / "chrome.sha256").read_text().splitlines()
    )
    for label in ("old", "new"):
        with (work / label).open("rb") as f:
            if (
                hashlib.file_digest(f, "sha256").hexdigest()
                != manifest[f"{name}/{label}"]
            ):
                raise ValueError(f"wrong {name} {label} input")


def framework_layout(work, count):
    """Match the 4/8 segment study and verify without loading a second target."""
    old, new = work / "old", work / "new"
    m, n = old.stat().st_size, new.stat().st_size
    segment = (m + n // 100) // count // 4096 * 4096
    size = segment * count
    folder = work / str(count)
    folder.mkdir()
    for path in (old, new):
        (folder / path.name).symlink_to(path.resolve())
    elapsed = generate(folder, "detools", (count, segment))
    patch = folder / "detools"
    with (
        tempfile.TemporaryFile() as f,
        old.open("rb") as source,
        patch.open("rb") as stream,
        new.open("rb") as target,
    ):
        shutil.copyfileobj(source, f)
        f.truncate(size)
        f.seek(0)
        if detools.apply_patch_in_place(f, stream) != n or f.seek(0, 2) != size:
            raise ValueError("unexpected output size")
        f.truncate(n)
        f.seek(0)
        for _ in range(0, n, 65536):
            if f.read(65536) != target.read(65536):
                raise ValueError("framework mismatch")
    print("verified", count, segment, patch.stat().st_size, elapsed, file=sys.stderr)


def measure(work, name, installer, writer):
    check_inputs(work, name)
    old, new = work / "old", work / "new"
    m, n = old.stat().st_size, new.stat().st_size
    patch = work / "sequence"
    result = subprocess.check_output(
        ["target/release/intarsia", "verify", old, patch, new], text=True
    )
    scratch = int(result.split("scratch ")[1].split(",")[0])
    growth = max(0, n - m)
    if scratch + growth > n // 100:
        raise ValueError(result)
    payload = patch.read_bytes()
    for rate in (0, 20):
        for rep in range(1, 4):
            timing = run([installer, "verify", old, "-", new], payload, rate)
            writer.writerow(
                [
                    name,
                    m,
                    n,
                    growth,
                    scratch,
                    n // 100,
                    len(payload),
                    rate,
                    rep,
                    *timing,
                ]
            )
            sys.stdout.flush()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--versions",
        type=Path,
        help="parent of both Chrome framework version directories",
    )
    group.add_argument(
        "--prepared",
        type=Path,
        help="reuse generated patches and copies in NAME/{old,new,sequence}",
    )
    p.add_argument("--only", choices=FILES)
    p.add_argument(
        "--framework-detools",
        action="store_true",
        help="also generate and verify 4 and 8 segment patches when using --versions",
    )
    args = p.parse_args()
    if args.framework_detools and (
        not args.versions or args.only not in (None, "framework")
    ):
        p.error("--framework-detools requires --versions and the framework component")
    subprocess.run(["cargo", "build", "--release", "--locked", "--bins"], check=True)
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(
        [
            "component",
            "old",
            "new",
            "growth",
            "scratch",
            "budget",
            "patch",
            "mbps",
            "repeat",
            "send_s",
            "completion_s",
            "rss_mib",
        ]
    )
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        installer = build(base)
        for name, path in FILES.items():
            if args.only and args.only != name:
                continue
            if args.versions:
                work = base / name
                work.mkdir()
                for label, ver in (
                    ("old", "159.0.8154.108"),
                    ("new", "159.0.8154.113"),
                ):
                    shutil.copyfile(args.versions / ver / path, work / label)
                check_inputs(work, name)
                print(name, generate(work, "sequence", (0, 0)), file=sys.stderr)
                if name != "framework":
                    other = work / "compare"
                    other.mkdir()
                    print(
                        compare(name, work / "old", work / "new", other, None),
                        file=sys.stderr,
                    )
            else:
                work = args.prepared / name
            measure(work, name, installer, w)
            if name == "framework" and args.framework_detools:
                for count in (4, 8):
                    framework_layout(work, count)
