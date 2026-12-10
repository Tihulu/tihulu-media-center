//! Python bindings for `record_ai_subtitles.py`: generated from the signatures in `port.rs` by rust-anything.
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
/// defaults are not `None`'s behaviour (a `None` format is refused, a `None`
/// clock separator stringifies), so every parameter is bound by name and the
/// frozen default fills only the absent ones.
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
            // parameter carries a frozen default, in parameter order.
            None => {
                let required_before = required.iter().filter(|r| **r < index).count();
                defaults[index - required_before].clone()
            }
        })
        .collect())
}

fn error(message: String) -> PyErr {
    use pyo3::exceptions as e;
    const ORIGINAL_PACKAGES: &[&str] = &["record_ai_subtitles"];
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

mod py_str {
    use pyo3::prelude::*;
    use pyo3::types::PyString;

    fn lone(obj: &Bound<'_, PyAny>) -> bool {
        obj.is_instance_of::<PyString>() && obj.extract::<String>().is_err()
    }

    fn refused(name: &str) -> PyErr {
        pyo3::exceptions::PyTypeError::new_err(format!(
            "argument '{name}': str holds a lone surrogate, which a Rust String cannot hold"
        ))
    }

    #[allow(dead_code)]
    fn one(obj: &Bound<'_, PyAny>, name: &str) -> PyResult<String> {
        obj.extract::<String>()
            .map_err(|e| if lone(obj) { refused(name) } else { e })
    }

    #[allow(dead_code)]
    fn optional(obj: &Bound<'_, PyAny>, name: &str) -> PyResult<Option<String>> {
        if obj.is_none() {
            Ok(None)
        } else {
            one(obj, name).map(Some)
        }
    }

    #[allow(dead_code)]
    fn list(obj: &Bound<'_, PyAny>, name: &str) -> PyResult<Vec<String>> {
        obj.extract::<Vec<String>>().map_err(|e| {
            let holds_lone = !obj.is_instance_of::<PyString>()
                && obj
                    .try_iter()
                    .is_ok_and(|items| items.flatten().any(|x| lone(&x)));
            if holds_lone { refused(name) } else { e }
        })
    }

    #[allow(dead_code)]
    pub fn one_fmt(obj: &Bound<'_, PyAny>) -> PyResult<String> {
        one(obj, "fmt")
    }

    #[allow(dead_code)]
    pub fn one_separator(obj: &Bound<'_, PyAny>) -> PyResult<String> {
        one(obj, "separator")
    }
}

fn decode_audio_command_inner(
    ffmpeg: Bound<'_, PyAny>,
    file: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let ffmpeg: serde_json::Value = crate::pyconv::FromPy::from_py(&ffmpeg)?;
    let file: serde_json::Value = crate::pyconv::FromPy::from_py(&file)?;
    let out = port::decode_audio_command(ffmpeg, file)?;
    Ok(out)
}

/// `decode_audio_command`.
#[pyfunction]
#[pyo3(name = "decode_audio_command", signature = (ffmpeg, file))]
fn decode_audio_command_py(
    py: Python<'_>,
    ffmpeg: Bound<'_, PyAny>,
    file: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    decode_audio_command_inner(ffmpeg, file)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn effective_max_seconds_inner(requested: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let requested: serde_json::Value = crate::pyconv::FromPy::from_py(&requested)?;
    let out = port::effective_max_seconds(requested)?;
    Ok(out)
}

/// `effective_max_seconds`.
#[pyfunction]
#[pyo3(name = "effective_max_seconds", signature = (requested))]
fn effective_max_seconds_py(py: Python<'_>, requested: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    effective_max_seconds_inner(requested)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn within_time_budget_inner(
    elapsed: Bound<'_, PyAny>,
    max_seconds: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let elapsed: serde_json::Value = crate::pyconv::FromPy::from_py(&elapsed)?;
    let max_seconds: serde_json::Value = crate::pyconv::FromPy::from_py(&max_seconds)?;
    let out = port::within_time_budget(elapsed, max_seconds)?;
    Ok(out)
}

/// `within_time_budget`.
#[pyfunction]
#[pyo3(name = "within_time_budget", signature = (elapsed, max_seconds))]
fn within_time_budget_py(
    py: Python<'_>,
    elapsed: Bound<'_, PyAny>,
    max_seconds: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    within_time_budget_inner(elapsed, max_seconds)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn time_limit_reached_inner(
    elapsed: Bound<'_, PyAny>,
    max_seconds: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let elapsed: serde_json::Value = crate::pyconv::FromPy::from_py(&elapsed)?;
    let max_seconds: serde_json::Value = crate::pyconv::FromPy::from_py(&max_seconds)?;
    let out = port::time_limit_reached(elapsed, max_seconds)?;
    Ok(out)
}

/// `time_limit_reached`.
#[pyfunction]
#[pyo3(name = "time_limit_reached", signature = (elapsed, max_seconds))]
fn time_limit_reached_py(
    py: Python<'_>,
    elapsed: Bound<'_, PyAny>,
    max_seconds: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    time_limit_reached_inner(elapsed, max_seconds)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn window_duration_inner(pcm_length: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let pcm_length: serde_json::Value = crate::pyconv::FromPy::from_py(&pcm_length)?;
    let out = port::window_duration(pcm_length)?;
    Ok(out)
}

/// `window_duration`.
#[pyfunction]
#[pyo3(name = "window_duration", signature = (pcm_length))]
fn window_duration_py(py: Python<'_>, pcm_length: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    window_duration_inner(pcm_length)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn window_accepted_inner(duration: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let duration: serde_json::Value = crate::pyconv::FromPy::from_py(&duration)?;
    let out = port::window_accepted(duration)?;
    Ok(out)
}

/// `window_accepted`.
#[pyfunction]
#[pyo3(name = "window_accepted", signature = (duration))]
fn window_accepted_py(py: Python<'_>, duration: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    window_accepted_inner(duration)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn segment_end_inner(
    elapsed: Bound<'_, PyAny>,
    duration: Bound<'_, PyAny>,
    max_seconds: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let elapsed: serde_json::Value = crate::pyconv::FromPy::from_py(&elapsed)?;
    let duration: serde_json::Value = crate::pyconv::FromPy::from_py(&duration)?;
    let max_seconds: serde_json::Value = crate::pyconv::FromPy::from_py(&max_seconds)?;
    let out = port::segment_end(elapsed, duration, max_seconds)?;
    Ok(out)
}

/// `segment_end`.
#[pyfunction]
#[pyo3(name = "segment_end", signature = (elapsed, duration, max_seconds))]
fn segment_end_py(
    py: Python<'_>,
    elapsed: Bound<'_, PyAny>,
    duration: Bound<'_, PyAny>,
    max_seconds: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    segment_end_inner(elapsed, duration, max_seconds)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn seconds_processed_inner(elapsed: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let elapsed: serde_json::Value = crate::pyconv::FromPy::from_py(&elapsed)?;
    let out = port::seconds_processed(elapsed)?;
    Ok(out)
}

/// `seconds_processed`.
#[pyfunction]
#[pyo3(name = "seconds_processed", signature = (elapsed))]
fn seconds_processed_py(py: Python<'_>, elapsed: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    seconds_processed_inner(elapsed)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn language_validated_inner(
    language: Bound<'_, PyAny>,
    language_known: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let language: serde_json::Value = crate::pyconv::FromPy::from_py(&language)?;
    let language_known: serde_json::Value = crate::pyconv::FromPy::from_py(&language_known)?;
    let out = port::language_validated(language, language_known)?;
    Ok(out)
}

/// `language_validated`.
#[pyfunction]
#[pyo3(name = "language_validated", signature = (language, language_known))]
fn language_validated_py(
    py: Python<'_>,
    language: Bound<'_, PyAny>,
    language_known: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    language_validated_inner(language, language_known)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn target_language_validated_inner(
    target_language: Bound<'_, PyAny>,
    target_known: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let target_language: serde_json::Value = crate::pyconv::FromPy::from_py(&target_language)?;
    let target_known: serde_json::Value = crate::pyconv::FromPy::from_py(&target_known)?;
    let out = port::target_language_validated(target_language, target_known)?;
    Ok(out)
}

/// `target_language_validated`.
#[pyfunction]
#[pyo3(name = "target_language_validated", signature = (target_language, target_known))]
fn target_language_validated_py(
    py: Python<'_>,
    target_language: Bound<'_, PyAny>,
    target_known: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    target_language_validated_inner(target_language, target_known)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn medium_allowed_inner(medium: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let medium: serde_json::Value = crate::pyconv::FromPy::from_py(&medium)?;
    let out = port::medium_allowed(medium)?;
    Ok(out)
}

/// `medium_allowed`.
#[pyfunction]
#[pyo3(name = "medium_allowed", signature = (medium))]
fn medium_allowed_py(py: Python<'_>, medium: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    medium_allowed_inner(medium)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn filename_allowed_inner(filename: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let filename: serde_json::Value = crate::pyconv::FromPy::from_py(&filename)?;
    let out = port::filename_allowed(filename)?;
    Ok(out)
}

/// `filename_allowed`.
#[pyfunction]
#[pyo3(name = "filename_allowed", signature = (filename))]
fn filename_allowed_py(py: Python<'_>, filename: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    filename_allowed_inner(filename)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn input_size_allowed_inner(size: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let size: serde_json::Value = crate::pyconv::FromPy::from_py(&size)?;
    let out = port::input_size_allowed(size)?;
    Ok(out)
}

/// `input_size_allowed`.
#[pyfunction]
#[pyo3(name = "input_size_allowed", signature = (size))]
fn input_size_allowed_py(py: Python<'_>, size: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    input_size_allowed_inner(size)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn lookup_recording_inner(
    medium: Bound<'_, PyAny>,
    name: Bound<'_, PyAny>,
    radio_recording: Option<Bound<'_, PyAny>>,
    tv_recording: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    let medium: serde_json::Value = crate::pyconv::FromPy::from_py(&medium)?;
    let name: serde_json::Value = crate::pyconv::FromPy::from_py(&name)?;
    let radio_recording: Option<serde_json::Value> = match &radio_recording {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let tv_recording: Option<serde_json::Value> = match &tv_recording {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::lookup_recording(medium, name, radio_recording, tv_recording)?;
    Ok(out)
}

/// `lookup_recording`.
#[pyfunction]
#[pyo3(name = "lookup_recording", signature = (medium, name, radio_recording, tv_recording))]
fn lookup_recording_py(
    py: Python<'_>,
    medium: Bound<'_, PyAny>,
    name: Bound<'_, PyAny>,
    radio_recording: Option<Bound<'_, PyAny>>,
    tv_recording: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    lookup_recording_inner(medium, name, radio_recording, tv_recording)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn recording_usable_inner(
    file: Bound<'_, PyAny>,
    file_is_file: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let file: serde_json::Value = crate::pyconv::FromPy::from_py(&file)?;
    let file_is_file: serde_json::Value = crate::pyconv::FromPy::from_py(&file_is_file)?;
    let out = port::recording_usable(file, file_is_file)?;
    Ok(out)
}

/// `recording_usable`.
#[pyfunction]
#[pyo3(name = "recording_usable", signature = (file, file_is_file))]
fn recording_usable_py(
    py: Python<'_>,
    file: Bound<'_, PyAny>,
    file_is_file: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    recording_usable_inner(file, file_is_file)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

/// A keyword argument with a Python default: an omitted argument becomes the
/// default value, an explicit ``None`` stays null, exactly like the frozen code.
#[allow(dead_code)]
fn opt_val(
    value: &Option<Bound<'_, PyAny>>,
    default: serde_json::Value,
) -> Result<serde_json::Value, String> {
    match value {
        None => Ok(default),
        Some(v) => crate::pyconv::FromPy::from_py(v),
    }
}

fn start_gate_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::start_gate(
        bound[0].clone(),
        bound[1].clone(),
        bound[2].clone(),
        bound[3].clone(),
        bound[4].clone(),
        bound[5].clone(),
        bound[6].clone(),
        bound[7].clone(),
        bound[8].clone(),
        bound[9].clone(),
        bound[10].clone(),
    )?;
    Ok(out)
}

/// `start_gate`.
#[pyfunction]
#[pyo3(name = "start_gate", signature = (*args, **kwargs))]
fn start_gate_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "start_gate",
        &[
            "language_known",
            "target_known",
            "medium",
            "filename",
            "file_is_file",
            "input_bytes",
            "ffmpeg_present",
            "selection",
            "job_active",
            "radio_recording",
            "tv_recording",
        ],
        &[2, 3],
        &[
            serde_json::json!(true),
            serde_json::json!(true),
            serde_json::json!(true),
            serde_json::json!(0),
            serde_json::json!(true),
            serde_json::Value::Null,
            serde_json::json!(false),
            serde_json::Value::Null,
            serde_json::Value::Null,
        ],
        true,
    )
    .map_err(crate::error)?;
    start_gate_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn transcript_accepted_inner(text: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let text: serde_json::Value = crate::pyconv::FromPy::from_py(&text)?;
    let out = port::transcript_accepted(text)?;
    Ok(out)
}

/// `transcript_accepted`.
#[pyfunction]
#[pyo3(name = "transcript_accepted", signature = (text))]
fn transcript_accepted_py(py: Python<'_>, text: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    transcript_accepted_inner(text)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn translation_target_inner(
    target: Bound<'_, PyAny>,
    translated: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let target: serde_json::Value = crate::pyconv::FromPy::from_py(&target)?;
    let translated: serde_json::Value = crate::pyconv::FromPy::from_py(&translated)?;
    let out = port::translation_target(target, translated)?;
    Ok(out)
}

/// `translation_target`.
#[pyfunction]
#[pyo3(name = "translation_target", signature = (target, translated))]
fn translation_target_py(
    py: Python<'_>,
    target: Bound<'_, PyAny>,
    translated: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    translation_target_inner(target, translated)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn saved_recording_source_id_inner(
    filename: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let filename: serde_json::Value = crate::pyconv::FromPy::from_py(&filename)?;
    let out = port::saved_recording_source_id(filename)?;
    Ok(out)
}

/// `saved_recording_source_id`.
#[pyfunction]
#[pyo3(name = "saved_recording_source_id", signature = (filename))]
fn saved_recording_source_id_py(py: Python<'_>, filename: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    saved_recording_source_id_inner(filename)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn translation_error_note_inner(exc: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let exc: serde_json::Value = crate::pyconv::FromPy::from_py(&exc)?;
    let out = port::translation_error_note(exc)?;
    Ok(out)
}

/// `translation_error_note`.
#[pyfunction]
#[pyo3(name = "translation_error_note", signature = (exc))]
fn translation_error_note_py(py: Python<'_>, exc: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    translation_error_note_inner(exc)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn final_job_status_inner(
    stopped: Bound<'_, PyAny>,
    elapsed: Bound<'_, PyAny>,
    max_seconds: Bound<'_, PyAny>,
    decoder_returncode: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    let stopped: serde_json::Value = crate::pyconv::FromPy::from_py(&stopped)?;
    let elapsed: serde_json::Value = crate::pyconv::FromPy::from_py(&elapsed)?;
    let max_seconds: serde_json::Value = crate::pyconv::FromPy::from_py(&max_seconds)?;
    let decoder_returncode: Option<serde_json::Value> = match &decoder_returncode {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::final_job_status(stopped, elapsed, max_seconds, decoder_returncode)?;
    Ok(out)
}

/// `final_job_status`.
#[pyfunction]
#[pyo3(name = "final_job_status", signature = (stopped, elapsed, max_seconds, decoder_returncode))]
fn final_job_status_py(
    py: Python<'_>,
    stopped: Bound<'_, PyAny>,
    elapsed: Bound<'_, PyAny>,
    max_seconds: Bound<'_, PyAny>,
    decoder_returncode: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    final_job_status_inner(stopped, elapsed, max_seconds, decoder_returncode)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn initial_state_inner() -> Result<serde_json::Value, String> {
    let out = port::initial_state()?;
    Ok(out)
}

/// `initial_state`.
#[pyfunction]
#[pyo3(name = "initial_state", signature = ())]
fn initial_state_py(py: Python<'_>) -> PyResult<Py<PyAny>> {
    initial_state_inner()
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn running_state_inner(
    session: Bound<'_, PyAny>,
    medium: Bound<'_, PyAny>,
    filename: Bound<'_, PyAny>,
    selection: Bound<'_, PyAny>,
    language: Bound<'_, PyAny>,
    target: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let session: serde_json::Value = crate::pyconv::FromPy::from_py(&session)?;
    let medium: serde_json::Value = crate::pyconv::FromPy::from_py(&medium)?;
    let filename: serde_json::Value = crate::pyconv::FromPy::from_py(&filename)?;
    let selection: serde_json::Value = crate::pyconv::FromPy::from_py(&selection)?;
    let language: serde_json::Value = crate::pyconv::FromPy::from_py(&language)?;
    let target: serde_json::Value = crate::pyconv::FromPy::from_py(&target)?;
    let out = port::running_state(session, medium, filename, selection, language, target)?;
    Ok(out)
}

/// `running_state`.
#[pyfunction]
#[pyo3(name = "running_state", signature = (session, medium, filename, selection, language, target))]
fn running_state_py(
    py: Python<'_>,
    session: Bound<'_, PyAny>,
    medium: Bound<'_, PyAny>,
    filename: Bound<'_, PyAny>,
    selection: Bound<'_, PyAny>,
    language: Bound<'_, PyAny>,
    target: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    running_state_inner(session, medium, filename, selection, language, target)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn caption_session_allowed_inner(session: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let session: serde_json::Value = crate::pyconv::FromPy::from_py(&session)?;
    let out = port::caption_session_allowed(session)?;
    Ok(out)
}

/// `caption_session_allowed`.
#[pyfunction]
#[pyo3(name = "caption_session_allowed", signature = (session))]
fn caption_session_allowed_py(py: Python<'_>, session: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    caption_session_allowed_inner(session)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn caption_medium_allowed_inner(medium: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let medium: serde_json::Value = crate::pyconv::FromPy::from_py(&medium)?;
    let out = port::caption_medium_allowed(medium)?;
    Ok(out)
}

/// `caption_medium_allowed`.
#[pyfunction]
#[pyo3(name = "caption_medium_allowed", signature = (medium))]
fn caption_medium_allowed_py(py: Python<'_>, medium: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    caption_medium_allowed_inner(medium)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn caption_language_allowed_inner(
    language: Bound<'_, PyAny>,
    target: Bound<'_, PyAny>,
    language_known: Bound<'_, PyAny>,
    target_known: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let language: serde_json::Value = crate::pyconv::FromPy::from_py(&language)?;
    let target: serde_json::Value = crate::pyconv::FromPy::from_py(&target)?;
    let language_known: serde_json::Value = crate::pyconv::FromPy::from_py(&language_known)?;
    let target_known: serde_json::Value = crate::pyconv::FromPy::from_py(&target_known)?;
    let out = port::caption_language_allowed(language, target, language_known, target_known)?;
    Ok(out)
}

/// `caption_language_allowed`.
#[pyfunction]
#[pyo3(name = "caption_language_allowed", signature = (language, target, language_known, target_known))]
fn caption_language_allowed_py(
    py: Python<'_>,
    language: Bound<'_, PyAny>,
    target: Bound<'_, PyAny>,
    language_known: Bound<'_, PyAny>,
    target_known: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    caption_language_allowed_inner(language, target, language_known, target_known)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn caption_timing_allowed_inner(
    start: Bound<'_, PyAny>,
    end: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let start: serde_json::Value = crate::pyconv::FromPy::from_py(&start)?;
    let end: serde_json::Value = crate::pyconv::FromPy::from_py(&end)?;
    let out = port::caption_timing_allowed(start, end)?;
    Ok(out)
}

/// `caption_timing_allowed`.
#[pyfunction]
#[pyo3(name = "caption_timing_allowed", signature = (start, end))]
fn caption_timing_allowed_py(
    py: Python<'_>,
    start: Bound<'_, PyAny>,
    end: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    caption_timing_allowed_inner(start, end)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn caption_guard_inner(
    session: Bound<'_, PyAny>,
    medium: Bound<'_, PyAny>,
    language: Bound<'_, PyAny>,
    target: Bound<'_, PyAny>,
    start: Bound<'_, PyAny>,
    end: Bound<'_, PyAny>,
    language_known: Bound<'_, PyAny>,
    target_known: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let session: serde_json::Value = crate::pyconv::FromPy::from_py(&session)?;
    let medium: serde_json::Value = crate::pyconv::FromPy::from_py(&medium)?;
    let language: serde_json::Value = crate::pyconv::FromPy::from_py(&language)?;
    let target: serde_json::Value = crate::pyconv::FromPy::from_py(&target)?;
    let start: serde_json::Value = crate::pyconv::FromPy::from_py(&start)?;
    let end: serde_json::Value = crate::pyconv::FromPy::from_py(&end)?;
    let language_known: serde_json::Value = crate::pyconv::FromPy::from_py(&language_known)?;
    let target_known: serde_json::Value = crate::pyconv::FromPy::from_py(&target_known)?;
    let out = port::caption_guard(
        session,
        medium,
        language,
        target,
        start,
        end,
        language_known,
        target_known,
    )?;
    Ok(out)
}

/// `caption_guard`.
#[pyfunction]
#[pyo3(name = "caption_guard", signature = (session, medium, language, target, start, end, language_known, target_known))]
fn caption_guard_py(
    py: Python<'_>,
    session: Bound<'_, PyAny>,
    medium: Bound<'_, PyAny>,
    language: Bound<'_, PyAny>,
    target: Bound<'_, PyAny>,
    start: Bound<'_, PyAny>,
    end: Bound<'_, PyAny>,
    language_known: Bound<'_, PyAny>,
    target_known: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    caption_guard_inner(
        session,
        medium,
        language,
        target,
        start,
        end,
        language_known,
        target_known,
    )
    .map_err(crate::error)
    .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn later_translation_refusal_inner(
    original_language: Bound<'_, PyAny>,
    language_known: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let original_language: serde_json::Value = crate::pyconv::FromPy::from_py(&original_language)?;
    let language_known: serde_json::Value = crate::pyconv::FromPy::from_py(&language_known)?;
    let out = port::later_translation_refusal(original_language, language_known)?;
    Ok(out)
}

/// `later_translation_refusal`.
#[pyfunction]
#[pyo3(name = "later_translation_refusal", signature = (original_language, language_known))]
fn later_translation_refusal_py(
    py: Python<'_>,
    original_language: Bound<'_, PyAny>,
    language_known: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    later_translation_refusal_inner(original_language, language_known)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn translation_engine_label_inner(
    target: Bound<'_, PyAny>,
    original: Bound<'_, PyAny>,
    backend: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let target: serde_json::Value = crate::pyconv::FromPy::from_py(&target)?;
    let original: serde_json::Value = crate::pyconv::FromPy::from_py(&original)?;
    let backend: serde_json::Value = crate::pyconv::FromPy::from_py(&backend)?;
    let out = port::translation_engine_label(target, original, backend)?;
    Ok(out)
}

/// `translation_engine_label`.
#[pyfunction]
#[pyo3(name = "translation_engine_label", signature = (target, original, backend))]
fn translation_engine_label_py(
    py: Python<'_>,
    target: Bound<'_, PyAny>,
    original: Bound<'_, PyAny>,
    backend: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    translation_engine_label_inner(target, original, backend)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn export_format_allowed_inner(fmt: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let fmt: serde_json::Value = crate::pyconv::FromPy::from_py(&fmt)?;
    let out = port::export_format_allowed(fmt)?;
    Ok(out)
}

/// `export_format_allowed`.
#[pyfunction]
#[pyo3(name = "export_format_allowed", signature = (fmt))]
fn export_format_allowed_py(py: Python<'_>, fmt: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    export_format_allowed_inner(fmt)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn subtitle_clock_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::subtitle_clock(bound[0].clone(), bound[1].clone())?;
    Ok(out)
}

/// `subtitle_clock`.
#[pyfunction]
#[pyo3(name = "subtitle_clock", signature = (*args, **kwargs))]
fn subtitle_clock_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "subtitle_clock",
        &["seconds", "separator"],
        &[0],
        &[serde_json::json!(",")],
        false,
    )
    .map_err(crate::error)?;
    subtitle_clock_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn cue_separator_inner(fmt: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let fmt: serde_json::Value = crate::pyconv::FromPy::from_py(&fmt)?;
    let out = port::cue_separator(fmt)?;
    Ok(out)
}

/// `cue_separator`.
#[pyfunction]
#[pyo3(name = "cue_separator", signature = (fmt))]
fn cue_separator_py(py: Python<'_>, fmt: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    cue_separator_inner(fmt)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn subtitle_content_inner(
    row: Bound<'_, PyAny>,
    translated: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let row: serde_json::Value = crate::pyconv::FromPy::from_py(&row)?;
    let translated: serde_json::Value = crate::pyconv::FromPy::from_py(&translated)?;
    let out = port::subtitle_content(row, translated)?;
    Ok(out)
}

/// `subtitle_content`.
#[pyfunction]
#[pyo3(name = "subtitle_content", signature = (row, translated))]
fn subtitle_content_py(
    py: Python<'_>,
    row: Bound<'_, PyAny>,
    translated: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    subtitle_content_inner(row, translated)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn subtitle_line_text_inner(content: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let content: serde_json::Value = crate::pyconv::FromPy::from_py(&content)?;
    let out = port::subtitle_line_text(content)?;
    Ok(out)
}

/// `subtitle_line_text`.
#[pyfunction]
#[pyo3(name = "subtitle_line_text", signature = (content))]
fn subtitle_line_text_py(py: Python<'_>, content: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    subtitle_line_text_inner(content)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn subtitle_export_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::subtitle_export(bound[0].clone(), bound[1].clone(), bound[2].clone())?;
    Ok(out)
}

/// `subtitle_export`.
#[pyfunction]
#[pyo3(name = "subtitle_export", signature = (*args, **kwargs))]
fn subtitle_export_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "subtitle_export",
        &["items", "fmt", "translated"],
        &[0],
        &[serde_json::json!("srt"), serde_json::json!(false)],
        false,
    )
    .map_err(crate::error)?;
    subtitle_export_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::decode_audio_command_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::effective_max_seconds_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::within_time_budget_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::time_limit_reached_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::window_duration_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::window_accepted_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::segment_end_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::seconds_processed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::language_validated_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::target_language_validated_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::medium_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::filename_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::input_size_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::lookup_recording_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::recording_usable_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::start_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::transcript_accepted_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::translation_target_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::saved_recording_source_id_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::translation_error_note_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::final_job_status_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::initial_state_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::running_state_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::caption_session_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::caption_medium_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::caption_language_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::caption_timing_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::caption_guard_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::later_translation_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::translation_engine_label_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::export_format_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::subtitle_clock_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::cue_separator_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::subtitle_content_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::subtitle_line_text_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::subtitle_export_py, m)?)?;
    Ok(())
}
