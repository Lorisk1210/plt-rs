//! Point and path containment (matplotlib's `_path.points_in_path`,
//! `point_in_path`, `point_on_path` and `path_in_path`).

use super::convert::{Vertex, VertexSource};
use super::outline::{Contour, Outline, Stroke};
use super::{Path, PathCode};
use crate::{Affine2D, Point};

// Limit the sorted (index, point) pairs to 768 KiB on 64-bit targets.
const POINTS_PER_BATCH: usize = 1 << 15;

/// The crossing-number test of `point_in_path_impl` (after Eric Haines).
/// A point is inside if any sub-path contains it. A closure or the end of
/// the stream closes the sub-path. A move leaves it open.
/// Points with a non-finite coordinate are never inside.
fn crossings<I: VertexSource>(
    points: &[Point],
    path: &mut I,
    vertices: usize,
    inside: &mut [bool],
) {
    let mut subpath = vec![false; points.len()];
    let mut by_y = Vec::new();
    let mut edges = 0_usize;
    path.rewind();
    let mut pending_move = None;
    loop {
        let start = match pending_move.take() {
            Some(p) => p,
            None => match path.next() {
                None => break,
                Some(v) if v.code == PathCode::ClosePoly => continue,
                Some(v) => v.point,
            },
        };
        let mut v0 = start;
        let mut stream_ended = false;
        loop {
            let (v1, close) = match path.next() {
                None => {
                    stream_ended = true;
                    (start, true)
                }
                Some(Vertex {
                    code: PathCode::ClosePoly,
                    ..
                }) => (start, true),
                Some(Vertex {
                    code: PathCode::MoveTo,
                    point,
                }) => {
                    pending_move = Some(point);
                    break;
                }
                Some(v) => (v.point, false),
            };
            // A scan costs less than a sort for short paths and small batches.
            // Delay the sort so a first rectangle can finish the whole query.
            edges += 1;
            if edges == 8 && points.len() >= 32 && vertices >= 64 {
                by_y = sorted_points(points);
                // Reorder the flags for the edges we already tested.
                // Keep the result in input order across all sub-paths.
                subpath = by_y.iter().map(|&(i, _)| subpath[i]).collect();
            }
            cross_edge(points, &by_y, &mut subpath, v0, v1);
            v0 = v1;
            if close {
                break;
            }
        }
        let mut all_inside = true;
        if by_y.is_empty() {
            for ((p, hit), &flag) in points.iter().zip(inside.iter_mut()).zip(&subpath) {
                *hit |= flag;
                all_inside &= *hit || !p.is_finite();
            }
        } else {
            for (&(i, _), &flag) in by_y.iter().zip(&subpath) {
                inside[i] |= flag;
                all_inside &= inside[i];
            }
        }
        if stream_ended || all_inside {
            break;
        }
        subpath.fill(false);
    }
}

fn sorted_points(points: &[Point]) -> Vec<(usize, Point)> {
    let mut by_y = Vec::with_capacity(points.len());
    by_y.extend(
        points
            .iter()
            .copied()
            .enumerate()
            .filter(|(_, p)| p.is_finite()),
    );
    by_y.sort_unstable_by(|(_, a), (_, b)| a.y.total_cmp(&b.y));
    by_y
}

fn cross_edge(
    points: &[Point],
    by_y: &[(usize, Point)],
    subpath: &mut [bool],
    v0: Point,
    v1: Point,
) {
    if !by_y.is_empty() {
        // Each endpoint is at or above a prefix of the sorted points.
        // Only points between the two cuts can cross. Use >= for both
        // cuts so equal heights, including signed zeros, stay together.
        let a = by_y.partition_point(|(_, p)| v0.y >= p.y);
        let b = by_y.partition_point(|(_, p)| v1.y >= p.y);
        let range = a.min(b)..a.max(b);
        for (&(_, p), flag) in by_y[range.clone()].iter().zip(&mut subpath[range]) {
            *flag ^= crosses(v0, v1, p, a < b);
        }
        return;
    }
    for (&p, flag) in points.iter().zip(subpath) {
        let yflag1 = v1.y >= p.y;
        if (v0.y >= p.y) != yflag1 && p.is_finite() {
            *flag ^= crosses(v0, v1, p, yflag1);
        }
    }
}

/// Whether the edge `v0 → v1` (straddling the horizontal through `t`)
/// crosses the ray from `t` towards +x.
fn crosses(v0: Point, v1: Point, t: Point, yflag1: bool) -> bool {
    ((v1.y - t.y) * (v0.x - v1.x) >= (v1.x - t.x) * (v0.y - v1.y)) == yflag1
}

