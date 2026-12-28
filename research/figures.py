"""Render the README figures from the validated research tables."""

import argparse
import sys
from html import escape
from pathlib import Path

import report_budget
import report_sequence_competitors

ROOT = Path(__file__).resolve().parent
DOCS = ROOT.parent / "docs"
INK, MINT, GOLD, BLUE, PALE, MUTED = (
    "#102138",
    "#59dfbf",
    "#ffc66f",
    "#8db3ff",
    "#edf5fb",
    "#adc2d7",
)


class Figure:
    def __init__(self, height, title):
        self.lines = [
            (
                f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="{height}" '
                f'viewBox="0 0 960 {height}" role="img" aria-labelledby="title">'
                f'<title id="title">{escape(title)}</title>'
            ),
            f'<rect width="960" height="{height}" rx="18" fill="{INK}"/>',
            '<g font-family="Arial, Helvetica, sans-serif">',
        ]

    def text(self, x, y, label, size=18, color=PALE, weight=400, align="start"):
        self.lines.append(
            f'<text x="{x}" y="{y}" text-anchor="{align}" font-size="{size}" '
            f'font-weight="{weight}" fill="{color}">{escape(str(label))}</text>'
        )

    def rect(self, x, y, width, height, color, radius=4):
        self.lines.append(
            f'<rect x="{x}" y="{y}" width="{width}" height="{height}" '
            f'rx="{radius}" fill="{color}"/>'
        )

    def render(self):
        return "\n".join([*self.lines, "</g></svg>\n"]).encode()


def rotation():
    fig = Figure(282, "Rotate three blocks in place with one reusable scratch slot")
    fig.text(32, 42, "One scratch slot breaks a cycle", 26, PALE, 700)
    fig.text(926, 40, "4 KiB per block", 18, MUTED, 400, "end")
    colors = {"A": MINT, "B": BLUE, "C": GOLD}

    def block(x, y, letter, dim=False):
        fig.rect(x, y, 56, 52, "#314862" if dim else colors[letter], 6)
        fig.text(x + 28, y + 34, letter, 23, MUTED if dim else INK, 700, "middle")

    steps = [
        ("Save C", "ABC"),
        ("Move B", "ABB"),
        ("Move A", "AAB"),
        ("Restore C", "CAB"),
    ]
    for i, (label, state) in enumerate(steps):
        x = 32 + 232 * i
        fig.text(x, 88, f"{i + 1:02}", 17, MUTED, 700)
        fig.text(x + 34, 88, label, 20, PALE, 700)
        for j, letter in enumerate(state):
            block(x + 62 * j, 106, letter, (i, j) in [(1, 1), (2, 0)])
        if i < 3:
            fig.lines.append(
                f'<path d="M{x + 192} 132h20m-7 -7 7 7 -7 7" fill="none" '
                f'stroke="{MUTED}" stroke-width="2.5"/>'
            )
        fig.text(x, 213, "Scratch", 17, MUTED)
        if i < 3:
            block(x + 124, 180, "C")
        else:
            fig.lines.append(
                f'<rect x="{x + 124}" y="180" width="56" height="52" fill="none" '
                f'rx="6" stroke="{MUTED}" stroke-dasharray="4 4"/>'
            )
    fig.text(
        32,
        263,
        "Dimmed blocks can be overwritten. The saved C stays readable until the final write.",
        17,
        MUTED,
    )
    return fig.render()


