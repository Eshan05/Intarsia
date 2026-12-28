"""Exercise directory operations missing from the Chrome version pair."""

import csv
import lzma
import random
import resource
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import budget
from directory import (
    NEW,
    OLD,
    B,
    inventory,
    layout,
    plan,
    receiver,
    verify,
    write_patch,
)
from match_cost import encode, pack


class DirectoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(
            ["cargo", "build", "--release", "--locked", "--bin", "sequence"], check=True
        )
        cls.binary = receiver()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        self.old, self.new = self.work / OLD, self.work / NEW
        self.old.mkdir()
        self.new.mkdir()

    def test_replay_under_descriptor_limit(self):
        work, old, new = self.work, self.old, self.new
        rng = random.Random(112)
        a, b = rng.randbytes(600001), rng.randbytes(600013)
        for folder, x, y in [(old, a, b), (new, b, a)]:
            (folder / "first").write_bytes(x)
            (folder / "second").write_bytes(y)
            (folder / "same").write_bytes(b"same")
        (old / "old").write_bytes(b"move")
        (old / "drop").write_bytes(b"delete")
        (new / "empty").mkdir()
        (new / "empty").chmod(0o751)
        (new / "moved").write_bytes(b"move")
        (new / "same").chmod(0o755)
        (new / "link").symlink_to("moved")
        (new / "added").write_bytes(b"fresh")
        (new / "zero").touch()
        budget.build(work / "build")
        for i in range(80):
            data = rng.randbytes(2047)
            (old / f"data{i}").write_bytes(b"A" + data)
            (new / f"data{i}").write_bytes(b"B" + data)
        before = inventory(old)
        plan(old, new, None, work)
        moves, _, limits = layout(before, inventory(new))
        self.assertEqual(moves, {"moved": "old"})
        patches = work / "patches"
        patches.mkdir()
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        try:
            resource.setrlimit(
                resource.RLIMIT_NOFILE, (min(64, soft) if soft >= 0 else 64, hard)
            )
            for label, limit in zip(("changed", "whole"), limits):
                shutil.copyfile(work / label, patches / label)
                r = verify(self.binary, old, new, patches / label, limit)
                self.assertEqual((r[1], r[7]), (17, 86))
                self.assertGreater(r[6], 1000000)
        finally:
            resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))
        with self.assertRaises(subprocess.CalledProcessError):
            verify(self.binary, old, new, work / "changed", 16)
        output = subprocess.check_output(
            [sys.executable, "research/directory.py", work, patches, "--verify-only"],
            text=True,
        )
        rows = list(csv.DictReader(output.splitlines()))
        self.assertEqual([row["basis"] for row in rows[:2]], ["changed", "whole"])
        self.assertTrue(all(row["verified_files"] == "86" for row in rows))
        self.assertEqual(
            sorted(p.name for p in patches.iterdir()), ["changed", "whole"]
        )
        self.assertEqual(inventory(old), before)

    def test_only_real_destination_bytes_count(self):
        old, new = self.old, self.new
        (old / "a").write_bytes(b"xx")
        (new / "a").write_bytes(b"AB")
        (old / "b").write_bytes(b"B" + bytes(B - 2))
        (new / "b").write_bytes(b"Q" * (B - 1))
        for root in (old, new):
            (root / "unchanged").write_bytes(bytes(B * 100))
        after = inventory(new)
        moves, rows, limits = layout(inventory(old), after)
        target = b"AB" + bytes(B - 2) + b"Q" * (B - 1) + bytes(1)
        for saved in (False, True):
            # After the literal A, only the first byte read from b lands in a.
            src = -2 if saved else B
            steps = [
                (0, -1, [(None, b"A"), (src, bytes(B - 1))]),
                (1, 0 if saved else -1, [(None, target[B:])]),
            ]
            if saved:
                steps.reverse()
            buffers = [bytearray() for _ in range(3)]
            prev = 0
            for k, slot, parts in steps:
                encode(buffers, k - prev, slot, k * B, parts, target, None)
                prev = k
            raw = struct.pack("<III", len(target), B if saved else 0, 2) + pack(buffers)
            stream, patch = self.work / "stream", self.work / f"patch-{saved}"
            stream.write_bytes(lzma.compress(raw, format=lzma.FORMAT_ALONE))
            write_patch(patch, after, moves, [(rows, stream, True)])
            result = verify(self.binary, old, new, patch, limits[1])
            self.assertEqual((result[2], result[6]), (B if saved else 0, 1))


if __name__ == "__main__":
    unittest.main()