impl Path {
    /// The transformed, NaN-free, flattened stream all containment tests
    /// start from.
    fn containment_stream(&self, transform: &Affine2D) -> impl VertexSource + '_ {
        self.iter_vertices()
            .transform(*transform)
            .remove_nans(true, self.codes.is_some())
            .flatten_curves(true)
    }

    /// Whether the area enclosed by the path contains `point` (matplotlib's
    /// `Path.contains_point`); see [`contains_points`](Self::contains_points).
    pub fn contains_point(&self, point: Point, transform: Option<&Affine2D>, radius: f64) -> bool {
        self.contains_points(&[point], transform, radius)[0]
    }

    /// matplotlib's `Path.contains_points`.
    ///
    /// The path is transformed by `transform`, cleaned of non-finite
    /// vertices and flattened. A move leaves the preceding sub-path open.
    /// A point is inside if any sub-path contains it by the crossing-number
    /// rule (holes do not exclude points). A non-zero `radius` first
    /// offsets each sub-path by `radius / 2` with Agg's contour generator:
    /// like matplotlib, this grows counter-clockwise sub-paths and shrinks
    /// clockwise ones for positive radii. Paths with fewer than three
    /// vertices contain nothing.
    pub fn contains_points(
        &self,
        points: &[Point],
        transform: Option<&Affine2D>,
        radius: f64,
    ) -> Vec<bool> {
        let mut inside = vec![false; points.len()];
        if self.len() < 3 {
            return inside;
        }
        for (batch, hits) in points
            .chunks(POINTS_PER_BATCH)
            .zip(inside.chunks_mut(POINTS_PER_BATCH))
        {
            // Each batch needs a fresh stream, even if the last one stopped early.
            let mut stream = self.containment_stream(transform.unwrap_or(&Affine2D::IDENTITY));
            if radius == 0.0 {
                crossings(batch, &mut stream, self.len(), hits);
            } else {
                crossings(
                    batch,
                    &mut Outline::new(stream, Contour::new(radius)),
                    self.len(),
                    hits,
                );
            }
        }
        inside
    }

    /// Whether this path contains every vertex of `other` transformed by
    /// `transform` (matplotlib's `Path.contains_path`).
    ///
    /// The vertices tested are those of `other`'s NaN-free, flattened
    /// stream, including the stored coordinates of closures, as in
    /// matplotlib. An empty `other` is contained in any path with at least
    /// three vertices.
    pub fn contains_path(&self, other: &Self, transform: Option<&Affine2D>) -> bool {
        if self.len() < 3 {
            return false;
        }
        let points: Vec<Point> = other
            .containment_stream(transform.unwrap_or(&Affine2D::IDENTITY))
            .map(|v| v.point)
            .collect();
        self.contains_points(&points, None, 0.0)
            .into_iter()
            .all(|inside| inside)
    }

    /// Whether `point` lies on the path stroked with a line `2 * radius`
    /// wide (butt caps, miter joins), after transforming the path by
    /// `transform` (matplotlib's `point_on_path`, used to pick unfilled
    /// collections).
    pub fn stroke_contains_point(&self, point: Point, transform: &Affine2D, radius: f64) -> bool {
        let stream = self.containment_stream(transform);
        let mut inside = [false];
        crossings(
            &[point],
            &mut Outline::new(stream, Stroke::new(radius * 2.0)),
            self.len(),
            &mut inside,
        );
        inside[0]
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn p(x: f64, y: f64) -> Point {
        Point::new(x, y)
    }

    fn clockwise_square() -> Path {
        Path::polygon([p(0.0, 0.0), p(0.0, 1.0), p(1.0, 1.0), p(1.0, 0.0)])
    }

    #[test]
    fn crossing_rule() {
        let sq = Path::unit_rectangle();
        assert_eq!(
            sq.contains_points(&[p(0.5, 0.5), p(1.5, 0.5), p(f64::NAN, 0.5)], None, 0.0),
            vec![true, false, false]
        );
        assert!(
            !Path::polyline(vec![p(0.0, 0.0), p(1.0, 1.0)]).contains_point(p(0.5, 0.5), None, 0.0)
        );
    }

    #[test]
    fn adjacent_edges_share_one_crossing_at_each_height() {
        // A move leaves the vertical line open. Each upward edge includes
        // its upper endpoint and excludes its lower endpoint.
        let edge = Path::polyline((-40..=40).map(|i| p(2.0, f64::from(i))).collect());
        let path = Path::compound([&edge, &Path::unit_rectangle()]);
        let points = [
            p(-1.0, 0.0),
            p(-1.0, -0.0),
            p(-1.0, -40.0),
            p(-1.0, (-40.0_f64).next_up()),
            p(-1.0, 40.0),
            p(-1.0, 40.0_f64.next_up()),
            p(3.0, -35.0),
            p(-1.0, -35.0),
            p(f64::NEG_INFINITY, 0.0),
            p(1.0, f64::NAN),
        ];
        let expected = [
            true, true, false, true, true, false, false, true, false, false,
        ];
        assert_eq!(
            path.contains_points(&points.repeat(8), None, 0.0),
            expected.repeat(8)
        );
    }

    #[test]
    fn stop_when_all_finite_points_are_inside() {
        let square = Path::unit_rectangle();
        let path = Path::compound([&square; 20]);
        let mut stream = path.iter_vertices();
        let points = [p(0.5, 0.5), p(f64::NAN, 0.5)].repeat(32);
        let mut inside = vec![false; points.len()];
        crossings(&points, &mut stream, path.len(), &mut inside);
        assert_eq!(inside, [true, false].repeat(32));
        assert_eq!(stream.count(), path.len() - square.len());
    }

    #[test]
    fn batches_restart_the_path_after_an_early_exit() {
        let circle = Path::unit_circle();
        let path = Path::compound([&Path::unit_rectangle(), &circle, &circle, &circle]);
        // The first batch stops at the rectangle. The second needs the circle.
        let mut points = vec![p(0.5, 0.5); POINTS_PER_BATCH];
        points.extend([p(-0.5, 0.0), p(f64::NAN, 1.0)].repeat(POINTS_PER_BATCH / 2));
        points.extend([p(2.0, 0.0), p(0.9, 0.9)]);
        let mut expected = vec![true; POINTS_PER_BATCH];
        expected.extend([true, false].repeat(POINTS_PER_BATCH / 2));
        expected.extend([false, true]);
        for radius in [0.0, -0.1, 0.1] {
            assert_eq!(path.contains_points(&points, None, radius), expected);
        }
    }

    #[test]
    fn batch_matches_single_points_after_transform_and_offset() {
        let zigzag = Path::polygon((0..80).map(|i| p(f64::from(i), f64::from(i % 2))));
        let path = Path::compound([&Path::unit_circle(), &zigzag]);
        let transform = Affine2D::scaling(0.5, -2.0).translate(1.0, 1.0);
        let points: Vec<_> = (0..100)
            .map(|i| p(f64::from(i) / 3.0, f64::from(i % 7) * 0.5 - 1.5))
            .collect();
        for radius in [0.0, -0.2, 0.2] {
            let expected: Vec<_> = points
                .iter()
                .map(|&point| path.contains_point(point, Some(&transform), radius))
                .collect();
            assert_eq!(
                path.contains_points(&points, Some(&transform), radius),
                expected
            );
        }
    }

    #[test]
    fn radius_sign_follows_orientation() {
        let outside = p(1.1, 0.5);
        let inside = p(0.9, 0.5);
        assert!(Path::unit_rectangle().contains_point(outside, None, 0.5));
        assert!(!Path::unit_rectangle().contains_point(inside, None, -0.5));
        assert!(!clockwise_square().contains_point(inside, None, 0.5));
        assert!(clockwise_square().contains_point(outside, None, -0.5));
    }

    #[test]
    fn holes_do_not_exclude_points() {
        let donut = Path::compound([
            &Path::polygon([p(0.0, 0.0), p(4.0, 0.0), p(4.0, 4.0), p(0.0, 4.0)]),
            &Path::polygon([p(1.0, 1.0), p(1.0, 3.0), p(3.0, 3.0), p(3.0, 1.0)]),
        ]);
        assert!(donut.contains_point(p(2.0, 2.0), None, 0.0));
    }

    #[test]
    fn subpaths_ended_by_a_move_stay_open() {
        // The missing edge (0, 2) → (0, 0) is not tested: (-1, 1) is "inside".
        let path = Path::new(
            vec![
                p(0.0, 0.0),
                p(2.0, 0.0),
                p(2.0, 2.0),
                p(0.0, 2.0),
                p(5.0, 5.0),
                p(6.0, 5.0),
            ],
            vec![
                PathCode::MoveTo,
                PathCode::LineTo,
                PathCode::LineTo,
                PathCode::LineTo,
                PathCode::MoveTo,
                PathCode::LineTo,
            ],
        )
        .expect("valid");
        assert!(path.contains_point(p(-1.0, 1.0), None, 0.0));
    }

    #[test]
    fn containment_of_paths() {
        let small = Path::polygon([p(0.25, 0.25), p(0.75, 0.25), p(0.75, 0.75), p(0.25, 0.75)]);
        assert!(Path::unit_rectangle().contains_path(&small, None));
        assert!(!small.contains_path(&Path::unit_rectangle(), None));
        let shifted = Affine2D::translation(2.0, 0.0);
        assert!(!Path::unit_rectangle().contains_path(&small, Some(&shifted)));
        assert!(Path::unit_rectangle().contains_path(&Path::default(), None));
    }

    #[test]
    fn stroke_hit_test() {
        let line = Path::polyline(vec![p(0.0, 0.0), p(10.0, 0.0)]);
        let id = Affine2D::IDENTITY;
        assert!(line.stroke_contains_point(p(5.0, 0.4), &id, 0.5));
        assert!(!line.stroke_contains_point(p(5.0, 0.6), &id, 0.5));
        // Butt caps: no extension beyond the end points.
        assert!(!line.stroke_contains_point(p(10.2, 0.0), &id, 0.5));
    }
}
