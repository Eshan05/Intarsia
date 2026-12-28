"""Audit historical wheel selection against PyPI without changing the frozen inputs."""

import argparse
import csv
import hashlib
import json
import re
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
# Keep this list independent of the manifest being reproduced.
CARRY_PROJECTS = [
    "jiter",
    "rpds-py",
    "safetensors",
    "coverage",
    "charset-normalizer",
    "cbor2",
    "bitarray",
    "pyroaring",
    "pyahocorasick",
    "rtree",
    "pyclipper",
    "scikit-image",
    "pywavelets",
    "pycrdt",
    "ormsgpack",
    "granian",
]
PLATFORMS = {"mac": r"macosx_.+_(arm64|universal2)", "linux": r"manylinux.*x86_64"}


def carry_rank(entry, platform):
    """Match the carry protocol, which predates second_order_inputs.py."""
    name = entry["filename"]
    if entry["yanked"] or entry["size"] > 30 << 20 or not name.endswith(".whl"):
        return None
    _, tag, abi, arch = name[:-4].rsplit("-", 3)
    if not re.fullmatch(PLATFORMS[platform], arch):
        return None
    if tag == "cp312" and abi in ("cp312", "abi3", "none"):
        return 0, name
    if re.fullmatch(r"cp3[0-9]+", tag) and int(tag[2:]) < 312 and abi == "abi3":
        return 312 - int(tag[2:]), name
    if tag == "py3" and abi == "none":
        return 500, name
    return None


def wheel(entry, cache, key=None):
    """Check the exact length and digest before opening the ZIP as data."""
    name = entry["filename"]
    url = entry["url"]
    key = key or name
    if Path(key).name != key or not url.startswith("https://files.pythonhosted.org/"):
        raise ValueError(f"unexpected wheel source for {name}")
    path = cache / key
    if path.exists():
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if path.stat().st_size != entry["size"] or digest != entry["digests"]["sha256"]:
            raise ValueError(f"wheel mismatch for {name}")
    else:
        with urlopen(url, timeout=180) as response:
            data = response.read(entry["size"] + 1)
        if (
            len(data) != entry["size"]
            or hashlib.sha256(data).hexdigest() != entry["digests"]["sha256"]
        ):
            raise ValueError(f"wheel mismatch for {name}")
        with path.open("xb") as output:
            output.write(data)
    return path


def members(entry, cache):
    with zipfile.ZipFile(wheel(entry, cache)) as archive:
        return {
            item.filename: item.file_size
            for item in archive.infolist()
            if re.search(r"\.(so(\.\d+)*|dylib)$", item.filename)
        }


def endpoints(versions, releases, platform, cache):
    pair = []
    for version in versions:
        candidates = [
            (key, entry)
            for entry in releases[version]
            if (key := carry_rank(entry, platform)) is not None
        ]
        if not candidates:
            return ["missing", "missing"]
        _, entry = min(candidates, key=lambda item: item[0])
        pair.append((entry, members(entry, cache)))
    before, after = (files for _, files in pair)
    common = before.keys() & after.keys()
    if not common:
        return ["missing", "missing"]
    member = min(common, key=lambda path: (-after[path], path))
    return [
        f"{entry['url']} {entry['digests']['sha256']} {entry['size']} {member} {files[member]}"
        for entry, files in pair
    ]


def select_carry(name, releases, cache):
    # The historical cutoff applied to releases. A wheel could be uploaded later.
    versions = sorted(
        (
            v
            for v, entries in releases.items()
            if re.fullmatch(r"\d+(\.\d+)+", v)
            and any(f["upload_time"] < "2026-01-01" for f in entries)
        ),
        key=lambda version: tuple(map(int, version.split("."))),
    )[-2:]
    if len(versions) != 2:
        raise ValueError(f"fewer than two qualifying releases for {name}")
    return [
        [name, platform, *versions, *endpoints(versions, releases, platform, cache)]
        for platform in PLATFORMS
    ]


def carry(name, cache):
    with urlopen(f"https://pypi.org/pypi/{name}/json", timeout=60) as response:
        releases = json.load(response)["releases"]
    return select_carry(name, releases, cache)


