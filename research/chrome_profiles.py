"""Recompress fixed V3 plans, verifying exact instructions and installed bytes."""

import argparse
import csv
import hashlib
import json
import lzma
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from chrome import check_inputs
from deploy import build, run
from orders import verify

NAMES = ("resources", "swift", "framework", "remainder")
PROFILES = (
    "original",
    "0-0-8-64",
    "3-0-8-64",
    "3-2-12-64",
    "0-0-12-128",
    "3-0-12-128",
    "3-2-8-273",
    "3-0-12-273",
)


def encode(source, out, profile, *, raw=False):
    lc, pb, mib, nice = map(int, profile.split("-"))
    filters = [
        {
            "id": lzma.FILTER_LZMA1,
            "preset": 6,
            "lc": lc,
            "pb": pb,
            "dict_size": mib << 20,
            "nice_len": nice,
        }
    ]
    with (
        (source.open("rb") if raw else lzma.open(source, "rb")) as src,
        lzma.open(out, "xb", format=lzma.FORMAT_ALONE, filters=filters) as dst,
    ):
        shutil.copyfileobj(src, dst, 1 << 20)


def digest(path):
    with lzma.open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").digest()


def check_pack(work):
    manifest = json.loads((work / "manifest.json").read_bytes())
    if len(manifest) != 38:
        raise ValueError("unexpected file count")
    for i, label in enumerate(("old", "new")):
        with (work / label).open("rb") as f:
            for row in manifest:
                data = f.read(row[1 + i])
                if (
                    len(data) != row[1 + i]
                    or hashlib.sha256(data).hexdigest() != row[3 + i]
                ):
                    raise ValueError("component mismatch")
            if f.read(1):
                raise ValueError("unexpected trailer")


def measure(root, output, reuse):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["profile", *NAMES, "manifest", "total"])
    fingerprints = {}
    for name in NAMES:
        work = root / name
        if name == "remainder":
            check_pack(work)
        else:
            check_inputs(work, name)
        fingerprints[name] = digest(work / "sequence")
    metadata = (root / "remainder/manifest.json").stat().st_size
    for profile in PROFILES:
        sizes = []
        for name in NAMES:
            work = root / name
            source = work / "sequence"
            path = source
            if profile != "original":
                path = output / f"{name}-{profile}"
                if not reuse:
                    encode(source, path, profile)
                if digest(path) != fingerprints[name]:
                    raise ValueError("V3 plan changed")
            verify(work / "old", work / "new", path)
            sizes.append(path.stat().st_size)
        writer.writerow([profile, *sizes, metadata, sum(sizes) + metadata])
        sys.stdout.flush()


def receiver(root, output):
    work = root / "framework"
    check_inputs(work, "framework")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["profile", "patch", "send_s", "completion_s", "rss_mib"])
    with tempfile.TemporaryDirectory() as tmp:
        installer = build(Path(tmp))
        for profile in ("3-0-12-273", "3-2-8-273"):
            payload = (output / f"framework-{profile}").read_bytes()
            for _ in range(3):
                writer.writerow(
                    [
                        profile,
                        len(payload),
                        *run(
                            [installer, "verify", work / "old", "-", work / "new"],
                            payload,
                            0,
                        ),
                    ]
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("prepared", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reuse", action="store_true")
    parser.add_argument("--receiver", action="store_true")
    args = parser.parse_args()
    if args.receiver:
        receiver(args.prepared, args.output)
        sys.exit()
    subprocess.run(
        ["cargo", "build", "--locked", "--release", "--bin", "intarsia"], check=True
    )
    args.output.mkdir(exist_ok=True)
    measure(args.prepared, args.output, args.reuse)
