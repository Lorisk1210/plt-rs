//! `_native.tri`: unstructured triangular grids (matplotlib's `tri`):
//! triangulations, point location, interpolation, refinement and mesh
//! analysis, done by `pltrs::tri`.
//!
//! The Python triangulation holds the native triangulation. Its finders
//! and interpolators share the same search map.

use pltrs::tri::{
    CubicKind, CubicTriInterpolator, LinearTriInterpolator, TriAnalyzer, TriContourGenerator,
    TriError, TriFinder, TriInterpolator, Triangulation, UniformTriRefiner,
};

use super::path::{PathArrays, path_arrays};
use crate::binding::prelude::*;

native_value!(Triangulation);

impl From<TriError> for PyErr {
    /// matplotlib's `ValueError` for invalid triangulations and fields,
    /// and the `RuntimeError`s of its C++ and qhull code: points that
    /// qhull cannot triangulate (collinear or not finite), triangles the
    /// trifinder cannot search.
    fn from(err: TriError) -> Self {
        match err {
            TriError::Collinear => PyErr::new(
                ExceptionKind::RuntimeError,
                "Error in qhull Delaunay triangulation calculation: singular input data \
                 (exitcode=2); use python verbose option (-v) to see original qhull error.",
            ),
            TriError::NonFinite => PyErr::new(
                ExceptionKind::RuntimeError,
                "Error in qhull Delaunay triangulation calculation: input inconsistency \
                 (exitcode=1); use python verbose option (-v) to see original qhull error.",
            ),
            TriError::InvalidTriangulation => {
                PyErr::new(ExceptionKind::RuntimeError, "Triangulation is invalid")
            }
            other => PyErr::value_error(other.to_string()),
        }
    }
}

/// Indices as an `(N, 3)` array of triangles.
fn triangle_rows(triangles: &NdArray<i64>) -> PyResult<Vec<[usize; 3]>> {
    if triangles.data.is_empty() {
        return Ok(Vec::new());
    }
    if triangles.shape.len() != 2 || triangles.shape[1] != 3 {
        return Err(PyErr::value_error(
            "triangles must be a (N, 3) int array, not shaped otherwise",
        ));
    }
    triangles
        .data
        .as_chunks::<3>()
        .0
        .iter()
        .map(|row| {
            let index = |v: i64| {
                usize::try_from(v).map_err(|_| {
                    PyErr::value_error(format!(
                        "triangles are indices into the points and must be in the range 0 <= \
                         i < N but found value {v}"
                    ))
                })
            };
            Ok([index(row[0])?, index(row[1])?, index(row[2])?])
        })
        .collect()
}

/// `(N, 3)` triangles back as an int array.
fn triangles_array(triangles: &[[usize; 3]]) -> PyResult<NdArray<i64>> {
    let data = triangles
        .iter()
        .flatten()
        .map(|&v| i64::try_from(v).unwrap_or(i64::MAX))
        .collect();
    NdArray::with_shape(data, vec![triangles.len(), 3])
}

/// A triangulation of the points `(x, y)`: of the given `triangles`, else
/// Delaunay's; masked by `mask`. Without a mask the topology stays as made
/// (both Python triangulations set their mask, and so recompute it, next).
fn new(
    x: NdArray,
    y: NdArray,
    triangles: Option<NdArray<i64>>,
    mask: Option<Vec<bool>>,
) -> PyResult<Triangulation> {
    let (x, y) = (x.into_vec()?, y.into_vec()?);
    let tri = match triangles {
        Some(triangles) => Triangulation::new(&x, &y, triangle_rows(&triangles)?)?,
        None => Triangulation::delaunay(&x, &y)?,
    };
    Ok(match mask {
        Some(mask) => tri.with_mask(Some(mask))?,
        None => tri,
    })
}

/// A triangulation of the points `(x, y)` with `triangles` kept in the
/// vertex order given, clockwise or not (the C++ triangulation of
/// matplotlib made with `correct_triangle_orientations=False`).
fn as_given(x: NdArray, y: NdArray, triangles: NdArray<i64>) -> PyResult<Triangulation> {
    let (x, y) = (x.into_vec()?, y.into_vec()?);
    Ok(Triangulation::as_given(&x, &y, triangle_rows(&triangles)?)?)
}

/// `(x, y)` of the points.
fn points(tri: Native<Triangulation>) -> PyResult<(NdArray, NdArray)> {
    let tri = tri.borrow();
    Ok((
        NdArray::from_vec(tri.x().to_vec()),
        NdArray::from_vec(tri.y().to_vec()),
    ))
}

/// Every triangle, masked or not, in the vertex order given.
fn triangles(tri: Native<Triangulation>) -> PyResult<NdArray<i64>> {
    let tri = tri.borrow();
    triangles_array(tri.given_triangles())
}

