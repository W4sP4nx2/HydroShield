//! Batch adapter to the production evaluator, compiled offline for historical review only.
#[allow(dead_code)]
#[path = "regional_warning.rs"]
mod rules;

use std::io::{self, BufRead, Write};

fn replay(input: impl BufRead, mut out: impl Write) -> Result<(), &'static str> {
    let mut last: [Option<i64>; 2] = [None; 2];
    for line in input.lines() {
        let line = line.map_err(|_| "read")?;
        if line == "-" {
            last = [None; 2];
            continue;
        }
        let inputs: Vec<i64> = line
            .split_ascii_whitespace()
            .map(str::parse)
            .collect::<Result<_, _>>()
            .map_err(|_| "number")?;
        let [stage, band, cadence]: [i64; 3] = inputs.try_into().map_err(|_| "shape")?;
        // No rainfall observation. A record after a gap cannot borrow either lag across it.
        let [prev, older] = last;
        let signal = rules::evaluate([
            0,
            1,
            stage,
            band,
            -1,
            1,
            0,
            cadence,
            prev.map_or(0, |_| cadence),
            prev.unwrap_or(0),
            older.map_or(0, |_| cadence),
            older.unwrap_or(0),
        ])
        .ok_or("bounds")?;
        writeln!(out, "{}", signal.river).map_err(|_| "write")?;
        last = [Some(stage), prev];
    }
    Ok(())
}

fn main() -> Result<(), &'static str> {
    replay(io::stdin().lock(), io::stdout().lock())
}

#[cfg(test)]
mod tests {
    use super::replay;
    #[test]
    fn never_bridge_missing_slots() {
        let mut out = vec![];
        replay(
            &b"3400 3700 3600\n3500 3700 3600\n-\n3600 3700 3600\n3700 3700 3600\n"[..],
            &mut out,
        )
        .unwrap();
        assert_eq!(out, b"observe\nobserve\nobserve\nreached\n");
    }
    #[test]
    fn reports_rise_before_reference() {
        let mut out = vec![];
        replay(
            &b"3400 3700 3600\n3500 3700 3600\n3600 3700 3600\n"[..],
            &mut out,
        )
        .unwrap();
        assert_eq!(out, b"observe\nobserve\nrising\n");
    }
    #[test]
    fn refuses_bad_inputs() {
        for sample in ["x", "1000 1000", "1800 2000 0", "32000 4000 300"] {
            assert!(replay(sample.as_bytes(), Vec::new()).is_err());
        }
    }
}
