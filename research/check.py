"""Replay three frozen release pairs without installing or executing the wheels."""

import argparse
import hashlib
import io
import subprocess
import tempfile
import zipfile
from pathlib import Path
from urllib.request import urlopen

import orders
import pipeline
from bench import benchmark
from records import export
from reference import generate


def extract(row, path):
    url, digest, size, member, length = row.split()
    with urlopen(url, timeout=60) as response:
        data = response.read(int(size) + 1)
    if len(data) != int(size) or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"unexpected download for {url}")
    with zipfile.ZipFile(io.BytesIO(data)) as wheel:
        binary = wheel.read(member)
    if len(binary) != int(length):
        raise ValueError(member)
    path.write_bytes(binary)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--bench", action="store_true")
    mode.add_argument("--pipeline", action="store_true")
    mode.add_argument("--orders", action="store_true")
    args = parser.parse_args()
    rows = Path(__file__).with_name("wheels.txt").read_text().splitlines()
    if args.orders:
        rows.extend(
            Path(__file__).with_name("order-wheels.txt").read_text().splitlines()
        )
    for before, after in zip(rows[::2], rows[1::2], strict=True):
        with tempfile.TemporaryDirectory() as tmp:
            old, new, patch = (Path(tmp) / name for name in ("old", "new", "patch"))
            extract(before, old)
            extract(after, new)
            if args.orders:
                label = before.split()[0].rsplit("/", 1)[1].split("-")
                name = label[0].replace("_", "-") + "-" + label[1]
                growth = max(0, new.stat().st_size - old.stat().st_size)
                budget = new.stat().st_size // 100
                if growth > budget:
                    print(name, "infeasible", growth, budget, flush=True)
                    continue
                records = Path(tmp) / "matches"
                export(old, new, records)
                orders.compare(old, new, records, name)
                continue
            if args.pipeline:
                pipeline.benchmark(
                    old, new, after.split()[3].split("/")[0].replace("_", "-"), 3
                )
                continue
            if args.bench:
                records = Path(tmp) / "matches"
                print(after.split()[3], flush=True)
                export(old, new, records)
                benchmark(old, new, records, Path(tmp))
                continue
            generate(old, new, patch)
            print(after.split()[3], patch.stat().st_size, "patch bytes", flush=True)
            subprocess.run(
                ["target/release/intarsia", "verify", old, patch, new], check=True
            )


if __name__ == "__main__":
    main()
