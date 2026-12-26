//! The part of a long line that its axes shows (matplotlib's `_subslice`
//! optimisation): a line of more than 1000 points with sorted x, in the
//! data coordinates of a rectilinear axes with a linear x scale, without
//! `markevery` and clipped to the axes, draws only the points in the x
//! view plus one on each side. Besides saving work, this keeps short
//! visible parts of long lines eligible for pixel snapping and spared from
//! path simplification, as in matplotlib.

use std::ops::Range;

use super::LineArtist;
use crate::artist::LayoutContext;
use crate::axes::AxesState;
use crate::scale::ScaleName;
use crate::ticker::AxisName;
use crate::transforms::Transform;

/// Lines with more points than this may draw only their visible part
/// (`Line2D._subslice_optim_min_size`).
const MIN_SIZE: usize = 1000;

impl LineArtist {
    /// The points in the current x view, plus one on each side.
    /// An eligible line returns a range even when all its points are in view.
    pub(super) fn subslice(&self, ctx: LayoutContext<'_>) -> Option<Range<usize>> {
        let axes = self.base.parent?;
        let x = self.xdata();
        if x.len() <= MIN_SIZE
            || x.len() != self.ydata.len()
            || self.infinite.is_some()
            || self.markevery.is_some()
            || !self.base.clip_on
            || self.base.transform != Some(Transform::Data(axes))
        {
            return None;
        }
        let state = ctx.store().get_as::<AxesState>(axes)?;
        if !state.projection.is_rectilinear()
            || state.axis(AxisName::X).scale().name() != ScaleName::Linear
        {
            return None;
        }
        let search = self.search_x.get_or_init(|| SearchX::new(x)).as_ref()?;
        let (v0, v1) = state.view_interval(AxisName::X);
        let (low, high) = (v0.min(v1), v0.max(v1));
        let first = search.partition_point(x, |v| v < low);
        let last = search.partition_point(x, |v| v <= high);
        Some(first.saturating_sub(1)..(last + 1).min(x.len()))
    }
}

/// matplotlib's `Line2D._x_filled`. Only the search uses interpolated x
/// values. The path keeps the NaNs so that the line breaks at each gap.
#[derive(Clone, Debug)]
pub(super) enum SearchX {
    Original,
    Sparse(Vec<(usize, f64)>),
    Filled(Vec<f64>),
}

impl SearchX {
    /// As in matplotlib's `_path.is_sorted_and_has_non_nan`, ignore NaNs
    /// when checking the order and require at least one other value.
    fn new(x: &[f64]) -> Option<Self> {
        let mut last = f64::NEG_INFINITY;
        let mut missing = 0;
        for &v in x {
            if v.is_nan() {
                missing += 1;
            } else if v < last {
                return None;
            } else {
                last = v;
            }
        }
        if missing == x.len() {
            return None;
        }
        if missing == 0 {
            return Some(Self::Original);
        }
        // Keep only the replacements unless a filled copy takes less space.
        if missing <= x.len() / 2 {
            let mut values = Vec::with_capacity(missing);
            interpolate(x, |i, v| values.push((i, v)));
            Some(Self::Sparse(values))
        } else {
            let mut filled = x.to_vec();
            interpolate(x, |i, v| filled[i] = v);
            Some(Self::Filled(filled))
        }
    }

    fn partition_point(&self, x: &[f64], before: impl Fn(f64) -> bool) -> usize {
        match self {
            Self::Original => x.partition_point(|&v| before(v)),
            Self::Filled(filled) => filled.partition_point(|&v| before(v)),
            Self::Sparse(values) => x.partition_point(|v| {
                if !v.is_nan() {
                    return before(*v);
                }
                let i = x.element_offset(v).expect("a value in x");
                let j = values.partition_point(|&(k, _)| k < i);
                before(values[j].1)
            }),
        }
    }
}

