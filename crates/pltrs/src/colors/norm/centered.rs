//! Norms with a fixed centre (`TwoSlopeNorm`, `CenteredNorm`).

use pltrs_core::numeric::py_max;

use super::{Limits, Norm, NormError, data_range, linear, linear_inverse, map_unmasked};
use crate::colors::Normalized;
use crate::numeric::interp;

/// Maps `vmin → 0`, `vcenter → 0.5` and `vmax → 1` with a different slope
/// on each side (matplotlib's `TwoSlopeNorm`); values beyond the limits
/// extrapolate to `∓∞`.
///
/// ```
/// use pltrs::colors::{Norm, Normalized::Fraction, TwoSlopeNorm};
/// let mut norm = TwoSlopeNorm::new(0.0, Some(-4000.0), Some(10000.0))?;
/// assert_eq!(norm.normalize(&[-2000.0, 5000.0])?, [Fraction(0.25), Fraction(0.75)]);
/// # Ok::<(), pltrs::colors::NormError>(())
/// ```
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct TwoSlopeNorm {
    vcenter: f64,
    vmin: Option<f64>,
    vmax: Option<f64>,
    /// The `clip` attribute, which normalising ignores.
    clip: bool,
}

pltrs_core::archive_struct!(TwoSlopeNorm {
    vcenter,
    vmin,
    vmax,
    clip
});

impl TwoSlopeNorm {
    /// A norm centred on `vcenter`; unset limits autoscale. Given limits
    /// must lie strictly on either side of the centre.
    pub fn new(vcenter: f64, vmin: Option<f64>, vmax: Option<f64>) -> Result<Self, NormError> {
        if vmax.is_some_and(|hi| vcenter >= hi) || vmin.is_some_and(|lo| vcenter <= lo) {
            return Err(NormError::CenterOrder);
        }
        Ok(Self {
            vcenter,
            vmin,
            vmax,
            clip: false,
        })
    }

    /// The data value mapped to 0.5.
    pub fn vcenter(&self) -> f64 {
        self.vcenter
    }
}

impl Norm for TwoSlopeNorm {
    fn vmin(&self) -> Option<f64> {
        self.vmin
    }

    fn vmax(&self) -> Option<f64> {
        self.vmax
    }

    fn set_vmin(&mut self, vmin: Option<f64>) {
        self.vmin = vmin;
    }

    fn set_vmax(&mut self, vmax: Option<f64>) {
        self.vmax = vmax;
    }

    /// The `clip` flag; two-slope norms never clip when normalising.
    fn clip(&self) -> bool {
        self.clip
    }

    fn set_clip(&mut self, clip: bool) {
        self.clip = clip;
    }

    /// Fills unset limits from `data`, then moves a limit on the wrong side
    /// of the centre to mirror the other one.
    fn autoscale_none(&mut self, data: &[Option<f64>]) {
        let mut limits = Limits::new(self.vmin, self.vmax);
        limits.autoscale_none(data);
        let center = self.vcenter;
        if let (Some(lo), Some(hi)) = (limits.vmin, limits.vmax) {
            let lo = if lo >= center {
                center - (hi - center)
            } else {
                lo
            };
            let hi = if hi <= center {
                center + (center - lo)
            } else {
                hi
            };
            (self.vmin, self.vmax) = (Some(lo), Some(hi));
        } else {
            (self.vmin, self.vmax) = (limits.vmin, limits.vmax);
        }
    }

    fn normalize_masked(
        &mut self,
        data: &[Option<f64>],
        _clip: Option<bool>,
    ) -> Result<Vec<Normalized>, NormError> {
        self.autoscale_none(data);
        let (lo, hi) = self.vmin.zip(self.vmax).ok_or(NormError::Unscaled)?;
        if !(lo <= self.vcenter && self.vcenter <= hi) {
            return Err(NormError::CenterOrder);
        }
        let xp = [lo, self.vcenter, hi];
        Ok(map_unmasked(data, |v| {
            Normalized::Fraction(interp_unbounded(v, xp, [0.0, 0.5, 1.0]))
        }))
    }

    fn inverse(&self, values: &[f64]) -> Result<Vec<Option<f64>>, NormError> {
        let (lo, hi) = self.vmin.zip(self.vmax).ok_or(NormError::Unscaled)?;
        let fp = [lo, self.vcenter, hi];
        Ok(values
            .iter()
            .map(|&v| Some(interp_unbounded(v, [0.0, 0.5, 1.0], fp)))
            .collect())
    }
}

