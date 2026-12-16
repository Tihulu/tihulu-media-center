//! Python bindings for `tv_tune.py`: generated from the signatures in `port.rs` by rust-anything.
//! Regenerate with `rust-anything refresh` after changing them.

#![allow(clippy::too_many_arguments)]
// Without the module (a front door links the crate as a plain library) nothing calls these.
#![cfg_attr(not(feature = "python-module"), allow(dead_code, unused_imports))]

use pyo3::prelude::*;
use serde_json::json;

pub mod js;
pub mod port;
pub mod pyconv;
pub mod pynum;

#[allow(unused_imports)]
use pynum::Num;

/// Python's "and"-joined list of quoted names for a binding error: the
/// interpreter spells three or more with the comma before the "and" too.
pub(crate) fn listed_names(names: &[&str]) -> String {
    let quoted: Vec<String> = names.iter().map(|name| format!("'{}'", name)).collect();
    match quoted.split_last() {
        None => String::new(),
        Some((last, [])) => last.clone(),
        Some((last, head)) => {
            if head.len() == 1 {
                format!("{} and {}", head.join(", "), last)
            } else {
                format!("{}, and {}", head.join(", "), last)
            }
        }
    }
}

/// Python's argument binding for a ported surface. The recording keeps an
/// absent optional argument apart from an explicit `None`, because the frozen
/// defaults are not `None`'s behaviour, so every parameter is bound by name
/// and the frozen default fills only the absent ones. `keyword_only` names
/// the parameters that stand after the frozen `*`: they are bound by name
/// only, exactly as the interpreter binds them.
fn bind_args(
    args: &Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<&Bound<'_, pyo3::types::PyDict>>,
    name: &str,
    params: &[&str],
    required: &[usize],
    defaults: &[serde_json::Value],
    keyword_only: &[usize],
) -> Result<Vec<serde_json::Value>, String> {
    let mut slots: Vec<Option<serde_json::Value>> = vec![None; params.len()];
    let given = args.len();
    let given_word = if given == 1 { "was" } else { "were" };
    // The interpreter's own positional capacity: every parameter that is not
    // keyword-only, and how many of those are required.
    let positional = params.len() - keyword_only.len();
    let required_positional = required
        .iter()
        .filter(|index| !keyword_only.contains(index))
        .count();
    if positional == 0 && given > 0 {
        return Err(format!(
            "TypeError: {}() takes 0 positional arguments but {} {} given",
            name, given, given_word
        ));
    }
    if given > positional {
        // A capacity with no optional positional parameter is spelled as one
        // number; with one, as the interpreter's "from ... to ...".
        if required_positional == positional {
            return Err(format!(
                "TypeError: {}() takes {} positional argument{} but {} {} given",
                name,
                positional,
                if positional == 1 { "" } else { "s" },
                given,
                given_word
            ));
        }
        return Err(format!(
            "TypeError: {}() takes from {} to {} positional arguments but {} {} given",
            name, required_positional, positional, given, given_word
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
    let missing_of = |only_keyword_only: bool| -> Vec<&str> {
        required
            .iter()
            .filter(|index| {
                keyword_only.contains(index) == only_keyword_only && slots[**index].is_none()
            })
            .map(|index| params[*index])
            .collect()
    };
    // The interpreter reports the missing positional arguments first, and
    // only then the missing keyword-only ones.
    let (missing, kind) = if !missing_of(false).is_empty() {
        (missing_of(false), "positional")
    } else if !missing_of(true).is_empty() {
        (missing_of(true), "keyword-only")
    } else {
        (Vec::new(), "")
    };
    if !missing.is_empty() {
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
            None => {
                let required_before = required.iter().filter(|r| **r < index).count();
                defaults[index - required_before].clone()
            }
        })
        .collect())
}

fn error(message: String) -> PyErr {
    use pyo3::exceptions as e;
    const ORIGINAL_PACKAGES: &[&str] = &["tv_tune"];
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

// ---------------------------------------------------------------------------
// Simple functions without defaults (direct binding)
// ---------------------------------------------------------------------------

fn scan_source_list_inner(
    sources: Bound<'_, PyAny>,
    source_type: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let sources: serde_json::Value = crate::pyconv::FromPy::from_py(&sources)?;
    let source_type: serde_json::Value = crate::pyconv::FromPy::from_py(&source_type)?;
    let out = port::scan_source_list(sources, source_type)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "scan_source_list", signature = (sources, source_type))]
fn scan_source_list_py(
    py: Python<'_>,
    sources: Bound<'_, PyAny>,
    source_type: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    scan_source_list_inner(sources, source_type)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn is_targeted_scan_source_inner(
    source_name: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let source_name: serde_json::Value = crate::pyconv::FromPy::from_py(&source_name)?;
    let out = port::is_targeted_scan_source(source_name)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "is_targeted_scan_source", signature = (source_name))]
fn is_targeted_scan_source_py(
    py: Python<'_>,
    source_name: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    is_targeted_scan_source_inner(source_name)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn t2_transponder_properties_inner(
    frequency_hz: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let frequency_hz: serde_json::Value = crate::pyconv::FromPy::from_py(&frequency_hz)?;
    let out = port::t2_transponder_properties(frequency_hz)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "t2_transponder_properties", signature = (frequency_hz))]
fn t2_transponder_properties_py(
    py: Python<'_>,
    frequency_hz: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    t2_transponder_properties_inner(frequency_hz)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn targeted_transponders_inner() -> Result<serde_json::Value, String> {
    let out = port::targeted_transponders()?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "targeted_transponders", signature = ())]
fn targeted_transponders_py(py: Python<'_>) -> PyResult<Py<PyAny>> {
    targeted_transponders_inner()
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn connected_frontend_count_inner(
    device_configs: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let device_configs: serde_json::Value = crate::pyconv::FromPy::from_py(&device_configs)?;
    let out = port::connected_frontend_count(device_configs)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "connected_frontend_count", signature = (device_configs))]
fn connected_frontend_count_py(
    py: Python<'_>,
    device_configs: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    connected_frontend_count_inner(device_configs)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn usable_source_names_inner(
    device_configs: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let device_configs: serde_json::Value = crate::pyconv::FromPy::from_py(&device_configs)?;
    let out = port::usable_source_names(device_configs)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "usable_source_names", signature = (device_configs))]
fn usable_source_names_py(py: Python<'_>, device_configs: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    usable_source_names_inner(device_configs)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn source_matches_connected_inner(
    requested_source: Bound<'_, PyAny>,
    usable_names: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let requested_source: serde_json::Value = crate::pyconv::FromPy::from_py(&requested_source)?;
    let usable_names: serde_json::Value = crate::pyconv::FromPy::from_py(&usable_names)?;
    let out = port::source_matches_connected(requested_source, usable_names)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "source_matches_connected", signature = (requested_source, usable_names))]
