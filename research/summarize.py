"""Summarize verified pipeline runs from JSON Lines on stdin."""

import json
import statistics
import sys
from collections import defaultdict


def summarize(lines):
    groups = defaultdict(list)
    for line in lines:
        row = json.loads(line)
        groups[row["pair"], row["pipeline"]].append(row)
    for (pair, mode), runs in groups.items():
        if sorted(run["repeat"] for run in runs) != [1, 2, 3]:
            raise ValueError(f"expected three trials for {pair} {mode}")
        if len({run["sha256"] for run in runs}) != 1:
            raise ValueError(f"patch changed across trials for {pair} {mode}")
        if (pair, "python" if mode == "rust" else "rust") not in groups:
            raise ValueError(f"missing comparison for {pair}")
        metrics = (
            "wall",
            "match",
            "suffix",
            "diff",
            "record_export",
            "plan",
            "lzma",
            "parent_mib",
            "child_mib",
        )
        values = [statistics.median(row.get(key, 0) for row in runs) for key in metrics]
        sample = runs[0]
        yield [
            pair,
            mode,
            *(f"{v:.4f}" for v in values),
            f"{sample['matcher_bytes'] / 2**20:.2f}",
            f"{sample['bridge_bytes'] / 2**20:.2f}",
            str(sample["patch_bytes"]),
        ]


if __name__ == "__main__":
    print(
        "pair pipeline wall match suffix diff export plan lzma parent_MiB child_MiB matcher_MiB bridge_MiB patch_bytes"
    )
    for result in summarize(sys.stdin):
        print(*result)