/// `np.interp(x, xp, fp, left=-inf, right=inf)` for three points.
fn interp_unbounded(x: f64, xp: [f64; 3], fp: [f64; 3]) -> f64 {
    interp(x, &xp, &fp, Some((f64::NEG_INFINITY, f64::INFINITY)))
}

/// Maps `[vcenter - halfrange, vcenter + halfrange]` linearly onto
/// `[0, 1]` (matplotlib's `CenteredNorm`); an unset half-range autoscales
/// to the largest distance of the data from the centre.
///
/// ```
/// use pltrs::colors::{CenteredNorm, Norm, Normalized::Fraction};
/// let mut norm = CenteredNorm::new(0.0, Some(4.0));
/// assert_eq!(norm.normalize(&[-2.0, 4.0])?, [Fraction(0.25), Fraction(1.0)]);
/// # Ok::<(), pltrs::colors::NormError>(())
/// ```
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct CenteredNorm {
    vcenter: f64,
    limits: Limits,
}

pltrs_core::archive_struct!(CenteredNorm { vcenter, limits });

impl CenteredNorm {
    /// A norm centred on `vcenter`; `halfrange` (its absolute value) sets
    /// the limits, `None` autoscales.
    pub fn new(vcenter: f64, halfrange: Option<f64>) -> Self {
        let mut norm = Self {
            vcenter,
            limits: Limits::default(),
        };
        norm.set_halfrange(halfrange);
        norm
    }

    /// The same norm, clipping out-of-range values when `clip` is set.
    #[must_use]
    pub fn with_clip(mut self, clip: bool) -> Self {
        self.limits.clip = clip;
        self
    }

    /// The data value mapped to 0.5.
    pub fn vcenter(&self) -> f64 {
        self.vcenter
    }

    /// Half the distance between the limits, once known.
    pub fn halfrange(&self) -> Option<f64> {
        let (lo, hi) = self.limits.both().ok()?;
        Some((hi - lo) / 2.0)
    }

    /// Moves the centre to `vcenter`, keeping the half-range (matplotlib's
    /// `vcenter` setter): known limits shift with the centre.
    ///
    /// ```
    /// use pltrs::colors::{CenteredNorm, Norm};
    /// let mut norm = CenteredNorm::new(0.0, Some(1.0));
    /// norm.set_vcenter(1.0);
    /// assert_eq!((norm.vmin(), norm.vmax()), (Some(0.0), Some(2.0)));
    /// ```
    pub fn set_vcenter(&mut self, vcenter: f64) -> &mut Self {
        if vcenter != self.vcenter {
            let halfrange = self.halfrange();
            self.vcenter = vcenter;
            self.set_halfrange(halfrange);
        }
        self
    }

    /// Sets the limits to `vcenter ∓ |halfrange|`, or clears them.
    pub fn set_halfrange(&mut self, halfrange: Option<f64>) -> &mut Self {
        match halfrange {
            None => {
                self.set_vmin(None);
                self.set_vmax(None);
            }
            Some(h) => {
                self.set_vmin(Some(self.vcenter - h.abs()));
                self.set_vmax(Some(self.vcenter + h.abs()));
            }
        }
        self
    }
}

/// matplotlib's `!=` between optional limits (NaN differs from itself).
fn differs(a: Option<f64>, b: Option<f64>) -> bool {
    match (a, b) {
        (Some(a), Some(b)) => a != b,
        (a, b) => a.is_some() != b.is_some(),
    }
}

impl Norm for CenteredNorm {
    fn vmin(&self) -> Option<f64> {
        self.limits.vmin
    }

    fn vmax(&self) -> Option<f64> {
        self.limits.vmax
    }

    /// Sets the lower limit and mirrors the upper one about the centre.
    fn set_vmin(&mut self, vmin: Option<f64>) {
        if differs(vmin, self.limits.vmin) {
            self.limits.vmin = vmin;
            self.limits.vmax = vmin.map(|lo| 2.0 * self.vcenter - lo);
        }
    }

    /// Sets the upper limit and mirrors the lower one about the centre.
    fn set_vmax(&mut self, vmax: Option<f64>) {
        if differs(vmax, self.limits.vmax) {
            self.limits.vmax = vmax;
            self.limits.vmin = vmax.map(|hi| 2.0 * self.vcenter - hi);
        }
    }

    fn clip(&self) -> bool {
        self.limits.clip
    }

