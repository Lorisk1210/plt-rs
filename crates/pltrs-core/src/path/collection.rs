//! The geometry of path collections as matplotlib's `_path` combines it:
//! extents (`get_path_collection_extents`) and picking
//! (`point_in_path_collection`).

use std::fmt;

use super::extents::DataLimits;
use super::{Path, PathCode, Segment};
use crate::{Affine2D, Point};

/// Why collection extents could not be computed.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CollectionError {
    /// The collection has no paths.
    NoPaths,
    /// The collection has no offsets.
    NoOffsets,
}

impl fmt::Display for CollectionError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::NoPaths => "no paths provided",
            Self::NoOffsets => "no offsets provided",
        })
    }
}

impl std::error::Error for CollectionError {}

/// Paths, per-item transforms and offsets, combined like a matplotlib
/// collection: item `i` uses `paths[i % len]`, `transforms[i % len]` and
/// `offsets[i % len]`, for `max(paths, offsets)` items.
#[derive(Clone, Copy, Debug)]
pub struct CollectionGeometry<'a> {
    /// The collection's transform (data to display for the paths).
    pub master_transform: Affine2D,
    /// The item shapes.
    pub paths: &'a [Path],
    /// Per-item transforms; when non-empty they replace the master
    /// transform for extents and precede it for picking, as in matplotlib.
    pub transforms: &'a [Affine2D],
    /// Per-item offsets, mapped by `offset_transform`.
    pub offsets: &'a [Point],
    /// The transform applied to the offsets.
    pub offset_transform: Affine2D,
}

impl CollectionGeometry<'_> {
    fn item_count(&self) -> usize {
        self.paths.len().max(self.offsets.len())
    }

    /// Item `i`'s path and the transform `base` followed by its offset.
    fn item(&self, i: usize, base: Affine2D) -> (&Path, Affine2D) {
        let path = &self.paths[i % self.paths.len()];
        let transform = if self.offsets.is_empty() {
            base
        } else {
            let offset = self
                .offset_transform
                .agg_transform_point(self.offsets[i % self.offsets.len()]);
            base.agg_then(Affine2D::translation(offset.x, offset.y))
        };
        (path, transform)
    }

    /// The per-item transform, or `None` without per-item transforms.
    fn item_transform(&self, i: usize) -> Option<Affine2D> {
        let count = self.transforms.len().min(self.item_count());
        (count > 0).then(|| self.transforms[i % count])
    }

    /// matplotlib's `get_path_collection_extents`: the limits (with
    /// `minpos`) of every transformed, offset item path, curve control
    /// points included.
    pub fn extents(&self) -> Result<DataLimits, CollectionError> {
        if self.paths.is_empty() {
            return Err(CollectionError::NoPaths);
        }
        if self.offsets.is_empty() {
            return Err(CollectionError::NoOffsets);
        }
        let mut limits = DataLimits::NULL;
        for i in 0..self.item_count() {
            let base = self.item_transform(i).unwrap_or(self.master_transform);
            let (path, transform) = self.item(i, base);
            limits.update_from_transformed_path(path, &transform);
        }
        Ok(limits)
    }

    /// matplotlib's `point_in_path_collection`: the indices of the items
    /// hit by `point` (in display coordinates). Filled items are tested
    /// with [`Path::contains_point`] grown by `radius`; unfilled ones with
    /// [`Path::stroke_contains_point`] (a stroke `2 * radius` wide).
    pub fn pick(&self, point: Point, radius: f64, filled: bool) -> Vec<usize> {
        self.pick_with(point, radius, filled, |i| {
            let base = self
                .item_transform(i)
                .map_or(self.master_transform, |t| t.agg_then(self.master_transform));
            self.item(i, base).1
        })
    }

    /// Like [`pick`](Self::pick), with the affine products of the collection
    /// artist. These can round differently from Agg's products in `_path`.
    pub fn pick_as_artist(&self, point: Point, radius: f64, filled: bool) -> Vec<usize> {
        self.pick_with(point, radius, filled, |i| {
            let offset = if self.offsets.is_empty() {
                Point::ORIGIN
            } else {
                self.offset_transform
                    .transform_point(self.offsets[i % self.offsets.len()])
            };
            self.item_transform(i)
                .unwrap_or_default()
                .then(self.master_transform)
                .then(Affine2D::translation(offset.x, offset.y))
        })
    }

    fn pick_with(
        &self,
        point: Point,
        radius: f64,
        filled: bool,
        transform: impl Fn(usize) -> Affine2D,
    ) -> Vec<usize> {
        if self.paths.is_empty() {
            return Vec::new();
        }
        let marker = match self.paths {
            [path] if self.offsets.len() > 1 => MarkerBounds::new(path, point, radius, filled),
            _ => None,
        };
        let mut previous = None;
        (0..self.item_count())
            .filter(|&i| {
                let transform = transform(i);
                if let Some(marker) = &marker {
                    if marker.misses(&transform) {
                        return false;
                    }
                    // Coincident markers can share the exact hit test.
                    if let Some((last, hit)) = previous
                        && last == transform.values().map(f64::to_bits)
                    {
                        return hit;
                    }
                }
                let path = &self.paths[i % self.paths.len()];
                let hit = if filled {
                    path.contains_point(point, Some(&transform), radius)
                } else {
                    path.stroke_contains_point(point, &transform, radius)
                };
                if marker.is_some() {
                    previous = Some((transform.values().map(f64::to_bits), hit));
                }
                hit
            })
            .collect()
    }
}

