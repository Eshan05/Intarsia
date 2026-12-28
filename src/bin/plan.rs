//! V3 planner for trusted, immutable match records produced by research/records.py.
use flate2::{Compression, write::ZlibEncoder};
use memmap2::Mmap;
use std::{
    cmp::Reverse,
    collections::BinaryHeap,
    fs::File,
    io::{self, BufWriter, Write},
};
const B: usize = 4096;
struct Part<'a> {
    src: Option<usize>,
    data: &'a [u8],
}
type Groups<'a> = Vec<Vec<Part<'a>>>;
fn invalid() -> io::Error {
    io::Error::other("invalid V3 records or budget")
}
fn parse(mut input: &[u8], n: usize) -> io::Result<(Groups<'_>, usize)> {
    let header = input.split_off(..8).ok_or_else(invalid)?;
    let old = u32::from_le_bytes(header[..4].try_into().unwrap()) as usize;
    if old == 0 || n == 0 || old.max(n) >= 1 << 31 || header[4..] != (n as u32).to_le_bytes() {
        return Err(invalid());
    }
    let cap = (n / 100)
        .checked_sub(n.saturating_sub(old))
        .ok_or_else(invalid)?
        / B;
    let mut groups = Groups::new();
    let mut dest = 0;
    while dest < n {
        let h = input.split_off(..6).ok_or_else(invalid)?;
        let src = i32::from_le_bytes(h[..4].try_into().unwrap());
        let len = u16::from_le_bytes(h[4..].try_into().unwrap()) as usize;
        if len == 0 || len > B - dest % B || len > n - dest {
            return Err(invalid());
        }
        let data = input.split_off(..len).ok_or_else(invalid)?;
        let src = match src {
            -1 => None,
            s if s >= 0 && s as usize + len <= old && s as usize % B + len <= B => Some(s as usize),
            _ => return Err(invalid()),
        };
        if dest % B == 0 {
            groups.push(Vec::new())
        }
        groups.last_mut().unwrap().push(Part { src, data });
        dest += len;
    }
    if !input.is_empty() {
        return Err(invalid());
    }
    Ok((groups, cap))
}

