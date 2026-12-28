"""Validate the comparison against the frozen holdout and report transfer."""

import csv
import sys
from pathlib import Path
from statistics import median

ROOT = Path(__file__).parent
COUNTS = (4, 8, 16, 32, 64)


def read(path):
    rows = []
    with (ROOT / "sequence-holdout.csv").open() as ref, path.open() as data:
        for expected, row in zip(
            csv.DictReader(ref), csv.DictReader(data), strict=True
        ):
            if any(row[k] != v for k, v in expected.items()):
                raise ValueError("mismatched holdout")
            if expected["status"] != "verified":
                if any(row[k] for k in row.keys() - expected.keys()):
                    raise ValueError("unexpected measurements")
                continue
            r = {k: int(v) for k, v in row.items() if k not in ("project", "status")}
            if r["scratch"] + r["growth"] > r["budget"]:
                raise ValueError("scratch exceeds budget")
            for n in COUNTS:
                if (
                    not max(r["old"], r["new"])
                    <= n * r[f"segment{n}"]
                    <= r["old"] + r["budget"]
                ):
                    raise ValueError("invalid padded size")
            if (
                min(r[k] for k in ["bsdiff40", "xdelta", *(f"det{n}" for n in COUNTS)])
                <= 0
            ):
                raise ValueError("invalid patch size")
            best = min(COUNTS, key=lambda n: r[f"det{n}"])
            r.update(project=row["project"], count=best, detools=r[f"det{best}"])
            rows.append(r)
    return rows


def report(rows, key):
    total = sum(r[key] for r in rows)
    gains = [1 - r["sequence"] / r[key] for r in rows]
    saved = total - sum(r["sequence"] for r in rows)
    print(
        key,
        total,
        saved,
        f"{saved / total:.2%}",
        f"median {median(gains):.2%}",
        sum(g > 0 for g in gains),
        gains.count(0),
        sum(g < 0 for g in gains),
    )


if __name__ == "__main__":
    rows = read(
        Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "sequence-competitors.csv"
    )
    for r in rows:
        print(
            r["project"],
            r["count"],
            r["detools"],
            r["sequence"],
            r["detools"] - r["sequence"],
            f"{1 - r['sequence'] / r['detools']:.2%}",
        )
    print("sequence", sum(r["sequence"] for r in rows))
    for key in ("baseline", "detools", "bsdiff40", "xdelta"):
        report(rows, key)
    largest = max(rows, key=lambda r: r["detools"])
    print("Excluding", largest["project"])
    report([r for r in rows if r != largest], "detools")
