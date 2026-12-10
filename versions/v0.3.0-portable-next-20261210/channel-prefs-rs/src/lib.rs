//! Python bindings for `channel_prefs.py`: generated from the signatures in `port.rs` by rust-anything.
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
    const ORIGINAL_PACKAGES: &[&str] = &["channel_prefs"];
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

use port::Value;
/// Python's "and"-joined list of quoted names for a binding error.
fn listed_names(names: &[&str]) -> String {
    let quoted: Vec<String> = names.iter().map(|name| format!("'{}'", name)).collect();
    match quoted.split_last() {
        None => String::new(),
        Some((last, [])) => last.clone(),
        Some((last, head)) => format!("{} and {}", head.join(", "), last),
    }
}

/// Bind optional arguments without converting Python objects. Attributes,
/// exception classes, and mutable aliases must remain available to the port.
fn bind_args<'p>(
    args: &Bound<'p, pyo3::types::PyTuple>,
    kwargs: Option<&Bound<'p, pyo3::types::PyDict>>,
    name: &str,
    params: &[&str],
    required: &[usize],
    defaults: &[Value<'p>],
    keyword_only: bool,
) -> Result<Vec<Value<'p>>, String> {
    let mut slots: Vec<Option<Value<'p>>> = vec![None; params.len()];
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
        slots[position] = Some(value);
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
            slots[slot] = Some(value);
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

