//! Numbers in bulk: [`NdArray`], read from any buffer exporter (numpy
//! arrays of any numeric dtype, byte order and strides, `array.array`,
//! `memoryview`) or from nested sequences, and returned as numpy arrays.
//!
//! No numpy C API is involved. Reading goes through the buffer protocol;
//! writing fills a new array of `numpy.empty` through its buffer, so the
//! array Python gets owns its data and is writable.

use std::borrow::Cow;
use std::sync::OnceLock;

use super::containers::tuple;
use super::convert::{FromPy, IntoPy, items};
use super::error::{PyErr, PyResult};
use super::gil::Python;
use super::object::{Bound, Owned};
use crate::ffi;

/// One number read from a buffer, before it becomes an [`Element`].
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) enum Scalar {
    /// A floating-point number.
    Float(f64),
    /// A signed integer.
    Int(i64),
    /// An unsigned integer.
    UInt(u64),
    /// A boolean.
    Bool(bool),
}

/// A type numbers in bulk convert to and from.
pub(crate) trait Element: Copy + 'static {
    /// numpy's dtype for arrays of it (`"<f8"`).
    const DTYPE: &'static str;
    /// A number read from a buffer as this type, if it fits.
    fn from_scalar(value: Scalar) -> Option<Self>;
    /// A number given as a Python object (in a nested sequence).
    fn from_object(object: &Bound<'_>) -> PyResult<Self>;
    /// Writes the value's little-endian bytes (numpy's layout here) into
    /// `out`, which holds exactly as many.
    fn write_le(self, out: &mut [u8]);
    /// The value of its own little-endian bytes (`DTYPE`'s layout), as
    /// many as it takes.
    fn read_le(bytes: &[u8]) -> Self;
    /// Where numpy's dtype object for [`Self::DTYPE`] is kept once made.
    fn dtype_cell() -> &'static OnceLock<Owned>;
}

/// Implements [`Element::dtype_cell`] with a cell of its own.
macro_rules! dtype_cell {
    () => {
        fn dtype_cell() -> &'static OnceLock<Owned> {
            static CELL: OnceLock<Owned> = OnceLock::new();
            &CELL
        }
    };
}

impl Element for f64 {
    const DTYPE: &'static str = "<f8";

    fn from_scalar(value: Scalar) -> Option<Self> {
        Some(match value {
            Scalar::Float(x) => x,
            Scalar::Int(x) => x as f64,
            Scalar::UInt(x) => x as f64,
            Scalar::Bool(x) => f64::from(u8::from(x)),
        })
    }

    fn from_object(object: &Bound<'_>) -> PyResult<Self> {
        object.extract()
    }

    fn write_le(self, out: &mut [u8]) {
        out.copy_from_slice(&self.to_le_bytes());
    }

    fn read_le(bytes: &[u8]) -> Self {
        Self::from_le_bytes(bytes.try_into().expect("an item of eight bytes"))
    }

    dtype_cell!();
}

impl Element for f32 {
    const DTYPE: &'static str = "<f4";

    fn from_scalar(value: Scalar) -> Option<Self> {
        f64::from_scalar(value).map(|x| x as Self)
    }

    fn from_object(object: &Bound<'_>) -> PyResult<Self> {
        object.extract()
    }

    fn write_le(self, out: &mut [u8]) {
        out.copy_from_slice(&self.to_le_bytes());
    }

    fn read_le(bytes: &[u8]) -> Self {
        let bits = u32::from_le_bytes(bytes.try_into().expect("an item of four bytes"));
        // The scalar path widens to f64, which quiets signalling NaNs.
        // Keep the sign and payload identical in figure archives.
        if bits & 0x7fff_ffff > f32::INFINITY.to_bits() {
            Self::from_bits(bits | 0x0040_0000)
        } else {
            Self::from_bits(bits)
        }
    }

    dtype_cell!();
}

impl Element for i64 {
    const DTYPE: &'static str = "<i8";

    fn from_scalar(value: Scalar) -> Option<Self> {
        match value {
            Scalar::Float(x) => (x.fract() == 0.0 && x.abs() < 9.2e18).then_some(x as i64),
            Scalar::Int(x) => Some(x),
            Scalar::UInt(x) => i64::try_from(x).ok(),
            Scalar::Bool(x) => Some(i64::from(x)),
        }
    }

    fn from_object(object: &Bound<'_>) -> PyResult<Self> {
        object.extract()
    }

    fn write_le(self, out: &mut [u8]) {
        out.copy_from_slice(&self.to_le_bytes());
    }

    fn read_le(bytes: &[u8]) -> Self {
        Self::from_le_bytes(bytes.try_into().expect("an item of eight bytes"))
    }

    dtype_cell!();
}

impl Element for u8 {
    const DTYPE: &'static str = "|u1";

    fn from_scalar(value: Scalar) -> Option<Self> {
        match value {
            Scalar::Float(x) => (x.fract() == 0.0 && (0.0..256.0).contains(&x)).then_some(x as u8),
            Scalar::Int(x) => u8::try_from(x).ok(),
            Scalar::UInt(x) => u8::try_from(x).ok(),
            Scalar::Bool(x) => Some(u8::from(x)),
        }
    }

    fn from_object(object: &Bound<'_>) -> PyResult<Self> {
        object.extract()
    }

