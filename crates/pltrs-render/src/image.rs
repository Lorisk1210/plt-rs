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

fn has_alpha(pixels: &[[u8; 4]]) -> bool {
    // OR whole pixels so the scan needs no branch for each alpha byte.
    let channels = pixels.iter().fold(0, |acc, &p| acc | u32::from_ne_bytes(p));
    channels.to_ne_bytes()[3] != 0
}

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
        if self.data.is_empty() {
            return None;
        }
        let pixels = self.data.as_chunks::<4>().0;
        let rows = pixels.chunks_exact(self.width);
        let top = rows.clone().position(has_alpha)?;
        let bottom = rows.clone().rposition(has_alpha)? + 1;

        // Only pixels outside the current bounds can extend them.
        let (mut left, mut right) = (self.width, 0);
        for row in rows.skip(top).take(bottom - top) {
            if has_alpha(&row[..left]) {
                left = row[..left].iter().position(|p| p[3] != 0)?;
            }
            if has_alpha(&row[right..]) {
                right += row[right..].iter().rposition(|p| p[3] != 0)? + 1;
            }
            if left == 0 && right == self.width {
                break;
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
    fn bounds_include_faint_pixels_and_ignore_transparent_colors() {
        let mut image = RgbaImage::new(7, 6, [255, 255, 255, 0].repeat(7 * 6)).unwrap();
        assert_eq!(image.opaque_bounds(), None);
        for (x, y, alpha) in [(3, 1, 255), (1, 2, 1), (5, 4, 128)] {
            image.data_mut()[(y * 7 + x) * 4 + 3] = alpha;
        }
        assert_eq!(image.opaque_bounds(), Some((1, 1, 6, 5)));
    }

    #[test]
    fn bounds_keep_the_last_visible_row_after_reaching_both_sides() {
        let mut image = RgbaImage::transparent(3, 5);
        image.data_mut()[..3 * 4].fill(255);
        image.data_mut()[(3 * 3 + 1) * 4 + 3] = 1;
        assert_eq!(image.opaque_bounds(), Some((0, 0, 3, 4)));
    }

    #[test]
    fn empty_images_have_no_bounds() {
        assert_eq!(RgbaImage::transparent(0, 3).opaque_bounds(), None);
        assert_eq!(RgbaImage::transparent(3, 0).opaque_bounds(), None);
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
