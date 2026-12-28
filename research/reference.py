"""Frozen V3 comparison planner. Uses detools 0.53.1 internal matching API."""

import argparse
import heapq
import lzma
import mmap
import struct
import zlib
from collections import defaultdict
from pathlib import Path

from detools.create import create_chunks, unpack_size_bytes

B = 4096


def v(x):
    if not -(1 << 31) <= x < (1 << 31):
        raise ValueError("V3 offset overflow")
    n = x * 2 if x >= 0 else -1 - 2 * x
    out = bytearray()
    while n >= 128:
        out.append(128 + n % 128)
        n >>= 7
    out.append(n)
    return out


def weighted(groups, width):
    N = (len(groups) + width - 1) // width
    adj = [defaultdict(int) for _ in range(N)]
    deg = [0] * N
    direction = [0] * N
    for k, parts in groups.items():
        x = k // width
        for src, data in parts:
            if src is None or src < 0 or src // B not in groups:
                continue
            j = src // B
            y = j // width
            if x == y:
                if j != k:
                    direction[x] += len(data) * (1 if j > k else -1)
            else:
                adj[x][y] += len(data)
                deg[y] += len(data)
    # Schedule the least costly overwrite, preferring nearby blocks on ties.
    q = [(d, i) for i, d in enumerate(deg)]
    heapq.heapify(q)
    while q:
        d, i = heapq.heappop(q)
        if d != deg[i]:
            continue
        deg[i] = -1
        for j, w in adj[i].items():
            if deg[j] >= 0:
                deg[j] -= w
                heapq.heappush(q, (deg[j], j))
        span = range(i * width, min(len(groups), (i + 1) * width))
        yield from (span if direction[i] >= 0 else reversed(span))


def evaluate(new, cap, steps):
    overwritten = set()
    last = {}
    pos = {}
    gain = {}
    for i, (k, parts) in enumerate(steps):
        pos[k] = i
        d = k * B
        for off, data in parts:
            if off >= 0 and off // B in overwritten:
                j = off // B
                last[j] = i
                gain[j] = (
                    gain.get(j, 0)
                    + len(zlib.compress(new[d : d + len(data)], 1))
                    - len(zlib.compress(data, 1))
                )
            d += len(data)
        overwritten.add(k)
    chosen = set()
    active = set()
    score = []
    expiry = []
    for i, (k, _) in enumerate(steps):
        while expiry and expiry[0][0] <= i:
            active.discard(heapq.heappop(expiry)[1])
        if gain.get(k, 0) <= 0:
            continue
        chosen.add(k)
        active.add(k)
        heapq.heappush(expiry, (last[k], k))
        heapq.heappush(score, (gain[k] / (last[k] - i), k))
        while len(active) > cap:
            j = heapq.heappop(score)[1]
            if j in active:
                active.remove(j)
                chosen.remove(j)
    yield from emit(new, cap, steps, chosen, last)


def emit(new, cap, steps, chosen, last):
    """Encode a fixed schedule and preservation decision."""
    yield struct.pack("<III", len(new), cap * B, len(steps))
    prev = 0
    slots = {}
    free = list(range(cap))
    overwritten = set()
    for i, (k, parts) in enumerate(steps):
        if i % 64 == 0:
            ctrl = bytearray()
            dif = bytearray()
            lit = bytearray()
        d = k * B
        end = set()
        buf = bytearray()
        source = d
        for off, data in parts:
            if off >= 0 and off // B in overwritten:
                j = off // B
                if j in slots:
                    off = -2 - slots[j] * B - off % B
                    if last[j] == i:
                        end.add(j)
                else:
                    off = -1
                    data = new[d : d + len(data)]
            if off == -1:
                buf += v(-len(data))
                lit += data
            else:
                buf += v(len(data)) + v(off - source)
                source = off + len(data)
                dif += data
            d += len(data)
        for j in end:
            free.append(slots.pop(j))
        if k in chosen:
            slots[k] = free.pop()
        ctrl += v(k - prev) + v(slots.get(k, -1)) + v(len(parts)) + buf
        prev = k
        overwritten.add(k)
        if i % 64 == 63 or i == len(steps) - 1:
            yield v(len(ctrl)) + v(len(dif)) + v(len(lit)) + ctrl + dif + lit


def matches(old, target):
    n = target.stat().st_size
    with old.open("rb") as a, target.open("rb") as b:
        chunks = create_chunks(a, b, "sais", True)

    def plan():
        old = out = 0
        assert len(chunks) % 5 == 0
        for i in range(0, len(chunks), 5):
            dx, d, dy, e, dz = chunks[i : i + 5]
            assert len(d) == unpack_size_bytes(dx) and len(e) == unpack_size_bytes(dy)
            d, e = memoryview(d), memoryview(e)
            while d:
                length = min(len(d), B - old % B, B - out % B)
                yield out, old, d[:length]
                d = d[length:]
                old += length
                out += length
            while e:
                length = min(len(e), B - out % B)
                yield out, None, e[:length]
                e = e[length:]
                out += length
            old += unpack_size_bytes(dz)
        assert out == n

    yield from plan()


def encode(groups, size, new, cap, out):
    def schedule(width):
        return [
            (
                k,
                [
                    (src if src is not None and 0 <= src < size else -1, data)
                    for src, data in groups[k]
                ],
            )
            for k in weighted(groups, width)
        ]

    def score(width):
        proxy = zlib.compressobj(1)
        return sum(
            len(proxy.compress(block)) for block in evaluate(new, cap, schedule(width))
        ) + len(proxy.flush())

    winner = min((1, 16), key=score)
    for block in evaluate(new, cap, schedule(winner)):
        out.write(block)


def generate(old, target, patch):
    size = old.stat().st_size
    n = target.stat().st_size
    if not min(size, n) or max(size, n) >= 2**31:
        raise ValueError("reference planner needs nonempty inputs below 2 GiB")
    cap = (n // 100 - max(0, n - size)) // B
    if cap < 0:
        raise ValueError("file growth exceeds budget")
    groups = {}
    for dest, src, data in matches(old, target):
        groups.setdefault(dest // B, []).append((src, data))

    with (
        target.open("rb") as f,
        mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as new,
        lzma.open(patch, "xb", format=lzma.FORMAT_ALONE) as out,
    ):
        encode(groups, size, new, cap, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("old", "target", "patch"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    generate(args.old, args.target, args.patch)
