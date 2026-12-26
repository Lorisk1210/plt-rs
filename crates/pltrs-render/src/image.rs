//! Raster images handed to renderers.

use std::fmt;

/// An RGBA8 image with straight alpha, rows stored top to bottom.
#[derive(Clone, PartialEq, Eq)]
pub struct RgbaImage {
    width: usize,
    height: usize,
    data: Vec<u8>,
}

impl fmt::Debug for RgbaImage {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("RgbaImage")
            .field("width", &self.width)
            .field("height", &self.height)
            .finish_non_exhaustive()
    }
}

/// The pixel buffer does not match the declared dimensions.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ImageSizeError {
    /// Bytes required (`width * height * 4`).
    pub expected: usize,
    /// Bytes supplied.
    pub actual: usize,
}

impl fmt::Display for ImageSizeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            f,
            "RGBA image needs {} bytes, got {}",
            self.expected, self.actual
        )
    }
}

impl std::error::Error for ImageSizeError {}

impl RgbaImage {
    /// Wraps `data` (`width * height * 4` bytes, row-major, top row first).
    pub fn new(width: usize, height: usize, data: Vec<u8>) -> Result<Self, ImageSizeError> {
        let expected = width * height * 4;
        if data.len() == expected {
            Ok(Self {
                width,
                height,
                data,
            })
        } else {
            Err(ImageSizeError {
                expected,
                actual: data.len(),
            })
        }
    }

    /// A fully transparent image.
    pub fn transparent(width: usize, height: usize) -> Self {
        Self {
            width,
            height,
            data: vec![0; width * height * 4],
        }
    }

    /// Width in pixels.
    pub const fn width(&self) -> usize {
        self.width
    }

    /// Height in pixels.
    pub const fn height(&self) -> usize {
        self.height
    }

    /// The raw RGBA bytes.
    pub fn data(&self) -> &[u8] {
        &self.data
    }

    /// Mutable raw RGBA bytes.
    pub fn data_mut(&mut self) -> &mut [u8] {
        &mut self.data
    }

    /// Consumes the image, returning its bytes.
    pub fn into_data(self) -> Vec<u8> {
        self.data
    }

    /// The smallest box `(left, top, right, bottom)` (ends exclusive)
    /// holding every pixel that is not fully transparent; `None` when all
    /// are (matplotlib's `cbook._get_nonzero_slices` of the alpha
    /// channel).
    pub fn opaque_bounds(&self) -> Option<(usize, usize, usize, usize)> {
        const BLOCK: usize = 32;
        // A bitwise OR of packed pixels combines the alpha bytes independently of RGB.
        let has_alpha = |pixels: &[[u8; 4]]| {
            let rgba = pixels
                .iter()
                .fold(0, |bits, &p| bits | u32::from_ne_bytes(p));
            rgba.to_ne_bytes()[3] != 0
        };
        let visible = |p: &[u8; 4]| p[3] != 0;

        // Skip transparent blocks, then find the first and last visible pixels.
        let (pixels, _) = self.data.as_chunks::<4>();
        let (front, _) = pixels.as_chunks::<BLOCK>();
        let (_, back) = pixels.as_rchunks::<BLOCK>();
        let clear = |&block: &&[_; BLOCK]| !has_alpha(block);
        let head = front.iter().take_while(clear).count() * BLOCK;
        let first = head + pixels[head..].iter().position(visible)?;
        let tail = back.iter().rev().take_while(clear).count() * BLOCK;
        let last = pixels[..pixels.len() - tail].iter().rposition(visible)?;

        let width = self.width;
        let top = first / width;
        let bottom = last / width + 1;
        let (first_x, last_x) = (first % width, last % width);
        let mut left = first_x.min(last_x);
        let mut right = first_x.max(last_x) + 1;

        // Only pixels outside the known column bounds can widen the box.
        for row in pixels[top * width..bottom * width].chunks_exact(width) {
            if left == 0 && right == width {
                break;
            }
            if has_alpha(&row[..left]) {
                left = row.iter().position(visible)?;
            }
            if has_alpha(&row[right..]) {
                right = row.iter().rposition(visible)? + 1;
            }
        }
        Some((left, top, right, bottom))
    }

    /// The part `(left, top, right, bottom)` (ends exclusive) of the
    /// image, which must lie inside it.
    pub(crate) fn crop(&self, (left, top, right, bottom): (usize, usize, usize, usize)) -> Self {
        let data: Vec<u8> = (top..bottom)
            .flat_map(|y| {
                self.data[(y * self.width + left) * 4..(y * self.width + right) * 4].iter()
            })
            .copied()
            .collect();
        Self::new(right - left, bottom - top, data).expect("the crop holds its own pixels")
    }

    /// The pixel at `(x, y)` (top-left origin), if in bounds.
    pub fn pixel(&self, x: usize, y: usize) -> Option<[u8; 4]> {
        (x < self.width && y < self.height).then(|| {
            let i = (y * self.width + x) * 4;
            [
                self.data[i],
                self.data[i + 1],
                self.data[i + 2],
                self.data[i + 3],
            ]
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn crops_to_the_opaque_pixels() {
        let mut data = vec![0; 4 * 3 * 4];
        data[(4 + 2) * 4 + 3] = 255;
        let image = RgbaImage::new(4, 3, data).unwrap();
        assert_eq!(image.opaque_bounds(), Some((2, 1, 3, 2)));
        assert_eq!(image.crop((2, 1, 3, 2)).data(), &[0, 0, 0, 255]);
        assert_eq!(RgbaImage::transparent(2, 2).opaque_bounds(), None);
    }

    #[test]
    fn empty_dimensions_have_no_bounds() {
        for (width, height) in [(0, 0), (0, usize::MAX), (usize::MAX, 0)] {
            assert_eq!(RgbaImage::transparent(width, height).opaque_bounds(), None);
        }
    }

    #[test]
    fn bounds_use_only_alpha_at_each_pixel() {
        for width in [1, 3, 31, 32, 33, 65] {
            let mut image = RgbaImage::new(width, 5, [255, 128, 1, 0].repeat(width * 5)).unwrap();
            assert_eq!(image.opaque_bounds(), None);
            for i in 0..width * 5 {
                let (x, y) = (i % width, i / width);
                image.data_mut()[i * 4 + 3] = 1;
                assert_eq!(image.opaque_bounds(), Some((x, y, x + 1, y + 1)));
                image.data_mut()[i * 4 + 3] = 0;
            }
        }
    }

    #[test]
    fn middle_rows_can_widen_both_sides_of_the_box() {
        let mut image = RgbaImage::transparent(129, 7);
        for (x, y) in [(80, 1), (48, 5), (32, 2), (96, 2), (3, 4), (126, 4)] {
            image.data_mut()[(y * 129 + x) * 4 + 3] = 128;
        }
        assert_eq!(image.opaque_bounds(), Some((3, 1, 127, 6)));
    }

    #[test]
    fn size_validation_and_access() {
        assert_eq!(
            RgbaImage::new(2, 2, vec![0; 15]),
            Err(ImageSizeError {
                expected: 16,
                actual: 15
            })
        );
        let mut img = RgbaImage::transparent(2, 1);
        img.data_mut()[4..8].copy_from_slice(&[1, 2, 3, 4]);
        assert_eq!(img.pixel(1, 0), Some([1, 2, 3, 4]));
        assert_eq!(img.pixel(2, 0), None);
    }
}
