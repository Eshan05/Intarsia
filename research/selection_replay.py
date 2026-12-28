"""Check the actual emitted selector patches against the completed carry study."""

import argparse
import csv
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from holdout import ROOT, extract
from records import export
from selection import build_receiver, check_patch, generate


def trial(pair, ref, cache, binary):
    name, platform, _, _, a, b = pair
    if (name, platform) != (ref["project"], ref["platform"]):
        raise ValueError("holdout order changed")
    if ref["status"] != "verified":
        return None
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        old, new, records, patch = [work / s for s in ("old", "new", "records", "out")]
        for row, path in ((a, old), (b, new)):
            extract(row, path, cache / Path(row.split()[0]).name if cache else None)
        export(old, new, records)
        result = generate(old, new, records, work, patch, binary, second=False)
        sizes = result["sizes"]
        if any(sizes[k] != int(ref[k]) for k in ("baseline", "chain")):
            raise ValueError((name, platform, "candidate drift"))
        if patch.stat().st_size != min(sizes.values()):
            raise ValueError("wrong patch size")
        checked = check_patch(binary, old, new, patch)
        if checked["scratch"] != int(ref["scratch"]):
            raise ValueError("scratch changed")
        return [
            name,
            platform,
            *sizes.values(),
            result["selected"],
            patch.stat().st_size,
        ]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path)
    args = p.parse_args()
    subprocess.run(
        ["shasum", "-a", "256", "-c", ROOT / "carry-holdout.sha256"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(["cargo", "build", "--locked", "--release", "--bins"], check=True)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        ["project", "platform", "legacy", "baseline", "chain", "selected", "bytes"]
    )
    with (
        tempfile.TemporaryDirectory() as tmp,
        (ROOT / "carry-holdout.tsv").open() as f,
        (ROOT / "carry-holdout.csv").open() as g,
        ThreadPoolExecutor(3) as pool,
    ):
        binary = build_receiver(Path(tmp))
        pairs = zip(csv.reader(f, delimiter="\t"), csv.DictReader(g), strict=True)
        for row in pool.map(lambda pair: trial(*pair, args.cache, binary), pairs):
            if row:
                writer.writerow(row)
                sys.stdout.flush()
