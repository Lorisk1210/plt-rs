//! Compositing images and coverage bitmaps (matplotlib's `draw_image` and
//! `draw_text_image`).

use pltrs_core::{Affine2D, Point, Rgba};

use super::{Surface, iround};
use crate::clip::Clip;
use crate::color::Rgba8;
use crate::dda::Dda2;
use crate::error::RasterError;
use crate::mask::Mask;
use crate::pixmap::Pixmap;
use crate::raster::{Covers, Span};
use crate::resample::WeightLut;
use crate::style::Antialias;

/// Composites `image` (straight alpha) onto `target` with its top-left
/// corner at `(x, y)`, scaled by the global opacity `alpha ∈ [0, 1]`.
///
/// This reproduces both branches of matplotlib's `RendererAgg::draw_image`:
///
/// * without a mask, `alpha` becomes a cover `⌊255·alpha⌋` for every pixel
///   (`renderer_base::blend_from`); matplotlib clips with its clip box
///   *inclusively* here (see [`ClipBox::inclusive`](crate::ClipBox::inclusive));
/// * with a mask, each source alpha is scaled to `⌊a·alpha⌋` and the mask
///   value is the cover (`span_conv_alpha` through `pixfmt_amask_adaptor`).
///
/// matplotlib's Python wrapper always passes `alpha = 1` (image opacity is
/// baked into the pixels beforehand), so a faithful backend does the same.
pub fn draw_image(
    target: &mut Pixmap,
    image: &Pixmap,
    x: i32,
    y: i32,
    alpha: f64,
    clip: &Clip<'_>,
) -> Result<(), RasterError> {
    // Keep clipped draws on the scanline path. A small crop should never
    // have to check the opacity of the whole source image.
    if alpha >= 1.0 && clip.mask.is_none() {
        let (w, h) = (target.width(), target.height());
        let bounds = clip
            .rect
            .unwrap_or_else(|| crate::ClipBox::full(w, h))
            .within(w, h);
        if let Some(b) = bounds
            && x >= b.x0()
            && y >= b.y0()
            && i64::from(x) + i64::from(image.width()) <= i64::from(b.x1())
            && i64::from(y) + i64::from(image.height()) <= i64::from(b.y1())
            && is_opaque(image)
        {
            target.paste(image, x, y);
            return Ok(());
        }
    }
    let alpha = if alpha.is_nan() {
        0.0
    } else {
        alpha.clamp(0.0, 1.0)
    };
    let mut surface = Surface::new(target, clip.rect, clip.mask)?;
    let Some(bounds) = surface.bounds else {
        return Ok(());
    };
    let top = y.max(bounds.y0());
    let first_row = top.abs_diff(y);
    if first_row >= image.height() {
        return Ok(());
    }
    // Every visible row has the same source columns.
    let width = image.width() as usize;
    let Some((start, end)) = surface.visible(top, x, width) else {
        return Ok(());
    };
    let (convert_alpha, cover) = if clip.mask.is_some() {
        (true, 255)
    } else {
        (false, (alpha * 255.0) as u8)
    };
    let span = Span {
        x: x + start as i32,
        covers: Covers::Solid {
            len: (end - start) as u32,
            cover,
        },
    };
    let mut colors = Vec::with_capacity(end - start);
    let rows = image
        .data()
        .chunks_exact(width * 4)
        .skip(first_row as usize);
    for (dy, row) in (top..bounds.y1()).zip(rows) {
        let pixels = &row.as_chunks::<4>().0[start..end];
        colors.clear();
        colors.extend(pixels.iter().map(|&[r, g, b, a]| {
            let a = if convert_alpha {
                (f64::from(a) * alpha) as u8
            } else {
                a
            };
            Rgba8::new(r, g, b, a)
        }));
        surface.blend_colors(dy, span, &colors);
    }
    Ok(())
}

fn is_opaque(image: &Pixmap) -> bool {
    // AND whole pixels so the compiler can vectorize the scan. The alpha
    // byte stays at 255 only if every pixel in the block is opaque.
    image.data().as_chunks::<4>().0.chunks(1024).all(|block| {
        let bits = block
            .iter()
            .fold(u32::MAX, |bits, &p| bits & u32::from_ne_bytes(p));
        bits.to_ne_bytes()[3] == 255
    })
}

