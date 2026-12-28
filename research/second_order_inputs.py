"""Pin the independent wheel pairs. Inspect ZIP directories without running packages."""

import argparse
import csv
import hashlib
import json
import re
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).parent
MIB = 1 << 20


def projects():
    protocol = (ROOT / "second-order-protocol.md").read_text()
    return protocol.split("```text\n")[1].split("```")[0].split()


def rank(filename, platform):
    if not filename.endswith(".whl"):
        return None
    _, python, abi, tags = filename[:-4].rsplit("-", 3)
    suffix = (
        r"macosx_[0-9_]+_(arm64|universal2)"
        if platform == "mac"
        else r"manylinux[0-9_]+_x86_64"
    )
    if not any(re.fullmatch(suffix, tag) for tag in tags.split(".")):
        return None
    if python == "cp312" and abi in ("cp312", "abi3", "none"):
        return 0, filename
    if abi == "abi3" and re.fullmatch(r"cp3([2-9]|1[01])", python):
        return 12 - int(python[3:]), filename
    if "py3" in python.split(".") and abi == "none":
        return 20, filename
    return None


def download(entry, cache):
    path = cache / entry["filename"]
    if not path.exists():
        with urlopen(entry["url"], timeout=90) as response:
            data = response.read(entry["size"] + 1)
    else:
        data = path.read_bytes()
    if (
        len(data) != entry["size"]
        or hashlib.sha256(data).hexdigest() != entry["digests"]["sha256"]
    ):
        raise ValueError(f"wheel mismatch {path.name}")
    if not path.exists():
        path.write_bytes(data)
    with zipfile.ZipFile(path) as wheel:
        return {
            item.filename: item.file_size
            for item in wheel.infolist()
            if re.search(r"\.so(?:\.\d+)*$|\.dylib$", item.filename)
            and 0 < item.file_size <= 32 * MIB
        }


def pairs(name, cache):
    with urlopen(f"https://pypi.org/pypi/{name}/json", timeout=60) as response:
        releases = json.load(response)["releases"]
    versions = {
        v: [f for f in files if not f["yanked"] and f["upload_time"] < "2026-01-01"]
        for v, files in releases.items()
        if re.fullmatch(r"\d+(?:\.\d+)*", v)
    }
    recent = sorted(
        (v for v in versions if versions[v]),
        key=lambda v: tuple(map(int, v.split("."))),
    )[-2:]
    if len(recent) != 2:
        raise ValueError(f"fewer than two releases for {name}")
    results = []
    for platform in ("mac", "linux"):
        endpoints = []
        for version in recent:
            options = [
                f
                for f in versions[version]
                if f["size"] <= 16 * MIB and rank(f["filename"], platform)
            ]
            if not options:
                break
            endpoints.append(min(options, key=lambda f: rank(f["filename"], platform)))
        fields = ["missing", "missing"]
        if len(endpoints) == 2:
            old, new = (download(f, cache) for f in endpoints)
            if shared := old.keys() & new.keys():
                member = min(shared, key=lambda m: (-new[m], m))
                fields = [
                    f"{f['url']} {f['digests']['sha256']} {f['size']} {member} {members[member]}"
                    for f, members in zip(endpoints, (old, new))
                ]
        results.append([name, platform, *recent, *fields])
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    args.cache.mkdir(exist_ok=True, parents=True)
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    with ThreadPoolExecutor(3) as pool:
        for rows in pool.map(lambda name: pairs(name, args.cache), projects()):
            writer.writerows(rows)
            sys.stdout.flush()
