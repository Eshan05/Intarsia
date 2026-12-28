//! Experimental match selection. Input is trusted length-prefixed block records.
use std::io::{self, Read, Write};

struct Model {
    counts: Vec<[u32; 256]>,
    totals: Vec<u32>,
    last: Vec<usize>,
}
impl Model {
    fn new() -> Self {
        Self {
            counts: vec![[0; 256]; 256],
            totals: vec![0; 256],
            last: vec![usize::MAX; 1 << 18],
        }
    }
    // Greedy LZ parse with a single recent candidate per hash. Spread a
    // reference's price over its bytes so fragments can split a phrase.
    fn prices(&mut self, data: &[u8]) -> Vec<f64> {
        self.last.fill(usize::MAX);
        let mut out = vec![0.; data.len()];
        let mut end = 0;
        for i in 0..data.len() {
            let mut price = 8.;
            if i > 0 {
                let ctx = data[i - 1] as usize;
                let n = &mut self.counts[ctx][data[i] as usize];
                price = ((self.totals[ctx] as f64 + 128.) / (*n as f64 + 0.5)).log2();
                *n += 1;
                self.totals[ctx] += 1;
            }
            if i >= end {
                out[i] = price;
            }
            if i + 4 > data.len() {
                continue;
            }
            let key = u32::from_le_bytes(data[i..i + 4].try_into().unwrap());
            let h = (key.wrapping_mul(2654435761) >> 14) as usize;
            let j = std::mem::replace(&mut self.last[h], i);
            if i < end || j == usize::MAX {
                continue;
            }
            let len = data[i..]
                .iter()
                .zip(&data[j..])
                .take(273)
                .take_while(|(a, b)| a == b)
                .count();
            if len >= 4 {
                let bits = 1 + (i - j).ilog2() + 1 + 2 * len.ilog2() + 1;
                end = i + len;
                out[i..end].fill(bits as f64 / len as f64);
            }
        }
        out
    }
}
fn control(x: i64) -> f64 {
    let zig = ((x << 1) ^ (x >> 63)) as u64;
    (64 - zig.leading_zeros()).max(1).div_ceil(7) as f64 * 8.
}
struct State {
    cost: f64,
    cursor: i64,
    end: usize,
    prev: usize,
    index: usize,
}
fn literal(n: usize) -> f64 {
    if n == 0 { 0. } else { control(-(n as i64)) }
}
fn select(dest: i64, parts: &[(i64, usize)], lit: &[f64], diff: &[f64]) -> Vec<u8> {
    let mut states = vec![State {
        cost: 0.,
        cursor: dest,
        end: 0,
        prev: 0,
        index: 0,
    }];
    let (mut p, mut d) = (0, 0);
    for (index, &(off, n)) in parts.iter().enumerate() {
        if off != i64::MIN {
            let best = states
                .iter()
                .enumerate()
                .filter(|(_, s)| i32::try_from(off - s.cursor).is_ok())
                .map(|(j, s)| (s.cost + control(off - s.cursor) + literal(p - s.end), j))
                .min_by(|a, b| a.0.total_cmp(&b.0));
            if let Some((cost, prev)) = best {
                states.push(State {
                    cost: cost + control(n as i64) + diff[d..d + n].iter().sum::<f64>()
                        - lit[p..p + n].iter().sum::<f64>(),
                    cursor: off + n as i64,
                    end: p + n,
                    prev,
                    index,
                });
            }
            d += n;
        }
        p += n;
    }
    let mut j = states
        .iter()
        .enumerate()
        .min_by(|(_, a), (_, b)| {
            (a.cost + literal(p - a.end)).total_cmp(&(b.cost + literal(p - b.end)))
        })
        .unwrap()
        .0;
    let mut keep = vec![0; parts.len()];
    while j != 0 {
        keep[states[j].index] = 1;
        j = states[j].prev;
    }
    keep
}
fn number(input: &mut &[u8]) -> i64 {
    i64::from_le_bytes(input.split_off(..8).unwrap().try_into().unwrap())
}
fn main() -> io::Result<()> {
    let mut buf = Vec::new();
    io::stdin().read_to_end(&mut buf)?;
    let mut input = &buf[..];
    let (mut lm, mut dm) = (Model::new(), Model::new());
    let mut out = io::stdout().lock();
    while !input.is_empty() {
        let mut group = Vec::new();
        let (mut l, mut d) = (Vec::new(), Vec::new());
        for _ in 0..number(&mut input) {
            let dest = number(&mut input);
            let mut parts = Vec::new();
            let start = (l.len(), d.len());
            for _ in 0..number(&mut input) {
                let off = number(&mut input);
                let n = number(&mut input) as usize;
                parts.push((off, n));
                l.extend_from_slice(input.split_off(..n).unwrap());
                if off != i64::MIN {
                    d.extend_from_slice(input.split_off(..n).unwrap());
                }
            }
            group.push((dest, parts, start));
        }
        let (lc, dc) = (lm.prices(&l), dm.prices(&d));
        for (dest, parts, (p, q)) in group {
            out.write_all(&select(dest, &parts, &lc[p..], &dc[q..]))?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn repeated_phrases_cost_less_and_reset_at_group_boundary() {
        let mut m = Model::new();
        let p = m.prices(b"abcdefabcdef");
        assert!(p[6..].iter().sum::<f64>() < p[..6].iter().sum::<f64>());
        assert_eq!(m.prices(b"abcdef")[0], 8.);
    }

    #[test]
    fn exhaustive_subsets() {
        let parts = [(0, 16), (i64::MIN, 2), (-4096, 8), (65, 40), (105, 12)];
        for seed in 0..64 {
            let lit: Vec<_> = (0..78).map(|i| ((i * seed + 3) % 9) as f64).collect();
            let diff: Vec<_> = (0..76).map(|i| ((i + seed) % 7) as f64).collect();
            let score = |mask: usize| {
                let (mut pos, mut d, mut base, mut pending, mut total) = (0, 0, 4096, 0, 0.);
                for (i, &(off, n)) in parts.iter().enumerate() {
                    if mask & (1 << i) != 0 {
                        total += literal(pending)
                            + control(off - base)
                            + control(n as i64)
                            + diff[d..d + n].iter().sum::<f64>();
                        base = off + n as i64;
                        pending = 0;
                    } else {
                        total += lit[pos..pos + n].iter().sum::<f64>();
                        pending += n;
                    }
                    if off != i64::MIN {
                        d += n;
                    }
                    pos += n;
                }
                total + literal(pending)
            };
            let chosen = select(4096, &parts, &lit, &diff)
                .iter()
                .enumerate()
                .map(|(i, &b)| (b as usize) << i)
                .sum();
            assert_eq!(chosen & 2, 0);
            assert_eq!(
                score(chosen),
                (0..32)
                    .filter(|m| m & 2 == 0)
                    .map(score)
                    .fold(f64::INFINITY, f64::min)
            );
        }
    }
}