    fn set_clip(&mut self, clip: bool) {
        self.limits.clip = clip;
    }

    /// Sets the half-range to the data's largest distance from the centre.
    fn autoscale(&mut self, data: &[Option<f64>]) {
        if let Some((min, max)) = data_range(data.iter().flatten()) {
            let halfrange = py_max(self.vcenter - min, max - self.vcenter);
            self.set_halfrange(Some(halfrange));
        } else if !data.is_empty() {
            // Both masked limits become zero. The last setter mirrors
            // that upper limit about the centre.
            self.set_vmax(Some(0.0));
        }
    }

    fn autoscale_none(&mut self, data: &[Option<f64>]) {
        if self.halfrange().is_none() && !data.is_empty() {
            self.autoscale(data);
        }
    }

    fn normalize_masked(
        &mut self,
        data: &[Option<f64>],
        clip: Option<bool>,
    ) -> Result<Vec<Normalized>, NormError> {
        if !self.scaled() {
            self.autoscale_none(data);
        }
        let limits = self.limits;
        linear(data, limits.vmin, limits.vmax, clip.unwrap_or(limits.clip))
    }

    fn inverse(&self, values: &[f64]) -> Result<Vec<Option<f64>>, NormError> {
        linear_inverse(values, &self.limits)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::colors::Normalized::Fraction;

    #[test]
    fn two_slope_validation_and_autoscale() {
        assert_eq!(
            TwoSlopeNorm::new(1.0, Some(0.0), Some(1.0)),
            Err(NormError::CenterOrder)
        );
        let mut norm = TwoSlopeNorm::new(0.0, None, None).unwrap();
        norm.autoscale_none(&[Some(2.0), Some(5.0)]);
        assert_eq!((norm.vmin(), norm.vmax()), (Some(-5.0), Some(5.0)));
        let mut norm = TwoSlopeNorm::new(0.0, Some(-1.0), Some(1.0)).unwrap();
        let out = norm.normalize(&[-2.0, 2.0, 1.0]).unwrap();
        assert_eq!(
            out,
            [
                Fraction(f64::NEG_INFINITY),
                Fraction(f64::INFINITY),
                Fraction(1.0)
            ]
        );
        assert_eq!(
            norm.inverse(&[0.75, 1.5]),
            Ok(vec![Some(0.5), Some(f64::INFINITY)])
        );
        assert_eq!(
            TwoSlopeNorm::new(0.0, None, None).unwrap().inverse(&[0.5]),
            Err(NormError::Unscaled)
        );
    }

    #[test]
    fn fully_masked_limits_reflect_the_centre() {
        let mut centered = CenteredNorm::new(3.0, None);
        centered.autoscale_none(&[None, None]);
        assert_eq!((centered.vmin(), centered.vmax()), (Some(6.0), Some(0.0)));
        let mut two_slope = TwoSlopeNorm::new(3.0, None, None).unwrap();
        two_slope.autoscale_none(&[None, None]);
        assert_eq!((two_slope.vmin(), two_slope.vmax()), (Some(0.0), Some(6.0)));
    }

    #[test]
    fn centered_limits_mirror() {
        let mut norm = CenteredNorm::new(1.0, Some(-2.0));
        assert_eq!((norm.vmin(), norm.vmax()), (Some(-1.0), Some(3.0)));
        norm.autoscale(&[Some(-2.0), Some(6.0)]);
        assert_eq!((norm.vmin(), norm.vmax()), (Some(-4.0), Some(6.0)));
        let mut auto = CenteredNorm::new(0.0, None);
        assert_eq!(
            auto.normalize(&[-2.0, 4.0]),
            Ok(vec![Fraction(0.25), Fraction(1.0)])
        );
        assert_eq!(auto.halfrange(), Some(4.0));
        assert_eq!(
            CenteredNorm::new(0.0, None).inverse(&[0.5]),
            Err(NormError::Unscaled)
        );
    }

    #[test]
    fn interpolation_edges() {
        let xp = [0.0, 1.0, 2.0];
        let fp = [0.0, 0.5, 1.0];
        assert_eq!(interp_unbounded(0.5, xp, fp), 0.25);
        assert_eq!(interp_unbounded(2.0, xp, fp), 1.0);
        assert_eq!(interp_unbounded(1.0, xp, fp), 0.5);
        assert!(interp_unbounded(f64::NAN, xp, fp).is_nan());
        assert_eq!(interp_unbounded(-1.0, xp, fp), f64::NEG_INFINITY);
    }
}
