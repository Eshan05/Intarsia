//! Experimental V3 installer. Trusted local fixtures only. Errors can leave partial writes.
use std::{
    fs::File,
    io::{self, BufRead, BufReader, Read},
    os::unix::fs::FileExt,
};
use xz2::{bufread::XzDecoder, stream::Stream};
const B: usize = 4096;
const GROUP: usize = 64;
fn bad() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid V3 stream")
}
fn check(ok: bool) -> io::Result<()> {
    if ok { Ok(()) } else { Err(bad()) }
}
fn var(r: &mut impl Read) -> io::Result<i64> {
    let mut v = 0u32;
    for shift in (0..=28).step_by(7) {
        let mut x = [0];
        r.read_exact(&mut x)?;
        let b = x[0];
        check(shift != 28 || b <= 15)?;
        v |= ((b & 127) as u32) << shift;
        if b < 128 {
            return Ok(((v >> 1) as i64) ^ -((v & 1) as i64));
        }
    }
    Err(bad())
}
fn old_bytes(f: &File, old: u64, off: u64, buf: &mut [u8]) -> io::Result<()> {
    let n = old.saturating_sub(off).min(buf.len() as u64) as usize;
    buf[n..].fill(0);
    f.read_exact_at(&mut buf[..n], off)
}
fn install(r: &mut impl Read, f: &File, tmp: &File) -> io::Result<()> {
    let old = f.metadata()?.len();
    let mut h = [0; 4];
    let mut field = || -> io::Result<u64> {
        r.read_exact(&mut h)?;
        Ok(u32::from_le_bytes(h) as u64)
    };
    let n = field()?;
    let cap = field()?;
    let count = field()? as usize;
    check(count == n.div_ceil(B as u64) as usize && cap + n.saturating_sub(old) <= n / 100)?;
    let mut written = vec![false; count];
    let mut saved = vec![false; (cap / B as u64) as usize];
    let mut k = 0i64;
    let mut out = [0u8; B];
    let mut src = [0u8; B];
    for base in (0..count).step_by(GROUP) {
        let (m, d, l) = (var(r)? as usize, var(r)? as usize, var(r)? as usize);
        check(m <= GROUP * B * 4 && d <= GROUP * B && l <= GROUP * B && d + l <= GROUP * B)?;
        let mut group = vec![0; m + d + l];
        r.read_exact(&mut group)?;
        let (mut meta, data) = group.split_at(m);
        let (mut diff, mut lit) = data.split_at(d);
        for _ in 0..GROUP.min(count - base) {
            k += var(&mut meta)?;
            let index = k as usize;
            check(index < count && !written[index])?;
            let dest = index * B;
            let slot = var(&mut meta)?;
            let parts = var(&mut meta)?;
            check(slot >= -1 && slot < saved.len() as i64 && (1..=B as i64).contains(&parts))?;
            let mut source = dest as i64;
            let mut pos = 0;
            for _ in 0..parts {
                let len = var(&mut meta)?;
                let size = len.unsigned_abs() as usize;
                check(size > 0 && pos + size <= B)?;
                let bytes = &mut out[pos..pos + size];
                if len < 0 {
                    lit.read_exact(bytes)?
                } else {
                    let off = source + var(&mut meta)?;
                    source = off + len;
                    if off >= 0 {
                        let block = off as usize / B;
                        check(
                            off as usize % B + size <= B
                                && !written.get(block).copied().unwrap_or(false),
                        )?;
                        old_bytes(f, old, off as u64, &mut src[..size])?;
                    } else {
                        check(off <= -2)?;
                        let addr = (-2 - off) as usize;
                        check(addr % B + size <= B && saved.get(addr / B) == Some(&true))?;
                        tmp.read_exact_at(&mut src[..size], addr as u64)?;
                    }
                    diff.read_exact(bytes)?;
                    for (x, y) in bytes.iter_mut().zip(&src) {
                        *x = x.wrapping_add(*y)
                    }
                }
                pos += size;
            }
            check(pos == B.min(n as usize - dest))?;
            if slot >= 0 {
                old_bytes(f, old, dest as u64, &mut src)?;
                tmp.write_all_at(&src, slot as u64 * B as u64)?;
                saved[slot as usize] = true;
            }
            f.write_all_at(&out[..pos], dest as u64)?;
            written[index] = true;
        }
        check(meta.is_empty() && diff.is_empty() && lit.is_empty())?;
    }
    check(r.read(&mut [0])? == 0 && tmp.metadata()?.len() <= cap)?;
    f.set_len(n)
}
fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let [cmd, old, patch, expected] = args.as_slice() else {
        return Err(usage());
    };
    if cmd != "verify" {
        return Err(usage());
    }
    let mut original = File::open(old)?;
    let mut target = File::open(expected)?;
    let input = BufReader::new(File::open(patch)?);
    let mut stream = XzDecoder::new_stream(input, Stream::new_lzma_decoder(16 << 20)?);
    // Provision an isolated stand-in for the installed file before the trial.
    let mut work = tempfile::tempfile()?;
    let scratch = tempfile::tempfile()?;
    let old_len = io::copy(&mut original, &mut work)?;
    install(&mut stream, &work, &scratch)?;
    check(stream.get_mut().fill_buf()?.is_empty())?;
    let n = work.metadata()?.len();
    let mut actual = [0; 65536];
    let mut want = [0; 65536];
    if target.metadata()?.len() != n {
        return Err(io::Error::other("target length mismatch"));
    }
    for offset in (0..n).step_by(actual.len()) {
        let len = (n - offset).min(actual.len() as u64) as usize;
        work.read_exact_at(&mut actual[..len], offset)?;
        target.read_exact(&mut want[..len])?;
        if actual[..len] != want[..len] {
            return Err(io::Error::other(format!(
                "target mismatch in chunk starting at {offset}"
            )));
        }
    }
    println!(
        "verified {n} bytes, scratch {}, growth {}, budget {}",
        scratch.metadata()?.len(),
        n.saturating_sub(old_len),
        n / 100
    );
    Ok(())
}
fn usage() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidInput,
        "usage: intarsia verify OLD PATCH EXPECTED",
    )
}
#[cfg(test)]
mod tests {
    use super::*;
    fn trial(n: u32, cap: u32, body: &[u8]) -> io::Result<Vec<u8>> {
        let f = tempfile::tempfile()?;
        f.set_len(n.into())?;
        let mut data = Vec::new();
        for field in [n, cap, n.div_ceil(B as u32)] {
            data.extend(field.to_le_bytes());
        }
        data.extend(body);
        install(&mut data.as_slice(), &f, &tempfile::tempfile()?)?;
        let mut out = Vec::new();
        (&f).read_to_end(&mut out)?;
        Ok(out)
    }
    #[test]
    fn literal() {
        assert_eq!(trial(1, 0, &[8, 0, 2, 0, 1, 2, 1, 42]).unwrap(), [42]);
    }
    #[test]
    fn over_budget() {
        assert_eq!(
            trial(1, 1, &[8, 0, 2, 0, 1, 2, 1, 42]).unwrap_err().kind(),
            io::ErrorKind::InvalidData
        );
    }
    #[test]
    fn truncated() {
        assert!(trial(1, 0, &[8, 0, 2, 0, 1, 2, 1]).is_err());
    }
    #[test]
    fn unsaved_slot() {
        assert!(trial(1, 0, &[10, 2, 0, 0, 1, 2, 2, 3, 42]).is_err());
    }
    #[test]
    fn invalid_varint() {
        assert!(var(&mut [255u8; 5].as_slice()).is_err());
    }
    #[test]
    fn extra_bytes() {
        assert!(trial(1, 0, &[8, 0, 2, 0, 1, 2, 1, 42, 0]).is_err());
    }
}
