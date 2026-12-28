"""Compare write orders using shared immutable match records."""

import argparse
import hashlib
import lzma
import shutil
import subprocess
import tempfile
from pathlib import Path

from records import export


def verify(old, new, patch):
    return subprocess.check_output(
        ["target/release/intarsia", "verify", old, patch, new], text=True
    ).strip()


def compare(old, new, records, label):
    with tempfile.TemporaryDirectory() as tmp:
        for mode in ("forward", "reverse", "weighted"):
            raw = Path(tmp) / mode
            patch = raw.with_suffix(".v3")
            subprocess.run(["target/release/plan", records, new, raw, mode], check=True)
            with (
                raw.open("rb") as src,
                lzma.open(patch, "xb", format=lzma.FORMAT_ALONE) as out,
            ):
                shutil.copyfileobj(src, out)
            result = verify(old, new, patch)
            with patch.open("rb") as src:
                digest = hashlib.file_digest(src, "sha256").hexdigest()
            print(label, mode, patch.stat().st_size, digest, result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--records", type=Path)
    parser.add_argument("--label", default="local")
    a = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        records = a.records or Path(tmp) / "matches"
        if not a.records:
            export(a.old, a.new, records)
        compare(a.old, a.new, records, a.label)
