"""Measure the other changed regular files in Chrome's versioned framework."""

import argparse
import filecmp
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from chrome import FILES, check_inputs
from chrome_updater import NEW, OLD
from deploy import generate
from orders import verify


def index(root):
    return {
        f.relative_to(root)
        for f in root.rglob("*")
        if f.is_file() and not f.is_symlink()
    }


def pack(root, work):
    a, b = root / OLD, root / NEW
    paths = index(a)
    if not paths or paths != index(b):
        raise ValueError("expected matching nonempty regular file sets")
    changed = sorted(f for f in paths if not filecmp.cmp(a / f, b / f, shallow=False))
    for name, file in FILES.items():
        if Path(file) not in changed:
            raise ValueError(file)
        check_inputs(work.parent / name, name)
        for folder, side in ((a, "old"), (b, "new")):
            if not filecmp.cmp(folder / file, work.parent / name / side, shallow=False):
                raise ValueError("component drift")
    manifest = []
    with (work / "old").open("xb") as old, (work / "new").open("xb") as new:
        for path in changed:
            if str(path) in FILES.values():
                continue
            before, after = (a / path).read_bytes(), (b / path).read_bytes()
            old.write(before)
            new.write(after)
            manifest.append(
                [
                    str(path),
                    len(before),
                    len(after),
                    hashlib.sha256(before).hexdigest(),
                    hashlib.sha256(after).hexdigest(),
                ]
            )
    data = json.dumps(manifest, separators=(",", ":")).encode()
    (work / "manifest.json").write_bytes(data)
    print(
        "regular",
        len(paths),
        "changed",
        len(changed),
        "remaining",
        len(manifest),
        "manifest bytes",
        len(data),
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("versions", type=Path)
    p.add_argument("prepared", type=Path)
    args = p.parse_args()
    pth = args.prepared
    subprocess.run(["cargo", "build", "--locked", "--release", "--bins"], check=True)
    if not pth.exists():
        pth.mkdir()
        for name, rel in FILES.items():
            folder = pth / name
            folder.mkdir()
            for label, version in (("old", OLD), ("new", NEW)):
                shutil.copyfile(args.versions / version / rel, folder / label)
            check_inputs(folder, name)
            generate(folder, "sequence", (0, 0))
            verify(folder / "old", folder / "new", folder / "sequence")
    work = args.prepared / "remainder"
    work.mkdir()
    pack(args.versions, work)
    print(
        generate(work, "sequence", (0, 0)),
        (work / "sequence").stat().st_size,
        verify(work / "old", work / "new", work / "sequence"),
    )
