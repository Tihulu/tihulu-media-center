//! Python bindings for `dab_radio.py`: generated from the signatures in `port.rs` by rust-anything.
//! Regenerate with `rust-anything refresh` after changing them.

#![allow(clippy::too_many_arguments)]
// Without the module (a front door links the crate as a plain library) nothing calls these.
#![cfg_attr(not(feature = "python-module"), allow(dead_code, unused_imports))]

use pyo3::prelude::*;

pub mod js;
pub mod port;
pub mod pyconv;
pub mod pynum;

#[allow(unused_imports)]
use pynum::Num;

fn error(message: String) -> PyErr {
    use pyo3::exceptions as e;
    const ORIGINAL_PACKAGES: &[&str] = &["dab_radio"];
    /// The subclass that prints the message, made once per original class and kept, so every raise
    /// of the class gives the same type. It pickles through `_unpickled_error`, since pickle looks the
    /// name up and finds the original.
    fn printing<'py>(
        py: Python<'py>,
        class: &Bound<'py, pyo3::types::PyType>,
        base_str: &Bound<'py, PyAny>,
    ) -> Option<Bound<'py, pyo3::types::PyType>> {
        static MADE: pyo3::sync::PyOnceLock<Py<pyo3::types::PyDict>> =
            pyo3::sync::PyOnceLock::new();
        let made = MADE
            .get_or_init(py, || pyo3::types::PyDict::new(py).unbind())
            .bind(py);
        if let Ok(Some(found)) = made.get_item(class) {
            return found.cast_into().ok();
        }
        let attrs = pyo3::types::PyDict::new(py);
        attrs.set_item("__str__", base_str).ok()?;
        for key in ["__module__", "__qualname__", "__doc__"] {
            attrs.set_item(key, class.getattr(key).ok()?).ok()?;
        }
        static REDUCE: pyo3::sync::PyOnceLock<Option<Py<PyAny>>> = pyo3::sync::PyOnceLock::new();
        let reduce = REDUCE.get_or_init(py, || {
            let rebuild = NATIVE.get(py)?.bind(py).getattr("_unpickled_error").ok()?;
            let globals = pyo3::types::PyDict::new(py);
            py.run(
                cr"
def make(rebuild):
    def __reduce__(self):
        kind = f'{type(self).__module__}.{type(self).__name__}'
        state = getattr(self, '__dict__', None)
        return (rebuild, (kind, str(self)), state) if state else (rebuild, (kind, str(self)))
    return __reduce__
",
                Some(&globals),
                None,
            )
            .ok()?;
            Some(
                globals
                    .get_item("make")
                    .ok()??
                    .call1((rebuild,))
                    .ok()?
                    .unbind(),
            )
        });
        if let Some(reduce) = reduce {
            attrs.set_item("__reduce__", reduce.bind(py)).ok()?;
        }
        let built = py
            .import("builtins")
            .ok()?
            .getattr("type")
            .ok()?
            .call1((class.name().ok()?, (class,), attrs))
            .ok()?;
        let kept = made
            .call_method1("setdefault", (class, &built))
            .unwrap_or(built);
        kept.cast_into().ok()
    }
    /// The class made without running its `__init__`, for a constructor that takes other arguments
    /// than the message (or none): `__new__` keeps the message as the exception's `args`. A class
    /// whose own `__str__` reads what its `__init__` would have set is raised through a subclass of
    /// the same name and module that prints the message, so `except` on the class still catches it.
    fn without_init<'py>(
        py: Python<'py>,
        class: &Bound<'py, pyo3::types::PyType>,
        text: &str,
    ) -> Option<Bound<'py, PyAny>> {
        let builtins = py.import("builtins").ok()?;
        let base_str = builtins
            .getattr("BaseException")
            .ok()?
            .getattr("__str__")
            .ok()?;
        let target = if class.getattr("__str__").ok()?.is(&base_str) {
            class.clone()
        } else {
            printing(py, class, &base_str)?
        };
        let value = target.call_method1("__new__", (&target, text)).ok()?;
        // A `__new__` of the class's own may hand back another object: leave that one alone.
        if !value.is_instance(class).ok()? {
            return None;
        }
        // It may also drop its arguments: the message goes in `args` either way, through
        // `BaseException.args` itself, since the class may override `__setattr__`.
        builtins
            .getattr("BaseException")
            .ok()?
            .getattr("args")
            .ok()?
            .call_method1("__set__", (&value, (text,)))
            .ok()?;
        Some(value)
    }
    /// `Err("Kind: text")` for a `Kind` the match below does not know: a built-in exception's name or
    /// `package.module.Class`, called with the text, or made without its `__init__` when that takes
    /// other arguments. None when it names no `Exception` subclass or no instance can be made.
    fn named_error(kind: &str, text: &str) -> Option<PyErr> {
        Python::attach(|py| {
            // Each dotted part must be a Python identifier, by Python's own rules (`str.isidentifier`).
            let identifier = |part: &str| {
                pyo3::types::PyString::new(py, part)
                    .call_method0("isidentifier")
                    .and_then(|ok| ok.extract::<bool>())
                    .unwrap_or(false)
            };
            if !kind.split('.').all(identifier) {
                return None;
            }
            let (module, name) = kind.rsplit_once('.').unwrap_or(("builtins", kind));
            let target_mod = if module == "builtins" {
                py.import("builtins").ok()?.into_any()
            } else {
                let sys_modules = py.import("sys").ok()?.getattr("modules").ok()?;
                let top = module.split('.').next().unwrap_or(module);
                match sys_modules.get_item(module) {
                    Ok(loaded) => loaded,
                    Err(_) if ORIGINAL_PACKAGES.contains(&top) => {
                        py.import(module).ok()?.into_any()
                    }
                    Err(_) => return None,
                }
            };
            let class = target_mod.getattr(name).ok()?;
            let class = class.cast_into::<pyo3::types::PyType>().ok()?;
            if !class
                .is_subclass_of::<pyo3::exceptions::PyException>()
                .ok()?
            {
                return None;
            }
            let value = match class.call1((text,)) {
                Ok(value) if value.is_instance(&class).ok()? => value,
                _ => without_init(py, &class, text)?,
            };
            Some(PyErr::from_value(value))
        })
    }
    let (kind, text) = message.split_once(": ").unwrap_or(("", message.as_str()));
    let text = text.to_string();
    match kind {
        "TypeError" => e::PyTypeError::new_err(text),
        "KeyError" => key_error(text),
        "IndexError" => e::PyIndexError::new_err(text),
        "OverflowError" => e::PyOverflowError::new_err(text),
        "ZeroDivisionError" => e::PyZeroDivisionError::new_err(text),
        "AttributeError" => e::PyAttributeError::new_err(text),
        "RuntimeError" => e::PyRuntimeError::new_err(text),
        "DABError" => e::PyRuntimeError::new_err(text),
        "NotImplementedError" => e::PyNotImplementedError::new_err(text),
        "LookupError" => e::PyLookupError::new_err(text),
        "ArithmeticError" => e::PyArithmeticError::new_err(text),
        "UnicodeError" => e::PyUnicodeError::new_err(text),
        "ValueError" => e::PyValueError::new_err(text),
        _ => named_error(kind, &text).unwrap_or_else(|| e::PyValueError::new_err(message)),
    }
}

