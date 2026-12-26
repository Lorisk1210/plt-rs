//! Areas between two curves (matplotlib's `fill_between` and
//! `fill_betweenx`, drawn as a `FillBetweenPolyCollection`).

use pltrs_core::{Path, Point};

use super::broadcast::{broadcast, common_length};
use super::{Axes, DataLimits, PlotError};
use crate::artist::{Artist, ArtistHandle};
use crate::collections::{
    Collection, CollectionArtist, CollectionKind, CollectionProps, CollectionSpec,
};
use crate::lines::{DrawStyle, StepWhere};
use crate::numeric::{contiguous_regions, interp};
use crate::orientation::Orientation;
use crate::units::AxisValues;

/// Options of [`Axes::fill_between`] and [`Axes::fill_betweenx`].
#[derive(Clone, Debug, Default)]
pub struct FillBetweenOptions {
    /// Fill only where set, one flag per point (matplotlib's `where`;
    /// `None` fills everywhere).
    pub mask: Option<Vec<bool>>,
    /// Extend each filled region to where the curves cross.
    pub interpolate: bool,
    /// Fill under a step function instead of straight segments.
    pub step: Option<StepWhere>,
    /// Style of the collection; without a face colour the next colour of
    /// the property cycle is used.
    pub props: CollectionProps,
}

/// The curves `f1(t)` and `f2(t)` with their validity mask.
struct Curves {
    t: Vec<f64>,
    f1: Vec<f64>,
    f2: Vec<f64>,
    /// Points that are selected and finite in all three coordinates.
    fill: Vec<bool>,
}

impl Axes {
    /// Fills between `y1` and `y2` along `x` (matplotlib's
    /// `fill_between`); `y1` and `y2` hold one value or one per point.
    /// Every argument may hold numbers, dates or categories.
    ///
    /// ```
    /// use pltrs::prelude::*;
    /// use pltrs::axes::FillBetweenOptions;
    /// let ax = Figure::new().subplot();
    /// ax.fill_between([0.0, 1.0, 2.0], [1.0, 3.0, 2.0], [0.0], FillBetweenOptions::default())?;
    /// # Ok::<(), pltrs::axes::PlotError>(())
    /// ```
    ///
    /// # Errors
    ///
    /// When the lengths of `x`, `y1`, `y2` or the mask disagree.
    pub fn fill_between(
        &self,
        x: impl Into<AxisValues>,
        y1: impl Into<AxisValues>,
        y2: impl Into<AxisValues>,
        options: FillBetweenOptions,
    ) -> Result<Collection, PlotError> {
        let (xaxis, yaxis) = (self.xaxis(), self.yaxis());
        let curves = Curves::new(
            Orientation::Vertical,
            &xaxis.convert_units(x),
            &yaxis.convert_units(y1),
            &yaxis.convert_units(y2),
            options.mask.as_deref(),
        )?;
        Ok(self.add_fill_between(Orientation::Vertical, &curves, options))
    }

    /// Fills between `x1` and `x2` along `y` (matplotlib's
    /// `fill_betweenx`).
    ///
    /// # Errors
    ///
    /// As [`Axes::fill_between`].
    pub fn fill_betweenx(
        &self,
        y: impl Into<AxisValues>,
        x1: impl Into<AxisValues>,
        x2: impl Into<AxisValues>,
        options: FillBetweenOptions,
    ) -> Result<Collection, PlotError> {
        let (xaxis, yaxis) = (self.xaxis(), self.yaxis());
        let curves = Curves::new(
            Orientation::Horizontal,
            &yaxis.convert_units(y),
            &xaxis.convert_units(x1),
            &xaxis.convert_units(x2),
            options.mask.as_deref(),
        )?;
        Ok(self.add_fill_between(Orientation::Horizontal, &curves, options))
    }

    fn add_fill_between(
        &self,
        orientation: Orientation,
        curves: &Curves,
        options: FillBetweenOptions,
    ) -> Collection {
        let mut props = options.props;
        if !props.sets_face() {
            props = props.facecolor(self.next_patch_color());
        }
        let geometry = FillGeometry::new(orientation, (options.step, options.interpolate), curves);
        let mut collection = geometry.collection(curves);
        props.apply(&mut collection);
        collection
            .base_mut()
            .transform
            .get_or_insert_with(|| self.trans_data());
        Collection::from_raw(self.adopt_measured_collection(collection))
    }
}

