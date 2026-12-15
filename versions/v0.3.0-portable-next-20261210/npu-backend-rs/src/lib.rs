//! Python bindings for `npu_backend.py`: generated from the signatures in `port.rs` by rust-anything.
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
    const ORIGINAL_PACKAGES: &[&str] = &["npu_backend"];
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

fn parse_architecture_inner(output: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let output: serde_json::Value = crate::pyconv::FromPy::from_py(&output)?;
    let out = port::parse_architecture(output)?;
    Ok(out)
}

/// `parse_architecture`.
#[pyfunction]
#[pyo3(name = "parse_architecture", signature = (output))]
fn parse_architecture_py(py: Python<'_>, output: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    parse_architecture_inner(output)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn readiness_inner(
    settings: Bound<'_, PyAny>,
    hardware: Bound<'_, PyAny>,
    runtime: Bound<'_, PyAny>,
    model_files: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    let settings: serde_json::Value = crate::pyconv::FromPy::from_py(&settings)?;
    let hardware: serde_json::Value = crate::pyconv::FromPy::from_py(&hardware)?;
    let runtime: serde_json::Value = crate::pyconv::FromPy::from_py(&runtime)?;
    let model_files: Option<serde_json::Value> = match &model_files {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::readiness(settings, hardware, runtime, model_files)?;
    Ok(out)
}

/// `readiness`.
#[pyfunction]
#[pyo3(name = "readiness", signature = (settings, *, hardware, runtime, model_files=None))]
fn readiness_py(
    py: Python<'_>,
    settings: Bound<'_, PyAny>,
    hardware: Bound<'_, PyAny>,
    runtime: Bound<'_, PyAny>,
    model_files: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    readiness_inner(settings, hardware, runtime, model_files)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn environment_inner(settings: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let settings: serde_json::Value = crate::pyconv::FromPy::from_py(&settings)?;
    let out = port::environment(settings)?;
    Ok(out)
}

/// `environment`.
#[pyfunction]
#[pyo3(name = "environment", signature = (settings))]
fn environment_py(py: Python<'_>, settings: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    environment_inner(settings)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn validate_language_inner(value: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let value: serde_json::Value = crate::pyconv::FromPy::from_py(&value)?;
    let out = port::validate_language(value)?;
    Ok(out)
}

/// `validate_language`.
#[pyfunction]
#[pyo3(name = "validate_language", signature = (value))]
fn validate_language_py(py: Python<'_>, value: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    validate_language_inner(value)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn choose_backend_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    // The selection is bound as a plain value: the frozen `selection not in
    // BACKENDS` refuses anything that is not one of the four strings, so the
    // port's own membership decides instead of a typed `str` extraction.
    let out = port::choose_backend(bound[0].clone(), bound[1].clone())?;
    Ok(out)
}

/// `choose_backend`.
///
/// `selection` defaults to `"auto"` in the source.
#[pyfunction]
#[pyo3(name = "choose_backend", signature = (*args, **kwargs))]
fn choose_backend_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "choose_backend",
        &["profile", "selection"],
        &[0],
        &[serde_json::json!("auto")],
        false,
    )
    .map_err(crate::error)?;
    choose_backend_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn hardware_issue_inner(
    key: Bound<'_, PyAny>,
    hardware: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let key: serde_json::Value = crate::pyconv::FromPy::from_py(&key)?;
    let hardware: serde_json::Value = crate::pyconv::FromPy::from_py(&hardware)?;
    let out = port::hardware_issue(key, hardware)?;
    Ok(out)
}

/// `hardware_issue`.
#[pyfunction]
#[pyo3(name = "hardware_issue", signature = (key, hardware))]
fn hardware_issue_py(
    py: Python<'_>,
    key: Bound<'_, PyAny>,
    hardware: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    hardware_issue_inner(key, hardware)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn profile_backend_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    // `hailo_ready` is bound as a plain value: the frozen `and hailo_ready`
    // takes the port's own truthiness of whatever the caller passed.
    let out = port::profile_backend(bound[0].clone(), bound[1].clone())?;
    Ok(out)
}

/// `profile_backend`.
///
/// `hailo_ready` defaults to `False` in the source.
#[pyfunction]
#[pyo3(name = "profile_backend", signature = (*args, **kwargs))]
fn profile_backend_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "profile_backend",
        &["key", "hailo_ready"],
        &[0],
        &[serde_json::json!(false)],
        false,
    )
    .map_err(crate::error)?;
    profile_backend_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn npu_engine_name_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    // Both flags are bound as plain values: the frozen `if hailo_ready` and
    // `if ov_ready` take the port's own truthiness of whatever the caller
    // passed, which a typed `bool` extraction would refuse as false.
    let out = port::npu_engine_name(bound[0].clone(), bound[1].clone())?;
    Ok(out)
}

/// `npu_engine_name`.
///
/// `hailo_ready` defaults to `False` in the source.
/// `ov_ready` defaults to `False` in the source.
#[pyfunction]
#[pyo3(name = "npu_engine_name", signature = (*args, **kwargs))]
fn npu_engine_name_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "npu_engine_name",
        &["hailo_ready", "ov_ready"],
        &[],
        &[serde_json::json!(false), serde_json::json!(false)],
        true,
    )
    .map_err(crate::error)?;
    npu_engine_name_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn npu_device_summary_inner(bound: Vec<serde_json::Value>) -> Result<serde_json::Value, String> {
    let out = port::npu_device_summary(
        bound[0].clone(),
        bound[1].clone(),
        bound[2].clone(),
        bound[3].clone(),
    )?;
    Ok(out)
}

/// `npu_device_summary`.
///
/// `hailo_devices` defaults to `()` in the source.
/// `intel_npu` defaults to `None` in the source.
/// `hailo_ready` defaults to `False` in the source.
/// `ov_ready` defaults to `False` in the source.
#[pyfunction]
#[pyo3(name = "npu_device_summary", signature = (*args, **kwargs))]
fn npu_device_summary_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "npu_device_summary",
        &["hailo_devices", "intel_npu", "hailo_ready", "ov_ready"],
        &[],
        &[
            serde_json::json!({"$tuple": []}),
            serde_json::Value::Null,
            serde_json::json!(false),
            serde_json::json!(false),
        ],
        false,
    )
    .map_err(crate::error)?;
    npu_device_summary_inner(bound)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn requested_backend_choice_inner(
    bound: Vec<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    // The backend is bound as a plain value: the frozen `== "off"` and `not
    // in CAPTION_BACKENDS` decide for themselves, and the language refusal
    // spells the language with the port's own `str()`.
    let out = port::requested_backend_choice(bound[0].clone(), bound[1].clone())?;
    Ok(out)
}

/// `requested_backend_choice`.
///
/// `requested_backend` defaults to `"auto"` in the source.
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

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::parse_architecture_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::readiness_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::environment_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_language_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::choose_backend_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::hardware_issue_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::profile_backend_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::npu_engine_name_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::npu_device_summary_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::requested_backend_choice_py, m)?)?;
    Ok(())
}
