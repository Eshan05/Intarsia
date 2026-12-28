"""Exact interval allocation pilot. Keep the Rust planner and write order frozen."""

import argparse
import csv
import itertools
import lzma
import random
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from collections import Counter
from pathlib import Path

from diagnose import blocks, matches
from orders import verify
from ortools.graph.python.min_cost_flow import SimpleMinCostFlow
from records import export
from reference import B, emit

FIELDS = [
    "case",
    "slots",
    "intervals",
    "choices",
    "greedy_gain",
    "exact_gain",
    "greedy_bytes",
    "exact_bytes",
    "minimum_bytes",
    "solve_ms",
]


def intervals(steps, target):
    start = {}
    end = {}
    gain = Counter()
    for i, (k, parts) in enumerate(steps):
        pos = k * B
        for src, data in parts:
            j = src // B
            if src >= 0 and j in start:
                end[j] = i
                gain[j] += len(zlib.compress(target[pos : pos + len(data)], 1)) - len(
                    zlib.compress(data, 1)
                )
            pos += len(data)
        start[k] = i
    return start, end, gain


def optimize(start, end, gain, cap):
    # Capacity only changes at an interval endpoint. Contract idle stretches.
    useful = [k for k in end if gain[k] > 0]
    if not useful or cap == 0:
        return set()
    times = sorted({t for k in useful for t in (start[k], end[k])})
    node = {t: i for i, t in enumerate(times)}
    flow = SimpleMinCostFlow()
    for i in range(len(times) - 1):
        flow.add_arc_with_capacity_and_unit_cost(i, i + 1, cap, 0)
    arcs = {
        k: flow.add_arc_with_capacity_and_unit_cost(
            node[start[k]], node[end[k]], 1, -gain[k]
        )
        for k in useful
    }
    flow.set_node_supply(0, cap)
    flow.set_node_supply(len(times) - 1, -cap)
    if flow.solve() != flow.OPTIMAL:
        raise RuntimeError("no optimal flow")
    return {k for k, arc in arcs.items() if flow.flow(arc)}


def enumerate_sets(start, end, cap):
    for n in range(len(end) + 1):
        for keys in itertools.combinations(end, n):
            if all(
                sum(start[j] <= start[k] < end[j] for j in keys) <= cap for k in keys
            ):
                yield frozenset(keys)


def trial(label, old, new, records, mode, work, exhaustive=False):
    raw = work / "rust"
    subprocess.run(
        ["target/release/plan", records, new, raw, mode],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    groups = matches(records)
    steps = []
    greedy = set()
    with raw.open("rb") as f:
        _, capacity, count = struct.unpack("<III", f.read(12))
        for k, slot, _ in blocks(f, count):
            steps.append((k, groups[k]))
            if slot >= 0:
                greedy.add(k)
    cap = capacity // B
    target = new.read_bytes()
    start, end, gain = intervals(steps, target)
    t = time.perf_counter()
    exact = optimize(start, end, gain, cap)
    ms = round((time.perf_counter() - t) * 1000, 3)

    def score(keys):
        return sum(gain[k] for k in keys)

    def measure(keys):
        patch = work / "candidate.v3"
        with lzma.open(patch, "wb", format=lzma.FORMAT_ALONE) as f:
            for block in emit(target, cap, steps, keys, end):
                f.write(block)
        verify(old, new, patch)
        return patch.stat().st_size

    if score(exact) < score(greedy):
        raise ValueError("flow worse than feasible choice")
    choices = minimum = ""
    if exhaustive:
        sizes = {s: measure(s) for s in enumerate_sets(start, end, cap)}
        if score(exact) != max(map(score, sizes)):
            raise ValueError("flow disagrees with enumeration")
        choices = len(sizes)
        minimum = min(sizes.values())
        baseline = sizes[frozenset(greedy)]
        result = sizes[frozenset(exact)]
    else:
        baseline = measure(greedy)
        result = measure(exact) if exact != greedy else baseline
    return [
        label,
        cap,
        len(end),
        choices,
        score(greedy),
        score(exact),
        baseline,
        result,
        minimum,
        ms,
    ]


def small(seed, cap, work):
    # Eight active blocks, with an unchanged prefix to fund one or two slots.
    rng = random.Random(seed)
    prefix = 100 * cap - 8
    source = [rng.randbytes(B) for _ in range(8)]
    old, new, records = (work / n for n in ("old", "new", "matches"))
    old.write_bytes(bytes(prefix * B) + b"".join(source))
    target = bytearray(prefix * B)
    mapping = list(range(8))
    rng.shuffle(mapping)
    size = old.stat().st_size
    data = bytearray(struct.pack("<II", size, size))
    for k in range(prefix):
        data += struct.pack("<iH", k * B, B) + bytes(B)
    for j in mapping:
        changed = rng.choice([0, 32, 256, 1024, 2048, 3584, 4096])
        residual = rng.randbytes(changed) + bytes(B - changed)
        target.extend((x + y) % 256 for x, y in zip(source[j], residual, strict=True))
        data += struct.pack("<iH", (prefix + j) * B, B) + residual
    new.write_bytes(target)
    records.write_bytes(data)
    return trial(f"seed-{seed}", old, new, records, "forward", work, True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pair", nargs=3, metavar=("NAME", "OLD", "NEW"))
    parser.add_argument("--records", type=Path)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(FIELDS)
    if args.pair:
        name, a, b = args.pair
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            path = args.records or directory / "matches"
            if not args.records:
                export(Path(a), Path(b), path)
            writer.writerow(trial(name, Path(a), Path(b), path, "adaptive", directory))
    else:
        for slots in (1, 2):
            for seed in range(16):
                with tempfile.TemporaryDirectory() as tmp:
                    writer.writerow(small(seed, slots, Path(tmp)))
                    sys.stdout.flush()
