"""Tie and compatibility checks for the final encoding selector."""

import json
import lzma
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from records import export
from selection import admit, build_receiver, choose, generate, score


class TestSelection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(
            ["cargo", "build", "--locked", "--release", "--bins"], check=True
        )

    def test_fast_lzma_tie_and_reversed_ranking(self):
        self.assertTrue(admit(200, 200))
        self.assertFalse(admit(200, 201))
        self.assertTrue(admit(200, 198))

    def test_price_entire_instruction_stream(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "stream"
            data = random.Random(42).randbytes((1 << 20) + 3351)
            src.write_bytes(data)
            trial = lzma.compress(
                data,
                format=lzma.FORMAT_ALONE,
                filters=[
                    {
                        "id": lzma.FILTER_LZMA1,
                        "preset": 6,
                        "lc": 3,
                        "pb": 0,
                        "dict_size": 12 << 20,
                        "nice_len": 273,
                        "mode": lzma.MODE_FAST,
                        "mf": lzma.MF_HC4,
                        "depth": 16,
                    }
                ],
            )
            self.assertEqual(score(src), len(trial))

    def test_prefer_original_format_on_ties(self):
        self.assertEqual(choose({"legacy": 25, "baseline": 25, "chain": 25}), "legacy")
        self.assertEqual(
            choose({"legacy": 26, "baseline": 25, "chain": 25}), "baseline"
        )

    def test_chain_must_beat_both(self):
        self.assertEqual(choose({"legacy": 25, "baseline": 27, "chain": 26}), "legacy")
        self.assertEqual(choose({"legacy": 28, "baseline": 27, "chain": 26}), "chain")

    def test_second_order_must_strictly_beat_first(self):
        first = {"legacy": 100, "baseline": 96, "chain": 94}
        self.assertEqual(choose(dict(first, second_chain=94)), "chain")
        self.assertEqual(choose(dict(first, second_chain=93)), "second_chain")

    def test_screening_is_optional_and_never_overrides_the_final_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old, new, records = (root / k for k in ("old", "new", "records"))
            data = random.Random(37).randbytes(4096 * 5)
            old.write_bytes(data)
            new.write_bytes(data[4096:] + data[:4096])
            export(old, new, records)
            binary = build_receiver(root)

            def build(name, **options):
                work, output = root / name, root / (name + ".patch")
                work.mkdir()
                info = generate(old, new, records, work, output, binary, **options)
                return info, output.read_bytes()

            with patch("selection.score", side_effect=AssertionError):
                fast = build("fast", second=False)
                full = build("full", second=True)
            self.assertIn("second_chain", full[0]["sizes"])
            for scores, reason, expected in (
                ((100, 101), "skip", fast),
                ((100, 100), "keep", full),
                ((100, 99), "keep", full),
            ):
                with (
                    self.subTest(scores=scores),
                    patch("selection.score", side_effect=scores) as score_mock,
                ):
                    result, payload = build(str(scores[1]))
                    self.assertEqual(score_mock.call_count, 2)
                    self.assertEqual(result["screen"]["reason"], reason)
                    self.assertEqual(result["sizes"], expected[0]["sizes"])
                    self.assertEqual(payload, expected[1])

    def test_modes_require_patch_and_are_exclusive(self):
        cmd = [sys.executable, "research/selection.py", "old", "new"]
        for flags in (
            ["--full"],
            ["--fast"],
            ["--full", "--verify", "example"],
            ["--fast", "--full", "--patch", "example"],
            ["--legacy", "--full", "--patch", "example"],
        ):
            with self.subTest(flags=flags):
                result = subprocess.run(
                    [*cmd, *flags], capture_output=True, check=False
                )
                self.assertEqual(result.returncode, 2)

    def test_selector_modes_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            old, new = work / "old", work / "new"
            data = random.Random(37).randbytes(4096 * 5)
            old.write_bytes(data)
            new.write_bytes(data[4096:] + data[:4096])
            cmd = [sys.executable, "research/selection.py", old, new]

            def emit(name, *flags):
                dest = work / name
                report = json.loads(
                    subprocess.check_output([*cmd, "--patch", dest, *flags])
                )
                self.assertEqual(dest.stat().st_size, min(report["sizes"].values()))
                verified = json.loads(subprocess.check_output([*cmd, "--verify", dest]))
                self.assertEqual(verified["verified"], new.stat().st_size)
                return report

            legacy = emit("legacy", "--legacy")
            fast = emit("fast", "--fast")
            full = emit("full", "--full")
            default = emit("default")
            self.assertEqual(list(legacy["sizes"]), ["legacy"])
            self.assertEqual(fast["sizes"]["legacy"], legacy["sizes"]["legacy"])
            for explicit in (legacy, fast, full):
                self.assertNotIn("screen", explicit)
            self.assertEqual(full["orders"][0], fast["order"])
            self.assertEqual(len(full["orders"]), 2)
            self.assertEqual(
                full["sizes"].keys() - fast["sizes"].keys(), {"second_chain"}
            )
            screen = default["screen"]
            self.assertEqual(screen["second"], full["orders"][1])
            keep = screen["second_score"] <= screen["first_score"]
            self.assertEqual(screen["reason"], "keep" if keep else "skip")
            self.assertEqual(default["sizes"], (full if keep else fast)["sizes"])
            expected = work / ("full" if keep else "fast")
            self.assertEqual((work / "default").read_bytes(), expected.read_bytes())
            self.assertLessEqual(
                (work / "default").stat().st_size, (work / "fast").stat().st_size
            )
            self.assertEqual(old.read_bytes(), data)
            new.write_bytes(data[:100])
            only = emit("single")
            self.assertEqual(only["orders"], ["w1"])
            self.assertNotIn("second_chain", only["sizes"])
            self.assertEqual(only["screen"]["reason"], "single")
            self.assertNotIn("second_score", only["screen"])


if __name__ == "__main__":
    unittest.main()
