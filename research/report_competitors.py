"""Join the verified comparisons by release label and report total transfers."""

from statistics import median

from report_overhead import ROOT, load


def read():
    rows = []
    for s, m, c in zip(
        load(ROOT / "selection.csv"),
        load(ROOT / "match-cost.csv"),
        load(ROOT / "competitors.csv"),
        strict=True,
    ):
        name = s["project"]
        if (
            name != m["project"]
            or name != c["project"]
            or s["adaptive"] != m["baseline"]
        ):
            raise ValueError("mismatched release or baseline")
        r = {k: int(v) for k, v in c.items() if k != "project"}
        for count in (4, 8):
            if (
                not max(r["old"], r["new"])
                <= r[f"segment{count}"] * count
                <= r["old"] + r["new"] // 100
            ):
                raise ValueError("layout violates cap")
        r.update(
            project=name,
            group=s["group"],
            detools=min(r["det4"], r["det8"]),
            weighted=int(s["weighted"]),
            adaptive=int(s["adaptive"]),
            filtered=int(m["pruned"]),
        )
        rows.append(r)
    return rows


def report(rows, base):
    total = sum(r[base] for r in rows)
    print(base, total)
    for key in ("weighted", "adaptive", "filtered"):
        values = [1 - r[key] / r[base] for r in rows]
        size = sum(r[key] for r in rows)
        print(
            key,
            size,
            f"{1 - size / total:+.3%}",
            sum(v > 0 for v in values),
            "wins",
            values.count(0),
            "ties",
            f"median {median(values):+.2%}",
        )


if __name__ == "__main__":
    rows = read()
    for r in rows:
        print(
            r["project"],
            r["detools"],
            r["filtered"],
            f"{1 - r['filtered'] / r['detools']:+.2%}",
            r["bsdiff40"],
            r["xdelta"],
        )
    for group in ("development", "first", "large"):
        print(group)
        report([r for r in rows if r["group"] == group], "detools")
    for key in ("detools", "bsdiff40", "xdelta"):
        report(rows, key)
    print("excluding Qt")
    report([r for r in rows if r["project"] != "qt"], "detools")
