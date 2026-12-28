"""Cross-check Chrome's longer match searches on the earlier external ELF pairs."""

import argparse
import csv
import sys
import tempfile
from pathlib import Path

from chrome_profiles import digest, encode
from information import ROOT, prepare
from match_cost import compress
from orders import verify
from sequence import propose

PROFILES = ("3-2-8-273", "3-0-12-273")


def run(fixtures, cache):
    pairs = (ROOT / "external.txt").read_text().splitlines()
    wheels = (ROOT / "external-wheels.txt").read_text().splitlines()
    with (ROOT / "sequence.csv").open() as f:
        refs = {r["project"]: int(r["sequence_gated"]) for r in csv.DictReader(f)}
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["project", "original", *PROFILES])
    for pair, a, b in zip(pairs, wheels[::2], wheels[1::2], strict=True):
        name, v1, v2 = pair.split()
        if name not in refs:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            root = fixtures / name if fixtures else work
            if not fixtures:
                prepare(root, name, v1, v2, a, b, cache)
            old, new = root / "old", root / "new"
            filtered = work / "gated"
            filtered.write_bytes(
                propose((root / "raw").read_bytes(), new.read_bytes())[2]
            )
            source = work / "sequence"
            compress(filtered, source)
            if source.stat().st_size != refs[name]:
                raise ValueError("baseline drift")
            verify(old, new, source)
            sizes = [source.stat().st_size]
            for profile in PROFILES:
                out = work / profile
                encode(source, out, profile)
                if digest(source) != digest(out):
                    raise ValueError("instructions changed")
                verify(old, new, out)
                sizes.append(out.stat().st_size)
            writer.writerow([name, *sizes])
            sys.stdout.flush()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--fixtures", type=Path)
    p.add_argument("--cache", type=Path)
    args = p.parse_args()
    run(args.fixtures, args.cache)
