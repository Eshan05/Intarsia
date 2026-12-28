import base64
import json
import lzma
import tempfile
import unittest
from pathlib import Path

from chrome import framework_layout
from chrome_profiles import PROFILES, digest, encode
from chrome_updater import NEW, OLD, evidence


class ChromeTest(unittest.TestCase):
    def test_layouts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = bytes(range(256)) * 1024
            (root / "old").write_bytes(data)
            (root / "new").write_bytes(data[:-1] + b"a")
            for count in (4, 8):
                framework_layout(root, count)
            self.assertEqual((root / "old").read_bytes(), data)

    def test_profiles_preserve_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "sample"
            src.write_bytes(
                lzma.compress(bytes(range(256)) * 1024, format=lzma.FORMAT_ALONE)
            )
            for profile in PROFILES[1:]:
                out = src.with_name(profile)
                encode(src, out, profile)
                self.assertEqual(digest(src), digest(out))

    def test_successful_pair_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history"
            event = {"previousversion": OLD, "nextversion": NEW, "eventresult": 1}
            events = [dict(event, eventtype=14, downloaded=123, download_time_ms=456)]

            def save():
                app = {"appid": "com.google.chrome", "version": NEW, "events": events}
                data = json.dumps({"request": {"apps": [app]}}).encode()
                path.write_text(
                    json.dumps(
                        {
                            "eventType": "POST_REQUEST",
                            "request": base64.b64encode(data).decode(),
                        }
                    )
                )

            save()
            with self.assertRaises(ValueError):
                evidence([path])
            events.append(dict(event, eventtype=3))
            save()
            self.assertEqual(evidence([path]), (123, 456))
            events[0]["pipeline_id"] = "chosen"
            save()
            ops = [
                {"type": "download", "size": 123},
                {"type": "xz"},
                {"type": "zucc"},
                {"type": "crx3"},
            ]
            check = {
                "nextversion": NEW,
                "pipelines": [{"pipeline_id": "chosen", "operations": ops}],
            }
            response = {
                "response": {
                    "apps": [{"appid": "com.google.chrome", "updatecheck": check}]
                }
            }
            payload = base64.b64encode(
                b")]}'\n" + json.dumps(response).encode()
            ).decode()
            with path.open("a") as f:
                f.write(
                    "\n"
                    + json.dumps({"eventType": "POST_REQUEST", "response": payload})
                )
            self.assertEqual(
                evidence([path], pipeline=True),
                (123, 456, ("download", "xz", "zucc", "crx3")),
            )
            events[0]["previousversion"] = "different"
            save()
            with self.assertRaises(ValueError):
                evidence([path])


if __name__ == "__main__":
    unittest.main()