/// Every triangle anticlockwise, which the triangles "given" are from now
/// on (matplotlib's C++ triangulation, once made, has turned the clockwise
/// ones in the array it shares with the Python triangulation).
fn oriented(tri: Native<Triangulation>) -> PyResult<NdArray<i64>> {
    let mut tri = tri.borrow_mut();
    tri.forget_given_order();
    triangles_array(tri.triangles())
}

/// The unmasked triangles, in the vertex order given.
fn masked_triangles(tri: Native<Triangulation>) -> PyResult<NdArray<i64>> {
    let tri = tri.borrow();
    let given = tri.given_triangles();
    let unmasked: Vec<[usize; 3]> = tri.unmasked().map(|t| given[t]).collect();
    triangles_array(&unmasked)
}

/// The points that are corners of unmasked triangles, in increasing order
/// (`np.unique(get_masked_triangles())`).
fn used_points(tri: Native<Triangulation>) -> PyResult<NdArray<i64>> {
    let tri = tri.borrow();
    let indices = tri.used_point_indices();
    Ok(NdArray::from_vec(
        indices
            .into_iter()
            .map(|i| i64::try_from(i).unwrap_or(i64::MAX))
            .collect(),
    ))
}

/// The mask, `None` when unset.
fn mask(tri: Native<Triangulation>) -> PyResult<Option<Vec<bool>>> {
    let tri = tri.borrow();
    Ok(tri.mask().map(<[bool]>::to_vec))
}

/// Sets (or, `None`, removes) the mask in place.
fn set_mask(tri: Native<Triangulation>, mask: Option<Vec<bool>>) -> PyResult<()> {
    tri.borrow_mut().set_mask(mask)?;
    Ok(())
}

/// The edges of the unmasked triangles, as an `(N, 2)` int array.
fn edges(tri: Native<Triangulation>) -> PyResult<NdArray<i64>> {
    let tri = tri.borrow();
    let edges = tri.edges();
    let data = edges
        .iter()
        .flatten()
        .map(|&v| i64::try_from(v).unwrap_or(i64::MAX))
        .collect();
    NdArray::with_shape(data, vec![edges.len(), 2])
}

/// The neighbouring triangle across each edge, `-1` for none.
fn neighbors(tri: Native<Triangulation>) -> PyResult<NdArray<i64>> {
    let tri = tri.borrow();
    let neighbors = tri.neighbors();
    let data = neighbors
        .iter()
        .flatten()
        .map(|n| n.map_or(-1, |n| i64::try_from(n).unwrap_or(i64::MAX)))
        .collect();
    NdArray::with_shape(data, vec![neighbors.len(), 3])
}

/// Whether the triangles are Delaunay's.
fn is_delaunay(tri: Native<Triangulation>) -> PyResult<bool> {
    let tri = tri.borrow();
    Ok(tri.is_delaunay())
}

/// The plane `z = a·x + b·y + c` through each triangle, as an `(N, 3)`
/// array.
fn plane_coefficients(tri: Native<Triangulation>, z: NdArray) -> PyResult<NdArray> {
    let tri = tri.borrow();
    let planes = tri.plane_coefficients(&z.into_vec()?)?;
    let rows = planes.len();
    NdArray::with_shape(planes.into_iter().flatten().collect(), vec![rows, 3])
}

/// Build the map now so invalid triangles fail when Python creates the finder.
fn initialize_finder(tri: Native<Triangulation>) -> PyResult<Owned> {
    let cache = tri.borrow_mut().keep_trifinder_map();
    tri.borrow().trifinder()?;
    Python::with_gil(|py| Ok(crate::binding::wrap_native(py, cache)?.unbind()))
}

fn triangle_index(finder: &TriFinder<'_>, x: f64, y: f64) -> i64 {
    finder
        .find(x, y)
        .map_or(-1, |t| i64::try_from(t).unwrap_or(i64::MAX))
}

/// A single point needs no input or output buffers.
fn find_one(tri: Native<Triangulation>, x: f64, y: f64) -> PyResult<i64> {
    Ok(triangle_index(&tri.borrow().trifinder()?, x, y))
}

/// The triangle holding each point `(x[i], y[i])`, `-1` outside.
fn find(tri: Native<Triangulation>, x: NdArray, y: NdArray) -> PyResult<NdArray<i64>> {
    let tri = tri.borrow();
    let finder = tri.trifinder()?;
    Ok(NdArray::from_vec(
        x.data
            .iter()
            .zip(&y.data)
            .map(|(&x, &y)| triangle_index(&finder, x, y))
            .collect(),
    ))
}

/// How a field is interpolated: `"linear"`, `"min_E"`, `"geom"`, or
/// `"user"` with the gradients `(dzdx, dzdy)` at the points.
type Kind = (String, Option<(NdArray, NdArray)>);

