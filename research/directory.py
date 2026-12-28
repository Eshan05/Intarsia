"""Directory trial for trusted local fixtures. Only verify inside a disposable tree."""

import argparse
import contextlib
import csv
import hashlib
import json
import lzma
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import budget
from chrome import FILES, check_inputs
from chrome_profiles import encode
from chrome_updater import NEW, OLD
from records import export

B = 4096
PROFILE = "3-0-12-273"


def inventory(root):
    entries = {}
    for p in [root, *sorted(root.rglob("*"))]:
        s = p.lstat()
        mode = stat.S_IMODE(s.st_mode)
        if stat.S_ISREG(s.st_mode) and s.st_nlink == 1:
            with p.open("rb") as f:
                item = [
                    "f",
                    mode,
                    s.st_size,
                    hashlib.file_digest(f, "sha256").hexdigest(),
                ]
        elif stat.S_ISDIR(s.st_mode):
            item = ["d", mode]
        elif stat.S_ISLNK(s.st_mode):
            item = ["l", os.readlink(p)]
        else:
            raise ValueError(f"unsupported entry {p}")
        entries[str(p.relative_to(root))] = item
    return entries


def files(tree):
    return {p: v for p, v in tree.items() if v[0] == "f"}


def layout(before, after):
    a, b = files(before), files(after)
    changed = [p for p in b if p not in a or a[p][2:] != b[p][2:]]
    removed = {}
    for p in a.keys() - b.keys():
        removed.setdefault(a[p][3], []).append(p)
    moves, rows = {}, []
    for p in sorted(changed):
        if p not in a and removed.get(b[p][3]):
            moves[p] = min(removed[b[p][3]])
            removed[b[p][3]].remove(moves[p])
        else:
            rows.append([p, a[p][2] if p in a else 0, b[p][2]])
    limits = [sum(b[p][2] for p in names) // 100 for names in (changed, b)]
    return moves, rows, limits


def span(m, n):
    return ((max(m, n) + B - 1) // B) * B


def project(root, rows, side, path):
    # Generator-only matcher inputs. The receiver maps addresses directly to files.
    with path.open("xb") as f:
        for p, m, n in rows:
            end = f.tell() + span(m, n)
            if (m, n)[side]:
                with (root / p).open("rb") as src:
                    shutil.copyfileobj(src, f)
            f.seek(end)
        f.truncate()


def plan(old, new, prepared, work):
    before, after = inventory(old), inventory(new)
    moves, rows, limits = layout(before, after)
    growth = sum(max(n - m, 0) for _, m, n in rows)
    fixed, shared = [], []
    cached = {p: name for name, p in FILES.items()} if prepared else {}
    for row in rows:
        p = row[0]
        if p in cached:
            name = cached[p]
            check_inputs(prepared / name, name)
            for tree, side in ((before, "old"), (after, "new")):
                with (prepared / name / side).open("rb") as f:
                    if hashlib.file_digest(f, "sha256").hexdigest() != tree[p][3]:
                        raise ValueError("component drift")
            fixed.append(([row], prepared / "profiles" / f"{name}-{PROFILE}"))
        elif span(*row[1:]):
            shared.append(row)
    if len(fixed) != len(cached):
        raise ValueError("missing Chrome components")
    print("limits", limits, "growth", growth, "shared", len(shared), flush=True)
    if shared and growth <= max(limits):
        for i, root in enumerate((old, new)):
            project(root, shared, i, work / ("old", "new")[i])
        export(work / "old", work / "new", work / "records")
    finish(work, after, moves, fixed, shared, limits, growth)


def finish(work, after, moves, fixed, shared, limits, growth):
    # Plan serially to bound memory. Overlap the two independent LZMA encodes.
    target = (work / "new").read_bytes() if shared and growth <= max(limits) else None
    jobs = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for label, limit in zip(("changed", "whole"), limits):
            if growth > limit:
                print(label, "infeasible", flush=True)
                continue
            groups = fixed.copy()
            if shared:
                candidate, cap, _ = budget.instructions(
                    work / "build/target/release",
                    work / "records",
                    work / "new",
                    target,
                    min(limit - growth, len(target)),
                    0,
                    label,
                )
                raw = work / (label + ".instructions")
                raw.write_bytes(candidate)
                del candidate
                out = work / (label + ".lzma")
                print(label, "capacity", cap, "encoding", flush=True)
                job = pool.submit(encode, raw, out, PROFILE, raw=True)
                groups.append((shared, out))
            else:
                job = None
            jobs.append((label, groups, job))
        for label, groups, job in jobs:
            if job:
                job.result()
            write_patch(
                work / label,
                after,
                moves,
                [(rs, path, rs == shared) for rs, path in groups],
            )


def header(after, moves, streams):
    meta = [
        after,
        moves,
        [[rs, path.stat().st_size, padded] for rs, path, padded in streams],
    ]
    manifest = lzma.compress(json.dumps(meta, separators=(",", ":")).encode())
    return struct.pack("<4sI", b"ID01", len(manifest)) + manifest


def write_patch(dest, after, moves, streams):
    with dest.open("xb") as f:
        f.write(header(after, moves, streams))
        for _, path, _ in streams:
            with path.open("rb") as src:
                shutil.copyfileobj(src, f)


def receiver(work=None):
    # A patch can be replayed without the generator's work tree or budget build.
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        return _build_receiver(Path(tmp))


def _build_receiver(base):
    (base / "src/bin").mkdir(parents=True)
    for name in ("Cargo.toml", "Cargo.lock", "src/main.rs"):
        shutil.copyfile(name, base / name)
    core = Path("src/main.rs").read_text().split("fn main()", 1)[0]
    (base / "src/bin/directory.rs").write_text(core + '\ninclude!("../extents.rs");\n')
    shutil.copyfile("research/extents.rs", base / "src/extents.rs")
    shutil.copyfile("src/carry_codec.rs", base / "src/carry_codec.rs")
    for patch in ("directory.patch", "carry.patch"):
        subprocess.run(
            ["patch", "-s", "-p1"],
            cwd=base,
            check=True,
            input=(Path("research") / patch).read_bytes(),
        )
    cache = Path("target/budget-build").resolve()
    subprocess.run(
        ["cargo", "build", "--locked", "--release", "--bin", "directory"],
        cwd=base,
        check=True,
        env=dict(os.environ, CARGO_TARGET_DIR=str(cache)),
    )
    return cache / "release/directory"


def verify(binary, old, new, patch, limit):
    with patch.open("rb") as f:
        magic, size = struct.unpack("<4sI", f.read(8))
        if magic != b"ID01":
            raise ValueError("wrong format")
        after, moves, groups = json.loads(lzma.decompress(f.read(size)))
    before = inventory(old)
    expected_moves, rows, _ = layout(before, after)
    if moves != expected_moves or sorted(r for rs, _, _ in groups for r in rs) != [
        r for r in rows if span(*r[1:])
    ]:
        raise ValueError("wrong source layout")
    for p in after:
        if str(Path(p)) != p or Path(p).is_absolute() or ".." in Path(p).parts:
            raise ValueError("unsafe name")
        if p != "." and after[str(Path(p).parent)][0] != "d":
            raise ValueError("invalid parent")
    with tempfile.TemporaryDirectory(dir=patch.parent) as tmp:
        stage = Path(tmp)
        tree = stage / "tree"
        # Provision once. Each installed regular file has one inode in the trial.
        installed = stage / "installed"
        shutil.copytree(old, installed, symlinks=True)
        ids = {p: i for i, p in enumerate(files(before))}
        for p, i in ids.items():
            file = installed / p
            file.rename(stage / str(i))
            (stage / str(i)).chmod(0o600)
        for p in files(after):
            if p not in ids:
                if p in moves:
                    ids[p] = ids[moves[p]]
                else:
                    ids[p] = len(ids)
                    (stage / str(ids[p])).touch()
        desc = [limit, size + 8, len(groups)]
        for rs, length, padded in groups:
            desc.extend([length, int(padded), len(rs)])
            for p, _, n in rs:
                desc.extend([ids[p], n])
        result = subprocess.check_output(
            [binary, patch.resolve()],
            cwd=stage,
            text=True,
            input=" ".join(map(str, desc)),
            env=dict(os.environ, TMPDIR=tmp),
        )
        growth, peak, cross = map(int, result.split())
        if growth != sum(max(n - m, 0) for _, m, n in rows) or growth + peak > limit:
            raise ValueError("storage accounting mismatch")
        for p, item in after.items():
            path = tree / p
            if item[0] == "d":
                path.mkdir()
            elif item[0] == "l":
                path.symlink_to(item[1])
            else:
                (stage / str(ids[p])).rename(path)
                path.chmod(item[1])
        for p in reversed(after):
            if after[p][0] == "d":
                (tree / p).chmod(after[p][1])
        if inventory(tree) != after or inventory(new) != after:
            raise ValueError("tree mismatch")
        for p in files(after):
            with (tree / p).open("rb") as actual, (new / p).open("rb") as want:
                while chunk := want.read(1 << 20):
                    if actual.read(len(chunk)) != chunk:
                        raise ValueError(f"byte mismatch {p}")
                if actual.read(1):
                    raise ValueError(f"unexpected trailer {p}")
    return [
        limit,
        growth,
        peak,
        growth + peak,
        size + 8,
        patch.stat().st_size,
        cross,
        len(files(after)),
    ]


def measure(old, new, work):
    binary = receiver()
    _, rows, limits = layout(inventory(old), inventory(new))
    growth = sum(max(n - m, 0) for _, m, n in rows)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "basis",
            "limit",
            "growth",
            "scratch",
            "charged",
            "header",
            "transfer",
            "cross_file_source_bytes",
            "verified_files",
        ]
    )
    for label, limit in zip(("changed", "whole"), limits):
        patch = work / label
        if growth <= limit:
            writer.writerow([label, *verify(binary, old, new, patch, limit)])
        else:
            writer.writerow([label, limit, growth, "", "", "", "infeasible", "", ""])

    if growth <= limits[0] and limits[0] < limits[1]:
        writer.writerow(
            [
                "whole_reuse_changed",
                *verify(binary, old, new, work / "changed", limits[1]),
            ]
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("versions", type=Path)
    p.add_argument(
        "prepared",
        type=Path,
        nargs="?",
        help="Omit to replan all changed files jointly",
    )
    p.add_argument("work", type=Path)
    p.add_argument("--verify-only", action="store_true")
    args = p.parse_args()
    old, new = args.versions / OLD, args.versions / NEW
    if not args.verify_only:
        args.work.mkdir()
        subprocess.run(
            ["cargo", "build", "--release", "--locked", "--bin", "sequence"], check=True
        )
        with contextlib.redirect_stdout(sys.stderr):
            budget.build(args.work / "build")
            plan(old, new, args.prepared, args.work)
    measure(old, new, args.work)
