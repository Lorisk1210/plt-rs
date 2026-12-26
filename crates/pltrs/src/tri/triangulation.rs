//! The [`Triangulation`]: points, triangles, mask and derived topology.

use std::collections::BTreeSet;

use pltrs_core::numeric::{CONTRACTION, Contraction, FusedProduct, difference_of_products};
use pltrs_core::{Path, Point};

use super::edge_map::EdgeMap;
use super::finder::FinderCache;
use super::{TriError, TriFinder, delaunay};

/// An unstructured triangular grid (matplotlib's `Triangulation`).
///
/// Triangles are stored anticlockwise: explicit triangles given clockwise
/// are corrected on construction (`[a, b, c]` becomes `[a, c, b]`; zero-area
/// triangles are kept as given), as matplotlib's C++ triangulation does;
/// the vertex order they were given in, which matplotlib's plotting
/// functions draw, stays available ([`Triangulation::given_triangles`]).
/// Masked triangles are ignored by every derived quantity
/// ([`Triangulation::edges`], [`Triangulation::neighbors`], point
/// location, interpolation and contouring) but keep their index.
#[derive(Clone, Debug, PartialEq)]
pub struct Triangulation {
    x: Vec<f64>,
    y: Vec<f64>,
    triangles: Vec<[usize; 3]>,
    /// The explicit triangles as given, when some had to be turned
    /// anticlockwise.
    given: Option<Vec<[usize; 3]>>,
    mask: Option<Vec<bool>>,
    neighbors: Vec<[Option<usize>; 3]>,
    is_delaunay: bool,
    pub(super) finder: FinderCache,
}

/// A triangle edge: `(triangle, edge)` where edge `e` runs from vertex `e`
/// to vertex `(e + 1) % 3`.
pub(crate) type TriEdge = (usize, usize);

impl Triangulation {
    /// A triangulation with explicit `triangles` (point indices).
    pub fn new(x: &[f64], y: &[f64], triangles: Vec<[usize; 3]>) -> Result<Self, TriError> {
        let mut tri = Self::checked(x, y, triangles)?;
        tri.correct_orientation();
        tri.neighbors = tri.compute_neighbors();
        Ok(tri)
    }

    /// A triangulation with explicit `triangles` kept in the vertex order
    /// given, clockwise or not (matplotlib's C++ triangulation made with
    /// `correct_triangle_orientations=False`): their edges and neighbours
    /// follow that order, an edge pairing only with one running the other
    /// way.
    ///
    /// ```
    /// use pltrs::tri::Triangulation;
    /// let (x, y) = ([0.0, 1.0, 0.0, 1.0], [0.0, 0.0, 1.0, 1.0]);
    /// let triangles = vec![[0, 1, 2], [1, 2, 3]];
    /// let tri = Triangulation::as_given(&x, &y, triangles.clone())?;
    /// assert_eq!(tri.triangles(), &triangles[..]);
    /// assert_eq!(tri.neighbors()[0], [None, None, None], "both edges run from 1 to 2");
    /// let corrected = Triangulation::new(&x, &y, triangles)?;
    /// assert_eq!(corrected.neighbors()[0], [None, Some(1), None]);
    /// # Ok::<(), pltrs::tri::TriError>(())
    /// ```
    pub fn as_given(x: &[f64], y: &[f64], triangles: Vec<[usize; 3]>) -> Result<Self, TriError> {
        let mut tri = Self::checked(x, y, triangles)?;
        tri.neighbors = tri.compute_neighbors();
        Ok(tri)
    }

    /// The triangulation of `triangles`, checked against the points, before
    /// its orientation and neighbours are worked out.
    fn checked(x: &[f64], y: &[f64], triangles: Vec<[usize; 3]>) -> Result<Self, TriError> {
        check_lengths(x, y)?;
        if let Some(&index) = triangles.iter().flatten().find(|&&v| v >= x.len()) {
            return Err(TriError::PointIndex {
                index,
                npoints: x.len(),
            });
        }
        Ok(Self {
            x: x.to_vec(),
            y: y.to_vec(),
            triangles,
            given: None,
            mask: None,
            neighbors: Vec::new(),
            is_delaunay: false,
            finder: FinderCache::default(),
        })
    }

