//! Pseudocolour plots on quadrilateral grids: `pcolor` (one polygon per
//! cell, matplotlib's `PolyQuadMesh`) and `pcolormesh` (a `QuadMesh`).

use pltrs_core::Point;

use super::Axes;
use super::children::DataUpdate;
use super::data_coords::grid_points_in_data;
use super::mesh::{Mesh, MeshFunction, MeshValues, PreparedMesh, Shading, pcolor_args};
use crate::artist::{Artist, ArtistHandle};
use crate::collections::{
    Collection, CollectionArtist, CollectionKind, CollectionProps, ColorMapping, EdgeColors,
    MeshShading, unmasked_cells,
};
use crate::colors::{Color, ColorizerOptions, ScalarMappable, impl_colorize};
use crate::image::{ImageError, MultiField, MultivarColorizerOptions, ScalarField};

/// Options of [`Axes::pcolor`] and [`Axes::pcolormesh`].
#[derive(Debug, Default)]
pub struct PcolorOptions {
    /// Colormap, norm and limits of scalar values.
    pub colorizer: ColorizerOptions,
    /// The colormap, norms and limits of values of several variates
    /// (`pcolormesh` only), which exclude `colorizer`.
    pub multivariate: Option<MultivarColorizerOptions>,
    /// Where the values sit (`None` = `pcolor.shading`).
    pub shading: Option<Shading>,
    /// Snap the cells to pixels (`None` = off for `pcolor`,
    /// `pcolormesh.snap` for `pcolormesh`).
    pub snap: Option<bool>,
    /// Edge colours and widths, anti-aliasing, opacity, z-order and the
    /// coordinates of the mesh (default the axes' data coordinates; when
    /// they end in the data coordinates after a fixed affine map, the data
    /// limits and sticky edges cover the mesh mapped into them).
    pub props: CollectionProps,
}

impl_colorize!(PcolorOptions);

/// Colours the faces of a mesh of several variates as `multivariate`
/// says (matplotlib's `update_scalarmappable`, which applies the artist's
/// alpha in the colormap). The alpha moves from the artist into the
/// colours: the faces get it from the colormap, explicit edge colours
/// directly.
///
/// # Errors
///
/// When no multivariate options are given, scalar options (`colorizer`)
/// are, or the norms and colormap do not fit the variates.
pub(super) fn multivariate_faces(
    field: &MultiField,
    colorizer: &ColorizerOptions,
    multivariate: Option<MultivarColorizerOptions>,
    props: &mut CollectionProps,
) -> Result<(), ImageError> {
    let Some(multivariate) = multivariate.filter(|_| !colorizer.is_set()) else {
        return Err(ImageError::ScalarColorizer);
    };
    let alpha = props.base.alpha.take();
    let faces = multivariate.colors(field, alpha)?;
    props.facecolors = Some(faces.into_iter().map(Color::from).collect());
    if let (Some(alpha), Some(EdgeColors::Colors(edges))) = (alpha, &mut props.edgecolors) {
        for edge in edges.iter_mut().filter(|edge| !edge.is_none()) {
            if let Ok(rgba) = edge.resolve_alpha(Some(alpha)) {
                *edge = Color::from(rgba);
            }
        }
    }
    Ok(())
}

/// Refuses options for several variates given for scalar values.
pub(super) fn scalar_only(
    multivariate: Option<&MultivarColorizerOptions>,
) -> Result<(), ImageError> {
    multivariate.map_or(Ok(()), |_| Err(ImageError::MultivariateColormap))
}

/// The colormap and norm of a mesh, autoscaled to all its values
/// (matplotlib's `_scale_norm`).
pub(super) fn mesh_mappable(
    colorizer: ColorizerOptions,
    multivariate: Option<&MultivarColorizerOptions>,
    values: &ScalarField,
) -> Result<ScalarMappable, ImageError> {
    scalar_only(multivariate)?;
    let mut mappable = colorizer.into_mappable(&crate::rc::params())?;
    // A norm of the program's is autoscaled once, as the mesh takes its
    // mapping (matplotlib's `_scale_norm`).
    if !mappable.norm().calls_program() {
        values.autoscale(mappable.norm_mut());
    }
    Ok(mappable)
}

