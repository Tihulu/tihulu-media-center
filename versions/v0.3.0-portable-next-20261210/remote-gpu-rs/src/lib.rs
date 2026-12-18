//! Python bindings for `remote_gpu.py`: generated from the signatures in `port.rs` by rust-anything.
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

/// Python's "and"-joined list of quoted names for a binding error.
fn listed_names(names: &[&str]) -> String {
    let quoted: Vec<String> = names.iter().map(|name| format!("'{}'", name)).collect();
    match quoted.split_last() {
        None => String::new(),
        Some((last, [])) => last.clone(),
        Some((last, head)) => format!("{} and {}", head.join(", "), last),
    }
}

/// Python's argument binding for a ported surface. The recording keeps an
/// absent optional argument apart from an explicit `None`, because the frozen
/// defaults are not `None`'s behaviour (an explicit `None` limit is the unary-
/// minus refusal, an absent one is the frozen 200), so every parameter is
/// bound by name and the frozen default fills only the absent ones.
fn bind_args(
    args: &Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<&Bound<'_, pyo3::types::PyDict>>,
    name: &str,
    params: &[&str],
    required: &[usize],
    defaults: &[serde_json::Value],
    keyword_only: bool,
) -> Result<Vec<serde_json::Value>, String> {
    let mut slots: Vec<Option<serde_json::Value>> = vec![None; params.len()];
    let given = args.len();
    if keyword_only && given > 0 {
        return Err(format!(
            "TypeError: {}() takes 0 positional arguments but {} {} given",
            name,
            given,
            if given == 1 { "was" } else { "were" }
        ));
    }
    if !keyword_only && given > params.len() {
        return Err(format!(
            "TypeError: {}() takes from {} to {} positional arguments but {} {} given",
            name,
            required.len(),
            params.len(),
            given,
            if given == 1 { "was" } else { "were" }
        ));
    }
    for (position, value) in args.iter().enumerate() {
        slots[position] = Some(crate::pyconv::FromPy::from_py(&value)?);
    }
    if let Some(kwargs) = kwargs {
        for (key, value) in kwargs.iter() {
            let key: String = key
                .extract::<String>()
                .map_err(|e: pyo3::PyErr| e.to_string())?;
            let slot = params
                .iter()
                .position(|param| *param == key)
                .ok_or_else(|| {
                    format!(
                        "TypeError: {}() got an unexpected keyword argument '{}'",
                        name, key
                    )
                })?;
            if slots[slot].is_some() {
                return Err(format!(
                    "TypeError: {}() got multiple values for argument '{}'",
                    name, key
                ));
            }
            slots[slot] = Some(crate::pyconv::FromPy::from_py(&value)?);
        }
    }
    let missing: Vec<&str> = required
        .iter()
        .copied()
        .filter(|index| slots[*index].is_none())
        .map(|index| params[index])
        .collect();
    if !missing.is_empty() {
        let kind = if keyword_only {
            "keyword-only"
        } else {
            "positional"
        };
        return Err(format!(
            "TypeError: {}() missing {} required {} argument{}: {}",
            name,
            missing.len(),
            kind,
            if missing.len() == 1 { "" } else { "s" },
            listed_names(&missing)
        ));
    }
    Ok(params
        .iter()
        .enumerate()
        .map(|(index, _)| match slots[index].take() {
            Some(value) => value,
            // Only an optional parameter can be absent, and every optional
            // parameter carries a frozen default.
            None => {
                let required_before = required.iter().filter(|r| **r < index).count();
                defaults[index - required_before].clone()
            }
        })
        .collect())
}

