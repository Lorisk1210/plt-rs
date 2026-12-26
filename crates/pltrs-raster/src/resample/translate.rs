//! Nearest-neighbour sampling for grids translated by whole pixels.

use super::{Grid, GridRef, Pixel, PixelTransform, ResampleParams};
use crate::raster::DEFAULT_CELL_LIMIT;

/// A whole-pixel translation maps pixel centres to pixel centres. The
/// rasterizer covers the entire destination, with two cells per row.
/// At 2^22 pixels its 24.8 coordinates saturate at 2^30 - 1.
#[expect(clippy::float_cmp, reason = "only exact unit opacity permits a copy")]
pub(super) fn offset<P: Pixel>(dst: &Grid<P>, params: &ResampleParams) -> Option<(f64, f64)> {
    let PixelTransform::Affine(transform) = &params.transform else {
        return None;
    };
    let [1.0, 0.0, 0.0, 1.0, dx, dy] = transform.values() else {
        return None;
    };
    (dx.fract() == 0.0
        && dy.fract() == 0.0
        && dst.width().max(dst.height()) < 1 << 22
        && dst.height() <= DEFAULT_CELL_LIMIT / 2
        && (P::HAS_ALPHA || params.alpha == 1.0))
        .then_some((dx, dy))
}

/// Source start, destination start and number of overlapping pixels.
fn overlap(src: usize, dst: usize, delta: f64) -> (usize, usize, usize) {
    // The casts saturate at zero for negative offsets.
    let s = ((-delta) as usize).min(src);
    let d = (delta as usize).min(dst);
    (s, d, (src - s).min(dst - d))
}

/// Outside the source, the clipped sample is opaque zero for scalar
/// pixels and transparent black for RGBA.
pub(super) fn apply<P: Pixel>(
    src: GridRef<'_, P>,
    dst: &mut Grid<P>,
    dx: f64,
    dy: f64,
    alpha: f64,
) {
    let (sw, dw) = (src.width(), dst.width());
    let (sx, x, width) = overlap(sw, dw, dx);
    let (sy, y, height) = overlap(src.height(), dst.height(), dy);
    let dst = dst.as_mut_slice();
    if width == 0 || height == 0 {
        if !P::HAS_ALPHA {
            dst.fill(P::BACKGROUND);
        }
        return;
    }
    let src = &src.as_slice()[sy * sw..(sy + height) * sw];
    if !P::HAS_ALPHA {
        dst[..y * dw].fill(P::BACKGROUND);
        dst[(y + height) * dw..].fill(P::BACKGROUND);
    }
    let dst = &mut dst[y * dw..(y + height) * dw];
    if !P::HAS_ALPHA && width == sw && width == dw {
        dst.copy_from_slice(src);
        return;
    }
    for (input, output) in src.chunks_exact(sw).zip(dst.chunks_exact_mut(dw)) {
        let input = &input[sx..sx + width];
        if P::HAS_ALPHA {
            for (&pixel, out) in input.iter().zip(&mut output[x..x + width]) {
                let mut color = pixel.nearest();
                #[expect(clippy::float_cmp, reason = "Agg skips the scaling for exactly 1")]
                if alpha != 1.0 {
                    P::scale_alpha(&mut color, alpha);
                }
                out.blend(color, u8::MAX);
            }
        } else {
            output[..x].fill(P::BACKGROUND);
            output[x..x + width].copy_from_slice(input);
            output[x + width..].fill(P::BACKGROUND);
        }
    }
}

#[cfg(test)]
mod tests {
    use pltrs_core::Affine2D;

    use super::super::{Interpolation, resample, resample_from};
    use super::*;

    #[test]
    fn scalar_copies_preserve_bits_and_clear_uncovered_pixels() {
        let nan = f32::from_bits(0x7fc0_1234);
        let pixels = [2.0, -0.0, nan, 5.0, 6.0, f32::INFINITY];
        let src = GridRef::new(3, 2, &pixels).unwrap();
        let mut dst = Grid::filled(3, 2, 1.0).unwrap();
        let bits = |g: &Grid<f32>| g.as_slice().iter().map(|p| p.to_bits()).collect::<Vec<_>>();
        let params = ResampleParams::new(Affine2D::identity());
        resample(src, &mut dst, &params).unwrap();
        assert_eq!(bits(&dst), pixels.map(f32::to_bits));

        let params = ResampleParams::new(Affine2D::translation(-1.0, 1.0))
            .with_interpolation(Interpolation::Bicubic);
        resample(src, &mut dst, &params).unwrap();
        assert_eq!(
            bits(&dst),
            [0.0, 0.0, 0.0, -0.0, nan, 0.0].map(f32::to_bits)
        );
    }

    #[test]
    fn translated_tiles_blend_like_scanlines() {
        let pixels = [
            [1_u8, 2, 3, 255],
            [4, 5, 6, 0],
            [7, 8, 9, 128],
            [10, 11, 12, 1],
        ];
        let src = GridRef::new(2, 2, &pixels).unwrap();
        for dx in -2..=3 {
            for dy in -2..=3 {
                for alpha in [0.0, 0.5, 1.0] {
                    let shift = Affine2D::translation(f64::from(dx), f64::from(dy));
                    let params = ResampleParams::new(shift).with_alpha(alpha);
                    let mut dst = Grid::filled(3, 3, [67, 45, 23, 200]).unwrap();
                    let mut expected = dst.clone();
                    resample_from(&src, &mut expected, &params).unwrap();
                    resample(src, &mut dst, &params).unwrap();
                    assert_eq!(dst, expected, "dx={dx} dy={dy} alpha={alpha}");
                }
            }
        }
    }

    #[test]
    fn partial_scalar_opacity_blends_the_background_too() {
        let src = Grid::filled(1, 1, 4.0_f64).unwrap();
        let mut dst = Grid::filled(3, 1, 2.0).unwrap();
        let params = ResampleParams::new(Affine2D::translation(1.0, 0.0)).with_alpha(0.5);
        resample(&src, &mut dst, &params).unwrap();
        assert_eq!(dst.as_slice(), &[1.0, 3.0, 1.0]);
    }
}
