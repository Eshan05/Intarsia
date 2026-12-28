"""Replay the frozen release comparison from the repository root."""

import argparse
import csv
import hashlib
import io
import lzma
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from time import perf_counter
from urllib.request import urlopen

from orders import verify
from records import export

ROOT = Path(__file__).parent
MODES = ["weighted", "forward", "reverse"]


def extract(row, path, local):
    url, digest, size, member, n = row.split()
    if local:
        data = local.read_bytes()
    else:
        with urlopen(url, timeout=120) as response:
            data = response.read(int(size) + 1)
    if len(data) != int(size) or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(url)
    with zipfile.ZipFile(io.BytesIO(data)) as wheel:
        binary = wheel.read(member)
    if len(binary) != int(n):
        raise ValueError(member)
    path.write_bytes(binary)


def trial(index, project, old, new, work):
    growth = max(0, new.stat().st_size - old.stat().st_size)
    budget = new.stat().st_size // 100
    row = {"project": project, "growth": growth, "budget": budget}
    if growth > budget:
        return dict(row, status="infeasible")
    if old.read_bytes() == new.read_bytes():
        return dict(row, status="unchanged")
    records = work / "matches"
    start = perf_counter()
    export(old, new, records)
    row["match_s"] = round(perf_counter() - start, 6)
    i = index % 3
    for mode in MODES[i:] + MODES[:i]:
        raw = work / mode
        patch = raw.with_suffix(".v3")
        start = perf_counter()
        subprocess.run(["target/release/plan", records, new, raw, mode], check=True)
        with (
            raw.open("rb") as src,
            lzma.open(patch, "xb", format=lzma.FORMAT_ALONE) as out,
        ):
            shutil.copyfileobj(src, out)
        row[mode + "_s"] = round(perf_counter() - start, 6)
        row[mode] = patch.stat().st_size
        report = verify(old, new, patch)
        scratch = int(report.split("scratch ")[1].split(",")[0])
        if growth + scratch > budget:
            raise ValueError(report)
        row[mode + "_scratch"] = scratch
    return dict(row, status="verified")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--cache", type=Path, help="local wheels named PROJECT-VERSION.whl"
    )
    args = parser.parse_args()
    subprocess.run(
        ["shasum", "-a", "256", "-c", ROOT / "holdout.sha256"],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    pairs = (ROOT / "holdout.txt").read_text().splitlines()
    rows = (ROOT / "holdout-wheels.txt").read_text().splitlines()
    fields = ["project", "status", "growth", "budget", "match_s"] + [
        m + s for m in MODES for s in ("", "_s", "_scratch")
    ]
    writer = csv.DictWriter(sys.stdout, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for i, (pair, a, b) in enumerate(zip(pairs, rows[::2], rows[1::2], strict=True)):
        project, v1, v2 = pair.split()
        if a == b == "missing":
            writer.writerow({"project": project, "status": "missing"})
            continue
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            old, new = work / "old", work / "new"
            for v, row, path in ((v1, a, old), (v2, b, new)):
                extract(
                    row, path, args.cache / f"{project}-{v}.whl" if args.cache else None
                )
            writer.writerow(trial(i, project, old, new, work))
            sys.stdout.flush()


if __name__ == "__main__":
    main()
