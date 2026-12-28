import io
import tempfile
import unittest
from pathlib import Path

from deploy import Image
from report_deploy import read


class DeploymentTests(unittest.TestCase):
    def test_limit_checked_before_write(self):
        f = io.BytesIO(b"old")
        image = Image(f, 4)
        image.seek(3)
        image.write(b"!")
        image.seek(3)
        with self.assertRaises(ValueError):
            image.write(b"xx")
        self.assertEqual(f.getvalue(), b"old!")

    def test_missing_or_impossibly_fast_trials_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid.csv"
            header = "project,tool,mbps,repeat,bytes,extra,generation_s,send_s,completion_s,rss_mib\n"
            path.write_text(header)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                read(path)
            path.write_text(header + "frozenlist,sequence,2,1,158028,4328,1,0.01,1,4\n")
            with self.assertRaisesRegex(ValueError, "pacing"):
                read(path)


if __name__ == "__main__":
    unittest.main()
