//! `_native.figure`: figures, subfigures, their subplots and layout
//! engines (matplotlib's `figure`); `_native.backends` prints them.

use pltrs::artist::{DrawErrorKind, RawHandle};
use pltrs::axes::{Axes, ProjectionKind};
use pltrs::colors::Color;
use pltrs::figure::{AxesRectError, DrawErrors, Figure, SaveError, SizeError, SubfigureOptions};
use pltrs::gridspec::{GridSpecError, SubplotOverrides, SubplotSpec};
use pltrs::image::BitmapFormat;
use pltrs::layout::{
    ConstrainedLayout, LayoutEngine, LayoutEngineError, PlaceHolderLayout, SolvedGrid, TightLayout,
};
use pltrs::mplot3d::SharedAxes;
use pltrs::projections::InitialShares;
use pltrs::text::Text;
use pltrs_core::alloc::caused_by_out_of_memory;
use pltrs_render::{RasterBackendError, VectorError};

use super::gridspec::Overrides;
use crate::binding::prelude::*;
use crate::binding::registered_error;

artist_handle!(Figure);

impl From<GridSpecError> for PyErr {
    fn from(err: GridSpecError) -> Self {
        PyErr::value_error(err.to_string())
    }
}

impl From<AxesRectError> for PyErr {
    /// `ValueError`, with the message of matplotlib's `Axes` for a negative
    /// size (its `add_axes` checks the rest).
    fn from(err: AxesRectError) -> Self {
        match err {
            AxesRectError::NegativeSize(_) => {
                PyErr::value_error("Width and height specified must be non-negative")
            }
            AxesRectError::NonFinite(_) => PyErr::value_error(err.to_string()),
        }
    }
}

impl From<LayoutEngineError> for PyErr {
    /// matplotlib's `RuntimeError` when a colorbar pins the engine.
    fn from(err: LayoutEngineError) -> Self {
        match err {
            LayoutEngineError::IncompatibleColorbars => PyErr::runtime_error(
                "Colorbar layout of new layout engine not compatible with old engine, and a \
                 colorbar has been created.  Engine not changed.",
            ),
        }
    }
}

impl From<SizeError> for PyErr {
    fn from(err: SizeError) -> Self {
        PyErr::value_error(err.to_string())
    }
}

impl From<DrawErrors> for PyErr {
    /// The first problem as matplotlib raises it, drawing stopping there
    /// (see [`draw_error`]), else a `RuntimeError` naming every problem.
    fn from(errors: DrawErrors) -> Self {
        errors
            .0
            .first()
            .and_then(|first| draw_error(first.kind, &first.message))
            .unwrap_or_else(|| PyErr::runtime_error(errors.to_string()))
    }
}

/// The exception matplotlib raises for a problem of `kind` met drawing,
/// with `message`: those of [`draw_exception`], and numpy's `LinAlgError`
/// for a matrix without inverse; `None` for any other problem.
pub(in crate::modules) fn draw_error(kind: DrawErrorKind, message: &str) -> Option<PyErr> {
    if kind == DrawErrorKind::Singular {
        return Some(registered_error("LinAlgError", message));
    }
    // A TeX file kpathsea cannot find: `dviread`'s message, which names
    // matplotlib where pltrs (Rust) names itself.
    let message = match message.strip_prefix(RUST_TEX_IMPLEMENTATION) {
        Some(rest) => format!("Matplotlib's TeX implementation{rest}"),
        None => message.to_owned(),
    };
    draw_exception(kind).map(|kind| PyErr::new(kind, message))
}

/// How pltrs (Rust)'s message for a TeX file not found starts.
const RUST_TEX_IMPLEMENTATION: &str = "pltrs' TeX implementation";