    fn write_le(self, out: &mut [u8]) {
        out[0] = self;
    }

    fn read_le(bytes: &[u8]) -> Self {
        bytes[0]
    }

    dtype_cell!();
}

impl Element for bool {
    const DTYPE: &'static str = "|b1";

    fn from_scalar(value: Scalar) -> Option<Self> {
        Some(match value {
            Scalar::Float(x) => x != 0.0,
            Scalar::Int(x) => x != 0,
            Scalar::UInt(x) => x != 0,
            Scalar::Bool(x) => x,
        })
    }

    fn from_object(object: &Bound<'_>) -> PyResult<Self> {
        object.extract()
    }

    fn write_le(self, out: &mut [u8]) {
        out[0] = u8::from(self);
    }

    fn read_le(bytes: &[u8]) -> Self {
        bytes[0] != 0
    }

    dtype_cell!();
}

/// An n-dimensional array of numbers in row-major order.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct NdArray<T: Element = f64> {
    /// The numbers, the last dimension varying fastest.
    pub(crate) data: Vec<T>,
    /// The extent of each dimension (none for a scalar).
    pub(crate) shape: Vec<usize>,
}

impl<T: Element> NdArray<T> {
    /// A one-dimensional array.
    pub(crate) fn from_vec(data: Vec<T>) -> Self {
        let shape = vec![data.len()];
        Self { data, shape }
    }

    /// An array of `shape`, which must hold exactly `data.len()` numbers.
    pub(crate) fn with_shape(data: Vec<T>, shape: Vec<usize>) -> PyResult<Self> {
        if shape.iter().product::<usize>() == data.len() {
            Ok(Self { data, shape })
        } else {
            Err(PyErr::value_error(format!(
                "cannot reshape {} values into shape {shape:?}",
                data.len()
            )))
        }
    }

    /// The numbers of a scalar or one-dimensional array, refusing more
    /// dimensions.
    pub(crate) fn into_vec(self) -> PyResult<Vec<T>> {
        if self.shape.len() <= 1 {
            Ok(self.data)
        } else {
            Err(PyErr::value_error(format!(
                "expected a 1-D array, got {} dimensions",
                self.shape.len()
            )))
        }
    }
}

impl<'py, T: Element> FromPy<'py> for NdArray<T> {
    /// A buffer's numbers, or a scalar's, or those of nested sequences of
    /// equal lengths.
    fn from_py(object: &Bound<'py>) -> PyResult<Self> {
        match read_buffer(object)? {
            Some(array) => Ok(array),
            None => read_nested(object),
        }
    }
}

impl<T: Element> IntoPy for NdArray<T> {
    /// A numpy array of the numbers: `numpy.empty` of their shape, written
    /// once through its buffer.
    fn into_py(self, py: Python<'_>) -> PyResult<Bound<'_>> {
        let item = std::mem::size_of::<T>();
        let length = self
            .data
            .len()
            .checked_mul(item)
            .ok_or_else(|| PyErr::value_error("array too large"))?;
        // numpy takes the extent of one dimension as the shape.
        let shape = if let [extent] = self.shape[..] {
            extent.into_py(py)?
        } else {
            let extents = self
                .shape
                .iter()
                .map(|&extent| extent.into_py(py))
                .collect::<PyResult<Vec<_>>>()?;
            tuple(py, extents)?
        };
        let array = numpy_empty(py)?.call(&[shape, numpy_dtype::<T>(py)?], &[])?;
        let mut view = WritableView::of(&array)?;
        let bytes = view.bytes();
        if bytes.len() != length {
            return Err(PyErr::value_error(
                "numpy.empty made an array of another size",
            ));
        }
        for (out, value) in bytes.chunks_exact_mut(item).zip(self.data) {
            value.write_le(out);
        }
        drop(view);
        Ok(array)
    }
}

/// The writable memory of a C-contiguous buffer, released when dropped.
struct WritableView {
    view: View,
}

impl WritableView {
    /// The memory of `object`, which must export one writable row-major
    /// block.
    fn of(object: &Bound<'_>) -> PyResult<Self> {
        // SAFETY: an all-zero `Py_buffer` is a valid "empty" value for the
        // exporter to fill (plain integers and null pointers).
        let empty = unsafe { std::mem::zeroed() };
        let mut view = View { view: empty };
        // SAFETY: a live object and a view for it to fill; on failure the
        // view stays untouched and an exception is set.
        let status = unsafe {
            ffi::PyObject_GetBuffer(
                object.as_ptr(),
                &raw mut view.view,
                ffi::PyBUF_WRITABLE | ffi::PyBUF_C_CONTIGUOUS,
            )
        };
        if status != 0 {
            std::mem::forget(view);
            return Err(PyErr::fetch(object.py()));
        }
        Ok(Self { view })
    }

