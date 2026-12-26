//! Quadrilateral meshes (matplotlib's `QuadMesh`): a grid of cells drawn
//! flat (one colour per cell) or Gouraud-shaded (colours interpolated
//! from the vertices).

use std::borrow::Cow;

use pltrs_core::path::DataLimits;
use pltrs_core::{Affine2D, Bbox, Path, Point, Rgba};
use pltrs_render::QuadMesh;

use super::style::resolve_colors;
use super::{CollectionArtist, CollectionKind};
use crate::artist::{Artist, ArtistId, DrawContext, LayoutContext};
use crate::numeric::Grid;
use crate::rc::RcParams;
use crate::transforms::{Transform, program_calls};

/// How the cells of a mesh are coloured.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash)]
pub enum MeshShading {
    /// One colour per cell; the vertex grid is one larger than the colours.
    #[default]
    Flat,
    /// Colours at the vertices, interpolated across each cell.
    Gouraud,
}

pltrs_core::archive_enum!(MeshShading { Flat, Gouraud });

/// The vertex grid of a quad mesh.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct MeshGeometry {
    /// Vertex `(row, col)` of the grid.
    pub(crate) coordinates: Grid<Point>,
    /// Flat or Gouraud shading.
    pub(crate) shading: MeshShading,
}

pltrs_core::archive_struct!(MeshGeometry {
    coordinates,
    shading
});

impl CollectionArtist {
    /// The vertices of the quad mesh, when the collection is one drawn
    /// through the data coordinates of `axes` (which `QuadMesh.draw` maps
    /// all at once).
    pub(crate) fn mesh_coordinates_in(&self, axes: ArtistId) -> Option<&[Point]> {
        let mesh = self.mesh.as_ref()?;
        (self.transform() == Transform::Data(axes)).then(|| mesh.coordinates.as_slice())
    }

    /// The box of the vertices of the quad mesh, `None` for no mesh or
    /// no finite vertex (matplotlib's `QuadMesh._bbox`).
    pub(crate) fn mesh_box(&self) -> Option<Bbox> {
        let mesh = self.mesh.as_ref()?;
        let mut limits = DataLimits::NULL;
        limits.update_from_points(mesh.coordinates.as_slice(), true, true);
        (!limits.bbox.is_null()).then_some(limits.bbox)
    }

    /// The box of the mesh's vertices mapped through its transform, when
    /// that runs code of the program's: the mapping, to run with the
    /// figure free, as matplotlib's `QuadMesh.get_datalim` maps the box's
    /// corners whenever the mesh is measured; the mesh's measure then
    /// answers from it (see
    /// [`program_calls`](crate::transforms::program_calls)).
    pub(crate) fn program_mesh_box(&self, ctx: LayoutContext<'_>) -> Option<impl FnOnce() + use<>> {
        let bbox = self.mesh_box()?;
        let resolved = ctx.resolve(&self.transform())?;
        resolved.calls_program().then_some(move || {
            resolved.transform_bbox(&bbox);
        })
    }

    /// A quad mesh over `coordinates` (matplotlib's `QuadMesh`): the
    /// cells are its paths, ordered row by row, made only when asked for
    /// (see [`shapes`](Self::shapes)), as matplotlib's `get_paths` makes
    /// them; drawing reads the vertex grid.
    pub(crate) fn quad_mesh(
        coordinates: Grid<Point>,
        shading: MeshShading,
        rc: std::rc::Rc<RcParams>,
    ) -> Self {
        let mut mesh = Self::new(CollectionKind::QuadMesh, Vec::new(), rc);
        // Picks fall inside the cells.
        mesh.pickradius = 0.0;
        mesh.mesh = Some(MeshGeometry {
            coordinates,
            shading,
        });
        mesh
    }
}

