//! Interleave the planes of a channel-first array viewed as (height, width, 4).

use std::any::Any;
use std::arch::asm;

use super::{Element, Layout, View};

/// Read only unsigned bytes into a byte array. Other conversions use the
/// strided reader, which checks that each value fits the result type.
pub(super) fn read<T: Element>(view: &View, layout: Layout) -> Option<Vec<T>> {
    let mut data = Vec::new();
    let bytes = (&mut data as &mut dyn Any).downcast_mut::<Vec<u8>>()?;
    if layout.dtype() != Some(u8::DTYPE) {
        return None;
    }
    let (_, shape, strides) = view.layout();
    let raw = &view.view;
    if !packed_planes(shape, strides, raw.len) {
        return None;
    }
    // SAFETY: Each plane holds consecutive rows of width bytes. The next
    // plane starts at the end of the last row. The view keeps all four
    // planes live and the caller holds the GIL throughout the copy.
    let planes = unsafe { std::slice::from_raw_parts(raw.buf.cast::<u8>(), raw.len as usize) };
    *bytes = interleave(planes);
    Some(data)
}

/// Four adjacent planes with at least one full SSE2 block each.
fn packed_planes(shape: &[isize], strides: &[isize], len: isize) -> bool {
    let &[height, width, 4] = shape else {
        return false;
    };
    let Some(pixels) = height.checked_mul(width) else {
        return false;
    };
    height > 0
        && width > 0
        && pixels >= 16
        && strides == [width, 1, pixels]
        && pixels.checked_mul(4) == Some(len)
}

fn interleave(planes: &[u8]) -> Vec<u8> {
    let pixels = planes.len() / 4;
    let (red, rest) = planes.split_at(pixels);
    let (green, rest) = rest.split_at(pixels);
    let (blue, alpha) = rest.split_at(pixels);
    let mut out = Vec::with_capacity(planes.len());
    let end = pixels / 16 * 16;
    // SAFETY: SSE2 is part of x86-64. Each step reads 16 bytes within
    // each plane and writes 64 bytes into the new allocation. The loads
    // and stores allow any alignment. We set the length to the number
    // of bytes these steps wrote.
    unsafe {
        for i in (0..end).step_by(16) {
            asm!(
                "movdqu xmm0, [{r} + {i}]",
                "movdqu xmm1, [{g} + {i}]",
                "movdqu xmm2, [{b} + {i}]",
                "movdqu xmm3, [{a} + {i}]",
                // Pair the red and green bytes, then the blue and alpha bytes.
                "movdqa xmm4, xmm0",
                "punpcklbw xmm0, xmm1",
                "punpckhbw xmm4, xmm1",
                "movdqa xmm5, xmm2",
                "punpcklbw xmm2, xmm3",
                "punpckhbw xmm5, xmm3",
                // Pair the RG and BA words to make RGBA pixels.
                "movdqa xmm1, xmm0",
                "punpcklwd xmm0, xmm2",
                "punpckhwd xmm1, xmm2",
                "movdqa xmm3, xmm4",
                "punpcklwd xmm4, xmm5",
                "punpckhwd xmm3, xmm5",
                "movdqu [{dst} + 4*{i}], xmm0",
                "movdqu [{dst} + 4*{i} + 16], xmm1",
                "movdqu [{dst} + 4*{i} + 32], xmm4",
                "movdqu [{dst} + 4*{i} + 48], xmm3",
                r = in(reg) red.as_ptr(), g = in(reg) green.as_ptr(),
                b = in(reg) blue.as_ptr(), a = in(reg) alpha.as_ptr(),
                dst = in(reg) out.as_mut_ptr(), i = in(reg) i,
                out("xmm0") _, out("xmm1") _, out("xmm2") _,
                out("xmm3") _, out("xmm4") _, out("xmm5") _,
                options(nostack, preserves_flags),
            );
        }
        out.set_len(end * 4);
    }
    for i in end..pixels {
        out.extend_from_slice(&[red[i], green[i], blue[i], alpha[i]]);
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_four_adjacent_planes_qualify() {
        let shape = [3, 7, 4];
        assert!(packed_planes(&shape, &[7, 1, 21], 84));
        for strides in [
            [6, 1, 21],
            [8, 1, 21],
            [7, -1, 21],
            [7, 1, 0],
            [7, 1, 20],
            [7, 1, 22],
            [7, 1, -21],
        ] {
            assert!(!packed_planes(&shape, &strides, 84));
        }
        assert!(!packed_planes(&shape, &[7, 1, 21], 83));
        assert!(!packed_planes(&[3, 7, 3], &[7, 1, 21], 63));
        assert!(!packed_planes(&[3, 5, 4], &[5, 1, 15], 60));
        assert!(!packed_planes(&[isize::MAX, 2, 4], &[2, 1, -2], -8));
        assert!(!packed_planes(&[isize::MAX, 1, 4], &[1, 1, isize::MAX], -4));
    }

    #[test]
    fn interleave_matches_each_pixel_at_every_alignment_and_tail_length() {
        let data: Vec<_> = (0..280).map(|i| (i * 73) as u8).collect();
        for offset in 0..16 {
            for pixels in 0..=65 {
                let src = &data[offset..offset + 4 * pixels];
                let out = interleave(src);
                assert_eq!(out.len(), src.len());
                for (i, &byte) in out.iter().enumerate() {
                    assert_eq!(byte, src[(i % 4) * pixels + i / 4]);
                }
            }
        }
    }
}