/// How a `fill_between` collection turns its curves into polygons
/// (the state of matplotlib's `FillBetweenPolyCollection`).
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct FillGeometry {
    /// `Vertical` fills along x between y values (`fill_between`),
    /// `Horizontal` along y between x values (`fill_betweenx`).
    orientation: Orientation,
    step: Option<StepWhere>,
    interpolate: bool,
    /// The box of the points filled, on both curves, and their smallest
    /// positive coordinates (matplotlib's `_bbox`, which `get_datalim`
    /// gives and the data limits take when the collection is made).
    pub(crate) filled: DataLimits,
}

pltrs_core::archive_struct!(FillGeometry {
    orientation,
    step,
    interpolate,
    filled
});

impl FillGeometry {
    /// The geometry of the collection filling between `curves` along
    /// `orientation`, with the `step` and `interpolate` options.
    fn new(
        orientation: Orientation,
        (step, interpolate): (Option<StepWhere>, bool),
        curves: &Curves,
    ) -> Self {
        let mut geometry = Self {
            orientation,
            step,
            interpolate,
            filled: DataLimits::NULL,
        };
        geometry.filled = curves.filled_limits(geometry);
        geometry
    }

    /// The point at parameter `t` with value `f`.
    fn place(self, t: f64, f: f64) -> Point {
        let (x, y) = self.orientation.place(t, f);
        Point::new(x, y)
    }

    /// The collection filling between `curves`.
    fn collection(self, curves: &Curves) -> CollectionArtist {
        let mut collection = CollectionArtist::new(
            CollectionKind::Poly,
            self.polygons(curves),
            crate::rc::params(),
        );
        collection.fill_geometry = Some(self);
        collection
    }

    /// One polygon per contiguous filled region (matplotlib's
    /// `_make_verts`).
    fn polygons(self, curves: &Curves) -> Vec<Path> {
        contiguous_regions(&curves.fill)
            .into_iter()
            .map(|(start, stop)| curves.region(start, stop, self))
            .collect()
    }
}

impl CollectionSpec {
    /// The area between the curves `f1(t)` and `f2(t)` (matplotlib's
    /// `FillBetweenPolyCollection(t_direction, t, f1, f2, ...)`): along x
    /// between y values for [`Orientation::Vertical`], along y between x
    /// values for [`Orientation::Horizontal`], with the `mask`, `step` and
    /// `interpolate` of `options` and styled by its `props` (the colour
    /// of the property cycle only comes with [`Axes::fill_between`]).
    ///
    /// ```
    /// use pltrs::axes::FillBetweenOptions;
    /// use pltrs::collections::{Collection, CollectionSpec};
    /// use pltrs::orientation::Orientation;
    /// let spec = CollectionSpec::fill_between(
    ///     Orientation::Vertical,
    ///     (&[0.0, 1.0, 2.0], &[0.0], &[1.0, 2.0, 1.0]),
    ///     FillBetweenOptions::default(),
    /// )?;
    /// let fill = Collection::loose(spec);
    /// assert_eq!(fill.paths().len(), 1);
    /// # Ok::<(), pltrs::axes::PlotError>(())
    /// ```
    ///
    /// # Errors
    ///
    /// As [`Axes::fill_between`].
    pub fn fill_between(
        orientation: Orientation,
        (t, f1, f2): (&[f64], &[f64], &[f64]),
        options: FillBetweenOptions,
    ) -> Result<Self, PlotError> {
        let curves = Curves::new(orientation, t, f1, f2, options.mask.as_deref())?;
        let geometry = FillGeometry::new(orientation, (options.step, options.interpolate), &curves);
        let mut artist = geometry.collection(&curves);
        options.props.apply(&mut artist);
        Ok(Self {
            artist,
            autolim: true,
        })
    }
}

