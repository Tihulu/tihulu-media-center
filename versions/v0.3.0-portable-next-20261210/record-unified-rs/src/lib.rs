//! Python bindings for `record_unified.py`: generated from the signatures in `port.rs` by rust-anything.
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
    use pyo3::exceptions as e;
    const ORIGINAL_PACKAGES: &[&str] = &["record_unified"];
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

fn is_local_file_inner(path: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let path: serde_json::Value = crate::pyconv::FromPy::from_py(&path)?;
    let out = port::is_local_file(path)?;
    Ok(out)
}

/// `is_local_file`.
#[pyfunction]
#[pyo3(name = "is_local_file", signature = (path))]
fn is_local_file_py(py: Python<'_>, path: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    is_local_file_inner(path)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn supported_input_inner(
    url: Bound<'_, PyAny>,
    local_file_exists: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let url: serde_json::Value = crate::pyconv::FromPy::from_py(&url)?;
    let local_file_exists: serde_json::Value = crate::pyconv::FromPy::from_py(&local_file_exists)?;
    let out = port::supported_input(url, local_file_exists)?;
    Ok(out)
}

/// `supported_input`.
#[pyfunction]
#[pyo3(name = "supported_input", signature = (url, local_file_exists))]
fn supported_input_py(
    py: Python<'_>,
    url: Bound<'_, PyAny>,
    local_file_exists: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    supported_input_inner(url, local_file_exists)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn live_tv_inner(live_view_with_device: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let live_view_with_device: serde_json::Value =
        crate::pyconv::FromPy::from_py(&live_view_with_device)?;
    let out = port::live_tv(live_view_with_device)?;
    Ok(out)
}

/// `live_tv`.
#[pyfunction]
#[pyo3(name = "live_tv", signature = (live_view_with_device))]
fn live_tv_py(py: Python<'_>, live_view_with_device: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    live_tv_inner(live_view_with_device)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn start_busy_inner(
    active_capture: Bound<'_, PyAny>,
    active_ai: Bound<'_, PyAny>,
    active_mux: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let active_capture: serde_json::Value = crate::pyconv::FromPy::from_py(&active_capture)?;
    let active_ai: serde_json::Value = crate::pyconv::FromPy::from_py(&active_ai)?;
    let active_mux: serde_json::Value = crate::pyconv::FromPy::from_py(&active_mux)?;
    let out = port::start_busy(active_capture, active_ai, active_mux)?;
    Ok(out)
}

/// `start_busy`.
#[pyfunction]
#[pyo3(name = "start_busy", signature = (active_capture, active_ai, active_mux))]
fn start_busy_py(
    py: Python<'_>,
    active_capture: Bound<'_, PyAny>,
    active_ai: Bound<'_, PyAny>,
    active_mux: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    start_busy_inner(active_capture, active_ai, active_mux)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn nothing_recordable_inner(
    live: Bound<'_, PyAny>,
    url_ok: Bound<'_, PyAny>,
    playing: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let live: serde_json::Value = crate::pyconv::FromPy::from_py(&live)?;
    let url_ok: serde_json::Value = crate::pyconv::FromPy::from_py(&url_ok)?;
    let playing: serde_json::Value = crate::pyconv::FromPy::from_py(&playing)?;
    let out = port::nothing_recordable(live, url_ok, playing)?;
    Ok(out)
}

/// `nothing_recordable`.
#[pyfunction]
#[pyo3(name = "nothing_recordable", signature = (live, url_ok, playing))]
fn nothing_recordable_py(
    py: Python<'_>,
    live: Bound<'_, PyAny>,
    url_ok: Bound<'_, PyAny>,
    playing: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    nothing_recordable_inner(live, url_ok, playing)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn folder_usable_inner(
    folder: Bound<'_, PyAny>,
    mkpath_ok: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let folder: serde_json::Value = crate::pyconv::FromPy::from_py(&folder)?;
    let mkpath_ok: serde_json::Value = crate::pyconv::FromPy::from_py(&mkpath_ok)?;
    let out = port::folder_usable(folder, mkpath_ok)?;
    Ok(out)
}

/// `folder_usable`.
#[pyfunction]
#[pyo3(name = "folder_usable", signature = (folder, mkpath_ok))]
fn folder_usable_py(
    py: Python<'_>,
    folder: Bound<'_, PyAny>,
    mkpath_ok: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    folder_usable_inner(folder, mkpath_ok)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn capture_kind_inner(live: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let live: serde_json::Value = crate::pyconv::FromPy::from_py(&live)?;
    let out = port::capture_kind(live)?;
    Ok(out)
}

/// `capture_kind`.
#[pyfunction]
#[pyo3(name = "capture_kind", signature = (live))]
fn capture_kind_py(py: Python<'_>, live: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    capture_kind_inner(live)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn destination_ok_inner(
    path: Bound<'_, PyAny>,
    exists: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let path: serde_json::Value = crate::pyconv::FromPy::from_py(&path)?;
    let exists: serde_json::Value = crate::pyconv::FromPy::from_py(&exists)?;
    let out = port::destination_ok(path, exists)?;
    Ok(out)
}

/// `destination_ok`.
#[pyfunction]
#[pyo3(name = "destination_ok", signature = (path, exists))]
fn destination_ok_py(
    py: Python<'_>,
    path: Bound<'_, PyAny>,
    exists: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    destination_ok_inner(path, exists)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn stop_decision_inner(
    recording: Bound<'_, PyAny>,
    kind: Bound<'_, PyAny>,
    finalizing: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let recording: serde_json::Value = crate::pyconv::FromPy::from_py(&recording)?;
    let kind: serde_json::Value = crate::pyconv::FromPy::from_py(&kind)?;
    let finalizing: serde_json::Value = crate::pyconv::FromPy::from_py(&finalizing)?;
    let out = port::stop_decision(recording, kind, finalizing)?;
    Ok(out)
}

/// `stop_decision`.
#[pyfunction]
#[pyo3(name = "stop_decision", signature = (recording, kind, finalizing))]
fn stop_decision_py(
    py: Python<'_>,
    recording: Bound<'_, PyAny>,
    kind: Bound<'_, PyAny>,
    finalizing: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    stop_decision_inner(recording, kind, finalizing)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn destructor_order_inner(running: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let running: serde_json::Value = crate::pyconv::FromPy::from_py(&running)?;
    let out = port::destructor_order(running)?;
    Ok(out)
}

/// `destructor_order`.
#[pyfunction]
#[pyo3(name = "destructor_order", signature = (running))]
fn destructor_order_py(py: Python<'_>, running: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    destructor_order_inner(running)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn source_changed_inner(
    kind: Bound<'_, PyAny>,
    recording_url_valid: Bound<'_, PyAny>,
    recordable_url: Bound<'_, PyAny>,
    current_url: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let kind: serde_json::Value = crate::pyconv::FromPy::from_py(&kind)?;
    let recording_url_valid: serde_json::Value =
        crate::pyconv::FromPy::from_py(&recording_url_valid)?;
    let recordable_url: serde_json::Value = crate::pyconv::FromPy::from_py(&recordable_url)?;
    let current_url: serde_json::Value = crate::pyconv::FromPy::from_py(&current_url)?;
    let out = port::source_changed(kind, recording_url_valid, recordable_url, current_url)?;
    Ok(out)
}

/// `source_changed`.
#[pyfunction]
#[pyo3(name = "source_changed", signature = (kind, recording_url_valid, recordable_url, current_url))]
fn source_changed_py(
    py: Python<'_>,
    kind: Bound<'_, PyAny>,
    recording_url_valid: Bound<'_, PyAny>,
    recordable_url: Bound<'_, PyAny>,
    current_url: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    source_changed_inner(kind, recording_url_valid, recordable_url, current_url)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn capture_finished_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::capture_finished(
        bound[0].clone(),
        bound[1].clone(),
        bound[2].clone(),
        bound[3].clone(),
        bound[4].clone(),
    )?;
    Ok(out)
}

/// `capture_finished`.
#[pyfunction]
#[pyo3(name = "capture_finished", signature = (*args, **kwargs))]
fn capture_finished_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "capture_finished",
        &["kind", "exit_code", "intentional_stop", "path", "size"],
        &[0, 1, 2, 3, 4],
        &[],
        false,
    )
    .map_err(crate::error)?;
    capture_finished_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn captions_gate_inner(
    requested: Bound<'_, PyAny>,
    wanted: Bound<'_, PyAny>,
    clean_exit: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let requested: serde_json::Value = crate::pyconv::FromPy::from_py(&requested)?;
    let wanted: serde_json::Value = crate::pyconv::FromPy::from_py(&wanted)?;
    let clean_exit: serde_json::Value = crate::pyconv::FromPy::from_py(&clean_exit)?;
    let out = port::captions_gate(requested, wanted, clean_exit)?;
    Ok(out)
}

/// `captions_gate`.
#[pyfunction]
#[pyo3(name = "captions_gate", signature = (requested, wanted, clean_exit))]
fn captions_gate_py(
    py: Python<'_>,
    requested: Bound<'_, PyAny>,
    wanted: Bound<'_, PyAny>,
    clean_exit: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    captions_gate_inner(requested, wanted, clean_exit)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn ai_finished_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::ai_finished(
        bound[0].clone(),
        bound[1].clone(),
        bound[2].clone(),
        bound[3].clone(),
    )?;
    Ok(out)
}

/// `ai_finished`.
#[pyfunction]
#[pyo3(name = "ai_finished", signature = (*args, **kwargs))]
fn ai_finished_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "ai_finished",
        &["exit_code", "srt_path", "srt_exists", "mkv_exists"],
        &[0, 1, 2, 3],
        &[],
        false,
    )
    .map_err(crate::error)?;
    ai_finished_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn mux_finished_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::mux_finished(bound[0].clone(), bound[1].clone(), bound[2].clone())?;
    Ok(out)
}

/// `mux_finished`.
#[pyfunction]
#[pyo3(name = "mux_finished", signature = (*args, **kwargs))]
fn mux_finished_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "mux_finished",
        &["exit_code", "path", "exists"],
        &[0, 1, 2],
        &[],
        false,
    )
    .map_err(crate::error)?;
    mux_finished_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn library_add_inner(
    path: Bound<'_, PyAny>,
    size: Bound<'_, PyAny>,
    items: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let path: serde_json::Value = crate::pyconv::FromPy::from_py(&path)?;
    let size: serde_json::Value = crate::pyconv::FromPy::from_py(&size)?;
    let items: serde_json::Value = crate::pyconv::FromPy::from_py(&items)?;
    let out = port::library_add(path, size, items)?;
    Ok(out)
}

/// `library_add`.
#[pyfunction]
#[pyo3(name = "library_add", signature = (path, size, items))]
fn library_add_py(
    py: Python<'_>,
    path: Bound<'_, PyAny>,
    size: Bound<'_, PyAny>,
    items: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    library_add_inner(path, size, items)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn library_cap_inner(items: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let items: serde_json::Value = crate::pyconv::FromPy::from_py(&items)?;
    let out = port::library_cap(items)?;
    Ok(out)
}

/// `library_cap`.
#[pyfunction]
#[pyo3(name = "library_cap", signature = (items))]
fn library_cap_py(py: Python<'_>, items: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    library_cap_inner(items)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn recordings_folder_inner(
    saved: Bound<'_, PyAny>,
    movies_location: Bound<'_, PyAny>,
    home_path: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let saved: serde_json::Value = crate::pyconv::FromPy::from_py(&saved)?;
    let movies_location: serde_json::Value = crate::pyconv::FromPy::from_py(&movies_location)?;
    let home_path: serde_json::Value = crate::pyconv::FromPy::from_py(&home_path)?;
    let out = port::recordings_folder(saved, movies_location, home_path)?;
    Ok(out)
}

/// `recordings_folder`.
#[pyfunction]
#[pyo3(name = "recordings_folder", signature = (saved, movies_location, home_path))]
fn recordings_folder_py(
    py: Python<'_>,
    saved: Bound<'_, PyAny>,
    movies_location: Bound<'_, PyAny>,
    home_path: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    recordings_folder_inner(saved, movies_location, home_path)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn button_label_inner(recording: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let recording: serde_json::Value = crate::pyconv::FromPy::from_py(&recording)?;
    let out = port::button_label(recording)?;
    Ok(out)
}

/// `button_label`.
#[pyfunction]
#[pyo3(name = "button_label", signature = (recording))]
fn button_label_py(py: Python<'_>, recording: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    button_label_inner(recording)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn tooltip_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::tooltip(bound[0].clone(), bound[1].clone(), bound[2].clone())?;
    Ok(out)
}

/// `tooltip`.
#[pyfunction]
#[pyo3(name = "tooltip", signature = (*args, **kwargs))]
fn tooltip_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "tooltip",
        &["kind", "seconds", "bytes_saved"],
        &[0, 1, 2],
        &[],
        false,
    )
    .map_err(crate::error)?;
    tooltip_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn error_tail_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::error_tail(bound[0].clone(), bound[1].clone())?;
    Ok(out)
}

/// `error_tail`.
#[pyfunction]
#[pyo3(name = "error_tail", signature = (*args, **kwargs))]
fn error_tail_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "error_tail",
        &["text", "limit"],
        &[0],
        &[serde_json::json!(200)],
        false,
    )
    .map_err(crate::error)?;
    error_tail_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn targets_allowed_inner(targets: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let targets: serde_json::Value = crate::pyconv::FromPy::from_py(&targets)?;
    let out = port::targets_allowed(targets)?;
    Ok(out)
}

/// `targets_allowed`.
#[pyfunction]
#[pyo3(name = "targets_allowed", signature = (targets))]
fn targets_allowed_py(py: Python<'_>, targets: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    targets_allowed_inner(targets)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::is_local_file_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::supported_input_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::live_tv_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::start_busy_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::nothing_recordable_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::folder_usable_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::capture_kind_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::destination_ok_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::stop_decision_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::destructor_order_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::source_changed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::capture_finished_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::captions_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::ai_finished_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::mux_finished_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::library_add_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::library_cap_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::recordings_folder_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::button_label_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::tooltip_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::error_tail_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::targets_allowed_py, m)?)?;
    Ok(())
}
