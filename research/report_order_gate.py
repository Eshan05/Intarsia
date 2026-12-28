"""Check the frozen comparisons and apply the two promotion thresholds."""

import argparse
import csv
import json
import lzma
import struct
import subprocess
import sys
import tempfile
import zlib
from collections import Counter
from operator import itemgetter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).parent
MODES = ("fast", "full", "screened")
FIELDS = [
    "project",
    "platform",
    "old",
    "new",
    "status",
    "target",
    "growth",
    "limit",
    "first_order",
    "second_order",
    "first_score",
    "second_score",
    "reason",
    "fast",
    "full",
    "screened",
    "fast_scratch",
    "full_scratch",
    "screened_scratch",
]
TIMING = [
    "project",
    "platform",
    "round",
    "mode",
    "ns",
    "python_peak_bytes",
    "largest_child_bytes",
]
ORDERS = {"w1", "w16", "forward", "reverse"}
RULES = {"order-gate": "raw", "priced-order": "priced", "lzma-order": "lzma"}
ADMIT = {"close", "reverse", "keep"}


def add_study_flags(parser):
    how = parser.add_mutually_exclusive_group()
    parser.set_defaults(study="order-gate")
    how.add_argument(
        "--priced",
        action="store_const",
        dest="study",
        const="priced-order",
        help="score the final instructions with zlib",
    )
    how.add_argument(
        "--lzma",
        action="store_const",
        dest="study",
        const="lzma-order",
        help="score the final instructions with fast LZMA",
    )


def projects(study):
    text = (ROOT / f"{study}-protocol.md").read_text()
    return text.split("```text\n")[1].split("```")[0].split()


def check_result(pair, row, *, study="order-gate"):
    if len(pair) != 6 or pair[:4] != [row[k] for k in FIELDS[:4]]:
        raise ValueError("release or platform mismatch")
    if None in row or any(row[k] is None for k in FIELDS):
        raise ValueError("malformed result")
    status = row["status"]
    if "missing" in pair[4:]:
        if status != "missing" or any(row[k] for k in FIELDS[5:]):
            raise ValueError("unexpected data for missing input")
        return
    old, new = (int(s.split()[-1]) for s in pair[4:])
    growth, limit = max(0, new - old), new // 100
    if [int(row[k]) for k in FIELDS[5:8]] != [new, growth, limit]:
        raise ValueError("growth or budget mismatch")
    if status != "verified":
        if any(row[k] for k in FIELDS[8:]) or not (
            (status == "unchanged" and old == new)
            or (status == "infeasible" and growth > limit)
        ):
            raise ValueError("unexpected exclusion")
        return

    first, second = row["first_order"], row["second_order"]
    reason = row["reason"]
    if first not in ORDERS:
        raise ValueError("invalid first candidate")
    if second:
        score, other = int(row["first_score"]), int(row["second_score"])
        if second not in ORDERS - {first} or min(score, other) <= 0:
            raise ValueError("invalid second candidate")
        if study == "lzma-order":
            if reason != ("keep" if other <= score else "skip"):
                raise ValueError("inconsistent fast LZMA decision")
        elif study == "priced-order":
            # Rewriting the instructions can reverse the planner's ranking.
            expected = "close" if other <= score + score // 200 else "skip"
            if reason != expected:
                raise ValueError("inconsistent priced decision")
        else:
            close = other <= score + score // 100
            valid = {"close"} if close else {"skip", "reverse"}
            if other < score or reason not in valid:
                raise ValueError("inconsistent raw decision")
            if {first, second} == {"forward", "reverse"} and reason == "skip":
                raise ValueError("skipped a reversal")
    elif reason != "single" or row["second_score"] or row["full"] != row["fast"]:
        raise ValueError("invalid single-order trial")
    elif study != "order-gate" and row["first_score"]:
        raise ValueError("a single order needs no post-pricing score")
    elif study == "order-gate" and int(row["first_score"]) <= 0:
        raise ValueError("missing planner score")

    expected = "full" if reason in ADMIT else "fast"
    if not 0 < int(row["full"]) <= int(row["fast"]) or row["screened"] != row[expected]:
        raise ValueError("wrong selected length")
    if row["screened_scratch"] != row[expected + "_scratch"]:
        raise ValueError("scratch differs from selected patch")
    if row["full"] == row["fast"] and row["full_scratch"] != row["fast_scratch"]:
        raise ValueError("tied patch changed scratch")
    for mode in MODES:
        scratch = int(row[mode + "_scratch"])
        if scratch % 4096 or not 0 <= scratch <= limit - growth:
            raise ValueError("invalid storage charge")


