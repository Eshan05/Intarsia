"""Validate saved measurements and summarize the frozen external comparison."""

import csv
import sys
from pathlib import Path

from report_competitors import report

ROOT = Path(__file__).parent


def read(path):
    rows = []
    names = (ROOT / "external.txt").read_text().splitlines()
    wheels = (ROOT / "external-wheels.txt").read_text().splitlines()
    with path.open() as f:
        for pair, a, b, r in zip(
            names, wheels[::2], wheels[1::2], csv.DictReader(f), strict=True
        ):
            name = pair.split()[0]
            if name != r["project"]:
                raise ValueError(pair)
            if a == b == "missing" and r["status"] == "missing":
                continue
            m, n = int(a.split()[-1]), int(b.split()[-1])
            data = {
                k: int(v) for k, v in r.items() if v and k not in ("project", "status")
            }
            if (m, n, n // 100, max(0, n - m)) != tuple(
                data[k] for k in ("old", "new", "budget", "growth")
            ):
                raise ValueError(pair)
            if data["growth"] > data["budget"]:
                if r["status"] != "infeasible":
                    raise ValueError(pair)
                continue
            if r["status"] == "unchanged" and m == n:
                continue
            if r["status"] != "verified":
                raise ValueError(pair)
            for mode in ("weighted", "adaptive", "filtered"):
                if not 0 <= data[mode + "_scratch"] <= data["budget"] - data["growth"]:
                    raise ValueError(pair)
            sizes = {}
            for count in (4, 8, 16, 32, 64):
                if not max(m, n) <= count * data[f"segment{count}"] <= m + n // 100:
                    raise ValueError(pair)
                sizes[count] = data[f"det{count}"]
            data.update(
                project=name,
                detools=min(sizes.values()),
                prior=min(sizes[4], sizes[8]),
                count=min(sizes, key=sizes.get),
            )
            rows.append(data)
    return rows


if __name__ == "__main__":
    rows = read(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "external.csv")
    for r in rows:
        print(
            r["project"],
            r["count"],
            r["detools"],
            r["filtered"],
            f"{1 - r['filtered'] / r['detools']:+.2%}",
            r["adaptive"] - r["filtered"],
        )
    for key in ("prior", "detools", "bsdiff40", "xdelta"):
        report(rows, key)
    largest = max(rows, key=lambda r: r["detools"])
    print("Without", largest["project"])
    report([r for r in rows if r != largest], "detools")
