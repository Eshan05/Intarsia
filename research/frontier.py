"""Bound scratch slots for retaining every original match on pinned releases."""

import argparse
import csv
import lzma
import subprocess
import sys
import tempfile
from pathlib import Path

import networkx as nx
from holdout import ROOT, extract
from orders import verify
from reference import B, emit, matches


def width(g, order):
    if len(g) != len(order) or set(g) != set(order):
        raise ValueError("invalid order")
    pos = {v: i for i, v in enumerate(order)}
    last = {}
    for i, v in enumerate(order):
        for j in g[v]:
            if pos[j] < i:
                last[j] = i
    delta = [0] * len(order)
    for v, end in last.items():
        delta[pos[v]] += 1
        delta[end] -= 1
    live = peak = 0
    for d in delta:
        live += d
        peak = max(peak, live)
    return peak, last


def component(g):
    nodes = sorted(g)
    if len(nodes) == 1:
        return 0, nodes
    if len(nodes) <= 20:
        masks = [sum(1 << nodes.index(j) for j in g[i]) for i in nodes]
        out = subprocess.check_output(
            ["target/release/frontier", *map(str, masks)], text=True
        )
        lo, *ids = map(int, out.split())
        order = [nodes[i] for i in ids]
        if width(g, order)[0] != lo:
            raise ValueError("incorrect witness")
        return lo, order
    degree = dict(g.out_degree())
    peel = []
    lo = 0
    while degree:
        v = min(degree, key=lambda k: (degree[k], k))
        lo = max(lo, degree.pop(v))
        peel.append(v)
        for j in g.predecessors(v):
            if j in degree:
                degree[j] -= 1
    return lo, min([nodes, nodes[::-1], peel, peel[::-1]], key=lambda p: width(g, p)[0])


def trial(name, old, new, work):
    n = new.stat().st_size
    count = (n + B - 1) // B
    cap = (n // 100 - max(0, n - old.stat().st_size)) // B
    g = nx.DiGraph()
    g.add_nodes_from(range(count))
    parts = [[] for _ in g]
    for dest, off, data in matches(old, new):
        i = dest // B
        if off is None:
            off = -1
        j = off // B
        parts[i].append((off, data))
        if 0 <= j < count and i != j:
            g.add_edge(i, j)
    dag = nx.condensation(g)
    order = []
    lower = largest = degree_bound = 0
    for node in nx.topological_sort(dag):
        members = dag.nodes[node]["members"]
        largest = max(largest, len(members))
        lo, seq = component(g.subgraph(members))
        if len(members) > 20:
            degree_bound = max(degree_bound, lo)
        lower = max(lo, lower)
        order.extend(seq)
    upper, last = width(g, order)
    if lower > upper:
        raise ValueError(name)
    size = ""
    if upper <= cap:
        patch = work / "all.v3"
        with lzma.open(patch, "xb", format=lzma.FORMAT_ALONE) as out:
            for data in emit(
                new.read_bytes(), upper, [(k, parts[k]) for k in order], set(last), last
            ):
                out.write(data)
        verify(old, new, patch)
        size = patch.stat().st_size
    return [name, count, largest, cap, lower, upper, degree_bound, size]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    pairs = (ROOT / "external.txt").read_text().splitlines()
    wheels = (ROOT / "external-wheels.txt").read_text().splitlines()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "project",
            "blocks",
            "largest_component",
            "slots",
            "lower",
            "upper",
            "degree_bound",
            "verified_bytes",
        ]
    )
    with (ROOT / "external.csv").open() as f:
        for pair, a, b, r in zip(
            pairs, wheels[::2], wheels[1::2], csv.DictReader(f), strict=True
        ):
            name, v1, v2 = pair.split()
            if name != r["project"]:
                raise ValueError(pair)
            if r["status"] != "verified":
                continue
            with tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                old, new = work / "old", work / "new"
                for line, v, path in ((a, v1, old), (b, v2, new)):
                    extract(
                        line,
                        path,
                        args.cache / f"{name}-{v}.whl" if args.cache else None,
                    )
                writer.writerow(trial(name, old, new, work))
                sys.stdout.flush()


if __name__ == "__main__":
    main()