    /// The Delaunay triangulation of the points.
    ///
    /// The triangles, their vertex order and their neighbours are exactly
    /// matplotlib's (qhull's). Duplicate points are left out (one of each
    /// set of duplicates is used). Fails for non-finite coordinates, fewer
    /// than three distinct points or collinear points.
    pub fn delaunay(x: &[f64], y: &[f64]) -> Result<Self, TriError> {
        check_lengths(x, y)?;
        let points: Vec<Point> = x.iter().zip(y).map(|(&x, &y)| Point::new(x, y)).collect();
        let delaunay = delaunay::triangulate(&points)?;
        Ok(Self {
            x: x.to_vec(),
            y: y.to_vec(),
            triangles: delaunay.triangles,
            given: None,
            mask: None,
            neighbors: delaunay.neighbors,
            is_delaunay: true,
            finder: FinderCache::default(),
        })
    }

    /// The same triangulation with a triangle mask (`true` = masked out).
    pub fn with_mask(mut self, mask: Option<Vec<bool>>) -> Result<Self, TriError> {
        self.set_mask(mask)?;
        Ok(self)
    }

    /// Sets or clears the triangle mask, recomputing the topology.
    pub fn set_mask(&mut self, mask: Option<Vec<bool>>) -> Result<&mut Self, TriError> {
        if let Some(mask) = &mask
            && mask.len() != self.triangles.len()
        {
            return Err(TriError::MaskLength {
                expected: self.triangles.len(),
                actual: mask.len(),
            });
        }
        self.finder = FinderCache::default();
        self.mask = mask;
        self.neighbors = self.compute_neighbors();
        Ok(self)
    }

    /// Point x coordinates.
    pub fn x(&self) -> &[f64] {
        &self.x
    }

    /// Point y coordinates.
    pub fn y(&self) -> &[f64] {
        &self.y
    }

    /// Number of points.
    pub fn npoints(&self) -> usize {
        self.x.len()
    }

    /// Number of triangles, masked or not.
    pub fn ntri(&self) -> usize {
        self.triangles.len()
    }

    /// Point `index` as a [`Point`].
    pub fn point(&self, index: usize) -> Point {
        Point::new(self.x[index], self.y[index])
    }

    /// All triangles (anticlockwise point indices), masked or not.
    pub fn triangles(&self) -> &[[usize; 3]] {
        &self.triangles
    }

    /// All triangles, masked or not, in the vertex order they were given
    /// (matplotlib's `triangles` until its C++ triangulation turns the
    /// clockwise ones in place).
    ///
    /// ```
    /// use pltrs::tri::Triangulation;
    /// let tri = Triangulation::new(&[0.0, 1.0, 0.0], &[0.0, 0.0, 1.0], vec![[0, 2, 1]])?;
    /// assert_eq!(tri.triangles(), [[0, 1, 2]]);
    /// assert_eq!(tri.given_triangles(), [[0, 2, 1]]);
    /// # Ok::<(), pltrs::tri::TriError>(())
    /// ```
    pub fn given_triangles(&self) -> &[[usize; 3]] {
        self.given.as_deref().unwrap_or(&self.triangles)
    }

    /// Forgets the vertex order the triangles were given in:
    /// [`given_triangles`](Self::given_triangles) are the anticlockwise
    /// [`triangles`](Self::triangles) from now on. matplotlib's C++
    /// triangulation turns the clockwise triangles in the array it shares
    /// with the Python object, the first time something makes it (edges,
    /// neighbours, a trifinder, plane coefficients, contours).
    ///
    /// ```
    /// use pltrs::tri::Triangulation;
    /// let mut tri = Triangulation::new(&[0.0, 1.0, 0.0], &[0.0, 0.0, 1.0], vec![[0, 2, 1]])?;
    /// tri.forget_given_order();
    /// assert_eq!(tri.given_triangles(), [[0, 1, 2]]);
    /// # Ok::<(), pltrs::tri::TriError>(())
    /// ```
    pub fn forget_given_order(&mut self) {
        self.given = None;
    }