/// Interpolate each gap between its neighbors. Beyond the ends, use the
/// nearest known value, as numpy's `interp` does.
fn interpolate(x: &[f64], mut put: impl FnMut(usize, f64)) {
    let mut known = x.iter().enumerate().filter(|(_, v)| !v.is_nan());
    let Some((mut left, _)) = known.next() else {
        return;
    };
    for i in 0..left {
        put(i, x[left]);
    }
    for (right, &v) in known {
        for i in left + 1..right {
            put(
                i,
                x[left] + (v - x[left]) * (i - left) as f64 / (right - left) as f64,
            );
        }
        left = right;
    }
    for i in left + 1..x.len() {
        put(i, x[left]);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::artist::{Artist, ArtistHandle};
    use crate::figure::Figure;
    use crate::lines::{Line2D, LineProps, MarkEvery};
    use crate::testing::{Call, RecordingRenderer};
    use pltrs_core::archive::NoProgram;

    /// The vertex count of every line drawn with a width of 1.5 points.
    fn drawn_lines(x: &[f64], props: LineProps) -> Vec<usize> {
        let fig = Figure::new();
        let ax = fig.subplot();
        let y: Vec<f64> = (0..x.len()).map(|i| i as f64).collect();
        ax.plot_with(x, y, props.linewidth(1.5)).unwrap();
        ax.set_xlim(0.0, 2.0)
            .and_then(|ax| ax.set_ylim(0.0, 2.0))
            .expect("finite limits");
        let mut renderer = RecordingRenderer::new(640.0, 480.0, 100.0);
        fig.draw(&mut renderer).unwrap();
        renderer
            .calls
            .into_iter()
            .filter_map(|call| match call {
                Call::Path {
                    points, linewidth, ..
                } if (linewidth - 1.5).abs() < 1e-9 => Some(points.len()),
                _ => None,
            })
            .collect()
    }

    #[test]
    fn long_sorted_lines_draw_the_visible_part() {
        let sorted: Vec<f64> = (0..2000).map(f64::from).collect();
        // Points 0, 1 and 2 plus one past the view.
        assert_eq!(drawn_lines(&sorted, LineProps::default()), [4]);
        let mut shuffled = sorted.clone();
        shuffled.swap(0, 1999);
        assert_eq!(drawn_lines(&shuffled, LineProps::default()), [2000]);
        let marked = LineProps::default().markevery(Some(MarkEvery::Every { start: 0, step: 1 }));
        assert_eq!(drawn_lines(&sorted, marked), [2000]);
        assert_eq!(drawn_lines(&sorted[..1000], LineProps::default()), [1000]);
    }

    #[test]
    fn sortedness_ignores_nans() {
        assert!(SearchX::new(&[1.0, f64::NAN, 3.0]).is_some());
        assert!(SearchX::new(&[3.0, 5.0, f64::NAN, 0.0, 2.0]).is_none());
        assert!(SearchX::new(&[f64::NAN, f64::NAN]).is_none());
        assert!(SearchX::new(&[]).is_none());
    }

    #[test]
    fn sparse_and_dense_gaps_give_the_same_bounds_as_the_filled_data() {
        let n = f64::NAN;
        let filled = [1., 1., 2., 3., 4., 4., 4.];
        for x in [filled, [1., 1., n, n, 4., 4., n], [n, 1., n, n, 4., n, n]] {
            let search = SearchX::new(&x).unwrap();
            for limit in 0..=5 {
                let v = f64::from(limit);
                assert_eq!(
                    search.partition_point(&x, |x| x < v),
                    filled.partition_point(|&x| x < v)
                );
                assert_eq!(
                    search.partition_point(&x, |x| x <= v),
                    filled.partition_point(|&x| x <= v)
                );
            }
        }
    }

    fn range(line: &Line2D) -> Option<Range<usize>> {
        let state = line.raw().figure_state().borrow();
        line.raw()
            .with::<LineArtist, _>(|l| l.subslice(LayoutContext::new(&state)))
    }

    #[test]
    fn a_cached_line_follows_its_view_and_draw_settings() {
        let ax = Figure::new().subplot();
        let x: Vec<_> = (0..2000).map(f64::from).collect();
        let line = ax.plot(&x, &x).unwrap();
        ax.set_xlim(0., 1999.).unwrap();
        assert_eq!(range(&line), Some(0..2000));
        ax.set_xlim(30., 20.).unwrap();
        assert_eq!(range(&line), Some(19..32));
        line.set_markevery(Some(MarkEvery::Every { start: 0, step: 2 }));
        assert_eq!(range(&line), None);
        line.set_markevery(None).set_clip_on(false);
        assert_eq!(range(&line), None);
        line.set_clip_on(true).set_transform(ax.trans_axes());
        assert_eq!(range(&line), None);
        line.set_transform(ax.trans_data());
        ax.set_xscale("log").unwrap();
        assert_eq!(range(&line), None);
        ax.set_xscale("linear").unwrap();
        assert_eq!(range(&line), Some(19..32));
    }

    #[test]
    fn replacing_or_reconverting_x_discards_the_search() {
        let ax = Figure::new().subplot();
        let mut x: Vec<_> = (0..2000).map(f64::from).collect();
        let line = ax.plot(&x, &x).unwrap();
        ax.set_xlim(1., 3.).unwrap();
        assert_eq!(range(&line), Some(0..5));
        x.swap(0, 1999);
        line.set_xdata(&x);
        assert_eq!(range(&line), None);
        x.swap(0, 1999);
        x[..10].fill(f64::NAN);
        line.set_xdata(&x);
        assert_eq!(range(&line), Some(0..1));
        assert!(line.path().unwrap().vertices()[0].x.is_nan());
        line.set_ydata([1.]);
        assert_eq!(range(&line), None);
        line.set_ydata(&x);
        assert_eq!(range(&line), Some(0..1));
        line.raw()
            .with_mut::<LineArtist, _>(|l| l.reconvert_units(AxisName::X, vec![vec![2.]]));
        assert_eq!(range(&line), Some(0..2000));
    }

    #[test]
    fn moving_a_gap_without_changing_the_length_rebuilds_the_search() {
        let ax = Figure::new().subplot();
        let mut x: Vec<_> = (0..2000).map(f64::from).collect();
        x[10] = f64::NAN;
        let line = ax.plot(&x, vec![0.0; x.len()]).unwrap();
        ax.set_xlim(1000.0, 1002.0).unwrap();
        assert_eq!(range(&line), Some(999..1004));

        // The first comparison now needs a replacement at a different index.
        x[10] = 10.0;
        x[1000] = f64::NAN;
        line.set_xdata(&x);
        assert_eq!(range(&line), Some(999..1004));

        x[..1500].fill(f64::NAN);
        line.raw()
            .with_mut::<LineArtist, _>(|l| l.set_projected_data(x, vec![0.0; 2000]));
        assert_eq!(range(&line), Some(0..1));

        line.set_xdata((500..2500).map(f64::from));
        assert_eq!(range(&line), Some(499..504));
    }

    #[test]
    fn a_restored_line_rebuilds_its_search() {
        let ax = Figure::new().subplot();
        let mut x: Vec<_> = (0..2000).map(f64::from).collect();
        x[200..300].fill(f64::NAN);
        let line = ax.plot(&x, &x).unwrap();
        ax.set_xlim(210., 230.).unwrap();
        assert_eq!(range(&line), Some(209..232));
        let (bytes, externals) = line.figure().to_archive(&NoProgram).unwrap();
        let fig = Figure::from_archive(&bytes, &externals, &NoProgram).unwrap();
        let back = &fig.axes()[0].lines()[0];
        back.raw()
            .with::<LineArtist, _>(|l| assert!(l.search_x.get().is_none()));
        assert_eq!(range(back), Some(209..232));
    }
}