/// The exception matplotlib raises for a problem of `kind` met drawing:
/// a `ValueError` for a value of the program's that cannot be drawn
/// (malformed mathtext, ...), a `TypeError` for one of the wrong type, an
/// `OverflowError` for an infinity rounded, a `NotImplementedError` for
/// what matplotlib does not support yet, an `IndexError` for an index out
/// of range, an `AttributeError` for an attribute an artist's class
/// lacks, a `MemoryError` for memory the system refused, a `RuntimeError`
/// with the message of a library refusing what it is asked; `None` for
/// any other problem.
pub(in crate::modules) fn draw_exception(kind: DrawErrorKind) -> Option<ExceptionKind> {
    match kind {
        DrawErrorKind::InvalidValue => Some(ExceptionKind::ValueError),
        DrawErrorKind::InvalidType => Some(ExceptionKind::TypeError),
        DrawErrorKind::Overflow => Some(ExceptionKind::OverflowError),
        DrawErrorKind::Unsupported => Some(ExceptionKind::NotImplementedError),
        DrawErrorKind::OutOfRange => Some(ExceptionKind::IndexError),
        DrawErrorKind::MissingAttribute => Some(ExceptionKind::AttributeError),
        DrawErrorKind::OutOfMemory => Some(ExceptionKind::MemoryError),
        DrawErrorKind::FileNotFound => Some(ExceptionKind::FileNotFoundError),
        DrawErrorKind::Library => Some(ExceptionKind::RuntimeError),
        DrawErrorKind::DivisionByZero => Some(ExceptionKind::ZeroDivisionError),
        DrawErrorKind::Singular | DrawErrorKind::Other => None,
    }
}

impl From<SaveError> for PyErr {
    /// matplotlib's `ValueError` for unknown formats and canvases too large
    /// to make (Agg's limit), `MemoryError` for memory the system refused,
    /// `OSError` for files that cannot be written, the `ValueError` of
    /// matplotlib's PDF writer for a number it cannot write, and the
    /// problems drawing met as [`DrawErrors`] raise them.
    fn from(err: SaveError) -> Self {
        if caused_by_out_of_memory(&err) {
            return PyErr::new(ExceptionKind::MemoryError, err.to_string());
        }
        let kind = match err {
            SaveError::Draw(errors) => return errors.into(),
            SaveError::MetadataUnsupported(format) => {
                // matplotlib's message, which names the format as Pillow does.
                return PyErr::value_error(match format.bitmap() {
                    Some(BitmapFormat::Raw) => "metadata not supported for raw/rgba".to_owned(),
                    Some(bitmap) => {
                        format!("metadata not supported for format '{}'", bitmap.name())
                    }
                    None => err.to_string(),
                });
            }
            SaveError::Vector(VectorError::StreamedImage) => {
                // matplotlib's own message, which names no document.
                return PyErr::value_error(VectorError::StreamedImage.to_string());
            }
            SaveError::Vector(VectorError::NonFinite(_)) => {
                // matplotlib's PDF writer refusing a number it cannot write.
                return PyErr::value_error("Can only output finite numbers in PDF");
            }
            SaveError::Io(_) => ExceptionKind::OSError,
            SaveError::UnsupportedFormat(_) | SaveError::Backend(RasterBackendError::Canvas(_)) => {
                ExceptionKind::ValueError
            }
            _ => ExceptionKind::RuntimeError,
        };
        PyErr::new(kind, err.to_string())
    }
}

/// A figure of `width × height` inches at `dpi`, whose layout engine runs
/// only when it is drawn, as matplotlib's does.
fn new(width: f64, height: f64, dpi: f64) -> PyResult<Figure> {
    let figure = Figure::with_size(width, height, dpi);
    figure.set_layout_when_drawn_only(true);
    Ok(figure)
}

/// The figure's size in inches.
fn get_size_inches(figure: Figure) -> PyResult<(f64, f64)> {
    Ok(figure.size_inches())
}

/// Resizes the figure.
fn set_size_inches(figure: Figure, width: f64, height: f64) -> PyResult<()> {
    figure.set_size_inches(width, height)?;
    Ok(())
}

/// The part of the figure a print running now is cut to, as
/// `(x0, y0, x1, y1)` in inches, or `None` (see `Figure::print_window`).
fn print_window(figure: Figure) -> PyResult<Option<(f64, f64, f64, f64)>> {
    Ok(figure
        .print_window()
        .map(|window| (window.x0(), window.y0(), window.x1(), window.y1())))
}

