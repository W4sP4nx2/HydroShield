//! Disjoint inclusive intervals, keyed by their first slot. The input clock advances
//! only after all changes for one eligible arrival have been applied.
use std::collections::{BTreeMap, BTreeSet};

const ADD: u32 = 1 << 31;
const TICK: u32 = u32::MAX;

#[derive(Default)]
struct Ranges(BTreeMap<u32, u32>);

impl Ranges {
    fn containing(&self, x: u32) -> Option<(u32, u32)> {
        self.0
            .range(..=x)
            .next_back()
            .and_then(|(&start, &end)| (end >= x).then_some((start, end)))
    }

    fn remove_slot(&mut self, x: u32) {
        if let Some((start, end)) = self.containing(x) {
            self.0.remove(&start);
            if start < x {
                self.0.insert(start, x - 1);
            }
            if end > x {
                self.0.insert(x + 1, end);
            }
        }
    }

    // Return whether the incoming range intersects the old set. Adjacent
    // ranges can share storage but are never treated as overlapping.
    fn include(&mut self, mut lo: u32, mut hi: u32) -> bool {
        let mut overlaps = false;
        if let Some((&a, &b)) = self.0.range(..lo).next_back()
            && b + 1 >= lo
        {
            overlaps |= b >= lo;
            lo = a;
            hi = hi.max(b);
            self.0.remove(&a);
        }
        while let Some((&a, &b)) = self.0.range(lo..=hi + 1).next() {
            overlaps |= a <= hi;
            hi = hi.max(b);
            self.0.remove(&a);
        }
        self.0.insert(lo, hi);
        overlaps
    }
}

pub(super) fn offers(data: &[u8], width: u32) -> Result<Vec<u8>, &'static str> {
    let mut high = Ranges::default();
    let mut surfaced = Ranges::default();
    let mut changed = BTreeSet::new();
    let mut out = Vec::new();
    let mut tick = 0u32;
    let (words, tail) = data.as_chunks::<4>();
    if !tail.is_empty() || width >= ADD {
        return Err("invalid arrival frame");
    }
    for word in words {
        let command = u32::from_le_bytes(*word);
        if command == TICK {
            // A new qualification must include at least one newly high slot.
            // Shrinking a run cannot introduce a new qualifying window.
            let mut previous = None;
            for &point in &changed {
                if let Some((start, end)) = high.containing(point) {
                    if previous == Some(start) || end - start + 1 < width {
                        continue;
                    }
                    previous = Some(start);
                    let first = start + width - 1;
                    if !surfaced.include(first, end) {
                        out.extend_from_slice(&tick.to_le_bytes());
                        out.extend_from_slice(&first.to_le_bytes());
                    }
                }
            }
            changed.clear();
            tick += 1;
        } else if command & ADD != 0 {
            let slot = command ^ ADD;
            high.include(slot, slot);
            changed.insert(slot);
        } else {
            high.remove_slot(command);
        }
    }
    if !data.is_empty() && !data.ends_with(&TICK.to_le_bytes()) {
        return Err("unfinished arrival");
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn run(words: &[u32], width: u32) -> Vec<(u32, u32)> {
        let input: Vec<_> = words.iter().flat_map(|w| w.to_le_bytes()).collect();
        offers(&input, width)
            .unwrap()
            .as_chunks::<8>()
            .0
            .iter()
            .map(|w| {
                (
                    u32::from_le_bytes(w[..4].try_into().unwrap()),
                    u32::from_le_bytes(w[4..].try_into().unwrap()),
                )
            })
            .collect()
    }
    #[test]
    fn late_bridge_and_conflict_keep_earlier_offers() {
        assert_eq!(
            run(
                &[
                    ADD + 4,
                    ADD + 3,
                    ADD,
                    ADD + 1,
                    TICK,
                    ADD + 2,
                    TICK,
                    2,
                    TICK,
                    ADD + 5,
                    TICK
                ],
                2
            ),
            vec![(0, 1), (0, 4)]
        );
    }
    #[test]
    fn reject_unfinished_removal() {
        let data: Vec<u8> = [ADD, TICK, 0]
            .iter()
            .flat_map(|n| n.to_le_bytes())
            .collect();
        assert!(offers(&data, 1).is_err());
    }
    #[test]
    fn same_tick_conflicts_never_surface() {
        assert_eq!(
            run(&[ADD, ADD + 1, 1, TICK, ADD + 3, ADD + 2, TICK], 2),
            vec![(1, 3)]
        );
    }
    #[test]
    fn sparse_wide_schedule_does_not_allocate_the_grid() {
        assert_eq!(
            run(&[ADD + 500_000_000, TICK, ADD + 500_000_001, TICK], 1),
            vec![(0, 500_000_000)]
        );
    }
}
