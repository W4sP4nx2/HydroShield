//! Bounded, offline river monitor. The parent supplies a validated public trace and its age.
//! This process has no network, credentials, case IDs or access to the replay protocol.
mod calibrated;
mod energy;
mod forecast;
mod weights;
use calibrated::{Rain, parse_rain, totals};
use forecast::{Point, backtest, estimate};
use std::io::{self, BufRead, Read, Write};

const FRAME: u64 = 16_384;
const MAX_POINTS: usize = 512;
const HOUR: i32 = 3600;
const BAND: i32 = 2400; // only the synthetic exercise

fn parse(text: &str) -> Result<i32, ()> {
    text.parse().map_err(|_| ())
}

fn trace<'a>(fields: impl Iterator<Item = &'a str>) -> Result<Vec<Point>, ()> {
    let mut points = Vec::<Point>::new();
    for field in fields {
        let (x, y) = field.split_once(':').ok_or(())?;
        let point = Point {
            offset: parse(x)?,
            mm: parse(y)?,
        };
        if points.len() >= MAX_POINTS
            || !(-172800..=0).contains(&point.offset)
            || !(-200_000..=200_000).contains(&point.mm)
            || points.last().is_some_and(|p| p.offset >= point.offset)
        {
            return Err(());
        }
        points.push(point);
    }
    if !matches!(points.last(), Some(Point { offset: 0, mm: 0 })) {
        return Err(());
    }
    Ok(points)
}

fn synthetic(tick: i32, gap: bool) -> Vec<Point> {
    (-17..=0)
        .filter(|i| !gap || *i != -1)
        .map(|i| {
            let phase = f64::from((tick + i).rem_euclid(48)) * std::f64::consts::TAU / 48.0;
            Point {
                offset: i * 300,
                mm: 2240 + (430.0 * phase.sin()).round() as i32,
            }
        })
        .collect()
}

fn snapshot(points: &[Point], rain: &[Rain], age: i32, demo: bool) -> String {
    let step = if demo { 300 } else { HOUR };
    let start = points
        .windows(2)
        .rposition(|p| p[1].offset - p[0].offset > step + step / 4)
        .map_or(0, |i| i + 1);
    let run = &points[start..];
    let model = estimate(run, step, rain);
    let status = if age >= 2 * step {
        "stale"
    } else if model.is_some() {
        "ready"
    } else if start > 0 {
        "gap"
    } else {
        "warming"
    };
    let path: Vec<_> = points.iter().map(|p| [p.offset, p.mm]).collect();
    let score = backtest(run, step, rain);
    let rain_6h =
        totals(rain, 0).map_or_else(|| "null".to_owned(), |r| r.iter().sum::<i32>().to_string());
    let mut method = "none";
    let mut projection = String::from("null");
    let mut trend = String::from("null");
    let mut crossing = String::from("null");
    if status == "ready"
        && let Some(fit) = model
    {
        method = fit.method;
        projection = format!("{:?}", fit.forecast);
        trend = fit.trend.to_string();
        if demo {
            let latest = points.last().unwrap().mm;
            if let Some(i) = std::iter::once(&latest)
                .chain(&fit.forecast)
                .position(|v| *v >= BAND)
            {
                crossing = i.to_string();
            }
        }
    }
    format!(
        r#"{{"version":2,"method":"{method}","rain_6h":{rain_6h},"status":"{status}","step":{step},"age":{age},"history":{path:?},"trend":{trend},"forecast":{projection},"crossing":{crossing},"scores":{score:?}}}"#
    )
}

#[derive(Default)]
struct Monitor {
    rain: Vec<Rain>,
    points: Vec<Point>,
    age: i32,
}