/// Blends a coverage bitmap (such as a rendered glyph) in `color` with its
/// top-left corner at `(x, y)` — matplotlib's `draw_text_image` at angle 0
/// (`blend_solid_hspan` with the bitmap as covers). matplotlib clips text
/// to the clip rectangle only; a mask in `clip` is honoured nevertheless.
pub fn draw_coverage(
    target: &mut Pixmap,
    coverage: &Mask,
    x: i32,
    y: i32,
    color: Rgba,
    clip: &Clip<'_>,
) -> Result<(), RasterError> {
    let mut surface = Surface::new(target, clip.rect, clip.mask)?;
    let color = Rgba8::from(color);
    for row_index in 0..coverage.height() {
        let Some(row) = coverage.row(row_index) else {
            break;
        };
        let Some(dy) = i32::try_from(row_index).ok().and_then(|r| y.checked_add(r)) else {
            break;
        };
        let span = Span {
            x,
            covers: Covers::Varying(row),
        };
        surface.blend_solid(dy, span, color, Antialias::On);
    }
    Ok(())
}

/// Samples a coverage bitmap through an inverse affine transform with
/// Agg's `spline36` filter (`span_interpolator_linear` +
/// `span_image_filter_gray` over `image_accessor_clip` with a zero
/// background, as matplotlib's `draw_text_image` samples rotated text
/// images) and turns it into colour like matplotlib's `font_to_rgba`.
#[derive(Clone, Debug)]
pub(crate) struct CoverageSampler<'a> {
    src: &'a Mask,
    /// From device pixels back to the bitmap (Agg's `trans_affine::invert`).
    inv: Affine2D,
    color: Rgba8,
    lut: WeightLut,
}

impl<'a> CoverageSampler<'a> {
    /// `None` when `transform` is not invertible.
    pub(crate) fn new(src: &'a Mask, transform: &Affine2D, color: Rgba8) -> Option<Self> {
        if !transform.agg_determinant_reciprocal().is_finite() {
            return None;
        }
        Some(Self {
            src,
            inv: transform.agg_inverted(),
            color,
            lut: WeightLut::spline36(),
        })
    }

    fn inverse(&self, x: f64, y: f64) -> (f64, f64) {
        let p = self.inv.agg_transform_point(Point::new(x, y));
        (p.x, p.y)
    }

    fn sample(&self, x: i32, y: i32) -> i32 {
        match (u32::try_from(x), u32::try_from(y)) {
            (Ok(x), Ok(y)) => self.src.get(x, y).map_or(0, i32::from),
            _ => 0,
        }
    }

    /// The filtered coverage at the sub-pixel position `(x_hr, y_hr)`
    /// (already moved back by half a pixel), clamped to a byte.
    fn filtered(&self, x_hr: i32, y_hr: i32) -> u32 {
        let (diameter, start) = (self.lut.diameter(), self.lut.start());
        let (x_lr, y_lr) = (x_hr >> 8, y_hr >> 8);
        let x_fract = x_hr & 255;
        let mut weight_y_at = 255 - (y_hr & 255);
        let mut fg: i32 = 0;
        for row in 0..diameter {
            let weight_y = self.lut.weight(weight_y_at);
            let mut weight_x_at = 255 - x_fract;
            for column in 0..diameter {
                let weight = (weight_y * self.lut.weight(weight_x_at) + (1 << 13)) >> 14;
                let value = self.sample(x_lr + start + column, y_lr + start + row);
                fg = fg.wrapping_add(value.wrapping_mul(weight));
                weight_x_at += 256;
            }
            weight_y_at += 256;
        }
        (fg >> 14).clamp(0, 255) as u32
    }

