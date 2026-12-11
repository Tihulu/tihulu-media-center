//! Python bindings for `radio_capture.py`: generated from the signatures in `port.rs` by rust-anything.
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
/// defaults are not `None`'s behaviour (an absent second-admission flag is
/// the frozen True, an explicit None is the falsy flag the frozen `if` sees),
/// so every parameter is bound by name and the frozen default fills only the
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

fn error(message: String) -> PyErr {
    use pyo3::exceptions as e;
    const ORIGINAL_PACKAGES: &[&str] = &["radio_capture"];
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

fn validate_capture_budget_inner(
    samples_per_second: Bound<'_, PyAny>,
    queue_size: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let samples_per_second: serde_json::Value =
        crate::pyconv::FromPy::from_py(&samples_per_second)?;
    let queue_size: serde_json::Value = crate::pyconv::FromPy::from_py(&queue_size)?;
    let out = port::validate_capture_budget(samples_per_second, queue_size)?;
    Ok(out)
}

/// `validate_capture_budget`.
#[pyfunction]
#[pyo3(name = "validate_capture_budget", signature = (samples_per_second, queue_size))]
fn validate_capture_budget_py(
    py: Python<'_>,
    samples_per_second: Bound<'_, PyAny>,
    queue_size: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    validate_capture_budget_inner(samples_per_second, queue_size)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn window_seconds_inner(index: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let index: serde_json::Value = crate::pyconv::FromPy::from_py(&index)?;
    let out = port::window_seconds(index)?;
    Ok(out)
}

/// `window_seconds`.
#[pyfunction]
#[pyo3(name = "window_seconds", signature = (index))]
fn window_seconds_py(py: Python<'_>, index: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    window_seconds_inner(index)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn fresh_bytes_inner(
    index: Bound<'_, PyAny>,
    samples_per_second: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let index: serde_json::Value = crate::pyconv::FromPy::from_py(&index)?;
    let samples_per_second: serde_json::Value =
        crate::pyconv::FromPy::from_py(&samples_per_second)?;
    let out = port::fresh_bytes(index, samples_per_second)?;
    Ok(out)
}

/// `fresh_bytes`.
#[pyfunction]
#[pyo3(name = "fresh_bytes", signature = (index, samples_per_second))]
fn fresh_bytes_py(
    py: Python<'_>,
    index: Bound<'_, PyAny>,
    samples_per_second: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    fresh_bytes_inner(index, samples_per_second)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn carry_bytes_inner(samples_per_second: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let samples_per_second: serde_json::Value =
        crate::pyconv::FromPy::from_py(&samples_per_second)?;
    let out = port::carry_bytes(samples_per_second)?;
    Ok(out)
}

/// `carry_bytes`.
#[pyfunction]
#[pyo3(name = "carry_bytes", signature = (samples_per_second))]
fn carry_bytes_py(py: Python<'_>, samples_per_second: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    carry_bytes_inner(samples_per_second)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn is_short_read_inner(
    length: Bound<'_, PyAny>,
    samples_per_second: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let length: serde_json::Value = crate::pyconv::FromPy::from_py(&length)?;
    let samples_per_second: serde_json::Value =
        crate::pyconv::FromPy::from_py(&samples_per_second)?;
    let out = port::is_short_read(length, samples_per_second)?;
    Ok(out)
}

/// `is_short_read`.
#[pyfunction]
#[pyo3(name = "is_short_read", signature = (length, samples_per_second))]
fn is_short_read_py(
    py: Python<'_>,
    length: Bound<'_, PyAny>,
    samples_per_second: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    is_short_read_inner(length, samples_per_second)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn reader_stops_inner(
    stopping: Bound<'_, PyAny>,
    length: Bound<'_, PyAny>,
    samples_per_second: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let stopping: serde_json::Value = crate::pyconv::FromPy::from_py(&stopping)?;
    let length: serde_json::Value = crate::pyconv::FromPy::from_py(&length)?;
    let samples_per_second: serde_json::Value =
        crate::pyconv::FromPy::from_py(&samples_per_second)?;
    let out = port::reader_stops(stopping, length, samples_per_second)?;
    Ok(out)
}

/// `reader_stops`.
#[pyfunction]
#[pyo3(name = "reader_stops", signature = (stopping, length, samples_per_second))]
fn reader_stops_py(
    py: Python<'_>,
    stopping: Bound<'_, PyAny>,
    length: Bound<'_, PyAny>,
    samples_per_second: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    reader_stops_inner(stopping, length, samples_per_second)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn compose_window_inner(
    overlap: Bound<'_, PyAny>,
    fresh: Bound<'_, PyAny>,
    samples_per_second: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let overlap: serde_json::Value = crate::pyconv::FromPy::from_py(&overlap)?;
    let fresh: serde_json::Value = crate::pyconv::FromPy::from_py(&fresh)?;
    let samples_per_second: serde_json::Value =
        crate::pyconv::FromPy::from_py(&samples_per_second)?;
    let out = port::compose_window(overlap, fresh, samples_per_second)?;
    Ok(out)
}

/// `compose_window`.
#[pyfunction]
#[pyo3(name = "compose_window", signature = (overlap, fresh, samples_per_second))]
fn compose_window_py(
    py: Python<'_>,
    overlap: Bound<'_, PyAny>,
    fresh: Bound<'_, PyAny>,
    samples_per_second: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    compose_window_inner(overlap, fresh, samples_per_second)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn window_item_inner(
    index: Bound<'_, PyAny>,
    pcm: Bound<'_, PyAny>,
    captured_at: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let index: serde_json::Value = crate::pyconv::FromPy::from_py(&index)?;
    let pcm: serde_json::Value = crate::pyconv::FromPy::from_py(&pcm)?;
    let captured_at: serde_json::Value = crate::pyconv::FromPy::from_py(&captured_at)?;
    let out = port::window_item(index, pcm, captured_at)?;
    Ok(out)
}

/// `window_item`.
#[pyfunction]
#[pyo3(name = "window_item", signature = (index, pcm, captured_at))]
fn window_item_py(
    py: Python<'_>,
    index: Bound<'_, PyAny>,
    pcm: Bound<'_, PyAny>,
    captured_at: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    window_item_inner(index, pcm, captured_at)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn bounded_admission_inner(
    py: Python<'_>,
    held: Bound<'_, PyAny>,
    item: Bound<'_, PyAny>,
    capacity: Bound<'_, PyAny>,
    second_admission: serde_json::Value,
) -> Result<Py<PyAny>, String> {
    let mut held: serde_json::Value = crate::pyconv::FromPy::from_py(&held)?;
    let item: serde_json::Value = crate::pyconv::FromPy::from_py(&item)?;
    let capacity: serde_json::Value = crate::pyconv::FromPy::from_py(&capacity)?;
    let (ret, failure): (Py<PyAny>, Option<String>) =
        match port::bounded_admission(&mut held, item, capacity, second_admission) {
            Ok(out) => (
                crate::pyconv::ToPy::into_py(out, py).map_err(|e| e.to_string())?,
                None,
            ),
            Err(e) => (py.None(), Some(e)),
        };
    let after: Vec<Py<PyAny>> =
        vec![crate::pyconv::ToPy::into_py(held, py).map_err(|e| e.to_string())?];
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
        pyo3::types::PyString::new(py, "").into_any().unbind(),
        exception,
    ];
    pyo3::types::PyTuple::new(py, items)
        .map(|t| t.into_any().unbind())
        .map_err(|e| e.to_string())
}

/// `bounded_admission`.
#[pyfunction]
#[pyo3(name = "bounded_admission", signature = (*args, **kwargs))]
fn bounded_admission_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "bounded_admission",
        &["held", "item", "capacity", "second_admission"],
        &[0, 1, 2],
        &[serde_json::json!(true)],
        false,
    )
    .map_err(crate::error)?;
    bounded_admission_inner(
        py,
        crate::pyconv::ToPy::into_py(bound[0].clone(), py)?.into_bound(py),
        crate::pyconv::ToPy::into_py(bound[1].clone(), py)?.into_bound(py),
        crate::pyconv::ToPy::into_py(bound[2].clone(), py)?.into_bound(py),
        bound[3].clone(),
    )
    .map_err(crate::error)
}

fn window_limit_reached_inner(
    index: Bound<'_, PyAny>,
    max_windows: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let index: serde_json::Value = crate::pyconv::FromPy::from_py(&index)?;
    let max_windows: serde_json::Value = crate::pyconv::FromPy::from_py(&max_windows)?;
    let out = port::window_limit_reached(index, max_windows)?;
    Ok(out)
}

/// `window_limit_reached`.
#[pyfunction]
#[pyo3(name = "window_limit_reached", signature = (index, max_windows))]
fn window_limit_reached_py(
    py: Python<'_>,
    index: Bound<'_, PyAny>,
    max_windows: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    window_limit_reached_inner(index, max_windows)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn next_returns_none_inner(
    stopping: Bound<'_, PyAny>,
    finished: Bound<'_, PyAny>,
    empty: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let stopping: serde_json::Value = crate::pyconv::FromPy::from_py(&stopping)?;
    let finished: serde_json::Value = crate::pyconv::FromPy::from_py(&finished)?;
    let empty: serde_json::Value = crate::pyconv::FromPy::from_py(&empty)?;
    let out = port::next_returns_none(stopping, finished, empty)?;
    Ok(out)
}

/// `next_returns_none`.
#[pyfunction]
#[pyo3(name = "next_returns_none", signature = (stopping, finished, empty))]
fn next_returns_none_py(
    py: Python<'_>,
    stopping: Bound<'_, PyAny>,
    finished: Bound<'_, PyAny>,
    empty: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    next_returns_none_inner(stopping, finished, empty)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_capture_budget_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::window_seconds_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::fresh_bytes_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::carry_bytes_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::is_short_read_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::reader_stops_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::compose_window_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::window_item_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::bounded_admission_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::window_limit_reached_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::next_returns_none_py, m)?)?;
    Ok(())
}