impl Axes {
    /// A pseudocolour plot drawing every cell as its own polygon
    /// (matplotlib's `pcolor`); cells with a masked value or vertex are
    /// left out.
    ///
    /// ```
    /// use pltrs::prelude::*;
    /// use pltrs::axes::{Mesh, PcolorOptions};
    /// use pltrs::numeric::Grid;
    /// let ax = Figure::new().subplot();
    /// let values = Grid::from_fn(2, 3, |r, c| (r * 3 + c) as f64);
    /// ax.pcolor(Mesh::new(values), PcolorOptions::default())?;
    /// assert_eq!(ax.xlim(), (0.0, 3.0));
    /// # Ok::<(), pltrs::image::ImageError>(())
    /// ```
    ///
    /// # Errors
    ///
    /// When the coordinates do not fit the values, Gouraud shading is
    /// requested, the values have several variates (which matplotlib 3.11's
    /// `pcolor` cannot draw), or the colormap options are invalid.
    pub fn pcolor(&self, mesh: Mesh, options: PcolorOptions) -> Result<Collection, ImageError> {
        let shading = default_shading(options.shading);
        let mesh = pcolor_args(mesh, shading, MeshFunction::Pcolor)?;
        if mesh.shading == MeshShading::Gouraud {
            return Err(ImageError::ShadingNotSupported("gouraud"));
        }
        let MeshValues::Scalar(values) = &mesh.values else {
            return Err(ImageError::MultivariateNotSupported("pcolor"));
        };
        let mappable = mesh_mappable(options.colorizer, options.multivariate.as_ref(), values)?;
        let grid = mesh.vertex_grid();
        let (rows, columns) = values.values().shape();
        let (paths, values) = unmasked_cells(&grid, &values.masked_values());
        // matplotlib's collection holds the array as it was given, which
        // pltrs' does when no cell is masked.
        let shape = (values.len() == rows * columns).then(|| vec![rows, columns]);
        let mut props = options.props;
        pcolor_edge_defaults(&mut props);
        let mut collection =
            CollectionArtist::new(CollectionKind::Poly, paths, crate::rc::params());
        collection.polygon_grid = Some(grid);
        props.apply(&mut collection);
        collection.base_mut().snap = Some(options.snap.unwrap_or(false));
        let handle = self.add_mesh(collection, &mesh);
        handle.set_scaled_mapping(ColorMapping { values, mappable }, shape);
        Ok(handle)
    }

    /// A pseudocolour plot drawn as one quadrilateral mesh (matplotlib's
    /// `pcolormesh`): flat cells, cells centred on the points
    /// (`nearest`), or Gouraud-shaded; masked values leave their cells
    /// transparent.
    ///
    /// Values of several variates ([`MeshValues::Multivariate`]) are
    /// coloured through the bivariate or multivariate colormap of
    /// `options.multivariate`, with the norms autoscaled to each variate;
    /// the mesh then carries the resulting face colours.
    ///
    /// ```
    /// use pltrs::prelude::*;
    /// use pltrs::axes::{Mesh, PcolorOptions};
    /// use pltrs::colors::multivar::MultiColormap;
    /// use pltrs::image::{MultiField, MultivarColorizerOptions};
    /// use pltrs::numeric::Grid;
    /// let ax = Figure::new().subplot();
    /// let a = Grid::from_fn(2, 3, |r, c| (r + c) as f64);
    /// let b = Grid::from_fn(2, 3, |r, c| (r * c) as f64);
    /// let cmap = MultiColormap::get("BiOrangeBlue")?;
    /// let options = PcolorOptions {
    ///     multivariate: Some(MultivarColorizerOptions::new(cmap)),
    ///     ..PcolorOptions::default()
    /// };
    /// ax.pcolormesh(Mesh::new(MultiField::new([a, b])?), options)?;
    /// assert_eq!(ax.xlim(), (0.0, 3.0));
    /// # Ok::<(), Box<dyn std::error::Error>>(())
    /// ```
    ///
    /// # Errors
    ///
    /// When the coordinates are not finite or do not fit the values, the
    /// colormap options are invalid or do not fit the values, or values of
    /// several variates are Gouraud-shaded (which matplotlib 3.11 cannot
    /// draw).
    pub fn pcolormesh(&self, mesh: Mesh, options: PcolorOptions) -> Result<Collection, ImageError> {
        let mesh = pcolor_args(
            mesh,
            default_shading(options.shading),
            MeshFunction::Pcolormesh,
        )?;
        match &mesh.values {
            MeshValues::Scalar(values) => {
                let mappable =
                    mesh_mappable(options.colorizer, options.multivariate.as_ref(), values)?;
                let shape = values.values().shape();
                let values = values.masked_values();
                let handle = self.add_pcolormesh(&mesh, options.props, options.snap);
                handle.set_scaled_mapping(
                    ColorMapping { values, mappable },
                    Some(vec![shape.0, shape.1]),
                );
                Ok(handle)
            }
            MeshValues::Multivariate(field) => {
                if mesh.shading == MeshShading::Gouraud {
                    return Err(ImageError::MultivariateNotSupported("gouraud shading"));
                }
                let mut props = options.props;
                multivariate_faces(field, &options.colorizer, options.multivariate, &mut props)?;
                Ok(self.add_pcolormesh(&mesh, props, options.snap))
            }
        }
    }

