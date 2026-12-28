"""Compare bounded directory partitions against an existing verified patch."""

import argparse
import contextlib
import csv
import itertools
import json
import lzma
import shutil
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import budget
from chrome_profiles import encode
from chrome_updater import NEW, OLD
from directory import (
    PROFILE,
    B,
    header,
    inventory,
    layout,
    project,
    receiver,
    span,
    verify,
    write_patch,
)
from records import export

# Bound new matcher jobs. Larger singleton streams stay in the incumbent.
MAX_JOB = 128 << 20
SPLIT = 1 << 20


def partitions(rows):
    """Yield deterministic partitions, keeping lexicographic order within streams."""
    small = []
    singles = []
    folders = {}
    for row in rows:
        if span(*row[1:]) >= SPLIT:
            singles.append([row])
        else:
            small.append(row)
            folders.setdefault(Path(row[0]).parts[0], []).append(row)
    yield "merged", [rows]
    yield "size", singles + ([small] if small else [])
    yield "size_folder", singles + list(folders.values())
    all_folders = {}
    for row in rows:
        all_folders.setdefault(Path(row[0]).parts[0], []).append(row)
    yield "folder", list(all_folders.values())


def generate_group(task):
    folder, bins, old, new, rows, balances = task
    folder.mkdir()
    for side, root in enumerate((old, new)):
        project(root, rows, side, folder / ("old", "new")[side])
    export(folder / "old", folder / "new", folder / "records")
    target = (folder / "new").read_bytes()
    results = {}
    for balance in balances:
        cap = min(balance, len(target)) // B * B
        if cap in results:
            continue
        candidate, _, _ = budget.instructions(
            bins, folder / "records", folder / "new", target, cap, 0
        )
        raw = folder / "filtered"
        raw.write_bytes(candidate)
        del candidate
        path = folder / f"{cap}.lzma"
        encode(raw, path, PROFILE, raw=True)
        results[cap] = path
        print(
            folder.name,
            len(rows),
            cap,
            path.stat().st_size,
            file=sys.stderr,
            flush=True,
        )
    return results


def key(rows):
    return tuple(row[0] for row in rows)


def candidates(rows):
    fixed = [r for r in rows if span(*r[1:]) > MAX_JOB]
    active = [r for r in rows if r not in fixed and span(*r[1:])]
    result = {}
    for name, groups in partitions(active):
        if groups and all(0 < sum(span(*r[1:]) for r in g) <= MAX_JOB for g in groups):
            result[name] = [[r] for r in fixed] + groups
    return result


def build_groups(work, old, new, rows, balances):
    plans = candidates(rows)
    distinct = {
        key(g): g
        for groups in plans.values()
        for g in groups
        if sum(span(*r[1:]) for r in g) <= MAX_JOB
    }
    ordered = sorted(distinct.values(), key=lambda g: -sum(span(*r[1:]) for r in g))
    tasks = [
        (work / f"g{i}", work / "build/target/release", old, new, g, balances)
        for i, g in enumerate(ordered)
    ]
    with ThreadPoolExecutor(max_workers=3) as pool:
        return {
            key(g): paths for g, paths in zip(ordered, pool.map(generate_group, tasks))
        }


def unpack(patch, work, after, moves):
    streams = []
    with patch.open("rb") as f:
        magic, n = struct.unpack("<4sI", f.read(8))
        target, renames, groups = json.loads(lzma.decompress(f.read(n)))
        if magic != b"ID01" or (target, renames) != (after, moves):
            raise ValueError("incumbent mismatch")
        for i, (rows, size, padded) in enumerate(groups):
            path = work / f"base-{i}"
            data = f.read(size)
            if len(data) != size:
                raise ValueError("short incumbent")
            path.write_bytes(data)
            streams.append((rows, path, padded))
        if f.read(1):
            raise ValueError("trailing bytes")
    return streams


def covers(remaining, choices):
    """Enumerate disjoint stream sets once, anchored by the first uncovered path."""
    if not remaining:
        yield []
        return
    anchor = min(remaining)
    for names, stream in choices.items():
        if anchor in names and names <= remaining:
            for rest in covers(remaining - names, choices):
                yield [stream, *rest]


def score(after, moves, streams):
    return len(header(after, moves, streams)) + sum(
        path.stat().st_size for _, path, _ in streams
    )


