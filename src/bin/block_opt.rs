//! Exact single-source block experiment. Trusted fixtures only.
use flate2::{Compress, Compression, FlushCompress, Status, read::ZlibDecoder};
use std::{
    collections::VecDeque,
    fs,
    io::{Read, Write},
    os::unix::fs::FileExt,
};
const B: usize = 4096;
const LIT: usize = u32::MAX as usize;
const SAVE: u32 = 1 << 31;

struct Codec {
    z: Compress,
    diff: [u8; B],
    buf: [u8; B + 128],
}
impl Codec {
    fn new() -> Self {
        Self {
            z: Compress::new(Compression::fast(), true),
            diff: [0; B],
            buf: [0; B + 128],
        }
    }
    fn encode(&mut self, t: &[u8], s: Option<&[u8]>) -> &[u8] {
        let data = if let Some(src) = s {
            if t == &src[..t.len()] {
                return &[];
            }
            for ((r, a), b) in self.diff.iter_mut().zip(t).zip(src) {
                *r = a.wrapping_sub(*b);
            }
            &self.diff[..t.len()]
        } else {
            t
        };
        self.z.reset();
        assert_eq!(
            self.z
                .compress(data, &mut self.buf, FlushCompress::Finish)
                .unwrap(),
            Status::StreamEnd
        );
        &self.buf[..self.z.total_out() as usize]
    }
}
#[derive(Clone, Copy, Debug)]
struct Edge {
    from: usize,
    to: usize,
    cost: usize,
    src: usize,
}

// Arcs point from a destination to its required old block. The root has no outgoing arc.
fn minima(n: usize, edges: &[Edge]) -> Vec<usize> {
    let mut best = vec![usize::MAX; n];
    for (i, e) in edges.iter().enumerate() {
        let j = best[e.from];
        if j == usize::MAX || e.cost < edges[j].cost {
            best[e.from] = i;
        }
    }
    best
}
fn cycle(next: &[usize]) -> Vec<usize> {
    let mut tag = vec![usize::MAX; next.len()];
    for i in 0..next.len() {
        let mut j = i;
        while j < next.len() && tag[j] == usize::MAX {
            tag[j] = i;
            j = next[j];
        }
        if j < next.len() && tag[j] == i {
            let mut c = vec![j];
            let mut k = next[j];
            while k != j {
                c.push(k);
                k = next[k];
            }
            return c;
        }
    }
    vec![]
}
fn tree(n: usize, edges: &[Edge]) -> Vec<usize> {
    let mut best = minima(n, edges);
    let c = cycle(&best.iter().map(|&i| edges[i].to).collect::<Vec<_>>());
    if c.is_empty() {
        return best;
    }
    // Contract one cycle. Charge the incremental cost of escaping via each member.
    let mut map = vec![usize::MAX; n + 1];
    for &v in &c {
        map[v] = 0;
    }
    let mut m = 1;
    for x in &mut map {
        if *x == usize::MAX {
            *x = m;
            m += 1;
        }
    }
    let mut reduced = Vec::new();
    let mut original = Vec::new();
    for (i, e) in edges.iter().enumerate() {
        let (from, to) = (map[e.from], map[e.to]);
        if from == to {
            continue;
        }
        let cost = if from == 0 {
            e.cost - edges[best[e.from]].cost
        } else {
            e.cost
        };
        reduced.push(Edge {
            from,
            to,
            cost,
            src: e.src,
        });
        original.push(i);
    }
    for j in tree(m - 1, &reduced) {
        let i = original[j];
        best[edges[i].from] = i;
    }
    best
}

// Peel all acyclic consumers, then walk each remaining ring with one save.
fn schedule(next: &[usize]) -> Vec<(usize, bool)> {
    let n = next.len();
    let mut degree = vec![0; n + 1];
    for &v in next {
        degree[v] += 1;
    }
    let mut q: VecDeque<_> = (0..n).filter(|&i| degree[i] == 0).collect();
    let mut order = Vec::new();
    while let Some(i) = q.pop_front() {
        order.push((i, false));
        let j = next[i];
        degree[j] -= 1;
        if j < n && degree[j] == 0 {
            q.push_back(j);
        }
    }
    for i in 0..n {
        let mut j = i;
        while degree[j] > 0 {
            order.push((j, i == j));
            degree[j] = 0;
            j = next[j];
        }
    }
    order
}