def comparison():
    rows = report_sequence_competitors.read(ROOT / "sequence-competitors.csv")
    methods = [
        ("sequence", "Intarsia", "In place"),
        ("detools", "detools", "In place"),
        ("bsdiff40", "BSDIFF40", "Separate output"),
        ("xdelta", "xdelta", "Separate output"),
    ]
    totals = [sum(row[key] for row in rows) for key, _, _ in methods]
    if not rows or min(totals) <= 0:
        raise ValueError("expected positive patch totals")
    title = f"Total patch size across {len(rows)} Linux updates"
    fig = Figure(326, title)
    fig.text(32, 44, title, 27, PALE, 700)
    fig.text(928, 43, "Smaller is better", 17, MUTED, 400, "end")
    for i, ((_, label, layout), size) in enumerate(zip(methods, totals, strict=True)):
        y = 91 + 60 * i
        color = MINT if i == 0 else BLUE if layout == "In place" else "#92a6ba"
        fig.text(32, y, label, 20, color if i == 0 else PALE, 700)
        fig.text(32, y + 20, layout, 15, MUTED)
        fig.rect(210, y - 11, 582, 26, "#20374d")
        fig.rect(210, y - 11, round(582 * size / max(totals), 2), 26, color)
        fig.text(928, y + 9, f"{size / 2**20:.2f} MiB", 20, color, 700, "end")
    return fig.render()


def savings():
    rows = report_sequence_competitors.read(ROOT / "sequence-competitors.csv")
    rows.sort(key=lambda row: row["detools"] - row["sequence"], reverse=True)
    if len(rows) != 15 or any(
        not 0 < row["detools"] - row["sequence"] <= 600_000 for row in rows
    ):
        raise ValueError("comparison no longer fits the published title or axes")
    fig = Figure(
        630,
        "Intarsia saved bytes on all 15 eligible Linux updates compared with the best detools layout",
    )
    fig.text(32, 42, "Bytes saved per update", 27, PALE, 700)
    fig.text(
        32,
        73,
        "Against the smallest of five detools in-place patches for each binary",
        18,
        MUTED,
    )
    for x, label, align in [
        (32, "LIBRARY", "start"),
        (221, "0", "start"),
        (473, "300k", "middle"),
        (725, "600k", "end"),
        (829, "BYTES", "end"),
        (928, "SAVED", "end"),
    ]:
        fig.text(x, 115, label, 15, MUTED, 700, align)
    for x in (221, 473, 725):
        fig.rect(x, 129, 1, 461, "#394f65", 0)
    for i, row in enumerate(rows):
        y = 145 + 31 * i
        saved = row["detools"] - row["sequence"]
        fig.text(32, y + 5, row["project"])
        fig.rect(221, y - 7, round(504 * saved / 600_000, 2), 13, MINT, 0)
        fig.text(829, y + 5, f"{saved:,}", 17, PALE, 400, "end")
        fig.text(928, y + 5, f"{saved / row['detools']:.2%}", 17, GOLD, 700, "end")
    return fig.render()


def budget():
    groups = report_budget.read(ROOT / "budget.csv")
    if len(groups) != 20 or len(report_budget.RATES) != 7:
        raise ValueError("budget cohort no longer fits the published layout")
    fig = Figure(
        352, "Feasible binary updates out of twenty at seven storage allowances"
    )
    fig.text(32, 42, "How many updates fit?", 26, PALE, 700)
    fig.text(928, 41, "20 changed binaries", 18, MUTED, 400, "end")
    for i, rate in enumerate(report_budget.RATES):
        y = 74 + i * 38
        color = GOLD if rate == 10 else MINT
        count = sum(rate in cells for cells in groups.values())
        fig.text(33, y + 18, f"{rate / 10:g}%", 19, color if rate == 10 else PALE, 700)
        for j in range(len(groups)):
            fig.rect(136 + j * 35, y, 29, 22, color if j < count else "#334962", 4)
        fig.text(926, y + 18, f"{count} / {len(groups)}", 19, color, 700, "end")
    return fig.render()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, help="write SVGs here instead of checking docs/"
    )
    args = parser.parse_args()
    images = {
        "rotation.svg": rotation(),
        "comparison.svg": comparison(),
        "savings.svg": savings(),
        "budget.svg": budget(),
    }
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
    for name, data in images.items():
        if args.output:
            (args.output / name).write_bytes(data)
        elif not (DOCS / name).is_file() or (DOCS / name).read_bytes() != data:
            sys.exit(f"{name} missing or stale. Regenerate with --output docs")
        print(name, "written" if args.output else "OK")


if __name__ == "__main__":
    main()