    /// The unmasked triangles in the vertex order they were given, which
    /// matplotlib's `tripcolor` and `plot_trisurf` draw (they read
    /// `get_masked_triangles` before anything corrects the orientation).
    pub(crate) fn drawn_triangles(&self) -> Vec<[usize; 3]> {
        let given = self.given_triangles();
        self.unmasked().map(|t| given[t]).collect()
    }

    /// The outline of each unmasked triangle: its three corners in the
    /// order they were given (matplotlib's `TriMesh.convert_mesh_to_paths`,
    /// for backends without meshes).
    ///
    /// ```
    /// use pltrs::transforms::Point;
    /// use pltrs::tri::Triangulation;
    /// let tri = Triangulation::new(&[0.0, 1.0, 0.0, 1.0], &[0.0, 0.0, 1.0, 1.0],
    ///                              vec![[0, 1, 2], [1, 3, 2]])?
    ///     .with_mask(Some(vec![true, false]))?;
    /// let paths = tri.triangle_paths();
    /// assert_eq!(paths.len(), 1);
    /// assert_eq!(paths[0].vertices(), [(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)].map(Point::from));
    /// assert!(paths[0].codes().is_none());
    /// # Ok::<(), pltrs::tri::TriError>(())
    /// ```
    pub fn triangle_paths(&self) -> Vec<Path> {
        self.drawn_triangles()
            .into_iter()
            .map(|corners| Path::polyline(corners.map(|i| self.point(i)).to_vec()))
            .collect()
    }

    /// The triangle mask, if any.
    pub fn mask(&self) -> Option<&[bool]> {
        self.mask.as_deref()
    }

    /// Whether triangle `tri` is masked out.
    pub fn is_masked(&self, tri: usize) -> bool {
        self.mask.as_ref().is_some_and(|m| m[tri])
    }

    /// Whether the triangles were computed by [`Triangulation::delaunay`].
    pub fn is_delaunay(&self) -> bool {
        self.is_delaunay
    }

    /// The unmasked triangles, in order (matplotlib's
    /// `get_masked_triangles`).
    pub fn masked_triangles(&self) -> Vec<[usize; 3]> {
        self.unmasked().map(|t| self.triangles[t]).collect()
    }

