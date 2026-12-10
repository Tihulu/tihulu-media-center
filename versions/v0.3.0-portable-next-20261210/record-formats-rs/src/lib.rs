//! Python bindings for `record_formats.py`: generated from the signatures in `port.rs` by rust-anything.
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

/// Python's argument binding for a ported surface. A parameter with a
/// Python default keeps an absent argument apart from an explicit one, so
/// every parameter is bound by name and the frozen default fills only the
/// absent ones.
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

/// A caller-supplied `moment` for the frozen name decisions: a
/// `datetime.datetime` crosses as the fields the frozen
/// `strftime("%Y%m%dT%H%M%SZ")` reads; a recorded one crosses as the plain
/// dict the harness decodes it to, which has no `strftime` — the original
/// saw exactly that dict.
fn moment_value(obj: &Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let datetime = obj
        .py()
        .import("datetime")
        .and_then(|module| module.getattr("datetime"))
        .map_err(|e: pyo3::PyErr| e.to_string())?;
    let is_datetime = obj
        .is_instance(&datetime)
        .map_err(|e: pyo3::PyErr| e.to_string())?;
    if is_datetime {
        let field = |name: &str| -> Result<i64, String> {
            obj.getattr(name)
                .and_then(|value| value.extract::<i64>())
                .map_err(|e: pyo3::PyErr| e.to_string())
        };
        return Ok(serde_json::json!({"$moment": [
            field("year")?,
            field("month")?,
            field("day")?,
            field("hour")?,
            field("minute")?,
            field("second")?,
        ]}));
    }
    crate::pyconv::FromPy::from_py(obj)
}

fn error(message: String) -> PyErr {
    use pyo3::exceptions as e;
    const ORIGINAL_PACKAGES: &[&str] = &["record_formats"];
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

fn fm_encode_argv_inner(binary: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let binary: serde_json::Value = crate::pyconv::FromPy::from_py(&binary)?;
    let out = port::fm_encode_argv(binary)?;
    Ok(out)
}

/// `fm_encode_argv`.
#[pyfunction]
#[pyo3(name = "fm_encode_argv", signature = (binary))]
fn fm_encode_argv_py(py: Python<'_>, binary: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    fm_encode_argv_inner(binary)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tv_pcm_tap_argv_inner(pcm_fd: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let pcm_fd: serde_json::Value = crate::pyconv::FromPy::from_py(&pcm_fd)?;
    let out = port::tv_pcm_tap_argv(pcm_fd)?;
    Ok(out)
}

/// `tv_pcm_tap_argv`.
#[pyfunction]
#[pyo3(name = "tv_pcm_tap_argv", signature = (pcm_fd))]
fn tv_pcm_tap_argv_py(py: Python<'_>, pcm_fd: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    tv_pcm_tap_argv_inner(pcm_fd)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tv_encode_argv_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::tv_encode_argv(bound[0].clone(), bound[1].clone(), bound[2].clone())?;
    Ok(out)
}

/// `tv_encode_argv`.
#[pyfunction]
#[pyo3(name = "tv_encode_argv", signature = (*args, **kwargs))]
fn tv_encode_argv_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "tv_encode_argv",
        &["binary", "url", "pcm_fd"],
        &[0, 1],
        &[serde_json::json!(null)],
        false,
    )
    .map_err(crate::error)?;
    tv_encode_argv_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn fm_recording_name_inner(
    record: Bound<'_, PyAny>,
    frequency_hz: Bound<'_, PyAny>,
    session: Bound<'_, PyAny>,
    moment: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let record: serde_json::Value = crate::pyconv::FromPy::from_py(&record)?;
    let frequency_hz: serde_json::Value = crate::pyconv::FromPy::from_py(&frequency_hz)?;
    let session: serde_json::Value = crate::pyconv::FromPy::from_py(&session)?;
    let moment: serde_json::Value = moment_value(&moment)?;
    let out = port::fm_recording_name(record, frequency_hz, session, moment)?;
    Ok(out)
}

