//! Python bindings for `remote_mobile.py`: generated from the signatures in `port.rs` by rust-anything.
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
/// defaults are not `None`'s behaviour (an absent `streaming` is the frozen
/// `False`, an explicit `None` is the ported `None`), so every parameter is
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
    use pyo3::exceptions as e;
    const ORIGINAL_PACKAGES: &[&str] = &["remote_mobile"];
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

fn service_change_decision_inner(
    previous_pid: Bound<'_, PyAny>,
    new_pid: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let previous_pid: serde_json::Value = crate::pyconv::FromPy::from_py(&previous_pid)?;
    let new_pid: serde_json::Value = crate::pyconv::FromPy::from_py(&new_pid)?;
    let out = port::service_change_decision(previous_pid, new_pid)?;
    Ok(out)
}

/// `service_change_decision`.
#[pyfunction]
#[pyo3(name = "service_change_decision", signature = (previous_pid, new_pid))]
fn service_change_decision_py(
    py: Python<'_>,
    previous_pid: Bound<'_, PyAny>,
    new_pid: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    service_change_decision_inner(previous_pid, new_pid)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn is_live_inner(
    service_id: Bound<'_, PyAny>,
    seconds_since_packet: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let service_id: serde_json::Value = crate::pyconv::FromPy::from_py(&service_id)?;
    let seconds_since_packet: serde_json::Value =
        crate::pyconv::FromPy::from_py(&seconds_since_packet)?;
    let out = port::is_live(service_id, seconds_since_packet)?;
    Ok(out)
}

/// `is_live`.
#[pyfunction]
#[pyo3(name = "is_live", signature = (service_id, seconds_since_packet))]
fn is_live_py(
    py: Python<'_>,
    service_id: Bound<'_, PyAny>,
    seconds_since_packet: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    is_live_inner(service_id, seconds_since_packet)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn is_streaming_inner(
    service_id: Bound<'_, PyAny>,
    seconds_since_packet: Bound<'_, PyAny>,
    has_streamer: Bound<'_, PyAny>,
    has_directory: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let service_id: serde_json::Value = crate::pyconv::FromPy::from_py(&service_id)?;
    let seconds_since_packet: serde_json::Value =
        crate::pyconv::FromPy::from_py(&seconds_since_packet)?;
    let has_streamer: serde_json::Value = crate::pyconv::FromPy::from_py(&has_streamer)?;
    let has_directory: serde_json::Value = crate::pyconv::FromPy::from_py(&has_directory)?;
    let out = port::is_streaming(
        service_id,
        seconds_since_packet,
        has_streamer,
        has_directory,
    )?;
    Ok(out)
}

/// `is_streaming`.
#[pyfunction]
#[pyo3(name = "is_streaming", signature = (service_id, seconds_since_packet, has_streamer, has_directory))]
fn is_streaming_py(
    py: Python<'_>,
    service_id: Bound<'_, PyAny>,
    seconds_since_packet: Bound<'_, PyAny>,
    has_streamer: Bound<'_, PyAny>,
    has_directory: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    is_streaming_inner(
        service_id,
        seconds_since_packet,
        has_streamer,
        has_directory,
    )
    .map_err(crate::error)
    .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn should_expire_inner(
    service_id: Bound<'_, PyAny>,
    seconds_since_packet: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let service_id: serde_json::Value = crate::pyconv::FromPy::from_py(&service_id)?;
    let seconds_since_packet: serde_json::Value =
        crate::pyconv::FromPy::from_py(&seconds_since_packet)?;
    let out = port::should_expire(service_id, seconds_since_packet)?;
    Ok(out)
}

/// `should_expire`.
#[pyfunction]
#[pyo3(name = "should_expire", signature = (service_id, seconds_since_packet))]
fn should_expire_py(
    py: Python<'_>,
    service_id: Bound<'_, PyAny>,
    seconds_since_packet: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    should_expire_inner(service_id, seconds_since_packet)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn mobile_source_inner(
    source_id: Bound<'_, PyAny>,
    live: Bound<'_, PyAny>,
    streaming: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let source_id: serde_json::Value = crate::pyconv::FromPy::from_py(&source_id)?;
    let live: serde_json::Value = crate::pyconv::FromPy::from_py(&live)?;
    let streaming: serde_json::Value = crate::pyconv::FromPy::from_py(&streaming)?;
    let out = port::mobile_source(source_id, live, streaming)?;
    Ok(out)
}

/// `mobile_source`.
#[pyfunction]
#[pyo3(name = "mobile_source", signature = (source_id, live, streaming))]
fn mobile_source_py(
    py: Python<'_>,
    source_id: Bound<'_, PyAny>,
    live: Bound<'_, PyAny>,
    streaming: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    mobile_source_inner(source_id, live, streaming)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn snapshot_answer_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::snapshot_answer(
        bound[0].clone(),
        bound[1].clone(),
        bound[2].clone(),
        bound[3].clone(),
        bound[4].clone(),
        bound[5].clone(),
        bound[6].clone(),
        bound[7].clone(),
        bound[8].clone(),
    )?;
    Ok(out)
}

/// `snapshot_answer`.
#[pyfunction]
#[pyo3(name = "snapshot_answer", signature = (*args, **kwargs))]
fn snapshot_answer_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "snapshot_answer",
        &[
            "service_id",
            "seconds_since_packet",
            "streaming",
            "options",
            "caption",
            "caption_timing",
            "caption_events",
            "mode",
            "server_epoch_ms",
        ],
        &[],
        &[
            serde_json::Value::Null,
            serde_json::Value::Null,
            serde_json::Value::Bool(false),
            serde_json::Value::Null,
            serde_json::Value::Null,
            serde_json::Value::Null,
            serde_json::Value::Null,
            serde_json::json!("phone"),
            serde_json::Value::Null,
        ],
        false,
    )
    .map_err(crate::error)?;
    snapshot_answer_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn caption_event_inner(
    result: Bound<'_, PyAny>,
    sequence: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let result: serde_json::Value = crate::pyconv::FromPy::from_py(&result)?;
    let sequence: serde_json::Value = crate::pyconv::FromPy::from_py(&sequence)?;
    let out = port::caption_event(result, sequence)?;
    Ok(out)
}

/// `caption_event`.
#[pyfunction]
#[pyo3(name = "caption_event", signature = (result, sequence))]
fn caption_event_py(
    py: Python<'_>,
    result: Bound<'_, PyAny>,
    sequence: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    caption_event_inner(result, sequence)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn history_resets_inner(source: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let source: serde_json::Value = crate::pyconv::FromPy::from_py(&source)?;
    let out = port::history_resets(source)?;
    Ok(out)
}

/// `history_resets`.
#[pyfunction]
#[pyo3(name = "history_resets", signature = (source))]
fn history_resets_py(py: Python<'_>, source: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    history_resets_inner(source)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn host_buffer_verified_inner(
    native_state: Bound<'_, PyAny>,
    requested_ms: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let native_state: serde_json::Value = crate::pyconv::FromPy::from_py(&native_state)?;
    let requested_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&requested_ms)?;
    let out = port::host_buffer_verified(native_state, requested_ms)?;
    Ok(out)
}

/// `host_buffer_verified`.
#[pyfunction]
#[pyo3(name = "host_buffer_verified", signature = (native_state, requested_ms))]
fn host_buffer_verified_py(
    py: Python<'_>,
    native_state: Bound<'_, PyAny>,
    requested_ms: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    host_buffer_verified_inner(native_state, requested_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn history_keeps_inner(
    item: Bound<'_, PyAny>,
    now_epoch_ms: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let item: serde_json::Value = crate::pyconv::FromPy::from_py(&item)?;
    let now_epoch_ms: serde_json::Value = crate::pyconv::FromPy::from_py(&now_epoch_ms)?;
    let out = port::history_keeps(item, now_epoch_ms)?;
    Ok(out)
}

/// `history_keeps`.
#[pyfunction]
#[pyo3(name = "history_keeps", signature = (item, now_epoch_ms))]
fn history_keeps_py(
    py: Python<'_>,
    item: Bound<'_, PyAny>,
    now_epoch_ms: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    history_keeps_inner(item, now_epoch_ms)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn caption_history_bounded_inner(history: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let history: serde_json::Value = crate::pyconv::FromPy::from_py(&history)?;
    let out = port::caption_history_bounded(history)?;
    Ok(out)
}

/// `caption_history_bounded`.
#[pyfunction]
#[pyo3(name = "caption_history_bounded", signature = (history))]
fn caption_history_bounded_py(py: Python<'_>, history: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    caption_history_bounded_inner(history)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn remote_command_gate_inner(
    action: Bound<'_, PyAny>,
    params: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let action: serde_json::Value = crate::pyconv::FromPy::from_py(&action)?;
    let params: serde_json::Value = crate::pyconv::FromPy::from_py(&params)?;
    let out = port::remote_command_gate(action, params)?;
    Ok(out)
}

/// `remote_command_gate`.
#[pyfunction]
#[pyo3(name = "remote_command_gate", signature = (action, params))]
fn remote_command_gate_py(
    py: Python<'_>,
    action: Bound<'_, PyAny>,
    params: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    remote_command_gate_inner(action, params)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn desktop_caption_gate_inner(
    action: Bound<'_, PyAny>,
    params: Bound<'_, PyAny>,
    gui_attached: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let action: serde_json::Value = crate::pyconv::FromPy::from_py(&action)?;
    let params: serde_json::Value = crate::pyconv::FromPy::from_py(&params)?;
    let gui_attached: serde_json::Value = crate::pyconv::FromPy::from_py(&gui_attached)?;
    let out = port::desktop_caption_gate(action, params, gui_attached)?;
    Ok(out)
}

/// `desktop_caption_gate`.
#[pyfunction]
#[pyo3(name = "desktop_caption_gate", signature = (action, params, gui_attached))]
fn desktop_caption_gate_py(
    py: Python<'_>,
    action: Bound<'_, PyAny>,
    params: Bound<'_, PyAny>,
    gui_attached: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    desktop_caption_gate_inner(action, params, gui_attached)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn command_class_inner(action: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let action: serde_json::Value = crate::pyconv::FromPy::from_py(&action)?;
    let out = port::command_class(action)?;
    Ok(out)
}

/// `command_class`.
#[pyfunction]
#[pyo3(name = "command_class", signature = (action))]
fn command_class_py(py: Python<'_>, action: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    command_class_inner(action)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn player_target_gate_inner(mode: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let mode: serde_json::Value = crate::pyconv::FromPy::from_py(&mode)?;
    let out = port::player_target_gate(mode)?;
    Ok(out)
}

/// `player_target_gate`.
#[pyfunction]
#[pyo3(name = "player_target_gate", signature = (mode))]
fn player_target_gate_py(py: Python<'_>, mode: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    player_target_gate_inner(mode)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn video_enabled_gate_inner(enabled: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let enabled: serde_json::Value = crate::pyconv::FromPy::from_py(&enabled)?;
    let out = port::video_enabled_gate(enabled)?;
    Ok(out)
}

/// `video_enabled_gate`.
#[pyfunction]
#[pyo3(name = "video_enabled_gate", signature = (enabled))]
fn video_enabled_gate_py(py: Python<'_>, enabled: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    video_enabled_gate_inner(enabled)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn video_enable_gates_inner(
    sharing_enabled: Bound<'_, PyAny>,
    service_id: Bound<'_, PyAny>,
    seconds_since_packet: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let sharing_enabled: serde_json::Value = crate::pyconv::FromPy::from_py(&sharing_enabled)?;
    let service_id: serde_json::Value = crate::pyconv::FromPy::from_py(&service_id)?;
    let seconds_since_packet: serde_json::Value =
        crate::pyconv::FromPy::from_py(&seconds_since_packet)?;
    let out = port::video_enable_gates(sharing_enabled, service_id, seconds_since_packet)?;
    Ok(out)
}

/// `video_enable_gates`.
#[pyfunction]
#[pyo3(name = "video_enable_gates", signature = (sharing_enabled, service_id, seconds_since_packet))]
fn video_enable_gates_py(
    py: Python<'_>,
    sharing_enabled: Bound<'_, PyAny>,
    service_id: Bound<'_, PyAny>,
    seconds_since_packet: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    video_enable_gates_inner(sharing_enabled, service_id, seconds_since_packet)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::service_change_decision_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::is_live_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::is_streaming_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::should_expire_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::mobile_source_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::snapshot_answer_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::caption_event_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::history_resets_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::host_buffer_verified_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::history_keeps_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::caption_history_bounded_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::remote_command_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::desktop_caption_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::command_class_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::player_target_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::video_enabled_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::video_enable_gates_py, m)?)?;
    Ok(())
}