fn key_error(text: String) -> PyErr {
    if text.is_empty() {
        return pyo3::exceptions::PyKeyError::new_err(());
    }
    let key = Python::attach(|py| {
        let literal = py
            .import("ast")
            .ok()?
            .call_method1("literal_eval", (&text,))
            .ok()
            .filter(|key| {
                key.repr()
                    .and_then(|r| r.extract::<String>())
                    .is_ok_and(|r| r == text)
            });
        if let Some(key) = literal {
            return Some(key.unbind());
        }
        static PRINTED: pyo3::sync::PyOnceLock<Option<Py<PyAny>>> = pyo3::sync::PyOnceLock::new();
        let printed = PRINTED.get_or_init(py, || {
            let globals = pyo3::types::PyDict::new(py);
            py.run(
                cr"
class KeyText(str):
    __slots__ = ()
    def __repr__(self):
        return str.__str__(self)
    def __reduce__(self):
        return (str, (str.__str__(self),))
",
                Some(&globals),
                None,
            )
            .ok()?;
            Some(globals.get_item("KeyText").ok()??.unbind())
        });
        Some(printed.as_ref()?.bind(py).call1((&text,)).ok()?.unbind())
    });
    match key {
        Some(key) => pyo3::exceptions::PyKeyError::new_err((key,)),
        None => pyo3::exceptions::PyKeyError::new_err(text),
    }
}

