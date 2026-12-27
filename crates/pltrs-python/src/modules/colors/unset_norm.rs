//! A norm of matplotlib's with a limit still unset, which the draw of an
//! artist sets. matplotlib's artists share the norm object: the first one
//! drawn scales it to its data, and the others map with those limits. The
//! copies pltrs (Rust) maps with take their limits from the Python norm.

use pltrs::colorbar::leave_untold;
use pltrs::colors::{ArrayForm, Norm, NormError, NormKind, Normalized};

use super::python_norm::PythonNorm;
use crate::binding::prelude::*;

/// A copy of a Python norm that sets the limits missing on that norm when
/// it first maps data, unless another artist's draw did.
#[derive(Clone, Debug)]
pub(crate) struct UnsetNorm {
    python: PythonNorm,
    copy: Box<dyn Norm>,
}

impl UnsetNorm {
    /// `copy`, the copy of the Python norm `object` with its unset limits,
    /// which the norm is held for as [`PythonNorm::of`] says.
    pub(crate) fn of(object: &Bound<'_>, copy: Box<dyn Norm>, weak: bool) -> PyResult<Self> {
        Ok(Self {
            python: PythonNorm::of(object, weak)?,
            copy,
        })
    }

    /// The Python norm; `None` once it is gone with the last Python artist
    /// that had it (an image a program took out of its figure).
    pub(crate) fn object(&self, py: Python<'_>) -> Option<Owned> {
        let object = self.python.object().bind(py);
        let gone = (object.getattr("target")).is_ok_and(|target| target.call(&[], &[]).is_err());
        (!gone).then(|| object.unbind())
    }

    /// The copy of the Python norm.
    pub(crate) fn copy(&self) -> Box<dyn Norm> {
        self.copy.clone()
    }

    /// Gives the copy the limits of the Python norm, those unset scaled to
    /// `data`, an array of `shape` (flat for `None`), first.
    fn settle(&mut self, data: &[Option<f64>], shape: Option<&[usize]>) {
        if self.copy.scaled() {
            return;
        }
        self.python.read_limits();
        if !self.python.scaled() {
            match shape {
                Some(shape) => self.python.autoscale_none_shaped(data, shape),
                None => self.python.autoscale_none(data),
            }
        }
        self.copy.set_vmin(self.python.vmin());
        self.copy.set_vmax(self.python.vmax());
    }
}

impl Norm for UnsetNorm {
    /// Until the limits are set, the artists map their data as they do
    /// through a norm of the program's: where matplotlib's draw does.
    fn calls_program(&self) -> bool {
        !self.copy.scaled()
    }

    fn limits(&self) -> (Option<f64>, Option<f64>) {
        let copy = self.detached();
        (copy.vmin(), copy.vmax())
    }

    fn detached(&self) -> Box<dyn Norm> {
        let mut copy = self.copy.clone();
        if !copy.scaled() {
            let mut python = self.python.clone();
            python.read_limits();
            copy.set_vmin(python.vmin());
            copy.set_vmax(python.vmax());
        }
        copy
    }

    fn vmin(&self) -> Option<f64> {
        self.copy.vmin()
    }

    fn vmax(&self) -> Option<f64> {
        self.copy.vmax()
    }

    fn set_vmin(&mut self, vmin: Option<f64>) {
        self.copy.set_vmin(vmin);
    }

    fn set_vmax(&mut self, vmax: Option<f64>) {
        self.copy.set_vmax(vmax);
    }

    fn clip(&self) -> bool {
        self.copy.clip()
    }

    fn set_clip(&mut self, clip: bool) {
        self.copy.set_clip(clip);
    }

    fn autoscale_none(&mut self, data: &[Option<f64>]) {
        self.settle(data, None);
    }

    fn autoscale_none_shaped(&mut self, data: &[Option<f64>], shape: &[usize]) {
        self.settle(data, Some(shape));
    }

    fn kind(&self) -> NormKind<'_> {
        self.copy.kind()
    }

    fn normalize_masked(
        &mut self,
        data: &[Option<f64>],
        clip: Option<bool>,
    ) -> Result<Vec<Normalized>, NormError> {
        self.settle(data, None);
        self.copy.normalize_masked(data, clip)
    }

    fn normalize_shaped(
        &mut self,
        data: &[Option<f64>],
        clip: Option<bool>,
        form: ArrayForm<'_>,
    ) -> Result<Vec<Normalized>, NormError> {
        self.settle(data, Some(form.shape));
        self.copy.normalize_shaped(data, clip, form)
    }

    fn inverse(&self, values: &[f64]) -> Result<Vec<Option<f64>>, NormError> {
        self.copy.inverse(values)
    }
}

/// The norm of an artist, as its colorizer hands it over: an
/// [`UnsetNorm`] while a limit is unset. (A `NoNorm` maps without limits,
/// and a norm of the program's scales itself.)
pub(crate) struct ArtistNorm {
    norm: Box<dyn Norm>,
    unset: bool,
}

impl ArtistNorm {
    /// The norm `object`, held as [`PythonNorm::of`] says.
    pub(crate) fn of(object: &Bound<'_>, weak: bool) -> PyResult<Self> {
        let norm: Box<dyn Norm> = object.extract()?;
        if norm.calls_program() {
            let norm = Box::new(PythonNorm::of(object, weak)?);
            return Ok(Self { norm, unset: false });
        }
        let unset = !norm.scaled() && !norm.is_identity();
        let norm = if unset {
            Box::new(UnsetNorm::of(object, norm, weak)?)
        } else {
            norm
        };
        Ok(Self { norm, unset })
    }

    /// Has `hand` give the norm to its artist. The artist's colorbars
    /// follow, except for a limit still unset: the Python colorbar sets it
    /// when it hears of the same change, and they follow then.
    pub(crate) fn hand(self, hand: impl FnOnce(Box<dyn Norm>)) {
        let told = self.unset.then(|| leave_untold(true));
        hand(self.norm);
        if let Some(untold) = told {
            leave_untold(untold);
        }
    }

    /// The norm.
    pub(crate) fn into_norm(self) -> Box<dyn Norm> {
        self.norm
    }
}

impl FromPy<'_> for ArtistNorm {
    fn from_py(object: &Bound<'_>) -> PyResult<Self> {
        Self::of(object, true)
    }
}