// The heap key is the number of bytes other pending regions still read here.
fn order(groups: &Groups, width: usize) -> Vec<usize> {
    let n = groups.len().div_ceil(width);
    let mut edges = vec![Vec::new(); n];
    let mut cost = vec![0usize; n];
    let mut direction = vec![0i64; n];
    for (k, parts) in groups.iter().enumerate() {
        let x = k / width;
        for p in parts {
            let Some(j) = p.src.map(|s| s / B) else {
                continue;
            };
            if j >= groups.len() || j == k {
                continue;
            }
            let y = j / width;
            let len = p.data.len();
            if x == y {
                direction[x] += if j > k { len as i64 } else { -(len as i64) }
            } else {
                edges[x].push((y, len));
                cost[y] += len
            }
        }
    }
    let mut q: BinaryHeap<_> = cost
        .iter()
        .enumerate()
        .map(|(i, &c)| Reverse((c, i)))
        .collect();
    let mut result = Vec::with_capacity(groups.len());
    while let Some(Reverse((c, i))) = q.pop() {
        if cost[i] != c {
            continue;
        }
        cost[i] = usize::MAX;
        for &(j, w) in &edges[i] {
            if cost[j] != usize::MAX {
                cost[j] -= w;
                q.push(Reverse((cost[j], j)))
            }
        }
        let span = i * width..groups.len().min((i + 1) * width);
        if direction[i] >= 0 {
            result.extend(span)
        } else {
            result.extend(span.rev())
        }
    }
    result
}
fn compressed(data: &[u8]) -> io::Result<i64> {
    let mut z = ZlibEncoder::new(io::sink(), Compression::fast());
    z.write_all(data)?;
    z.try_finish()?;
    Ok(z.total_out() as i64)
}
fn choose(
    groups: &Groups,
    new: &[u8],
    steps: &[usize],
    cap: usize,
) -> io::Result<(Vec<bool>, Vec<usize>)> {
    let n = steps.len();
    let mut seen = vec![false; n];
    let mut last = vec![0; n];
    let mut gain = vec![0i64; n];
    for (i, &k) in steps.iter().enumerate() {
        let mut d = k * B;
        for p in &groups[k] {
            let end = d + p.data.len();
            if let Some(j) = p.src.map(|s| s / B).filter(|&j| j < n && seen[j]) {
                last[j] = i;
                gain[j] += compressed(&new[d..end])? - compressed(p.data)?;
            }
            d = end;
        }
        seen[k] = true;
    }
    // Slots expire after reads and before eviction on the same step.
    let mut expiry = BinaryHeap::new();
    let mut scores = BinaryHeap::new();
    let mut chosen = vec![false; n];
    let mut active = 0;
    for (i, &k) in steps.iter().enumerate() {
        while let Some(&Reverse((end, j))) = expiry.peek() {
            if end > i {
                break;
            }
            expiry.pop();
            if chosen[j] {
                active -= 1
            }
        }
        if gain[k] <= 0 {
            continue;
        }
        chosen[k] = true;
        active += 1;
        expiry.push(Reverse((last[k], k)));
        // Positive finite f64 scores sort in bit order, including Python's tie break.
        scores.push(Reverse((
            (gain[k] as f64 / (last[k] - i) as f64).to_bits(),
            k,
        )));
        while active > cap {
            let Reverse((_, j)) = scores.pop().unwrap();
            if last[j] > i {
                active -= 1;
                chosen[j] = false
            }
        }
    }
    Ok((chosen, last))
}
fn var(buf: &mut Vec<u8>, x: i64) -> io::Result<()> {
    let x = i32::try_from(x).map_err(|_| invalid())?;
    let mut u = ((x << 1) ^ (x >> 31)) as u32;
    while u >= 128 {
        buf.push(u as u8 | 128);
        u >>= 7
    }
    buf.push(u as u8);
    Ok(())
}
fn encode(
    groups: &Groups,
    new: &[u8],
    cap: usize,
    steps: &[usize],
    out: &mut impl Write,
) -> io::Result<()> {
    let (chosen, last) = choose(groups, new, steps, cap)?;
    for field in [new.len(), cap * B, steps.len()] {
        out.write_all(&(field as u32).to_le_bytes())?
    }
    let mut prev = 0;
    let mut seen = vec![false; steps.len()];
    let mut slots = vec![None::<usize>; steps.len()];
    let mut free: Vec<_> = (0..cap).collect();
    let mut ctrl = Vec::new();
    let mut diff = Vec::new();
    let mut lit = Vec::new();
    let mut buf = Vec::new();
    let mut ends = Vec::new();
    for (i, &k) in steps.iter().enumerate() {
        let mut dest = k * B;
        let mut source = dest as i64;
        buf.clear();
        for p in &groups[k] {
            let len = p.data.len();
            let mut off = p.src.map_or(-1, |s| s as i64);
            let mut data = p.data;
            if let Some(s) = p.src
                && seen.get(s / B) == Some(&true)
            {
                let j = s / B;
                if let Some(slot) = slots[j] {
                    off = -2 - (slot * B + s % B) as i64;
                    if last[j] == i {
                        ends.push(j)
                    }
                } else {
                    off = -1;
                    data = &new[dest..dest + len]
                }
            }
            if off == -1 {
                var(&mut buf, -(len as i64))?;
                lit.extend_from_slice(data)
            } else {
                var(&mut buf, len as i64)?;
                var(&mut buf, off - source)?;
                source = off + len as i64;
                diff.extend_from_slice(data)
            }
            dest += len;
        }
        for j in ends.drain(..) {
            if let Some(slot) = slots[j].take() {
                free.push(slot)
            }
        }
        if chosen[k] {
            slots[k] = Some(free.pop().ok_or_else(invalid)?)
        }
        var(&mut ctrl, k as i64 - prev)?;
        prev = k as i64;
        var(&mut ctrl, slots[k].map_or(-1, |s| s as i64))?;
        var(&mut ctrl, groups[k].len() as i64)?;
        ctrl.extend_from_slice(&buf);
        seen[k] = true;
        if i % 64 == 63 || i + 1 == steps.len() {
            let mut sizes = Vec::new();
            for bytes in [&ctrl, &diff, &lit] {
                var(&mut sizes, bytes.len() as i64)?
            }
            out.write_all(&sizes)?;
            for bytes in [&mut ctrl, &mut diff, &mut lit] {
                out.write_all(bytes)?;
                bytes.clear()
            }
        }
    }
    Ok(())
}
fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let [records, target, path, options @ ..] = args.as_slice() else {
        return Err(io::Error::other(
            "usage: plan RECORDS TARGET RAW [forward|reverse|weighted|adaptive [SECOND_RAW]|w1|w16]",
        ));
    };
    // SAFETY: research inputs must remain immutable for the entire run.
    let data = unsafe { Mmap::map(&File::open(records)?)? };
    let new = unsafe { Mmap::map(&File::open(target)?)? };
    let (groups, cap) = parse(&data, new.len())?;
    let write_plan = |output: &std::ffi::OsStr, steps: &[usize]| -> io::Result<()> {
        let mut out = BufWriter::new(File::create_new(output)?);
        encode(&groups, &new, cap, steps, &mut out)?;
        out.flush()
    };
    let steps = match options {
        [] => select(&groups, &new, cap, false, 1)?.remove(0).steps,
        [mode] if mode == "weighted" => select(&groups, &new, cap, false, 1)?.remove(0).steps,
        [mode] | [mode, _] if mode == "adaptive" => {
            let ranked = select(&groups, &new, cap, true, options.len())?;
            for (candidate, output) in ranked
                .iter()
                .zip(std::iter::once(path).chain(&options[1..]))
            {
                write_plan(output, &candidate.steps)?;
                println!("{}", candidate.name);
            }
            return Ok(());
        }
        [mode] if mode == "w1" => order(&groups, 1),
        [mode] if mode == "w16" => order(&groups, 16),
        [mode] if mode == "forward" => (0..groups.len()).collect(),
        [mode] if mode == "reverse" => (0..groups.len()).rev().collect(),
        _ => return Err(io::Error::other("unknown planner mode")),
    };
    write_plan(path, &steps)
}