def read(results, timing, *, study="order-gate"):
    with (ROOT / f"{study}.tsv").open() as inputs, results.open() as data:
        manifest = list(csv.reader(inputs, delimiter="\t"))
        expected = [
            (name, platform)
            for name in projects(study)
            for platform in ("mac", "linux")
        ]
        if [tuple(p[:2]) for p in manifest] != expected:
            raise ValueError("manifest differs from protocol")
        records = csv.DictReader(data)
        if records.fieldnames != FIELDS:
            raise ValueError("unexpected result fields")
        rows = list(records)
        for pair, row in zip(manifest, rows, strict=True):
            check_result(pair, row, study=study)
    eligible = [r for r in rows if r["status"] == "verified"]
    with timing.open() as f:
        costs = csv.DictReader(f)
        if costs.fieldnames != TIMING:
            raise ValueError("unexpected timing fields")
        rss = ("python_peak_bytes", "largest_child_bytes")
        for index, row in enumerate(eligible):
            row["times"] = {mode: [] for mode in MODES}
            row["peaks"] = {mode: [0, 0] for mode in MODES}
            for i in range(len(MODES)):
                for position in range(len(MODES)):
                    mode = MODES[(index + i + position) % len(MODES)]
                    entry = next(costs, None)
                    if (
                        entry is None
                        or None in entry
                        or None in entry.values()
                        or entry["mode"] != mode
                        or int(entry["round"]) != i + 1
                        or any(entry[k] != row[k] for k in ("project", "platform"))
                        or min(int(entry[k]) for k in ("ns", *rss)) <= 0
                    ):
                        raise ValueError("invalid or missing measurement")
                    row["times"][mode].append(int(entry["ns"]))
                    for j, key in enumerate(rss):
                        row["peaks"][mode][j] = max(
                            row["peaks"][mode][j], int(entry[key])
                        )
        if next(costs, None) is not None:
            raise ValueError("extra timing rows")
    return Counter(row["status"] for row in rows), eligible


def decision(sizes, times):
    fast, full, screened = sizes
    possible, retained = fast - full, fast - screened
    fast, full, screened = times
    overhead, avoided = full - fast, full - screened
    return (
        retained / possible if possible > 0 else None,
        avoided / overhead if overhead > 0 else None,
        possible > 0
        and overhead > 0
        and 10 * retained >= 9 * possible
        and 2 * avoided >= overhead,
    )


def totals(rows, statistic=median):
    return (
        [sum(int(r[m]) for r in rows) for m in MODES],
        [sum(statistic(r["times"][m]) for r in rows) for m in MODES],
    )


def percent(fraction):
    return "n/a" if fraction is None else f"{fraction:.2%}"


def report(label, rows, statistic=median):
    retained, avoided, passed = decision(*totals(rows, statistic))
    print(
        f"{'PASS' if passed else 'MISS'}  {percent(retained):>9}  "
        f"{percent(avoided):>9}  {label}"
    )


