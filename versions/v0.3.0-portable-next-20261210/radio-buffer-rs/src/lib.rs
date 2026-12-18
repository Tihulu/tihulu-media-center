//! Python bindings for `radio_buffer.py`: generated from the signatures in `port.rs` by rust-anything.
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
/// absent optional argument apart from an explicit `None`, because the
/// frozen defaults are not `None`'s behaviour (an absent units flag is the
/// frozen False, an explicit None is truthiness-coerced like the frozen
/// ternary coerces it), so every parameter is bound by name and the frozen
/// default fills only the absent ones.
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
    use pyo3::exceptions as e;
    const ORIGINAL_PACKAGES: &[&str] = &["radio_buffer"];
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

fn clamp_buffer_ms_inner(value: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let value: serde_json::Value = crate::pyconv::FromPy::from_py(&value)?;
    let out = port::clamp_buffer_ms(value)?;
    Ok(out)
}

/// `clamp_buffer_ms`.
#[pyfunction]
#[pyo3(name = "clamp_buffer_ms", signature = (value))]
fn clamp_buffer_ms_py(py: Python<'_>, value: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    clamp_buffer_ms_inner(value)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn selected_buffer_ms_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::selected_buffer_ms(bound[0].clone(), bound[1].clone())?;
    Ok(out)
}

/// `selected_buffer_ms`.
#[pyfunction]
#[pyo3(name = "selected_buffer_ms", signature = (*args, **kwargs))]
fn selected_buffer_ms_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "selected_buffer_ms",
        &["buffer_ms", "units_seconds"],
        &[0],
        &[serde_json::json!(false)],
        false,
    )
    .map_err(crate::error)?;
    selected_buffer_ms_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn requested_playback_buffer_ms_inner(
    enabled: Bound<'_, PyAny>,
    selected_ms: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let enabled: serde_json::Value = crate::pyconv::FromPy::from_py(&enabled)?;
    let selected_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&selected_ms)?;
    let out = port::requested_playback_buffer_ms(enabled, selected_ms)?;
    Ok(out)
}