@cache
def linux_tags(study):
    from packaging.tags import compatible_tags, cpython_tags

    platforms = []
    aliases = {17: "2014", 12: "2010", 5: "1"}
    for minor in range(39 if study == "sequence" else 40, 4, -1):
        platforms.append(f"manylinux_2_{minor}_x86_64")
        if study == "sequence" and minor in aliases:
            platforms.append(f"manylinux{aliases[minor]}_x86_64")
    tags = [
        *cpython_tags((3, 12), ["cp312"], platforms),
        *compatible_tags((3, 12), "cp312", platforms),
    ]
    return {tag: i for i, tag in enumerate(tags) if "manylinux" in tag.platform}


def linux_rank(study, entry):
    name = entry["filename"]
    if not name.endswith(".whl") or "manylinux" not in name or "x86_64" not in name:
        return None
    # The first two surveys kept PyPI's order within a preference class.
    if study == "large":
        if any(tag in name for tag in ("cp312-", "py3-", "cp39-abi3")):
            return 0
        return None
    if study == "holdout":
        if "-cp312-cp312-" in name:
            return 0
        if re.search(r"-cp3(?:[6-9]|1[012])-abi3-", name):
            return 1
        return 2 if "-py3-none-" in name else None
    if study == "sequence" and entry["yanked"]:
        return None
    from packaging.utils import parse_wheel_filename

    ranks = linux_tags(study)
    return min(
        ((ranks[t], name) for t in parse_wheel_filename(name)[3] if t in ranks),
        default=None,
    )


def elf(archive, name):
    with archive.open(name) as f:
        return f.read(4) == b"\x7fELF"


def linux_member(study, a, b):
    if study == "large":
        members = [
            max(z.infolist(), key=lambda i: i.file_size).filename for z in (a, b)
        ]
        if members[0] != members[1]:
            raise ValueError("largest member changed paths")
        member = members[0]
    else:
        other = set(b.namelist())
        common = [s for s in a.namelist() if s in other and ".libs/" not in s]
        if study == "holdout":
            return next(
                (
                    s
                    for s in sorted(common, key=lambda s: (-a.getinfo(s).file_size, s))
                    if "/" in s and ".dist-info/" not in s and elf(a, s) and elf(b, s)
                ),
                None,
            )
        candidates = [s for s in common if s.endswith(".so")]
        if not candidates:
            return None
        if study == "sequence":
            candidates.sort()
        member = max(candidates, key=lambda s: a.getinfo(s).file_size)
    if not elf(a, member) or not elf(b, member):
        raise ValueError(f"expected ELF at both endpoints for {member}")
    return member


def linux(study, line, cache):
    name, first, last = line.split()
    missing = [["missing"], ["missing"]]
    entries = []
    for version in (first, last):
        try:
            with urlopen(
                f"https://pypi.org/pypi/{name}/{version}/json", timeout=60
            ) as response:
                release = json.load(response)
        except HTTPError as error:
            if error.code == 404:
                return missing
            raise
        options = [
            (key, entry)
            for entry in release["urls"]
            if (key := linux_rank(study, entry)) is not None
        ]
        if not options:
            return missing
        entries.append(min(options, key=lambda item: item[0])[1])
    keys = [f"{name}-{version}" for version in (first, last)]
    paths = [wheel(entry, cache, key + ".whl") for entry, key in zip(entries, keys)]
    with zipfile.ZipFile(paths[0]) as a, zipfile.ZipFile(paths[1]) as b:
        member = linux_member(study, a, b)
        if member is None:
            return missing
        rows = []
        for key, entry, archive in zip(keys, entries, (a, b)):
            prefix = key + " " if study == "large" else ""
            size = archive.getinfo(member).file_size
            rows.append(
                [
                    f"{prefix}{entry['url']} {entry['digests']['sha256']} {entry['size']} {member} {size}"
                ]
            )
        return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "study", choices=["carry", "holdout", "large", "external", "sequence"]
    )
    parser.add_argument("cache", type=Path, help="wheel directory for this study")
    args = parser.parse_args()
    args.cache.mkdir(exist_ok=True, parents=True)
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    if args.study == "carry":
        cases = CARRY_PROJECTS
    else:
        stem = "sequence-holdout" if args.study == "sequence" else args.study
        cases = (ROOT / f"{stem}.txt").read_text().splitlines()

    def pin(case):
        if args.study == "carry":
            return carry(case, args.cache)
        return linux(args.study, case, args.cache)

    with ThreadPoolExecutor(3) as pool:
        for rows in pool.map(pin, cases):
            writer.writerows(rows)
