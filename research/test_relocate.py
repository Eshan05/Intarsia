"""Checks for candidate-only normalization and V3 scratch ownership."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from relocate import B, mask, prepare_fixtures, queries


class RelocateTests(unittest.TestCase):
    def test_prepare_publishes_only_complete_fixtures(self):
        def fail(work, cache):
            (work / "partial").touch()
            raise ValueError("baseline drift")

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "elf"
            with (
                patch("relocate.prepare", side_effect=fail),
                self.assertRaisesRegex(ValueError, "baseline drift"),
            ):
                prepare_fixtures(dest, None)
            self.assertFalse(dest.exists())
            with patch(
                "relocate.prepare", side_effect=lambda root, _: (root / "done").touch()
            ):
                prepare_fixtures(dest, None)
                with self.assertRaises(FileExistsError):
                    prepare_fixtures(dest, None)
            self.assertEqual(list(dest.iterdir()), [dest / "done"])

    def test_normalized_fields(self):
        data = bytes.fromhex("e811223344 488d0544556677 0f85aabbccdd b812345678 eb01")
        self.assertEqual(
            mask(data),
            bytes.fromhex("e800000000 488d0500000000 0f8500000000 b812345678 eb01"),
        )

    def test_last_read_before_slot_reuse(self):
        steps = [
            (0, 0, [(None, B)]),
            (1, -1, [(None, B)]),
            (2, 0, [(None, B)]),
            (3, -1, [(None, B)]),
        ]
        query, length = queries(steps, 4 * B, 0, 4 * B)
        self.assertEqual(list(map(int, query.split()))[:5], [4, 2, 1, 4, 3])
        self.assertEqual(length, 4 * B)


if __name__ == "__main__":
    unittest.main()
