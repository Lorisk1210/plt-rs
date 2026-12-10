//! Moving colorbars onto the grids of their axes when a figure loses its
//! layout engine.
//!
//! Constrained layout keeps a colorbar beside its axes and places both at
//! each draw. A figure without an engine puts the colorbar of one
//! grid-placed axes on a grid nested in the cell of that axes
//! (matplotlib's `make_axes_gridspec`), so that the subplot parameters
//! place both. When the engine goes
//! ([`Figure::place_by_subplot_params`](crate::figure::Figure::place_by_subplot_params)),
//! the colorbars made under it take that place.

use super::ColorbarOptions;
use super::placement::{ColorbarCax, LocationDefaults, Slot};
use crate::artist::{ArtistHandle, ArtistId};
use crate::axes::AxesState;
use crate::figure::FigureState;
use crate::gridspec::SubplotSpec;
use crate::mplot3d::Axes3DState;

/// Records that the colorbar axes `made` belongs on the grid of its
/// parent in a figure without a layout engine. The engine of the figure
/// kept it beside the parent. [`onto_grids`] moves it onto that grid, with
/// the gap that `options` give it there.
pub(crate) fn remember_grid(made: &ColorbarCax, options: &ColorbarOptions) {
    let defaults = LocationDefaults::new(Some(made.location), None)
        .expect("a location without an orientation is valid");
    let pad = options.pad.unwrap_or(defaults.pad);
    let mut figure = made.cax.raw().figure_state().borrow_mut();
    let cax = made.cax.id();
    if let Some(colorbar) = (figure.layout.colorbars.iter_mut()).find(|c| c.cax == cax) {
        colorbar.grid_pad = Some(pad);
    }
}

/// Moves the colorbars that a layout engine kept beside their one
/// grid-placed parent onto the grid of that parent, in creation order
/// (see [`remember_grid`]). Each one gets the cells that matplotlib's
/// `make_axes_gridspec` gives a colorbar in a figure without an engine.
/// The caller places the axes by the subplot parameters afterwards.
pub(crate) fn onto_grids(figure: &mut FigureState) {
    for index in 0..figure.layout.colorbars.len() {
        let colorbar = &figure.layout.colorbars[index];
        let (Some(pad), &[parent]) = (colorbar.grid_pad, colorbar.parents.as_slice()) else {
            continue;
        };
        let (cax, slot) = (
            colorbar.cax,
            Slot {
                location: colorbar.location,
                fraction: colorbar.fraction,
                shrink: colorbar.shrink,
                pad,
                anchor: colorbar.anchor,
            },
        );
        // A parent that left its grid, or a fraction that leaves no cell,
        // keeps the colorbar where it is.
        let Some(Ok((main, cell))) = subplot_spec_in(figure, parent).map(|spec| slot.split(&spec))
        else {
            continue;
        };
        if let Some(axes) = figure.store.get_as_mut::<AxesState>(parent) {
            axes.subplot_spec = Some(main);
        } else if let Some(axes) = figure.store.get_as_mut::<Axes3DState>(parent) {
            axes.subplot_spec = Some(main);
        }
        if let Some(axes) = figure.store.get_as_mut::<AxesState>(cax) {
            axes.subplot_spec = Some(cell);
        }
        let colorbar = &mut figure.layout.colorbars[index];
        colorbar.pad = pad;
        colorbar.grid_pad = None;
    }
}

/// The grid cell of the 2-D or 3-D axes `id`, if it is on a grid.
fn subplot_spec_in(figure: &FigureState, id: ArtistId) -> Option<SubplotSpec> {
    match figure.store.get_as::<AxesState>(id) {
        Some(axes) => axes.subplot_spec.clone(),
        None => crate::mplot3d::axes3d_subplot_spec(&figure.store, id).cloned(),
    }
}