impl CollectionArtist {
    /// The item shapes: the stored paths, or the cells of a quad mesh,
    /// made now from its vertex grid, or the triangles of a triangle mesh.
    pub(crate) fn shapes(&self) -> Cow<'_, [Path]> {
        if !self.paths.is_empty() {
            return Cow::Borrowed(&self.paths);
        }
        match (&self.mesh, &self.triangle_mesh) {
            (Some(mesh), _) => Cow::Owned(cell_paths(&mesh.coordinates)),
            (None, Some(mesh)) => Cow::Owned(mesh.paths()),
            (None, None) => Cow::Borrowed(&self.paths),
        }
    }

    /// Whether [`shapes`](Self::shapes) holds any shape, without making
    /// the cells of a quad mesh or the triangles of a triangle mesh.
    pub(crate) fn has_shapes(&self) -> bool {
        if !self.paths.is_empty() {
            return true;
        }
        match (&self.mesh, &self.triangle_mesh) {
            (Some(mesh), _) => {
                let (rows, cols) = mesh.coordinates.shape();
                rows > 1 && cols > 1
            }
            (None, Some(mesh)) => !mesh.triangles.is_empty(),
            (None, None) => false,
        }
    }

    /// The mesh when picking uses its original cells with one transform.
    pub(super) fn pick_mesh(&self) -> Option<&MeshGeometry> {
        let mesh = self.mesh.as_ref()?;
        (self.paths.is_empty()
            && self.draw_time.is_none()
            && self.offset_transform.is_none()
            && self.transforms.is_empty()
            && self.drawn_sizes().is_none()
            && self.ellipses.is_none())
        .then_some(mesh)
    }

    /// How many values a quad mesh maps to colours: one per cell, or one
    /// per vertex when Gouraud-shaded (`None` for other collections).
    pub(super) fn mesh_value_count(&self) -> Option<usize> {
        self.mesh_value_shape().map(|(rows, cols)| rows * cols)
    }

    /// The rows and columns of the values a quad mesh maps to colours:
    /// those of its cells, or of its vertices when Gouraud-shaded (`None`
    /// for other collections).
    pub(super) fn mesh_value_shape(&self) -> Option<(usize, usize)> {
        let mesh = self.mesh.as_ref()?;
        let (rows, cols) = mesh.coordinates.shape();
        Some(match mesh.shading {
            MeshShading::Flat => (rows.saturating_sub(1), cols.saturating_sub(1)),
            MeshShading::Gouraud => (rows, cols),
        })
    }
}

impl MeshGeometry {
    /// Picks cells at zero radius in the order of the cell paths.
    pub(super) fn pick_cells(&self, at: Point, transform: Affine2D) -> Option<Vec<usize>> {
        let grid = &self.coordinates;
        let (rows, cols) = grid.shape();
        if rows < 2 || cols < 2 || !at.is_finite() {
            return None;
        }

        // Path::contains_point counts crossings of a horizontal ray.
        // Use its exact transform and comparison once per shared vertex.
        // Keep only the two rows that bound the current cells.
        let mut hits = Vec::new();
        let classify = |r, flags: &mut [bool]| {
            for (&p, flag) in grid.row(r).iter().zip(flags) {
                *flag = transform.agg_transform_point(p).y >= at.y;
            }
        };
        let mut flags = vec![false; 2 * cols];
        let (mut top, mut bottom) = flags.split_at_mut(cols);
        classify(0, top);
        for r in 0..rows - 1 {
            classify(r + 1, bottom);
            for c in 0..cols - 1 {
                if top[c] == top[c + 1] && top[c] == bottom[c] && top[c] == bottom[c + 1] {
                    continue;
                }
                let path = Path::polyline(vec![
                    grid[(r, c)],
                    grid[(r, c + 1)],
                    grid[(r + 1, c + 1)],
                    grid[(r + 1, c)],
                    grid[(r, c)],
                ]);
                if path.contains_point(at, Some(&transform), 0.0) {
                    hits.push(r * (cols - 1) + c);
                }
            }
            std::mem::swap(&mut top, &mut bottom);
        }
        (!hits.is_empty()).then_some(hits)
    }
}

/// The outline of every cell, row by row, as matplotlib's
/// `QuadMesh.get_paths` gives them.
fn cell_paths(coordinates: &Grid<Point>) -> Vec<Path> {
    QuadMesh {
        master_transform: Affine2D::IDENTITY,
        columns: coordinates.shape().1.saturating_sub(1),
        coordinates: coordinates.as_slice(),
        facecolors: &[],
        edgecolors: &[],
        antialiased: false,
    }
    .cell_paths()
}

