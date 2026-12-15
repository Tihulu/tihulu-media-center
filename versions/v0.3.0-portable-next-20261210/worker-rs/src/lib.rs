//! Python bindings for `worker.py`: generated from the signatures in `port.rs` by rust-anything.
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
    const ORIGINAL_PACKAGES: &[&str] = &["worker"];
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

// Every ported parameter crosses as a Python object and is decoded here, so the
// port sees the values the interpreter actually hands over: `None` for an absent
// argument, `{"$int": ...}` for an int beyond 64 bits, `{"$bytes": ...}` for
// bytes and `{"$num": ...}` for the special floats. The typed extractors the
// scaffold first inferred would refuse values the frozen lines accept.
fn port_value(obj: &Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    crate::pyconv::FromPy::from_py(obj)
}

/// A parameter the port takes by value, absent or given: an absent one is the
/// Python `None` the frozen default spells.
fn optional(obj: Option<Bound<'_, PyAny>>) -> Result<serde_json::Value, String> {
    match obj {
        Some(given) => port_value(&given),
        None => Ok(serde_json::Value::Null),
    }
}

fn bounded_ms_inner(value: Bound<'_, PyAny>) -> Result<i64, String> {
    port::bounded_ms(port_value(&value)?)
}

/// `bounded_ms`.
#[pyfunction]
#[pyo3(name = "bounded_ms", signature = (value))]
fn bounded_ms_py(value: Bound<'_, PyAny>) -> PyResult<i64> {
    bounded_ms_inner(value).map_err(crate::error)
}

fn decimal_str_inner(value: Bound<'_, PyAny>) -> Result<bool, String> {
    port::decimal_str(port_value(&value)?)
}

/// `decimal_str`.
#[pyfunction]
#[pyo3(name = "decimal_str", signature = (value))]
fn decimal_str_py(value: Bound<'_, PyAny>) -> PyResult<bool> {
    decimal_str_inner(value).map_err(crate::error)
}

fn u64_str_inner(value: Bound<'_, PyAny>) -> Result<bool, String> {
    port::u64_str(port_value(&value)?)
}

/// `u64_str`.
#[pyfunction]
#[pyo3(name = "u64_str", signature = (value))]
fn u64_str_py(value: Bound<'_, PyAny>) -> PyResult<bool> {
    u64_str_inner(value).map_err(crate::error)
}

fn u32_str_inner(value: Bound<'_, PyAny>) -> Result<bool, String> {
    port::u32_str(port_value(&value)?)
}

/// `u32_str`.
#[pyfunction]
#[pyo3(name = "u32_str", signature = (value))]
fn u32_str_py(value: Bound<'_, PyAny>) -> PyResult<bool> {
    u32_str_inner(value).map_err(crate::error)
}

fn position_str_inner(value: Bound<'_, PyAny>) -> Result<bool, String> {
    port::position_str(port_value(&value)?)
}

/// `position_str`.
#[pyfunction]
#[pyo3(name = "position_str", signature = (value))]
fn position_str_py(value: Bound<'_, PyAny>) -> PyResult<bool> {
    position_str_inner(value).map_err(crate::error)
}

fn valid_source_inner(value: Bound<'_, PyAny>) -> Result<bool, String> {
    port::valid_source(port_value(&value)?)
}

/// `valid_source`.
#[pyfunction]
#[pyo3(name = "valid_source", signature = (value))]
fn valid_source_py(value: Bound<'_, PyAny>) -> PyResult<bool> {
    valid_source_inner(value).map_err(crate::error)
}

fn parse_identity_argument_inner(value: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    port::parse_identity_argument(port_value(&value)?)
}

/// `parse_identity_argument`.
#[pyfunction]
#[pyo3(name = "parse_identity_argument", signature = (value))]
fn parse_identity_argument_py(py: Python<'_>, value: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    parse_identity_argument_inner(value)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn validate_media_file_inner(path: Bound<'_, PyAny>) -> Result<Option<String>, String> {
    port::validate_media_file(port_value(&path)?)
}

/// `validate_media_file`.
#[pyfunction]
#[pyo3(name = "validate_media_file", signature = (path))]
fn validate_media_file_py(path: Bound<'_, PyAny>) -> PyResult<Option<String>> {
    validate_media_file_inner(path).map_err(crate::error)
}

fn validate_executable_inner(path: Bound<'_, PyAny>) -> Result<Option<String>, String> {
    port::validate_executable(port_value(&path)?)
}

