"""Run the frozen holdout trial on individual large Linux binaries."""

import argparse
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

from holdout import MODES, ROOT, extract, trial


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--project")
    args = parser.parse_args()
    for name in ("holdout", "large"):
        subprocess.run(
            ["shasum", "-a", "256", "-c", ROOT / f"{name}.sha256"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    pairs = [line.split() for line in (ROOT / "large.txt").read_text().splitlines()]
    if args.project and args.project not in {p[0] for p in pairs}:
        parser.error("unknown project")
    fields = [
        "project",
        "old_bytes",
        "new_bytes",
        "status",
        "growth",
        "budget",
        "match_s",
    ] + [m + s for m in MODES for s in ("", "_s", "_scratch")]
    writer = csv.DictWriter(sys.stdout, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for i, (project, v1, v2) in enumerate(pairs):
        if args.project and args.project != project:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            old, new = work / "old", work / "new"
            rows = (ROOT / "large-wheels.txt").read_text().splitlines()
            for v, path in ((v1, old), (v2, new)):
                key = f"{project}-{v}"
                [entry] = [line for line in rows if line.startswith(key + " ")]
                extract(
                    entry.split(" ", 1)[1],
                    path,
                    args.cache / f"{key}.whl" if args.cache else None,
                )
                with path.open("rb") as src:
                    if src.read(4) != b"\x7fELF":
                        raise ValueError(f"{key}: expected ELF")
            sizes = [p.stat().st_size for p in (old, new)]
            if all(100 * 2**20 <= n <= 500 * 2**20 for n in sizes):
                row = trial(i, project, old, new, work)
            else:
                row = {"project": project, "status": "outside-range"}
            writer.writerow(dict(row, old_bytes=sizes[0], new_bytes=sizes[1]))
            sys.stdout.flush()


if __name__ == "__main__":
    main()
