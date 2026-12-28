"""Check the holdout inputs and published measurements without downloading wheels."""

import csv
import io
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from report_second_order import ROOT, read, timing
from second_order_inputs import projects


class SecondOrderTests(unittest.TestCase):
    def test_fresh_projects_and_wheel_hashes(self):
        with (ROOT / "second-order.tsv").open() as f:
            pairs = list(csv.reader(f, delimiter="\t"))
        expected = [
            (name, platform) for name in projects() for platform in ("mac", "linux")
        ]
        self.assertEqual([(r[0], r[1]) for r in pairs], expected)
        prior = [*ROOT.glob("*wheels.txt"), ROOT / "carry-holdout.tsv"]
        tokens = {token for path in prior for token in path.read_text().split()}

        def normalize(name):
            return re.sub(r"[-_.]+", "-", name).lower()

        earlier = {
            normalize(Path(s).name.split("-")[0]) for s in tokens if s.endswith(".whl")
        }
        self.assertFalse(earlier & set(map(normalize, projects())))
        for row in pairs:
            for endpoint in row[4:]:
                if endpoint != "missing":
                    self.assertNotIn(endpoint.split()[1], tokens)

    def test_measured_winners_and_costs(self):
        rows = read(ROOT / "second-order.tsv", ROOT / "second-order.csv")
        eligible = [r for r in rows if r["status"] == "verified"]
        with redirect_stdout(io.StringIO()):
            timing(eligible, ROOT / "second-order-timing.csv")
            timing(eligible, ROOT / "second-order-replay-timing.csv")
        previous = read(ROOT / "carry-holdout.tsv", ROOT / "second-order-known.csv")
        with (ROOT / "selection-carry.csv").open() as f:
            baseline = [r["bytes"] for r in csv.DictReader(f)]
        self.assertEqual(
            [r["fast"] for r in previous if r["status"] == "verified"], baseline
        )

    def test_full_mode_meets_original_release_protocol(self):
        rows = read(ROOT / "second-order.tsv", ROOT / "second-order.csv")
        savings = [
            (r["project"], int(r["fast"]) - int(r["chosen"]))
            for r in rows
            if r["status"] == "verified"
        ]
        self.assertGreaterEqual(len({p for p, n in savings if n > 0}), 2)
        deltas = [n for _, n in savings]
        self.assertGreaterEqual(min(deltas), 0)
        self.assertGreater(sum(deltas) - max(deltas), 0)

    def test_reject_incomplete_or_mismeasured_rows(self):
        manifest = ROOT / "second-order.tsv"
        with (ROOT / "second-order.csv").open() as f:
            rows = list(csv.DictReader(f))
        index = next(i for i, row in enumerate(rows) if row["status"] == "verified")
        row = rows[index]
        changes = [
            {"chosen": int(row["fast"]) + 1},
            {"scratch": int(row["limit"]) + 1},
            {"second_order": row["first_order"]},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "trial.csv"
            for change in changes:
                with dest.open("w") as f:
                    writer = csv.DictWriter(f, fieldnames=row.keys())
                    writer.writeheader()
                    writer.writerows([*rows[:index], row | change, *rows[index + 1 :]])
                with self.assertRaises(ValueError):
                    read(manifest, dest)
            with dest.open("w") as f:
                writer = csv.DictWriter(f, fieldnames=row.keys())
                writer.writeheader()
                writer.writerows(rows[:-1])
            with self.assertRaises(ValueError):
                read(manifest, dest)


if __name__ == "__main__":
    unittest.main()
