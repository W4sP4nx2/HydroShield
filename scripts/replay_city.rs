//! Batch evaluator, linked to the actual local monitor. No network, labels or service writes.
#![allow(dead_code)]
#[path = "../src/river-rs/src/calibrated.rs"]
mod calibrated;
#[path = "../src/river-rs/src/forecast.rs"]
mod forecast;
#[path = "../src/river-rs/src/weights.rs"]
mod weights;

fn main() {
    use forecast::{Point, estimate};
    use std::io::{self, BufRead, Write};
    let mut out = io::BufWriter::new(io::stdout().lock());
    for row in io::stdin().lock().lines() {
        let row = row.unwrap();
        let levels: Vec<_> = row
            .split_ascii_whitespace()
            .map(|s| s.parse::<i32>().unwrap())
            .collect();
        assert_eq!(levels.len(), 7);
        let points: Vec<_> = levels
            .iter()
            .enumerate()
            .map(|(i, &mm)| {
                assert!((-100_000..=100_000).contains(&mm));
                Point {
                    offset: (i as i32 - 6) * 300,
                    mm,
                }
            })
            .collect();
        let [a, b, c] = estimate(&points, 300, &[]).unwrap().forecast;
        writeln!(out, "{a} {b} {c}").unwrap();
    }
}
