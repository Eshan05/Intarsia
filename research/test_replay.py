"""Release replay checks using only repository data and disposable output."""

import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import figures
import replay
import report_carry
import report_planner
from report_overhead import ROOT, load
from summarize import summarize


class ReplayTests(unittest.TestCase):
    def test_figures_from_outside_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = ROOT.resolve() / "figures.py"
            out = Path(tmp) / "figures"
            subprocess.run(
                [sys.executable, script, "--output", out],
                cwd=tmp,
                check=True,
                capture_output=True,
            )
            self.assertEqual(
                {f.stem for f in out.iterdir()},
                {"rotation", "budget", "savings", "comparison"},
            )
            for f in out.iterdir():
                self.assertEqual(f.read_bytes(), (figures.DOCS / f.name).read_bytes())
                self.assertEqual(
                    ET.parse(f).getroot().tag, "{http://www.w3.org/2000/svg}svg"
                )
            stale = out / "savings.svg"
            stale.write_text("old")
            with (
                patch.object(figures, "DOCS", out),
                patch.object(sys, "argv", ["figures.py"]),
                patch("builtins.print"),
                self.assertRaisesRegex(SystemExit, "savings.svg"),
            ):
                figures.main()
            self.assertEqual(stale.read_text(), "old")

    def test_every_historical_label_resolves_to_the_right_pair(self):
        pairs = replay.wheel_pairs()
        labels = [row["project"] for row in load(ROOT / "selection.csv")]
        self.assertEqual(len(set(labels)), 18)
        rows = load(ROOT / "competitors.csv")
        self.assertEqual(labels, [row["project"] for row in rows])
        for row in rows:
            name = row["project"]
            if name == "exe":
                continue
            old, new = pairs[name]
            self.assertEqual(
                [old.split()[-1], new.split()[-1]], [row["old"], row["new"]]
            )
        self.assertIn("polars-1.26.0-", pairs["polars1.26.0"][0])
        self.assertIn("polars-1.30.0-", pairs["polars"][0])

    def test_check_compares_bytes_and_rejects_invalid_times(self):
        expected = {"adaptive": "100", "adaptive_ms": "44"}
        replay.check(expected, {"adaptive": 100, "adaptive_ms": 50})
        for size, ms in [(99, 44), (100, float("nan")), (100, -1)]:
            with self.assertRaises(ValueError):
                replay.check(expected, {"adaptive": size, "adaptive_ms": ms})

    def test_studies_do_not_substitute_recorded_sizes(self):
        measured = {"forward": 20, "reverse": 25, "adaptive": 19}
        with patch("selection.run", return_value=measured) as runner:
            result = replay.measure(
                "selection", "large", "catboost", "a", "b", "r", "w"
            )
        runner.assert_called_once_with("a", "b", "r", "w")
        self.assertEqual(result["fixed"], 20)
        self.assertEqual(result["adaptive"], 19)

    def test_rejects_unverified_blender(self):
        with self.assertRaisesRegex(ValueError, "4.3.1"):
            replay.check_blender((ROOT / "selection.csv", ROOT / "orders.txt"))

    def test_slot_order_only_patches_the_disposable_copy(self):
        reference = (ROOT / "reference.py").read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            old, new, records = (work / s for s in ("old", "new", "records"))
            old.write_bytes(bytes(range(256)) * 32)
            new.write_bytes(old.read_bytes()[2:] + b"ok")
            replay.export(old, new, records)
            row = replay.slot_order("small", records, new, work)
            self.assertEqual(row["raw_bytes"], (work / "python.raw").stat().st_size)
            self.assertIn("end[j] = None", (work / "reference.py").read_text())
            self.assertEqual(
                (work / "python.raw").read_bytes(), (work / "rust.raw").read_bytes()
            )
        self.assertEqual(reference, (ROOT / "reference.py").read_bytes())

    def test_published_samples(self):
        results = report_planner.medians(ROOT / "planner.txt")
        self.assertEqual(set(results), {"orjson", "lxml", "pydantic-core", "exe"})
        self.assertEqual(round(results["exe"]["rust"][0], 1), 879.2)
        self.assertEqual(
            report_planner.orders(ROOT / "orders.txt"), (31_065_726, 36_931_089)
        )

    def test_pipeline_repeat_reproduces_the_three_wheel_pairs(self):
        def identities(path):
            lines = path.read_text().splitlines()
            list(summarize(lines))  # Three trials per pipeline and pair.
            fields = ("pair", "pipeline", "repeat", "patch_bytes", "sha256")
            return sorted(
                tuple(row[k] for k in fields) for row in map(json.loads, lines)
            )

        original = identities(ROOT / "pipeline.jsonl")
        repeat = identities(ROOT / "pipeline-replay.jsonl")
        self.assertEqual(len(repeat), 18)
        self.assertEqual(repeat, [row for row in original if row[0] != "exe"])

    def test_missing_orders_and_edited_samples_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "edited"
            lines = (ROOT / "orders.txt").read_text().splitlines()
            data.write_text("\n".join(lines[:-1]))
            with self.assertRaisesRegex(ValueError, "incomplete"):
                report_planner.orders(data)
            samples = (ROOT / "planner.txt").read_text().splitlines()
            samples[1] = "rust 0.001 1"
            data.write_text("\n".join(samples))
            with self.assertRaisesRegex(ValueError, "median"):
                report_planner.medians(data)
            with self.assertRaisesRegex(ValueError, "allowance"):
                report_planner.verification(
                    "verified 100 bytes, scratch 1, growth 1, budget 1"
                )

    def test_carry_exclusions_and_winners(self):
        carry, first, second = (
            ROOT / f"{name}.csv"
            for name in ("carry-holdout", "selection-carry", "second-order-known")
        )
        rows, counts = report_carry.compare(carry, first, second)
        self.assertEqual(
            counts, {"verified": 20, "missing": 3, "unchanged": 1, "infeasible": 8}
        )
        self.assertEqual(
            sum(int(r["baseline"]) - int(r["chain"]) for r in rows), 62_085
        )
        self.assertEqual(sum(int(r["fast"]) - int(r["chosen"]) for r in rows), 24_852)
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "first.csv"
            header, data = first.read_text().split("\n", 1)
            bad.write_text(header + "\n" + data.replace(",chain,", ",baseline,", 1))
            with self.assertRaisesRegex(ValueError, "winner"):
                report_carry.compare(carry, bad, second)


if __name__ == "__main__":
    unittest.main()