def breakdown(rows):
    changes = sum(len({r[m + "_scratch"] for m in MODES}) != 1 for r in rows)
    print(
        f"{len(rows) * len(MODES) ** 2} verified patches, updates with a scratch change {changes}"
    )
    if not rows:
        return
    sizes, times = totals(rows)
    print("\nMode          Patch bytes   Seconds   Worker MiB   Child MiB")
    for mode, size, ns in zip(MODES, sizes, times, strict=True):
        worker, child = (
            max(r["peaks"][mode][j] for r in rows) / 2**20 for j in range(2)
        )
        print(f"{mode:<10} {size:>14,} {ns / 1e9:>9.3f} {worker:>12.1f} {child:>11.1f}")
    print(
        f"\nRetained {sizes[0] - sizes[2]:,} of {sizes[0] - sizes[1]:,} bytes, "
        f"avoided {(times[1] - times[2]) / 1e9:.3f} of {(times[1] - times[0]) / 1e9:.3f} extra seconds"
    )
    print(
        f"Screened vs full    {sizes[2] - sizes[1]:+,} bytes "
        f"({(sizes[2] - sizes[1]) / sizes[1]:+.3%}), "
        f"{(times[2] - times[1]) / times[1]:+.2%} total generation time"
    )
    print(
        f"Screened vs fast    {sizes[2] - sizes[0]:+,} bytes "
        f"({(sizes[2] - sizes[0]) / sizes[0]:+.3%}), "
        f"{(times[2] - times[0]) / times[0]:+.2%} total generation time"
    )
    # Diagnostic only. This uses the final patch sizes that the predictor cannot see.
    hindsight = sum(
        median(r["times"]["full" if int(r["full"]) < int(r["fast"]) else "fast"])
        for r in rows
    )
    print(
        f"Hindsight estimate with free knowledge of every winner    {hindsight / 1e9:.3f} s"
    )
    print("\nDecision    Pairs   Wins   Available bytes   Seconds saved vs full")
    for reason in ("close", "reverse", "keep", "skip", "single"):
        subset = [r for r in rows if r["reason"] == reason]
        if not subset:
            continue
        gains = [int(r["fast"]) - int(r["full"]) for r in subset]
        _, (_, full, screened) = totals(subset)
        print(
            f"{reason:<10} {len(gains):>6} {sum(d > 0 for d in gains):>6} {sum(gains):>17,} {(full - screened) / 1e9:>23.3f}"
        )


def schedule(path):
    from diagnose import blocks

    with path.open("rb") as f:
        count = struct.unpack("<III", f.read(12))[2]
        return [k for k, _, _ in blocks(f, count)]


def instruction_scores(raw, target):
    """Rebuild chained carry once and measure both codecs on the same input."""
    from sequence import propose

    instructions = raw.with_suffix(".chain")
    subprocess.run(
        ["target/release/carry", target, "chain", instructions],
        input=propose(raw.read_bytes(), target.read_bytes())[2],
        check=True,
    )
    data = instructions.read_bytes()
    # Independent one-shot encode against the frozen profile. The measured
    # generator instead feeds chunks to LZMACompressor and discards its output.
    profile = {
        "id": lzma.FILTER_LZMA1,
        "preset": 6,
        "lc": 3,
        "pb": 0,
        "dict_size": 12 << 20,
        "nice_len": 273,
        "mode": lzma.MODE_FAST,
        "mf": lzma.MF_HC4,
        "depth": 16,
    }
    return len(zlib.compress(data, 1)), len(
        lzma.compress(data, format=lzma.FORMAT_ALONE, filters=[profile])
    )


def score_orders(a, b, target):
    """Apply the frozen decisions to exactly the same planner outputs."""
    first = len(zlib.compress(a.read_bytes(), 1))
    if b is None:
        return {
            "raw": ("single", first, ""),
            "priced": ("single", "", ""),
            "lzma": ("single", "", ""),
        }
    second = len(zlib.compress(b.read_bytes(), 1))
    if 100 * second <= 101 * first:
        raw = "close"
    elif schedule(a) == schedule(b)[::-1]:
        raw = "reverse"
    else:
        raw = "skip"
    (z1, l1), (z2, l2) = (instruction_scores(path, target) for path in (a, b))
    return {
        "raw": (raw, first, second),
        "priced": ("close" if 200 * z2 <= 201 * z1 else "skip", z1, z2),
        "lzma": ("keep" if l2 <= l1 else "skip", l1, l2),
    }


