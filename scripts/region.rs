//! Build a local distance and bearing table. Never infer travel times or hazards.
use std::io::{self, Read};

fn leg([lon, lat]: [f64; 2], [x, y]: [f64; 2]) -> Result<(u32, u32), &'static str> {
    for [a, b] in [[lon, lat], [x, y]] {
        if !(-180.0..=180.0).contains(&a) || !(-90.0..=90.0).contains(&b) {
            return Err("invalid WGS84 coordinate");
        }
    }
    let (p, q, d) = (lat.to_radians(), y.to_radians(), (x - lon).to_radians());
    let h = ((q - p) / 2.).sin().powi(2) + p.cos() * q.cos() * (d / 2.).sin().powi(2);
    let metres = 12_742_017.6 * h.clamp(0., 1.).sqrt().asin();
    let azimuth = (d.sin() * q.cos()).atan2(p.cos() * q.sin() - p.sin() * q.cos() * d.cos());
    Ok((
        metres.round() as u32,
        azimuth.to_degrees().rem_euclid(360.).round() as u32 % 360,
    ))
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    for line in input.lines() {
        let coords: Vec<f64> = line
            .split_whitespace()
            .map(str::parse)
            .collect::<Result<_, _>>()?;
        let [a, b, c, d] = coords[..] else {
            return Err("expected two coordinate pairs".into());
        };
        let (metres, bearing) = leg([a, b], [c, d])?;
        println!("{metres} {bearing}");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn known_equatorial_distance() {
        assert_eq!(leg([0., 0.], [1., 0.]), Ok((111195, 90)));
        assert_eq!(leg([179.5, 0.], [-179.5, 0.]), Ok((111195, 90)));
    }
    #[test]
    fn coincident_points() {
        assert_eq!(leg([98.9, 18.7], [98.9, 18.7]).unwrap().0, 0);
    }
    #[test]
    fn north_and_south() {
        assert_eq!(leg([-49., -27.], [-49., -26.]).unwrap().1, 0);
        assert_eq!(leg([99., 19.], [99., 18.]).unwrap().1, 180);
    }
    #[test]
    fn rejects_invalid_input() {
        for a in [f64::NAN, f64::INFINITY, -181., 181.] {
            assert!(leg([0., 0.], [a, 0.]).is_err());
        }
        assert!(leg([0., -91.], [0., 0.]).is_err());
    }
}
