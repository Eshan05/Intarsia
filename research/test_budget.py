"""Boundary tests for the isolated verifier and measured frontier."""

import lzma
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from budget import build
from budget_select import checkpoints
from report_budget import best_total, frontier


class BudgetTests(unittest.TestCase):
    def test_nested_allowances(self):
        for n in (128, 40960, 409601, 12345678):
            for growth in (0, 1, n // 20):
                previous = set()
                for limit in sorted({growth, n // 100, n // 10, n, n // 10 - 1}):
                    if limit < growth:
                        with self.assertRaises(ValueError):
                            checkpoints(n, growth, limit)
                        continue
                    values = checkpoints(n, growth, limit)
                    self.assertEqual(values, sorted(set(values)))
                    self.assertTrue(previous.issubset(values))
                    self.assertEqual(values[0], growth)
                    self.assertLessEqual(len(values), 3)
                    self.assertTrue(
                        all(x <= limit and (x - growth) % 4096 == 0 for x in values)
                    )
                    previous = set(values)

    def test_frontier(self):
        cells = {
            0: (0, 100),
            1: (0, 100),
            5: (4096, 101),
            10: (8192, 99),
            20: (16384, 99),
        }
        self.assertEqual(list(frontier(cells)), [(0, 100), (8192, 99)])
        self.assertEqual(best_total([cells], 5), 100)
        self.assertEqual(best_total([cells], 20), 99)

    def test_growth(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            build(base)
            old, new, records = base / "old", base / "new", base / "records"
            old.write_bytes(b"a")
            new.write_bytes(b"ab")
            records.write_bytes(struct.pack("<IIiH", 1, 2, -1, 2) + b"ab")
            bins = base / "target/release"
            raw = base / "raw"
            plan = [bins / "plan", records, new, raw, "adaptive"]
            reject = dict(os.environ, INTARSIA_BUDGET_BYTES="0")
            accept = dict(os.environ, INTARSIA_BUDGET_BYTES="1")
            self.assertNotEqual(
                subprocess.run(
                    plan, env=reject, check=False, capture_output=True
                ).returncode,
                0,
            )
            subprocess.run(plan, env=accept, check=True, capture_output=True)
            patch = base / "patch"
            patch.write_bytes(lzma.compress(raw.read_bytes(), format=lzma.FORMAT_ALONE))
            verify = [bins / "intarsia", "verify", old, patch, new]
            subprocess.run(verify, env=accept, check=True, capture_output=True)
            self.assertNotEqual(
                subprocess.run(
                    verify, env=reject, check=False, capture_output=True
                ).returncode,
                0,
            )


if __name__ == "__main__":
    unittest.main()