/// `fm_recording_name`.
#[pyfunction]
#[pyo3(name = "fm_recording_name", signature = (record, frequency_hz, session, moment))]
fn fm_recording_name_py(
    py: Python<'_>,
    record: Bound<'_, PyAny>,
    frequency_hz: Bound<'_, PyAny>,
    session: Bound<'_, PyAny>,
    moment: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    fm_recording_name_inner(record, frequency_hz, session, moment)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tv_recording_name_inner(
    record: Bound<'_, PyAny>,
    channel_id: Bound<'_, PyAny>,
    session: Bound<'_, PyAny>,
    moment: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let record: serde_json::Value = crate::pyconv::FromPy::from_py(&record)?;
    let channel_id: serde_json::Value = crate::pyconv::FromPy::from_py(&channel_id)?;
    let session: serde_json::Value = crate::pyconv::FromPy::from_py(&session)?;
    let moment: serde_json::Value = moment_value(&moment)?;
    let out = port::tv_recording_name(record, channel_id, session, moment)?;
    Ok(out)
}

/// `tv_recording_name`.
#[pyfunction]
#[pyo3(name = "tv_recording_name", signature = (record, channel_id, session, moment))]
fn tv_recording_name_py(
    py: Python<'_>,
    record: Bound<'_, PyAny>,
    channel_id: Bound<'_, PyAny>,
    session: Bound<'_, PyAny>,
    moment: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    tv_recording_name_inner(record, channel_id, session, moment)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn session_prefix_inner(session: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let session: serde_json::Value = crate::pyconv::FromPy::from_py(&session)?;
    let out = port::session_prefix(session)?;
    Ok(out)
}

/// `session_prefix`.
#[pyfunction]
#[pyo3(name = "session_prefix", signature = (session))]
fn session_prefix_py(py: Python<'_>, session: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    session_prefix_inner(session)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn fm_record_flags_allowed_inner(
    record: Bound<'_, PyAny>,
    subtitles: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let record: serde_json::Value = crate::pyconv::FromPy::from_py(&record)?;
    let subtitles: serde_json::Value = crate::pyconv::FromPy::from_py(&subtitles)?;
    let out = port::fm_record_flags_allowed(record, subtitles)?;
    Ok(out)
}

/// `fm_record_flags_allowed`.
#[pyfunction]
#[pyo3(name = "fm_record_flags_allowed", signature = (record, subtitles))]
fn fm_record_flags_allowed_py(
    py: Python<'_>,
    record: Bound<'_, PyAny>,
    subtitles: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    fm_record_flags_allowed_inner(record, subtitles)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tv_record_flags_allowed_inner(
    record: Bound<'_, PyAny>,
    subtitles: Bound<'_, PyAny>,
    upstream_authorized: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let record: serde_json::Value = crate::pyconv::FromPy::from_py(&record)?;
    let subtitles: serde_json::Value = crate::pyconv::FromPy::from_py(&subtitles)?;
    let upstream_authorized: serde_json::Value =
        crate::pyconv::FromPy::from_py(&upstream_authorized)?;
    let out = port::tv_record_flags_allowed(record, subtitles, upstream_authorized)?;
    Ok(out)
}

/// `tv_record_flags_allowed`.
#[pyfunction]
#[pyo3(name = "tv_record_flags_allowed", signature = (record, subtitles, upstream_authorized))]
fn tv_record_flags_allowed_py(
    py: Python<'_>,
    record: Bound<'_, PyAny>,
    subtitles: Bound<'_, PyAny>,
    upstream_authorized: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    tv_record_flags_allowed_inner(record, subtitles, upstream_authorized)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tv_tuner_lease_refusal_inner(
    upstream_authorized: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let upstream_authorized: serde_json::Value =
        crate::pyconv::FromPy::from_py(&upstream_authorized)?;
    let out = port::tv_tuner_lease_refusal(upstream_authorized)?;
    Ok(out)
}

/// `tv_tuner_lease_refusal`.
#[pyfunction]
#[pyo3(name = "tv_tuner_lease_refusal", signature = (upstream_authorized))]
fn tv_tuner_lease_refusal_py(
    py: Python<'_>,
    upstream_authorized: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    tv_tuner_lease_refusal_inner(upstream_authorized)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn fm_encoder_refusal_inner(
    rtl_fm_present: Bound<'_, PyAny>,
    ffmpeg_present: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let rtl_fm_present: serde_json::Value = crate::pyconv::FromPy::from_py(&rtl_fm_present)?;
    let ffmpeg_present: serde_json::Value = crate::pyconv::FromPy::from_py(&ffmpeg_present)?;
    let out = port::fm_encoder_refusal(rtl_fm_present, ffmpeg_present)?;
    Ok(out)
}

/// `fm_encoder_refusal`.
#[pyfunction]
#[pyo3(name = "fm_encoder_refusal", signature = (rtl_fm_present, ffmpeg_present))]
fn fm_encoder_refusal_py(
    py: Python<'_>,
    rtl_fm_present: Bound<'_, PyAny>,
    ffmpeg_present: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    fm_encoder_refusal_inner(rtl_fm_present, ffmpeg_present)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tv_encoder_refusal_inner(ffmpeg_present: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let ffmpeg_present: serde_json::Value = crate::pyconv::FromPy::from_py(&ffmpeg_present)?;
    let out = port::tv_encoder_refusal(ffmpeg_present)?;
    Ok(out)
}

/// `tv_encoder_refusal`.
#[pyfunction]
#[pyo3(name = "tv_encoder_refusal", signature = (ffmpeg_present))]
fn tv_encoder_refusal_py(py: Python<'_>, ffmpeg_present: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    tv_encoder_refusal_inner(ffmpeg_present)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn recording_size_ok_inner(
    recorded_bytes: Bound<'_, PyAny>,
    chunk_length: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let recorded_bytes: serde_json::Value = crate::pyconv::FromPy::from_py(&recorded_bytes)?;
    let chunk_length: serde_json::Value = crate::pyconv::FromPy::from_py(&chunk_length)?;
    let out = port::recording_size_ok(recorded_bytes, chunk_length)?;
    Ok(out)
}

/// `recording_size_ok`.
#[pyfunction]
#[pyo3(name = "recording_size_ok", signature = (recorded_bytes, chunk_length))]
fn recording_size_ok_py(
    py: Python<'_>,
    recorded_bytes: Bound<'_, PyAny>,
    chunk_length: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    recording_size_ok_inner(recorded_bytes, chunk_length)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn fm_record_write_inner(
    recorded_bytes: Bound<'_, PyAny>,
    chunk_length: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let recorded_bytes: serde_json::Value = crate::pyconv::FromPy::from_py(&recorded_bytes)?;
    let chunk_length: serde_json::Value = crate::pyconv::FromPy::from_py(&chunk_length)?;
    let out = port::fm_record_write(recorded_bytes, chunk_length)?;
    Ok(out)
}

/// `fm_record_write`.
#[pyfunction]
#[pyo3(name = "fm_record_write", signature = (recorded_bytes, chunk_length))]
fn fm_record_write_py(
    py: Python<'_>,
    recorded_bytes: Bound<'_, PyAny>,
    chunk_length: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    fm_record_write_inner(recorded_bytes, chunk_length)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tv_record_write_inner(
    recorded_bytes: Bound<'_, PyAny>,
    chunk_length: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let recorded_bytes: serde_json::Value = crate::pyconv::FromPy::from_py(&recorded_bytes)?;
    let chunk_length: serde_json::Value = crate::pyconv::FromPy::from_py(&chunk_length)?;
    let out = port::tv_record_write(recorded_bytes, chunk_length)?;
    Ok(out)
}

/// `tv_record_write`.
#[pyfunction]
#[pyo3(name = "tv_record_write", signature = (recorded_bytes, chunk_length))]
fn tv_record_write_py(
    py: Python<'_>,
    recorded_bytes: Bound<'_, PyAny>,
    chunk_length: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    tv_record_write_inner(recorded_bytes, chunk_length)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn fm_recordings_listed_inner(entries: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let entries: serde_json::Value = crate::pyconv::FromPy::from_py(&entries)?;
    let out = port::fm_recordings_listed(entries)?;
    Ok(out)
}

/// `fm_recordings_listed`.
#[pyfunction]
#[pyo3(name = "fm_recordings_listed", signature = (entries))]
fn fm_recordings_listed_py(py: Python<'_>, entries: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    fm_recordings_listed_inner(entries)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tv_recordings_listed_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::tv_recordings_listed(bound[0].clone(), bound[1].clone())?;
    Ok(out)
}

/// `tv_recordings_listed`.
#[pyfunction]
#[pyo3(name = "tv_recordings_listed", signature = (*args, **kwargs))]
fn tv_recordings_listed_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "tv_recordings_listed",
        &["entries", "archive_exists"],
        &[0],
        &[serde_json::json!(true)],
        false,
    )
    .map_err(crate::error)?;
    tv_recordings_listed_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn fm_recording_allowed_inner(name: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let name: serde_json::Value = crate::pyconv::FromPy::from_py(&name)?;
    let out = port::fm_recording_allowed(name)?;
    Ok(out)
}

/// `fm_recording_allowed`.
#[pyfunction]
#[pyo3(name = "fm_recording_allowed", signature = (name))]
fn fm_recording_allowed_py(py: Python<'_>, name: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    fm_recording_allowed_inner(name)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tv_recording_allowed_inner(name: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let name: serde_json::Value = crate::pyconv::FromPy::from_py(&name)?;
    let out = port::tv_recording_allowed(name)?;
    Ok(out)
}

/// `tv_recording_allowed`.
#[pyfunction]
#[pyo3(name = "tv_recording_allowed", signature = (name))]
fn tv_recording_allowed_py(py: Python<'_>, name: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    tv_recording_allowed_inner(name)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn medium_format_inner(kind: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let kind: serde_json::Value = crate::pyconv::FromPy::from_py(&kind)?;
    let out = port::medium_format(kind)?;
    Ok(out)
}

/// `medium_format`.
#[pyfunction]
#[pyo3(name = "medium_format", signature = (kind))]
fn medium_format_py(py: Python<'_>, kind: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    medium_format_inner(kind)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn medium_backend_inner(kind: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let kind: serde_json::Value = crate::pyconv::FromPy::from_py(&kind)?;
    let out = port::medium_backend(kind)?;
    Ok(out)
}

/// `medium_backend`.
#[pyfunction]
#[pyo3(name = "medium_backend", signature = (kind))]
fn medium_backend_py(py: Python<'_>, kind: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    medium_backend_inner(kind)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn recording_name_guard_inner(
    kind: Bound<'_, PyAny>,
    name: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let kind: serde_json::Value = crate::pyconv::FromPy::from_py(&kind)?;
    let name: serde_json::Value = crate::pyconv::FromPy::from_py(&name)?;
    let out = port::recording_name_guard(kind, name)?;
    Ok(out)
}

/// `recording_name_guard`.
#[pyfunction]
#[pyo3(name = "recording_name_guard", signature = (kind, name))]
fn recording_name_guard_py(
    py: Python<'_>,
    kind: Bound<'_, PyAny>,
    name: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    recording_name_guard_inner(kind, name)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn recording_write_inner(
    kind: Bound<'_, PyAny>,
    recorded_bytes: Bound<'_, PyAny>,
    chunk_length: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let kind: serde_json::Value = crate::pyconv::FromPy::from_py(&kind)?;
    let recorded_bytes: serde_json::Value = crate::pyconv::FromPy::from_py(&recorded_bytes)?;
    let chunk_length: serde_json::Value = crate::pyconv::FromPy::from_py(&chunk_length)?;
    let out = port::recording_write(kind, recorded_bytes, chunk_length)?;
    Ok(out)
}

/// `recording_write`.
#[pyfunction]
#[pyo3(name = "recording_write", signature = (kind, recorded_bytes, chunk_length))]
fn recording_write_py(
    py: Python<'_>,
    kind: Bound<'_, PyAny>,
    recorded_bytes: Bound<'_, PyAny>,
    chunk_length: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    recording_write_inner(kind, recorded_bytes, chunk_length)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn recording_name_inner(
    kind: Bound<'_, PyAny>,
    record: Bound<'_, PyAny>,
    subject: Bound<'_, PyAny>,
    session: Bound<'_, PyAny>,
    moment: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let kind: serde_json::Value = crate::pyconv::FromPy::from_py(&kind)?;
    let record: serde_json::Value = crate::pyconv::FromPy::from_py(&record)?;
    let subject: serde_json::Value = crate::pyconv::FromPy::from_py(&subject)?;
    let session: serde_json::Value = crate::pyconv::FromPy::from_py(&session)?;
    let moment: serde_json::Value = moment_value(&moment)?;
    let out = port::recording_name(kind, record, subject, session, moment)?;
    Ok(out)
}

/// `recording_name`.
#[pyfunction]
#[pyo3(name = "recording_name", signature = (kind, record, subject, session, moment))]
fn recording_name_py(
    py: Python<'_>,
    kind: Bound<'_, PyAny>,
    record: Bound<'_, PyAny>,
    subject: Bound<'_, PyAny>,
    session: Bound<'_, PyAny>,
    moment: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    recording_name_inner(kind, record, subject, session, moment)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn utc_moment_inner(
    year: Bound<'_, PyAny>,
    month: Bound<'_, PyAny>,
    day: Bound<'_, PyAny>,
    hour: Bound<'_, PyAny>,
    minute: Bound<'_, PyAny>,
    second: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let year: serde_json::Value = crate::pyconv::FromPy::from_py(&year)?;
    let month: serde_json::Value = crate::pyconv::FromPy::from_py(&month)?;
    let day: serde_json::Value = crate::pyconv::FromPy::from_py(&day)?;
    let hour: serde_json::Value = crate::pyconv::FromPy::from_py(&hour)?;
    let minute: serde_json::Value = crate::pyconv::FromPy::from_py(&minute)?;
    let second: serde_json::Value = crate::pyconv::FromPy::from_py(&second)?;
    let out = port::utc_moment(year, month, day, hour, minute, second)?;
    Ok(out)
}

/// `utc_moment`.
#[pyfunction]
#[pyo3(name = "utc_moment", signature = (year, month, day, hour, minute, second))]
fn utc_moment_py(
    py: Python<'_>,
    year: Bound<'_, PyAny>,
    month: Bound<'_, PyAny>,
    day: Bound<'_, PyAny>,
    hour: Bound<'_, PyAny>,
    minute: Bound<'_, PyAny>,
    second: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    utc_moment_inner(year, month, day, hour, minute, second)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::fm_encode_argv_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tv_pcm_tap_argv_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tv_encode_argv_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::fm_recording_name_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tv_recording_name_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::session_prefix_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::fm_record_flags_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tv_record_flags_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tv_tuner_lease_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::fm_encoder_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tv_encoder_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::recording_size_ok_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::fm_record_write_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tv_record_write_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::fm_recordings_listed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tv_recordings_listed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::fm_recording_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tv_recording_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::medium_format_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::medium_backend_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::recording_name_guard_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::recording_write_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::recording_name_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::utc_moment_py, m)?)?;
    Ok(())
}
