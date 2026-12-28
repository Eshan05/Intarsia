# Multiple sources and shared compression

**Eight of ten known releases cannot retain every original match under the 1% budget.** This holds for every write order with the frozen matches and V3 whole-block scratch rules. All ten updates can still be installed by changing some reads, as in the [external study](EXTERNAL.md).

## Minimum scratch for fixed reads

Draw an arc from destination $i$ to each different target block $j$ whose original bytes it reads. Self-reads finish before the write. Old blocks beyond the target remain readable until final truncation. Repeated reads of one source by the same destination count as one dependency.

For a set $S$ of completed writes, define the live set

$$
F(S)=S\cap\bigcup_{i\notin S} N^+(i).
$$

Every member has been overwritten and still has a reader, so every member needs a slot. Saving on overwrite and releasing after the last read attains this count. Reads finish before saves, so a slot freed at a step can immediately be reused. The minimum peak follows by choosing the last write in each subset.

$$
D(\emptyset)=0,\qquad D(S)=\max\left(|F(S)|,\min_{v\in S} D(S\setminus\{v\})\right).
$$

Solve strongly connected components separately. In topological order, intercomponent reads always precede overwrites. Restricting any global order to one component cannot increase its internal peak. The global optimum therefore equals the largest component optimum.

The [Rust solver](../src/bin/frontier.rs) uses subset DP for components up to 20 vertices. Its test compares all 4,096 loop-free four-vertex directed graphs with exhaustive permutations. Larger components use four constructive orders (ascending, descending, minimum-outdegree removal and its reverse). The smallest observed peak is an upper bound. For a lower bound, each remaining induced graph during removal has a last writer that must read at least its minimum outdegree in old blocks. Take the largest such degree $d$.

If only $c$ slots fit, the last writer of that induced graph must give up at least $d-c$ dependencies, the penultimate at least $d-c-1$, and so on. Summing positive terms gives $q(q+1)/2$ for $q=\max(0,d-c)$. Independently, removing one arc can reduce any order's peak by at most one, so the width lower bound minus capacity also bounds the number of broken dependencies. Take the maximum. These bounds count destination-source pairs, not bytes.

[Release measurements](frontier.csv) show uvloop needs at least 44 slots with 38 available, forcing at least 21 dependency changes. Its upper bound of 1,137 is loose. Only greenlet and cffi fit without giving up reads. Both constructed patches verified. The other rows contain graph bounds only.

## Why compressed costs need history

Two synthetic 200-block files have three active writes at positions 0, 64 and 128. Each takes one half from each of the other two original blocks. Their graph is a bidirected triangle. Before the final write both earlier originals are needed, whichever order we choose. Thus one slot cannot retain all six reads. The same construction on $m$ mutually dependent blocks requires $m-1$ slots when the reads fit in the block.

We exhaust six active orders and 64 read-or-literal masks at each scratch cap. The other blocks stay fixed, with deterministic slot assignment, fixed half boundaries, preset 6 and one LZMA-alone stream. The copy case has zero residuals. The second repeats the same random 2 KiB residual across reads. Every feasible patch was applied by the Rust verifier. All 1,440 matched exactly.

For comparison, a scoring rule compresses each 64-write group independently, including the header in the first group. We then measure its choice under the real continuous encoder. Each separate-score winner was unique. The reset scores themselves are diagnostic and never counted as installable V3 patches.

| Fixture | Slots | Maximum reads retained | Best continuous bytes | Separate-score choice under continuous encoding |
|---|---:|---:|---:|---:|
| Copy | 0 | 3 | 4,448 | 4,463 |
| Copy | 1 | 5 | 2,358 | 2,363 |
| Copy | 2 | 6 | 286 | 286 |
| Repeated residual | 0 | 3 | 6,528 | 8,581 |
| Repeated residual | 1 | 5 | 4,441 | 6,520 |
| Repeated residual | 2 | 6 | 2,374 | 2,374 |

In both zero-slot cases the optimal write orders for the two objectives are disjoint. With one slot the order agrees but the mask differs. In the repeated-residual case, the best one-slot patch keeps four reads even though five fit. The subset recurrence is exact for scratch. A state containing only completed writes loses compressor history and cannot generally price future bytes. The [enumeration](shared-history.csv) proves optima only within these synthetic choices. Mask bit $2i+h$ retains half $h$ of active destination $i$.

## Replay

Run from the project root. The real-pair run used the optional wheel cache described in [EXTERNAL.md](EXTERNAL.md).

```sh
cargo build --release --locked
cargo test --locked --bin frontier
uv run --no-project --python 3.12 --with detools==0.53.1 --with networkx==3.5 python research/frontier.py > scratch-replay.csv
uv run --no-project --python 3.12 --with detools==0.53.1 python research/shared_history.py > history-replay.csv
diff -u research/frontier.csv scratch-replay.csv
diff -u research/shared-history.csv history-replay.csv
python3 research/report_frontier.py
```