def replay(pair, row, cache, work, *, study):
    from holdout import extract
    from records import export

    # Independent check with the original planner, including rejected orders.
    old, new, records, a, b = [work / k for k in ("old", "new", "records", "a", "b")]
    for meta, path in zip(pair[4:], (old, new), strict=True):
        extract(meta, path, cache / Path(meta.split()[0]).name if cache else None)
    if (old.read_bytes() == new.read_bytes()) != (row["status"] == "unchanged"):
        raise ValueError(f"unexpected input equality for {pair[:2]}")
    if row["status"] == "unchanged":
        return None
    export(old, new, records)
    names = subprocess.check_output(
        ["target/release/plan", records, new, a, "adaptive", b], text=True
    ).splitlines()
    if names != [name for name in (row["first_order"], row["second_order"]) if name]:
        raise ValueError("adaptive schedule drift")
    scores = score_orders(a, b if len(names) == 2 else None, new)
    reason, first, second = scores[RULES[study]]
    if "reason" in row and (
        reason != row["reason"]
        or str(first) != row["first_score"]
        or str(second) != row["second_score"]
    ):
        raise ValueError(f"screening drift for {pair[:2]}")
    return scores


def audit(cache, results, *, study):
    subprocess.run(["cargo", "build", "--release", "--locked", "--bins"], check=True)
    print("\nSame-input replay of byte savings. Only the original study measured time.")
    for manifest, output in (
        ("carry-holdout.tsv", ROOT / "second-order-known.csv"),
        ("second-order.tsv", ROOT / "second-order.csv"),
        (f"{study}.tsv", results),
    ):
        savings, passes = Counter(), Counter()
        available = pairs = 0
        differences = []
        with (ROOT / manifest).open() as inputs, output.open() as data:
            for pair, row in zip(
                csv.reader(inputs, delimiter="\t"), csv.DictReader(data), strict=True
            ):
                if pair[:4] != [row[k] for k in FIELDS[:4]]:
                    raise ValueError("pair mismatch")
                if row["status"] not in ("verified", "unchanged"):
                    continue
                with tempfile.TemporaryDirectory() as folder:
                    scores = replay(pair, row, cache, Path(folder), study=study)
                if scores is None:
                    continue
                pairs += 1
                gain = int(row["fast"]) - int(row.get("full") or row["chosen"])
                available += gain
                admitted = {
                    name
                    for name, (decision, _, _) in scores.items()
                    if decision in ADMIT
                }
                if gain and scores.keys() - admitted:
                    missed = ", ".join(sorted(scores.keys() - admitted))
                    differences.append((pair[0], pair[1], missed, gain))
                if admitted & {"raw", "priced"}:
                    admitted.add("either zlib")
                for name in admitted:
                    passes[name] += 1
                    savings[name] += gain
        print(f"{manifest}    {pairs} updates, {available:,} available bytes")
        for name in (*RULES.values(), "either zlib"):
            fraction = savings[name] / available if available else None
            print(
                f"  {name:<12} {passes[name]:>3} passes   {savings[name]:>10,} B   {percent(fraction):>8}"
            )
        for project, platform, missed, gain in differences:
            print(f"  Missed {gain:,} B on {project} ({platform}) by {missed}")


