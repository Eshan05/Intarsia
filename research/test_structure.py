import unittest

from reference import emit
from structure import runs, shuffle


class Reverse:
    def shuffle(self, parts):
        parts.reverse()


class StructureTests(unittest.TestCase):
    def test_paired_boundaries(self):
        args = b"abcdef", [2, 3, 1]
        self.assertEqual(shuffle(*args, "aligned", Reverse()), b"fcdeab")
        self.assertEqual(shuffle(*args, "shifted", Reverse()), b"cadefb")
        self.assertEqual(shuffle(*args, "four", Reverse()), b"efabcd")

    def test_only_complete_instructions_inside_literal(self):
        code = b"\x90" * 128 + b"\x48\x89\xc0"
        target = b"abc" + code
        parts = [(-1, target[:-1]), (-1, target[-1:])]
        raw = b"".join(emit(target, 0, [(0, parts)], set(), {}))
        self.assertEqual(
            list(runs(raw, 3, code)), [(len(raw) - 131, 128, bytes([1]) * 128)]
        )


if __name__ == "__main__":
    unittest.main()