fn source_matches_connected_py(
    py: Python<'_>,
    requested_source: Bound<'_, PyAny>,
    usable_names: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    source_matches_connected_inner(requested_source, usable_names)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn reacquire_retry_delay_ms_inner(attempt: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let attempt: serde_json::Value = crate::pyconv::FromPy::from_py(&attempt)?;
    let out = port::reacquire_retry_delay_ms(attempt)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "reacquire_retry_delay_ms", signature = (attempt))]
fn reacquire_retry_delay_ms_py(py: Python<'_>, attempt: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    reacquire_retry_delay_ms_inner(attempt)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn retry_still_valid_inner(
    captured_epoch: Bound<'_, PyAny>,
    current_epoch: Bound<'_, PyAny>,
    channel_selected: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let captured_epoch: serde_json::Value = crate::pyconv::FromPy::from_py(&captured_epoch)?;
    let current_epoch: serde_json::Value = crate::pyconv::FromPy::from_py(&current_epoch)?;
    let channel_selected: serde_json::Value = crate::pyconv::FromPy::from_py(&channel_selected)?;
    let out = port::retry_still_valid(captured_epoch, current_epoch, channel_selected)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "retry_still_valid", signature = (captured_epoch, current_epoch, channel_selected))]
fn retry_still_valid_py(
    py: Python<'_>,
    captured_epoch: Bound<'_, PyAny>,
    current_epoch: Bound<'_, PyAny>,
    channel_selected: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    retry_still_valid_inner(captured_epoch, current_epoch, channel_selected)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tune_reacquire_decision_inner(
    has_matching_source: Bound<'_, PyAny>,
    recording: Bound<'_, PyAny>,
    attempts_used: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let has_matching_source: serde_json::Value =
        crate::pyconv::FromPy::from_py(&has_matching_source)?;
    let recording: serde_json::Value = crate::pyconv::FromPy::from_py(&recording)?;
    let attempts_used: serde_json::Value = crate::pyconv::FromPy::from_py(&attempts_used)?;
    let out = port::tune_reacquire_decision(has_matching_source, recording, attempts_used)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "tune_reacquire_decision", signature = (has_matching_source, recording, attempts_used))]