    /// The bytes of the block.
    fn bytes(&mut self) -> &mut [u8] {
        let raw = &self.view.view;
        let len = usize::try_from(raw.len).unwrap_or_default();
        if len == 0 {
            return &mut [];
        }
        // SAFETY: a filled writable, C-contiguous view holds `len` bytes
        // from `buf`, valid until it is released (when `self` drops), and
        // nothing else writes them meanwhile (the GIL is held).
        unsafe { std::slice::from_raw_parts_mut(raw.buf.cast::<u8>(), len) }
    }
}

/// Replaces each run of `length` numbers of `array`, a writable row-major
/// array of doubles, by as many that `replace` makes of them.
pub(crate) fn replace_runs(
    array: &Bound<'_>,
    length: usize,
    replace: impl Fn(&[f64]) -> Vec<f64>,
) -> PyResult<()> {
    let mut view = WritableView::of(array)?;
    let mut run = Vec::with_capacity(length);
    let item = std::mem::size_of::<f64>();
    for bytes in view.bytes().chunks_exact_mut(length.max(1) * item) {
        run.clear();
        run.extend(bytes.chunks_exact(item).map(f64::read_le));
        for (out, value) in bytes.chunks_exact_mut(item).zip(replace(&run)) {
            value.write_le(out);
        }
    }
    Ok(())
}

/// The numbers of an argument as `numpy.asarray(argument, dtype=float)`
/// makes them: a numpy array of numbers, or a tuple or list of Python
/// floats and ints, is read as it is; anything else (nested sequences,
/// objects with `__array__`, strings of digits) is converted by numpy
/// first.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct FloatArray(pub(crate) NdArray);

impl FromPy<'_> for FloatArray {
    fn from_py(object: &Bound<'_>) -> PyResult<Self> {
        if let Some(flat) = read_flat_floats(object) {
            return Ok(Self(flat));
        }
        let py = object.py();
        // A numpy array is read as it is (numpy converts other buffers,
        // `bytes` say, in its own way).
        let ndarray = numpy_ndarray(py)?;
        if object.is_type(ndarray.as_ptr().cast())
            && let Ok(Some(array)) = read_buffer(object)
        {
            return Ok(Self(array));
        }
        // SAFETY: `PyFloat_Type` is `float`, live for the interpreter's
        // lifetime; only its address is taken.
        let float = unsafe { Bound::from_borrowed_ptr(py, (&raw mut ffi::PyFloat_Type).cast()) };
        let converted = numpy(py)?
            .getattr("asarray")?
            .call(&[object.clone(), float], &[])?;
        read_buffer(&converted)?
            .map(Self)
            .ok_or_else(|| PyErr::type_error("numpy.asarray made no array"))
    }
}

/// The numbers of a `tuple` or `list` (of exactly those types) holding
/// only `float`s and `int`s (of exactly those types), which numpy reads as
/// Python converts them; `None` for anything else, or for an `int` beyond
/// the range of floats (whose error numpy reports in its words).
fn read_flat_floats(object: &Bound<'_>) -> Option<NdArray> {
    let sequence = object.as_ptr();
    // SAFETY: a live object, the GIL held (`object`); a tuple's or list's
    // items are borrowed from it, live while it is, and no Python code
    // runs between reading them (converting an exact `float` or `int`
    // calls none), so the list cannot change meanwhile.
    unsafe {
        let class = (*sequence).ob_type;
        let tuple = class == (&raw mut ffi::PyTuple_Type);
        if !tuple && class != (&raw mut ffi::PyList_Type) {
            return None;
        }
        let len = if tuple {
            ffi::PyTuple_Size(sequence)
        } else {
            ffi::PyList_Size(sequence)
        };
        let mut data = Vec::with_capacity(usize::try_from(len).ok()?);
        for index in 0..len {
            let item = if tuple {
                ffi::PyTuple_GetItem(sequence, index)
            } else {
                ffi::PyList_GetItem(sequence, index)
            };
            let class = (*item).ob_type;
            let value = if class == (&raw mut ffi::PyFloat_Type) {
                ffi::PyFloat_AsDouble(item)
            } else if class == (&raw mut ffi::PyLong_Type) {
                let value = ffi::PyLong_AsDouble(item);
                if PyErr::take(object.py()).is_some() {
                    return None;
                }
                value
            } else {
                return None;
            };
            data.push(value);
        }
        Some(NdArray::from_vec(data))
    }
}