#[pyfunction]
#[pyo3(name="profile_key",signature=(*args, **kwargs))]
fn profile_key_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, pyo3::types::PyTuple>,
    kwargs: Option<&Bound<'p, pyo3::types::PyDict>>,
) -> PyResult<Value<'p>> {
    let bound = bind_args(
        args,
        kwargs,
        "profile_key",
        &["country", "medium", "satellite"],
        &[0, 1],
        &[pyo3::types::PyString::new(py, "").into_any()],
        false,
    )
    .map_err(crate::error)?;
    port::profile_key(bound[0].clone(), bound[1].clone(), bound[2].clone())
}
#[pyfunction]
#[pyo3(name="current_profile_key",signature=(*args, **kwargs))]
fn current_profile_key_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, pyo3::types::PyTuple>,
    kwargs: Option<&Bound<'p, pyo3::types::PyDict>>,
) -> PyResult<Value<'p>> {
    let bound = bind_args(
        args,
        kwargs,
        "current_profile_key",
        &["country", "medium", "satellite"],
        &[0, 1],
        &[pyo3::types::PyString::new(py, "").into_any()],
        false,
    )
    .map_err(crate::error)?;
    port::current_profile_key(bound[0].clone(), bound[1].clone(), bound[2].clone())
}
#[pyfunction]
#[pyo3(name="channel_key",signature=(channel))]
fn channel_key_py<'p>(channel: Value<'p>) -> PyResult<Value<'p>> {
    port::channel_key(channel)
}
#[pyfunction]
#[pyo3(name="service_type",signature=(channel))]
fn service_type_py<'p>(channel: Value<'p>) -> PyResult<Value<'p>> {
    port::service_type(channel)
}
#[pyfunction]
#[pyo3(name="preferences_oversized",signature=(size_bytes))]
fn preferences_oversized_py<'p>(size_bytes: Value<'p>) -> PyResult<bool> {
    port::preferences_oversized(size_bytes)
}
#[pyfunction]
#[pyo3(name="preferences_version_ok",signature=(raw))]
fn preferences_version_ok_py<'p>(raw: Value<'p>) -> PyResult<bool> {
    port::preferences_version_ok(raw)
}
#[pyfunction]
#[pyo3(name="empty_preferences",signature=())]
fn empty_preferences_py<'p>(py: Python<'p>) -> PyResult<Value<'p>> {
    port::empty_preferences(py)
}
#[pyfunction]
#[pyo3(name="default_preferences_file",signature=())]
fn default_preferences_file_py() -> &'static str {
    port::default_preferences_file()
}
#[pyfunction]
#[pyo3(name="load_preferences",signature=(*args, **kwargs))]
fn load_preferences_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, pyo3::types::PyTuple>,
    kwargs: Option<&Bound<'p, pyo3::types::PyDict>>,
) -> PyResult<Value<'p>> {
    let bound = bind_args(
        args,
        kwargs,
        "load_preferences",
        &["raw", "size_bytes"],
        &[0],
        &[py.None().into_bound(py)],
        false,
    )
    .map_err(crate::error)?;
    port::load_preferences(bound[0].clone(), bound[1].clone())
}
#[pyfunction]
#[pyo3(name="default_included",signature=(seen_before))]
fn default_included_py<'p>(seen_before: Value<'p>) -> PyResult<bool> {
    port::default_included(seen_before)
}
#[pyfunction]
#[pyo3(name="default_order",signature=(index))]
fn default_order_py<'p>(index: Value<'p>) -> PyResult<Value<'p>> {
    port::default_order(index)
}
#[pyfunction]
#[pyo3(name="new_after_scan",signature=(seen_before, key, entries))]
fn new_after_scan_py<'p>(
    seen_before: Value<'p>,
    key: Value<'p>,
    entries: Value<'p>,
) -> PyResult<Value<'p>> {
    port::new_after_scan(seen_before, key, entries)
}
#[pyfunction]
#[pyo3(name="preference_rows",signature=(profile, channels, data))]
fn preference_rows_py<'p>(
    profile: Value<'p>,
    channels: Value<'p>,
    data: Value<'p>,
) -> PyResult<Value<'p>> {
    port::preference_rows(profile, channels, data)
}
#[pyfunction]
#[pyo3(name="row_counter_sentence",signature=(rows))]
fn row_counter_sentence_py<'p>(rows: Value<'p>) -> PyResult<String> {
    port::row_counter_sentence(rows)
}
#[pyfunction]
#[pyo3(name="row_matches_filter",signature=(row, mode))]
fn row_matches_filter_py<'p>(row: Value<'p>, mode: Value<'p>) -> PyResult<Value<'p>> {
    port::row_matches_filter(row, mode)
}
#[pyfunction]
#[pyo3(name="saved_entries",signature=(rows))]
fn saved_entries_py<'p>(rows: Value<'p>) -> PyResult<Value<'p>> {
    port::saved_entries(rows)
}
#[pyfunction]
#[pyo3(name="saved_profile",signature=(profile, rows))]
fn saved_profile_py<'p>(profile: Value<'p>, rows: Value<'p>) -> PyResult<Value<'p>> {
    port::saved_profile(profile, rows)
}
#[pyfunction]
#[pyo3(name="save_preferences",signature=(profile, rows, data))]
fn save_preferences_py<'p>(
    profile: Value<'p>,
    rows: Value<'p>,
    data: Value<'p>,
) -> PyResult<Value<'p>> {
    port::save_preferences(profile, rows, data)
}
#[pyfunction]
#[pyo3(name="neighbor_index",signature=(pos, action, count))]
fn neighbor_index_py<'p>(
    pos: Value<'p>,
    action: Value<'p>,
    count: Value<'p>,
) -> PyResult<Value<'p>> {
    port::neighbor_index(pos, action, count)
}
#[pyfunction]
#[pyo3(name="update_rows",signature=(rows, key, action))]
fn update_rows_py<'p>(rows: Value<'p>, key: Value<'p>, action: Value<'p>) -> PyResult<Value<'p>> {
    port::update_rows(rows, key, action)
}
#[pyfunction]
#[pyo3(name="channel_update",signature=(profile, rows, key, action, data))]
fn channel_update_py<'p>(
    profile: Value<'p>,
    rows: Value<'p>,
    key: Value<'p>,
    action: Value<'p>,
    data: Value<'p>,
) -> PyResult<Value<'p>> {
    port::channel_update(profile, rows, key, action, data)
}
#[pyfunction]
#[pyo3(name="editor_toggle",signature=(rows, key, action))]
fn editor_toggle_py<'p>(rows: Value<'p>, key: Value<'p>, action: Value<'p>) -> PyResult<Value<'p>> {
    port::editor_toggle(rows, key, action)
}
#[pyfunction]
#[pyo3(name="bulk_inclusion",signature=(rows, action))]
fn bulk_inclusion_py<'p>(rows: Value<'p>, action: Value<'p>) -> PyResult<Value<'p>> {
    port::bulk_inclusion(rows, action)
}
#[pyfunction]
#[pyo3(name="remote_channel_action_gate",signature=(key, operation))]
fn remote_channel_action_gate_py<'p>(key: Value<'p>, operation: Value<'p>) -> PyResult<Value<'p>> {
    port::remote_channel_action_gate(key, operation)
}
#[pyfunction]
#[pyo3(name="channel_manager_opens",signature=(scanned))]
fn channel_manager_opens_py<'p>(scanned: Value<'p>) -> PyResult<bool> {
    port::channel_manager_opens(scanned)
}
#[pyfunction]
#[pyo3(name="editor_save_outcome",signature=(*args, **kwargs))]
fn editor_save_outcome_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, pyo3::types::PyTuple>,
    kwargs: Option<&Bound<'p, pyo3::types::PyDict>>,
) -> PyResult<Value<'p>> {
    let bound = bind_args(
        args,
        kwargs,
        "editor_save_outcome",
        &["error"],
        &[],
        &[py.None().into_bound(py)],
        false,
    )
    .map_err(crate::error)?;
    port::editor_save_outcome(bound[0].clone())
}
#[pyfunction]
#[pyo3(name="editor_accepted",signature=(dialog_result))]
fn editor_accepted_py<'p>(dialog_result: Value<'p>) -> PyResult<bool> {
    port::editor_accepted(dialog_result)
}
#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::profile_key_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::current_profile_key_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::channel_key_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::service_type_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::preferences_oversized_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::preferences_version_ok_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::empty_preferences_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::default_preferences_file_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::load_preferences_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::default_included_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::default_order_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::new_after_scan_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::preference_rows_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::row_counter_sentence_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::row_matches_filter_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::saved_entries_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::saved_profile_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::save_preferences_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::neighbor_index_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::update_rows_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::channel_update_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::editor_toggle_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::bulk_inclusion_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::remote_channel_action_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::channel_manager_opens_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::editor_save_outcome_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::editor_accepted_py, m)?)?;
    Ok(())
}