impl Monitor {
    fn update(&mut self, line: &str) -> Result<String, ()> {
        let mut fields = line.split_ascii_whitespace();
        let command = fields.next().ok_or(())?;
        let value = parse(fields.next().ok_or(())?)?;
        if !(0..=10_000_000).contains(&value) {
            return Err(());
        }
        match command {
            "ENERGY" => return energy::assess(value, fields),
            "LOAD" => {
                self.points.clear();
                self.rain.clear();
                let parts: Vec<_> = fields.collect();
                let split = parts
                    .iter()
                    .position(|v| *v == "RAIN")
                    .unwrap_or(parts.len());
                self.points = trace(parts[..split].iter().copied())?;
                if split < parts.len() {
                    self.rain = parse_rain(parts[split + 1..].iter().copied())?;
                }
                self.age = value;
            }
            "AGE" if !self.points.is_empty() && value >= self.age && fields.next().is_none() => {
                self.age = value
            }
            "DEMO" | "GAP" if fields.next().is_none() => {
                return Ok(snapshot(&synthetic(value, command == "GAP"), &[], 0, true));
            }
            _ => return Err(()),
        }
        Ok(snapshot(&self.points, &self.rain, self.age, false))
    }
}

fn main() -> io::Result<()> {
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    let mut monitor = Monitor::default();
    loop {
        let mut frame = Vec::new();
        let n = (&mut input).take(FRAME + 1).read_until(b'\n', &mut frame)?;
        if n == 0 {
            return Ok(());
        }
        if n as u64 > FRAME || !frame.ends_with(b"\n") {
            return Err(io::ErrorKind::InvalidData.into());
        }
        let reply = std::str::from_utf8(&frame)
            .map_err(|_| ())
            .and_then(|line| monitor.update(line));
        match reply {
            Ok(text) => writeln!(output, "{text}")?,
            Err(_) => {
                monitor = Monitor::default();
                writeln!(output, r#"{{"error":"invalid"}}"#)?;
            }
        }
        output.flush()?;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const LOAD: &str = "LOAD 15 -10800:-60 -7200:-40 -3600:-20 0:0";
    #[test]
    fn valid_trace_ages_without_new_measurements() {
        let mut monitor = Monitor::default();
        let s = monitor.update(LOAD).unwrap();
        assert!(s.contains(r#""forecast":[18, 34, 48]"#));
        assert!(s.contains(r#""crossing":null"#));
        assert!(monitor.update("AGE 7199").unwrap().contains("ready"));
        let s = monitor.update("AGE 7200").unwrap();
        assert!(s.contains("stale") && s.contains(r#""forecast":null"#));
        assert!(monitor.update("AGE 4").is_err());
    }
    #[test]
    fn gaps_require_new_contiguous_support() {
        let mut m = Monitor::default();
        assert!(
            m.update("LOAD 0 -18000:-50 -14400:-40 -10800:-30 -7200:-20 0:0")
                .unwrap()
                .contains("gap")
        );
        assert!(
            m.update("LOAD 0 -28800:-70 -10800:-30 -7200:-20 -3600:-10 0:0")
                .unwrap()
                .contains("ready")
        );
    }
    #[test]
    fn malformed_negative_age_duplicate_future_and_bad_anchor_rejected() {
        for input in [
            "",
            "AGE 0",
            "LOAD 0",
            "LOAD 0 0:1",
            "LOAD 0 0:0 0:0",
            "LOAD 0 4:2 0:0",
            "LOAD -1 0:0",
            "LOAD 0 -1:2147483647 0:0",
            "DEMO 1 extra",
            "LOAD 0 -1:0 -2:4 0:0",
        ] {
            assert!(Monitor::default().update(input).is_err());
        }
    }
    #[test]
    fn demo_never_changes_observed_stream() {
        let mut m = Monitor::default();
        m.update(LOAD).unwrap();
        assert!(m.update("DEMO 2").unwrap().contains(r#""crossing":1"#));
        assert!(m.update("GAP 2").unwrap().contains(r#""forecast":null"#));
        assert!(m.update("AGE 30").unwrap().contains(r#""trend":20"#));
    }
}