impl Collection {
    /// Replaces the curves of a collection made by [`Axes::fill_between`]
    /// (`t` along x) or [`Axes::fill_betweenx`] (`t` along y), keeping its
    /// steps and interpolation; `mask` selects where to fill as the
    /// `fill_between` option does. The data limits stay as they were
    /// (matplotlib's `FillBetweenPolyCollection.set_data`).
    ///
    /// ```
    /// use pltrs::prelude::*;
    /// use pltrs::axes::FillBetweenOptions;
    /// let ax = Figure::new().subplot();
    /// let fill = ax.fill_between([0.0, 1.0], [0.0], [1.0], FillBetweenOptions::default())?;
    /// fill.set_fill_between_data(&[0.0, 1.0, 2.0], &[0.0], &[2.0, 1.0, 2.0], None)?;
    /// // Along y1 and back along y2, closed: 2 · 3 + 2 + 1 vertices.
    /// assert_eq!(fill.paths()[0].vertices().len(), 9);
    /// # Ok::<(), pltrs::axes::PlotError>(())
    /// ```
    ///
    /// # Errors
    ///
    /// When the collection was not made by `fill_between` or
    /// `fill_betweenx`, or as [`Axes::fill_between`].
    pub fn set_fill_between_data(
        &self,
        t: &[f64],
        f1: &[f64],
        f2: &[f64],
        mask: Option<&[bool]>,
    ) -> Result<&Self, PlotError> {
        let mut geometry = self.fill_geometry().ok_or(PlotError::NotFillBetween)?;
        let curves = Curves::new(geometry.orientation, t, f1, f2, mask)?;
        let paths = geometry.polygons(&curves);
        geometry.filled = curves.filled_limits(geometry);
        self.raw().with_mut::<CollectionArtist, _>(|c| {
            c.paths = paths;
            c.fill_geometry = Some(geometry);
        });
        Ok(self)
    }

    /// The box of the points a collection made by [`Axes::fill_between`]
    /// or [`Axes::fill_betweenx`] fills (where its mask is set), on both
    /// curves, with their smallest positive coordinates; `None` for other
    /// collections (matplotlib's `FillBetweenPolyCollection._bbox`, which
    /// its `get_datalim` gives: the regions extended to where the curves
    /// cross are left out).
    ///
    /// ```
    /// use pltrs::prelude::*;
    /// use pltrs::axes::FillBetweenOptions;
    /// let ax = Figure::new().subplot();
    /// let options = FillBetweenOptions { mask: Some(vec![false, true, true]), interpolate: true, ..Default::default() };
    /// let fill = ax.fill_between([0.0, 1.0, 2.0], [0.0, 2.0, 1.0], [1.0], options)?;
    /// let filled = fill.fill_between_limits().expect("a fill");
    /// assert_eq!((filled.bbox.x0(), filled.bbox.x1()), (1.0, 2.0));
    /// # Ok::<(), pltrs::axes::PlotError>(())
    /// ```
    pub fn fill_between_limits(&self) -> Option<DataLimits> {
        self.fill_geometry().map(|geometry| geometry.filled)
    }

    /// How the collection makes its polygons, if `fill_between` made it.
    fn fill_geometry(&self) -> Option<FillGeometry> {
        self.raw().with::<CollectionArtist, _>(|c| c.fill_geometry)
    }
}

impl Curves {
    /// Validates and broadcasts the curves (matplotlib's `_validate_shapes`
    /// and `_get_data_mask`); `orientation` only names the arguments.
    fn new(
        orientation: Orientation,
        t: &[f64],
        f1: &[f64],
        f2: &[f64],
        mask: Option<&[bool]>,
    ) -> Result<Self, PlotError> {
        let names = match orientation {
            Orientation::Vertical => ("x", "y1", "y2"),
            Orientation::Horizontal => ("y", "x1", "x2"),
        };
        let n = common_length(&[(names.0, t.len()), (names.1, f1.len()), (names.2, f2.len())])?;
        if let Some(mask) = mask
            && mask.len() != t.len()
        {
            return Err(PlotError::Broadcast {
                argument: "where",
                len: mask.len(),
                points: t.len(),
            });
        }
        let t = broadcast(names.0, t, n)?;
        let f1 = broadcast(names.1, f1, n)?;
        let f2 = broadcast(names.2, f2, n)?;
        let selected = |i: usize| mask.is_none_or(|m| m.get(i).copied().unwrap_or(m[0]));
        let fill = (0..n)
            .map(|i| selected(i) && t[i].is_finite() && f1[i].is_finite() && f2[i].is_finite())
            .collect();
        Ok(Self { t, f1, f2, fill })
    }

