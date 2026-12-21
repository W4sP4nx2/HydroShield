//! A short-horizon river stage baseline. No warning or operational threshold for a public station.
use crate::calibrated::{Rain, predict};

#[derive(Clone, Copy, Debug)]
pub struct Point {
    pub offset: i32, // seconds from latest observation
    pub mm: i32,     // relative to the latest level for public series
}

pub struct Estimate {
    pub method: &'static str,
    pub trend: i32, // mm per interval
    pub forecast: [i32; 3],
}

// Use actual elapsed times. Infrequent event readings should neither count as extra
// hours of support nor dominate an hour of signal, so keep one point per half step.
fn history(points: &[Point], step: i32) -> Vec<Point> {
    let mut recent = Vec::<Point>::new();
    let end = points.last().unwrap().offset;
    for &point in points.iter().rev() {
        if end - point.offset > 6 * step {
            break;
        }
        if recent
            .last()
            .is_none_or(|next| next.offset - point.offset >= step / 2)
        {
            recent.push(point);
        }
    }
    recent
}

pub fn estimate(points: &[Point], step: i32, rain: &[Rain]) -> Option<Estimate> {
    let latest = points.last()?;
    let recent = history(points, step);
    if recent.len() < 4 || latest.offset - recent.last()?.offset < step * 3 {
        return None;
    }
    let mut slopes = Vec::new();
    for (i, p) in recent.iter().enumerate() {
        for earlier in &recent[i + 1..] {
            slopes.push(
                f64::from(p.mm - earlier.mm) * f64::from(step)
                    / f64::from(p.offset - earlier.offset),
            );
        }
    }
    slopes.sort_unstable_by(f64::total_cmp);
    let mid = slopes.len() / 2;
    let slope = (slopes[mid] + slopes[(slopes.len() - 1) / 2]) / 2.0;
    // Dampen each subsequent increment by 20%. Never use future observations for a fit.
    let forecast = [1.0, 1.8, 2.44].map(|factor| latest.mm + (slope * factor).round() as i32);
    let (forecast, method) = if step == 3600 {
        predict(points, rain).unwrap_or((forecast, "trend"))
    } else {
        (forecast, "demo")
    };
    Some(Estimate {
        method,
        trend: slope.round() as i32,
        forecast,
    })
}

// Compare one-step errors with holding the last level constant, on identical targets.
// Only use observations exactly one horizon apart. Skip gaps and off-grid targets.
pub fn backtest(points: &[Point], step: i32, rain: &[Rain]) -> [i64; 3] {
    let mut count = 0;
    let mut error = 0;
    let mut flat = 0;
    for (i, point) in points.iter().enumerate() {
        if let Ok(j) = points.binary_search_by_key(&(point.offset + step), |p| p.offset)
            && let Some(model) = estimate(&points[..=i], step, rain)
        {
            count += 1;
            error += i64::from((model.forecast[0] - points[j].mm).abs());
            flat += i64::from((point.mm - points[j].mm).abs());
        }
    }
    [count, error, flat]
}

#[cfg(test)]
mod tests {
    use super::*;

    fn line(slope: i32) -> Vec<Point> {
        (-10..=0)
            .map(|i| Point {
                offset: i * 3600,
                mm: 2000 + i * slope,
            })
            .collect()
    }

    #[test]
    fn rising_falling_flat_and_damping() {
        for slope in [-100, 0, 100] {
            let mut demo = line(slope);
            for p in &mut demo {
                p.offset /= 12;
            }
            let out = estimate(&demo, 300, &[]).unwrap();
            assert_eq!(out.trend, slope);
            assert_eq!(
                out.forecast,
                [
                    2000 + slope,
                    2000 + 18 * slope / 10,
                    2000 + 244 * slope / 100
                ]
            );
        }
    }

    #[test]
    fn short_runs_and_clustered_events_are_insufficient() {
        assert!(estimate(&[], 3600, &[]).is_none());
        assert!(estimate(&line(10)[..3], 3600, &[]).is_none());
        assert!(estimate(&line(10), 18000, &[]).is_none());
    }

    #[test]
    fn interior_spike_does_not_control_slope() {
        let mut input = line(8);
        input[8].mm += 500;
        assert_eq!(estimate(&input, 3600, &[]).unwrap().trend, 8);
    }

    #[test]
    fn held_out_last_target_does_not_affect_its_prediction() {
        let mut points = line(10);
        assert_eq!(backtest(&points, 3600, &[]), [7, 7, 70]);
        points[10].mm += 90;
        assert_eq!(backtest(&points, 3600, &[]), [7, 97, 160]);
    }
}
