"""Compare planner processes with shared records and an identical final compressor."""

import argparse
import hashlib
import lzma
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def measure(cmd):
    start = time.perf_counter()
    pid = os.posix_spawn(cmd[0], cmd, os.environ)
    _, status, usage = os.wait4(pid, 0)
    wall = time.perf_counter() - start
    if status:
        raise RuntimeError(f"planner failed: {cmd}")
    return wall, usage.ru_maxrss / (1048576 if sys.platform == "darwin" else 1024)


def benchmark(old, target, records, work):
    commands = {
        "rust": ["target/release/plan", str(records), str(target)],
        "python": [
            sys.executable,
            "research/records.py",
            "python",
            str(records),
            str(target),
        ],
    }
    results = {name: [] for name in commands}
    for i in range(3):
        for name in list(commands) if i % 2 == 0 else reversed(commands):
            raw = work / f"{name}.raw"
            sample = measure([*commands[name], str(raw)])
            results[name].append(sample)
            print(name, *sample, flush=True)
            if i < 2:
                raw.unlink()
    for name, samples in results.items():
        raw = work / f"{name}.raw"
        patch = work / f"{name}.v3"
        with (
            raw.open("rb") as src,
            lzma.open(patch, "xb", format=lzma.FORMAT_ALONE) as out,
        ):
            shutil.copyfileobj(src, out)
        subprocess.run(
            ["target/release/intarsia", "verify", old, patch, target], check=True
        )
        with patch.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        print(
            name,
            "median seconds, median peak MiB, bytes, sha256",
            *[statistics.median(col) for col in zip(*samples, strict=True)],
            patch.stat().st_size,
            digest,
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("old", "target", "records"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.records.parent) as tmp:
        benchmark(args.old, args.target, args.records, Path(tmp))
