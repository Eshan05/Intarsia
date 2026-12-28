"""Cross-check Rust group search with independent whole-stream enumeration."""

import itertools
import lzma
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from match_cost import pack
from orders import verify
from reference import B, v


class LimitTests(unittest.TestCase):
    def test_optimum(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = Path(tmp)
            old, new, a, b, patch = [w / s for s in ("old", "new", "a", "b", "patch")]
            n = 129 * B
            old.write_bytes(bytes(n))
            target = bytes(range(256)) * (n // 256)
            new.write_bytes(target)
            head = struct.pack("<III", n, 0, 129)
            groups = []
            for start, end in ((0, 64), (64, 128), (128, 129)):
                payload = target[start * B : end * B]
                ctrl = [v(int(i > 0)) + v(-1) + v(1) for i in range(start, end)]
                groups.append(
                    (
                        pack((b"".join(c + v(B) + v(0) for c in ctrl), payload, b"")),
                        pack((b"".join(c + v(-B) for c in ctrl), b"", payload)),
                    )
                )
            for i, file in enumerate((a, b)):
                file.write_bytes(head + b"".join(g[i] for g in groups))
            result = subprocess.check_output(
                ["target/release/optimize", a, b, patch], text=True
            )
            choices, paths, lower, _, _ = map(int, result.split())
            verify(old, new, patch)
            sizes = []
            for lc, pb in ((3, 2), (3, 0), (0, 0)):
                filters = [{"id": lzma.FILTER_LZMA1, "preset": 6, "lc": lc, "pb": pb}]
                for parts in itertools.product(*groups):
                    sizes.append(
                        len(
                            lzma.compress(
                                head + b"".join(parts),
                                format=lzma.FORMAT_ALONE,
                                filters=filters,
                            )
                        )
                    )
            self.assertEqual(
                (choices, paths, lower, patch.stat().st_size),
                (3, len(sizes), min(sizes), min(sizes)),
            )


if __name__ == "__main__":
    unittest.main()