fn error(message: String) -> PyErr {
    // A refusal whose text the port could not spell in a Rust String (it holds
    // a lone surrogate) crosses as the recorder's own marker, and the
    // exception is raised with the str the interpreter would have printed.
    for (prefix, is_runtime) in [
        (port::MARKED_VALUE_ERROR, false),
        (port::MARKED_RUNTIME_ERROR, true),
    ] {
        if let Some(encoded) = message.strip_prefix(prefix)
            && let Ok(value) = serde_json::from_str(encoded)
        {
            return Python::attach(|py| match crate::pyconv::to_py(py, &value) {
                Ok(text) if !is_runtime => pyo3::exceptions::PyValueError::new_err((text,)),
                Ok(text) => pyo3::exceptions::PyRuntimeError::new_err((text,)),
                Err(error) => error,
            });
        }
    }
    use pyo3::exceptions as e;
    const ORIGINAL_PACKAGES: &[&str] = &["remote_gpu"];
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

fn validate_endpoint_inner(value: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let value: serde_json::Value = crate::pyconv::FromPy::from_py(&value)?;
    let out = port::validate_endpoint(value)?;
    Ok(out)
}

/// `validate_endpoint`.
#[pyfunction]
#[pyo3(name = "validate_endpoint", signature = (value))]
fn validate_endpoint_py(py: Python<'_>, value: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    validate_endpoint_inner(value)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn request_route_inner(
    endpoint: Bound<'_, PyAny>,
    payload: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    let endpoint: serde_json::Value = crate::pyconv::FromPy::from_py(&endpoint)?;
    let payload: Option<serde_json::Value> = match &payload {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::request_route(endpoint, payload)?;
    Ok(out)
}

/// `request_route`.
#[pyfunction]
#[pyo3(name = "request_route", signature = (endpoint, payload=None))]
fn request_route_py(
    py: Python<'_>,
    endpoint: Bound<'_, PyAny>,
    payload: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    request_route_inner(endpoint, payload)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn request_headers_inner(token: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let token: serde_json::Value = crate::pyconv::FromPy::from_py(&token)?;
    let out = port::request_headers(token)?;
    Ok(out)
}

/// `request_headers`.
#[pyfunction]
#[pyo3(name = "request_headers", signature = (token))]
fn request_headers_py(py: Python<'_>, token: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    request_headers_inner(token)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn request_body_inner(payload: Option<Bound<'_, PyAny>>) -> Result<serde_json::Value, String> {
    let payload: Option<serde_json::Value> = match &payload {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::request_body(payload)?;
    Ok(out)
}

/// `request_body`.
#[pyfunction]
#[pyo3(name = "request_body", signature = (payload))]
fn request_body_py(py: Python<'_>, payload: Option<Bound<'_, PyAny>>) -> PyResult<Py<PyAny>> {
    request_body_inner(payload)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn request_plan_inner(
    endpoint: Bound<'_, PyAny>,
    token: Bound<'_, PyAny>,
    payload: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    let endpoint: serde_json::Value = crate::pyconv::FromPy::from_py(&endpoint)?;
    let token: serde_json::Value = crate::pyconv::FromPy::from_py(&token)?;
    let payload: Option<serde_json::Value> = match &payload {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::request_plan(endpoint, token, payload)?;
    Ok(out)
}

/// `request_plan`.
#[pyfunction]
#[pyo3(name = "request_plan", signature = (endpoint, token, payload=None))]
fn request_plan_py(
    py: Python<'_>,
    endpoint: Bound<'_, PyAny>,
    token: Bound<'_, PyAny>,
    payload: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    request_plan_inner(endpoint, token, payload)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn transport_statements_inner() -> Result<serde_json::Value, String> {
    let out = port::transport_statements()?;
    Ok(out)
}

/// `transport_statements`.
#[pyfunction]
#[pyo3(name = "transport_statements", signature = ())]
fn transport_statements_py(py: Python<'_>) -> PyResult<Py<PyAny>> {
    transport_statements_inner()
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn classify_response_inner(
    status: Bound<'_, PyAny>,
    body: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let status: serde_json::Value = crate::pyconv::FromPy::from_py(&status)?;
    let body: serde_json::Value = crate::pyconv::FromPy::from_py(&body)?;
    let out = port::classify_response(status, body)?;
    Ok(out)
}

/// `classify_response`.
#[pyfunction]
#[pyo3(name = "classify_response", signature = (status, body))]
fn classify_response_py(
    py: Python<'_>,
    status: Bound<'_, PyAny>,
    body: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    classify_response_inner(status, body)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn health_report_inner(response: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let response: serde_json::Value = crate::pyconv::FromPy::from_py(&response)?;
    let out = port::health_report(response)?;
    Ok(out)
}

/// `health_report`.
#[pyfunction]
#[pyo3(name = "health_report", signature = (response))]
fn health_report_py(py: Python<'_>, response: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    health_report_inner(response)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn validate_pcm_inner(pcm: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let pcm: serde_json::Value = crate::pyconv::FromPy::from_py(&pcm)?;
    let out = port::validate_pcm(pcm)?;
    Ok(out)
}

/// `validate_pcm`.
#[pyfunction]
#[pyo3(name = "validate_pcm", signature = (pcm))]
fn validate_pcm_py(py: Python<'_>, pcm: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    validate_pcm_inner(pcm)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn validate_source_language_inner(language: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let language: serde_json::Value = crate::pyconv::FromPy::from_py(&language)?;
    let out = port::validate_source_language(language)?;
    Ok(out)
}

/// `validate_source_language`.
#[pyfunction]
#[pyo3(name = "validate_source_language", signature = (language))]
fn validate_source_language_py(py: Python<'_>, language: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    validate_source_language_inner(language)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn transcribe_payload_inner(
    pcm: Bound<'_, PyAny>,
    language: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let pcm: serde_json::Value = crate::pyconv::FromPy::from_py(&pcm)?;
    let language: serde_json::Value = crate::pyconv::FromPy::from_py(&language)?;
    let out = port::transcribe_payload(pcm, language)?;
    Ok(out)
}

/// `transcribe_payload`.
#[pyfunction]
#[pyo3(name = "transcribe_payload", signature = (pcm, language))]
fn transcribe_payload_py(
    py: Python<'_>,
    pcm: Bound<'_, PyAny>,
    language: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    transcribe_payload_inner(pcm, language)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn parse_transcription_inner(
    response: Bound<'_, PyAny>,
    language: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let response: serde_json::Value = crate::pyconv::FromPy::from_py(&response)?;
    let language: serde_json::Value = crate::pyconv::FromPy::from_py(&language)?;
    let out = port::parse_transcription(response, language)?;
    Ok(out)
}

/// `parse_transcription`.
#[pyfunction]
#[pyo3(name = "parse_transcription", signature = (response, language))]
fn parse_transcription_py(
    py: Python<'_>,
    response: Bound<'_, PyAny>,
    language: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    parse_transcription_inner(response, language)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn validate_token_inner(token: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let token: serde_json::Value = crate::pyconv::FromPy::from_py(&token)?;
    let out = port::validate_token(token)?;
    Ok(out)
}

/// `validate_token`.
#[pyfunction]
#[pyo3(name = "validate_token", signature = (token))]
fn validate_token_py(py: Python<'_>, token: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    validate_token_inner(token)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn require_private_token_file_inner(
    symlinked: Bound<'_, PyAny>,
    regular: Bound<'_, PyAny>,
    uid: Bound<'_, PyAny>,
    mode: Bound<'_, PyAny>,
    size: Bound<'_, PyAny>,
    current_uid: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let symlinked: serde_json::Value = crate::pyconv::FromPy::from_py(&symlinked)?;
    let regular: serde_json::Value = crate::pyconv::FromPy::from_py(&regular)?;
    let uid: serde_json::Value = crate::pyconv::FromPy::from_py(&uid)?;
    let mode: serde_json::Value = crate::pyconv::FromPy::from_py(&mode)?;
    let size: serde_json::Value = crate::pyconv::FromPy::from_py(&size)?;
    let current_uid: serde_json::Value = crate::pyconv::FromPy::from_py(&current_uid)?;
    let out = port::require_private_token_file(symlinked, regular, uid, mode, size, current_uid)?;
    Ok(out)
}

/// `require_private_token_file`.
#[pyfunction]
#[pyo3(name = "require_private_token_file", signature = (*, symlinked, regular, uid, mode, size, current_uid))]
fn require_private_token_file_py(
    py: Python<'_>,
    symlinked: Bound<'_, PyAny>,
    regular: Bound<'_, PyAny>,
    uid: Bound<'_, PyAny>,
    mode: Bound<'_, PyAny>,
    size: Bound<'_, PyAny>,
    current_uid: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    require_private_token_file_inner(symlinked, regular, uid, mode, size, current_uid)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn token_presence_inner() -> Result<serde_json::Value, String> {
    let out = port::token_presence()?;
    Ok(out)
}

/// `token_presence`.
#[pyfunction]
#[pyo3(name = "token_presence", signature = ())]
fn token_presence_py(py: Python<'_>) -> PyResult<Py<PyAny>> {
    token_presence_inner()
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn authorize_inner(
    authorization: Bound<'_, PyAny>,
    expected_token: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let authorization: serde_json::Value = crate::pyconv::FromPy::from_py(&authorization)?;
    let expected_token: serde_json::Value = crate::pyconv::FromPy::from_py(&expected_token)?;
    let out = port::authorize(authorization, expected_token)?;
    Ok(out)
}

/// `authorize`.
#[pyfunction]
#[pyo3(name = "authorize", signature = (authorization, expected_token))]
fn authorize_py(
    py: Python<'_>,
    authorization: Bound<'_, PyAny>,
    expected_token: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    authorize_inner(authorization, expected_token)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn worker_error_payload_inner(exc: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let exc: serde_json::Value = crate::pyconv::FromPy::from_py(&exc)?;
    let out = port::worker_error_payload(exc)?;
    Ok(out)
}

/// `worker_error_payload`.
#[pyfunction]
#[pyo3(name = "worker_error_payload", signature = (exc))]
fn worker_error_payload_py(py: Python<'_>, exc: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    worker_error_payload_inner(exc)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn worker_request_status_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::worker_request_status(
        bound[0].clone(),
        bound[1].clone(),
        bound[2].clone(),
        bound[3].clone(),
        bound[4].clone(),
        bound[5].clone(),
        match bound[6].clone() {
            serde_json::Value::Null => None,
            value => Some(value),
        },
    )?;
    Ok(out)
}

/// `worker_request_status`.
#[pyfunction]
#[pyo3(name = "worker_request_status", signature = (*args, **kwargs))]
fn worker_request_status_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "worker_request_status",
        &[
            "method",
            "path",
            "authorization",
            "expected_token",
            "size",
            "body",
            "slots",
        ],
        &[0, 1, 2, 3],
        &[
            serde_json::json!("0"),
            serde_json::json!({"$bytes": []}),
            serde_json::Value::Null,
        ],
        true,
    )
    .map_err(crate::error)?;
    worker_request_status_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn worker_health_payload_inner(
    cuda_installed: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let cuda_installed: serde_json::Value = crate::pyconv::FromPy::from_py(&cuda_installed)?;
    let out = port::worker_health_payload(cuda_installed)?;
    Ok(out)
}

/// `worker_health_payload`.
#[pyfunction]
#[pyo3(name = "worker_health_payload", signature = (cuda_installed))]
fn worker_health_payload_py(
    py: Python<'_>,
    cuda_installed: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    worker_health_payload_inner(cuda_installed)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn worker_result_payload_inner(result: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let result: serde_json::Value = crate::pyconv::FromPy::from_py(&result)?;
    let out = port::worker_result_payload(result)?;
    Ok(out)
}

/// `worker_result_payload`.
#[pyfunction]
#[pyo3(name = "worker_result_payload", signature = (result))]
fn worker_result_payload_py(py: Python<'_>, result: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    worker_result_payload_inner(result)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn worker_defaults_inner() -> Result<serde_json::Value, String> {
    let out = port::worker_defaults()?;
    Ok(out)
}

/// `worker_defaults`.
#[pyfunction]
#[pyo3(name = "worker_defaults", signature = ())]
fn worker_defaults_py(py: Python<'_>) -> PyResult<Py<PyAny>> {
    worker_defaults_inner()
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn validate_worker_port_inner(port: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let port: serde_json::Value = crate::pyconv::FromPy::from_py(&port)?;
    let out = port::validate_worker_port(port)?;
    Ok(out)
}

/// `validate_worker_port`.
#[pyfunction]
#[pyo3(name = "validate_worker_port", signature = (port))]
fn validate_worker_port_py(py: Python<'_>, port: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    validate_worker_port_inner(port)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn require_worker_tls_files_inner(
    symlinked: Bound<'_, PyAny>,
    regular: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let symlinked: serde_json::Value = crate::pyconv::FromPy::from_py(&symlinked)?;
    let regular: serde_json::Value = crate::pyconv::FromPy::from_py(&regular)?;
    let out = port::require_worker_tls_files(symlinked, regular)?;
    Ok(out)
}

/// `require_worker_tls_files`.
#[pyfunction]
#[pyo3(name = "require_worker_tls_files", signature = (*, symlinked, regular))]
fn require_worker_tls_files_py(
    py: Python<'_>,
    symlinked: Bound<'_, PyAny>,
    regular: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    require_worker_tls_files_inner(symlinked, regular)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn require_worker_token_inner(expected: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let expected: serde_json::Value = crate::pyconv::FromPy::from_py(&expected)?;
    let out = port::require_worker_token(expected)?;
    Ok(out)
}

/// `require_worker_token`.
#[pyfunction]
#[pyo3(name = "require_worker_token", signature = (expected))]
fn require_worker_token_py(py: Python<'_>, expected: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    require_worker_token_inner(expected)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn requested_backend_choice_inner(
    bound: Vec<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    let out = port::requested_backend_choice(bound[0].clone(), bound[1].clone())?;
    Ok(out)
}

/// `requested_backend_choice`.
#[pyfunction]
#[pyo3(name = "requested_backend_choice", signature = (*args, **kwargs))]
fn requested_backend_choice_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "requested_backend_choice",
        &["language", "requested_backend"],
        &[0],
        &[serde_json::json!("auto")],
        false,
    )
    .map_err(crate::error)?;
    requested_backend_choice_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn validate_remote_settings_inner(values: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let values: serde_json::Value = crate::pyconv::FromPy::from_py(&values)?;
    let out = port::validate_remote_settings(values)?;
    Ok(out)
}

/// `validate_remote_settings`.
#[pyfunction]
#[pyo3(name = "validate_remote_settings", signature = (values))]
fn validate_remote_settings_py(py: Python<'_>, values: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    validate_remote_settings_inner(values)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_endpoint_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::request_route_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::request_headers_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::request_body_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::request_plan_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::transport_statements_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::classify_response_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::health_report_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_pcm_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_source_language_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::transcribe_payload_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::parse_transcription_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_token_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::require_private_token_file_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::token_presence_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::authorize_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::worker_error_payload_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::worker_request_status_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::worker_health_payload_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::worker_result_payload_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::worker_defaults_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_worker_port_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::require_worker_tls_files_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::require_worker_token_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::requested_backend_choice_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_remote_settings_py, m)?)?;
    Ok(())
}