/// `numpy.dtype(T::DTYPE)`, made once: numpy parses a dtype's name each
/// time it is given one.
fn numpy_dtype<T: Element>(py: Python<'_>) -> PyResult<Bound<'_>> {
    let cell = T::dtype_cell();
    if let Some(dtype) = cell.get() {
        return Ok(dtype.bind(py));
    }
    let dtype = numpy(py)?
        .getattr("dtype")?
        .call(&[T::DTYPE.into_py(py)?], &[])?;
    Ok(cell.get_or_init(|| dtype.unbind()).bind(py))
}

/// The `numpy` module.
fn numpy(py: Python<'_>) -> PyResult<Bound<'_>> {
    // SAFETY: the GIL is held; a NUL-terminated name; a new reference.
    unsafe { Bound::from_owned_ptr(py, ffi::PyImport_ImportModule(c"numpy".as_ptr())) }
}

/// `numpy.ndarray`, imported once.
fn numpy_ndarray(py: Python<'_>) -> PyResult<Bound<'_>> {
    static NDARRAY: OnceLock<Owned> = OnceLock::new();
    if let Some(class) = NDARRAY.get() {
        return Ok(class.bind(py));
    }
    let class = numpy(py)?.getattr("ndarray")?;
    Ok(NDARRAY.get_or_init(|| class.unbind()).bind(py))
}

impl Bound<'_> {
    /// Whether the object is a numpy array of exactly type `ndarray`.
    pub(crate) fn is_plain_ndarray(&self) -> bool {
        numpy_ndarray(self.py()).is_ok_and(|class| self.type_ptr() == class.as_ptr().cast())
    }
}

/// A number Python receives as a `numpy.float64` scalar: what matplotlib
/// hands the program's code where it read the number off an array (a
/// tick location, a limit of its boxes).
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct NumpyFloat(pub(crate) f64);

impl IntoPy for NumpyFloat {
    fn into_py(self, py: Python<'_>) -> PyResult<Bound<'_>> {
        static FLOAT64: OnceLock<Owned> = OnceLock::new();
        let class = if let Some(class) = FLOAT64.get() {
            class.bind(py)
        } else {
            let class = numpy(py)?.getattr("float64")?;
            FLOAT64.get_or_init(|| class.unbind()).bind(py)
        };
        class.call(&[self.0.into_py(py)?], &[])
    }
}

/// `numpy.empty`, imported once.
fn numpy_empty(py: Python<'_>) -> PyResult<Bound<'_>> {
    static EMPTY: OnceLock<Owned> = OnceLock::new();
    if let Some(function) = EMPTY.get() {
        return Ok(function.bind(py));
    }
    let function = numpy(py)?.getattr("empty")?;
    Ok(EMPTY.get_or_init(|| function.unbind()).bind(py))
}

/// How the items of a buffer are stored.
#[derive(Clone, Copy, Debug)]
struct Layout {
    kind: Kind,
    size: usize,
    big_endian: bool,
}

/// The kind of number of a buffer's items.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Kind {
    Signed,
    Unsigned,
    Float,
    Bool,
}

impl Layout {
    /// The layout a `struct`-module format and item size describe, if it
    /// is a single number this module reads.
    fn parse(format: &str, size: usize) -> Option<Self> {
        let (big_endian, code) = match format.as_bytes() {
            [order @ (b'@' | b'=' | b'<' | b'>' | b'!'), code] => {
                (matches!(order, b'>' | b'!'), *code)
            }
            [code] => (false, *code),
            _ => return None,
        };
        let kind = match code {
            b'b' | b'h' | b'i' | b'l' | b'q' | b'n' => Kind::Signed,
            b'B' | b'H' | b'I' | b'L' | b'Q' | b'N' => Kind::Unsigned,
            // `g`, long double, is a double on Windows and on Apple's
            // ARM processors (wider elsewhere, where no size fits).
            b'e' | b'f' | b'd' | b'g' => Kind::Float,
            b'?' => Kind::Bool,
            _ => return None,
        };
        let sizes: &[usize] = match kind {
            Kind::Signed | Kind::Unsigned => &[1, 2, 4, 8],
            Kind::Float => &[2, 4, 8],
            Kind::Bool => &[1],
        };
        sizes.contains(&size).then_some(Self {
            kind,
            size,
            big_endian,
        })
    }

    /// numpy's dtype of the items, for those an [`Element`] is.
    fn dtype(self) -> Option<&'static str> {
        match (self.kind, self.size, self.big_endian) {
            (Kind::Float, 8, false) => Some(f64::DTYPE),
            (Kind::Float, 4, false) => Some(f32::DTYPE),
            (Kind::Signed, 8, false) => Some(i64::DTYPE),
            (Kind::Unsigned, 1, _) => Some(u8::DTYPE),
            (Kind::Bool, 1, _) => Some(bool::DTYPE),
            _ => None,
        }
    }

    /// Decodes one item from its bytes, `size` of them.
    fn decode<const N: usize>(self, raw: &[u8; N]) -> Scalar {
        let mut bytes = [0_u8; 8];
        bytes[..N].copy_from_slice(raw);
        if self.big_endian {
            bytes[..N].reverse();
        }
        let bits = u64::from_le_bytes(bytes);
        let shift = 64 - 8 * N as u32;
        match (self.kind, N) {
            (Kind::Bool, _) => Scalar::Bool(bits != 0),
            (Kind::Unsigned, _) => Scalar::UInt(bits),
            (Kind::Signed, _) => Scalar::Int(((bits << shift) as i64) >> shift),
            (Kind::Float, 2) => Scalar::Float(half_to_f64(bits as u16)),
            (Kind::Float, 4) => Scalar::Float(f64::from(f32::from_bits(bits as u32))),
            (Kind::Float, _) => Scalar::Float(f64::from_bits(bits)),
        }
    }
}

/// An IEEE 754 half-precision number as an `f64`.
fn half_to_f64(bits: u16) -> f64 {
    let sign = u64::from(bits & 0x8000) << 48;
    let magnitude = bits & 0x7fff;
    let value = match magnitude {
        // Zero and the subnormal numbers count in steps of 2^-24.
        0..0x0400 => (f64::from(magnitude) * 2f64.powi(-24)).to_bits(),
        0x0400..0x7c00 => (u64::from(magnitude) << 42) + ((1023 - 15) << 52),
        0x7c00 => f64::INFINITY.to_bits(),
        _ => f64::NAN.to_bits(),
    };
    f64::from_bits(sign | value)
}

/// A buffer view, released when dropped. An exporter may point into the
/// view itself (its shape at its length), so a view is filled where it
/// is and stays there.
struct View {
    view: ffi::Py_buffer,
}

impl Drop for View {
    fn drop(&mut self) {
        if !self.view.obj.is_null() {
            // SAFETY: the view was filled by a successful
            // `PyObject_GetBuffer` and is released once, with the GIL held
            // (as when it was taken).
            unsafe { ffi::PyBuffer_Release(&raw mut self.view) };
        }
    }
}

impl View {
    /// A view nothing has filled: nothing to release.
    fn unfilled() -> Self {
        // SAFETY: an all-zero `Py_buffer` is a valid "empty" value for an
        // exporter to fill (plain integers and null pointers).
        let view = unsafe { std::mem::zeroed() };
        Self { view }
    }

    /// Has `object` fill the view with its buffer, its format and its
    /// strides; `false`, the view left unfilled, when it exports none.
    fn fill(&mut self, object: &Bound<'_>) -> bool {
        // SAFETY: a live object and a view for it to fill; on failure an
        // exception is set, and the view holds nothing to release.
        let status = unsafe {
            ffi::PyObject_GetBuffer(object.as_ptr(), &raw mut self.view, ffi::PyBUF_RECORDS_RO)
        };
        if status != 0 {
            drop(PyErr::take(object.py()));
            self.view.obj = std::ptr::null_mut();
        }
        status == 0
    }

    /// The item format, the shape and the strides of the view.
    fn layout(&self) -> (Cow<'_, str>, &[ffi::Py_ssize_t], &[ffi::Py_ssize_t]) {
        let raw = &self.view;
        // SAFETY: a filled view has a NUL-terminated format or none, and
        // `ndim` entries in `shape` and `strides` (requested with
        // `PyBUF_STRIDES`), all valid until the view is released, when
        // `self` is dropped.
        unsafe {
            let format = format_of(raw.format);
            let ndim = usize::try_from(raw.ndim).unwrap_or_default();
            if ndim == 0 {
                (format, &[][..], &[][..])
            } else {
                (
                    format,
                    std::slice::from_raw_parts(raw.shape, ndim),
                    std::slice::from_raw_parts(raw.strides, ndim),
                )
            }
        }
    }
}

/// The extents `shape` of a buffer as sizes.
fn extents(shape: &[ffi::Py_ssize_t]) -> Vec<usize> {
    shape
        .iter()
        .map(|&extent| usize::try_from(extent).unwrap_or_default())
        .collect()
}

/// Calls `read` with the items of `object` where the object keeps them
/// and with its shape, if `object` exports a buffer of `T` in its own
/// layout ([`Element::DTYPE`]), one item after another in row-major order
/// (a C-contiguous numpy array of float64 for `f64`, of bool for `bool`):
/// the bytes of the items, no copy made. `None` for any other object.
pub(crate) fn with_item_bytes<T: Element, R>(
    object: &Bound<'_>,
    read: impl FnOnce(&[u8], &[usize]) -> R,
) -> Option<R> {
    let mut view = View::unfilled();
    if !view.fill(object) {
        return None;
    }
    let (format, shape, strides) = view.layout();
    let size = usize::try_from(view.view.itemsize).unwrap_or_default();
    let layout = Layout::parse(&format, size)?;
    let shape = extents(shape);
    if layout.dtype() != Some(T::DTYPE) || !is_row_major(&shape, strides, size) {
        return None;
    }
    let count = shape.iter().product::<usize>();
    if count == 0 {
        // Nothing to read, from a pointer that may be NULL.
        return Some(read(&[], &shape));
    }
    // SAFETY: a row-major buffer holds its `count` items of `size` bytes
    // one after another from `buf`, valid until the view is released
    // (when this function returns); the GIL is held meanwhile (`object`
    // is bound), so no Python code writes to them.
    let bytes = unsafe { std::slice::from_raw_parts(view.view.buf.cast::<u8>(), count * size) };
    Some(read(bytes, &shape))
}

/// The numbers of `object` through the buffer protocol, or `None` when it
/// exports no buffer.
fn read_buffer<T: Element>(object: &Bound<'_>) -> PyResult<Option<NdArray<T>>> {
    let mut view = View::unfilled();
    if !view.fill(object) {
        return Ok(None);
    }
    let (format, shape, strides) = view.layout();
    let size = usize::try_from(view.view.itemsize).unwrap_or_default();
    let layout = Layout::parse(&format, size).ok_or_else(|| {
        PyErr::type_error(format!(
            "cannot read numbers from a buffer of format {format:?}"
        ))
    })?;
    let shape = extents(shape);
    let data = match size {
        // Nothing to read, from a pointer that may be NULL.
        _ if shape.contains(&0) => Vec::new(),
        1 => read_items::<T, 1>(&view, layout, &shape, strides)?,
        2 => read_items::<T, 2>(&view, layout, &shape, strides)?,
        4 => read_items::<T, 4>(&view, layout, &shape, strides)?,
        _ => read_items::<T, 8>(&view, layout, &shape, strides)?,
    };
    Ok(Some(NdArray { data, shape }))
}

/// The items of a view that holds at least one, `N` bytes each, in
/// row-major order. With their size known, the compiler makes a loop for
/// each layout.
fn read_items<T: Element, const N: usize>(
    view: &View,
    layout: Layout,
    shape: &[usize],
    strides: &[isize],
) -> PyResult<Vec<T>> {
    let own = layout.dtype() == Some(T::DTYPE);
    let count = shape.iter().product::<usize>();
    let mut data = Vec::with_capacity(count);
    let (outer, width, step) = runs(shape, strides, N);
    // Runs can be as short as the channels of a pixel, so the axis next to
    // them is a plain loop.
    let (outer, rows, stride) = match outer {
        [outer @ .., rows] => (outer, *rows, strides[outer.len()]),
        [] => (outer, 1, 0),
    };
    let mut index = vec![0_usize; outer.len()];
    for _ in 0..count / (rows * width) {
        let start: isize = index
            .iter()
            .zip(strides)
            .map(|(&i, &stride)| i as isize * stride)
            .sum();
        for row in 0..rows {
            let offset = start + row as isize * stride;
            // SAFETY: the exporter keeps every item within `shape` live
            // until the view is released. `offset` is that of the first
            // item of a run.
            let first = unsafe { view.view.buf.cast::<u8>().offset(offset) };
            if own && step == N as isize {
                // SAFETY: the `width` items of the run lie one after
                // another from `first`. Byte arrays need no alignment.
                let run = unsafe { std::slice::from_raw_parts(first.cast::<[u8; N]>(), width) };
                data.extend(run.iter().map(|item| T::read_le(item)));
                continue;
            }
            for i in 0..width {
                // SAFETY: item `i` of the run lies `i * step` bytes from
                // `first`, for every `i` below `width`.
                let item = unsafe { &*first.offset(i as isize * step).cast::<[u8; N]>() };
                data.push(if own {
                    T::read_le(item)
                } else {
                    let scalar = layout.decode(item);
                    T::from_scalar(scalar).ok_or_else(|| {
                        PyErr::value_error(format!(
                            "{scalar:?} does not fit an array of {}",
                            T::DTYPE
                        ))
                    })?
                });
            }
        }
        advance(&mut index, outer);
    }
    Ok(data)
}

/// The item format of a filled buffer view: `"B"` (unsigned bytes) when
/// the exporter gives none, as the buffer protocol says.
///
/// # Safety
///
/// `format` is NULL or a NUL-terminated string valid for `'a`.
unsafe fn format_of<'a>(format: *const std::ffi::c_char) -> Cow<'a, str> {
    if format.is_null() {
        return Cow::Borrowed("B");
    }
    // SAFETY: (caller) a NUL-terminated string valid for `'a`.
    unsafe { std::ffi::CStr::from_ptr(format) }.to_string_lossy()
}

/// Whether `strides` lay out items of `size` bytes in row-major order,
/// one after another (extents of one or zero allow any stride).
fn is_row_major(shape: &[usize], strides: &[isize], size: usize) -> bool {
    let (outer, _, step) = runs(shape, strides, size);
    outer.is_empty() && step == size as isize
}

/// Splits a buffer into runs of items at equal distances: the shape of the
/// outer index, the number of items at each outer index and the distance
/// between them in bytes. A run can span several axes, such as pixels and
/// channels.
fn runs<'a>(shape: &'a [usize], strides: &[isize], size: usize) -> (&'a [usize], usize, isize) {
    let (mut width, mut step) = (1, size as isize);
    for (axis, (&extent, &stride)) in shape.iter().zip(strides).enumerate().rev() {
        if extent > 1 {
            if width == 1 {
                step = stride;
            } else if stride != width as isize * step {
                return (&shape[..=axis], width, step);
            }
        }
        width *= extent;
    }
    (&[], width, step)
}

/// Moves a row-major multi-index to the next position.
fn advance(index: &mut [usize], shape: &[usize]) {
    for (i, &extent) in index.iter_mut().zip(shape).rev() {
        *i += 1;
        if *i < extent {
            return;
        }
        *i = 0;
    }
}

/// The numbers of nested sequences of equal lengths, or of a scalar.
fn read_nested<T: Element>(object: &Bound<'_>) -> PyResult<NdArray<T>> {
    let scalar =
        object.has_type_flag(ffi::Py_TPFLAGS_UNICODE_SUBCLASS) || object.try_iter().is_err();
    if scalar {
        drop(PyErr::take(object.py()));
        return Ok(NdArray {
            data: vec![T::from_object(object)?],
            shape: Vec::new(),
        });
    }
    let rows: Vec<NdArray<T>> = items(object)?
        .iter()
        .map(read_nested)
        .collect::<PyResult<_>>()?;
    let inner = rows.first().map_or_else(Vec::new, |row| row.shape.clone());
    if rows.iter().any(|row| row.shape != inner) {
        return Err(PyErr::value_error(
            "setting an array element with a sequence: the nested sequences have different shapes",
        ));
    }
    let mut shape = vec![rows.len()];
    shape.extend(inner);
    let data = rows.into_iter().flat_map(|row| row.data).collect();
    Ok(NdArray { data, shape })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::binding::testing::{eval, with_python};

    #[test]
    fn layouts_decode_every_numeric_format() {
        let int16 = Layout::parse("<h", 2).unwrap();
        assert_eq!(int16.decode(&(-2_i16).to_le_bytes()), Scalar::Int(-2));
        let big = Layout::parse(">i", 4).unwrap();
        assert_eq!(big.decode(&7_i32.to_be_bytes()), Scalar::Int(7));
        let unsigned = Layout::parse("B", 1).unwrap();
        assert_eq!(unsigned.decode(&[200]), Scalar::UInt(200));
        let single = Layout::parse("=f", 4).unwrap();
        assert_eq!(single.decode(&1.5_f32.to_le_bytes()), Scalar::Float(1.5));
        assert_eq!(
            Layout::parse("?", 1).unwrap().decode(&[1]),
            Scalar::Bool(true)
        );
        assert_eq!(half_to_f64(0x3e00), 1.5);
        assert_eq!(half_to_f64(0xfc00), f64::NEG_INFINITY);
        assert!(half_to_f64(0x7e00).is_nan());
        assert!(Layout::parse("T{d:x:}", 8).is_none(), "structured items");
        assert!(Layout::parse("d", 3).is_none(), "a size no number has");
        let long_double = Layout::parse("g", 8).expect("a double, as on Windows");
        assert_eq!(
            long_double.decode(&0.25_f64.to_le_bytes()),
            Scalar::Float(0.25)
        );
        assert_eq!(long_double.dtype(), Some("<f8"));
        assert!(Layout::parse("g", 16).is_none(), "x87's extended precision");
    }

    #[test]
    fn every_half_widens_to_its_value() {
        for bits in 0..=u16::MAX {
            let sign = if bits & 0x8000 == 0 { 1.0 } else { -1.0 };
            let exponent = i32::from((bits >> 10) & 0x1f);
            let fraction = f64::from(bits & 0x3ff) / 1024.0;
            let magnitude = match exponent {
                0 => fraction * 2f64.powi(-14),
                31 if fraction == 0.0 => f64::INFINITY,
                31 => f64::NAN,
                _ => (1.0 + fraction) * 2f64.powi(exponent - 15),
            };
            let value = magnitude.copysign(sign);
            assert_eq!(half_to_f64(bits).to_bits(), value.to_bits(), "{bits:#06x}");
        }
    }

    #[test]
    fn items_in_an_elements_own_layout_read_as_it() {
        assert_eq!(Layout::parse("<d", 8).unwrap().dtype(), Some("<f8"));
        assert_eq!(Layout::parse(">d", 8).unwrap().dtype(), None, "swapped");
        assert_eq!(Layout::parse("f", 4).unwrap().dtype(), Some("<f4"));
        assert_eq!(Layout::parse(">f", 4).unwrap().dtype(), None, "swapped");
        assert_eq!(Layout::parse("q", 8).unwrap().dtype(), Some("<i8"));
        assert_eq!(Layout::parse("?", 1).unwrap().dtype(), Some("|b1"));
        assert_eq!(f64::read_le(&2.5_f64.to_le_bytes()), 2.5);
        for bits in [0x7f80_0123_u32, 0xff80_0123] {
            assert_eq!(
                f32::read_le(&bits.to_le_bytes()).to_bits(),
                bits | 0x0040_0000
            );
        }
        assert_eq!(i64::read_le(&(-3_i64).to_le_bytes()), -3);
        assert!(bool::read_le(&[1]));
        assert_eq!(u8::read_le(&[7]), 7);
    }

    #[test]
    fn only_items_one_after_another_count_as_row_major() {
        assert!(is_row_major(&[2, 3], &[24, 8], 8));
        assert!(is_row_major(&[], &[], 8), "a scalar");
        assert!(is_row_major(&[1, 3], &[0, 8], 8), "an extent of one");
        assert!(is_row_major(&[0], &[16], 8), "no items");
        assert!(!is_row_major(&[3], &[16], 8), "every other item");
        assert!(!is_row_major(&[3], &[-8], 8), "reversed");
        assert!(!is_row_major(&[2, 3], &[8, 16], 8), "column-major");
    }

    #[test]
    fn runs_span_the_inner_axes_at_equal_distances() {
        let shape = [2, 3, 1, 4];
        for stride in [16, -16, 0] {
            let rows = runs(&shape, &[stride, 4, -1, 1], 1);
            assert_eq!(rows, (&shape[..1], 12, 1));
        }
        let pixels = runs(&shape, &[12, -4, 0, 1], 1);
        assert_eq!(pixels, (&shape[..2], 4, 1));
        let planes = runs(&shape, &[4, 1, 0, 12], 1);
        assert_eq!(planes, (&shape[..2], 4, 12));
        assert_eq!(runs(&[2, 3], &[-48, -16], 8), (&[][..], 6, -16));
        assert_eq!(runs(&[2, 3], &[0, 0], 8), (&[][..], 6, 0), "one number");
        assert_eq!(runs(&[], &[], 8), (&[][..], 1, 8), "a scalar");
    }

    #[test]
    fn strided_rows_keep_their_order_and_item_types() {
        with_python(|py| {
            let pixels = eval(
                py,
                "",
                "memoryview(bytes(range(24))).cast('B', [4, 1, 2, 3])[::2]",
            );
            let pixels = pixels.extract::<NdArray<u8>>().unwrap();
            assert_eq!(pixels.shape, [2, 1, 2, 3]);
            assert_eq!(pixels.data, [0, 1, 2, 3, 4, 5, 12, 13, 14, 15, 16, 17]);

            let rows = eval(
                py,
                "import array\nraw = b'x' + array.array('d', range(12)).tobytes()",
                "memoryview(raw)[1:].cast('d', [4, 3])[::-2]",
            );
            let unaligned = rows.extract::<NdArray>().unwrap();
            assert_eq!(unaligned.shape, [2, 3]);
            assert_eq!(unaligned.data, [9.0, 10.0, 11.0, 3.0, 4.0, 5.0]);
            let converted = rows.extract::<NdArray<i64>>().unwrap();
            assert_eq!(converted.data, [9, 10, 11, 3, 4, 5]);

            let swapped = eval(
                py,
                "import ctypes\nrow = ctypes.c_double.__ctype_be__ * 2",
                "memoryview((row * 3)((1, 2), (3, 4), (5, 6)))[::2]",
            );
            assert_eq!(
                swapped.extract::<NdArray>().unwrap().data,
                [1.0, 2.0, 5.0, 6.0]
            );

            let flags = eval(
                py,
                "",
                "memoryview(bytes([0, 2, 255, 0])).cast('?', [2, 2])[::-1]",
            );
            let flags = flags.extract::<NdArray<bool>>().unwrap();
            assert_eq!(flags.data, [true, false, false, true]);
        });
    }

    #[test]
    fn buffers_are_read_with_their_shape_and_strides() {
        with_python(|py| {
            let flat = eval(py, "import array", "array.array('d', [1, 2, 3])");
            let flat = flat.extract::<NdArray>().unwrap();
            assert_eq!(flat, NdArray::from_vec(vec![1.0, 2.0, 3.0]));
            let shorts = eval(py, "import array", "array.array('h', [-1, 2])");
            assert_eq!(shorts.extract::<NdArray<i64>>().unwrap().data, [-1, 2]);
            let strided = eval(
                py,
                "import array",
                "memoryview(array.array('q', range(6)))[::2]",
            );
            assert_eq!(strided.extract::<NdArray>().unwrap().data, [0.0, 2.0, 4.0]);
            let reversed = eval(
                py,
                "import array",
                "memoryview(array.array('q', range(3)))[::-1]",
            );
            assert_eq!(reversed.extract::<NdArray>().unwrap().data, [2.0, 1.0, 0.0]);
            let grid = eval(
                py,
                "import array",
                "memoryview(array.array('d', range(6))).cast('B').cast('d', [2, 3])",
            );
            let grid = grid.extract::<NdArray>().unwrap();
            assert_eq!((grid.shape.as_slice(), grid.data[5]), (&[2, 3][..], 5.0));
            assert!(grid.into_vec().is_err(), "two dimensions are not a vector");
            let fractions = eval(py, "import array", "array.array('d', [0.5])");
            assert!(
                fractions.extract::<NdArray<i64>>().is_err(),
                "0.5 is no integer"
            );
        });
    }

    #[test]
    fn empty_buffers_need_no_memory() {
        with_python(|py| {
            // A view of no memory at all: its buffer's pointer is NULL.
            let nothing = eval(
                py,
                "import ctypes\n\
                 view = ctypes.pythonapi.PyMemoryView_FromMemory\n\
                 view.restype = ctypes.py_object\n\
                 view.argtypes = [ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int]",
                "view(None, 0, 0x100)",
            );
            let empty = nothing.extract::<NdArray<u8>>().unwrap();
            assert_eq!((empty.shape, empty.data), (vec![0], vec![]));
        });
    }

    #[test]
    fn buffers_without_a_format_hold_unsigned_bytes() {
        // SAFETY: no format, then a NUL-terminated one.
        let (none, doubles) = unsafe { (format_of(std::ptr::null()), format_of(c"<d".as_ptr())) };
        assert_eq!((&*none, &*doubles), ("B", "<d"));
    }

    #[test]
    fn flat_tuples_and_lists_of_numbers_are_read_directly() {
        with_python(|py| {
            let read = |expression: &str| read_flat_floats(&eval(py, "", expression));
            let pair = read("(0.5, 2)").expect("floats and ints");
            assert_eq!((pair.shape, pair.data), (vec![2], vec![0.5, 2.0]));
            assert_eq!(read("[1.5, -3]").expect("a list").data, [1.5, -3.0]);
            assert_eq!(read("()").expect("empty").shape, [0]);
            // numpy converts the rest, in its own way and with its errors.
            for other in [
                "[[1, 2]]",
                "(True, 2)",
                "('0.5', 1)",
                "(10 ** 400, 1)",
                "range(3)",
            ] {
                assert!(read(other).is_none(), "{other}");
            }
            assert!(PyErr::take(py).is_none(), "no error is left behind");
        });
    }

    #[test]
    fn nested_sequences_and_scalars_are_arrays_too() {
        with_python(|py| {
            let nested = eval(py, "", "[[1, 2], (3, 4)]")
                .extract::<NdArray>()
                .unwrap();
            assert_eq!(nested.shape, [2, 2]);
            assert_eq!(nested.data, [1.0, 2.0, 3.0, 4.0]);
            let scalar = eval(py, "", "2.5").extract::<NdArray>().unwrap();
            assert_eq!(scalar.shape, [0_usize; 0]);
            assert_eq!(scalar.into_vec().unwrap(), [2.5]);
            let err = eval(py, "", "[[1, 2], [3]]")
                .extract::<NdArray>()
                .unwrap_err();
            assert_eq!(err.class_name(py), "ValueError");
            assert!(eval(py, "", "'text'").extract::<NdArray>().is_err());
            assert!(NdArray::with_shape(vec![1.0, 2.0], vec![3]).is_err());
        });
    }
}