/// The native module, kept so `error()` can name `_unpickled_error` for pickle.
static NATIVE: pyo3::sync::PyOnceLock<Py<PyModule>> = pyo3::sync::PyOnceLock::new();

/// What unpickling (or copying) an error of an original class calls: the error `error()` raises
/// for `kind: text`.
#[pyfunction]
#[pyo3(name = "_unpickled_error")]
fn unpickled_error(py: Python<'_>, kind: &str, text: &str) -> Py<PyAny> {
    error(format!("{kind}: {text}"))
        .value(py)
        .clone()
        .into_any()
        .unbind()
}

/// Every ported parameter crosses as a Python object and is decoded here, so
/// the port sees the values the interpreter actually hands over: `{"$int": ...}`
/// for an int beyond 64 bits, `{"$bytes": ...}` for bytes, `{"$num": ...}` for the
/// special floats and `{"$tuple": ...}`/`{"$set": ...}`/`{"$dict": ...}` for the
/// containers. A typed `i64`/`bool` extraction would refuse values the frozen
/// lines themselves decide on, with the wrong message and sometimes before the
/// port could answer at all.
fn port_value(obj: &Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    crate::pyconv::FromPy::from_py(obj)
}

/// A parameter the port takes by value, absent or given: an absent one is the
/// Python default the port spells itself, never `None`.
fn optional(obj: Option<Bound<'_, PyAny>>) -> Result<Option<serde_json::Value>, String> {
    match obj {
        Some(given) => port_value(&given).map(Some),
        None => Ok(None),
    }
}

fn clean_text_inner(
    value: Bound<'_, PyAny>,
    limit: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    let out = port::clean_text(port_value(&value)?, optional(limit)?)?;
    Ok(out)
}