    /// Fills `out` with the colours of pixels `x..x + out.len()` on row `y`.
    pub(crate) fn generate(&self, x: i32, y: i32, out: &mut [Rgba8]) {
        // matplotlib builds Agg with MPL_FIX_AGG_INTERPOLATION_ENDPOINT_BUG:
        // the span's last pixel, not the one after it, is transformed.
        let steps = i32::try_from(out.len())
            .unwrap_or(i32::MAX)
            .saturating_sub(1);
        let (fx, fy) = (f64::from(x) + 0.5, f64::from(y) + 0.5);
        let (sx1, sy1) = self.inverse(fx, fy);
        let (sx2, sy2) = self.inverse(fx + f64::from(steps), fy);
        let mut li_x = Dda2::new(iround(sx1 * 256.0), iround(sx2 * 256.0), steps);
        let mut li_y = Dda2::new(iround(sy1 * 256.0), iround(sy2 * 256.0), steps);
        for px in out.iter_mut() {
            let v = self.filtered(li_x.y.wrapping_sub(128), li_y.y.wrapping_sub(128));
            *px = self
                .color
                .with_alpha(((u32::from(self.color.a) * v) >> 8) as u8);
            li_x.step();
            li_y.step();
        }
    }

    /// The bitmap's outline in device space.
    pub(crate) fn outline(transform: &Affine2D, width: u32, height: u32) -> [Point; 4] {
        let (w, h) = (f64::from(width), f64::from(height));
        [(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)]
            .map(|(x, y)| transform.agg_transform_point(Point::new(x, y)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::clip::ClipBox;

    #[test]
    fn unmasked_image_uses_alpha_as_cover() {
        let mut target = Pixmap::filled(3, 3, Rgba8::new(255, 255, 255, 255)).unwrap();
        let img = Pixmap::filled(2, 2, Rgba8::new(0, 0, 0, 255)).unwrap();
        draw_image(&mut target, &img, 1, 1, 1.0, &Clip::NONE).unwrap();
        assert_eq!(target.pixel(2, 2), Some(Rgba8::new(0, 0, 0, 255)));
        assert_eq!(target.pixel(0, 0), Some(Rgba8::new(255, 255, 255, 255)));
        draw_image(&mut target, &img, -1, -1, 0.5, &Clip::NONE).unwrap();
        // cover = 127 -> alpha 127 over white.
        assert_eq!(target.pixel(0, 0), Some(Rgba8::new(128, 128, 128, 255)));
    }

    #[test]
    fn opaque_image_respects_target_bounds_and_clip() {
        let data = (1..=4).flat_map(|r| [r, 0, 0, 255]).collect();
        let image = Pixmap::from_vec(2, 2, data).unwrap();
        let mask = Mask::from_vec(2, 2, vec![255, 0, 0, 255]).unwrap();
        let rect = Clip::rect(ClipBox::new(2, 2, 1, 0));
        for (x, y, clip, expected) in [
            (-1, -1, Clip::NONE, [4, 0, 0, 0]),
            (1, 1, Clip::NONE, [0, 0, 0, 1]),
            (i32::MIN, 0, Clip::NONE, [0; 4]),
            (0, i32::MAX, Clip::NONE, [0; 4]),
            (0, 0, rect, [0, 2, 0, 4]),
            (0, 0, Clip::NONE.with_mask(&mask), [1, 0, 0, 4]),
        ] {
            let mut target = Pixmap::new(2, 2).unwrap();
            draw_image(&mut target, &image, x, y, 1.0, &clip).unwrap();
            let red: Vec<_> = target
                .data()
                .as_chunks::<4>()
                .0
                .iter()
                .map(|p| p[0])
                .collect();
            assert_eq!(red, expected);
        }
    }

    #[test]
    fn one_translucent_pixel_still_blends() {
        let black = Rgba8::new(0, 0, 0, 255);
        let mut image = Pixmap::filled(1027, 1, black).unwrap();
        for x in [0, 1023, 1024, 1026] {
            image.set_pixel(x, 0, black.with_alpha(254));
            let mut target = Pixmap::filled(1027, 1, Rgba8::new(255, 255, 255, 255)).unwrap();
            draw_image(&mut target, &image, 0, 0, 1.0, &Clip::NONE).unwrap();
            assert_eq!(target.pixel(x, 0), Some(Rgba8::new(1, 1, 1, 255)));
            image.set_pixel(x, 0, black);
        }
    }

    #[test]
    fn masked_image_scales_source_alpha() {
        let mut target = Pixmap::new(2, 1).unwrap();
        let img = Pixmap::filled(2, 1, Rgba8::new(10, 20, 30, 200)).unwrap();
        let mask = Mask::from_vec(2, 1, vec![255, 0]).unwrap();
        draw_image(&mut target, &img, 0, 0, 0.5, &Clip::NONE.with_mask(&mask)).unwrap();
        assert_eq!(target.pixel(0, 0), Some(Rgba8::new(10, 20, 30, 100)));
        assert_eq!(target.pixel(1, 0), Some(Rgba8::default()));
    }

    #[test]
    fn clipped_image_matches_the_visible_crop() {
        let image = Pixmap::from_vec(6, 5, (0..120).collect()).unwrap();
        let crop = image.copy_region(3, 2, 2, 2).unwrap();
        let mask = Mask::from_vec(4, 4, (0..16).map(|i| i * 17).collect()).unwrap();
        for clip in [Clip::NONE, Clip::NONE.with_mask(&mask)] {
            let mut target = Pixmap::filled(4, 4, Rgba8::new(10, 20, 30, 175)).unwrap();
            let mut expected = target.clone();
            draw_image(&mut expected, &crop, 1, 1, 0.65, &clip).unwrap();
            let clipped = Clip {
                rect: Some(ClipBox::new(1, 1, 3, 3)),
                ..clip
            };
            draw_image(&mut target, &image, -2, -1, 0.65, &clipped).unwrap();
            assert_eq!(target, expected);
        }
    }

    #[test]
    fn images_outside_the_target_draw_nothing() {
        let mut target = Pixmap::new(2, 2).unwrap();
        let image = Pixmap::filled(2, 2, Rgba8::new(1, 2, 3, 255)).unwrap();
        for offset in [i32::MIN, -2, 2, i32::MAX] {
            draw_image(&mut target, &image, offset, 0, 1.0, &Clip::NONE).unwrap();
            draw_image(&mut target, &image, 0, offset, 1.0, &Clip::NONE).unwrap();
        }
        assert_eq!(target, Pixmap::new(2, 2).unwrap());
    }

    #[test]
    fn empty_images_draw_nothing() {
        let mut target = Pixmap::new(2, 2).unwrap();
        for (w, h) in [(0, 0), (0, 3), (3, 0)] {
            let img = Pixmap::new(w, h).unwrap();
            draw_image(&mut target, &img, 0, 0, 1.0, &Clip::NONE).unwrap();
        }
        assert_eq!(target, Pixmap::new(2, 2).unwrap());
    }

    #[test]
    fn coverage_is_clipped() {
        let mut target = Pixmap::new(3, 1).unwrap();
        let glyph = Mask::from_vec(3, 1, vec![255, 255, 255]).unwrap();
        let clip = Clip::rect(ClipBox::new(1, 0, 2, 1));
        draw_coverage(&mut target, &glyph, 0, 0, Rgba::BLACK, &clip).unwrap();
        let alphas: Vec<u8> = target.data().chunks(4).map(|c| c[3]).collect();
        assert_eq!(alphas, vec![0, 255, 0]);
    }

    #[test]
    fn identity_sampling_reproduces_the_bitmap() {
        let src = Mask::from_vec(2, 1, vec![255, 100]).unwrap();
        let s =
            CoverageSampler::new(&src, &Affine2D::identity(), Rgba8::new(0, 0, 0, 255)).unwrap();
        let mut out = [Rgba8::default(); 3];
        s.generate(0, 0, &mut out);
        // spline36 at the pixel centres reproduces the pixels;
        // font_to_rgba: (255 * v) >> 8.
        assert_eq!(out.map(|c| c.a), [254, 99, 0]);
        assert!(
            CoverageSampler::new(&src, &Affine2D::scaling(0.0, 1.0), Rgba8::default()).is_none()
        );
    }
}
