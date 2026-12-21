//! Pump exercise. Three consecutive one-hour intervals, kWh, delivered m³ and head in m.
//! Compare with a matched synthetic shift only. No tariff or equipment commands.
const REFERENCE_KWH: [i32; 3] = [35, 45, 40];
const VOLUME: i32 = 100;
const HEAD: i32 = 40;

pub fn assess<'a>(count: i32, rows: impl Iterator<Item = &'a str>) -> Result<String, ()> {
    if !(0..=3).contains(&count) {
        return Err(());
    }
    let mut hours = Vec::new();
    let mut energy = 0;
    let mut delivered = 0;
    let mut peak = 0;
    let mut matched = true;
    let mut previous = -1;
    for row in rows {
        let values = row
            .split(':')
            .map(super::parse)
            .collect::<Result<Vec<_>, _>>()?;
        let [slot, kwh, volume, head] = values[..] else {
            return Err(());
        };
        if !(0..3).contains(&slot)
            || slot <= previous
            || !(0..=100_000).contains(&kwh)
            || !(0..=100_000).contains(&volume)
            || !(1..=1000).contains(&head)
        {
            return Err(());
        }
        previous = slot;
        matched &= (volume - VOLUME).abs() * 10 <= VOLUME && (head - HEAD).abs() * 20 <= HEAD;
        peak = peak.max(kwh);
        energy += kwh;
        delivered += volume;
        hours.push([slot, kwh, volume, head]);
    }
    if hours.len() != count as usize {
        return Err(());
    }
    if hours.len() < 3 {
        return Ok(format!(r#"{{"status":"gap","hours":{hours:?}}}"#));
    }
    let mut status = "no_delivery";
    let mut ratio = String::from("null");
    let mut excess = String::from("null");
    let mut change = String::from("null");
    if delivered > 0 {
        let intensity = f64::from(energy) / f64::from(delivered);
        ratio = intensity.to_string();
        status = "unmatched";
        if matched {
            let reference = f64::from(REFERENCE_KWH.iter().sum::<i32>()) / f64::from(3 * VOLUME);
            status = "matched";
            excess = (f64::from(energy) - f64::from(delivered) * reference).to_string();
            change = (100.0 * (intensity / reference - 1.0)).to_string();
        }
    }
    Ok(format!(
        r#"{{"status":"{status}","hours":{hours:?},"kwh":{energy},"m3":{delivered},"peak_kw":{peak},"ratio":{ratio},"difference_kwh":{excess},"change_pct":{change}}}"#
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn aggregate_before_dividing_and_compare_equal_service() {
        let data = assess(3, ["0:40:90:38", "1:70:110:42", "2:40:100:40"].into_iter()).unwrap();
        for field in [
            r#""ratio":0.5"#,
            r#""peak_kw":70"#,
            r#""change_pct":25"#,
            r#""difference_kwh":30"#,
        ] {
            assert!(data.contains(field));
        }
    }

    #[test]
    fn suppress_partial_missing_and_unmatched_comparisons() {
        let gap = assess(2, ["0:35:100:40", "2:40:100:40"].into_iter()).unwrap();
        assert!(gap.contains("gap") && !gap.contains("ratio"));
        let idle = assess(3, ["0:5:0:40", "1:5:0:40", "2:0:0:40"].into_iter()).unwrap();
        assert!(idle.contains("no_delivery") && idle.contains(r#""ratio":null"#));
        for row in ["0:35:111:40", "0:35:100:43"] {
            let data = assess(3, [row, "1:45:100:40", "2:40:100:40"].into_iter()).unwrap();
            assert!(data.contains("unmatched") && data.contains(r#""change_pct":null"#));
        }
    }

    #[test]
    fn invalid_meter_frames_fail_closed() {
        for row in [
            "0:2:5:10",
            "1:-1:1:1",
            "1:100001:1:1",
            "3:1:1:1",
            "1:1:1",
            "1:1:1:0",
        ] {
            assert!(assess(2, ["0:1:1:1", row].into_iter()).is_err());
        }
        assert!(assess(3, ["0:1:1:1"].into_iter()).is_err());
    }
}
