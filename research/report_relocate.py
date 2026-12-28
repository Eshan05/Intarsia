"""Aggregate verified relocation trials."""

import csv
from pathlib import Path

ROOT = Path(__file__).parent


def main():
    with (ROOT / "external.csv").open() as f:
        refs = {
            r["project"]: int(r["filtered"])
            for r in csv.DictReader(f)
            if r["status"] == "verified"
        }
    with (ROOT / "relocate.csv").open() as f:
        rows = list(csv.DictReader(f))
    if sorted(r["project"] for r in rows) != sorted(refs):
        raise ValueError("release mismatch")
    for r in rows:
        if refs[r["project"]] != int(r["baseline"]) or int(r["exact_changed"]):
            raise ValueError(r)
        r["selected"] = min(int(r[k]) for k in ("baseline", "exact", "masked"))
        print(
            r["project"],
            *(int(r[k]) - int(r["baseline"]) for k in ("exact", "masked", "selected")),
        )
    total = sum(refs.values())
    print("baseline", total)
    for mode in ("exact", "masked", "selected"):
        changes = [int(r[mode]) - int(r["baseline"]) for r in rows]
        print(
            mode,
            total + sum(changes),
            sum(changes),
            f"{sum(changes) / total:+.4%}",
            sum(x < 0 for x in changes),
            changes.count(0),
            sum(x > 0 for x in changes),
        )
        if mode != "selected":
            print(
                "matched, changed, moved",
                *(
                    sum(int(r[mode + "_" + k]) for r in rows)
                    for k in ("bytes", "changed", "moved")
                ),
            )
    print("eligible", sum(int(r["eligible"]) for r in rows))


if __name__ == "__main__":
    main()