def search(rows, after, moves, base, generated, balance):
    choices = {frozenset(key(rs)): [(rs, path, padded)] for rs, path, padded in base}
    by_name = {r[0]: r for r in rows}
    for names, options in generated.items():
        for cap, path in options.items():
            if cap <= balance:
                choices.setdefault(frozenset(names), []).append(
                    ([by_name[p] for p in names], path, True)
                )
    # The manifest encodes ordered rows, length and padding. Equal descriptors
    # share a score, but different payloads still need independent verification.
    for names, options in choices.items():
        descriptors = {}
        for rs, path, padded in options:
            descriptor = (path.stat().st_size, tuple(map(tuple, rs)), padded)
            descriptors.setdefault(descriptor, []).append((rs, path, padded))
        choices[names] = [
            descriptors[d] for d in sorted(descriptors, key=lambda d: d[0])
        ]
    known = {
        frozenset(frozenset(key(g)) for g in groups): name
        for name, groups in candidates(rows).items()
    }
    target = frozenset(p for p, m, n in rows if span(m, n))
    for groups in covers(target, choices):
        # Header size depends on the whole ordered list of stream descriptors.
        # Stream bytes alone are a lower bound for pruning larger combinations.
        winner = None
        for variants in itertools.product(*groups):
            streams = tuple(group[0] for group in variants)
            if (
                winner
                and sum(path.stat().st_size for _, path, _ in streams) >= winner[0]
            ):
                continue
            size = score(after, moves, streams)
            if winner is None or size < winner[0]:
                name = known.get(
                    frozenset(frozenset(key(g)) for g, _, _ in streams), "hybrid"
                )
                winner = (size, name, variants)
        if winner:
            yield winner


def verify_variants(binary, old, new, dest, limit, after, moves, size, variants):
    # Only expand equal-score alternatives if an earlier payload failed.
    for streams in itertools.product(*variants):
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            patch = Path(tmp) / "candidate"
            write_patch(patch, after, moves, streams)
            if patch.stat().st_size != size:
                raise ValueError("incorrect score")
            try:
                result = verify(binary, old, new, patch, limit)
            except (subprocess.CalledProcessError, ValueError) as exc:
                print(dest.name, exc, file=sys.stderr)
                continue
            patch.rename(dest)
            return result
    return None


def trial(v, incumbent, work, generated):
    old, new = v / OLD, v / NEW
    after = inventory(new)
    moves, rows, limits = layout(inventory(old), after)
    growth = sum(max(n - m, 0) for _, m, n in rows)
    binary = receiver(work)
    base = unpack(incumbent, work, after, moves)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "basis",
            "strategy",
            "group_counts",
            "transfer",
            "verified_files",
            "charged",
            "selected",
        ]
    )
    for label, limit in zip(("changed", "whole"), limits):
        baseline = verify(binary, old, new, incumbent, limit)
        ranked = sorted(
            search(rows, after, moves, base, generated, limit - growth),
            key=lambda item: item[0],
        )
        best = baseline[5]
        chosen = None
        checked = {}
        for i, (size, _, variants) in enumerate(ranked):
            if size >= best:
                break
            checked[i] = verify_variants(
                binary,
                old,
                new,
                work / f"{label}-{i}",
                limit,
                after,
                moves,
                size,
                variants,
            )
            if checked[i] is not None:
                chosen = i
                break
        winner = incumbent if chosen is None else work / f"{label}-{chosen}"
        shutil.copyfile(winner, work / label)

        def report(name, streams, size, result, selected, label=label):
            counts = "+".join(str(len(rs)) for rs, _, _ in streams)
            writer.writerow(
                [
                    label,
                    name,
                    counts,
                    size,
                    result[-1] if result else "",
                    result[3] if result else "",
                    int(selected),
                ]
            )

        report("incumbent", base, baseline[5], baseline, chosen is None)
        for i, (size, name, variants) in enumerate(ranked):
            report(
                name,
                (group[0] for group in variants),
                size,
                checked.get(i),
                chosen == i,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("versions", "incumbent", "work"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    args.work.mkdir()
    subprocess.run(
        ["cargo", "build", "--locked", "--release", "--bin", "sequence"], check=True
    )
    with contextlib.redirect_stdout(sys.stderr):
        budget.build(args.work / "build")
    _, rows, limits = layout(
        inventory(args.versions / OLD), inventory(args.versions / NEW)
    )
    growth = sum(max(n - m, 0) for _, m, n in rows)
    if growth > min(limits):
        raise ValueError("infeasible growth")
    generated = build_groups(
        args.work,
        args.versions / OLD,
        args.versions / NEW,
        rows,
        [n - growth for n in limits],
    )
    trial(args.versions, args.incumbent, args.work, generated)
