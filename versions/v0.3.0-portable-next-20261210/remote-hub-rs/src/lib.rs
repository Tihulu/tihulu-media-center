//! Python bindings for `remote_hub.py`: generated from the signatures in `port.rs` by rust-anything.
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
    const ORIGINAL_PACKAGES: &[&str] = &["remote_hub"];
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

fn native_pid_allowed_inner(pid: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let pid: serde_json::Value = crate::pyconv::FromPy::from_py(&pid)?;
    let out = port::native_pid_allowed(pid)?;
    Ok(out)
}

/// `native_pid_allowed`.
#[pyfunction]
#[pyo3(name = "native_pid_allowed", signature = (pid))]
fn native_pid_allowed_py(py: Python<'_>, pid: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    native_pid_allowed_inner(pid)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn welle_port_allowed_inner(port: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let port: serde_json::Value = crate::pyconv::FromPy::from_py(&port)?;
    let out = port::welle_port_allowed(port)?;
    Ok(out)
}

/// `welle_port_allowed`.
#[pyfunction]
#[pyo3(name = "welle_port_allowed", signature = (port))]
fn welle_port_allowed_py(py: Python<'_>, port: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    welle_port_allowed_inner(port)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn hub_port_allowed_inner(port: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let port: serde_json::Value = crate::pyconv::FromPy::from_py(&port)?;
    let out = port::hub_port_allowed(port)?;
    Ok(out)
}

/// `hub_port_allowed`.
#[pyfunction]
#[pyo3(name = "hub_port_allowed", signature = (port))]
fn hub_port_allowed_py(py: Python<'_>, port: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    hub_port_allowed_inner(port)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[pyfunction]
#[pyo3(name = "bind_allowed", signature = (*args, **kwargs))]
fn bind_allowed_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "bind_allowed",
        &["bind", "unsafe_lan"],
        &[0],
        &[serde_json::Value::Bool(false)],
        false,
    )
    .map_err(crate::error)?;
    port::bind_allowed(bound[0].clone(), bound[1].clone())
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[pyfunction]
#[pyo3(name = "catalog_entry_allowed", signature = (*args, **kwargs))]
fn catalog_entry_allowed_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "catalog_entry_allowed",
        &["path", "root", "extensions"],
        &[0, 1],
        &[serde_json::Value::Null],
        false,
    )
    .map_err(crate::error)?;
    port::catalog_entry_allowed(bound[0].clone(), bound[1].clone(), bound[2].clone())
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn catalog_kind_inner(path: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let path: serde_json::Value = crate::pyconv::FromPy::from_py(&path)?;
    let out = port::catalog_kind(path)?;
    Ok(out)
}

/// `catalog_kind`.
#[pyfunction]
#[pyo3(name = "catalog_kind", signature = (path))]
fn catalog_kind_py(py: Python<'_>, path: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    catalog_kind_inner(path)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn dab_sid_allowed_inner(sid: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let sid: serde_json::Value = crate::pyconv::FromPy::from_py(&sid)?;
    let out = port::dab_sid_allowed(sid)?;
    Ok(out)
}

/// `dab_sid_allowed`.
#[pyfunction]
#[pyo3(name = "dab_sid_allowed", signature = (sid))]
fn dab_sid_allowed_py(py: Python<'_>, sid: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    dab_sid_allowed_inner(sid)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn dab_stream_allowed_inner(stream: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let stream: serde_json::Value = crate::pyconv::FromPy::from_py(&stream)?;
    let out = port::dab_stream_allowed(stream)?;
    Ok(out)
}

/// `dab_stream_allowed`.
#[pyfunction]
#[pyo3(name = "dab_stream_allowed", signature = (stream))]
fn dab_stream_allowed_py(py: Python<'_>, stream: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    dab_stream_allowed_inner(stream)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn dab_entry_inner(entry: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let entry: serde_json::Value = crate::pyconv::FromPy::from_py(&entry)?;
    let out = port::dab_entry(entry)?;
    Ok(out)
}

