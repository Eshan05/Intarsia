"""Check the match filter against exhaustive subsets on small blocks."""

import random
import unittest

from match_cost import choose, cost, encode, length, v


class MatchTests(unittest.TestCase):
    def test_lengths(self):
        for n in (0, 63, 64, 8191, 8192, 2**20, 2**27, 2**31 - 1):
            for x in (n, -n - 1):
                self.assertEqual(length(x), len(v(x)))

    def test_exhaustive(self):
        rng = random.Random(171)
        dest = 4096
        for _ in range(60):
            parts = []
            target = bytearray(dest)
            for _ in range(7):
                n = rng.choice([1, 4, 16, 63, 64, 128])
                off = rng.choice([None, -8192, 0, dest, dest + 63, 2**30])
                parts.append((off, rng.choice([bytes(n), rng.randbytes(n)])))
                target.extend(rng.choice([bytes(n), rng.randbytes(n)]))
            reads = [i for i, (off, _) in enumerate(parts) if off is not None]

            def score(keep, parts=parts, target=target):
                base = pos = dest
                total = run = 0
                for i, (off, data) in enumerate(parts):
                    n = len(data)
                    if i in keep:
                        if run:
                            total += len(v(-run))
                            run = 0
                        total += len(v(n)) + len(v(off - base)) + cost(data)
                        base = off + n
                    else:
                        run += n
                        total += cost(target[pos : pos + n])
                    pos += n
                return total + (len(v(-run)) if run else 0)

            optimum = min(
                score({i for j, i in enumerate(reads) if mask & (1 << j)})
                for mask in range(1 << len(reads))
            )
            self.assertEqual(score(choose(dest, parts, target)), optimum)

    def test_merge_and_cursor(self):
        parts = [(-64, b"ab"), (7, b"cd"), (None, b"e"), (8, b"f"), (1, b"gh")]
        ctrl, diff, lit = buffers = [bytearray() for _ in range(3)]
        encode(buffers, 1, 0, 0, parts, b"12345678", {0, 4})
        self.assertEqual(ctrl, b"".join(map(v, [1, 0, 3, 2, -64, -4, 2, 63])))
        self.assertEqual(diff, b"abgh")
        self.assertEqual(lit, b"3456")


if __name__ == "__main__":
    unittest.main()