/// The figure's resolution.
fn get_dpi(figure: Figure) -> PyResult<f64> {
    Ok(figure.dpi())
}

/// Sets the figure's resolution.
fn set_dpi(figure: Figure, dpi: f64) -> PyResult<()> {
    figure.set_dpi(dpi);
    Ok(())
}

/// Sets the background colour.
fn set_facecolor(figure: Figure, color: Color) -> PyResult<()> {
    figure.set_facecolor(color);
    Ok(())
}

/// The background colour.
fn get_facecolor(figure: Figure) -> PyResult<Color> {
    Ok(figure.facecolor())
}

/// Sets the frame's colour.
fn set_edgecolor(figure: Figure, color: Color) -> PyResult<()> {
    figure.set_edgecolor(color);
    Ok(())
}

/// Sets the frame's width.
fn set_linewidth(figure: Figure, width: f64) -> PyResult<()> {
    figure.set_linewidth(width);
    Ok(())
}

/// Shows or hides the figure's background patch.
fn set_frameon(figure: Figure, frameon: bool) -> PyResult<()> {
    figure.set_frameon(frameon);
    Ok(())
}

/// The current axes, `None` when the figure has none.
fn current_axes(figure: Figure) -> PyResult<Option<Axes>> {
    Ok(figure.current_axes())
}

/// Whether `axes` is on the figure's axes stack.
fn in_axes_stack(figure: Figure, axes: Axes) -> PyResult<bool> {
    Ok(figure.in_axes_stack(&axes))
}

/// Makes `axes` current. A text transform can check membership during
/// measurement. The binding can defer this change only if it returns nothing.
fn sca(figure: Figure, axes: Axes) -> PyResult<()> {
    figure.sca(&axes);
    Ok(())
}

/// The figure's axes, in the order they were added.
fn axes(figure: Figure) -> PyResult<Vec<Axes>> {
    Ok(figure.axes())
}

/// Sets the figure's centred title.
fn suptitle(figure: Figure, text: String) -> PyResult<Text> {
    Ok(figure.suptitle(text))
}

/// Sets the figure's centred x label.
fn supxlabel(figure: Figure, text: String) -> PyResult<Text> {
    Ok(figure.supxlabel(text))
}

/// Sets the figure's centred y label.
fn supylabel(figure: Figure, text: String) -> PyResult<Text> {
    Ok(figure.supylabel(text))
}

/// The strings of the figure's centred title, x label and y label, empty
/// where unset (`get_suptitle`, `get_supxlabel`, `get_supylabel`).
fn super_texts(figure: Figure) -> PyResult<(String, String, String)> {
    Ok((
        figure.suptitle_text(),
        figure.supxlabel_text(),
        figure.supylabel_text(),
    ))
}

/// Lists `text`, added to the figure as an artist, among its texts
/// (`fig.texts.append(text)`; `Figure::list_among_texts`).
fn list_among_texts(figure: Figure, text: Text) -> PyResult<()> {
    figure.list_among_texts(&text);
    Ok(())
}

/// The texts added to the figure itself (`fig.texts`).
fn texts(figure: Figure) -> PyResult<Vec<Text>> {
    Ok(figure.texts())
}

/// The artists added to the figure itself that no other list holds
/// (`fig.artists`).
fn artists(figure: Figure) -> PyResult<Vec<RawHandle>> {
    Ok(figure.artists())
}

/// The built-in projection named `name` (`"polar"`, `"hammer"`...).
pub(super) fn projection_kind(name: &str) -> PyResult<ProjectionKind> {
    ProjectionKind::BUILTIN
        .into_iter()
        .find(|kind| kind.name() == name)
        .ok_or_else(|| PyErr::value_error(format!("Unknown projection {name:?}")))
}

/// The topmost visible axes containing the display point `(x, y)`
/// (matplotlib's `canvas.inaxes`).
fn axes_at(figure: Figure, x: f64, y: f64) -> PyResult<Option<Axes>> {
    Ok(pltrs::navigation::axes_at(
        &figure,
        pltrs::transforms::Point::new(x, y),
    ))
}