    /// The box of every filled point on both curves, placed by
    /// `geometry`, with their smallest positive coordinates.
    fn filled_limits(&self, geometry: FillGeometry) -> DataLimits {
        let points = self
            .filled_points(&self.f1, geometry)
            .chain(self.filled_points(&self.f2, geometry));
        let mut limits = DataLimits::NULL;
        limits.update_from_iter(&points, true, true);
        limits
    }

    /// The filled points of the curve `f`, placed by `geometry`.
    fn filled_points<'a>(
        &'a self,
        f: &'a [f64],
        geometry: FillGeometry,
    ) -> impl Iterator<Item = Point> + Clone + 'a {
        (0..self.t.len())
            .filter(|&i| self.fill[i])
            .map(move |i| geometry.place(self.t[i], f[i]))
    }

    /// The polygon of the region `start..stop`, placed by `geometry`: along
    /// `f1`, then back along `f2` (matplotlib's `_make_verts_for_region`),
    /// stepped as `geometry` steps.
    fn region(&self, start: usize, stop: usize, geometry: FillGeometry) -> Path {
        let (t, f1, f2) = (
            &self.t[start..stop],
            &self.f1[start..stop],
            &self.f2[start..stop],
        );
        let stepped = geometry.step.map(|step| {
            DrawStyle::from(step)
                .apply(t, &[f1, f2])
                .expect("the curves have equal lengths")
        });
        let (t, f1, f2) = match &stepped {
            Some(rows) => (&rows[0][..], &rows[1][..], &rows[2][..]),
            None => (t, f1, f2),
        };
        let (first, last) = if geometry.interpolate {
            (self.crossing(start), self.crossing(stop))
        } else {
            ((t[0], f2[0]), (t[t.len() - 1], f2[f2.len() - 1]))
        };
        let outline = std::iter::once(first)
            .chain(t.iter().copied().zip(f1.iter().copied()))
            .chain(std::iter::once(last))
            .chain(t.iter().copied().zip(f2.iter().copied()).rev());
        Path::polygon(outline.map(|(t, f)| geometry.place(t, f)))
    }

    /// Where the curves cross next to index `idx`, or the nearest valid
    /// point (matplotlib's `_get_interpolating_points`).
    fn crossing(&self, idx: usize) -> (f64, f64) {
        let before = idx.saturating_sub(1);
        let end = (idx + 1).min(self.t.len());
        // Only a masked difference selects the other endpoint. A
        // missing coordinate still participates in the interpolation.
        let valid = |i: usize| self.f1[i].is_finite() && self.f2[i].is_finite();
        if end - before == 2 {
            if !valid(idx) {
                return (self.t[before], self.f1[before]);
            }
            if !valid(before) {
                return (self.t[idx], self.f1[idx]);
            }
        }
        let t = &self.t[before..end];
        let diff: Vec<f64> = (before..end).map(|i| self.f1[i] - self.f2[i]).collect();
        let root = interp_sorted(0.0, &diff, t);
        (root, interp_sorted(root, t, &self.f1[before..end]))
    }
}