    /// Indices of the unmasked triangles.
    pub fn unmasked(&self) -> impl Iterator<Item = usize> + '_ {
        (0..self.triangles.len()).filter(|&t| !self.is_masked(t))
    }

    /// Whether each point is a corner of an unmasked triangle.
    pub(crate) fn used_points(&self) -> Vec<bool> {
        let mut used = vec![false; self.npoints()];
        for t in self.unmasked() {
            for v in self.triangles[t] {
                used[v] = true;
            }
        }
        used
    }

    /// The points that are corners of unmasked triangles, in increasing
    /// order (what matplotlib's `np.unique(get_masked_triangles())` finds).
    ///
    /// ```
    /// use pltrs::tri::Triangulation;
    /// let (x, y) = ([0.0, 1.0, 0.0, 1.0, 5.0], [0.0, 0.0, 1.0, 1.0, 5.0]);
    /// let tri = Triangulation::new(&x, &y, vec![[0, 1, 2], [1, 3, 2]])?
    ///     .with_mask(Some(vec![false, true]))?;
    /// assert_eq!(tri.used_point_indices(), [0, 1, 2]);
    /// # Ok::<(), pltrs::tri::TriError>(())
    /// ```
    pub fn used_point_indices(&self) -> Vec<usize> {
        let used = self.used_points();
        (0..used.len()).filter(|&i| used[i]).collect()
    }

    /// The x and y coordinates of the points `used` marks (see
    /// [`used_points`](Self::used_points)), in order.
    pub(crate) fn coordinates_of(&self, used: &[bool]) -> (Vec<f64>, Vec<f64>) {
        let pick = |values: &[f64]| -> Vec<f64> {
            values
                .iter()
                .zip(used)
                .filter(|(_, used)| **used)
                .map(|(value, _)| *value)
                .collect()
        };
        (pick(&self.x), pick(&self.y))
    }

    /// For each triangle, the triangles across its edges: entry `[t][e]` is
    /// the unmasked triangle sharing edge `e` (from vertex `e` to vertex
    /// `(e + 1) % 3`) of unmasked triangle `t`; masked triangles have none.
    pub fn neighbors(&self) -> &[[Option<usize>; 3]] {
        &self.neighbors
    }

    /// Every edge of an unmasked triangle once, as `[j, i]` with `j > i`,
    /// sorted.
    pub fn edges(&self) -> Vec<[usize; 2]> {
        let set: BTreeSet<[usize; 2]> = self
            .unmasked()
            .flat_map(|t| {
                let v = self.triangles[t];
                (0..3).map(move |e| {
                    let (a, b) = (v[e], v[(e + 1) % 3]);
                    [a.max(b), a.min(b)]
                })
            })
            .collect();
        set.into_iter().collect()
    }

    /// Coefficients `[a, b, c]` of the plane `z = a x + b y + c` through each
    /// triangle (zeros for masked triangles). Degenerate (collinear)
    /// triangles use the Moore–Penrose pseudo-inverse.
    pub fn plane_coefficients(&self, z: &[f64]) -> Result<Vec<[f64; 3]>, TriError> {
        self.check_values(z)?;
        Ok((0..self.ntri())
            .map(|t| {
                if self.is_masked(t) {
                    [0.0; 3]
                } else {
                    plane(self.triangles[t].map(|v| [self.x[v], self.y[v], z[v]]))
                }
            })
            .collect())
    }

    /// A point locator for the unmasked triangles.
    pub fn trifinder(&self) -> Result<TriFinder<'_>, TriError> {
        TriFinder::new(self)
    }

    /// Fails unless `values` has one entry per point.
    pub(crate) fn check_values(&self, values: &[f64]) -> Result<(), TriError> {
        if values.len() == self.npoints() {
            Ok(())
        } else {
            Err(TriError::ValueLength {
                expected: self.npoints(),
                actual: values.len(),
            })
        }
    }

    /// The edge of the neighbouring triangle that matches edge `edge` of
    /// `tri` (it starts at this edge's end point).
    pub(crate) fn neighbor_edge(&self, tri: usize, edge: usize) -> Option<TriEdge> {
        let neighbor = self.neighbors[tri][edge]?;
        let end = self.triangles[tri][(edge + 1) % 3];
        let index = self.triangles[neighbor].iter().position(|&v| v == end)?;
        Some((neighbor, index))
    }

    /// The boundaries of the unmasked region: closed loops of triangle edges
    /// without a neighbour, each starting at its smallest `(tri, edge)` and
    /// ordered by that start (matplotlib's `calculate_boundaries`).
    pub(crate) fn boundaries(&self) -> Vec<Vec<TriEdge>> {
        let mut remaining: BTreeSet<TriEdge> = self
            .unmasked()
            .flat_map(|t| (0..3).map(move |e| (t, e)))
            .filter(|&(t, e)| self.neighbors[t][e].is_none())
            .collect();
        let mut boundaries = Vec::new();
        while let Some(start) = remaining.pop_first() {
            let mut boundary = vec![start];
            let (mut tri, mut edge) = start;
            loop {
                edge = (edge + 1) % 3;
                let point = self.triangles[tri][edge];
                // A walk round `point` through more triangle edges than
                // there are repeats itself, which only a triangle that is
                // its own neighbour makes happen; it ends there, where
                // matplotlib's goes on forever.
                for _ in 0..3 * self.triangles.len() {
                    let Some(next) = self.neighbors[tri][edge] else {
                        break;
                    };
                    tri = next;
                    edge = self.triangles[tri]
                        .iter()
                        .position(|&v| v == point)
                        .expect("neighbouring triangles share the pivot point");
                }
                if (tri, edge) == start || !remaining.remove(&(tri, edge)) {
                    break;
                }
                boundary.push((tri, edge));
            }
            boundaries.push(boundary);
        }
        boundaries
    }

    /// Makes every positive-area triangle anticlockwise.
    fn correct_orientation(&mut self) {
        let given = self.triangles.clone();
        for t in 0..self.triangles.len() {
            let [a, b, c] = self.triangles[t].map(|v| self.point(v));
            if cross_z(b - a, c - a) < 0.0 {
                self.triangles[t].swap(1, 2);
            }
        }
        if given != self.triangles {
            self.given = Some(given);
        }
    }

    /// matplotlib's neighbour matching: each directed edge pairs with the
    /// first unmatched opposite edge seen so far. A triangle that repeats a
    /// point can be its own neighbour, as in matplotlib.
    fn compute_neighbors(&self) -> Vec<[Option<usize>; 3]> {
        let mut neighbors = vec![[None; 3]; self.triangles.len()];
        let mut open = EdgeMap::<TriEdge>::default();
        for t in self.unmasked() {
            let v = self.triangles[t];
            for e in 0..3 {
                let (start, end) = (v[e], v[(e + 1) % 3]);
                if let Some((other, other_edge)) = open.remove(&(end, start)) {
                    neighbors[t][e] = Some(other);
                    neighbors[other][other_edge] = Some(t);
                } else {
                    open.insert((start, end), (t, e));
                }
            }
        }
        neighbors
    }
}

