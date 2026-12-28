//! One signed carry per V3 residual stream. Reset at every control group.
#[derive(Clone, Copy)]
pub enum Mode {
    Single,
    Chain,
}

impl Mode {
    // The original target can be recovered before predicting the next byte.
    // Single wraps the inferred step to i8, Chain preserves the incoming carry.
    pub fn decode(self, old: u8, encoded: u8, carry: &mut i16) -> u8 {
        let delta = i16::from(encoded as i8) + *carry;
        let step = match self {
            Mode::Single => i16::from(delta as i8),
            Mode::Chain => delta,
        };
        *carry = (i16::from(old) + step) >> 8;
        old.wrapping_add(delta as u8)
    }
}

#[cfg(test)]
mod tests {
    use super::Mode;

    #[test]
    fn all_byte_pairs_and_carries() {
        for mode in [Mode::Single, Mode::Chain] {
            for incoming in -1i16..=1 {
                for old in 0u8..=255 {
                    for target in 0u8..=255 {
                        let encoded = target.wrapping_sub(old).wrapping_sub(incoming as u8);
                        let mut carry = incoming;
                        assert_eq!(mode.decode(old, encoded, &mut carry), target);
                        assert!((-1..=1).contains(&carry));
                    }
                }
            }
        }
    }
}
