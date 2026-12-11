//! Comparing the images of the examples: pixel by pixel, between the Rust
//! and the Python version of an example, and between a fresh rendering
//! and the committed image.

use std::fs;
use std::path::Path;

use pltrs::image::{ImageData, imread};
use pltrs::numeric::Grid;
use pltrs::testing::calculate_rms;

/// Converts a float channel in `[0, 1]` to a byte.
fn byte(channel: f32) -> u8 {
    (channel * 255.0).round() as u8
}

/// The colours of the image at `path` (a PNG, or the first frame of a
/// GIF), as bytes. The figures are opaque, so alpha is dropped.
fn colours(path: &Path) -> Result<Grid<[u8; 3]>, String> {
    let image = imread(path).map_err(|err| format!("cannot read {}: {err}", path.display()))?;
    match image {
        ImageData::RgbBytes(grid) => Ok(grid),
        ImageData::RgbaBytes(grid) => Ok(grid.map(|&[r, g, b, _]| [r, g, b])),
        ImageData::RgbF32(grid) => Ok(grid.map(|&[r, g, b]| [byte(r), byte(g), byte(b)])),
        ImageData::RgbaF32(grid) => Ok(grid.map(|&[r, g, b, _]| [byte(r), byte(g), byte(b)])),
        _ => Err(format!("{} is not a colour image", path.display())),
    }
}

/// The root mean square of the colour differences between the images at
/// `a` and `b`, on the 0–255 scale (matplotlib's `calculate_rms`, the
/// measure of the spec's pixel comparisons). Animations are compared by
/// their first frames.
pub(super) fn rms(a: &Path, b: &Path) -> Result<f64, String> {
    calculate_rms(&colours(a)?, &colours(b)?).map_err(|err| err.to_string())
}

/// Whether the files at `a` and `b` hold the same picture: the same
/// bytes, or PNG images with the same pixels. A PNG names the version of
/// pltrs in its `Software` text, so a new version changes the bytes of
/// each image and no pixel.
pub(super) fn same_picture(a: &Path, b: &Path) -> Result<bool, String> {
    let read = |path: &Path| {
        fs::read(path).map_err(|err| format!("cannot read {}: {err}", path.display()))
    };
    if read(a)? == read(b)? {
        return Ok(true);
    }
    let png = |path: &Path| path.extension().is_some_and(|ext| ext == "png");
    Ok(png(a) && png(b) && colours(a)? == colours(b)?)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_picture_is_the_same_under_another_software_text() {
        use pltrs::figure::PngMetadata;
        use pltrs::image::{ImsaveOptions, imsave};

        let dir = std::env::temp_dir().join(format!("pltrs-same-picture-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let save = |name: &str, red: u8, software: &str| {
            let path = dir.join(name);
            let options = ImsaveOptions {
                metadata: Some(PngMetadata::default().with("Software", software)),
                ..ImsaveOptions::default()
            };
            let pixels = Grid::from_vec(1, 2, vec![[red, 128, 255], [255, 0, 0]]).unwrap();
            imsave(&path, pixels, options).unwrap();
            path
        };
        let committed = save("committed.png", 0, "pltrs v0.1.0");
        let fresh = save("fresh.png", 0, "pltrs v0.1.1");
        let changed = save("changed.png", 1, "pltrs v0.1.1");
        assert_ne!(fs::read(&committed).unwrap(), fs::read(&fresh).unwrap());
        assert!(same_picture(&committed, &fresh).unwrap());
        assert!(!same_picture(&committed, &changed).unwrap());
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn float_channels_round_to_the_nearest_byte() {
        assert_eq!(byte(0.0), 0);
        assert_eq!(byte(1.0), 255);
        assert_eq!(byte(128.0 / 255.0), 128);
    }
}
