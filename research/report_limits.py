"""Validate the recorded search intervals and aggregate byte counts."""

import csv
from pathlib import Path

ROOT = Path(__file__).parent


def main():
    with (ROOT / "external.csv").open() as f:
        releases = [r for r in csv.DictReader(f) if r["status"] == "verified"]
    with (ROOT / "limits.csv").open() as f:
        rows = list(csv.DictReader(f))
    for r, base in zip(rows, releases, strict=True):
        choices = int(r["choices"])
        exact = choices <= 6
        width = choices if exact else 2
        lo, hi, n = map(int, (r["lower"], r["upper"], r["baseline"]))
        if (
            r["project"] != base["project"]
            or n != int(base["filtered"])
            or not 0 <= lo <= hi <= n
            or (exact and lo != hi)
            or int(r["paths"]) != 3 * 2**width
            or not 0 <= int(r["profile"]) < 3
            or not 0 <= int(r["mask"]) < 2**width
        ):
            raise ValueError(r)
        print(r["project"], n - hi, f"{1 - hi / n:.3%}", "gap", hi - lo)
    for name, subset in [
        ("exact", [r for r in rows if int(r["choices"]) <= 6]),
        ("all", rows),
    ]:
        n, lo, hi = (
            sum(int(r[k]) for r in subset) for k in ("baseline", "lower", "upper")
        )
        print(name, len(subset), n, lo, hi, n - hi, f"{1 - hi / n:.3%}")
    print("paths", sum(int(r["paths"]) for r in rows))


if __name__ == "__main__":
    main()
