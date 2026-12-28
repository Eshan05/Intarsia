//! Order a directed graph of estimated savings from retaining original reads.
//! Input: block count followed by triples (consumer, source, estimated bytes).
use std::{
    cmp::Reverse,
    collections::BinaryHeap,
    io::{self, Read},
};

type Graph = Vec<Vec<(usize, u64)>>;

fn greedy(g: &Graph) -> Vec<usize> {
    let mut debt = vec![0; g.len()];
    for edges in g {
        for &(j, w) in edges {
            debt[j] += w;
        }
    }
    let mut queue: BinaryHeap<_> = debt
        .iter()
        .enumerate()
        .map(|(i, &w)| Reverse((w, i)))
        .collect();
    let mut order = Vec::new();
    while let Some(Reverse((w, i))) = queue.pop() {
        if debt[i] != w {
            continue;
        }
        debt[i] = u64::MAX;
        order.push(i);
        for &(j, gain) in &g[i] {
            if debt[j] != u64::MAX {
                debt[j] -= gain;
                queue.push(Reverse((debt[j], j)));
            }
        }
    }
    order
}

// Append i last. Its reads of earlier blocks are the newly lost savings.
// Ties prefer larger final indices to keep independent blocks in source order.
fn local(g: &Graph, base: usize, n: usize) -> Vec<usize> {
    let mut weights = vec![vec![0u64; n]; n];
    for i in 0..n {
        for &(j, w) in &g[base + i] {
            if (base..base + n).contains(&j) {
                weights[i][j - base] += w;
            }
        }
    }
    if weights.iter().flatten().all(|&w| w == 0) {
        return (base..base + n).collect();
    }
    let mut sums = vec![vec![0u64; 1 << n]; n];
    for i in 0..n {
        for m in 1usize..1 << n {
            sums[i][m] = sums[i][m & (m - 1)] + weights[i][m.trailing_zeros() as usize];
        }
    }
    let mut costs = vec![u64::MAX; 1 << n];
    let mut last = vec![0; 1 << n];
    costs[0] = 0;
    for m in 1usize..1 << n {
        let mut bits = m;
        while bits > 0 {
            let i = bits.trailing_zeros() as usize;
            let prev = m ^ (1 << i);
            let cost = costs[prev] + sums[i][prev];
            if cost <= costs[m] {
                costs[m] = cost;
                last[m] = i;
            }
            bits &= bits - 1;
        }
    }
    let mut order = Vec::new();
    let mut mask = (1 << n) - 1;
    while mask != 0 {
        let i = last[mask];
        order.push(i + base);
        mask ^= 1 << i;
    }
    order.reverse();
    order
}
fn regional(g: &Graph) -> Vec<usize> {
    const W: usize = 16;
    let mut outer = vec![vec![]; g.len().div_ceil(W)];
    for (i, edges) in g.iter().enumerate() {
        for &(j, gain) in edges {
            if i / W != j / W {
                outer[i / W].push((j / W, gain))
            }
        }
    }
    greedy(&outer)
        .into_iter()
        .flat_map(|r| local(g, r * W, W.min(g.len() - r * W)))
        .collect()
}
fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let mut nums = input
        .split_whitespace()
        .map(|x| x.parse::<usize>().expect("integer graph field"));
    let mut graph = vec![vec![]; nums.next().expect("block count")];
    while let Some(i) = nums.next() {
        let j = nums.next().expect("source");
        let gain = nums.next().expect("gain");
        assert!(i < graph.len() && j < graph.len() && i != j && gain > 0);
        graph[i].push((j, gain as u64));
    }
    for order in [greedy(&graph), regional(&graph)] {
        println!(
            "{}",
            order
                .iter()
                .map(usize::to_string)
                .collect::<Vec<_>>()
                .join(" ")
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn lost(g: &Graph, order: &[usize]) -> u64 {
        let mut seen = vec![false; g.len()];
        let mut total = 0;
        for &i in order {
            assert!(!seen[i]);
            for &(j, w) in &g[i] {
                if seen[j] {
                    total += w;
                }
            }
            seen[i] = true;
        }
        total
    }

    fn brute(g: &Graph, order: &mut [usize], i: usize) -> u64 {
        if i == order.len() {
            return lost(g, order);
        }
        let mut best = u64::MAX;
        for j in i..order.len() {
            order.swap(i, j);
            best = best.min(brute(g, order, i + 1));
            order.swap(i, j);
        }
        best
    }

    #[test]
    fn exact_local_cost() {
        let mut state = 71u32;
        for n in 2..=7 {
            for _ in 0..12 {
                let mut g = vec![vec![]; n];
                for (i, edges) in g.iter_mut().enumerate() {
                    for j in 0..n {
                        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
                        if j != i && state & 4 != 0 {
                            edges.push((j, (state >> 24) as u64 + 1));
                            edges.push((j, 1));
                        }
                    }
                }
                let best = brute(&g, &mut (0..n).collect::<Vec<_>>(), 0);
                assert_eq!(lost(&g, &regional(&g)), best);
            }
        }
    }

    #[test]
    fn boundary_and_tail() {
        let mut g = vec![vec![]; 19];
        g[18].push((2, 5));
        g[17].push((16, 2));
        g[16].push((17, 1));
        let order = regional(&g);
        assert_eq!(order.len(), 19);
        assert_eq!(lost(&g, &order), 1);
        assert!(order[0] >= 16);
        assert_eq!(regional(&vec![vec![]; 19]), (0..19).collect::<Vec<_>>());
    }
}