/// The Python description of a constrained layout engine: `("constrained",
/// (h_pad, w_pad, hspace, wspace), rect, compress)`.
type ConstrainedSpec = (String, (f64, f64, f64, f64), (f64, f64, f64, f64), bool);

/// The Python description of a tight layout engine: `("tight", pad,
/// h_pad, w_pad, rect)`.
type TightSpec = (String, f64, Option<f64>, Option<f64>, (f64, f64, f64, f64));

/// A layout engine as Python describes it: `("constrained", (h_pad,
/// w_pad, hspace, wspace), rect, compress)`, `("tight", pad, h_pad,
/// w_pad, rect)` with `rect` `(left, bottom, right, top)`, or
/// `("placeholder", adjust_compatible, colorbar_gridspec)`.
struct EngineSpec(LayoutEngine);

impl FromPy<'_> for EngineSpec {
    fn from_py(object: &Bound<'_>) -> PyResult<Self> {
        let kind: String = object
            .try_iter()?
            .next()
            .ok_or_else(|| PyErr::value_error("a layout engine needs a kind"))??
            .extract()?;
        Ok(Self(match kind.as_str() {
            "constrained" => {
                let (_, (h_pad, w_pad, hspace, wspace), rect, compress): ConstrainedSpec =
                    object.extract()?;
                LayoutEngine::Constrained(ConstrainedLayout {
                    w_pad,
                    h_pad,
                    wspace,
                    hspace,
                    rect: [rect.0, rect.1, rect.2, rect.3],
                    compress,
                })
            }
            "tight" => {
                let (_, pad, h_pad, w_pad, rect): TightSpec = object.extract()?;
                LayoutEngine::Tight(TightLayout {
                    pad,
                    h_pad,
                    w_pad,
                    rect: Some([rect.0, rect.1, rect.2, rect.3].map(Some)),
                })
            }
            "placeholder" => {
                let (_, adjust_compatible, colorbar_gridspec): (String, bool, bool) =
                    object.extract()?;
                LayoutEngine::PlaceHolder(PlaceHolderLayout {
                    adjust_compatible,
                    colorbar_gridspec,
                })
            }
            _ => return Err(PyErr::value_error(format!("no layout engine {kind:?}"))),
        }))
    }
}

/// Gives the figure the layout engine `engine` (`None`: none, or a
/// placeholder for the engine it had; `set_layout_engine`). `by_rc` says
/// that the rc parameters chose the engine (`set_layout_engine(None)`).
fn set_layout_engine(figure: Figure, engine: Option<EngineSpec>, by_rc: bool) -> PyResult<()> {
    match engine {
        Some(spec) if by_rc => figure.set_layout_engine_by_rc(spec.0)?,
        engine => figure.set_layout_engine(engine.map(|spec| spec.0))?,
    };
    Ok(())
}

/// Leaves the figure without a layout engine, its subplots placed by the
/// subplot parameters and its colorbars on the grids of their Axes, as in
/// a figure that never had an engine (`subplots_adjust` in the modern
/// looks).
fn place_by_subplot_params(figure: Figure) -> PyResult<()> {
    figure.place_by_subplot_params()?;
    Ok(())
}

/// Lays the figure out once with `engine` (`LayoutEngine.execute`),
/// returning the grids constrained layout solved, if any (see
/// `layoutgrid`).
fn execute_layout(figure: Figure, engine: EngineSpec) -> PyResult<Option<Vec<SolvedGrid>>> {
    Ok(figure.execute_layout(engine.0))
}

/// Axes at `[left, bottom, width, height]` in figure fractions
/// (`add_axes(rect)`).
fn add_axes(figure: Figure, (left, bottom, width, height): (f64, f64, f64, f64)) -> PyResult<Axes> {
    Ok(figure.add_axes([left, bottom, width, height])?)
}

/// `axes`, made for the constructor of an Axes class, whose `clear` (run
/// next, as matplotlib's `__init__` runs it) makes its default formatters:
/// those of the making are not counted (see
/// `pltrs::scale::take_scalar_formatters_made`).
fn for_constructor(axes: Axes) -> Axes {
    pltrs::scale::take_scalar_formatters_made();
    axes
}

