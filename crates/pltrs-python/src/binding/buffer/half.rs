//! Contiguous arrays of little-endian IEEE 754 half-precision numbers.

/// Widens the halves without changing the sign of a zero or NaN.
pub(super) fn widen(items: &[[u8; 2]]) -> Vec<f64> {
    #[cfg(target_arch = "x86_64")]
    if items.len() >= 8 && is_x86_feature_detected!("avx") && is_x86_feature_detected!("f16c") {
        // SAFETY: the processor and OS support both features.
        return unsafe { widen_f16c(items) };
    }
    items.iter().map(|&item| decode(item)).collect()
}

/// A normal half needs only a new exponent bias and a longer fraction.
fn decode(item: [u8; 2]) -> f64 {
    let bits = u16::from_le_bytes(item);
    let sign = u64::from(bits & 0x8000) << 48;
    let magnitude = bits & 0x7fff;
    let value = match magnitude {
        0..=0x03ff => (f64::from(magnitude) * 2f64.powi(-24)).to_bits(),
        0x7c00 => f64::INFINITY.to_bits(),
        0x7c01.. => f64::NAN.to_bits(),
        _ => (u64::from(magnitude) << 42) + ((1023 - 15) << 52),
    };
    f64::from_bits(sign | value)
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx,f16c")]
fn widen_f16c(items: &[[u8; 2]]) -> Vec<f64> {
    use std::arch::asm;
    use std::arch::x86_64::{__m128i, __m256d, _mm_set1_epi16};
    use std::mem::transmute;

    let (blocks, tail) = items.as_chunks::<8>();
    let mut values = Vec::with_capacity(items.len());
    values.extend(blocks.iter().flat_map(|&block| {
        let low: __m256d;
        let high: __m256d;
        // A magnitude above infinity is a NaN. Replace its ten fraction bits
        // with the quiet bit before F16C can raise an invalid exception.
        // SAFETY: the function requires AVX and F16C. The block fills one
        // XMM register. Two YMM registers hold eight f64s in input order.
        // The assembly accesses only these registers and its inputs.
        unsafe {
            asm!(
                "vpand xmm0, {input}, {magnitude}",
                "vpcmpgtw xmm0, xmm0, {infinity}",
                "vpand xmm1, xmm0, {quiet}",
                "vpsrlw xmm0, xmm0, 6",
                "vpandn xmm0, xmm0, {input}",
                "vpor xmm0, xmm0, xmm1",
                "vcvtph2ps ymm0, xmm0",
                "vcvtps2pd ymm1, xmm0",
                "vextractf128 xmm0, ymm0, 1",
                "vcvtps2pd ymm0, xmm0",
                input = in(xmm_reg) transmute::<[[u8; 2]; 8], __m128i>(block),
                magnitude = in(xmm_reg) _mm_set1_epi16(0x7fff),
                infinity = in(xmm_reg) _mm_set1_epi16(0x7c00),
                quiet = in(xmm_reg) _mm_set1_epi16(0x0200),
                out("ymm1") low,
                out("ymm0") high,
                options(pure, nomem, nostack, preserves_flags),
            );
            transmute::<[__m256d; 2], [f64; 8]>([low, high])
        }
    }));
    values.extend(tail.iter().map(|&item| decode(item)));
    values
}

#[cfg(test)]
mod tests {
    use super::{decode, widen};
    use crate::binding::buffer::half_to_f64;

    #[test]
    fn every_half_keeps_its_value_and_sign() {
        let items: Vec<_> = (0..=u16::MAX).map(u16::to_le_bytes).collect();
        let values = widen(&items);
        assert_eq!(values.len(), items.len());
        for (&item, value) in items.iter().zip(values) {
            let bits = u16::from_le_bytes(item);
            let sign = if bits & 0x8000 == 0 { 1.0 } else { -1.0 };
            let expected = half_to_f64(bits & 0x7fff).copysign(sign).to_bits();
            assert_eq!(decode(item).to_bits(), expected, "scalar {bits:#06x}");
            assert_eq!(value.to_bits(), expected, "bulk {bits:#06x}");
        }
    }

    #[test]
    fn unaligned_blocks_and_all_tail_lengths() {
        let mut bytes = vec![0];
        let block = [
            0x8000_u16, 1, 0x7c01, 0xfc01, 0x3c00, 0x7fff, 0x03ff, 0xfc00,
        ];
        bytes.extend(block.repeat(3).into_iter().flat_map(u16::to_le_bytes));
        let items = bytes[1..].as_chunks::<2>().0;
        for len in 0..=items.len() {
            let values = widen(&items[..len]);
            assert_eq!(values.len(), len);
            for (value, &item) in values.iter().zip(items) {
                assert_eq!(value.to_bits(), decode(item).to_bits());
            }
        }
    }
}