struct Candidate {
    name: &'static str,
    score: u64,
    steps: Vec<usize>,
}

// Keep the original two candidates first so equal scores preserve the baseline.
fn select(
    groups: &Groups,
    new: &[u8],
    cap: usize,
    adaptive: bool,
    limit: usize,
) -> io::Result<Vec<Candidate>> {
    let mut ranked = Vec::<Candidate>::new();
    let names = ["w1", "w16", "forward", "reverse"];
    for name in names.into_iter().take(if adaptive { 4 } else { 2 }) {
        let steps = match name {
            "w1" => order(groups, 1),
            "w16" => order(groups, 16),
            "forward" => (0..groups.len()).collect(),
            _ => (0..groups.len()).rev().collect(),
        };
        // With fixed matches and budget, equal write sequences emit identical
        // instructions. Equal compressed lengths alone do not imply a duplicate.
        if ranked.iter().any(|candidate| candidate.steps == steps) {
            continue;
        }
        let mut z = ZlibEncoder::new(io::sink(), Compression::fast());
        encode(groups, new, cap, &steps, &mut z)?;
        z.try_finish()?;
        ranked.push(Candidate {
            name,
            score: z.total_out(),
            steps,
        });
        ranked.sort_by_key(|candidate| candidate.score);
        ranked.truncate(limit);
    }
    Ok(ranked)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn growth_boundary_and_partial_block() {
        let mut raw = Vec::from(99u32.to_le_bytes());
        raw.extend(100u32.to_le_bytes());
        raw.extend((-1i32).to_le_bytes());
        raw.extend(100u16.to_le_bytes());
        raw.extend([7; 100]);
        assert_eq!(parse(&raw, 100).unwrap().1, 0);
        raw[0] = 98;
        assert!(parse(&raw, 100).is_err());
        raw[0] = 99;
        assert!(parse(&raw[..raw.len() - 1], 100).is_err());
    }
    #[test]
    fn cycle_reuses_slot_after_last_read() {
        let zeros = [0; B];
        let groups: Groups = [1, 0, 3, 2]
            .into_iter()
            .map(|j| {
                vec![Part {
                    src: Some(j * B),
                    data: &zeros,
                }]
            })
            .collect();
        let target: Vec<u8> = (0..B * 4).map(|i| i as u8).collect();
        let steps = order(&groups, 1);
        assert_eq!(steps, [0, 1, 2, 3]);
        let (chosen, last) = choose(&groups, &target, &steps, 1).unwrap();
        assert_eq!(chosen, [true, false, true, false]);
        assert_eq!(last, [1, 0, 3, 0]);
        assert_eq!(choose(&groups, &target, &steps, 0).unwrap().0, [false; 4]);
        encode(&groups, &target, 1, &steps, &mut Vec::new()).unwrap();
    }
    #[test]
    fn reads_before_overwrite() {
        let groups: Groups = [0, 0, 1]
            .into_iter()
            .map(|j| {
                vec![Part {
                    src: Some(j * B),
                    data: &[0],
                }]
            })
            .collect();
        assert_eq!(order(&groups, 1), [2, 1, 0]);
        assert_eq!(order(&groups, 16), [2, 1, 0]);
    }
}