/// An axes of `figure` at `[left, bottom, width, height]` in its
/// fractions, made outside it until `add_axes(ax)` adds it (matplotlib's
/// `Axes(fig, rect)`).
fn removed_axes(
    figure: Figure,
    (left, bottom, width, height): (f64, f64, f64, f64),
) -> PyResult<Axes> {
    Ok(for_constructor(
        figure.removed_axes([left, bottom, width, height])?,
    ))
}

/// An axes of `figure` on the block `spec`, made outside it until
/// `add_subplot(ax)` adds it (matplotlib's `Axes(fig, subplotspec)`).
fn removed_subplot(figure: Figure, spec: SubplotSpec) -> PyResult<Axes> {
    Ok(for_constructor(figure.removed_subplot(&spec)?))
}

/// Axes with the projection `projection` at `[left, bottom, width,
/// height]` in figure fractions, made outside the figure until
/// `add_axes(ax)` adds them (`PolarAxes(fig, rect)`).
fn removed_axes_projection(
    figure: Figure,
    (left, bottom, width, height): (f64, f64, f64, f64),
    projection: String,
) -> PyResult<Axes> {
    let kind = projection_kind(&projection)?;
    figure
        .removed_axes_with_projection([left, bottom, width, height], kind)
        .map(for_constructor)
        .map_err(|err| PyErr::value_error(err.to_string()))
}

/// Axes with the projection `projection` on the block `spec`, made outside
/// the figure until `add_subplot(ax)` adds them (`PolarAxes(fig,
/// subplotspec)`).
fn removed_subplot_projection(
    figure: Figure,
    spec: SubplotSpec,
    projection: String,
) -> PyResult<Axes> {
    let kind = projection_kind(&projection)?;
    figure
        .removed_subplot_with_projection(&spec, kind)
        .map(for_constructor)
        .map_err(|err| PyErr::value_error(err.to_string()))
}

/// Axes with the projection `projection` at `[left, bottom, width,
/// height]` in figure fractions (`add_axes(rect, projection=...)`),
/// sharing their x and y axes with the axes given, if any, as they are
/// made (`sharex=`, `sharey=`).
fn add_axes_projection(
    figure: Figure,
    (left, bottom, width, height): (f64, f64, f64, f64),
    projection: String,
    (sharex, sharey): (Option<SharedAxes>, Option<SharedAxes>),
) -> PyResult<Axes> {
    let kind = projection_kind(&projection)?;
    let shares = InitialShares {
        x: sharex,
        y: sharey,
    };
    figure
        .add_axes_sharing([left, bottom, width, height], kind, &shares)
        .map_err(|err| PyErr::value_error(err.to_string()))
}

/// Axes with the projection `projection` on the block `spec`
/// (`add_subplot(gs[...], projection=...)`), sharing their x and y axes
/// with the axes given, if any, as they are made (`sharex=`, `sharey=`).
fn add_subplot_spec_projection(
    figure: Figure,
    spec: SubplotSpec,
    projection: String,
    (sharex, sharey): (Option<SharedAxes>, Option<SharedAxes>),
) -> PyResult<Axes> {
    let kind = projection_kind(&projection)?;
    let shares = InitialShares {
        x: sharex,
        y: sharey,
    };
    figure
        .add_subplot_spec_sharing(&spec, kind, &shares)
        .map_err(|err| PyErr::value_error(err.to_string()))
}

/// Changes some of the figure's subplot parameters (`subplots_adjust`).
fn subplots_adjust(
    figure: Figure,
    (left, bottom, right, top, wspace, hspace): Overrides,
) -> PyResult<()> {
    figure.subplots_adjust(SubplotOverrides {
        left,
        bottom,
        right,
        top,
        wspace,
        hspace,
    })?;
    Ok(())
}