/// Bounds for a single closed marker repeated at many offsets.
struct MarkerBounds {
    extent: Point,
    point: Point,
    half_width: f64,
    check_x: bool,
}

impl MarkerBounds {
    // At this scale two pixels cover rounding in the transform and the
    // outline. Keep very small widths out of the miter divisions.
    const LIMIT: f64 = 1e9;

    fn new(path: &Path, point: Point, radius: f64, filled: bool) -> Option<Self> {
        let half_width = if filled {
            radius.abs() * 0.5
        } else {
            radius.abs()
        };
        if !(point.x.abs() <= Self::LIMIT && point.y.abs() <= Self::LIMIT) {
            return None;
        }
        if !(filled && radius == 0.0 || (1e-6..=Self::LIMIT).contains(&half_width)) {
            return None;
        }
        // A move can end an open subpath whose crossing test accepts
        // points arbitrarily far to the left. Reject incomplete curves too.
        let [PathCode::MoveTo, middle @ .., PathCode::ClosePoly] = path.codes()? else {
            return None;
        };
        if middle
            .iter()
            .any(|c| matches!(c, PathCode::MoveTo | PathCode::ClosePoly))
            || path.segments().last() != Some(Segment::Close)
        {
            return None;
        }
        let mut extent = Point::ORIGIN;
        for &p in path.vertices() {
            if !p.is_finite() {
                return None;
            }
            extent.x = extent.x.max(p.x.abs());
            extent.y = extent.y.max(p.y.abs());
        }
        Some(Self {
            extent,
            point,
            half_width,
            // A crossing needs one end below point.y. A processor that
            // flushes subnormals to zero can lose the vertical difference
            // between two normal endpoints. At y = 0 the lower endpoint
            // must still be strictly negative, so the span survives.
            check_x: point.y == 0.0 || (point.y - point.y.next_down()).is_normal(),
        })
    }

