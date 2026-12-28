//! Find aligned 16-byte anchors in old .text for trusted V3 literal ranges.
use std::{
    collections::HashMap,
    fs,
    io::{self, Read},
};
const B: usize = 4096;
const K: usize = 16;
struct Index<'a> {
    text: &'a [u8],
    base: usize,
    seeds: HashMap<&'a [u8], [usize; 3]>,
}
impl<'a> Index<'a> {
    fn new(text: &'a [u8], base: usize) -> Self {
        let mut seeds = HashMap::new();
        for (i, key) in text.windows(K).enumerate().step_by(4) {
            if (base + i) % B + K > B || key.iter().all(|&x| x == 0) {
                continue;
            }
            // Preserve the beginning of the final run as well as the
            // endpoints. Its last anchor may have no room to extend.
            let hits = seeds.entry(key).or_insert([i, i, i]);
            if i - hits[2] > 4 || (i + base) / B != (hits[2] + base) / B {
                hits[1] = i;
            }
            hits[2] = i;
        }
        Self { text, base, seeds }
    }
    fn find(&self, bytes: &[u8], step: usize, until: &[usize]) -> Vec<(usize, usize, usize)> {
        let mut result = Vec::new();
        let mut pos = 0;
        let mut floor = 0;
        while pos + K <= bytes.len() {
            let mut best = (0, 0, 0);
            if let Some(hits) = self.seeds.get(&bytes[pos..pos + K]) {
                for &src in hits {
                    let addr = src + self.base;
                    if until[addr / B] < step {
                        continue;
                    }
                    let mut left = 0;
                    while left < (pos - floor).min(src).min(addr % B)
                        && self.text[src - left - 1] == bytes[pos - left - 1]
                    {
                        left += 1;
                    }
                    let mut right = K;
                    let limit = (B - addr % B)
                        .min(bytes.len() - pos)
                        .min(self.text.len() - src);
                    while right < limit && self.text[src + right] == bytes[pos + right] {
                        right += 1;
                    }
                    if left + right > best.2 {
                        best = (pos - left, addr - left, left + right);
                    }
                }
            }
            if best.2 == 0 {
                pos += 1;
            } else {
                pos = best.0 + best.2;
                floor = pos;
                result.push(best);
            }
        }
        result
    }
}
fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [old, new, base] = args.as_slice() else {
        panic!("usage: relocate OLD_TEXT NEW_TEXT OLD_OFFSET")
    };
    let a = fs::read(old)?;
    let b = fs::read(new)?;
    let index = Index::new(&a, base.parse().unwrap());
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let mut words = input
        .split_whitespace()
        .map(|s| s.parse::<usize>().unwrap());
    let count = words.next().unwrap();
    let until: Vec<_> = words.by_ref().take(count).collect();
    while let Some(step) = words.next() {
        let pos = words.next().unwrap();
        let len = words.next().unwrap();
        for (off, src, n) in index.find(&b[pos..pos + len], step, &until) {
            println!("{} {} {}", pos + off, src, n);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn block_and_lifetime() {
        let input: Vec<u8> = (0..64).collect();
        let index = Index::new(&input, B - 28);
        assert_eq!(
            index.find(&input, 1, &[1, 3]),
            vec![(0, B - 28, 28), (28, B, 36)]
        );
        assert_eq!(index.find(&input, 2, &[1, 3]), vec![(28, B, 36)]);
        assert!(index.find(&input, 4, &[1, 3]).is_empty());
    }
    #[test]
    fn reads_second_copy_if_first_is_gone() {
        let mut bytes = vec![0; B * 2];
        bytes[..32].fill(9);
        bytes[B..B + 32].fill(9);
        assert_eq!(
            Index::new(&bytes, 0).find(&[9; 32], 1, &[0, 1]),
            vec![(0, B, 32)]
        );
    }
}
