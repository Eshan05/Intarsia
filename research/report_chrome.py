"""Summarize verified local Chrome component trials."""

import csv
import sys
from pathlib import Path
from statistics import median

ROOT = Path(__file__).parent


def report(path):
    with path.open() as f:
        rows = list(csv.DictReader(f))
    with (ROOT / "chrome-comparison.csv").open() as f:
        refs = {r["component"]: r for r in csv.DictReader(f)}
    if len(rows) != 18:
        raise ValueError("expected 18 trials")
    for name in ("swift", "resources", "framework"):
        group = [r for r in rows if r["component"] == name]
        if {(int(r["mbps"]), int(r["repeat"])) for r in group} != {
            (rate, i) for rate in (0, 20) for i in (1, 2, 3)
        }:
            raise ValueError(name)
        sizes = {
            tuple(
                int(r[k])
                for k in ("old", "new", "growth", "scratch", "budget", "patch")
            )
            for r in group
        }
        ((m, n, growth, scratch, budget, patch),) = sizes
        if growth != max(n - m, 0) or budget != n // 100 or scratch + growth > budget:
            raise ValueError(name)
        for r in group:
            if not 0 < float(r["send_s"]) <= float(r["completion_s"]) or (
                r["mbps"] == "20" and float(r["send_s"]) + 0.000002 < patch / 2500000
            ):
                raise ValueError("timing or pacing")
        duration = [
            median(float(r["completion_s"]) for r in group if r["mbps"] == rate)
            for rate in ("0", "20")
        ]
        print(
            name,
            patch,
            f"{patch / n:.3%} of target",
            growth + scratch,
            budget,
            duration,
            max(float(r["rss_mib"]) for r in group),
        )
        if name in refs:
            ref = refs[name]
            for count in (4, 8):
                if not max(m, n) <= int(ref[f"segment{count}"]) * count <= m + budget:
                    raise ValueError("layout")
            for key in ("det4", "det8", "bsdiff40"):
                if not ref[key]:
                    continue
                print(key, f"{1 - patch / int(ref[key]):+.2%}")


if __name__ == "__main__":
    report(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "chrome.csv")