fn generate(old: &[u8], target: &[u8], slots: bool) -> (Vec<u8>, usize, usize) {
    let n = target.len().div_ceil(B);
    let workers = if n > 256 { 4 } else { 1 };
    let edges: Vec<Edge> = std::thread::scope(|scope| {
        let handles: Vec<_> = (0..workers)
            .map(|worker| {
                scope.spawn(move || {
                    let mut edges = Vec::new();
                    let mut codec = Codec::new();
                    for (i, t) in target.chunks(B).enumerate().skip(worker).step_by(workers) {
                        let mut best = Edge {
                            from: i,
                            to: n,
                            cost: codec.encode(t, None).len(),
                            src: LIT,
                        };
                        if !slots {
                            edges.push(best);
                        }
                        for (j, s) in old.as_chunks::<B>().0.iter().enumerate() {
                            let e = Edge {
                                from: i,
                                to: if i == j || j >= n { n } else { j },
                                cost: codec.encode(t, Some(s)).len(),
                                src: j,
                            };
                            if !slots {
                                edges.push(e);
                            }
                            if e.cost < best.cost {
                                best = e;
                            }
                            if slots && best.cost == 0 {
                                break;
                            }
                        }
                        if slots {
                            edges.push(best);
                        }
                    }
                    edges
                })
            })
            .collect();
        handles
            .into_iter()
            .flat_map(|h| h.join().unwrap())
            .collect()
    });
    let mut codec = Codec::new();
    let cheapest = minima(n, &edges);
    let lower = 4 + 10 * n + cheapest.iter().map(|&i| edges[i].cost).sum::<usize>();
    let chosen = if slots { cheapest } else { tree(n, &edges) };
    let next: Vec<_> = chosen.iter().map(|&i| edges[i].to).collect();
    let mut patch = (target.len() as u32).to_le_bytes().to_vec();
    let mut saves = 0;
    for (i, save) in schedule(&next) {
        if save {
            assert!(slots);
            saves += 1;
        }
        let e = edges[chosen[i]];
        let t = &target[i * B..target.len().min((i + 1) * B)];
        let data = codec.encode(t, (e.src != LIT).then(|| &old[e.src * B..][..B]));
        assert_eq!(data.len(), e.cost);
        patch.extend(((i as u32) | if save { SAVE } else { 0 }).to_le_bytes());
        patch.extend((e.src as u32).to_le_bytes());
        patch.extend((data.len() as u16).to_le_bytes());
        patch.extend(data);
    }
    (patch, lower, saves)
}
fn install(old: &[u8], mut patch: &[u8]) -> Vec<u8> {
    let mut f = tempfile::tempfile().unwrap();
    f.write_all(old).unwrap();
    let tmp = tempfile::tempfile().unwrap();
    fn word(p: &mut &[u8]) -> usize {
        u32::from_le_bytes(p.split_off(..4).unwrap().try_into().unwrap()) as usize
    }
    let len = word(&mut patch);
    let growth = len.saturating_sub(old.len());
    assert!(growth <= len / 100);
    let mut written = vec![false; len.div_ceil(B)];
    let mut saved = None;
    let mut src = [0; B];
    let mut data = [0; B];
    for _ in 0..written.len() {
        let d = word(&mut patch);
        let i = d & !(SAVE as usize);
        assert!(!written[i]);
        let s = word(&mut patch);
        let size = u16::from_le_bytes(patch.split_off(..2).unwrap().try_into().unwrap()) as usize;
        let out = &mut data[..B.min(len - i * B)];
        if size == 0 {
            assert_ne!(s, LIT);
            out.fill(0);
        } else {
            let mut z = ZlibDecoder::new(patch.split_off(..size).unwrap());
            z.read_exact(out).unwrap();
            assert_eq!(z.read(&mut [0]).unwrap(), 0);
            assert_eq!(z.total_in(), size as u64);
        }
        if s != LIT {
            assert!(s * B < old.len());
            if written.get(s) == Some(&true) {
                assert_eq!(saved, Some(s));
                tmp.read_exact_at(&mut src, 0).unwrap();
            } else {
                read_block(&f, old.len(), s, &mut src);
            }
            for (v, w) in out.iter_mut().zip(&src) {
                *v = v.wrapping_add(*w);
            }
        }
        if d & SAVE as usize != 0 {
            assert!(growth + B <= len / 100);
            read_block(&f, old.len(), i, &mut src);
            tmp.write_all_at(&src, 0).unwrap();
            saved = Some(i);
        }
        f.write_all_at(out, (i * B) as u64).unwrap();
        written[i] = true;
    }
    assert!(patch.is_empty());
    f.set_len(len as u64).unwrap();
    let mut result = vec![0; len];
    f.read_exact_at(&mut result, 0).unwrap();
    result
}
fn read_block(f: &fs::File, len: usize, i: usize, buf: &mut [u8; B]) {
    let n = B.min(len.saturating_sub(i * B));
    buf[n..].fill(0);
    f.read_exact_at(&mut buf[..n], (i * B) as u64).unwrap();
}
fn main() {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let [a, b] = args.as_slice() else {
        panic!("usage: block_opt OLD NEW")
    };
    let old = fs::read(a).unwrap();
    let new = fs::read(b).unwrap();
    assert!(old.len().max(new.len()) < 1 << 31);
    let available = (new.len() / 100)
        .checked_sub(new.len().saturating_sub(old.len()))
        .unwrap();
    let mut padded = old.clone();
    padded.resize(old.len().next_multiple_of(B), 0);
    let (patch, lower, saves) = generate(&padded, &new, available >= B);
    assert_eq!(install(&old, &patch), new);
    println!("{} {} {}", lower, patch.len(), saves);
}