/// `validate_executable`.
#[pyfunction]
#[pyo3(name = "validate_executable", signature = (path))]
fn validate_executable_py(path: Bound<'_, PyAny>) -> PyResult<Option<String>> {
    validate_executable_inner(path).map_err(crate::error)
}

fn validate_model_dir_inner(path: Bound<'_, PyAny>) -> Result<Option<String>, String> {
    port::validate_model_dir(port_value(&path)?)
}

/// `validate_model_dir`.
#[pyfunction]
#[pyo3(name = "validate_model_dir", signature = (path))]
fn validate_model_dir_py(path: Bound<'_, PyAny>) -> PyResult<Option<String>> {
    validate_model_dir_inner(path).map_err(crate::error)
}

fn validate_device_inner(device: Bound<'_, PyAny>) -> Result<Option<String>, String> {
    port::validate_device(port_value(&device)?)
}

/// `validate_device`.
#[pyfunction]
#[pyo3(name = "validate_device", signature = (device))]
fn validate_device_py(device: Bound<'_, PyAny>) -> PyResult<Option<String>> {
    validate_device_inner(device).map_err(crate::error)
}

fn validate_backend_inner(backend: Bound<'_, PyAny>) -> Result<Option<String>, String> {
    port::validate_backend(port_value(&backend)?)
}

/// `validate_backend`.
#[pyfunction]
#[pyo3(name = "validate_backend", signature = (backend))]
fn validate_backend_py(backend: Bound<'_, PyAny>) -> PyResult<Option<String>> {
    validate_backend_inner(backend).map_err(crate::error)
}

fn validate_whisper_cli_inner(path: Bound<'_, PyAny>) -> Result<Option<String>, String> {
    port::validate_whisper_cli(port_value(&path)?)
}

/// `validate_whisper_cli`.
#[pyfunction]
#[pyo3(name = "validate_whisper_cli", signature = (path))]
fn validate_whisper_cli_py(path: Bound<'_, PyAny>) -> PyResult<Option<String>> {
    validate_whisper_cli_inner(path).map_err(crate::error)
}

fn validate_model_file_inner(path: Bound<'_, PyAny>) -> Result<Option<String>, String> {
    port::validate_model_file(port_value(&path)?)
}

/// `validate_model_file`.
#[pyfunction]
#[pyo3(name = "validate_model_file", signature = (path))]
fn validate_model_file_py(path: Bound<'_, PyAny>) -> PyResult<Option<String>> {
    validate_model_file_inner(path).map_err(crate::error)
}

fn whisper_entry_inner(entry: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    port::whisper_entry(port_value(&entry)?)
}

/// `whisper_entry`.
#[pyfunction]
#[pyo3(name = "whisper_entry", signature = (entry))]
fn whisper_entry_py(py: Python<'_>, entry: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    whisper_entry_inner(entry)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn is_non_speech_marker_inner(text: Bound<'_, PyAny>) -> Result<bool, String> {
    port::is_non_speech_marker(port_value(&text)?)
}

/// `is_non_speech_marker`.
#[pyfunction]
#[pyo3(name = "is_non_speech_marker", signature = (text))]
fn is_non_speech_marker_py(text: Bound<'_, PyAny>) -> PyResult<bool> {
    is_non_speech_marker_inner(text).map_err(crate::error)
}

fn whisper_word_inner(token: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    port::whisper_word(port_value(&token)?)
}

/// `whisper_word`.
#[pyfunction]
#[pyo3(name = "whisper_word", signature = (token))]
fn whisper_word_py(py: Python<'_>, token: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    whisper_word_inner(token)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn whisper_words_inner(entry: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    port::whisper_words(port_value(&entry)?)
}

/// `whisper_words`.
#[pyfunction]
#[pyo3(name = "whisper_words", signature = (entry))]
fn whisper_words_py(py: Python<'_>, entry: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    whisper_words_inner(entry)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn resolve_decoder_inner(ffmpeg: Bound<'_, PyAny>) -> Result<String, String> {
    port::resolve_decoder(port_value(&ffmpeg)?)
}

/// `resolve_decoder`.
#[pyfunction]
#[pyo3(name = "resolve_decoder", signature = (ffmpeg))]
fn resolve_decoder_py(ffmpeg: Bound<'_, PyAny>) -> PyResult<String> {
    resolve_decoder_inner(ffmpeg).map_err(crate::error)
}

