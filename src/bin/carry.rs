//! Recode a trusted V3 plan against its target. No source file or scratch simulation needed.
#[path = "../carry_codec.rs"]
mod carry_codec;
use carry_codec::Mode;
use std::{
    fs::File,
    io::{self, BufWriter, Read, Write},
    os::unix::fs::FileExt,
};

fn check(ok: bool) -> io::Result<()> {
    if !ok {
        return Err(io::ErrorKind::InvalidData.into());
    }
    Ok(())
}

fn var(input: &mut &[u8]) -> io::Result<i64> {
    let mut n = 0u32;
    for shift in (0..=28).step_by(7) {
        let mut byte = [0];
        input.read_exact(&mut byte)?;
        check(shift < 28 || byte[0] <= 15)?;
        n |= u32::from(byte[0] & 127) << shift;
        if byte[0] < 128 {
            return Ok(i64::from(n >> 1) ^ -i64::from(n & 1));
        }
    }
    Err(io::ErrorKind::InvalidData.into())
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    check(args.len() == 3)?;
    let target = File::open(&args[0])?;
    let recursive = args[1] == "chain";
    check(recursive || args[1] == "single")?;
    let mode = if recursive { Mode::Chain } else { Mode::Single };
    let mut out = BufWriter::new(File::create_new(&args[2])?);
    let mut input = io::stdin().lock();
    let mut h = [0; 12];
    input.read_exact(&mut h)?;
    let n = u32::from_le_bytes(h[..4].try_into().unwrap()) as usize;
    let count = u32::from_le_bytes(h[8..].try_into().unwrap()) as usize;
    check(target.metadata()?.len() == n as u64 && count == n.div_ceil(4096))?;
    h[11] |= if recursive { 128 } else { 64 };
    out.write_all(&h)?;
    let mut block = 0i64;
    for base in (0..count).step_by(64) {
        let mut prefix = vec![];
        let mut sizes = [0usize; 3];
        for size in &mut sizes {
            let start = prefix.len();
            loop {
                let mut b = [0];
                input.read_exact(&mut b)?;
                prefix.push(b[0]);
                check(prefix.len() - start <= 5)?;
                if b[0] < 128 {
                    break;
                }
            }
            *size = var(&mut &prefix[start..])? as usize;
        }
        let [m, d, l] = sizes;
        check(m <= 1 << 20 && d <= 262144 && l <= 262144 && d + l <= 262144)?;
        let mut data = vec![0; m + d + l];
        input.read_exact(&mut data)?;
        let (control, payload) = data.split_at_mut(m);
        let mut meta = &*control;
        let mut residual = payload[..d].iter_mut();
        let mut literal = l;
        let mut carry = 0i16;
        for _ in 0..64.min(count - base) {
            block += var(&mut meta)?;
            check((block as usize) < count)?;
            let offset = block as usize * 4096;
            let mut buf = [0; 4096];
            let len = 4096.min(n - offset);
            target.read_exact_at(&mut buf[..len], offset as u64)?;
            var(&mut meta)?;
            let mut pos = 0;
            for _ in 0..var(&mut meta)? {
                let part = var(&mut meta)?;
                let size = part.unsigned_abs() as usize;
                check(size > 0 && pos + size <= len)?;
                if part < 0 {
                    literal = literal
                        .checked_sub(size)
                        .ok_or(io::ErrorKind::InvalidData)?;
                } else {
                    var(&mut meta)?;
                    for &y in &buf[pos..pos + size] {
                        let r = residual.next().ok_or(io::ErrorKind::InvalidData)?;
                        let old = y.wrapping_sub(*r);
                        *r = r.wrapping_sub(carry as u8);
                        mode.decode(old, *r, &mut carry);
                    }
                }
                pos += size;
            }
            check(pos == len)?;
        }
        check(meta.is_empty() && residual.next().is_none() && literal == 0)?;
        out.write_all(&prefix)?;
        out.write_all(&data)?;
    }
    check(input.read(&mut [0])? == 0)?;
    out.flush()
}
