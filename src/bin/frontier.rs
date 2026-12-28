//! Minimum number of live old blocks for a fixed read graph of at most 20 writes.
fn solve(reads: &[usize]) -> (u8, Vec<usize>) {
    let n = reads.len();
    assert!(n <= 20);
    let full = (1usize << n) - 1;
    let mut union = vec![0usize; full + 1];
    let mut best = vec![0u8; full + 1];
    let mut last = vec![0u8; full + 1];
    for mask in 1..=full {
        let v = mask.trailing_zeros() as usize;
        assert!(reads[v] <= full);
        union[mask] = union[mask & (mask - 1)] | reads[v];
    }
    for done in 1..=full {
        let live = (done & union[full ^ done]).count_ones() as u8;
        let mut bits = done;
        best[done] = u8::MAX;
        while bits != 0 {
            let v = bits.trailing_zeros() as usize;
            let score = live.max(best[done ^ (1 << v)]);
            if score < best[done] {
                best[done] = score;
                last[done] = v as u8;
            }
            bits &= bits - 1;
        }
    }
    let mut order = Vec::new();
    let mut mask = full;
    while mask != 0 {
        let v = last[mask] as usize;
        order.push(v);
        mask ^= 1 << v;
    }
    order.reverse();
    (best[full], order)
}
fn main() {
    let masks: Vec<usize> = std::env::args()
        .skip(1)
        .map(|x| x.parse().unwrap())
        .collect();
    let (width, order) = solve(&masks);
    print!("{width}");
    for v in order {
        print!(" {v}");
    }
    println!();
}
#[cfg(test)]
mod tests {
    use super::*;
    fn brute(order: &mut [usize], pos: usize, reads: &[usize]) -> usize {
        if pos == order.len() {
            return (0..order.len())
                .map(|k| {
                    order[..k]
                        .iter()
                        .filter(|&&v| order[k..].iter().any(|&j| reads[j] & (1 << v) != 0))
                        .count()
                })
                .max()
                .unwrap();
        }
        let mut best = usize::MAX;
        for i in pos..order.len() {
            order.swap(pos, i);
            best = best.min(brute(order, pos + 1, reads));
            order.swap(pos, i);
        }
        best
    }
    #[test]
    fn check_all_four_node_graphs() {
        for bits in 0..4096usize {
            let mut reads = [0; 4];
            let mut b = bits;
            for (i, r) in reads.iter_mut().enumerate() {
                for j in 0..4 {
                    if i != j {
                        *r |= (b & 1) << j;
                        b >>= 1;
                    }
                }
            }
            assert_eq!(
                solve(&reads).0 as usize,
                brute(&mut [0, 1, 2, 3], 0, &reads)
            );
        }
    }
}