fn tune_reacquire_decision_py(
    py: Python<'_>,
    has_matching_source: Bound<'_, PyAny>,
    recording: Bound<'_, PyAny>,
    attempts_used: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    tune_reacquire_decision_inner(has_matching_source, recording, attempts_used)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

// FIXED: connected_frontends should be serde_json::Value, not f64
fn frontend_refusal_branch_inner(
    recording: Bound<'_, PyAny>,
    connected_frontends: Bound<'_, PyAny>,
    has_matching_source: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let recording: serde_json::Value = crate::pyconv::FromPy::from_py(&recording)?;
    let connected_frontends: serde_json::Value =
        crate::pyconv::FromPy::from_py(&connected_frontends)?;
    let has_matching_source: serde_json::Value =
        crate::pyconv::FromPy::from_py(&has_matching_source)?;
    let out = port::frontend_refusal_branch(recording, connected_frontends, has_matching_source)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "frontend_refusal_branch", signature = (recording, connected_frontends, has_matching_source))]
fn frontend_refusal_branch_py(
    py: Python<'_>,
    recording: Bound<'_, PyAny>,
    connected_frontends: Bound<'_, PyAny>,
    has_matching_source: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    frontend_refusal_branch_inner(recording, connected_frontends, has_matching_source)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

// Functions with Python defaults - use bind_args pattern
fn frontend_refusal_message_inner(
    recording: serde_json::Value,
    connected_frontends: serde_json::Value,
    has_matching_source: serde_json::Value,
    requested_source: Option<serde_json::Value>,
    usable_names: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let out = port::frontend_refusal_message(
        recording,
        connected_frontends,
        has_matching_source,
        requested_source,
        usable_names,
    )?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "frontend_refusal_message", signature = (*args, **kwargs))]
fn frontend_refusal_message_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "frontend_refusal_message",
        &[
            "recording",
            "connected_frontends",
            "has_matching_source",
            "requested_source",
            "usable_names",
        ],
        &[0, 1, 2],
        &[serde_json::Value::Null, json!([])],
        &[],
    )
    .map_err(crate::error)?;
    frontend_refusal_message_inner(
        bound[0].clone(),
        bound[1].clone(),
        bound[2].clone(),
        if bound[3].is_null() {
            None
        } else {
            Some(bound[3].clone())
        },
        // Pass raw Value to distinguish explicit null from default
        bound[4].clone(),
    )
    .map_err(crate::error)
    .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn retune_pending_note_inner(
    requested_source: Bound<'_, PyAny>,
    attempt: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let requested_source: serde_json::Value = crate::pyconv::FromPy::from_py(&requested_source)?;
    let attempt: serde_json::Value = crate::pyconv::FromPy::from_py(&attempt)?;
    let out = port::retune_pending_note(requested_source, attempt)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "retune_pending_note", signature = (requested_source, attempt))]
fn retune_pending_note_py(
    py: Python<'_>,
    requested_source: Bound<'_, PyAny>,
    attempt: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    retune_pending_note_inner(requested_source, attempt)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn unusable_frontend_note_inner(
    requested_source: Bound<'_, PyAny>,
    connected_frontends: Bound<'_, PyAny>,
    usable_names: Bound<'_, PyAny>,
    has_matching_source: Bound<'_, PyAny>,
    attempts_used: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let requested_source: serde_json::Value = crate::pyconv::FromPy::from_py(&requested_source)?;
    let connected_frontends: serde_json::Value =
        crate::pyconv::FromPy::from_py(&connected_frontends)?;
    let usable_names: serde_json::Value = crate::pyconv::FromPy::from_py(&usable_names)?;
    let has_matching_source: serde_json::Value =
        crate::pyconv::FromPy::from_py(&has_matching_source)?;
    let attempts_used: serde_json::Value = crate::pyconv::FromPy::from_py(&attempts_used)?;
    let out = port::unusable_frontend_note(
        requested_source,
        connected_frontends,
        usable_names,
        has_matching_source,
        attempts_used,
    )?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "unusable_frontend_note", signature = (requested_source, connected_frontends, usable_names, has_matching_source, attempts_used))]