/// `requested_playback_buffer_ms`.
#[pyfunction]
#[pyo3(name = "requested_playback_buffer_ms", signature = (enabled, selected_ms))]
fn requested_playback_buffer_ms_py(
    py: Python<'_>,
    enabled: Bound<'_, PyAny>,
    selected_ms: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    requested_playback_buffer_ms_inner(enabled, selected_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn stored_buffer_preference_inner(
    desired_ms: Bound<'_, PyAny>,
    legacy_ms: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    let desired_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&desired_ms)?;
    let legacy_ms: Option<serde_json::Value> = match &legacy_ms {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::stored_buffer_preference(desired_ms, legacy_ms)?;
    Ok(out)
}

/// `stored_buffer_preference`.
#[pyfunction]
#[pyo3(name = "stored_buffer_preference", signature = (desired_ms, legacy_ms=None))]
fn stored_buffer_preference_py(
    py: Python<'_>,
    desired_ms: Bound<'_, PyAny>,
    legacy_ms: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    stored_buffer_preference_inner(desired_ms, legacy_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn initial_spinbox_value_inner(
    desired_ms: Option<Bound<'_, PyAny>>,
    legacy_ms: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    let desired_ms: Option<serde_json::Value> = match &desired_ms {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let legacy_ms: Option<serde_json::Value> = match &legacy_ms {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::initial_spinbox_value(desired_ms, legacy_ms)?;
    Ok(out)
}

/// `initial_spinbox_value`.
#[pyfunction]
#[pyo3(name = "initial_spinbox_value", signature = (desired_ms=None, legacy_ms=None))]
fn initial_spinbox_value_py(
    py: Python<'_>,
    desired_ms: Option<Bound<'_, PyAny>>,
    legacy_ms: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    initial_spinbox_value_inner(desired_ms, legacy_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn slider_step_for_buffer_inner(buffer_ms: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let buffer_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&buffer_ms)?;
    let out = port::slider_step_for_buffer(buffer_ms)?;
    Ok(out)
}

/// `slider_step_for_buffer`.
#[pyfunction]
#[pyo3(name = "slider_step_for_buffer", signature = (buffer_ms))]
fn slider_step_for_buffer_py(py: Python<'_>, buffer_ms: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    slider_step_for_buffer_inner(buffer_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn buffer_ms_for_slider_step_inner(step: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let step: serde_json::Value = crate::pyconv::FromPy::from_py(&step)?;
    let out = port::buffer_ms_for_slider_step(step)?;
    Ok(out)
}

/// `buffer_ms_for_slider_step`.
#[pyfunction]
#[pyo3(name = "buffer_ms_for_slider_step", signature = (step))]
fn buffer_ms_for_slider_step_py(py: Python<'_>, step: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    buffer_ms_for_slider_step_inner(step)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn display_value_for_buffer_inner(
    bound: Vec<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    let out = port::display_value_for_buffer(bound[0].clone(), bound[1].clone())?;
    Ok(out)
}

/// `display_value_for_buffer`.
#[pyfunction]
#[pyo3(name = "display_value_for_buffer", signature = (*args, **kwargs))]
fn display_value_for_buffer_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "display_value_for_buffer",
        &["buffer_ms", "units_seconds"],
        &[0],
        &[serde_json::json!(false)],
        false,
    )
    .map_err(crate::error)?;
    display_value_for_buffer_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn render_status_inner(
    format_text: Bound<'_, PyAny>,
    value: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let format_text: serde_json::Value = crate::pyconv::FromPy::from_py(&format_text)?;
    let value: serde_json::Value = crate::pyconv::FromPy::from_py(&value)?;
    let out = port::render_status(format_text, value)?;
    Ok(out)
}

/// `render_status`.
#[pyfunction]
#[pyo3(name = "render_status", signature = (format_text, value))]
fn render_status_py(
    py: Python<'_>,
    format_text: Bound<'_, PyAny>,
    value: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    render_status_inner(format_text, value)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn buffer_persistence_inner(
    enabled: Bound<'_, PyAny>,
    selected_ms: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let enabled: serde_json::Value = crate::pyconv::FromPy::from_py(&enabled)?;
    let selected_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&selected_ms)?;
    let out = port::buffer_persistence(enabled, selected_ms)?;
    Ok(out)
}

/// `buffer_persistence`.
#[pyfunction]
#[pyo3(name = "buffer_persistence", signature = (enabled, selected_ms))]
fn buffer_persistence_py(
    py: Python<'_>,
    enabled: Bound<'_, PyAny>,
    selected_ms: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    buffer_persistence_inner(enabled, selected_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn is_valid_playing_sid_inner(sid: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let sid: serde_json::Value = crate::pyconv::FromPy::from_py(&sid)?;
    let out = port::is_valid_playing_sid(sid)?;
    Ok(out)
}

/// `is_valid_playing_sid`.
#[pyfunction]
#[pyo3(name = "is_valid_playing_sid", signature = (sid))]
fn is_valid_playing_sid_py(py: Python<'_>, sid: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    is_valid_playing_sid_inner(sid)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn apply_radio_buffer_decision_inner(
    enabled: Bound<'_, PyAny>,
    selected_ms: Bound<'_, PyAny>,
    active_ms: Bound<'_, PyAny>,
    playing: Bound<'_, PyAny>,
    sid: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let enabled: serde_json::Value = crate::pyconv::FromPy::from_py(&enabled)?;
    let selected_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&selected_ms)?;
    let active_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&active_ms)?;
    let playing: serde_json::Value = crate::pyconv::FromPy::from_py(&playing)?;
    let sid: serde_json::Value = crate::pyconv::FromPy::from_py(&sid)?;
    let out = port::apply_radio_buffer_decision(enabled, selected_ms, active_ms, playing, sid)?;
    Ok(out)
}

/// `apply_radio_buffer_decision`.
#[pyfunction]
#[pyo3(name = "apply_radio_buffer_decision", signature = (enabled, selected_ms, active_ms, playing, sid))]
fn apply_radio_buffer_decision_py(
    py: Python<'_>,
    enabled: Bound<'_, PyAny>,
    selected_ms: Bound<'_, PyAny>,
    active_ms: Bound<'_, PyAny>,
    playing: Bound<'_, PyAny>,
    sid: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    apply_radio_buffer_decision_inner(enabled, selected_ms, active_ms, playing, sid)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn rolling_lag_samples_inner(samples: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let samples: serde_json::Value = crate::pyconv::FromPy::from_py(&samples)?;
    let out = port::rolling_lag_samples(samples)?;
    Ok(out)
}

/// `rolling_lag_samples`.
#[pyfunction]
#[pyo3(name = "rolling_lag_samples", signature = (samples))]
fn rolling_lag_samples_py(py: Python<'_>, samples: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    rolling_lag_samples_inner(samples)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn p80_lag_sample_inner(samples: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let samples: serde_json::Value = crate::pyconv::FromPy::from_py(&samples)?;
    let out = port::p80_lag_sample(samples)?;
    Ok(out)
}

/// `p80_lag_sample`.
#[pyfunction]
#[pyo3(name = "p80_lag_sample", signature = (samples))]
fn p80_lag_sample_py(py: Python<'_>, samples: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    p80_lag_sample_inner(samples)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn recommended_buffer_ms_inner(
    p80_ms: Bound<'_, PyAny>,
    sentence_hold_ms: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let p80_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&p80_ms)?;
    let sentence_hold_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&sentence_hold_ms)?;
    let out = port::recommended_buffer_ms(p80_ms, sentence_hold_ms)?;
    Ok(out)
}

/// `recommended_buffer_ms`.
#[pyfunction]
#[pyo3(name = "recommended_buffer_ms", signature = (p80_ms, sentence_hold_ms))]
fn recommended_buffer_ms_py(
    py: Python<'_>,
    p80_ms: Bound<'_, PyAny>,
    sentence_hold_ms: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    recommended_buffer_ms_inner(p80_ms, sentence_hold_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn recommendation_above_ceiling_inner(
    p80_ms: Bound<'_, PyAny>,
    sentence_hold_ms: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let p80_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&p80_ms)?;
    let sentence_hold_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&sentence_hold_ms)?;
    let out = port::recommendation_above_ceiling(p80_ms, sentence_hold_ms)?;
    Ok(out)
}

/// `recommendation_above_ceiling`.
#[pyfunction]
#[pyo3(name = "recommendation_above_ceiling", signature = (p80_ms, sentence_hold_ms))]
fn recommendation_above_ceiling_py(
    py: Python<'_>,
    p80_ms: Bound<'_, PyAny>,
    sentence_hold_ms: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    recommendation_above_ceiling_inner(p80_ms, sentence_hold_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn auto_adjusts_now_inner(
    enabled: Bound<'_, PyAny>,
    sample_count: Bound<'_, PyAny>,
    now_ms: Bound<'_, PyAny>,
    last_adjustment_ms: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let enabled: serde_json::Value = crate::pyconv::FromPy::from_py(&enabled)?;
    let sample_count: serde_json::Value = crate::pyconv::FromPy::from_py(&sample_count)?;
    let now_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&now_ms)?;
    let last_adjustment_ms: serde_json::Value =
        crate::pyconv::FromPy::from_py(&last_adjustment_ms)?;
    let out = port::auto_adjusts_now(enabled, sample_count, now_ms, last_adjustment_ms)?;
    Ok(out)
}

/// `auto_adjusts_now`.
#[pyfunction]
#[pyo3(name = "auto_adjusts_now", signature = (enabled, sample_count, now_ms, last_adjustment_ms))]
fn auto_adjusts_now_py(
    py: Python<'_>,
    enabled: Bound<'_, PyAny>,
    sample_count: Bound<'_, PyAny>,
    now_ms: Bound<'_, PyAny>,
    last_adjustment_ms: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    auto_adjusts_now_inner(enabled, sample_count, now_ms, last_adjustment_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn advisory_difference_noticed_inner(
    recommended_ms: Bound<'_, PyAny>,
    selected_ms: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let recommended_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&recommended_ms)?;
    let selected_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&selected_ms)?;
    let out = port::advisory_difference_noticed(recommended_ms, selected_ms)?;
    Ok(out)
}

/// `advisory_difference_noticed`.
#[pyfunction]
#[pyo3(name = "advisory_difference_noticed", signature = (recommended_ms, selected_ms))]
fn advisory_difference_noticed_py(
    py: Python<'_>,
    recommended_ms: Bound<'_, PyAny>,
    selected_ms: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    advisory_difference_noticed_inner(recommended_ms, selected_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn validate_host_audio_cache_inner(
    host_audio_cache_ms: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let host_audio_cache_ms: serde_json::Value =
        crate::pyconv::FromPy::from_py(&host_audio_cache_ms)?;
    let out = port::validate_host_audio_cache(host_audio_cache_ms)?;
    Ok(out)
}

/// `validate_host_audio_cache`.
#[pyfunction]
#[pyo3(name = "validate_host_audio_cache", signature = (host_audio_cache_ms))]
fn validate_host_audio_cache_py(
    py: Python<'_>,
    host_audio_cache_ms: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    validate_host_audio_cache_inner(host_audio_cache_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn validate_benchmark_buffer_inner(
    current_buffer_ms: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let current_buffer_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&current_buffer_ms)?;
    let out = port::validate_benchmark_buffer(current_buffer_ms)?;
    Ok(out)
}

/// `validate_benchmark_buffer`.
#[pyfunction]
#[pyo3(name = "validate_benchmark_buffer", signature = (current_buffer_ms))]
fn validate_benchmark_buffer_py(
    py: Python<'_>,
    current_buffer_ms: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    validate_benchmark_buffer_inner(current_buffer_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn end_to_end_latency_s_inner(
    asr_s: Bound<'_, PyAny>,
    translation_s: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let asr_s: serde_json::Value = crate::pyconv::FromPy::from_py(&asr_s)?;
    let translation_s: serde_json::Value = crate::pyconv::FromPy::from_py(&translation_s)?;
    let out = port::end_to_end_latency_s(asr_s, translation_s)?;
    Ok(out)
}

/// `end_to_end_latency_s`.
#[pyfunction]
#[pyo3(name = "end_to_end_latency_s", signature = (asr_s, translation_s))]
fn end_to_end_latency_s_py(
    py: Python<'_>,
    asr_s: Bound<'_, PyAny>,
    translation_s: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    end_to_end_latency_s_inner(asr_s, translation_s)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn suggested_buffer_ms_inner(
    latency_s: Bound<'_, PyAny>,
    current_buffer_ms: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let latency_s: serde_json::Value = crate::pyconv::FromPy::from_py(&latency_s)?;
    let current_buffer_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&current_buffer_ms)?;
    let out = port::suggested_buffer_ms(latency_s, current_buffer_ms)?;
    Ok(out)
}

/// `suggested_buffer_ms`.
#[pyfunction]
#[pyo3(name = "suggested_buffer_ms", signature = (latency_s, current_buffer_ms))]
fn suggested_buffer_ms_py(
    py: Python<'_>,
    latency_s: Bound<'_, PyAny>,
    current_buffer_ms: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    suggested_buffer_ms_inner(latency_s, current_buffer_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::clamp_buffer_ms_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::selected_buffer_ms_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::requested_playback_buffer_ms_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::stored_buffer_preference_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::initial_spinbox_value_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::slider_step_for_buffer_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::buffer_ms_for_slider_step_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::display_value_for_buffer_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::render_status_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::buffer_persistence_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::is_valid_playing_sid_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::apply_radio_buffer_decision_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::rolling_lag_samples_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::p80_lag_sample_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::recommended_buffer_ms_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::recommendation_above_ceiling_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::auto_adjusts_now_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::advisory_difference_noticed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_host_audio_cache_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_benchmark_buffer_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::end_to_end_latency_s_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::suggested_buffer_ms_py, m)?)?;
    Ok(())
}
