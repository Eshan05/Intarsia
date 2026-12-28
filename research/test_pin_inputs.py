"""Exercise historical selection rules without network or binary execution."""

import csv
import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import pin_inputs as pin
from packaging.utils import canonicalize_name


def entry(version, tag="cp312-cp312-manylinux_2_17_x86_64"):
    name = f"example-{version}-{tag}.whl"
    return {
        "filename": name,
        "upload_time": "2025-01-01",
        "yanked": False,
        "url": f"https://files.pythonhosted.org/{name}",
        "size": 10,
    }


def archive(members):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name, size in members.items():
            z.writestr(name, b"\x7fELF" + bytes(size))
    return data.getvalue()


class WheelSelectionTests(unittest.TestCase):
    def test_unseen_cohorts_exclude_previous_projects_and_wheels(self):
        prior_projects, prior_digests = set(), set()
        for manifest in (
            "wheels",
            "order-wheels",
            "holdout-wheels",
            "large-wheels",
            "external-wheels",
            "sequence-wheels",
            "carry-holdout",
        ):
            if manifest == "carry-holdout":
                with (pin.ROOT / "carry-holdout.tsv").open() as f:
                    entries = [
                        v for row in csv.reader(f, delimiter="\t") for v in row[4:]
                    ]
                projects = {canonicalize_name(n) for n in pin.CARRY_PROJECTS}
            else:
                entries = (pin.ROOT / f"{manifest}.txt").read_text().splitlines()
                projects = set()
            digests = set()
            for entry in entries:
                if entry == "missing":
                    continue
                url, digest, *_ = entry.split()[-5:]
                projects.add(canonicalize_name(Path(url).name.split("-")[0]))
                digests.add(digest)
            if manifest == "sequence-wheels":
                # Include cases without a wheel, such as a missing release.
                projects.update(
                    canonicalize_name(s.split()[0])
                    for s in (pin.ROOT / "sequence-holdout.txt")
                    .read_text()
                    .splitlines()
                )
            if manifest in ("sequence-wheels", "carry-holdout"):
                self.assertFalse(projects & prior_projects, manifest)
                self.assertFalse(digests & prior_digests, manifest)
            prior_projects.update(projects)
            prior_digests.update(digests)

    def test_protocol_order(self):
        with (pin.ROOT / "carry-holdout.tsv").open() as f:
            pairs = list(csv.reader(f, delimiter="\t"))
        self.assertEqual(
            [
                (name, platform)
                for name in pin.CARRY_PROJECTS
                for platform in ("mac", "linux")
            ],
            [(r[0], r[1]) for r in pairs],
        )

    def test_carry_ranking(self):
        mac = entry(1, "cp312-cp312-macosx_12_0_universal2")
        self.assertEqual(pin.carry_rank(mac, "mac")[0], 0)
        self.assertIsNone(pin.carry_rank(mac, "linux"))
        for skip in ({"yanked": True}, {"size": (30 << 20) + 1}):
            self.assertIsNone(pin.carry_rank(mac | skip, "mac"))
        self.assertLess(
            pin.carry_rank(entry(1), "linux"),
            pin.carry_rank(entry(1, "cp311-abi3-manylinux2014_x86_64"), "linux"),
        )

    def test_carry_uses_target_size_and_keeps_missing_platforms(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            releases = {}
            for v in ("1.9", "1.10", "2.0", "2.1rc1", "3.0"):
                item = entry(v)
                if v == "3.0":
                    item["upload_time"] = "2026-01-01"
                releases[v] = [item]
            for v, size in [("1.10", 100), ("2.0", 1)]:
                data = archive(
                    {"a.so": size, "z.so.1": 42, "b.dylib": 42, "other": 1000}
                )
                item = releases[v][0]
                item.update(
                    size=len(data), digests={"sha256": hashlib.sha256(data).hexdigest()}
                )
                (cache / item["filename"]).write_bytes(data)
            with patch(
                "pin_inputs.urlopen", side_effect=AssertionError("unexpected fetch")
            ):
                mac, linux = pin.select_carry("example", releases, cache)
            self.assertEqual(
                mac, ["example", "mac", "1.10", "2.0", "missing", "missing"]
            )
            self.assertEqual(
                [line.split()[3] for line in linux[4:]], ["b.dylib", "b.dylib"]
            )

    def test_mismatched_cache_and_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            item = entry(1)
            item.update(size=3, digests={"sha256": hashlib.sha256(b"abc").hexdigest()})
            cache = Path(tmp)
            path = cache / item["filename"]
            with (
                patch("pin_inputs.urlopen", return_value=io.BytesIO(b"abd")),
                self.assertRaisesRegex(ValueError, "wheel mismatch"),
            ):
                pin.wheel(item, cache)
            self.assertFalse(path.exists())
            path.write_bytes(b"abcd")
            with self.assertRaisesRegex(ValueError, "wheel mismatch"):
                pin.wheel(item, cache)
            self.assertEqual(path.read_bytes(), b"abcd")

    def test_linux_protocol_differences(self):
        legacy = entry(1, "cp312-cp312-manylinux2014_x86_64")
        self.assertIsNotNone(pin.linux_rank("sequence", legacy))
        self.assertIsNone(pin.linux_rank("external", legacy))
        self.assertIsNone(pin.linux_rank("sequence", entry(1) | {"yanked": True}))
        self.assertEqual(pin.linux_rank("holdout", entry(1)), 0)
        data = archive(
            {"lib.libs/other.so": 120, "pkg/z.so": 9, "pkg/a.so": 9, "pkg/tool": 40}
        )
        with (
            zipfile.ZipFile(io.BytesIO(data)) as a,
            zipfile.ZipFile(io.BytesIO(data)) as b,
        ):
            self.assertEqual(pin.linux_member("holdout", a, b), "pkg/tool")
            self.assertEqual(pin.linux_member("external", a, b), "pkg/z.so")
            self.assertEqual(pin.linux_member("sequence", a, b), "pkg/a.so")
            self.assertEqual(pin.linux_member("large", a, b), "lib.libs/other.so")


if __name__ == "__main__":
    unittest.main()