/// matplotlib's `QuadMesh.draw`: non-affine transforms are applied to the
/// vertices up front; flat meshes go through the path-collection
/// machinery with one line width and anti-aliasing flag
/// (`draw_quad_mesh`), Gouraud meshes as triangles.
pub(super) fn draw_quad_mesh(
    c: &CollectionArtist,
    mesh: &MeshGeometry,
    ctx: &mut DrawContext<'_>,
) -> Result<(), String> {
    let resolved = ctx
        .resolve(&c.transform())
        .ok_or("its coordinate system no longer exists")?;
    let transformed;
    let (coordinates, master) = if resolved.is_affine() {
        (&mesh.coordinates, resolved.affine_part())
    } else {
        // All the vertices at once, as matplotlib maps them (the program's
        // scales answering from the call `QuadMesh.draw` makes, see
        // `axes::transform_sites`).
        let mut vertices = mesh.coordinates.clone();
        program_calls::quietly(|| resolved.transform_points(vertices.as_mut_slice()));
        transformed = vertices;
        (&transformed, Affine2D::IDENTITY)
    };
    let (faces, edges) = resolve_colors(c)?;
    let mut gc = ctx.base_gc(c.base());
    gc.alpha = None;
    gc.linewidth = c
        .linewidths
        .as_ref()
        .and_then(|widths| widths.first().copied())
        .unwrap_or(c.rc().patch_linewidth);
    let antialiased = c
        .antialiased
        .as_ref()
        .and_then(|flags| flags.first().copied())
        .unwrap_or(c.rc().patch_antialiased);
    ctx.renderer()
        .open_group("QuadMesh", c.base().gid.as_deref());
    match mesh.shading {
        MeshShading::Flat => {
            let mesh = QuadMesh {
                master_transform: master,
                columns: coordinates.shape().1.saturating_sub(1),
                coordinates: coordinates.as_slice(),
                facecolors: &faces,
                edgecolors: &edges,
                antialiased,
            };
            ctx.renderer().draw_quad_mesh(&gc, &mesh);
        }
        MeshShading::Gouraud => {
            let masked = c.mapping.as_ref().map(|m| {
                m.source
                    .values
                    .iter()
                    .map(Option::is_none)
                    .collect::<Vec<_>>()
            });
            let (triangles, colors) = triangles(coordinates, &faces, masked.as_deref());
            ctx.renderer()
                .draw_gouraud_triangles(&gc, &triangles, &colors, &master);
        }
    }
    ctx.renderer().close_group("QuadMesh");
    Ok(())
}