fn unusable_frontend_note_py(
    py: Python<'_>,
    requested_source: Bound<'_, PyAny>,
    connected_frontends: Bound<'_, PyAny>,
    usable_names: Bound<'_, PyAny>,
    has_matching_source: Bound<'_, PyAny>,
    attempts_used: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    unusable_frontend_note_inner(
        requested_source,
        connected_frontends,
        usable_names,
        has_matching_source,
        attempts_used,
    )
    .map_err(crate::error)
    .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn socket_owner_pid_inner(socket_name: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let socket_name: serde_json::Value = crate::pyconv::FromPy::from_py(&socket_name)?;
    let out = port::socket_owner_pid(socket_name)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "socket_owner_pid", signature = (socket_name))]
fn socket_owner_pid_py(py: Python<'_>, socket_name: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    socket_owner_pid_inner(socket_name)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

// marker_name_for_socket has a default - use bind_args
fn marker_name_for_socket_inner(
    socket_path: serde_json::Value,
    absolute_path: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    let out = port::marker_name_for_socket(socket_path, absolute_path)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "marker_name_for_socket", signature = (*args, **kwargs))]
fn marker_name_for_socket_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "marker_name_for_socket",
        &["socket_path", "absolute_path"],
        &[0],
        &[serde_json::Value::Null],
        &[],
    )
    .map_err(crate::error)?;
    marker_name_for_socket_inner(
        bound[0].clone(),
        if bound[1].is_null() {
            None
        } else {
            Some(bound[1].clone())
        },
    )
    .map_err(crate::error)
    .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

// marker_read_allowed is keyword-only
fn marker_read_allowed_inner(
    regular_file: Bound<'_, PyAny>,
    symlink: Bound<'_, PyAny>,
    owner_uid: Bound<'_, PyAny>,
    expected_uid: Bound<'_, PyAny>,
    size: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let regular_file: serde_json::Value = crate::pyconv::FromPy::from_py(&regular_file)?;
    let symlink: serde_json::Value = crate::pyconv::FromPy::from_py(&symlink)?;
    let owner_uid: serde_json::Value = crate::pyconv::FromPy::from_py(&owner_uid)?;
    let expected_uid: serde_json::Value = crate::pyconv::FromPy::from_py(&expected_uid)?;
    let size: serde_json::Value = crate::pyconv::FromPy::from_py(&size)?;
    let out = port::marker_read_allowed(regular_file, symlink, owner_uid, expected_uid, size)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "marker_read_allowed", signature = (*, regular_file, symlink, owner_uid, expected_uid, size))]
fn marker_read_allowed_py(
    py: Python<'_>,
    regular_file: Bound<'_, PyAny>,
    symlink: Bound<'_, PyAny>,
    owner_uid: Bound<'_, PyAny>,
    expected_uid: Bound<'_, PyAny>,
    size: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    marker_read_allowed_inner(regular_file, symlink, owner_uid, expected_uid, size)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tune_marker_identity_inner(raw: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let raw: serde_json::Value = crate::pyconv::FromPy::from_py(&raw)?;
    let out = port::tune_marker_identity(raw)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "tune_marker_identity", signature = (raw))]
fn tune_marker_identity_py(py: Python<'_>, raw: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    tune_marker_identity_inner(raw)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

// observe_owner_marker has defaults - use bind_args
fn observe_owner_marker_inner(
    socket_path: serde_json::Value,
    marker_bytes: serde_json::Value,
    absolute_path: Option<serde_json::Value>,
    file_facts: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    let out = port::observe_owner_marker(socket_path, marker_bytes, absolute_path, file_facts)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "observe_owner_marker", signature = (*args, **kwargs))]
fn observe_owner_marker_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "observe_owner_marker",
        &["socket_path", "marker_bytes", "absolute_path", "file_facts"],
        &[0, 1],
        &[serde_json::Value::Null, serde_json::Value::Null],
        // The frozen `*, absolute_path=None, file_facts=None`: both are
        // keyword-only, so the surface takes two positional arguments.
        &[2, 3],
    )
    .map_err(crate::error)?;
    observe_owner_marker_inner(
        bound[0].clone(),
        bound[1].clone(),
        if bound[2].is_null() {
            None
        } else {
            Some(bound[2].clone())
        },
        if bound[3].is_null() {
            None
        } else {
            Some(bound[3].clone())
        },
    )
    .map_err(crate::error)
    .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn local_tv_url_allowed_inner(value: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let value: serde_json::Value = crate::pyconv::FromPy::from_py(&value)?;
    let out = port::local_tv_url_allowed(value)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "local_tv_url_allowed", signature = (value))]