/// The cubic kind of a [`Kind`].
fn cubic_kind((name, gradients): Kind) -> PyResult<CubicKind> {
    Ok(match (name.as_str(), gradients) {
        ("geom", _) => CubicKind::Geom,
        ("user", Some((dzdx, dzdy))) => CubicKind::User {
            dzdx: dzdx.into_vec()?,
            dzdy: dzdy.into_vec()?,
        },
        _ => CubicKind::MinE,
    })
}

/// Runs `f` with the interpolator of `z` of `kind` on `tri`.
fn with_interpolator<R>(
    tri: &Triangulation,
    z: &[f64],
    kind: Kind,
    f: impl FnOnce(&dyn TriInterpolator) -> R,
) -> PyResult<R> {
    if kind.0 == "linear" {
        let interpolator = LinearTriInterpolator::new(tri, z)?;
        Ok(f(&interpolator))
    } else {
        let interpolator = CubicTriInterpolator::new(tri, z, &cubic_kind(kind)?)?;
        Ok(f(&interpolator))
    }
}

/// The interpolated values (`NaN` outside the triangulation) at the points
/// `(x, y)`, and the gradients `(dz/dx, dz/dy)`: in the triangles holding
/// the points, or in the triangles `tri_index` given for them (`-1` for
/// none; matplotlib's `_interpolate_multikeys`).
fn interpolate(
    tri: Native<Triangulation>,
    z: NdArray,
    kind: Kind,
    (x, y): (NdArray, NdArray),
    tri_index: Option<NdArray<i64>>,
) -> PyResult<(NdArray, NdArray, NdArray)> {
    let tri = tri.borrow();
    let z = z.into_vec()?;
    let ntri = tri.triangles().len();
    let given = tri_index
        .map(|indices| {
            indices
                .data
                .iter()
                .map(|&t| match usize::try_from(t) {
                    Ok(t) if t < ntri => Ok(Some(t)),
                    Err(_) if t == -1 => Ok(None),
                    _ => Err(PyErr::new(
                        ExceptionKind::IndexError,
                        format!("triangle index {t} is out of bounds for {ntri} triangles"),
                    )),
                })
                .collect::<PyResult<Vec<_>>>()
        })
        .transpose()?;
    let (values, dzdx, dzdy) = with_interpolator(&tri, &z, kind, |interp| {
        let mut values = Vec::with_capacity(x.data.len());
        let (mut dzdx, mut dzdy) = (Vec::new(), Vec::new());
        for (i, (&x, &y)) in x.data.iter().zip(&y.data).enumerate() {
            let (value, gradient) = match &given {
                Some(given) => match given.get(i).copied().flatten() {
                    Some(t) => (
                        Some(interp.value_in(t, x, y)),
                        Some(interp.gradient_in(t, x, y)),
                    ),
                    None => (None, None),
                },
                None => (interp.value(x, y), interp.gradient(x, y)),
            };
            values.push(value.unwrap_or(f64::NAN));
            let [gx, gy] = gradient.unwrap_or([f64::NAN; 2]);
            dzdx.push(gx);
            dzdy.push(gy);
        }
        (values, dzdx, dzdy)
    })?;
    Ok((
        NdArray::from_vec(values),
        NdArray::from_vec(dzdx),
        NdArray::from_vec(dzdy),
    ))
}

/// The triangulation refined `subdiv` times, and the original triangle
/// of each new point (`-1` for none).
fn refine(tri: Native<Triangulation>, subdiv: usize) -> PyResult<(Triangulation, NdArray<i64>)> {
    let tri = tri.borrow();
    let (refined, found) = UniformTriRefiner::new(&tri).refine_triangulation_with_index(subdiv);
    let found = found
        .into_iter()
        .map(|t| t.map_or(-1, |t| i64::try_from(t).unwrap_or(i64::MAX)))
        .collect();
    Ok((refined, NdArray::from_vec(found)))
}

/// The triangulation refined `subdiv` times and `z` interpolated (as
/// `kind` says) at its points, `NaN` where none.
fn refine_field(
    tri: Native<Triangulation>,
    z: NdArray,
    kind: Kind,
    subdiv: usize,
) -> PyResult<(Triangulation, NdArray)> {
    let tri = tri.borrow();
    let z = z.into_vec()?;
    let refined = with_interpolator(&tri, &z, kind, |interp| {
        UniformTriRefiner::new(&tri).refine_field(&z, Some(interp), subdiv)
    })??;
    let values = refined
        .z
        .into_iter()
        .map(|v| v.unwrap_or(f64::NAN))
        .collect();
    Ok((refined.triangulation, NdArray::from_vec(values)))
}