/// Sort the two samples of a crossing as a masked array would, with
/// missing coordinates last. `NumPy` uses the last of two equal samples.
fn interp_sorted(x: f64, xp: &[f64], fp: &[f64]) -> f64 {
    match (xp, fp) {
        ([a, b], [fa, fb]) if !a.is_finite() || (b.is_finite() && a > b) => {
            interp(x, &[*b, *a], &[*fb, *fa], None)
        }
        _ => interp(x, xp, fp, None),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn new_curves_keep_the_steps_and_the_data_limits() {
        use crate::figure::Figure;

        let ax = Figure::new().subplot();
        let options = FillBetweenOptions {
            step: Some(StepWhere::Pre),
            ..FillBetweenOptions::default()
        };
        let fill = ax
            .fill_between([0.0, 1.0, 2.0], [0.0], [1.0], options)
            .unwrap();
        let limits = ax.data_lim();
        fill.set_fill_between_data(&[0.0, 1.0, 2.0], &[0.0], &[5.0, 6.0, 7.0], None)
            .unwrap();
        assert_eq!(ax.data_lim(), limits, "the data limits stay");
        let outline = fill.paths()[0].vertices().to_vec();
        // Two stepped curves of 2 · 3 - 1 points, their ends and the closure.
        assert_eq!(outline.len(), 2 * 5 + 2 + 1);
        assert!(outline.iter().any(|p| (p.y - 7.0).abs() < 1e-12));
        let lines = ax.vlines([1.0], [0.0], [1.0]).unwrap();
        assert_eq!(
            lines
                .set_fill_between_data(&[0.0], &[0.0], &[1.0], None)
                .err(),
            Some(PlotError::NotFillBetween)
        );
    }

    #[test]
    fn fill_limits_follow_the_transform_before_data_coordinates() {
        use crate::figure::Figure;
        use crate::transforms::{Affine2D, Transform};

        let ax = Figure::new().subplot();
        let affine = Affine2D::scaling(1.25, 2.0).translate(3.0, 4.0);
        let transform = Transform::Affine(affine).then(ax.trans_data());
        let options = FillBetweenOptions {
            props: CollectionProps::default().transform(transform),
            ..FillBetweenOptions::default()
        };
        let fill = ax
            .fill_between([1.0, 2.0], [3.0, 5.0], [0.0], options)
            .unwrap();
        let limits = ax.data_lim();
        assert_eq!(limits.bbox.p0, Point::new(4.25, 4.0));
        assert_eq!(limits.bbox.p1, Point::new(5.5, 14.0));
        assert_eq!(
            fill.fill_between_limits().unwrap().bbox.p0,
            Point::new(1.0, 0.0)
        );
        ax.relim(false);
        assert_eq!(ax.data_lim(), limits);
    }

    #[test]
    fn only_data_directions_extend_the_data_limits() {
        use crate::figure::Figure;

        let ax = Figure::new().subplot();
        let options = FillBetweenOptions {
            mask: Some(vec![false, true, true, false]),
            props: CollectionProps::default().transform(ax.trans_xaxis()),
            ..FillBetweenOptions::default()
        };
        ax.fill_between([0.0, 1.0, 2.0, 3.0], [0.0], [1.0], options)
            .unwrap();
        let limits = ax.data_lim().bbox;
        assert_eq!((limits.x0(), limits.x1()), (1.0, 2.0), "the filled x");
        assert!(limits.y0().is_infinite(), "the heights are axes fractions");
    }

    #[test]
    fn crossings_use_the_last_value_at_repeated_coordinates() {
        let curves = Curves::new(
            Orientation::Vertical,
            &[0.0, 1.0, 1.0, 2.0],
            &[1.0, 2.0, -3.0, -4.0],
            &[0.0],
            None,
        )
        .unwrap();
        assert_eq!(curves.crossing(2), (1.0, -3.0));
        let gap = Curves::new(
            Orientation::Vertical,
            &[0.0, 1.0, f64::NAN, 3.0],
            &[1.0, 2.0, -3.0, -4.0],
            &[0.0],
            None,
        )
        .unwrap();
        let (x, y) = gap.crossing(2);
        assert!(x.is_nan() && y.is_nan());
    }

    #[test]
    fn interpolation_matches_numpy() {
        assert_eq!(interp_sorted(0.0, &[1.0, -1.0], &[2.0, 3.0]), 2.5);
        assert_eq!(interp_sorted(5.0, &[1.0, 2.0], &[10.0, 20.0]), 20.0);
        assert_eq!(interp_sorted(0.0, &[4.0], &[7.0]), 7.0);
    }
}