/// `dab_entry`.
#[pyfunction]
#[pyo3(name = "dab_entry", signature = (entry))]
fn dab_entry_py(py: Python<'_>, entry: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    dab_entry_inner(entry)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn dab_services_inner(entries: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let entries: serde_json::Value = crate::pyconv::FromPy::from_py(&entries)?;
    let out = port::dab_services(entries)?;
    Ok(out)
}

/// `dab_services`.
#[pyfunction]
#[pyo3(name = "dab_services", signature = (entries))]
fn dab_services_py(py: Python<'_>, entries: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    dab_services_inner(entries)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn sniff_image_inner(data: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let data: serde_json::Value = crate::pyconv::FromPy::from_py(&data)?;
    let out = port::sniff_image(data)?;
    Ok(out)
}

/// `sniff_image`.
#[pyfunction]
#[pyo3(name = "sniff_image", signature = (data))]
fn sniff_image_py(py: Python<'_>, data: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    sniff_image_inner(data)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn image_gate_inner(
    identifier: Bound<'_, PyAny>,
    path: Bound<'_, PyAny>,
    root: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let identifier: serde_json::Value = crate::pyconv::FromPy::from_py(&identifier)?;
    let path: serde_json::Value = crate::pyconv::FromPy::from_py(&path)?;
    let root: serde_json::Value = crate::pyconv::FromPy::from_py(&root)?;
    let out = port::image_gate(identifier, path, root)?;
    Ok(out)
}

