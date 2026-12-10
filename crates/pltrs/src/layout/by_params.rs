//! Ending the layout of an engine: the subplot parameters place the
//! subplots from then on, as in a figure that never had an engine.
//!
//! The modern looks give each figure constrained layout
//! (`figure.constrained_layout.use`). A program written for matplotlib
//! does not expect that engine. When it calls `subplots_adjust`, it
//! places the subplots itself. Under
//! `pltrs.subplots_adjust.replace_constrained`, the engine of the look
//! ends there. An engine that the program chose stays, as in matplotlib.

use super::{LayoutEngine, LayoutState, TightLayout};
use crate::artist::ArtistHandle;
use crate::figure::{Figure, FigureState};
use crate::gridspec::GridSpecError;

impl LayoutState {
    /// Whether `subplots_adjust` ends the layout of the engine: under
    /// `pltrs.subplots_adjust.replace_constrained`, for constrained layout
    /// that the rc parameters chose.
    pub(crate) fn yields_to_subplot_params(&self) -> bool {
        self.engine_by_rc
            && matches!(self.engine, Some(LayoutEngine::Constrained(_)))
            && crate::rc::params().pltrs_subplots_adjust_replace_constrained
    }
}

impl FigureState {
    /// Leaves the figure without a layout engine and without a
    /// placeholder for one, as a figure that never had an engine. The
    /// colorbars that the engine kept beside their one grid-placed axes
    /// move onto the grid of that axes. The caller places the subplots by
    /// the subplot parameters. Returns the parameters of a `tight_layout`
    /// that the engine kept from running.
    pub(crate) fn end_layout_engine(&mut self) -> Option<TightLayout> {
        self.layout.engine = None;
        self.layout.engine_by_rc = false;
        crate::colorbar::onto_grids(self);
        self.stale = true;
        self.layout.kept_tight.take()
    }
}

impl Figure {
    /// Places the subplots by the subplot parameters from now on, as in a
    /// figure that never had a layout engine. The layout engine goes, and
    /// no placeholder stays for it. A colorbar that the engine kept beside
    /// its one grid-placed axes moves onto the grid of that axes, where a
    /// figure without an engine makes it.
    ///
    /// Under `pltrs.subplots_adjust.replace_constrained`, which the modern
    /// looks set, [`subplots_adjust`](Self::subplots_adjust) does this for
    /// constrained layout that `figure.constrained_layout.use` chose.
    ///
    /// ```
    /// use pltrs::figure::Figure;
    /// use pltrs::layout::LayoutEngine;
    /// let fig = Figure::new();
    /// fig.set_layout_engine(LayoutEngine::constrained())?;
    /// let ax = fig.subplot();
    /// fig.place_by_subplot_params()?;
    /// assert!(fig.layout_engine().is_none());
    /// let params = fig.subplot_params();
    /// assert_eq!(ax.position().x0(), params.left);
    /// # Ok::<(), Box<dyn std::error::Error>>(())
    /// ```
    ///
    /// # Errors
    ///
    /// When the subplot parameters cannot place a grid.
    pub fn place_by_subplot_params(&self) -> Result<&Self, GridSpecError> {
        let params = self.subplot_params();
        let mut state = self.raw().figure_state().borrow_mut();
        state.end_layout_engine();
        state.set_subplot_params(params)?;
        Ok(self)
    }
}

#[cfg(test)]
mod tests {
    use pltrs_core::Bbox;

    use super::*;
    use crate::axes::ImshowOptions;
    use crate::colorbar::ColorbarOptions;
    use crate::gridspec::SubplotOverrides;
    use crate::numeric::Grid;

    /// Runs `f` with the parameters of the modern look, and with
    /// `figure.constrained_layout.use` as `constrained` says.
    fn in_modern_look<R>(constrained: bool, f: impl FnOnce() -> R) -> R {
        crate::rc::context(|| {
            crate::rc::replace(crate::look::FigureLook::Modern.params());
            let value = if constrained { "True" } else { "False" };
            crate::rc::set("figure.constrained_layout.use", value).unwrap();
            f()
        })
    }

    fn left(left: f64) -> SubplotOverrides {
        SubplotOverrides {
            left: Some(left),
            ..SubplotOverrides::default()
        }
    }

    #[test]
    fn subplots_adjust_ends_the_constrained_layout_of_the_look() {
        in_modern_look(true, || {
            let fig = Figure::new();
            let ax = fig.subplot();
            assert!(matches!(
                fig.layout_engine(),
                Some(LayoutEngine::Constrained(_))
            ));
            fig.subplots_adjust(left(0.3)).unwrap();
            assert_eq!(fig.layout_engine(), None);
            fig.layout();
            assert_eq!(ax.position().x0(), 0.3, "no engine moves the axes again");
            // A colorbar made now goes on the grid, as in matplotlib.
            let data = Grid::from_vec(2, 2, vec![1.0, 2.0, 3.0, 4.0]).unwrap();
            let image = ax.imshow(data, ImshowOptions::default()).unwrap();
            let colorbar = fig.colorbar(&image, ColorbarOptions::default()).unwrap();
            assert!(colorbar.ax().subplot_spec().is_some());
        });
    }