fn local_tv_url_allowed_py(py: Python<'_>, value: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    local_tv_url_allowed_inner(value)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn channel_entries_allowed_inner(payload: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let payload: serde_json::Value = crate::pyconv::FromPy::from_py(&payload)?;
    let out = port::channel_entries_allowed(payload)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "channel_entries_allowed", signature = (payload))]
fn channel_entries_allowed_py(py: Python<'_>, payload: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    channel_entries_allowed_inner(payload)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tv_relay_availability_inner(
    channels: Bound<'_, PyAny>,
    ffmpeg_available: Bound<'_, PyAny>,
    active: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let channels: serde_json::Value = crate::pyconv::FromPy::from_py(&channels)?;
    let ffmpeg_available: serde_json::Value = crate::pyconv::FromPy::from_py(&ffmpeg_available)?;
    let active: serde_json::Value = crate::pyconv::FromPy::from_py(&active)?;
    let out = port::tv_relay_availability(channels, ffmpeg_available, active)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "tv_relay_availability", signature = (channels, ffmpeg_available, active))]
fn tv_relay_availability_py(
    py: Python<'_>,
    channels: Bound<'_, PyAny>,
    ffmpeg_available: Bound<'_, PyAny>,
    active: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    tv_relay_availability_inner(channels, ffmpeg_available, active)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn requires_boolean_flags_inner(
    record: Bound<'_, PyAny>,
    subtitles: Bound<'_, PyAny>,
    upstream_authorized: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let record: serde_json::Value = crate::pyconv::FromPy::from_py(&record)?;
    let subtitles: serde_json::Value = crate::pyconv::FromPy::from_py(&subtitles)?;
    let upstream_authorized: serde_json::Value =
        crate::pyconv::FromPy::from_py(&upstream_authorized)?;
    let out = port::requires_boolean_flags(record, subtitles, upstream_authorized)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "requires_boolean_flags", signature = (record, subtitles, upstream_authorized))]
fn requires_boolean_flags_py(
    py: Python<'_>,
    record: Bound<'_, PyAny>,
    subtitles: Bound<'_, PyAny>,
    upstream_authorized: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    requires_boolean_flags_inner(record, subtitles, upstream_authorized)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn require_upstream_lease_inner(
    upstream_authorized: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let upstream_authorized: serde_json::Value =
        crate::pyconv::FromPy::from_py(&upstream_authorized)?;
    let out = port::require_upstream_lease(upstream_authorized)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "require_upstream_lease", signature = (upstream_authorized))]
fn require_upstream_lease_py(
    py: Python<'_>,
    upstream_authorized: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    require_upstream_lease_inner(upstream_authorized)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn selected_relay_channel_inner(
    channels: Bound<'_, PyAny>,
    channel_id: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let channels: serde_json::Value = crate::pyconv::FromPy::from_py(&channels)?;
    let channel_id: serde_json::Value = crate::pyconv::FromPy::from_py(&channel_id)?;
    let out = port::selected_relay_channel(channels, channel_id)?;
    Ok(out)
}

#[pyfunction]
#[pyo3(name = "selected_relay_channel", signature = (channels, channel_id))]
fn selected_relay_channel_py(
    py: Python<'_>,
    channels: Bound<'_, PyAny>,
    channel_id: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    selected_relay_channel_inner(channels, channel_id)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::scan_source_list_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::is_targeted_scan_source_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::t2_transponder_properties_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::targeted_transponders_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::connected_frontend_count_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::usable_source_names_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::source_matches_connected_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::reacquire_retry_delay_ms_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::retry_still_valid_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tune_reacquire_decision_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::frontend_refusal_branch_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::frontend_refusal_message_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::retune_pending_note_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::unusable_frontend_note_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::socket_owner_pid_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::marker_name_for_socket_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::marker_read_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tune_marker_identity_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::observe_owner_marker_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::local_tv_url_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::channel_entries_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tv_relay_availability_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::requires_boolean_flags_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::require_upstream_lease_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::selected_relay_channel_py, m)?)?;
    Ok(())
}