def check_default(cache, rows):
    """Check the current CLI against both the frozen scores and an explicit mode."""
    from holdout import extract
    from selection import build_receiver, check_patch

    subprocess.run(["cargo", "build", "--release", "--locked", "--bins"], check=True)
    receiver = build_receiver()
    with (ROOT / "lzma-order.tsv").open() as manifest:
        inputs = {tuple(p[:4]): p[4:] for p in csv.reader(manifest, delimiter="\t")}
    for row in rows:
        key = tuple(row[field] for field in FIELDS[:4])
        with tempfile.TemporaryDirectory() as tmp:
            old, new, patch, control = [
                Path(tmp) / s for s in ("old", "new", "patch", "control")
            ]
            for meta, path in zip(inputs[key], (old, new), strict=True):
                extract(
                    meta, path, cache / Path(meta.split()[0]).name if cache else None
                )
            cmd = [sys.executable, ROOT / "selection.py", old, new, "--patch"]
            result = json.loads(subprocess.check_output([*cmd, patch]))
            screen = result["screen"]
            flag = "--full" if row["reason"] == "keep" else "--fast"
            expected = json.loads(subprocess.check_output([*cmd, control, flag]))
            verified = check_patch(receiver, old, new, patch)
            if (
                any(
                    str(screen.get(k, "")) != row[k]
                    for k in ("reason", "first_score", "second_score")
                )
                or result["orders"][0] != row["first_order"]
                or screen.get("second", "") != row["second_order"]
                or result["sizes"] != expected["sizes"]
                or patch.stat().st_size != int(row["screened"])
                or patch.read_bytes() != control.read_bytes()
                or verified["scratch"] != int(row["screened_scratch"])
                or verified["growth"] != int(row["growth"])
            ):
                raise ValueError(f"default selector drift for {key}")
    print(f"Current default reproduced all {len(rows)} decisions and verified patches")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_study_flags(parser)
    parser.add_argument("--results", type=Path)
    parser.add_argument("--timing", type=Path)
    parser.add_argument(
        "--audit",
        action="store_true",
        help="replay the rules on the development sets and the selected test set",
    )
    parser.add_argument(
        "--check-default",
        action="store_true",
        help="verify the current CLI against the fast LZMA trial",
    )
    parser.add_argument(
        "--cache",
        type=Path,
        help="optional wheel directory for --audit or --check-default",
    )
    args = parser.parse_args()
    study = args.study
    if args.check_default and study != "lzma-order":
        parser.error("--check-default requires --lzma")
    results = args.results or ROOT / f"{study}.csv"
    timing = args.timing or ROOT / f"{study}-timing.csv"
    counts, rows = read(results, timing, study=study)
    print(
        f"{study}    {counts['verified']} updates from {len({r['project'] for r in rows})} projects"
    )
    print(
        f"{counts['missing']} missing, {counts['unchanged']} unchanged, {counts['infeasible']} infeasible"
    )
    breakdown(rows)
    print("\n      Bytes kept  Time cut  Targets are 90% and 50%, respectively")
    report("all pairs (decision)", rows)
    for i in range(len(MODES)):
        report(f"round {i + 1}", rows, itemgetter(i))
    for label, key in [
        ("largest gain", lambda r: int(r["fast"]) - int(r["full"])),
        ("longest full run", lambda r: median(r["times"]["full"])),
    ]:
        if len(rows) > 1:
            largest = max(rows, key=key)
            report(
                f"excluding {label} ({largest['project']} {largest['platform']})",
                [r for r in rows if r is not largest],
            )
    # Sensitivity only. Keep related platforms together when omitting a project.
    names = {r["project"] for r in rows}
    if len(names) > 1:
        passes = sum(
            decision(*totals([r for r in rows if r["project"] != name]))[2]
            for name in names
        )
        print(
            f"Leaving one project out at a time, {passes} of {len(names)} subsets passed"
        )
    for r in rows:
        missed = int(r["screened"]) - int(r["full"])
        if missed:
            unit = "byte" if missed == 1 else "bytes"
            print(f"Missed {missed:,} {unit} on {r['project']} ({r['platform']})")
        charges = [int(r[m + "_scratch"]) for m in MODES]
        if len(set(charges)) > 1:
            print(
                f"Scratch on {r['project']} ({r['platform']}) in bytes    "
                f"fast {charges[0]:,}, full {charges[1]:,}, screened {charges[2]:,}, "
                f"available {int(r['limit']) - int(r['growth']):,}"
            )
    if args.audit:
        audit(args.cache, results, study=study)
    if args.check_default:
        check_default(args.cache, rows)


if __name__ == "__main__":
    main()