/// `clean_text`.
#[pyfunction]
#[pyo3(name = "clean_text", signature = (value, limit=None))]
fn clean_text_py(
    py: Python<'_>,
    value: Bound<'_, PyAny>,
    #[pyo3(from_py_with = crate::pyconv::given)] limit: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    clean_text_inner(value, limit)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn decoder_label_inner(
    value: Bound<'_, PyAny>,
    limit: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    let value: serde_json::Value = crate::pyconv::FromPy::from_py(&value)?;
    let limit: Option<serde_json::Value> = match &limit {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::decoder_label(value, limit)?;
    Ok(out)
}

/// `decoder_label`.
#[pyfunction]
#[pyo3(name = "decoder_label", signature = (value, limit=None))]
fn decoder_label_py(
    py: Python<'_>,
    value: Bound<'_, PyAny>,
    #[pyo3(from_py_with = crate::pyconv::given)] limit: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    decoder_label_inner(value, limit)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn safe_sid_inner(value: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let value: serde_json::Value = crate::pyconv::FromPy::from_py(&value)?;
    let out = port::safe_sid(value)?;
    Ok(out)
}

/// `safe_sid`.
#[pyfunction]
#[pyo3(name = "safe_sid", signature = (value))]
fn safe_sid_py(py: Python<'_>, value: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    safe_sid_inner(value)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn decoder_timestamp_inner(epoch: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let epoch: serde_json::Value = crate::pyconv::FromPy::from_py(&epoch)?;
    let out = port::decoder_timestamp(epoch)?;
    Ok(out)
}

/// `decoder_timestamp`.
#[pyfunction]
#[pyo3(name = "decoder_timestamp", signature = (epoch))]
fn decoder_timestamp_py(py: Python<'_>, epoch: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    decoder_timestamp_inner(epoch)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn mot_slide_accepted_inner(raw: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let raw: serde_json::Value = crate::pyconv::FromPy::from_py(&raw)?;
    let out = port::mot_slide_accepted(raw)?;
    Ok(out)
}

/// `mot_slide_accepted`.
#[pyfunction]
#[pyo3(name = "mot_slide_accepted", signature = (raw))]
fn mot_slide_accepted_py(py: Python<'_>, raw: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    mot_slide_accepted_inner(raw)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn channel_label_inner(raw: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let raw: serde_json::Value = crate::pyconv::FromPy::from_py(&raw)?;
    let out = port::channel_label(raw)?;
    Ok(out)
}

/// `channel_label`.
#[pyfunction]
#[pyo3(name = "channel_label", signature = (raw))]
fn channel_label_py(py: Python<'_>, raw: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    channel_label_inner(raw)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn normalized_channel_inner(channel: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let channel: serde_json::Value = crate::pyconv::FromPy::from_py(&channel)?;
    let out = port::normalized_channel(channel)?;
    Ok(out)
}

/// `normalized_channel`.
#[pyfunction]
#[pyo3(name = "normalized_channel", signature = (channel))]
fn normalized_channel_py(py: Python<'_>, channel: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    normalized_channel_inner(channel)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn service_source_id_inner(
    channel: Bound<'_, PyAny>,
    sid: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let channel: serde_json::Value = crate::pyconv::FromPy::from_py(&channel)?;
    let sid: serde_json::Value = crate::pyconv::FromPy::from_py(&sid)?;
    let out = port::service_source_id(channel, sid)?;
    Ok(out)
}

/// `service_source_id`.
#[pyfunction]
#[pyo3(name = "service_source_id", signature = (channel, sid))]
fn service_source_id_py(
    py: Python<'_>,
    channel: Bound<'_, PyAny>,
    sid: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    service_source_id_inner(channel, sid)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn local_endpoint_allowed_inner(path: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let path: serde_json::Value = crate::pyconv::FromPy::from_py(&path)?;
    let out = port::local_endpoint_allowed(path)?;
    Ok(out)
}

/// `local_endpoint_allowed`.
#[pyfunction]
#[pyo3(name = "local_endpoint_allowed", signature = (path))]
fn local_endpoint_allowed_py(py: Python<'_>, path: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    local_endpoint_allowed_inner(path)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn local_endpoint_refusal_inner(path: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let path: serde_json::Value = crate::pyconv::FromPy::from_py(&path)?;
    let out = port::local_endpoint_refusal(path)?;
    Ok(out)
}

/// `local_endpoint_refusal`.
#[pyfunction]
#[pyo3(name = "local_endpoint_refusal", signature = (path))]
fn local_endpoint_refusal_py(py: Python<'_>, path: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    local_endpoint_refusal_inner(path)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn parse_mux_inner(
    payload: Bound<'_, PyAny>,
    channel: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let payload: serde_json::Value = crate::pyconv::FromPy::from_py(&payload)?;
    let channel: serde_json::Value = crate::pyconv::FromPy::from_py(&channel)?;
    let out = port::parse_mux(payload, channel)?;
    Ok(out)
}

/// `parse_mux`.
#[pyfunction]
#[pyo3(name = "parse_mux", signature = (payload, channel))]
fn parse_mux_py(
    py: Python<'_>,
    payload: Bound<'_, PyAny>,
    channel: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    parse_mux_inner(payload, channel)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn archive_plan_inner(
    mux: Bound<'_, PyAny>,
    include_images: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    let out = port::archive_plan(port_value(&mux)?, optional(include_images)?)?;
    Ok(out)
}

/// `archive_plan`.
#[pyfunction]
#[pyo3(name = "archive_plan", signature = (mux, include_images=None))]
fn archive_plan_py(
    py: Python<'_>,
    mux: Bound<'_, PyAny>,
    #[pyo3(from_py_with = crate::pyconv::given)] include_images: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    archive_plan_inner(mux, include_images)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::clean_text_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::decoder_label_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::safe_sid_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::decoder_timestamp_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::mot_slide_accepted_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::channel_label_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::normalized_channel_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::service_source_id_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::local_endpoint_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::local_endpoint_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::parse_mux_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::archive_plan_py, m)?)?;
    Ok(())
}