    #[test]
    fn subplots_adjust_leaves_an_engine_that_the_program_chose() {
        in_modern_look(true, || {
            let fig = Figure::new();
            fig.set_layout_engine(LayoutEngine::constrained()).unwrap();
            let ax = fig.subplot();
            fig.subplots_adjust(left(0.3)).unwrap();
            assert_eq!(fig.layout_engine(), Some(LayoutEngine::constrained()));
            fig.layout();
            assert!(ax.position().x0() < 0.3, "the engine placed the axes");

            // An engine that the program removed is a choice too.
            let fig = Figure::new();
            fig.set_layout_engine(None).unwrap();
            fig.subplots_adjust(left(0.3)).unwrap();
            assert!(matches!(
                fig.layout_engine(),
                Some(LayoutEngine::PlaceHolder(_))
            ));
        });
    }

    #[test]
    fn subplots_adjust_keeps_constrained_layout_in_the_matplotlib_look() {
        crate::rc::context(|| {
            crate::rc::set("figure.constrained_layout.use", "True").unwrap();
            let fig = Figure::new();
            let ax = fig.subplot();
            fig.subplots_adjust(left(0.3)).unwrap();
            assert!(matches!(
                fig.layout_engine(),
                Some(LayoutEngine::Constrained(_))
            ));
            fig.layout();
            assert!(ax.position().x0() < 0.3);
        });
    }

    /// The positions of the image axes and of the colorbar axes of a
    /// figure with one image and its colorbar, after `adjust`.
    fn adjusted_colorbar(constrained: bool, adjust: SubplotOverrides) -> (Figure, [Bbox; 2]) {
        in_modern_look(constrained, || {
            let fig = Figure::new();
            let ax = fig.subplot();
            let data = Grid::from_vec(2, 2, vec![1.0, 2.0, 3.0, 4.0]).unwrap();
            let image = ax.imshow(data, ImshowOptions::default()).unwrap();
            let colorbar = fig.colorbar(&image, ColorbarOptions::default()).unwrap();
            fig.layout();
            fig.subplots_adjust(adjust).unwrap();
            fig.layout();
            let positions = [ax.position(), colorbar.ax().position()];
            (fig, positions)
        })
    }

    #[test]
    fn colorbars_of_the_ended_layout_go_on_the_grids_of_their_axes() {
        let (fig, ended) = adjusted_colorbar(true, left(0.3));
        let (_, never_had) = adjusted_colorbar(false, left(0.3));
        assert_eq!(fig.layout_engine(), None);
        assert_eq!(ended, never_had, "as in a figure without an engine");
        let [image, colorbar] = ended;
        assert!(
            image.x1() < colorbar.x0(),
            "the colorbar is beside the image"
        );
        // Removing the colorbar gives the image its cell back.
        let cax = fig.axes().pop().unwrap();
        cax.remove();
        let ax = fig.axes().pop().unwrap();
        assert!(
            ax.subplot_spec()
                .is_some_and(|spec| spec.gridspec().parent().is_none())
        );
    }

    #[test]
    fn a_kept_tight_layout_runs_when_the_constrained_layout_ends() {
        let top = SubplotOverrides {
            top: Some(0.8),
            ..SubplotOverrides::default()
        };
        let positions = |constrained| {
            in_modern_look(constrained, || {
                let fig = Figure::new();
                let axes = fig.subplots(2, 2).unwrap();
                for ax in axes.as_slice() {
                    ax.set_title("title");
                    ax.set_xlabel("x");
                }
                fig.tight_layout(TightLayout::default()).unwrap();
                fig.subplots_adjust(top).unwrap();
                fig.layout();
                assert!(matches!(
                    fig.layout_engine(),
                    Some(LayoutEngine::PlaceHolder(_))
                ));
                (fig.subplot_params(), fig.axes()[0].position())
            })
        };
        let (params, first) = positions(true);
        assert_eq!(
            (params, first),
            positions(false),
            "as in matplotlib's order of calls"
        );
        assert_eq!(params.top, 0.8);
        assert_ne!(params.hspace, crate::rc::params().figure_subplot_hspace);
    }

    #[test]
    fn clearing_the_figure_forgets_a_kept_tight_layout() {
        in_modern_look(true, || {
            let fig = Figure::new();
            fig.subplots(2, 2).unwrap();
            fig.tight_layout(TightLayout::default()).unwrap();
            fig.clear();
            fig.subplot();
            fig.subplots_adjust(left(0.3)).unwrap();
            assert_eq!(fig.layout_engine(), None, "no tight pass ran");
        });
    }
}
