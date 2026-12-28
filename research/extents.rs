// Compiled alongside the frozen V3 decoder in the isolated directory trial.
use std::cell::{Cell, RefCell};
use std::io::{Seek, SeekFrom};

struct Extent {
    id: u64,
    start: u64,
    before: u64,
    after: u64,
}

struct Extents {
    parts: Vec<Extent>,
    handles: RefCell<Vec<(u64, File)>>,
    old: u64,
    new: u64,
    limit: u64,
    cross: Cell<u64>,
}

impl Extents {
    // Bound open handles even when one stream spans thousands of files.
    fn with_file(&self, id: u64, op: impl FnOnce(&File) -> io::Result<()>) -> io::Result<()> {
        const MAX_OPEN: usize = 16;
        let mut handles = self.handles.borrow_mut();
        if let Some(i) = handles.iter().position(|(key, _)| *key == id) {
            handles[..=i].rotate_right(1);
        } else {
            if handles.len() == MAX_OPEN {
                handles.pop();
            }
            let file = File::options()
                .read(true)
                .write(true)
                .open(id.to_string())?;
            handles.insert(0, (id, file));
        }
        op(&handles[0].1)
    }

    fn at(&self, offset: u64) -> &Extent {
        &self.parts[self.parts.partition_point(|x| x.start <= offset) - 1]
    }

    fn record(&self, dest: u64, src: u64, len: u64) {
        let a = self.at(src);
        let b = self.at(dest);
        if a.start != b.start {
            let real = len
                .min(a.before.saturating_sub(src - a.start))
                .min(b.after.saturating_sub(dest - b.start));
            self.cross.set(self.cross.get() + real);
        }
    }

    // V3 splits both sources and destinations at block boundaries.
    fn read_exact_at(&self, out: &mut [u8], off: u64) -> io::Result<()> {
        let e = self.at(off);
        let local = off - e.start;
        let n = e.before.saturating_sub(local).min(out.len() as u64) as usize;
        out[n..].fill(0);
        self.with_file(e.id, |file| file.read_exact_at(&mut out[..n], local))
    }

    fn write_all_at(&self, bytes: &[u8], off: u64) -> io::Result<()> {
        let e = self.at(off);
        let local = off - e.start;
        let n = e.after.saturating_sub(local).min(bytes.len() as u64) as usize;
        check(bytes[n..].iter().all(|x| *x == 0))?;
        self.with_file(e.id, |file| file.write_all_at(&bytes[..n], local))
    }

    fn set_len(&self, n: u64) -> io::Result<()> {
        check(n == self.new)?;
        for e in &self.parts {
            if e.before != e.after {
                self.with_file(e.id, |file| file.set_len(e.after))?;
            }
        }
        Ok(())
    }
}

// stdin contains numeric descriptors derived from the transmitted manifest.
// Files here are disposable stand-ins with numeric names, never original paths.
fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let mut fields = input.split_whitespace();
    let mut number = || {
        fields
            .next()
            .and_then(|s| s.parse::<u64>().ok())
            .ok_or_else(bad)
    };
    let limit = number()?;
    let mut patch = File::open(std::env::args_os().nth(1).ok_or_else(bad)?)?;
    patch.seek(SeekFrom::Start(number()?))?;
    let scratch = tempfile::tempfile()?;
    let mut peak = 0;
    let mut cross = 0;
    let mut growth = 0;
    let mut groups = vec![];
    for _ in 0..number()? {
        let len = number()?;
        let padded = number()? == 1;
        let count = number()?;
        check(count > 0 && (padded || count == 1))?;
        let mut parts = vec![];
        let mut start = 0;
        for _ in 0..count {
            let id = number()?;
            let before = std::fs::metadata(id.to_string())?.len();
            let after = number()?;
            growth += after.saturating_sub(before);
            parts.push(Extent {
                id,
                start,
                before,
                after,
            });
            start += before.max(after).next_multiple_of(B as u64);
        }
        let (old, new) = if padded {
            (start, start)
        } else {
            (parts[0].before, parts[0].after)
        };
        groups.push((parts, old, new, len));
    }
    let remaining = limit.checked_sub(growth).ok_or_else(bad)?;
    for (parts, old, new, len) in groups {
        let map = Extents {
            parts,
            handles: RefCell::new(Vec::new()),
            old,
            new,
            limit: remaining,
            cross: Cell::new(0),
        };
        scratch.set_len(0)?;
        let reader = BufReader::new((&mut patch).take(len));
        let mut decoder = XzDecoder::new_stream(reader, Stream::new_lzma_decoder(16 << 20)?);
        install(&mut decoder, &map, &scratch)?;
        check(
            decoder.get_mut().fill_buf()?.is_empty() && decoder.get_ref().get_ref().limit() == 0,
        )?;
        peak = peak.max(scratch.metadata()?.len());
        cross += map.cross.get();
    }
    check(patch.read(&mut [0])? == 0)?;
    println!("{growth} {peak} {cross}");
    Ok(())
}
