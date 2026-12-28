"""Offline checks for the decision, protocol and paired observations."""

import csv
import hashlib
import random
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from order_gate import MODES, ROOT, compare, prepare, rotate
from report_order_gate import (
    check_result,
    decision,
    projects,
    read,
    score_orders,
    totals,
)


class OrderGateTests(unittest.TestCase):
    def test_promotion_boundaries(self):
        # The percentages refer to incremental savings and incremental time.
        self.assertEqual(decision((1000, 900, 910), (100, 120, 110)), (0.9, 0.5, True))
        self.assertFalse(decision((1000, 900, 911), (100, 120, 110))[2])
        self.assertFalse(decision((1000, 900, 910), (100, 120, 111))[2])
        self.assertFalse(decision((1000, 1000, 1000), (100, 120, 105))[2])
        self.assertFalse(decision((1000, 900, 900), (100, 100, 90))[2])

    def test_median_within_each_pair_before_pooling(self):
        def row(times):
            return {**dict.fromkeys(MODES, 10), "times": dict.fromkeys(MODES, times)}

        rows = [row([90, 1, 2]), row([3, 90, 1])]
        self.assertEqual(totals(rows), ([20] * 3, [5] * 3))
        for start in range(3):
            rounds = [rotate(start, trial) for trial in range(3)]
            for column in zip(*rounds, strict=True):
                self.assertCountEqual(column, MODES)

    def test_disjoint_development_inputs(self):
        def normalize(name):
            return re.sub(r"[-_.]+", "-", name).lower()

        manifests = [ROOT / "carry-holdout.tsv", ROOT / "second-order.tsv"]
        prior = {
            normalize(line.split()[0])
            for path in [
                *manifests,
                *(
                    ROOT / f"{k}.txt"
                    for k in ("holdout", "external", "sequence-holdout", "large")
                ),
            ]
            for line in path.read_text().splitlines()
        }
        tokens = {
            token
            for path in [*manifests, *ROOT.glob("*wheels.txt")]
            for token in path.read_text().split()
        }
        prior.update(
            normalize(Path(t).name.split("-")[0]) for t in tokens if t.endswith(".whl")
        )
        for study, count in (
            ("order-gate", 50),
            ("priced-order", 55),
            ("lzma-order", 63),
        ):
            names = set(map(normalize, projects(study)))
            self.assertEqual(len(names), count)
            self.assertFalse(names & prior)
            manifest = ROOT / f"{study}.tsv"
            with manifest.open() as f:
                for row in csv.reader(f, delimiter="\t"):
                    for endpoint in row[4:]:
                        if endpoint != "missing":
                            self.assertNotIn(endpoint.split()[1], tokens)
            prior.update(names)
            tokens.update(manifest.read_text().split())

    def test_replay_restores_the_measured_sources(self):
        for study, frozen in (
            (
                "order-gate",
                "3c3d25d6ab440aff31dda6c5572bb73ecfc7a51d0eff698a9f9162f4b0f09af4",
            ),
            (
                "priced-order",
                "d305371caeeb4fc4dbf8648bb49b15ffd6ce4c8e4b7615ab7e4e1ea55f194d2b",
            ),
            (
                "lzma-order",
                "0e04f57add732b056f13dd1f21074f7dc6b05dc67e2a78a0c3eab4721df449f5",
            ),
        ):
            with self.subTest(study=study), tempfile.TemporaryDirectory() as folder:
                dest = Path(folder)
                if study == "lzma-order":
                    # Replay works even when TMPDIR lives inside a repository.
                    subprocess.run(["git", "init", "-q", dest], check=True)
                    dest = dest / "experiment"
                    dest.mkdir()
                prepare(dest, study)
                checks = dest / "research" / f"{study}.sha256"
                self.assertEqual(
                    hashlib.sha256(checks.read_bytes()).hexdigest(), frozen
                )
                for line in checks.read_text().splitlines():
                    digest, name = line.split()
                    actual = hashlib.sha256((dest / name).read_bytes()).hexdigest()
                    self.assertEqual(actual, digest, name)

    def test_wrong_payload_rejected_even_at_same_size(self):
        base = {"order": "forward", "sizes": {"chain": 3}, "scratch": 0}
        results = {
            "fast": base,
            "full": dict(
                base, orders=["forward", "w16"], sizes={"chain": 3, "second_chain": 2}
            ),
            "screened": dict(
                base,
                orders=["forward"],
                screen={
                    "reason": "skip",
                    "first_score": 10,
                    "second_score": 20,
                    "second": "w16",
                },
            ),
        }
        patches = {"fast": b"abc", "full": b"xy", "screened": b"abc"}
        self.assertEqual(compare(results, patches)["screened"], 3)
        with self.assertRaises(ValueError):
            compare(results, dict(patches, screened=b"bad"))

    def test_published_observations(self):
        for study, count, sizes, times in (
            (
                "order-gate",
                55,
                [6173290, 6122703, 6132574],
                [147768401957, 200826787582, 178342318375],
            ),
            (
                "priced-order",
                62,
                [17613458, 17555613, 17582635],
                [397371561206, 523050757080, 456168062833],
            ),
            (
                "lzma-order",
                78,
                [15493957, 15469227, 15469549],
                [288424579128, 386623833417, 325341606919],
            ),
        ):
            with self.subTest(study=study):
                counts, rows = read(
                    ROOT / f"{study}.csv",
                    ROOT / f"{study}-timing.csv",
                    study=study,
                )
                self.assertEqual(sum(counts.values()), 2 * len(projects(study)))
                self.assertEqual(len(rows), count)
                self.assertEqual(totals(rows), (sizes, times))
                self.assertEqual(decision(sizes, times)[2], study == "lzma-order")

    def test_wrong_measurements_rejected(self):
        results = ROOT / "order-gate.csv"
        timing = ROOT / "order-gate-timing.csv"
        _, rows = read(results, timing)
        with (ROOT / "order-gate.tsv").open() as f:
            pair = next(
                p
                for p in csv.reader(f, delimiter="\t")
                if p[:2] == [rows[0]["project"], rows[0]["platform"]]
            )
        for change in (
            {"screened": "0"},
            {"reason": "invalid"},
            {"fast_scratch": str(int(rows[0]["limit"]) + 1)},
        ):
            with self.assertRaises(ValueError):
                check_result(pair, rows[0] | change)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "invalid.csv"
            lines = timing.read_text().splitlines()
            for bad in (
                lines[:-1],
                [*lines, lines[-1]],
                [lines[0], lines[2], lines[1], *lines[3:]],
            ):
                path.write_text("\n".join(bad))
                with self.assertRaises(ValueError):
                    read(results, path)

    def test_priced_ranking_can_change(self):
        with (ROOT / "order-gate.tsv").open() as f:
            pair = next(csv.reader(f, delimiter="\t"))
        with (ROOT / "order-gate.csv").open() as f:
            row = next(csv.DictReader(f))
        row.update(first_score="200", second_score="199", reason="close")
        check_result(pair, row, study="priced-order")
        with self.assertRaises(ValueError):
            check_result(pair, row)
        row.update(second_score="201")
        check_result(pair, row, study="priced-order")
        row.update(second_score="202")
        with self.assertRaises(ValueError):
            check_result(pair, row, study="priced-order")
        check_result(pair, row)

    def test_lzma_keeps_a_tie_but_no_larger_score(self):
        with (ROOT / "order-gate.tsv").open() as f:
            pair = next(csv.reader(f, delimiter="\t"))
        with (ROOT / "order-gate.csv").open() as f:
            row = next(csv.DictReader(f))
        row.update(first_score="200", second_score="200", reason="keep")
        check_result(pair, row, study="lzma-order")
        with self.assertRaises(ValueError):
            check_result(pair, row | {"second_score": "201"}, study="lzma-order")
        with self.assertRaises(ValueError):
            check_result(pair, row | {"reason": "skip"}, study="lzma-order")

    def test_replay_treats_the_rules_independently(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            a.write_bytes(bytes(4096))
            b.write_bytes(random.Random(11).randbytes(4096))
            with patch(
                "report_order_gate.instruction_scores",
                side_effect=[(200, 200), (202, 199), (200, 200), (199, 201)],
            ) as score:
                one = score_orders(a, None, None)
                self.assertEqual({data[0] for data in one.values()}, {"single"})
                score.assert_not_called()
                with patch("report_order_gate.schedule", side_effect=[[1, 0], [0, 1]]):
                    result = score_orders(a, b, None)
                    self.assertEqual(result["raw"][0], "reverse")
                    self.assertEqual(result["priced"][0], "skip")
                    self.assertEqual(result["lzma"][0], "keep")
                with patch(
                    "report_order_gate.schedule", side_effect=[[0, 1, 2], [1, 2, 0]]
                ):
                    result = score_orders(a, b, None)
                    self.assertEqual(result["raw"][0], "skip")
                    self.assertEqual(result["priced"][0], "close")
                    self.assertEqual(result["lzma"][0], "skip")


if __name__ == "__main__":
    unittest.main()
