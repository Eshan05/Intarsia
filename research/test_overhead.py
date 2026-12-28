"""Exercise the immutable decoder with an actual destructive dependency."""

import lzma
import struct
import subprocess
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from diagnose import matches
from overhead import immutable, reconstruct
from reference import B


class Replay(unittest.TestCase):
    def test_swap_and_partial_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, records, raw, patch, out = (
                Path(tmp) / n for n in ("old", "records", "raw", "patch", "out")
            )
            original = b"a" * B + b"b" * B + b"xyz"
            old.write_bytes(original)
            target = b"b" * B + b"a" * B + b"Xyz"
            fields = [(B, bytes(B)), (0, bytes(B)), (-1, b"X"), (2 * B + 1, bytes(2))]
            records.write_bytes(
                struct.pack("<II", len(original), len(target))
                + b"".join(
                    struct.pack("<iH", src, len(data)) + data for src, data in fields
                )
            )
            new = Path(tmp) / "new"
            new.write_bytes(target)
            subprocess.run(
                ["target/release/plan", records, new, raw, "forward"], check=True
            )
            stats = Counter()
            wire = b"".join(immutable(raw, matches(records), stats))
            patch.write_bytes(lzma.compress(wire, format=lzma.FORMAT_ALONE))
            reconstruct(patch, old, out)
            self.assertEqual(out.read_bytes(), target)
            self.assertEqual(old.read_bytes(), original)
            self.assertEqual(stats["lost_bytes"], B)
            self.assertEqual(stats["lost"], 1)


if __name__ == "__main__":
    unittest.main()
