"""Summarize scratch bounds and shared-history decisions."""

import csv
from pathlib import Path

ROOT = Path(__file__).parent


def main():
    with (ROOT / "frontier.csv").open() as f:
        rows = list(csv.DictReader(f))
    impossible = verified = 0
    for r in rows:
        cap, lo, hi, degree = map(
            int, (r[k] for k in ("slots", "lower", "upper", "degree_bound"))
        )
        if not 0 <= lo <= hi or bool(r["verified_bytes"]) != (hi <= cap):
            raise ValueError(r)
        impossible += lo > cap
        verified += hi <= cap
        deficit = max(0, degree - cap)
        # The triangular bound requires a minimum-outdegree witness.
        # Exact subset width alone bounds the loss by the slot deficit.
        lost = max(deficit * (deficit + 1) // 2, lo - cap)
        print(r["project"], cap, lo, hi, "at least", lost, "broken dependencies")
    print(
        impossible,
        "impossible",
        verified,
        "verified",
        len(rows) - impossible - verified,
        "open",
    )
    with (ROOT / "shared-history.csv").open() as f:
        cases = list(csv.DictReader(f))
    print(sum(int(r["verified"]) for r in cases), "reconstructions")
    for r in cases:
        extra = int(r["reset_as_shared"]) - int(r["shared"])
        if extra < 0 or int(r["max_reads"]) != [3, 5, 6][int(r["slots"])]:
            raise ValueError(r)
        print(r["case"], r["slots"], "extra bytes", extra)


if __name__ == "__main__":
    main()