/// matplotlib's `_convert_mesh_to_triangles`: four triangles per cell
/// meeting at its centre, whose colour is the mean of the corners';
/// triangles touching a masked vertex are dropped.
fn triangles(
    coordinates: &Grid<Point>,
    colors: &[Rgba],
    masked: Option<&[bool]>,
) -> (Vec<[Point; 3]>, Vec<[Rgba; 3]>) {
    let (rows, cols) = coordinates.shape();
    let color = |r: usize, c: usize| -> [f64; 4] {
        let i = r * cols + c;
        let mut rgba = colors
            .get(i)
            .or(colors.first())
            .copied()
            .unwrap_or(Rgba::TRANSPARENT)
            .to_array();
        if masked.is_some_and(|m| m.get(i).copied().unwrap_or(false)) {
            rgba[3] = f64::NAN;
        }
        rgba
    };
    let mut triangles = Vec::new();
    let mut shades = Vec::new();
    for r in 0..rows.saturating_sub(1) {
        for c in 0..cols.saturating_sub(1) {
            let corners = [(r, c), (r, c + 1), (r + 1, c + 1), (r + 1, c)];
            let points = corners.map(|(r, c)| coordinates[(r, c)]);
            let rgba = corners.map(|(r, c)| color(r, c));
            let centre = Point::new(
                (points[0].x + points[1].x + points[2].x + points[3].x) / 4.0,
                (points[0].y + points[1].y + points[2].y + points[3].y) / 4.0,
            );
            let mean: [f64; 4] =
                std::array::from_fn(|k| (rgba[0][k] + rgba[1][k] + rgba[2][k] + rgba[3][k]) / 4.0);
            if mean[3].is_nan() {
                continue;
            }
            let to_rgba = |[r, g, b, a]: [f64; 4]| Rgba::new(r, g, b, a);
            for k in 0..4 {
                let next = (k + 1) % 4;
                triangles.push([points[k], points[next], centre]);
                shades.push([to_rgba(rgba[k]), to_rgba(rgba[next]), to_rgba(mean)]);
            }
        }
    }
    (triangles, shades)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::artist::ArtistHandle;
    use crate::collections::CollectionSpec;
    use crate::figure::Figure;

    fn unit_grid() -> Grid<Point> {
        Grid::from_fn(2, 3, |r, c| Point::new(c as f64, r as f64))
    }

    #[test]
    fn cells_follow_matplotlib_vertex_order() {
        let paths = cell_paths(&unit_grid());
        assert_eq!(paths.len(), 2);
        assert_eq!(
            paths[1].vertices(),
            &[
                Point::new(1.0, 0.0),
                Point::new(2.0, 0.0),
                Point::new(2.0, 1.0),
                Point::new(1.0, 1.0),
                Point::new(1.0, 0.0)
            ]
        );
        assert_eq!(cell_paths(&Grid::filled(1, 4, Point::ORIGIN)).len(), 0);
    }

    #[test]
    fn mesh_picks_match_the_cell_paths() {
        let ax = Figure::new().subplot();
        let mut folded = Grid::from_fn(4, 4, |r, c| Point::new(c as f64, r as f64));
        folded[(1, 1)] = Point::new(2.5, 2.5);
        folded[(2, 1)] = folded[(2, 2)];
        folded[(3, 2)].x = f64::NAN;
        folded[(0, 3)].y = f64::INFINITY;
        for grid in [unit_grid(), folded, Grid::filled(1, 3, Point::ORIGIN)] {
            let mesh = ax.add_collection(
                CollectionSpec::quad_mesh(grid, MeshShading::Flat).without_autolim(),
            );
            let paths = ax.add_collection(CollectionSpec::paths(mesh.paths()).without_autolim());
            paths.set_pickradius(0.0);
            for transform in [
                Affine2D::IDENTITY,
                Affine2D::from_values(-2.0, 0.5, 1.0, 3.0, 5.0, 1.0),
                Affine2D::scaling(1.0, 0.0),
            ] {
                mesh.set_transform(Transform::Affine(transform));
                paths.set_transform(Transform::Affine(transform));
                for y in -1..=7 {
                    for x in -1..=7 {
                        let at = transform.agg_transform_point(Point::new(
                            f64::from(x) / 2.0,
                            f64::from(y) / 2.0,
                        ));
                        assert_eq!(
                            mesh.contains(at),
                            paths.contains(at),
                            "{transform:?} {at:?}"
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn mesh_picks_keep_row_order_across_folds_and_coordinate_changes() {
        let ax = Figure::new().subplot();
        let heights = [0.0, 1.0, 1.0, 0.0, 0.0, 1.0, 0.0];
        let grid = Grid::from_fn(heights.len(), 3, |r, c| Point::new(c as f64, heights[r]));
        let mesh = ax.add_collection(
            CollectionSpec::quad_mesh(grid.clone(), MeshShading::Flat)
                .with_transform(Transform::Display),
        );
        let at = Point::new(0.5, 0.5);
        assert_eq!(mesh.contains(at), Some(vec![0, 4, 8, 10]));
        assert_eq!(mesh.contains(Point::new(0.5, 0.0)), None);
        assert!(mesh.set_mesh_coordinates(grid.map(|p| Point::new(p.x - 1.0, p.y))));
        assert_eq!(mesh.contains(at), Some(vec![1, 5, 9, 11]));
    }

    #[test]
    fn mesh_picks_follow_radius_offsets_and_replaced_paths() {
        let ax = Figure::new().subplot();
        let mesh = ax.add_collection(
            CollectionSpec::quad_mesh(unit_grid(), MeshShading::Flat)
                .with_transform(Transform::Display),
        );
        let edge = Point::new(1.0, 0.5);
        assert_eq!(mesh.contains(edge), Some(vec![0, 1]));
        assert_eq!(mesh.contains_within(edge, Some(-0.2)), None);
        let near = Point::new(2.05, 0.5);
        assert_eq!(mesh.contains_within(near, Some(0.1)), Some(vec![1]));
        mesh.set_offsets(vec![Point::new(1.0, 0.0)]);
        assert_eq!(mesh.contains(near), Some(vec![1]));
        mesh.set_offset_transform(None);
        mesh.set_paths(vec![Path::unit_rectangle()]);
        assert_eq!(mesh.contains(edge), Some(vec![0]));
    }

    #[test]
    fn gouraud_cells_split_into_four_triangles() {
        let colors: Vec<Rgba> = (0..6)
            .map(|i| Rgba::new(f64::from(i) / 5.0, 0.0, 0.0, 1.0))
            .collect();
        let (triangles, shades) = triangles(&unit_grid(), &colors, None);
        assert_eq!(triangles.len(), 8);
        assert_eq!(triangles[0][2], Point::new(0.5, 0.5));
        assert!((shades[0][2].r - (0.0 + 0.2 + 0.8 + 0.6) / 4.0).abs() < 1e-12);
        let masked = [false, false, false, false, true, false];
        let (triangles, _) = super::triangles(&unit_grid(), &colors, Some(&masked));
        assert_eq!(triangles.len(), 0, "vertex 4 is shared by both cells");
    }
}
