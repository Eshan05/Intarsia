"""Search filtered V3 literals for still-readable source code on pinned ELF releases."""

import argparse
import csv
import io
import itertools
import struct
import subprocess
import sys
import tempfile
import zlib
from collections import Counter, defaultdict, deque
from pathlib import Path
from time import perf_counter

from diagnose import blocks, read_var
from elftools.elf.elffile import ELFFile
from holdout import ROOT, extract
from iced_x86 import Decoder
from match_cost import B, compress, cost, encode, length, matches, pack, prune
from orders import verify
from records import export


def prepare(w, cache):
    pairs = (ROOT / "external.txt").read_text().splitlines()
    wheels = (ROOT / "external-wheels.txt").read_text().splitlines()
    with (ROOT / "external.csv").open() as f:
        for pair, a, b, row in zip(
            pairs, wheels[::2], wheels[1::2], csv.DictReader(f), strict=True
        ):
            name, v1, v2 = pair.split()
            if name != row["project"]:
                raise ValueError(name)
            if row["status"] != "verified":
                continue
            root = w / name
            root.mkdir()
            old, new, rec, raw, filtered, patch = [
                root / s
                for s in ("old", "new", "records", "raw", "filtered", "baseline.v3")
            ]
            for line, v, path in ((a, v1, old), (b, v2, new)):
                extract(line, path, cache / f"{name}-{v}.whl" if cache else None)
            export(old, new, rec)
            subprocess.run(
                ["target/release/plan", rec, new, raw, "adaptive"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            with filtered.open("xb") as out:
                prune(raw, matches(rec), new.read_bytes(), out, Counter())
            compress(filtered, patch)
            verify(old, new, patch)
            if patch.stat().st_size != int(row["filtered"]):
                raise ValueError(name)
            print(name, file=sys.stderr, flush=True)


def section(path):
    with path.open("rb") as f:
        elf = ELFFile(f)
        if elf["e_machine"] != "EM_X86_64":
            raise ValueError("expected x86-64")
        code = elf.get_section_by_name(".text")
        return code["sh_offset"], code.data()


def mask(code):
    result = bytearray(code)
    d = Decoder(64, code)
    for ins in d:
        if ins.is_ip_rel_memory_operand:
            c = d.get_constant_offsets(ins)
            start, n = c.displacement_offset, c.displacement_size
        elif ins.is_call_near or ins.is_jmp_short_or_near or ins.is_jcc_short_or_near:
            c = d.get_constant_offsets(ins)
            start, n = c.immediate_offset, c.immediate_size
        else:
            continue
        if n == 4:
            pos = ins.ip + start
            result[pos : pos + n] = bytes(n)
    return result


def queries(steps, m, base, end):
    until = [len(steps)] * ((m + B - 1) // B)
    slots = {}
    ranges = []
    for t, (k, slot, ops) in enumerate(steps):
        pos = k * B
        for off, n in ops:
            left, right = max(pos, base), min(pos + n, end)
            if off is None and right - left >= 16:
                ranges.append((t, left - base, right - left))
            pos += n
        if slot >= 0:
            if slot in slots and slots[slot] < len(until):
                until[slots[slot]] = t
            slots[slot] = k
        elif k < len(until):
            until[k] = t
    return " ".join(
        map(str, [len(until), *until, *itertools.chain.from_iterable(ranges)])
    ), sum(r[2] for r in ranges)


def rewrite(raw, steps, old, new, hits):
    byblock = defaultdict(dict)
    for dest, src, n in hits:
        byblock[dest // B][dest] = (src, n)
    stats = Counter()
    stream = io.BytesIO(raw)
    out = bytearray(stream.read(12))
    prev = 0
    saved = {}
    written = set()
    for t, (k, slot, ops) in enumerate(steps):
        if t % 64 == 0:
            start = stream.tell()
            sizes = [read_var(stream) for _ in range(3)]
            stream.read(sizes[0])
            diff, lit = [io.BytesIO(stream.read(n)) for n in sizes[1:]]
            original = raw[start : stream.tell()]
            buffers = [bytearray() for _ in range(3)]
            added = Counter()
        pos = k * B
        parts = []
        pending = deque(sorted(byblock[k].items()))
        for off, n in ops:
            end = pos + n
            if off is not None:
                parts.append((off, diff.read(n)))
            else:
                if lit.read(n) != new[pos:end]:
                    raise ValueError("literal mismatch")
                while pending and pending[0][0] < end:
                    dest, (src, size) = pending.popleft()
                    if not pos <= dest < dest + size <= end:
                        raise ValueError("overlap")
                    delta = bytes(
                        (x - y) % 256
                        for x, y in zip(
                            new[dest : dest + size], old[src : src + size], strict=True
                        )
                    )
                    if (
                        cost(new[dest : dest + size]) - cost(delta)
                        <= length(src - k * B) + length(size) + 2
                    ):
                        continue
                    if dest > pos:
                        parts.append((None, new[pos:dest]))
                    addr = src
                    if src // B in written:
                        s = next(s for s, v in saved.items() if v == src // B)
                        addr = -2 - s * B - src % B
                    parts.append((addr, delta))
                    added["bytes"] += size
                    added["changed"] += size if any(delta) else 0
                    added["moved"] += size if dest != src else 0
                    pos = dest + size
                if pos < end:
                    parts.append((None, new[pos:end]))
            pos = end
        if pending:
            raise ValueError("unused hits")
        encode(buffers, k - prev, slot, k * B, parts, new, None)
        prev = k
        written.add(k)
        if slot >= 0:
            saved[slot] = k
        if t % 64 == 63 or t + 1 == len(steps):
            candidate = pack(buffers)
            if not added and original != candidate:
                raise ValueError("baseline drift")
            if added and len(zlib.compress(candidate, 1)) < len(
                zlib.compress(original, 1)
            ):
                out += candidate
                stats.update(added)
            else:
                out += original
    return out, stats


def trial(root):
    old, new, filtered = [root / s for s in ("old", "new", "filtered")]
    a, b = old.read_bytes(), new.read_bytes()
    raw = filtered.read_bytes()
    f = io.BytesIO(raw)
    _, cap, count = struct.unpack("<III", f.read(12))
    steps = list(blocks(f, count))
    x, src = section(old)
    y, dst = section(new)
    query, eligible = queries(steps, len(a), y, y + len(dst))
    baseline = (root / "baseline.v3").stat().st_size
    row = {"project": root.name, "baseline": baseline, "eligible": eligible}
    with tempfile.TemporaryDirectory() as tmp:
        w = Path(tmp)
        for mode in ("exact", "masked"):
            start = perf_counter()
            for path, code in ((w / "src", src), (w / "dst", dst)):
                path.write_bytes(mask(code) if mode == "masked" else code)
            result = subprocess.check_output(
                ["target/release/relocate", w / "src", w / "dst", str(x)],
                input=query,
                text=True,
            )
            hits = []
            for line in result.splitlines():
                pos, off, n = map(int, line.split())
                hits.append((pos + y, off, n))
            data, stats = rewrite(raw, steps, a, b, hits)
            row[mode + "_s"] = round(perf_counter() - start, 4)
            for key in ("bytes", "changed", "moved"):
                row[mode + "_" + key] = stats[key]
            path = w / mode
            path.write_bytes(data)
            patch = w / (mode + ".v3")
            row[mode + "_compress_s"] = compress(path, patch)
            report = verify(old, new, patch)
            if int(report.split("scratch ")[1].split(",")[0]) > cap:
                raise ValueError(report)
            row[mode] = patch.stat().st_size
    return row


def prepare_fixtures(destination, cache):
    """Publish the fixtures only after all ten baselines have verified."""
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        fixtures = Path(tmp) / "fixtures"
        fixtures.mkdir()
        prepare(fixtures, cache)
        fixtures.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="local PROJECT-VERSION.whl files")
    parser.add_argument(
        "--prepare",
        type=Path,
        metavar="DIR",
        help="save verified ELF fixtures in a new directory and skip the search",
    )
    args = parser.parse_args()
    if args.prepare:
        try:
            prepare_fixtures(args.prepare, args.cache)
        except FileExistsError as error:
            parser.error(f"--prepare needs a new directory: {error}")
        sys.exit(0)
    with tempfile.TemporaryDirectory() as tmp:
        w = Path(tmp)
        prepare(w, args.cache)
        for i, root in enumerate(sorted(w.iterdir())):
            row = trial(root)
            if i == 0:
                writer = csv.DictWriter(
                    sys.stdout, fieldnames=list(row), lineterminator="\n"
                )
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
