//! `_native.scale`: the maps of the non-linear scales (matplotlib's
//! `scale`), computed by `pltrs::scale`.
//!
//! A map is named by its kind and parameters; values cross as an array of
//! any shape, mapped element by element, forwards or back. Setting the
//! scale of an axis is in [`axis_scale`].

mod axis_scale;

pub(super) use axis_scale::options as scale_options;
pub(super) use axis_scale::{PyScale, python_scale};

use pltrs::scale::{
    AsinhTransform, LogTransform, LogitTransform, NonPositive, ScaleError, SymmetricalLogTransform,
};
use pltrs::transforms::AxisMap;

use crate::binding::prelude::*;

impl From<ScaleError> for PyErr {
    /// matplotlib's `ValueError` for invalid scale parameters.
    fn from(err: ScaleError) -> Self {
        PyErr::value_error(err.to_string())
    }
}

/// matplotlib's `nonpositive`: `"clip"` or `"mask"`.
pub(super) fn nonpositive(name: &str) -> PyResult<NonPositive> {
    match name {
        "clip" => Ok(NonPositive::Clip),
        "mask" => Ok(NonPositive::Mask),
        _ => Err(PyErr::value_error(format!(
            "{name:?} is not a valid value for nonpositive; supported values are 'clip', 'mask'"
        ))),
    }
}

/// The map of `kind` with `params`: `"log"` `(base, nonpositive)`,
/// `"symlog"` `(base, linthresh, linscale)`, `"logit"` `(nonpositive,)`.
fn map(kind: &str, params: &Bound<'_>) -> PyResult<Box<dyn AxisMap>> {
    Ok(match kind {
        "log" => {
            let (base, clip): (f64, String) = params.extract()?;
            Box::new(LogTransform::new(base, nonpositive(&clip)?)?)
        }
        "symlog" => {
            let (base, linthresh, linscale): (f64, f64, f64) = params.extract()?;
            Box::new(SymmetricalLogTransform::new(base, linthresh, linscale)?)
        }
        "logit" => {
            let (clip,): (String,) = params.extract()?;
            Box::new(LogitTransform::new(nonpositive(&clip)?))
        }
        _ => return Err(PyErr::value_error(format!("no scale map named {kind:?}"))),
    })
}

/// `values` mapped by the map `kind` of `params`, or by its inverse.
fn transform(kind: String, params: Owned, values: NdArray, inverse: bool) -> PyResult<NdArray> {
    let map = Python::with_gil(|py| map(&kind, &params.bind(py)))?;
    let mapped = values
        .data
        .iter()
        .map(|&v| {
            if inverse {
                map.inverse(v)
            } else {
                map.forward(v)
            }
        })
        .collect();
    NdArray::with_shape(mapped, values.shape)
}

/// Map a float64 array with numpy's rounding and floating-point errors.
/// Division makes the output array. Even at unit width it can raise on a
/// signaling NaN. Only the final multiplication can be skipped.
fn asinh(values: Owned, linear_width: Owned, inverse: bool, numpy: Owned) -> PyResult<Owned> {
    Python::with_gil(|py| {
        let numpy = numpy.bind(py);
        let width = linear_width.bind(py);
        let transform = AsinhTransform::new(width.extract()?)?;
        let out = numpy.call_method("divide", &[values.bind(py), width.clone()])?;
        let function = if inverse { "sinh" } else { "arcsinh" };
        numpy.call_method(function, &[out.clone(), out.clone()])?;
        #[expect(clippy::float_cmp, reason = "only 1.0 is the identity")]
        if transform.linear_width() == 1.0 {
            return Ok(out.unbind());
        }
        numpy
            .call_method("multiply", &[width, out.clone(), out])
            .map(Bound::unbind)
    })
}

/// Registers the module's functions.
pub(super) fn register(module: &Module<'_>) -> PyResult<()> {
    module.add("transform", transform)?;
    module.add("asinh", asinh)?;
    axis_scale::register(module)
}
