"""Regression cases for disjoint covers, manifest cost and scratch eligibility."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import grouping
from directory import write_patch
from grouping import covers, search, verify_variants


class GroupingTests(unittest.TestCase):
    def test_grouping(self):
        choices = {frozenset(s): s for s in ["a", "b", "c", "ab", "bc", "abc"]}
        assert set(map(tuple, covers(frozenset("abc"), choices))) == {
            ("a", "b", "c"),
            ("ab", "c"),
            ("a", "bc"),
            ("abc",),
        }
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            rows = [[p, 4096, 4096] for p in "ab"]
            after = {p: ["f", 420, 4096, "digest"] for p in "ab"}
            base = work / "base"
            base.write_bytes(bytes(1000))
            small = work / "small"
            small.write_bytes(bytes(100))
            better = work / "better"
            better.write_bytes(bytes(50))
            original = [(rows, base, True)]
            generated = {("a",): {4096: small, 8192: better}, ("b",): {4096: small}}

            def ranked(cap):
                return sorted(
                    search(rows, after, {}, original, generated, cap),
                    key=lambda x: x[0],
                )

            assert len(ranked(0)) == 1
            assert len(ranked(4096)) == 2
            assert ranked(8192)[0][0] < ranked(4096)[0][0]
            for i, (size, _, variants) in enumerate(ranked(8192)):
                streams = [v[0] for v in variants]
                patch = work / str(i)
                write_patch(patch, after, {}, streams)
                assert patch.stat().st_size == size

    def test_score_each_descriptor_once(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            rows = [[str(i), 49152, 49152] for i in range(10)]
            after = {p: ["f", 420, n, "digest"] for p, _, n in rows}
            small, large = work / "first", work / "second"
            small.write_bytes(b"a")
            large.write_bytes(b"b")
            options = {4096: small, 8192: large}
            generated = {(r[0],): options for r in rows}
            generated[tuple(after)] = options
            with patch.object(grouping, "header", wraps=grouping.header) as header:
                ranked = list(search(rows, after, {}, [], generated, 8192))
            self.assertEqual(len(ranked), 2)
            self.assertEqual(header.call_count, 2)
            self.assertTrue(
                all(len(group) == 2 for _, _, groups in ranked for group in groups)
            )

    def test_equal_size_fallback_and_distinct_padding(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            rows = [["a", 1, 1]]
            after = {"a": ["f", 420, 1, "digest"]}
            first, second = work / "first", work / "second"
            first.write_bytes(b"a")
            second.write_bytes(b"b")
            generated = {("a",): {0: first, 4096: second}}
            size, _, variants = next(search(rows, after, {}, [], generated, 4096))
            out = work / "winner"
            with patch.object(
                grouping, "verify", side_effect=[ValueError("bad candidate"), [1]]
            ) as verify:
                result = verify_variants(
                    None, None, None, out, 4096, after, {}, size, variants
                )
            self.assertEqual(verify.call_count, 2)
            self.assertEqual(result, [1])
            self.assertTrue(out.read_bytes().endswith(b"b"))
            with patch.object(grouping, "header", wraps=grouping.header) as header:
                list(search(rows, after, {}, [(rows, first, False)], generated, 0))
            self.assertEqual(header.call_count, 2)


if __name__ == "__main__":
    unittest.main()