/// Rescaling needs at least one visible triangle to measure
/// the range of its coordinates.
fn analyzer(tri: &Triangulation, rescale: bool) -> PyResult<TriAnalyzer<'_>> {
    if rescale && tri.unmasked().next().is_none() {
        return Err(PyErr::value_error(
            "zero-size array to reduction operation maximum which has no identity",
        ));
    }
    Ok(TriAnalyzer::new(tri))
}

/// The factors scaling the triangulation to a unit square.
fn scale_factors(tri: Native<Triangulation>) -> PyResult<(f64, f64)> {
    let tri = tri.borrow();
    let [sx, sy] = analyzer(&tri, true)?.scale_factors();
    Ok((sx, sy))
}

/// The ratio of the incircle to the circumcircle radius of each triangle
/// (`NaN` for masked ones), after rescaling when `rescale`.
fn circle_ratios(tri: Native<Triangulation>, rescale: bool) -> PyResult<NdArray> {
    let tri = tri.borrow();
    Ok(NdArray::from_vec(
        analyzer(&tri, rescale)?
            .circle_ratios(rescale)
            .into_iter()
            .map(|r| r.unwrap_or(f64::NAN))
            .collect(),
    ))
}

/// The mask removing flat border triangles (matplotlib's
/// `get_flat_tri_mask`).
fn flat_tri_mask(
    tri: Native<Triangulation>,
    min_circle_ratio: f64,
    rescale: bool,
) -> PyResult<Vec<bool>> {
    let tri = tri.borrow();
    Ok(analyzer(&tri, rescale)?.flat_tri_mask(min_circle_ratio, rescale))
}

/// The contour lines of `z` (one value per point) at `level`, as one
/// compound path whose loops end with a CLOSEPOLY (matplotlib's C++
/// `TriContourGenerator.create_contour`, its lines concatenated).
fn contour_lines(tri: Native<Triangulation>, z: NdArray, level: f64) -> PyResult<PathArrays> {
    let tri = tri.borrow();
    let mut generator = TriContourGenerator::new(&tri, &z.into_vec()?)?;
    path_arrays(&generator.lines(level), false)
}

/// The region `lower <= z < upper` as one compound path of rings
/// (matplotlib's C++ `TriContourGenerator.create_filled_contour`).
fn filled_contour(
    tri: Native<Triangulation>,
    z: NdArray,
    lower: f64,
    upper: f64,
) -> PyResult<PathArrays> {
    let tri = tri.borrow();
    let mut generator = TriContourGenerator::new(&tri, &z.into_vec()?)?;
    path_arrays(&generator.filled(lower, upper)?, false)
}

/// The outline of each unmasked triangle as a path of its three corners
/// (matplotlib's `TriMesh.convert_mesh_to_paths`).
fn triangle_paths(tri: Native<Triangulation>) -> PyResult<Vec<PathArrays>> {
    let tri = tri.borrow();
    tri.triangle_paths()
        .iter()
        .map(|path| path_arrays(path, false))
        .collect()
}

/// Registers the module's functions.
pub(super) fn register(module: &Module<'_>) -> PyResult<()> {
    module.add("new", new)?;
    module.add("as_given", as_given)?;
    module.add("triangle_paths", triangle_paths)?;
    module.add("points", points)?;
    module.add("triangles", triangles)?;
    module.add("oriented", oriented)?;
    module.add("masked_triangles", masked_triangles)?;
    module.add("used_points", used_points)?;
    module.add("mask", mask)?;
    module.add("set_mask", set_mask)?;
    module.add("edges", edges)?;
    module.add("neighbors", neighbors)?;
    module.add("is_delaunay", is_delaunay)?;
    module.add("plane_coefficients", plane_coefficients)?;
    module.add("initialize_finder", initialize_finder)?;
    module.add("find_one", find_one)?;
    module.add("find", find)?;
    module.add("interpolate", interpolate)?;
    module.add("refine", refine)?;
    module.add("refine_field", refine_field)?;
    module.add("scale_factors", scale_factors)?;
    module.add("circle_ratios", circle_ratios)?;
    module.add("flat_tri_mask", flat_tri_mask)?;
    module.add("contour_lines", contour_lines)?;
    module.add("filled_contour", filled_contour)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_rescaling_requires_an_unmasked_triangle() {
        let tri = Triangulation::new(&[0.0, 1.0, 0.0], &[0.0, 0.0, 1.0], vec![[0, 1, 2]]).unwrap();
        assert_eq!(analyzer(&tri, true).unwrap().scale_factors(), [1.0, 1.0]);
        let hidden = tri.with_mask(Some(vec![true])).unwrap();
        assert!(analyzer(&hidden, true).is_err());
        let unscaled = analyzer(&hidden, false).unwrap();
        assert_eq!(unscaled.circle_ratios(false), [None]);
        assert_eq!(unscaled.flat_tri_mask(0.01, false), [true]);
    }
}
