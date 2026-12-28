"""Independent small checks for the counting model and target reconstruction."""

import itertools
import math
import unittest
from collections import Counter

from information import floor, histogram, permute, target_after
from reference import B, emit


class InformationTests(unittest.TestCase):
    def test_count(self):
        hist = [Counter({0: 111, 1: 20, 2: 15, 3: 10}), Counter({4: 26, 5: 17})]
        count = 1
        for h in hist:
            vals = [v for k, v in h.items() if k]
            count *= math.factorial(sum(vals)) // math.prod(
                math.factorial(v) for v in vals
            )
        n = floor(hist)
        self.assertGreater(n, 0)
        self.assertLess(((256**n - 1) // 255) * 2**32, count)
        self.assertEqual(floor([Counter({1: 400})]), 0)

    def test_small_support(self):
        # All distinct permutations of the two streams give distinct targets.
        src = bytes([255, 0, 1, 77])
        residual = b"\x01\x01\x02"
        target = (
            bytes((x + y) & 255 for x, y in zip(src[:3], residual, strict=True)) + b"AB"
        )

        def raw(r, l):
            return b"".join(
                emit(target[:3] + l, 0, [(0, [(0, r), (-1, l)])], set(), {})
            )

        original = raw(residual, b"AB")
        results = set()
        for r, l in itertools.product(
            set(itertools.permutations(residual)), [b"AB", b"BA"]
        ):
            changed = raw(bytes(r), l)
            out = target_after(target, original, changed)
            self.assertEqual(
                out, bytes((x + y) & 255 for x, y in zip(src[:3], r, strict=True)) + l
            )
            results.add(bytes(out))
        self.assertEqual(len(results), 6)

    def test_zero_mask_and_groups(self):
        target = bytes(range(256)) * (65 * B // 256)
        raw = b"".join(
            emit(
                target,
                0,
                [(k, [(-1, target[k * B : (k + 1) * B])]) for k in reversed(range(65))],
                set(),
                {},
            )
        )
        data = permute(raw, 17)
        self.assertEqual(histogram(raw), histogram(data))
        out = target_after(target, raw, data)
        self.assertNotEqual(out, target)
        self.assertEqual(
            [i for i, x in enumerate(out) if x == 0], list(range(0, len(out), 256))
        )


if __name__ == "__main__":
    unittest.main()
