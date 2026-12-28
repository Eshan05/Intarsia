"""Select a write order, then compare complete compressed encodings."""

import argparse
import filecmp
import hashlib
import json
import lzma
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter

from carry import instructions
from chrome_profiles import encode
from directory import PROFILE
from directory import receiver as build_receiver
from orders import verify
from records import export
from sequence import propose


def compress(raw, patch):
    with raw.open("rb") as src, lzma.open(patch, "xb", format=lzma.FORMAT_ALONE) as out:
        shutil.copyfileobj(src, out)


def check_patch(binary, old, new, patch):
    with tempfile.TemporaryDirectory() as tmp:
        installed = Path(tmp) / "0"
        shutil.copyfile(old, installed)
        n = new.stat().st_size
        size = patch.stat().st_size
        result = subprocess.check_output(
            [binary, patch.resolve()],
            cwd=tmp,
            text=True,
            input=f"{n // 100} 0 1 {size} 0 1 0 {n}",
            env=dict(os.environ, TMPDIR=tmp),
        )
        growth, scratch, _ = map(int, result.split())
        if (
            growth != max(0, n - old.stat().st_size)
            or growth + scratch > n // 100
            or not filecmp.cmp(installed, new, shallow=False)
        ):
            raise ValueError("reconstruction or budget mismatch")
        return {"verified": n, "scratch": scratch, "growth": growth}


def choose(sizes):
    # Stable order keeps the legacy patch on ties, then the untagged gated plan.
    return min(sizes, key=sizes.get)


def score(path):
    """Count a fast LZMA stream without keeping a second compressed copy."""
    lc, pb, mib, nice = map(int, PROFILE.split("-"))
    compressor = lzma.LZMACompressor(
        format=lzma.FORMAT_ALONE,
        filters=[
            {
                "id": lzma.FILTER_LZMA1,
                "preset": 6,
                "lc": lc,
                "pb": pb,
                "dict_size": mib << 20,
                "nice_len": nice,
                "mode": lzma.MODE_FAST,
                "mf": lzma.MF_HC4,
                "depth": 16,
            }
        ],
    )
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1 << 20):
            size += len(compressor.compress(chunk))
    return size + len(compressor.flush())


def admit(first, second):
    return second <= first


def generate(
    old,
    new,
    records,
    work,
    patch,
    binary=None,
    *,
    legacy=False,
    second: bool | None = None,
):
    """Score by default. Explicit True and False force two orders and one order."""
    if legacy:
        second = False
    screened = second is None
    if not legacy and binary is None:
        binary = build_receiver(work)
    raw = work / "selected"
    alternate = work / "alternate"
    command = ["target/release/plan", records, new, raw, "adaptive"]
    if second is not False:
        command.append(alternate)
    orders = subprocess.check_output(command, text=True).splitlines()
    screen = {"reason": "single", "first_score": ""}
    candidates = {"legacy": work / "legacy.v3"}
    compress(raw, candidates["legacy"])
    if not legacy:
        target = new.read_bytes()
        for index, source in enumerate((raw, alternate)[: len(orders)]):
            # Release the gated plan and carry instructions before the next order.
            with tempfile.TemporaryDirectory(dir=work) as tmp:
                gated = Path(tmp) / "gated"
                gated.write_bytes(propose(source.read_bytes(), target)[2])
                if index == 0:
                    candidates["baseline"] = work / "baseline.v3"
                    encode(gated, candidates["baseline"], PROFILE, raw=True)
                stream = instructions(new, gated, Path(tmp), "chain")
                if screened and len(orders) == 2:
                    if index == 0:
                        screen["first_score"] = score(stream)
                    else:
                        other = score(stream)
                        keep = admit(screen["first_score"], other)
                        screen.update(
                            second=orders[1],
                            second_score=other,
                            reason="keep" if keep else "skip",
                        )
                        if not keep:
                            orders = orders[:1]
                            break
                key = "second_chain" if index else "chain"
                compressed = Path(tmp) / "chain.lzma"
                encode(stream, compressed, PROFILE, raw=True)
                candidates[key] = compressed.rename(work / f"{key}.lzma")
        del target
    sizes = {name: path.stat().st_size for name, path in candidates.items()}
    selected = choose(sizes)
    winner = candidates[selected]
    if legacy:
        result = {"verification": verify(old, new, winner)}
    else:
        result = check_patch(binary, old, new, winner)
    with winner.open("rb") as src, patch.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    if second is not False:
        result["orders"] = orders
    if screened:
        result["screen"] = screen
    order = orders[1] if selected == "second_chain" else orders[0]
    return dict(order=order, sizes=sizes, selected=selected, **result)


def run(old, new, records, work):
    plans = {}
    sizes = {}
    row = {}
    for mode in ("weighted", "adaptive", "w1", "w16", "forward", "reverse"):
        raw = work / mode
        start = perf_counter()
        name = subprocess.check_output(
            ["target/release/plan", records, new, raw, mode], text=True
        ).strip()
        row[mode + "_ms"] = round((perf_counter() - start) * 1000)
        with raw.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").digest()
        plans[mode] = digest
        if name:
            row["selected"] = name
        if digest not in sizes:
            patch = raw.with_suffix(".v3")
            compress(raw, patch)
            verify(old, new, patch)
            sizes[digest] = patch.stat().st_size
        row[mode] = sizes[digest]
    if plans["adaptive"] != plans[row["selected"]] or plans["weighted"] not in (
        plans["w1"],
        plans["w16"],
    ):
        raise ValueError("selection differs from standalone candidate")
    row["best"] = min(sizes.values())
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="By default a fast LZMA trial decides whether to fully encode a second write order."
    )
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--records", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--patch", type=Path, help="emit the smallest candidate after verification"
    )
    action.add_argument("--verify", type=Path, help="verify a tagged or legacy patch")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--legacy", action="store_true", help="use the original selector and receiver"
    )
    mode.add_argument(
        "--fast",
        dest="second",
        action="store_false",
        help="only encode the first-ranked write order",
    )
    mode.add_argument(
        "--full",
        dest="second",
        action="store_true",
        help="always try the second distinct order when available",
    )
    parser.set_defaults(second=None)
    args = parser.parse_args()
    if args.legacy and not args.patch:
        parser.error("--legacy requires --patch")
    if args.second is not None and not args.patch:
        parser.error(("--full" if args.second else "--fast") + " requires --patch")
    if args.patch and args.patch.exists():
        parser.error("output already exists")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        if args.verify:
            print(
                json.dumps(
                    check_patch(build_receiver(work), args.old, args.new, args.verify)
                )
            )
            raise SystemExit
        records = args.records or work / "matches"
        if not args.records:
            export(args.old, args.new, records)
        if args.patch:
            print(
                json.dumps(
                    generate(
                        args.old,
                        args.new,
                        records,
                        work,
                        args.patch,
                        legacy=args.legacy,
                        second=args.second,
                    )
                )
            )
        else:
            print(json.dumps(run(args.old, args.new, records, work)))
