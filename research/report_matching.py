"""Check recorded patch sizes against the frozen selector and summarize changes."""

from statistics import median

from report_overhead import ROOT, load


def summarize(label, rows):
    baseline = sum(int(r["baseline"]) for r in rows)
    pruned = sum(int(r["pruned"]) for r in rows)
    changes = [int(r["pruned"]) - int(r["baseline"]) for r in rows]
    extra = [
        float(r["filter_s"]) + float(r["pruned_s"]) - float(r["baseline_s"])
        for r in rows
    ]
    print(
        label,
        baseline,
        pruned,
        f"{pruned - baseline:+,}",
        f"{pruned / baseline - 1:+.3%}",
        "smaller/equal/larger",
        sum(x < 0 for x in changes),
        changes.count(0),
        sum(x > 0 for x in changes),
        f"median extra {median(extra):.3f}s",
    )
    print(
        {
            k: sum(int(r[k]) for r in rows)
            for k in (
                "groups",
                "changed",
                "dropped",
                "literal_bytes_added",
                "control_bytes_saved",
            )
        }
    )


def main():
    rows = load(ROOT / "match-cost.csv")
    groups = {}
    for pair, row in zip(load(ROOT / "selection.csv"), rows, strict=True):
        if (pair["project"], pair["adaptive"]) != (row["project"], row["baseline"]):
            raise ValueError("unexpected baseline")
        groups.setdefault(pair["group"], []).append(row)
        print(row["project"], int(row["pruned"]) - int(row["baseline"]))
    for group, subset in groups.items():
        summarize(group, subset)
    summarize("all", rows)


if __name__ == "__main__":
    main()