    fn misses(&self, transform: &Affine2D) -> bool {
        let [a, b, c, d, x, y] = transform.values();
        // Subdivision uses midpoints, so the control points bound the curve.
        let w = a.abs() * self.extent.x + c.abs() * self.extent.y;
        let h = b.abs() * self.extent.x + d.abs() * self.extent.y;
        if !(x.abs() <= Self::LIMIT
            && y.abs() <= Self::LIMIT
            && w <= Self::LIMIT
            && h <= Self::LIMIT)
        {
            return false;
        }
        // Agg can extend a clipped miter by four half widths from an
        // offset vertex. An inner miter can reach the shorter adjacent
        // segment, at most the diagonal of the marker box.
        let pad = if self.half_width == 0.0 {
            0.0
        } else {
            (5.0 * self.half_width).max(3.0 * w.max(h))
        };
        (self.point.y - y).abs() > h + pad + 2.0
            || (self.check_x && (self.point.x - x).abs() > w + pad + 2.0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Bbox;

    #[test]
    fn repeated_markers_match_individual_picks() {
        let offsets = [
            Point::ORIGIN,
            Point::ORIGIN,
            Point::new(1.0, -0.5),
            Point::new(1.0, -0.5),
            Point::new(200.0, 0.0),
            Point::new(0.0, -200.0),
            Point::new(f64::NAN, 1.0),
            Point::new(1e200, -1e200),
        ];
        let transforms = [
            Affine2D::scaling(4.0, 4.0),
            Affine2D::scaling(0.5, 0.5),
            Affine2D::scaling(-2.0, 3.0),
            Affine2D::scaling(-2.0, 3.0),
        ];
        for path in [Path::unit_circle(), Path::unit_regular_star(5, 0.01)] {
            let geometry = CollectionGeometry {
                paths: &[path],
                transforms: &transforms,
                master_transform: Affine2D::IDENTITY.skew(0.3, -0.2),
                offsets: &offsets,
                offset_transform: Affine2D::translation(10.0, 20.0),
            };
            for (radius, filled) in [(0.0, true), (-0.5, true), (5.0, false), (0.0, false)] {
                let at = Point::new(12.0, 20.0);
                for pick in [CollectionGeometry::pick, CollectionGeometry::pick_as_artist] {
                    let expected: Vec<_> = offsets
                        .iter()
                        .enumerate()
                        .filter_map(|(i, offset)| {
                            let item = CollectionGeometry {
                                offsets: std::slice::from_ref(offset),
                                transforms: std::slice::from_ref(&transforms[i % transforms.len()]),
                                ..geometry
                            };
                            (!pick(&item, at, radius, filled).is_empty()).then_some(i)
                        })
                        .collect();
                    assert_eq!(pick(&geometry, at, radius, filled), expected);
                }
            }
        }
    }

    #[test]
    fn a_subnormal_edge_can_count_a_crossing_outside_the_marker() {
        let p = Point::new;
        let h = f64::from_bits(1);
        let path = Path::polygon([p(0.0, 0.0), p(0.125, 0.0), p(0.125, h), p(0.0, h)]);
        let geometry = CollectionGeometry {
            paths: &[path],
            transforms: &[],
            master_transform: Affine2D::IDENTITY,
            offsets: &[Point::ORIGIN, p(10.0, 0.0)],
            offset_transform: Affine2D::IDENTITY,
        };
        // One of the crossing products rounds to zero.
        assert_eq!(geometry.pick(p(-0.4375, h), 0.0, true), [0]);
    }

    #[test]
    fn normal_endpoints_can_have_a_subnormal_difference() {
        let p = Point::new;
        let lo = f64::MIN_POSITIVE;
        let hi = lo.next_up();
        let path = Path::polygon([p(0.0, lo), p(1.0, lo), p(1.0, hi), p(0.0, hi)]);
        let bounds = MarkerBounds::new(&path, p(-100.0, hi), 0.0, true).unwrap();
        // A processor that flushes the difference to zero counts one
        // crossing. Only the exact test can decide this case.
        assert!(!bounds.misses(&Affine2D::IDENTITY));
        assert!(bounds.misses(&Affine2D::translation(0.0, 100.0)));
    }

    #[test]
    fn a_clipped_miter_can_reach_four_half_widths_past_the_tip() {
        let p = Point::new;
        let path = Path::polygon([p(0.0, -0.001), p(1.0, 0.0), p(0.0, 0.001)]);
        let geometry = CollectionGeometry {
            paths: &[path],
            transforms: &[],
            master_transform: Affine2D::IDENTITY,
            offsets: &[p(0.0, 2.0), p(100.0, 2.0)],
            offset_transform: Affine2D::IDENTITY,
        };
        assert_eq!(geometry.pick(p(20.5, 2.0), 5.0, false), [0]);
    }

    #[test]
    fn a_move_can_leave_a_marker_open_to_the_left() {
        let p = Point::new;
        let path = Path::compound([
            &Path::polyline(vec![p(0.0, 0.0), p(2.0, 0.0), p(2.0, 2.0)]),
            &Path::unit_rectangle(),
        ]);
        let geometry = CollectionGeometry {
            paths: &[path],
            transforms: &[],
            master_transform: Affine2D::IDENTITY,
            offsets: &[p(100.0, 0.0), p(200.0, 0.0)],
            offset_transform: Affine2D::IDENTITY,
        };
        assert_eq!(geometry.pick(p(0.0, 1.0), 0.0, true), [0, 1]);
    }

    #[test]
    fn per_item_transforms_replace_or_precede_the_master() {
        let paths = [Path::unit_rectangle()];
        let scale = [Affine2D::scaling(2.0, 2.0)];
        let geometry = CollectionGeometry {
            master_transform: Affine2D::translation(10.0, 0.0),
            paths: &paths,
            transforms: &scale,
            offsets: &[Point::ORIGIN],
            offset_transform: Affine2D::IDENTITY,
        };
        let limits = geometry.extents().expect("non-empty");
        assert_eq!(limits.bbox, Bbox::from_extents(0.0, 0.0, 2.0, 2.0));
        assert_eq!(geometry.pick(Point::new(11.5, 0.5), 0.0, true), vec![0]);
        assert_eq!(
            geometry.pick(Point::new(1.5, 0.5), 0.0, true),
            Vec::<usize>::new()
        );
    }

    #[test]
    fn offsets_repeat_paths() {
        let paths = [Path::unit_rectangle()];
        let offsets = [Point::new(0.0, 0.0), Point::new(5.0, 0.0)];
        let geometry = CollectionGeometry {
            master_transform: Affine2D::IDENTITY,
            paths: &paths,
            transforms: &[],
            offsets: &offsets,
            offset_transform: Affine2D::IDENTITY,
        };
        assert_eq!(geometry.pick(Point::new(5.5, 1.2), 0.3, false), vec![1]);
        assert_eq!(
            geometry.extents().map(|l| l.bbox),
            Ok(Bbox::from_extents(0.0, 0.0, 6.0, 1.0))
        );
        let empty = CollectionGeometry {
            paths: &[],
            ..geometry
        };
        assert_eq!(empty.extents(), Err(CollectionError::NoPaths));
    }
}