/// `image_gate`.
#[pyfunction]
#[pyo3(name = "image_gate", signature = (identifier, path, root))]
fn image_gate_py(
    py: Python<'_>,
    identifier: Bound<'_, PyAny>,
    path: Bound<'_, PyAny>,
    root: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    image_gate_inner(identifier, path, root)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn slide_size_ok_inner(size: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let size: serde_json::Value = crate::pyconv::FromPy::from_py(&size)?;
    let out = port::slide_size_ok(size)?;
    Ok(out)
}

/// `slide_size_ok`.
#[pyfunction]
#[pyo3(name = "slide_size_ok", signature = (size))]
fn slide_size_ok_py(py: Python<'_>, size: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    slide_size_ok_inner(size)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn segment_size_ok_inner(size: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let size: serde_json::Value = crate::pyconv::FromPy::from_py(&size)?;
    let out = port::segment_size_ok(size)?;
    Ok(out)
}

/// `segment_size_ok`.
#[pyfunction]
#[pyo3(name = "segment_size_ok", signature = (size))]
fn segment_size_ok_py(py: Python<'_>, size: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    segment_size_ok_inner(size)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn recent_failures_inner(
    attempts: Bound<'_, PyAny>,
    now: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let attempts: serde_json::Value = crate::pyconv::FromPy::from_py(&attempts)?;
    let now = crate::pyconv::FromPy::from_py(&now)?;
    let out = port::recent_failures(attempts, now)?;
    Ok(out)
}

/// `recent_failures`.
#[pyfunction]
#[pyo3(name = "recent_failures", signature = (attempts, now))]
fn recent_failures_py(
    py: Python<'_>,
    attempts: Bound<'_, PyAny>,
    now: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    recent_failures_inner(attempts, now)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn pairing_allowed_inner(
    attempts: Bound<'_, PyAny>,
    now: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let attempts: serde_json::Value = crate::pyconv::FromPy::from_py(&attempts)?;
    let now: serde_json::Value = crate::pyconv::FromPy::from_py(&now)?;
    let out = port::pairing_allowed(attempts, now)?;
    Ok(out)
}

/// `pairing_allowed`.
#[pyfunction]
#[pyo3(name = "pairing_allowed", signature = (attempts, now))]
fn pairing_allowed_py(
    py: Python<'_>,
    attempts: Bound<'_, PyAny>,
    now: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    pairing_allowed_inner(attempts, now)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn pin_matches_inner(
    expected: Bound<'_, PyAny>,
    supplied: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let expected: serde_json::Value = crate::pyconv::FromPy::from_py(&expected)?;
    let supplied: serde_json::Value = crate::pyconv::FromPy::from_py(&supplied)?;
    let out = port::pin_matches(expected, supplied)?;
    Ok(out)
}

/// `pin_matches`.
#[pyfunction]
#[pyo3(name = "pin_matches", signature = (expected, supplied))]
fn pin_matches_py(
    py: Python<'_>,
    expected: Bound<'_, PyAny>,
    supplied: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    pin_matches_inner(expected, supplied)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn session_live_inner(
    session: Bound<'_, PyAny>,
    now: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let session: serde_json::Value = crate::pyconv::FromPy::from_py(&session)?;
    let now: serde_json::Value = crate::pyconv::FromPy::from_py(&now)?;
    let out = port::session_live(session, now)?;
    Ok(out)
}

/// `session_live`.
#[pyfunction]
#[pyo3(name = "session_live", signature = (session, now))]
fn session_live_py(
    py: Python<'_>,
    session: Bound<'_, PyAny>,
    now: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    session_live_inner(session, now)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn session_expiry_inner(now: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let now: serde_json::Value = crate::pyconv::FromPy::from_py(&now)?;
    let out = port::session_expiry(now)?;
    Ok(out)
}

/// `session_expiry`.
#[pyfunction]
#[pyo3(name = "session_expiry", signature = (now))]
fn session_expiry_py(py: Python<'_>, now: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    session_expiry_inner(now)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn post_body_allowed_inner(length: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let length: serde_json::Value = crate::pyconv::FromPy::from_py(&length)?;
    let out = port::post_body_allowed(length)?;
    Ok(out)
}

/// `post_body_allowed`.
#[pyfunction]
#[pyo3(name = "post_body_allowed", signature = (length))]
fn post_body_allowed_py(py: Python<'_>, length: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    post_body_allowed_inner(length)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn origin_allowed_inner(
    origin: Bound<'_, PyAny>,
    host: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let origin: serde_json::Value = crate::pyconv::FromPy::from_py(&origin)?;
    let host: serde_json::Value = crate::pyconv::FromPy::from_py(&host)?;
    let out = port::origin_allowed(origin, host)?;
    Ok(out)
}

/// `origin_allowed`.
#[pyfunction]
#[pyo3(name = "origin_allowed", signature = (origin, host))]
fn origin_allowed_py(
    py: Python<'_>,
    origin: Bound<'_, PyAny>,
    host: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    origin_allowed_inner(origin, host)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn payload_object_inner(payload: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let payload: serde_json::Value = crate::pyconv::FromPy::from_py(&payload)?;
    let out = port::payload_object(payload)?;
    Ok(out)
}

/// `payload_object`.
#[pyfunction]
#[pyo3(name = "payload_object", signature = (payload))]
fn payload_object_py(py: Python<'_>, payload: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    payload_object_inner(payload)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn hls_name_allowed_inner(name: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let name: serde_json::Value = crate::pyconv::FromPy::from_py(&name)?;
    let out = port::hls_name_allowed(name)?;
    Ok(out)
}

/// `hls_name_allowed`.
#[pyfunction]
#[pyo3(name = "hls_name_allowed", signature = (name))]
fn hls_name_allowed_py(py: Python<'_>, name: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    hls_name_allowed_inner(name)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn hls_mime_inner(name: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let name: serde_json::Value = crate::pyconv::FromPy::from_py(&name)?;
    let out = port::hls_mime(name)?;
    Ok(out)
}

/// `hls_mime`.
#[pyfunction]
#[pyo3(name = "hls_mime", signature = (name))]
fn hls_mime_py(py: Python<'_>, name: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    hls_mime_inner(name)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn playback_target_allowed_inner(target: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let target: serde_json::Value = crate::pyconv::FromPy::from_py(&target)?;
    let out = port::playback_target_allowed(target)?;
    Ok(out)
}

/// `playback_target_allowed`.
#[pyfunction]
#[pyo3(name = "playback_target_allowed", signature = (target))]
fn playback_target_allowed_py(py: Python<'_>, target: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    playback_target_allowed_inner(target)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn source_kind_allowed_inner(kind: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let kind: serde_json::Value = crate::pyconv::FromPy::from_py(&kind)?;
    let out = port::source_kind_allowed(kind)?;
    Ok(out)
}

/// `source_kind_allowed`.
#[pyfunction]
#[pyo3(name = "source_kind_allowed", signature = (kind))]
fn source_kind_allowed_py(py: Python<'_>, kind: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    source_kind_allowed_inner(kind)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn start_gate_inner(
    kind: Bound<'_, PyAny>,
    identifier: Bound<'_, PyAny>,
    files: Bound<'_, PyAny>,
    target: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let kind: serde_json::Value = crate::pyconv::FromPy::from_py(&kind)?;
    let identifier: serde_json::Value = crate::pyconv::FromPy::from_py(&identifier)?;
    let files: serde_json::Value = crate::pyconv::FromPy::from_py(&files)?;
    let target: serde_json::Value = crate::pyconv::FromPy::from_py(&target)?;
    let out = port::start_gate(kind, identifier, files, target)?;
    Ok(out)
}

/// `start_gate`.
#[pyfunction]
#[pyo3(name = "start_gate", signature = (kind, identifier, files, target))]
fn start_gate_py(
    py: Python<'_>,
    kind: Bound<'_, PyAny>,
    identifier: Bound<'_, PyAny>,
    files: Bound<'_, PyAny>,
    target: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    start_gate_inner(kind, identifier, files, target)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[pyfunction]
#[pyo3(name = "control_gate", signature = (*args, **kwargs))]
fn control_gate_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "control_gate",
        &["action", "channel", "value"],
        &[0],
        &[serde_json::Value::Null, serde_json::Value::Null],
        false,
    )
    .map_err(crate::error)?;
    port::control_gate(bound[0].clone(), bound[1].clone(), bound[2].clone())
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn lyric_translations_ok_inner(
    observed: Bound<'_, PyAny>,
    translations: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let observed: serde_json::Value = crate::pyconv::FromPy::from_py(&observed)?;
    let translations: serde_json::Value = crate::pyconv::FromPy::from_py(&translations)?;
    let out = port::lyric_translations_ok(observed, translations)?;
    Ok(out)
}

/// `lyric_translations_ok`.
#[pyfunction]
#[pyo3(name = "lyric_translations_ok", signature = (observed, translations))]
fn lyric_translations_ok_py(
    py: Python<'_>,
    observed: Bound<'_, PyAny>,
    translations: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    lyric_translations_ok_inner(observed, translations)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn caption_content_kind_inner(
    observed: Bound<'_, PyAny>,
    translations: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let observed: serde_json::Value = crate::pyconv::FromPy::from_py(&observed)?;
    let translations: serde_json::Value = crate::pyconv::FromPy::from_py(&translations)?;
    let out = port::caption_content_kind(observed, translations)?;
    Ok(out)
}

/// `caption_content_kind`.
#[pyfunction]
#[pyo3(name = "caption_content_kind", signature = (observed, translations))]
fn caption_content_kind_py(
    py: Python<'_>,
    observed: Bound<'_, PyAny>,
    translations: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    caption_content_kind_inner(observed, translations)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::native_pid_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::welle_port_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::hub_port_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::bind_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::catalog_entry_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::catalog_kind_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::dab_sid_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::dab_stream_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::dab_entry_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::dab_services_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::sniff_image_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::image_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::slide_size_ok_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::segment_size_ok_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::recent_failures_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::pairing_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::pin_matches_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::session_live_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::session_expiry_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::post_body_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::origin_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::payload_object_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::hls_name_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::hls_mime_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::playback_target_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::source_kind_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::start_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::control_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::lyric_translations_ok_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::caption_content_kind_py, m)?)?;
    Ok(())
}
