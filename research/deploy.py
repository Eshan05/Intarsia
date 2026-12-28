"""Paced local pipes into fresh in-place installers. Trusted fixtures only."""

import argparse
import csv
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter, sleep

import detools
from detools.apply import read_header_in_place
from holdout import ROOT, extract
from match_cost import compress
from records import export
from sequence import propose

PROJECTS = ("frozenlist", "asyncpg", "kiwisolver")
RATES = (0, 2, 20)
TOOLS = ("sequence", "detools")
REPEATS = 3


def build(base):
    # Signal readiness after provisioning the disposable image. Use stdin
    # directly to avoid reopening a pipe through /dev/stdin on other systems.
    for name in ("Cargo.toml", "Cargo.lock"):
        shutil.copyfile(name, base / name)
    (base / "src").mkdir()
    source = Path("src/main.rs").read_text()
    for before, after in (
        (
            "let input = BufReader::new(File::open(patch)?);",
            'check(patch == "-")?; let input = BufReader::new(io::stdin());',
        ),
        (
            "    install(&mut stream,",
            '    println!("ready"); std::io::Write::flush(&mut io::stdout())?;\n    install(&mut stream,',
        ),
    ):
        if source.count(before) != 1:
            raise ValueError("unexpected verifier source")
        source = source.replace(before, after)
    (base / "src/main.rs").write_text(source)
    subprocess.run(["cargo", "build", "--locked", "--release"], cwd=base, check=True)
    return base / "target/release/intarsia"


def generate(work, tool, layout):
    old, new = work / "old", work / "new"
    path = work / tool
    m, n = old.stat().st_size, new.stat().st_size
    count, segment = layout
    start = perf_counter()
    if tool == "sequence":
        records, raw, filtered = work / "records", work / "raw", work / "filtered"
        export(old, new, records)
        subprocess.run(
            ["target/release/plan", records, new, raw, "adaptive"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        filtered.write_bytes(propose(raw.read_bytes(), new.read_bytes())[2])
        compress(filtered, path)
    else:
        size = count * segment
        if not max(m, n) <= size <= m + n // 100:
            raise ValueError("layout outside allowance")
        with old.open("rb") as a, new.open("rb") as b, path.open("xb") as out:
            detools.create_patch(
                a,
                b,
                out,
                patch_type="in-place",
                suffix_array_algorithm="sais",
                memory_size=size,
                segment_size=segment,
                minimum_shift_size=segment,
            )
        with path.open("rb") as f:
            if read_header_in_place(f) != ("lzma", size, segment, segment, m, n):
                raise ValueError("layout mismatch")
    return round(perf_counter() - start, 6)


class Image:
    def __init__(self, file, limit):
        self.file = file
        self.limit = limit

    def write(self, data):
        if self.file.tell() + len(data) > self.limit:
            raise ValueError("image overflow")
        return self.file.write(data)

    def __getattr__(self, key):
        return getattr(self.file, key)


def receive(work, size):
    old, new = work / "old", work / "new"
    m, n = old.stat().st_size, new.stat().st_size
    if not max(m, n) <= size <= m + n // 100:
        raise ValueError("excess storage")
    with tempfile.TemporaryFile() as f, old.open("rb") as a, new.open("rb") as b:
        shutil.copyfileobj(a, f)
        f.seek(0)
        print("ready", flush=True)
        f.truncate(size)
        if (
            detools.apply_patch_in_place(Image(f, size), sys.stdin.buffer) != n
            or f.seek(0, 2) != size
        ):
            raise ValueError("wrong size")
        f.truncate(n)
        f.seek(0)
        for _ in range(0, n, 65536):
            if f.read(65536) != b.read(65536):
                raise ValueError("reconstruction failed")
        print("verified")


def run(command, payload, rate):
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0
    ) as child:
        if child.stdout.readline() != b"ready\n":
            raise RuntimeError("receiver failed to start")
        start = perf_counter()
        sent = 0
        while sent < len(payload):
            stop = min(sent + 4096, len(payload))
            if rate:
                delay = stop * 8 / (rate * 1e6) - (perf_counter() - start)
                if delay > 0:
                    sleep(delay)
            sent += child.stdin.write(payload[sent:stop])
        child.stdin.close()
        delivered = perf_counter() - start
        result = child.stdout.readline()
        elapsed = perf_counter() - start
        _, status, usage = os.wait4(child.pid, 0)
        child.returncode = os.waitstatus_to_exitcode(status)
        if child.returncode or not result.startswith(b"verified"):
            raise RuntimeError(result)
        rss = usage.ru_maxrss / (1048576 if sys.platform == "darwin" else 1024)
        return round(delivered, 6), round(elapsed, 6), round(rss, 3)


def benchmark(cache):
    subprocess.run(
        [
            "shasum",
            "-a",
            "256",
            "-c",
            "research/sequence.sha256",
            "research/sequence-competitors.sha256",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(["cargo", "build", "--locked", "--release", "--bins"], check=True)
    pairs = (ROOT / "sequence-holdout.txt").read_text().splitlines()
    wheels = (ROOT / "sequence-wheels.txt").read_text().splitlines()
    with (ROOT / "sequence-competitors.csv").open() as f:
        refs = list(csv.DictReader(f))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "project",
            "tool",
            "mbps",
            "repeat",
            "bytes",
            "extra",
            "generation_s",
            "send_s",
            "completion_s",
            "rss_mib",
        ]
    )
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        installer = build(base)
        for pair, a, b, r in zip(pairs, wheels[::2], wheels[1::2], refs, strict=True):
            name, v1, v2 = pair.split()
            if name not in PROJECTS:
                continue
            if r["project"] != name:
                raise ValueError(name)
            work = base / name
            work.mkdir()
            for line, v, dest in ((a, v1, "old"), (b, v2, "new")):
                extract(line, work / dest, cache / f"{name}-{v}.whl" if cache else None)
            count = min((4, 8, 16, 32, 64), key=lambda k: int(r[f"det{k}"]))
            segment = int(r[f"segment{count}"])
            size = count * segment
            commands = {
                "sequence": [installer, "verify", work / "old", "-", work / "new"],
                "detools": [
                    sys.executable,
                    __file__,
                    "--receive",
                    work,
                    "--size",
                    str(size),
                ],
            }
            generation = {}
            patches = {}
            for tool in TOOLS:
                generation[tool] = generate(work, tool, (count, segment))
                patches[tool] = (work / tool).read_bytes()
                if len(patches[tool]) != int(
                    r["sequence" if tool == "sequence" else f"det{count}"]
                ):
                    raise ValueError("patch size drift")
            print(name, generation, file=sys.stderr, flush=True)
            for rep in range(REPEATS):
                for i in range(len(RATES)):
                    rate = RATES[(i + rep) % len(RATES)]
                    for tool in TOOLS[:: 1 if (i + rep) % 2 == 0 else -1]:
                        metrics = run(commands[tool], patches[tool], rate)
                        extra = (
                            int(r["scratch"]) + int(r["growth"])
                            if tool == "sequence"
                            else size - int(r["old"])
                        )
                        writer.writerow(
                            [
                                name,
                                tool,
                                rate,
                                rep + 1,
                                len(patches[tool]),
                                extra,
                                generation[tool],
                                *metrics,
                            ]
                        )
                        sys.stdout.flush()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path)
    p.add_argument("--receive", type=Path)
    p.add_argument("--size", type=int)
    args = p.parse_args()
    if args.receive:
        receive(args.receive, args.size)
    else:
        benchmark(args.cache)
