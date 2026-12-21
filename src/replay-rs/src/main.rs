//! Local, stateless replay worker. Only anonymous integer positions and flags cross the pipe.
use std::io::{self, Read, Write};
mod arrivals;

mod contract;
use contract::{MAX_BYTES, MAX_WIDTH, Operation, VERSION};

// Slot codes: 0 unavailable, 1 ordinary, 2 above the configured threshold.
// Return one code per complete window. 3 means a mix of high and ordinary.
fn windows(slots: &[u8], width: usize) -> Result<Vec<u8>, &'static str> {
    if width == 0 || width > slots.len() {
        return Err("invalid window length");
    }
    let mut result = Vec::with_capacity(slots.len() - width + 1);
    let (mut missing, mut high) = (0usize, 0usize);
    for (i, &entry) in slots.iter().enumerate() {
        if entry > 2 {
            return Err("invalid slot");
        }
        missing += usize::from(entry == 0);
        high += usize::from(entry == 2);
        if i >= width {
            missing -= usize::from(slots[i - width] == 0);
            high -= usize::from(slots[i - width] == 2);
        }
        if i + 1 >= width {
            result.push(if missing != 0 {
                0
            } else if high == 0 {
                1
            } else if high == width {
                2
            } else {
                3
            });
        }
    }
    Ok(result)
}

fn process(data: &[u8]) -> Result<Vec<u8>, &'static str> {
    let body = data.strip_prefix(VERSION).ok_or("invalid protocol")?;
    let (header, payload) = body.split_at_checked(5).ok_or("short header")?;
    let width = u32::from_le_bytes(header[1..].try_into().unwrap());
    if width == 0 || width > MAX_WIDTH {
        return Err("empty window");
    }
    match Operation::try_from(header[0])? {
        Operation::Windows => windows(payload, width as usize),
        Operation::Arrivals => arrivals::offers(payload, width),
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut input = Vec::new();
    io::stdin()
        .lock()
        .take(MAX_BYTES + 1)
        .read_to_end(&mut input)?;
    if input.len() as u64 > MAX_BYTES {
        return Err("request too large".into());
    }
    let result = process(&input)?;
    let mut out = io::stdout().lock();
    out.write_all(VERSION)?;
    out.write_all(&result)?;
    out.flush()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exhaustive_short_grids() {
        for len in 1..=7 {
            for mut number in 0..3u32.pow(len) {
                let slots: Vec<u8> = (0..len)
                    .map(|_| {
                        let v = number % 3;
                        number /= 3;
                        v as u8
                    })
                    .collect();
                for width in 1..=slots.len() {
                    let expected: Vec<_> = slots
                        .windows(width)
                        .map(|w| {
                            if w.contains(&0) {
                                0
                            } else if w.iter().all(|&x| x == w[0]) {
                                w[0]
                            } else {
                                3
                            }
                        })
                        .collect();
                    assert_eq!(windows(&slots, width).unwrap(), expected);
                }
            }
        }
    }
    #[test]
    fn bad_frames_are_rejected() {
        for bad in [
            b"HSR1".as_slice(),
            b"HSR2W1234",
            b"HSR1W\x00\x00\x00\x00",
            b"HSR1A1234x",
            b"HSR1Z1234",
        ] {
            assert!(process(bad).is_err());
        }
        assert!(windows(&[3], 1).is_err());
        assert!(windows(&[0], 2).is_err());
    }
}
