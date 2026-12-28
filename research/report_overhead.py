"""Summarize the recorded byte counts without regenerating patches."""

import csv
from pathlib import Path

ROOT = Path(__file__).parent


def load(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def summarize(rows):
    def total(field):
        return sum(int(r[field]) for r in rows)

    source = total("immutable")
    actual = total("inplace")
    print(
        f"{len(rows)} pairs: {actual:,} in place, {source:,} immutable, {actual - source:+,} ({(actual / source - 1):+.2%} vs immutable, {(actual - source) / actual:.2%} of in-place bytes)"
    )
    print(
        "lost ranges",
        total("lost"),
        "of",
        total("matches"),
        "bytes",
        total("lost_bytes"),
        "lower",
        total("lost_lower"),
        "scratch reads",
        total("scratch_reads"),
    )
    for mode in ("immutable", "inplace"):
        for part in ("ctrl", "diff", "lit"):
            key = f"{mode}_{part}"
            print(key, total(key), total(key + "_lzma"))


def main():
    pairs = load(ROOT / "selection.csv")
    rows = load(ROOT / "overhead.csv")
    groups = {}
    for pair, r in zip(pairs, rows, strict=True):
        if (pair["project"], pair["selected"], pair["adaptive"]) != (
            r["project"],
            r["order"],
            r["inplace"],
        ):
            raise ValueError("unexpected baseline")
        if int(r["inplace_lit"]) - int(r["immutable_lit"]) != int(
            r["lost_bytes"]
        ) or int(r["immutable_diff"]) - int(r["inplace_diff"]) != int(r["lost_bytes"]):
            raise ValueError("payload accounting mismatch")
        groups.setdefault(pair["group"], []).append(r)
        print(r["project"], int(r["inplace"]) - int(r["immutable"]))
    for name, subset in groups.items():
        print(name)
        summarize(subset)
    print("all")
    summarize(rows)


if __name__ == "__main__":
    main()
