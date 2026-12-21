//! Direct forecasts for Savages Crossing. Deltas use mm, RAIN uses hundredths of a mm.
use crate::forecast::Point;
use crate::weights::*;

const HOUR: i32 = 3600;

#[derive(Clone, Copy, Debug)]
pub struct Rain {
    pub end: i32,
    pub amount: i32,
}

pub fn parse_rain<'a>(items: impl Iterator<Item = &'a str>) -> Result<Vec<Rain>, ()> {
    let mut rows = Vec::<Rain>::new();
    for item in items {
        let (at, value) = item.split_once(':').ok_or(())?;
        let end = at.parse().map_err(|_| ())?;
        let amount = value.parse().map_err(|_| ())?;
        if !(-172800..=0).contains(&end)
            || !(0..=50000).contains(&amount)
            || rows.len() >= 48
            || rows
                .last()
                .is_some_and(|prev| end <= prev.end || (end - prev.end) % HOUR != 0)
        {
            return Err(());
        }
        rows.push(Rain { end, amount });
    }
    if rows.is_empty() {
        return Err(());
    }
    Ok(rows)
}

// No later rainfall, including for backtests of prefixes within a larger snapshot.
pub fn totals(rain: &[Rain], origin: i32) -> Option<[i32; 3]> {
    let n = rain.partition_point(|p| p.end <= origin);
    let r = &rain[n.checked_sub(6)?..n];
    if origin - r[5].end >= HOUR || r[5].end - r[0].end != 5 * HOUR {
        return None;
    }
    Some([
        r[5].amount,
        r[4].amount + r[3].amount,
        r[2].amount + r[1].amount + r[0].amount,
    ])
}

pub fn predict(points: &[Point], rain: &[Rain]) -> Option<([i32; 3], &'static str)> {
    let latest = *points.last()?;
    let lag = |h| {
        points
            .binary_search_by_key(&(latest.offset - h * HOUR), |p| p.offset)
            .ok()
            .map(|i| points[i].mm)
    };
    let (a, b, c) = (lag(1)?, lag(2)?, lag(3)?);
    let change = [latest.mm - a, a - b, b - c];
    let mut x = [0.; 6];
    for (i, v) in change.iter().enumerate() {
        x[i] = f64::from(*v);
    }
    let moving = change.iter().any(|d| d.abs() > SPLIT);
    let (weights, method): (&[[f64; 3]], _) = if let Some(t) = totals(rain, latest.offset) {
        for (i, v) in t.iter().enumerate() {
            x[3 + i] = f64::from(*v) / 100.;
        }
        (if moving { &MOVING_RAIN } else { &QUIET_RAIN }, "rain")
    } else {
        (if moving { &MOVING_LEVEL } else { &QUIET_LEVEL }, "level")
    };
    let path = [0, 1, 2].map(|j| {
        let delta = weights.iter().zip(x).map(|(w, v)| w[j] * v).sum::<f64>();
        latest.mm + delta.round() as i32
    });
    Some((path, method))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn line() -> Vec<Point> {
        (-3..=0)
            .map(|h| Point {
                offset: h * HOUR,
                mm: h * 10,
            })
            .collect()
    }
    #[test]
    fn rain_changes_estimate_and_future_storm_is_excluded() {
        let mut r: Vec<_> = (-5..=0)
            .map(|i| Rain {
                end: i * HOUR,
                amount: 100,
            })
            .collect();
        let first = predict(&line(), &r).unwrap();
        assert_eq!(first.1, "rain");
        r.push(Rain {
            end: HOUR,
            amount: 9900,
        });
        assert_eq!(first, predict(&line(), &r).unwrap());
        r[5].amount = 1000;
        assert_ne!(first.0, predict(&line(), &r).unwrap().0);
        r.remove(2);
        assert_eq!(predict(&line(), &r).unwrap().1, "level");
    }
    #[test]
    fn changing_and_quiet_levels_and_missing_hour() {
        let mut x = line();
        assert_eq!(predict(&x, &[]).unwrap().0, [9, 17, 24]);
        for p in &mut x {
            p.mm = 0;
        }
        assert_eq!(predict(&x, &[]).unwrap().0, [0; 3]);
        x[0].offset += 1;
        assert!(predict(&x, &[]).is_none());
    }
    #[test]
    fn reject_future_duplicate_unaligned_and_unphysical_rain() {
        for line in ["", "1:1", "-1:3 0:3", "-3600:0 -3600:1", "0:50001", "0:-1"] {
            assert!(parse_rain(line.split_whitespace()).is_err());
        }
    }
}