/// Changes the subplot parameters of `figure` (a figure or subfigure)
/// alone, the axes placed so far staying where they are (matplotlib's
/// `fig.subplotpars = params`).
fn set_subplot_params(
    figure: Figure,
    (left, bottom, right, top, wspace, hspace): Overrides,
) -> PyResult<()> {
    figure.set_subplot_params(SubplotOverrides {
        left,
        bottom,
        right,
        top,
        wspace,
        hspace,
    })?;
    Ok(())
}

/// A grid of subfigures filling `figure`, row by row (`subfigures`):
/// `spacing` is `(wspace, hspace)`.
fn subfigures(
    figure: Figure,
    (nrows, ncols): (usize, usize),
    (wspace, hspace): (Option<f64>, Option<f64>),
    width_ratios: Option<Vec<f64>>,
    height_ratios: Option<Vec<f64>>,
) -> PyResult<Vec<Figure>> {
    let options = SubfigureOptions {
        wspace,
        hspace,
        width_ratios,
        height_ratios,
    };
    Ok(figure.subfigures(nrows, ncols, options)?.into_vec())
}

/// A subfigure of `figure` covering the block `spec` (`add_subfigure`).
fn add_subfigure(figure: Figure, spec: SubplotSpec) -> PyResult<Figure> {
    Ok(figure.add_subfigure(&spec))
}

/// Removes everything from the figure, its subfigures included (`clear`).
fn clear(figure: Figure) -> PyResult<()> {
    figure.clear();
    Ok(())
}

/// Draws the figure without output (`draw_without_rendering`).
fn draw_without_rendering(figure: Figure) -> PyResult<()> {
    Ok(figure.draw_without_rendering()?)
}

/// Registers the module's functions.
pub(super) fn register(module: &Module<'_>) -> PyResult<()> {
    module.add("new", new)?;
    module.add("set_layout_engine", set_layout_engine)?;
    module.add("place_by_subplot_params", place_by_subplot_params)?;
    module.add("execute_layout", execute_layout)?;
    module.add("add_axes", add_axes)?;
    module.add("removed_axes", removed_axes)?;
    module.add("removed_subplot", removed_subplot)?;
    module.add("removed_axes_projection", removed_axes_projection)?;
    module.add("removed_subplot_projection", removed_subplot_projection)?;
    module.add("add_subplot_spec_projection", add_subplot_spec_projection)?;
    module.add("add_axes_projection", add_axes_projection)?;
    module.add("subplots_adjust", subplots_adjust)?;
    module.add("set_subplot_params", set_subplot_params)?;
    module.add("draw_without_rendering", draw_without_rendering)?;
    module.add("clear", clear)?;
    module.add("subfigures", subfigures)?;
    module.add("add_subfigure", add_subfigure)?;
    module.add("axes_at", axes_at)?;
    module.add("get_size_inches", get_size_inches)?;
    module.add("set_size_inches", set_size_inches)?;
    module.add("get_dpi", get_dpi)?;
    module.add("print_window", print_window)?;
    module.add("set_dpi", set_dpi)?;
    module.add("get_facecolor", get_facecolor)?;
    module.add("set_facecolor", set_facecolor)?;
    module.add("set_edgecolor", set_edgecolor)?;
    module.add("set_linewidth", set_linewidth)?;
    module.add("set_frameon", set_frameon)?;
    module.add("current_axes", current_axes)?;
    module.add("in_axes_stack", in_axes_stack)?;
    module.add("sca", sca)?;
    module.add("axes", axes)?;
    module.add("suptitle", suptitle)?;
    module.add("supxlabel", supxlabel)?;
    module.add("supylabel", supylabel)?;
    module.add("super_texts", super_texts)?;
    module.add("texts", texts)?;
    module.add("list_among_texts", list_among_texts)?;
    module.add("artists", artists)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_background_reads_back_as_set() {
        let fig = Figure::new();
        set_edgecolor(fig.clone(), Color::from("red")).unwrap();
        set_linewidth(fig.clone(), 2.5).unwrap();
        set_frameon(fig.clone(), false).unwrap();
        assert_eq!(fig.edgecolor(), Color::from("red"));
        assert_eq!(fig.linewidth(), 2.5);
        assert!(!fig.frameon());
    }
}
