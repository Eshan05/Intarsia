//! Predictive bit cost and repeated byte windows on length-prefixed runs.
use std::{
    collections::HashSet,
    io::{self, Read},
};

fn measure(runs: &[&[u8]], order: usize) -> f64 {
    let mut counts = vec![[0u32; 256]; 1 << (8 * order)];
    let mut total = vec![0u32; counts.len()];
    let mut bits = 0.0;
    for &run in runs {
        let mut ctx = 0;
        for (i, &b) in run.iter().enumerate() {
            if i < order {
                bits += 8.0;
            } else {
                let c = &mut counts[ctx][b as usize];
                bits += ((total[ctx] as f64 + 128.0) / (*c as f64 + 0.5)).log2();
                total[ctx] += 1;
                *c += 1;
            }
            ctx = ((ctx << 8) | b as usize) & (counts.len() - 1);
        }
    }
    bits
}

fn repeats(runs: &[&[u8]], width: usize) -> usize {
    let mut seen = HashSet::new();
    runs.iter()
        .flat_map(|r| r.windows(width))
        .filter(|&s| !seen.insert(s))
        .count()
}

fn main() -> io::Result<()> {
    let mut data = Vec::new();
    io::stdin().read_to_end(&mut data)?;
    let mut rest = &data[..];
    let mut runs = Vec::new();
    while !rest.is_empty() {
        let n = u32::from_le_bytes(rest.split_off(..4).unwrap().try_into().unwrap()) as usize;
        runs.push(rest.split_off(..n).unwrap());
    }
    for k in 0..3 {
        print!("{:.3} ", measure(&runs, k));
    }
    println!("{} {}", repeats(&runs, 8), repeats(&runs, 32));
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn context_resets_but_counts_survive() {
        let second = (129f64 / 1.5).log2();
        assert!((measure(&[b"AA"], 0) - (8.0 + second)).abs() < 1e-10);
        assert_eq!(measure(&[b"A", b"A"], 1), 16.0);
        assert!((measure(&[b"AB", b"AB"], 1) - (24.0 + second)).abs() < 1e-10);
    }

    #[test]
    fn windows_can_overlap_but_cannot_cross_boundaries() {
        assert_eq!(repeats(&[b"AAAA", b"AA"], 2), 3);
        assert_eq!(repeats(&[b"AB", b"CD", b"BC"], 2), 0);
    }
}
