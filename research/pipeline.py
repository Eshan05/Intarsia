"""Run complete generation in fresh processes. Verification is outside the timer."""

import argparse
import hashlib
import json
import resource
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter


def worker(mode, old, target, patch):
    import lzma

    import records
    import reference
    from detools import create

    result = {"pipeline": mode, "bridge_bytes": 0}
    phases = {}

    def timed(module, name, phase):
        original = getattr(module, name)

        def run(*args, **kwargs):
            start = perf_counter()
            value = original(*args, **kwargs)
            phases[phase] = phases.get(phase, 0) + perf_counter() - start
            return value

        setattr(module, name, run)

    timed(create, "create_suffix_array", "suffix")
    timed(create.bsdiff, "create_patch", "diff")
    timed(reference, "create_chunks", "match")
    timed(reference, "encode", "encode")
    timed(records, "export", "export")
    timed(lzma.LZMAFile, "write", "lzma")
    timed(lzma.LZMAFile, "close", "lzma")

    launch = subprocess.run

    def planner(cmd, **kwargs):
        start = perf_counter()
        child = launch(cmd, **kwargs)
        phases["plan"] = perf_counter() - start
        result["bridge_bytes"] = cmd[1].stat().st_size + cmd[3].stat().st_size
        return child

    subprocess.run = planner
    start = perf_counter()
    (reference if mode == "python" else records).generate(old, target, patch)
    result["generation"] = perf_counter() - start
    # The detools 0.53.1 mmap matcher holds both temporary files concurrently.
    # The bridge has only its eight-byte records header at that point.
    result["matcher_bytes"] = 4 * (old.stat().st_size + 1) + target.stat().st_size + 1
    phases["plan"] = phases.get("plan", phases.get("encode", 0) - phases["lzma"])
    if mode == "rust":
        phases["record_export"] = phases.pop("export") - phases["match"]
    else:
        phases.pop("encode")
    result.update(phases)
    unit = 1048576 if sys.platform == "darwin" else 1024
    result["parent_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / unit
    result["child_mib"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / unit
    print(json.dumps(result))


def trial(mode, old, target, patch):
    cmd = [sys.executable, __file__, old, target, "--worker", mode, "--patch", patch]
    start = perf_counter()
    run = subprocess.run(cmd, check=True, capture_output=True, text=True)
    wall = perf_counter() - start
    row = json.loads(run.stdout)
    subprocess.run(
        ["target/release/intarsia", "verify", old, patch, target],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    with patch.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    row.update(wall=wall, patch_bytes=patch.stat().st_size, sha256=digest)
    return row


def benchmark(old, target, label, repeats):
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(repeats):
            for mode in ("python", "rust") if i % 2 == 0 else ("rust", "python"):
                row = trial(mode, old, target, Path(tmp) / f"{mode}-{i}.v3")
                print(json.dumps(dict(pair=label, repeat=i + 1, **row)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("old", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--label", default="local")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--worker", choices=("python", "rust"), help=argparse.SUPPRESS)
    parser.add_argument("--patch", type=Path, help=argparse.SUPPRESS)
    a = parser.parse_args()
    if a.worker:
        worker(a.worker, a.old, a.target, a.patch)
    else:
        benchmark(a.old, a.target, a.label, a.repeats)
