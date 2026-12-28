//! Search two trusted raw V3 encodings of the SAME schedule and slot assignments.
use std::{
    fs::File,
    io::{self, Write},
};
use xz2::{
    stream::{LzmaOptions, Stream},
    write::XzEncoder,
};

fn invalid() -> io::Error {
    io::Error::other("invalid V3 group framing")
}
fn length(input: &mut &[u8]) -> io::Result<usize> {
    let mut x = 0u32;
    for shift in (0..=28).step_by(7) {
        let b = *input.split_off_first().ok_or_else(invalid)?;
        if shift == 28 && b > 15 {
            return Err(invalid());
        }
        x |= u32::from(b & 127) << shift;
        if b < 128 && x & 1 == 0 {
            return Ok((x >> 1) as usize);
        }
        if b < 128 {
            return Err(invalid());
        }
    }
    Err(invalid())
}
fn groups(mut data: &[u8]) -> io::Result<Vec<&[u8]>> {
    let header = data.split_off(..12).ok_or_else(invalid)?;
    let count = u32::from_le_bytes(header[8..].try_into().unwrap());
    let mut pieces = vec![header];
    for _ in 0..count.div_ceil(64) {
        let before = data;
        let n = length(&mut data)? + length(&mut data)? + length(&mut data)?;
        data = data.get(n..).ok_or_else(invalid)?;
        pieces.push(&before[..before.len() - data.len()]);
    }
    if !data.is_empty() {
        return Err(invalid());
    }
    Ok(pieces)
}
const PROFILES: [(u32, u32); 3] = [(3, 2), (3, 0), (0, 0)];
struct Search {
    patch: Vec<u8>,
    lower: usize,
    choices: usize,
    paths: usize,
    profile: usize,
    mask: usize,
}
fn search(a: &[&[u8]], b: &[&[u8]], limit: usize) -> io::Result<Search> {
    if a.is_empty() || a.len() != b.len() || a[0] != b[0] {
        return Err(invalid());
    }
    let choices = a.iter().zip(b).filter(|(x, y)| x != y).count();
    let exact = choices <= limit;
    // For long streams cover every two-decision prefix. Repeat those bits
    // in the suffix, including both unchanged whole-stream candidates.
    let width = if exact { choices } else { 2 };
    let paths = 1usize << width;
    let mut result = Search {
        patch: Vec::new(),
        lower: usize::MAX,
        choices,
        paths: paths * PROFILES.len(),
        profile: 0,
        mask: 0,
    };
    for (profile, (lc, pb)) in PROFILES.into_iter().enumerate() {
        let mut opts = LzmaOptions::new_preset(6)?;
        opts.literal_context_bits(lc).position_bits(pb);
        for mask in 0..paths {
            let mut enc = XzEncoder::new_stream(Vec::new(), Stream::new_lzma_encoder(&opts)?);
            let mut i = 0;
            for (&x, &y) in a.iter().zip(b) {
                let part = if x == y {
                    x
                } else {
                    let use_y = mask & (1 << (i % width)) != 0;
                    i += 1;
                    if use_y { y } else { x }
                };
                enc.write_all(part)?;
                if !exact && i == 2 && x != y {
                    // Bytes already emitted before any suffix input are irrevocable.
                    result.lower = result.lower.min(enc.get_ref().len());
                }
            }
            let patch = enc.finish()?;
            if result.patch.is_empty() || patch.len() < result.patch.len() {
                result.patch = patch;
                result.profile = profile;
                result.mask = mask;
            }
        }
    }
    if exact {
        result.lower = result.patch.len()
    }
    Ok(result)
}
fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let [original, filtered, output] = args.as_slice() else {
        return Err(io::Error::other(
            "usage: optimize ORIGINAL_RAW FILTERED_RAW OUTPUT",
        ));
    };
    let a = std::fs::read(original)?;
    let b = std::fs::read(filtered)?;
    let r = search(&groups(&a)?, &groups(&b)?, 6)?;
    File::create_new(output)?.write_all(&r.patch)?;
    println!(
        "{} {} {} {} {}",
        r.choices, r.paths, r.lower, r.profile, r.mask
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn prefix_brackets_exhaustive_answer() {
        let mut seed = 19u32;
        let data: Vec<u8> = (0..100_000)
            .map(|_| {
                seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
                (seed >> 24) as u8
            })
            .collect();
        let a: &[&[u8]] = &[
            b"header",
            &data[..32_000],
            &data[32_000..64_000],
            b"shared",
            b"end",
        ];
        let b: &[&[u8]] = &[
            b"header",
            &data[100..32_100],
            &data[32_100..64_100],
            b"shared",
            b"other",
        ];
        let exact = search(a, b, 6).unwrap();
        let bounded = search(a, b, 2).unwrap();
        assert_eq!(exact.paths, 24);
        assert_eq!(bounded.paths, 12);
        assert!(bounded.lower > 0 && bounded.lower <= exact.patch.len());
        assert!(exact.patch.len() <= bounded.patch.len());
    }

    #[test]
    fn reject_incomplete_or_trailing_group() {
        let mut data = vec![0; 12];
        data[8] = 1;
        data.extend([2, 0, 0]);
        assert!(groups(&data).is_err());
        data.push(42);
        assert_eq!(groups(&data).unwrap().len(), 2);
        data.push(0);
        assert!(groups(&data).is_err());
    }
}