fn error_response_inner(
    code: Bound<'_, PyAny>,
    request_id: Option<Bound<'_, PyAny>>,
    identity: Option<Bound<'_, PyAny>>,
    retry_window_ms: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    port::error_response(
        port_value(&code)?,
        optional(request_id)?,
        optional(identity)?,
        optional(retry_window_ms)?,
    )
}

/// `error_response`.
#[pyfunction]
#[pyo3(name = "error_response", signature = (code, request_id=None, identity=None, retry_window_ms=None))]
fn error_response_py(
    py: Python<'_>,
    code: Bound<'_, PyAny>,
    request_id: Option<Bound<'_, PyAny>>,
    identity: Option<Bound<'_, PyAny>>,
    retry_window_ms: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    error_response_inner(code, request_id, identity, retry_window_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn bounded_text_inner(text: Bound<'_, PyAny>) -> Result<String, String> {
    port::bounded_text(port_value(&text)?)
}

/// `bounded_text`.
#[pyfunction]
#[pyo3(name = "bounded_text", signature = (text))]
fn bounded_text_py(text: Bound<'_, PyAny>) -> PyResult<String> {
    bounded_text_inner(text).map_err(crate::error)
}

fn cue_response_inner(
    request_id: Bound<'_, PyAny>,
    identity: Bound<'_, PyAny>,
    position_ms: Bound<'_, PyAny>,
    decoded_pcm: Bound<'_, PyAny>,
    window_ms: Bound<'_, PyAny>,
    segments: Bound<'_, PyAny>,
    word_times: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    port::cue_response(
        port_value(&request_id)?,
        port_value(&identity)?,
        port_value(&position_ms)?,
        port_value(&decoded_pcm)?,
        port_value(&window_ms)?,
        port_value(&segments)?,
        // Absent keeps the frozen default; given takes the object as it is, so
        // the port's truthiness sees what Python's `if` sees (CP166: a set or
        // bytes word_times must not be refused at the boundary).
        match word_times {
            Some(given) => port_value(&given)?,
            None => serde_json::Value::Bool(false),
        },
    )
}

/// `cue_response`.
#[pyfunction]
#[pyo3(name = "cue_response", signature = (request_id, identity, position_ms, decoded_pcm, window_ms, segments, *, word_times=None))]
fn cue_response_py(
    py: Python<'_>,
    request_id: Bound<'_, PyAny>,
    identity: Bound<'_, PyAny>,
    position_ms: Bound<'_, PyAny>,
    decoded_pcm: Bound<'_, PyAny>,
    window_ms: Bound<'_, PyAny>,
    segments: Bound<'_, PyAny>,
    word_times: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    cue_response_inner(
        request_id,
        identity,
        position_ms,
        decoded_pcm,
        window_ms,
        segments,
        word_times,
    )
    .map_err(crate::error)
    .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn startup_error_inner(py: Python<'_>, code: Bound<'_, PyAny>) -> Result<Py<PyAny>, String> {
    let mut stdout = String::new();
    let (ret, failure): (Py<PyAny>, Option<String>) =
        match port::startup_error(port_value(&code)?, &mut stdout) {
            Ok(out) => (
                crate::pyconv::ToPy::into_py(out, py).map_err(|e| e.to_string())?,
                None,
            ),
            Err(e) => (py.None(), Some(e)),
        };
    let after: Vec<Py<PyAny>> = vec![];
    let exception: Py<PyAny> = match failure {
        Some(e) => crate::error(e).into_value(py).into_any(),
        None => py.None(),
    };
    let items = [
        ret,
        pyo3::types::PyList::new(py, after)
            .map_err(|e| e.to_string())?
            .into_any()
            .unbind(),
        pyo3::types::PyString::new(py, &stdout).into_any().unbind(),
        exception,
    ];
    pyo3::types::PyTuple::new(py, items)
        .map(|t| t.into_any().unbind())
        .map_err(|e| e.to_string())
}

/// `startup_error`.
#[pyfunction]
#[pyo3(name = "startup_error", signature = (code))]
fn startup_error_py(py: Python<'_>, code: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    startup_error_inner(py, code).map_err(crate::error)
}
#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::bounded_ms_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::decimal_str_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::u64_str_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::u32_str_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::position_str_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::valid_source_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::parse_identity_argument_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_media_file_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_executable_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_model_dir_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_device_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_backend_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_whisper_cli_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_model_file_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::whisper_entry_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::is_non_speech_marker_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::whisper_word_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::whisper_words_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::resolve_decoder_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::error_response_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::bounded_text_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::cue_response_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::startup_error_py, m)?)?;
    Ok(())
}
