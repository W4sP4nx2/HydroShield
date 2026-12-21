//! Local research cues only. No geography transfer from the Queensland model.
//! Integers: stage and reference in mm, one-hour rain in hundredths of mm, time in seconds.
use std::io::{self, Read};

#[derive(Debug, PartialEq)]
pub(crate) struct Signals {
    pub(crate) river: &'static str,
    rain: &'static str,
    rate: Option<i64>,
}

pub(crate) fn evaluate(
    [
        age,
        ttl,
        stage,
        band,
        rain_age,
        rain_ttl,
        rain,
        cadence,
        dt1,
        v1,
        dt2,
        v2,
    ]: [i64; 12],
) -> Option<Signals> {
    if !(1..=10800).contains(&ttl)
        || !(1..=10800).contains(&rain_ttl)
        || !matches!(cadence, 300 | 600 | 3600)
        || ![stage, v1, v2].iter().all(|x| (-5000..=30000).contains(x))
        || !(0..=50000).contains(&rain)
        || !(100..=30000).contains(&band)
    {
        return None;
    }
    let valid = (0..ttl).contains(&age);
    let continuous = [dt1, dt2]
        .iter()
        .all(|x| (cadence / 2..=cadence * 3 / 2).contains(x));
    let rate = (valid && continuous).then(|| (stage - v2) * 3600 / (dt1 + dt2));
    let river = if !valid {
        "hold"
    } else if stage >= band {
        "reached"
    } else if band - stage <= 300 && stage > v1 && v1 > v2 && rate.is_some_and(|v| v >= 100) {
        "rising"
    } else {
        "observe"
    };
    let rain = if !(0..rain_ttl).contains(&rain_age) {
        "hold"
    } else if rain >= 2000 {
        "heavy"
    } else {
        "observe"
    };
    Some(Signals { river, rain, rate })
}

fn main() {
    let mut text = String::new();
    io::stdin().take(2048).read_to_string(&mut text).unwrap();
    let input: Result<Vec<i64>, _> = text.split_whitespace().map(str::parse).collect();
    let signal = input
        .ok()
        .and_then(|v| v.try_into().ok())
        .and_then(evaluate);
    let Some(Signals { river, rain, rate }) = signal else {
        std::process::exit(2)
    };
    println!(
        "{} {} {}",
        river,
        rain,
        rate.map_or_else(|| "-".to_string(), |v| v.to_string())
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    const DATA: [i64; 12] = [0, 1800, 3700, 4000, 0, 1800, 0, 300, 300, 3690, 300, 3680];
    #[test]
    fn two_increases_near_reference() {
        assert_eq!(
            evaluate(DATA),
            Some(Signals {
                river: "rising",
                rain: "observe",
                rate: Some(120)
            })
        );
        for (i, n) in [(2, 3699), (9, 3700), (11, 3690), (11, 3689)] {
            let mut input = DATA;
            input[i] = n;
            assert_eq!(evaluate(input).unwrap().river, "observe");
        }
    }
    #[test]
    fn direct_band_needs_no_history() {
        let mut input = DATA;
        input[2] = 4000;
        input[8] = 0;
        assert_eq!(evaluate(input).unwrap().river, "reached");
    }
    #[test]
    fn interrupted_trace_cannot_extrapolate() {
        for n in [0, -1, 451] {
            let mut input = DATA;
            input[10] = n;
            let s = evaluate(input).unwrap();
            assert_eq!(s.rate, None);
            assert_eq!(s.river, "observe");
        }
    }
    #[test]
    fn independent_clocks() {
        let mut input = DATA;
        input[6] = 2000;
        for age in [-1, 1800, 3600] {
            input[0] = age;
            assert_eq!(
                evaluate(input),
                Some(Signals {
                    river: "hold",
                    rain: "heavy",
                    rate: None
                })
            );
        }
        input[0] = 0;
        input[4] = 1800;
        let s = evaluate(input).unwrap();
        assert_eq!(s.river, "rising");
        assert_eq!(s.rain, "hold");
    }
    #[test]
    fn rainfall_boundary_and_negative_elevation() {
        let mut input = DATA;
        input[6] = 1999;
        input[2] = -100;
        assert_eq!(evaluate(input).unwrap().rain, "observe");
        input[6] = 2000;
        assert_eq!(evaluate(input).unwrap().rain, "heavy");
    }
    #[test]
    fn bad_inputs_rejected() {
        for (i, n) in [(1, 0), (2, -9999), (3, 0), (6, -1), (7, 0), (9, i64::MIN)] {
            let mut input = DATA;
            input[i] = n;
            assert!(evaluate(input).is_none());
        }
    }
}