    /// The `QuadMesh` of `pcolormesh` over a prepared grid: without edges
    /// or anti-aliasing unless `props` set them, snapped as `snap` (or
    /// `pcolormesh.snap`) says.
    pub(super) fn add_pcolormesh(
        &self,
        mesh: &PreparedMesh,
        mut props: CollectionProps,
        snap: Option<bool>,
    ) -> Collection {
        props
            .edgecolors
            .get_or_insert(EdgeColors::Colors(vec![Color::none()]));
        props.antialiased.get_or_insert(vec![false]);
        let snap = snap.unwrap_or(crate::rc::params().pcolormesh_snap);
        let artist = self.quad_mesh_artist(mesh, props, Some(snap));
        self.add_mesh(artist, mesh)
    }

    /// A `QuadMesh` in data coordinates over the prepared grid, styled by
    /// `props` and `snap`.
    pub(super) fn quad_mesh_artist(
        &self,
        mesh: &PreparedMesh,
        props: CollectionProps,
        snap: Option<bool>,
    ) -> CollectionArtist {
        let mut collection =
            CollectionArtist::quad_mesh(mesh.vertex_grid(), mesh.shading, crate::rc::params());
        props.apply(&mut collection);
        let base = collection.base_mut();
        base.snap = snap;
        base.transform.get_or_insert_with(|| self.trans_data());
        collection
    }

    /// matplotlib's `_update_pcolor_lims`: the mesh's vertices, in data
    /// coordinates, become the data limits and sticky edges, and
    /// autoscaling is requested; the mesh is added with `autolim=False`,
    /// so `relim` leaves it out.
    pub(super) fn add_mesh(
        &self,
        mut collection: CollectionArtist,
        mesh: &PreparedMesh,
    ) -> Collection {
        let transform = collection
            .base_mut()
            .transform
            .get_or_insert_with(|| self.trans_data())
            .clone();
        let mut points = mesh.finite_points();
        let (x_data, y_data) = transform.data_directions(self.id());
        if (x_data || y_data) && !transform.contains_branch(&self.trans_data()) {
            // A mesh in a blend also contributes limits along the axis
            // given in fractions. Map those fractions through the view.
            self.unstale_view();
            let to_data = transform.then(self.trans_data().inverted());
            let resolved = to_data.resolve(&*self.raw().figure_state().borrow());
            if let Ok(map) = resolved {
                map.transform_points(&mut points);
            }
        } else {
            points = grid_points_in_data(Some(&transform), self.id(), points);
        }
        let span = |coord: fn(&Point) -> f64| {
            let values = points.iter().map(coord);
            let min = values.clone().fold(f64::INFINITY, f64::min);
            let max = values.fold(f64::NEG_INFINITY, f64::max);
            vec![min, max]
        };
        collection.base_mut().sticky_edges = (span(|p| p.x), span(|p| p.y));
        Collection::from_raw(self.adopt(collection, &DataUpdate::data(points)))
    }
}

