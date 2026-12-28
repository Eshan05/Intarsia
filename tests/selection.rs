use std::{fs, path::Path, process::Command};

fn plan(dir: &Path, mode: &str) -> (Vec<u8>, String) {
    let mut command = Command::new(env!("CARGO_BIN_EXE_plan"));
    command.current_dir(dir).args(["matches", "new", mode]);
    if mode != "default" {
        command.arg(mode);
    }
    let result = command.output().unwrap();
    assert!(result.status.success(), "{:?}", result.stderr);
    (
        fs::read(dir.join(mode)).unwrap(),
        String::from_utf8(result.stdout).unwrap().trim().to_owned(),
    )
}

#[test]
fn selector_emits_the_announced_candidate_and_default_stays_weighted() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    // A right shift needs old blocks after a forward traversal overwrites them.
    let size = 4096_u32 * 8;
    let mut records = size.to_le_bytes().repeat(2);
    let mut target = Vec::new();
    for k in 0_i32..8 {
        let src = (k - 1).max(0) * 4096;
        records.extend(src.to_le_bytes());
        records.extend(4096_u16.to_le_bytes());
        records.extend([0; 4096]);
        target.extend((0..4096).map(|j| ((j + src / 4096) % 251) as u8));
    }
    fs::write(dir.join("matches"), records).unwrap();
    fs::write(dir.join("new"), target).unwrap();
    let (raw, selected) = plan(dir, "adaptive");
    assert_eq!(plan(dir, "default").0, plan(dir, "weighted").0);
    let candidates = ["forward", "reverse", "w1", "w16"].map(|name| {
        let bytes = plan(dir, name).0;
        let mut z = flate2::write::ZlibEncoder::new(Vec::new(), flate2::Compression::fast());
        std::io::Write::write_all(&mut z, &bytes).unwrap();
        (name, bytes, z.finish().unwrap().len())
    });
    let (_, expected, score) = candidates.iter().find(|c| c.0 == selected).unwrap();
    assert_eq!(expected, &raw);
    assert!(candidates.iter().all(|c| c.2 >= *score));
    assert_ne!(candidates[0].1, candidates[1].1);
}

#[test]
fn adaptive_emits_the_two_best_distinct_sequences_when_available() {
    for blocks in [1, 3, 19] {
        let tmp = tempfile::tempdir().unwrap();
        let dir = tmp.path();
        let size = 4096_u32 * blocks;
        let mut records = size.to_le_bytes().repeat(2);
        let mut target = Vec::new();
        for k in 0..blocks {
            // Adjacent reads and equal source/destination blocks exercise
            // duplicate schedules, including the single-order case.
            let src = if blocks == 19 { (k + 1) % blocks } else { k };
            records.extend((src * 4096).to_le_bytes());
            records.extend(4096_u16.to_le_bytes());
            records.extend([0; 4096]);
            target.extend([src as u8; 4096]);
        }
        fs::write(dir.join("matches"), records).unwrap();
        fs::write(dir.join("new"), target).unwrap();
        let mut expected = Vec::new();
        for name in ["w1", "w16", "forward", "reverse"] {
            let bytes = plan(dir, name).0;
            if expected.iter().any(|(_, stream, _)| stream == &bytes) {
                continue;
            }
            let mut z = flate2::write::ZlibEncoder::new(Vec::new(), flate2::Compression::fast());
            std::io::Write::write_all(&mut z, &bytes).unwrap();
            expected.push((name, bytes, z.finish().unwrap().len()));
        }
        expected.sort_by_key(|x| x.2);
        expected.truncate(2);
        let result = Command::new(env!("CARGO_BIN_EXE_plan"))
            .current_dir(dir)
            .args(["matches", "new", "first", "adaptive", "second"])
            .output()
            .unwrap();
        assert!(result.status.success(), "{:?}", result.stderr);
        let names = String::from_utf8(result.stdout).unwrap();
        assert_eq!(
            names.lines().collect::<Vec<_>>(),
            expected.iter().map(|x| x.0).collect::<Vec<_>>()
        );
        assert_eq!(fs::read(dir.join("first")).unwrap(), expected[0].1);
        assert_eq!(plan(dir, "adaptive").0, expected[0].1);
        if blocks == 1 {
            assert!(!dir.join("second").exists());
        } else {
            assert_eq!(fs::read(dir.join("second")).unwrap(), expected[1].1);
        }
    }
}