fn check_lengths(x: &[f64], y: &[f64]) -> Result<(), TriError> {
    if x.len() == y.len() {
        Ok(())
    } else {
        Err(TriError::CoordinateLengths {
            x: x.len(),
            y: y.len(),
        })
    }
}

/// The z component of `a × b` (matplotlib's `XY::cross_z`), `a.x * b.y -
/// a.y * b.x` with the first product fused where matplotlib's build fuses.
pub(super) fn cross_z(a: Point, b: Point) -> f64 {
    difference_of_products(a.x, b.y, a.y, b.x)
}

/// The plane through three `[x, y, z]` points (matplotlib's C++ formula),
/// as the reference's compiler builds it.
fn plane(points: [[f64; 3]; 3]) -> [f64; 3] {
    plane_as(CONTRACTION, points)
}

/// [`plane`] with `contraction`'s fused products: of each sum of products
/// the first is fused into the second, and every later one into the sum
/// so far, but for the normal's x and y components, where GCC fuses the
/// second product (its `widening_mul` GIMPLE of `XYZ::cross`, confirmed
/// against matplotlib's aarch64 Linux wheel).
fn plane_as(contraction: Contraction, [p0, p1, p2]: [[f64; 3]; 3]) -> [f64; 3] {
    let fused = |a: f64, b: f64, c: f64| contraction.fused(a, b, c);
    let x_and_y = if contraction == Contraction::Gcc {
        FusedProduct::Second
    } else {
        FusedProduct::First
    };
    let s1 = [p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]];
    let s2 = [p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]];
    let normal = [
        contraction.difference_of_products(x_and_y, s1[1], s2[2], s1[2], s2[1]),
        contraction.difference_of_products(x_and_y, s1[2], s2[0], s1[0], s2[2]),
        contraction.difference_of_products(FusedProduct::First, s1[0], s2[1], s1[1], s2[0]),
    ];
    if normal[2] == 0.0 {
        let sum2 = fused(s1[0], s1[0], s1[1] * s1[1]);
        let sum2 = fused(s2[0], s2[0], sum2);
        let sum2 = fused(s2[1], s2[1], sum2);
        let a = fused(s1[0], s1[2], s2[0] * s2[2]) / sum2;
        let b = fused(s1[1], s1[2], s2[1] * s2[2]) / sum2;
        [a, b, fused(-b, p0[1], fused(-a, p0[0], p0[2]))]
    } else {
        let dot = fused(normal[0], p0[0], normal[1] * p0[1]);
        let dot = fused(normal[2], p0[2], dot);
        [
            -normal[0] / normal[2],
            -normal[1] / normal[2],
            dot / normal[2],
        ]
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn grid3() -> Triangulation {
        let x = [0.0, 1.0, 2.0, 0.0, 1.0, 2.0, 0.0, 1.0, 2.0];
        let y = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 2.0, 2.0, 2.0];
        let t = vec![
            [0, 1, 4],
            [0, 4, 3],
            [1, 2, 5],
            [1, 5, 4],
            [3, 4, 7],
            [3, 7, 6],
            [4, 5, 8],
            [4, 8, 7],
        ];
        Triangulation::new(&x, &y, t).unwrap()
    }

    #[test]
    fn clockwise_triangles_are_corrected() {
        let tri = Triangulation::new(&[0.0, 1.0, 0.0], &[0.0, 0.0, 1.0], vec![[0, 2, 1]]).unwrap();
        assert_eq!(tri.triangles(), &[[0, 1, 2]]);
        let flat = Triangulation::new(&[0.0, 1.0, 2.0], &[0.0, 0.0, 0.0], vec![[0, 2, 1]]).unwrap();
        assert_eq!(flat.triangles(), &[[0, 2, 1]]);
    }

    #[test]
    fn drawn_triangles_keep_the_given_order() {
        let (x, y) = ([0.0, 1.0, 0.0, 1.0], [0.0, 0.0, 1.0, 1.0]);
        let given = vec![[0, 2, 1], [1, 2, 3]];
        let tri = Triangulation::new(&x, &y, given.clone()).unwrap();
        assert_eq!(tri.triangles(), &[[0, 1, 2], [1, 3, 2]]);
        assert_eq!(tri.given_triangles(), given);
        let tri = tri.with_mask(Some(vec![true, false])).unwrap();
        assert_eq!(tri.drawn_triangles(), [[1, 2, 3]]);
        let delaunay = Triangulation::delaunay(&x, &y).unwrap();
        assert_eq!(delaunay.given_triangles(), delaunay.triangles());
    }

    #[test]
    fn edges_and_neighbors_respect_the_mask() {
        let mut tri = grid3();
        assert_eq!(tri.edges().len(), 16);
        assert_eq!(tri.edges()[..3], [[1, 0], [2, 1], [3, 0]]);
        assert_eq!(tri.neighbors()[0], [None, Some(3), Some(1)]);
        let mask = vec![false, false, false, true, false, true, false, false];
        tri.set_mask(Some(mask)).unwrap();
        assert_eq!(tri.neighbors()[3], [None; 3]);
        assert_eq!(tri.neighbors()[0], [None, None, Some(1)]);
        assert!(!tri.edges().contains(&[6, 3]));
        assert_eq!(tri.masked_triangles().len(), 6);
        assert_eq!(
            tri.set_mask(Some(vec![true])),
            Err(TriError::MaskLength {
                expected: 8,
                actual: 1
            })
        );
    }

    /// The points of triangle `t` of a triangulation of the points
    /// `(x, y)` with `z`, as `plane` takes them.
    fn corners(tri: &Triangulation, t: usize, z: &[f64]) -> [[f64; 3]; 3] {
        tri.triangles()[t].map(|i| [tri.x()[i], tri.y()[i], z[i]])
    }

    /// matplotlib 3.11.2's `calculate_plane_coefficients` on x86-64, on
    /// arm64 macOS (clang's fused products) and on aarch64 Linux (GCC's,
    /// which fuses other products of the cross product): a last digit, and
    /// for collinear points the branch taken (a fused cross product of
    /// dependent sides keeps a residue, so the plane is steep, not flat).
    #[test]
    fn plane_coefficients_round_as_each_build_of_matplotlib() {
        let z = [0.3, 0.7, 0.1, 0.9];
        let (x, y) = ([0.1, 0.9, 0.3, 0.7], [0.2, 0.1, 0.8, 0.9]);
        let tri = Triangulation::new(&x, &y, vec![[0, 1, 2], [1, 3, 2]]).unwrap();
        let points = corners(&tri, 1, &z);
        for (contraction, expected) in [
            (Contraction::Unfused, -1.011_764_705_882_353_3_f64),
            (Contraction::Clang, -1.011_764_705_882_353_1),
            (Contraction::Gcc, -1.011_764_705_882_352_7),
        ] {
            assert_eq!(
                plane_as(contraction, points)[2].to_bits(),
                expected.to_bits()
            );
        }
        let here = tri.plane_coefficients(&z).unwrap()[1];
        assert_eq!(here, plane_as(CONTRACTION, points));

        let (x, y) = ([0.0, 0.3, 0.6, 0.1], [0.0, 0.1, 0.2, 0.7]);
        let tri = Triangulation::new(&x, &y, vec![[0, 1, 2], [0, 2, 3]]).unwrap();
        let points = corners(&tri, 0, &z);
        for (contraction, expected) in [
            (Contraction::Unfused, [0.0, 0.0, 0.3]),
            (
                Contraction::Clang,
                [2f64.powi(54) * 5.0 / 3.0, -(2f64.powi(56) * 1.25), 0.3],
            ),
            (
                Contraction::Gcc,
                [3.002_399_751_580_330_4e16, -9.007_199_254_740_99e16, 0.3],
            ),
        ] {
            assert_eq!(plane_as(contraction, points), expected, "{contraction:?}");
        }
        assert_eq!(
            tri.plane_coefficients(&z).unwrap()[0],
            plane_as(CONTRACTION, points)
        );
    }

    #[test]
    fn plane_coefficients_reproduce_linear_fields() {
        let tri = grid3();
        let z: Vec<f64> = (0..9)
            .map(|i| 3.0 + 0.75 * tri.x()[i] - 0.5 * tri.y()[i])
            .collect();
        for [a, b, c] in tri.plane_coefficients(&z).unwrap() {
            assert!((a - 0.75).abs() < 1e-14 && (b + 0.5).abs() < 1e-14 && (c - 3.0).abs() < 1e-14);
        }
        assert!(tri.plane_coefficients(&[1.0]).is_err());
        let flat = Triangulation::new(&[0.0, 1.0, 2.0], &[0.0, 1.0, 2.0], vec![[0, 1, 2]]).unwrap();
        let [a, b, c] = flat.plane_coefficients(&[1.0, 2.0, 3.0]).unwrap()[0];
        assert!((a - 0.5).abs() < 1e-15 && (b - 0.5).abs() < 1e-15 && (c - 1.0).abs() < 1e-15);
    }

    #[test]
    fn boundaries_follow_the_hull() {
        let tri = grid3();
        let boundaries = tri.boundaries();
        assert_eq!(boundaries.len(), 1);
        assert_eq!(boundaries[0].len(), 8);
        assert_eq!(boundaries[0][0], (0, 0));
    }

    #[test]
    fn boundaries_of_triangles_repeating_a_point_end() {
        let (x, y) = ([0.0, 1.0, 0.0, 1.0], [0.0, 0.0, 1.0, 1.0]);
        // [0, 1, 0] is its own neighbour, as in matplotlib, and walking
        // round its point 0 used to go on forever.
        let tri = Triangulation::new(&x, &y, vec![[0, 1, 0], [3, 3, 3]]).unwrap();
        assert_eq!(tri.neighbors()[0], [Some(0), Some(0), None]);
        assert_eq!(tri.boundaries(), [vec![(0, 2)], vec![(1, 2)]]);
    }

    #[test]
    fn invalid_inputs() {
        assert!(matches!(
            Triangulation::new(&[0.0], &[0.0, 1.0], vec![]),
            Err(TriError::CoordinateLengths { .. })
        ));
        assert!(matches!(
            Triangulation::new(&[0.0, 1.0, 0.0], &[0.0, 0.0, 1.0], vec![[0, 1, 3]]),
            Err(TriError::PointIndex { index: 3, .. })
        ));
    }
}