/// The shading, `pcolor.shading` when unset.
pub(super) fn default_shading(shading: Option<Shading>) -> Shading {
    shading.unwrap_or_else(|| crate::rc::params().pcolor_shading)
}

/// `pcolor`'s edge defaults (shared by `tripcolor`): no edges, 0.25 pt
/// wide, and no anti-aliasing unless edges are drawn or it is set.
pub(super) fn pcolor_edge_defaults(props: &mut CollectionProps) {
    let edges_none = props.edgecolors.as_ref().is_none_or(is_none);
    props
        .edgecolors
        .get_or_insert(EdgeColors::Colors(vec![Color::none()]));
    props.linewidths.get_or_insert(vec![0.25]);
    if edges_none {
        props.antialiased.get_or_insert(vec![false]);
    }
}

/// Whether edge colours are matplotlib's `"none"`.
fn is_none(edges: &EdgeColors) -> bool {
    matches!(edges, EdgeColors::Colors(colors) if colors.len() == 1 && colors[0].is_none())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::artist::ArtistHandle;
    use crate::figure::Figure;
    use crate::numeric::Grid;
    use crate::testing::counting_field;
    use crate::transforms::Transform;

    #[test]
    fn transformed_meshes_bound_the_data_where_they_land() {
        let ax = Figure::new().subplot();
        let times10 = Transform::Affine(pltrs_core::Affine2D::identity().scale(10.0, 10.0))
            .then(ax.trans_data());
        let options = PcolorOptions {
            props: CollectionProps::default().transform(times10),
            ..PcolorOptions::default()
        };
        let mesh = ax
            .pcolormesh(Mesh::new(counting_field(2, 3)), options)
            .unwrap();
        assert_eq!(mesh.sticky_edges(), (vec![0.0, 30.0], vec![0.0, 20.0]));
        assert_eq!((ax.xlim(), ax.ylim()), ((0.0, 30.0), (0.0, 20.0)));
    }

    #[test]
    fn a_blended_mesh_maps_axes_fractions_into_the_current_view() {
        for polygons in [true, false] {
            let ax = Figure::new().subplot();
            ax.set_ylim(25.0, 45.0).unwrap();
            let options = PcolorOptions {
                props: CollectionProps::default().transform(ax.trans_xaxis()),
                ..PcolorOptions::default()
            };
            let grid = Mesh::from_coords([1.0, 3.0], [0.0, 1.0], counting_field(1, 1));
            let mesh = if polygons {
                ax.pcolor(grid, options)
            } else {
                ax.pcolormesh(grid, options)
            }
            .unwrap();
            let (x, y) = mesh.sticky_edges();
            assert!((x[0] - 1.0).abs() < 1e-12 && (x[1] - 3.0).abs() < 1e-12);
            assert!((y[0] - 25.0).abs() < 1e-12 && (y[1] - 45.0).abs() < 1e-12);
            assert!((ax.data_lim().bbox.y0() - 25.0).abs() < 1e-12);
            assert!((ax.data_lim().bbox.y1() - 45.0).abs() < 1e-12);
        }
    }

    #[test]
    fn pcolor_skips_masked_cells() {
        let ax = Figure::new().subplot();
        let mask = Grid::from_vec(1, 2, vec![false, true]).unwrap();
        let field =
            ScalarField::masked(Grid::from_vec(1, 2, vec![1.0, 2.0]).unwrap(), &mask).unwrap();
        let mesh = ax
            .pcolor(Mesh::new(field), PcolorOptions::default())
            .unwrap();
        assert_eq!(mesh.sticky_edges(), (vec![0.0, 2.0], vec![0.0, 1.0]));
        let gouraud = PcolorOptions {
            shading: Some(Shading::Gouraud),
            ..PcolorOptions::default()
        };
        assert_eq!(
            ax.pcolor(Mesh::new(counting_field(2, 2)), gouraud).err(),
            Some(ImageError::ShadingNotSupported("gouraud"))
        );
    }

    #[test]
    fn pcolormesh_fits_the_view_to_the_grid() {
        let ax = Figure::new().subplot();
        ax.pcolormesh(
            Mesh::from_coords([0.0, 1.0, 3.0], [0.0, 2.0], counting_field(1, 2)),
            PcolorOptions::default(),
        )
        .unwrap();
        assert_eq!(ax.xlim(), (0.0, 3.0));
        assert_eq!(ax.ylim(), (0.0, 2.0));
        assert_eq!("Gouraud".parse(), Ok(Shading::Gouraud));
        assert!("smooth".parse::<Shading>().is_err());
    }

    /// A two-variate ramp and colouring through `BiOrangeBlue`.
    fn bivariate(rows: usize, cols: usize) -> (MultiField, Option<MultivarColorizerOptions>) {
        use crate::colors::multivar::MultiColormap;
        let field =
            MultiField::new([counting_field(rows, cols), counting_field(rows, cols)]).unwrap();
        let cmap = MultiColormap::get("BiOrangeBlue").unwrap();
        (field, Some(MultivarColorizerOptions::new(cmap)))
    }

    #[test]
    fn multivariate_meshes_carry_their_colours() {
        let ax = Figure::new().subplot();
        let (field, multivariate) = bivariate(1, 2);
        let options = PcolorOptions {
            multivariate,
            props: CollectionProps {
                edgecolors: Some(EdgeColors::Colors(vec!["k".into()])),
                ..CollectionProps::default().alpha(0.5)
            },
            ..PcolorOptions::default()
        };
        let mesh = ax.pcolormesh(Mesh::new(field), options).unwrap();
        let (faces, edges, alpha) = mesh.raw().with::<CollectionArtist, _>(|c| {
            (c.facecolors.clone(), c.edgecolors.clone(), c.base().alpha)
        });
        let faces = faces.expect("mapped face colours");
        assert_eq!(
            faces[1],
            Color::from(pltrs_core::Rgba::new(1.0, 1.0, 1.0, 0.5))
        );
        assert_eq!(alpha, None, "the opacity moved into the colours");
        assert_eq!(
            edges,
            EdgeColors::Colors(vec![Color::from(pltrs_core::Rgba::new(0.0, 0.0, 0.0, 0.5))])
        );
        assert_eq!(ax.xlim(), (0.0, 2.0));
    }

    #[test]
    fn multivariate_data_is_drawn_by_pcolormesh_only() {
        let ax = Figure::new().subplot();
        let (field, multivariate) = bivariate(2, 2);
        let gouraud = PcolorOptions {
            multivariate,
            shading: Some(Shading::Gouraud),
            ..PcolorOptions::default()
        };
        assert_eq!(
            ax.pcolormesh(Mesh::new(field.clone()), gouraud).err(),
            Some(ImageError::MultivariateNotSupported("gouraud shading"))
        );
        let (_, multivariate) = bivariate(2, 2);
        let options = PcolorOptions {
            multivariate,
            ..PcolorOptions::default()
        };
        assert_eq!(
            ax.pcolor(Mesh::new(field.clone()), options).err(),
            Some(ImageError::MultivariateNotSupported("pcolor"))
        );
        assert_eq!(
            ax.pcolormesh(Mesh::new(field), PcolorOptions::default())
                .err(),
            Some(ImageError::ScalarColorizer)
        );
        let (_, multivariate) = bivariate(2, 2);
        let scalar_with_bivariate = PcolorOptions {
            multivariate,
            ..PcolorOptions::default()
        };
        assert_eq!(
            ax.pcolormesh(Mesh::new(counting_field(2, 2)), scalar_with_bivariate)
                .err(),
            Some(ImageError::MultivariateColormap)
        );
        assert_eq!(MeshValues::from(counting_field(2, 3)).shape(), (2, 3));
    }
}
