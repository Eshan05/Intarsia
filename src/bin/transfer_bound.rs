//! Byte floors for Intarsia's LZMA-alone V3 streams. Trusted match records only.
use std::{collections::HashSet, fs};
const B: usize = 4096;

fn raw(n: u64) -> u64 {
    let blocks = n.div_ceil(B as u64);
    12 + n + 4 * blocks + 3 * blocks.div_ceil(64)
}

// Each fragment is either literal or the specified residual, never split.
// Pack pairwise-disjoint sets of possible k-grams. A singleton is forced.
// HashSet compares keys exactly, even if its internal hashes collide.
fn required<const K: usize>(records: &[u8], target: &[u8]) -> u64 {
    let mut seen = HashSet::<[u8; K]>::new();
    let mut count = 0;
    for forced in [true, false] {
        let mut pos = 0;
        let mut rest = records;
        while !rest.is_empty() {
            let src = i32::from_le_bytes(rest[..4].try_into().unwrap());
            let n = u16::from_le_bytes(rest[4..6].try_into().unwrap()) as usize;
            assert!(n > 0 && pos % B + n <= B && src >= -1);
            let data = &rest[6..6 + n];
            let literal = &target[pos..pos + n];
            for (a, b) in literal.windows(K).zip(data.windows(K)) {
                let a: [u8; K] = a.try_into().unwrap();
                let b: [u8; K] = b.try_into().unwrap();
                if forced {
                    if (src == -1 || a == b) && seen.insert(a) {
                        count += 1;
                    }
                } else if src >= 0 && !seen.contains(&a) && !seen.contains(&b) {
                    seen.insert(a);
                    seen.insert(b);
                    count += 1;
                }
            }
            pos += n;
            rest = &rest[6 + n..];
        }
        assert_eq!(pos, target.len());
    }
    count
}

// At least 14 decisions per 273 output bytes. For K=3,4 each token
// also satisfies 44*d >= len + 343*min(len,K-1)/(K-1).
fn decisions(n: u64, triples: u64, quads: u64) -> u64 {
    let r = raw(n);
    (14 * r)
        .div_ceil(273)
        .max((2 * r + 343 * triples).div_ceil(88))
        .max((3 * r + 343 * quads).div_ceil(132))
}

fn bytes(d: u64) -> u64 {
    // 13 bytes of header, 5 of initialization. Before the last decision
    // normalized range is at least 2^24. Each decision loses >=1/46 bit.
    18 + d.saturating_sub(1 + 8 * 46).div_ceil(8 * 46)
}

fn main() {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let [records, target] = args.as_slice() else {
        panic!("usage: transfer_bound RECORDS TARGET")
    };
    let buf = fs::read(records).unwrap();
    let target = fs::read(target).unwrap();
    let n = target.len() as u64;
    assert_eq!(u32::from_le_bytes(buf[4..8].try_into().unwrap()) as u64, n);
    let a = required::<3>(&buf[8..], &target);
    let b = required::<4>(&buf[8..], &target);
    println!(
        "{} {} {} {} {}",
        raw(n),
        a,
        b,
        bytes(decisions(n, 0, 0)),
        bytes(decisions(n, a, b))
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn token_inequalities() {
        for len in 1u64..=273 {
            let d = match len {
                1 => 4,
                2..=9 => 8,
                10..=17 => 9,
                _ => 14,
            };
            assert!(273 * d >= 14 * len);
            for k in [3, 4] {
                assert!(44 * d * (k - 1) >= len * (k - 1) + 343 * len.min(k - 1));
            }
        }
    }
    #[test]
    fn all_fragment_choices() {
        let mut records = Vec::new();
        let mut target = Vec::new();
        let mut seed = 43u32;
        let mut draw = || {
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
            (seed >> 30) as u8
        };
        for i in 0..8 {
            records.extend(if i == 0 { -1i32 } else { 0i32 }.to_le_bytes());
            records.extend(17u16.to_le_bytes());
            for _ in 0..17 {
                let t = draw();
                target.push(t);
                records.push(if i == 0 { t } else { draw() });
            }
        }
        let floors = [
            required::<3>(&records, &target),
            required::<4>(&records, &target),
        ];
        for mask in 0..128 {
            let mut payload = Vec::new();
            for i in 0..8 {
                let t = &target[i * 17..i * 17 + 17];
                let d = &records[i * 23 + 6..i * 23 + 23];
                payload.extend_from_slice(if i == 0 || mask & (1 << (i - 1)) == 0 {
                    t
                } else {
                    d
                });
            }
            for k in [3, 4] {
                let actual = payload.windows(k).collect::<HashSet<_>>().len();
                assert!(floors[k - 3] <= actual as u64);
            }
        }
    }
}