#[cfg(test)]
mod tests {
    use super::*;
    // For each write order independently minimize each still-readable source.
    fn brute(n: usize, edges: &[Edge], written: usize) -> usize {
        if written == (1 << n) - 1 {
            return 0;
        }
        (0..n)
            .filter(|&i| written & (1 << i) == 0)
            .map(|i| {
                let least = edges
                    .iter()
                    .filter(|e| e.from == i && written & (1 << e.to) == 0)
                    .map(|e| e.cost)
                    .min()
                    .unwrap();
                least + brute(n, edges, written | (1 << i))
            })
            .min()
            .unwrap()
    }
    #[test]
    fn all_orders() {
        let mut state = 555u32;
        for n in 2..=6 {
            for _ in 0..32 {
                let mut edges = Vec::new();
                for i in 0..n {
                    for j in 0..=n {
                        if i == j {
                            continue;
                        }
                        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
                        edges.push(Edge {
                            from: i,
                            to: j,
                            cost: (state >> 28) as usize,
                            src: j,
                        });
                    }
                }
                let picked = tree(n, &edges);
                let next: Vec<_> = picked.iter().map(|&i| edges[i].to).collect();
                assert!(cycle(&next).is_empty());
                assert_eq!(
                    picked.iter().map(|&i| edges[i].cost).sum::<usize>(),
                    brute(n, &edges, 0)
                );
            }
        }
    }
    #[test]
    fn two_rings_share_a_slot() {
        let old: Vec<_> = (0..100u8).flat_map(|b| [b; B]).collect();
        let mut target = old.clone();
        for (i, j) in [(0, 1), (1, 0), (2, 3), (3, 4), (4, 2)] {
            target[i * B..(i + 1) * B].copy_from_slice(&old[j * B..(j + 1) * B]);
        }
        let (p, lower, saves) = generate(&old, &target, true);
        assert_eq!((p.len(), lower, saves), (1004, 1004, 2));
        assert_eq!(install(&old, &p), target);
        let (p, lower, saves) = generate(&old[..5 * B], &target[..5 * B], false);
        assert!(p.len() > lower);
        assert_eq!(saves, 0);
        assert_eq!(install(&old[..5 * B], &p), target[..5 * B]);
    }
    #[test]
    fn partial_and_growth() {
        let old = vec![18; B + 3];
        let mut target = old.clone();
        target.extend([2; 20]);
        let mut padded = old.clone();
        padded.resize(2 * B, 0);
        let (p, _, _) = generate(&padded, &target, false);
        assert_eq!(install(&old, &p), target);
    }
}
