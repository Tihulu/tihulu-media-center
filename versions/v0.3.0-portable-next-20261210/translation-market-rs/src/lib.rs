//! Python bindings for `translation_market.py`: generated from the signatures in `port.rs` by rust-anything.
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
    const ORIGINAL_PACKAGES: &[&str] = &["translation_market"];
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

/// Bind the positional `code` and the optional keyword-only `nllb`.
fn bind_args(
    args: &Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<&Bound<'_, pyo3::types::PyDict>>,
) -> Result<(serde_json::Value, serde_json::Value), String> {
    let mut code = args.iter().next();
    let mut nllb = None;
    if let Some(kwargs) = kwargs {
        for (key, value) in kwargs.iter() {
            let key = key.extract::<String>().map_err(|e| e.to_string())?;
            match key.as_str() {
                "code" if code.is_some() => {
                    return Err(
                        "TypeError: language_code() got multiple values for argument 'code'".into(),
                    );
                }
                "code" => code = Some(value),
                "nllb" => nllb = Some(value),
                _ => {
                    return Err(format!(
                        "TypeError: language_code() got an unexpected keyword argument '{key}'"
                    ));
                }
            }
        }
    }
    if args.len() > 1 {
        let extra = if nllb.is_some() {
            " (and 1 keyword-only argument)"
        } else {
            ""
        };
        return Err(format!(
            "TypeError: language_code() takes 1 positional argument but {}{extra} were given",
            args.len()
        ));
    }
    let code =
        code.ok_or("TypeError: language_code() missing 1 required positional argument: 'code'")?;
    Ok((
        crate::pyconv::from_py(&code)?,
        nllb.as_ref()
            .map(crate::pyconv::from_py)
            .transpose()?
            .unwrap_or(false.into()),
    ))
}
#[pyfunction]
#[pyo3(name="language_code",signature=(*args, **kwargs))]
fn language_code_py(
    py: Python<'_>,
    args: &Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<&Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let (code, nllb) = bind_args(args, kwargs).map_err(error)?;
    crate::pyconv::ToPy::into_py(port::language_code(code, nllb).map_err(error)?, py)
}
fn translation_language_inner(code: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let code: serde_json::Value = crate::pyconv::FromPy::from_py(&code)?;
    let out = port::translation_language(code)?;
    Ok(out)
}

/// `translation_language`.
#[pyfunction]
#[pyo3(name = "translation_language", signature = (code))]
fn translation_language_py(py: Python<'_>, code: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    translation_language_inner(code)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn nllb_code_inner(language: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let language: serde_json::Value = crate::pyconv::FromPy::from_py(&language)?;
    let out = port::nllb_code(language)?;
    Ok(out)
}

/// `nllb_code`.
#[pyfunction]
#[pyo3(name = "nllb_code", signature = (language))]
fn nllb_code_py(py: Python<'_>, language: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    nllb_code_inner(language)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[pyfunction]
#[pyo3(name = "nllb_token_id")]
fn nllb_token_id_py<'py>(
    capability: Bound<'py, PyAny>,
    language: Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    port::nllb_token_id(&capability, &language)
}

fn installed_state_inner(
    marker_present: Bound<'_, PyAny>,
    weights_present: Bound<'_, PyAny>,
    config_present: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let marker_present: serde_json::Value = crate::pyconv::FromPy::from_py(&marker_present)?;
    let weights_present: serde_json::Value = crate::pyconv::FromPy::from_py(&weights_present)?;
    let config_present: serde_json::Value = crate::pyconv::FromPy::from_py(&config_present)?;
    let out = port::installed_state(marker_present, weights_present, config_present)?;
    Ok(out)
}

/// `installed_state`.
#[pyfunction]
#[pyo3(name = "installed_state", signature = (marker_present, weights_present, config_present))]
fn installed_state_py(
    py: Python<'_>,
    marker_present: Bound<'_, PyAny>,
    weights_present: Bound<'_, PyAny>,
    config_present: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    installed_state_inner(marker_present, weights_present, config_present)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn model_status_inner(
    installed: Bound<'_, PyAny>,
    path: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let installed: serde_json::Value = crate::pyconv::FromPy::from_py(&installed)?;
    let path: serde_json::Value = crate::pyconv::FromPy::from_py(&path)?;
    let out = port::model_status(installed, path)?;
    Ok(out)
}

/// `model_status`.
#[pyfunction]
#[pyo3(name = "model_status", signature = (installed, path))]
fn model_status_py(
    py: Python<'_>,
    installed: Bound<'_, PyAny>,
    path: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    model_status_inner(installed, path)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[pyfunction]
#[pyo3(name = "bounded_prefix")]
fn bounded_prefix_py<'py>(
    text: Bound<'py, PyAny>,
    limit: Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    port::bounded_prefix(&text, &limit)
}

#[pyfunction]
#[pyo3(name = "bounded_suffix")]
fn bounded_suffix_py<'py>(
    text: Bound<'py, PyAny>,
    limit: Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    port::bounded_suffix(&text, &limit)
}

fn install_root_refusal_inner(euid: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let out = port::install_root_refusal(crate::pyconv::from_py(&euid)?)?;
    Ok(out)
}

/// `install_root_refusal`.
#[pyfunction]
#[pyo3(name = "install_root_refusal", signature = (euid))]
fn install_root_refusal_py(py: Python<'_>, euid: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    install_root_refusal_inner(euid)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn install_storage_refusal_inner(
    root_is_symlink: Bound<'_, PyAny>,
    root_is_filesystem_root: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let root_is_symlink: serde_json::Value = crate::pyconv::FromPy::from_py(&root_is_symlink)?;
    let root_is_filesystem_root: serde_json::Value =
        crate::pyconv::FromPy::from_py(&root_is_filesystem_root)?;
    let out = port::install_storage_refusal(root_is_symlink, root_is_filesystem_root)?;
    Ok(out)
}

/// `install_storage_refusal`.
#[pyfunction]
#[pyo3(name = "install_storage_refusal", signature = (root_is_symlink, root_is_filesystem_root))]
fn install_storage_refusal_py(
    py: Python<'_>,
    root_is_symlink: Bound<'_, PyAny>,
    root_is_filesystem_root: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    install_storage_refusal_inner(root_is_symlink, root_is_filesystem_root)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn install_nested_refusal_inner(
    model_parent_is_root: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let model_parent_is_root: serde_json::Value =
        crate::pyconv::FromPy::from_py(&model_parent_is_root)?;
    let out = port::install_nested_refusal(model_parent_is_root)?;
    Ok(out)
}

/// `install_nested_refusal`.
#[pyfunction]
#[pyo3(name = "install_nested_refusal", signature = (model_parent_is_root))]
fn install_nested_refusal_py(
    py: Python<'_>,
    model_parent_is_root: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    install_nested_refusal_inner(model_parent_is_root)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn install_symlink_refusal_inner(
    model_is_symlink: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let model_is_symlink: serde_json::Value = crate::pyconv::FromPy::from_py(&model_is_symlink)?;
    let out = port::install_symlink_refusal(model_is_symlink)?;
    Ok(out)
}

/// `install_symlink_refusal`.
#[pyfunction]
#[pyo3(name = "install_symlink_refusal", signature = (model_is_symlink))]
fn install_symlink_refusal_py(
    py: Python<'_>,
    model_is_symlink: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    install_symlink_refusal_inner(model_is_symlink)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn listed_names(names: &[&str]) -> String {
    let quoted: Vec<String> = names.iter().map(|name| format!("'{}'", name)).collect();
    match quoted.split_last() {
        None => String::new(),
        Some((last, [])) => last.clone(),
        Some((last, head)) => format!("{} and {}", head.join(", "), last),
    }
}

#[pyfunction]
#[pyo3(name="install_refusal",signature=(*args, **kwargs))]
fn install_refusal_py(
    py: Python<'_>,
    args: &Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<&Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    const NAMES: [&str; 5] = [
        "euid",
        "root_is_symlink",
        "root_is_filesystem_root",
        "model_parent_is_root",
        "model_is_symlink",
    ];
    let mut values = [None, None, None, None, None];
    if let Some(kwargs) = kwargs {
        for (key, value) in kwargs.iter() {
            let key = key.extract::<String>()?;
            let index = NAMES.iter().position(|k| *k == key).ok_or_else(|| {
                error(format!(
                    "TypeError: install_refusal() got an unexpected keyword argument '{key}'"
                ))
            })?;
            values[index] = Some(crate::pyconv::from_py(&value).map_err(error)?);
        }
    }
    if !args.is_empty() {
        let given = args.len();
        let kws = kwargs.map_or(0, |kw| kw.len());
        let extra = if kws == 0 {
            String::new()
        } else {
            format!(
                " (and {kws} keyword-only argument{})",
                if kws == 1 { "" } else { "s" }
            )
        };
        let verb = if given == 1 && kws == 0 {
            "was"
        } else {
            "were"
        };
        return Err(error(format!(
            "TypeError: install_refusal() takes 0 positional arguments but {given}{extra} {verb} given"
        )));
    }
    let missing: Vec<_> = NAMES
        .iter()
        .zip(&values)
        .filter_map(|(name, v)| v.is_none().then_some(*name))
        .collect();
    if !missing.is_empty() {
        return Err(error(format!(
            "TypeError: install_refusal() missing {} required keyword-only argument{}: {}",
            missing.len(),
            if missing.len() == 1 { "" } else { "s" },
            listed_names(&missing)
        )));
    }
    let [euid, symlink, root, parent, model] = values.map(Option::unwrap_or_default);
    crate::pyconv::ToPy::into_py(
        port::install_refusal(euid, symlink, root, parent, model).map_err(error)?,
        py,
    )
}
#[pyfunction]
#[pyo3(name = "dependency_refusal")]
fn dependency_refusal_py<'py>(detail: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    port::dependency_refusal(&detail)
}

#[pyfunction]
#[pyo3(name = "download_refusal")]
fn download_refusal_py<'py>(detail: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    port::download_refusal(&detail)
}

fn install_files_refusal_inner(
    installed_after_download: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let installed_after_download: serde_json::Value =
        crate::pyconv::FromPy::from_py(&installed_after_download)?;
    let out = port::install_files_refusal(installed_after_download)?;
    Ok(out)
}

/// `install_files_refusal`.
#[pyfunction]
#[pyo3(name = "install_files_refusal", signature = (installed_after_download))]
fn install_files_refusal_py(
    py: Python<'_>,
    installed_after_download: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    install_files_refusal_inner(installed_after_download)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[pyfunction]
#[pyo3(name = "install_selftest_refusal")]
fn install_selftest_refusal_py<'py>(check: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    port::install_selftest_refusal(&check)
}

#[pyfunction]
#[pyo3(name = "install_success")]
fn install_success_py<'py>(check: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    port::install_success(&check)
}

fn selftest_preflight_refusal_inner(
    installed: Bound<'_, PyAny>,
    runtime_installed: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let installed: serde_json::Value = crate::pyconv::FromPy::from_py(&installed)?;
    let runtime_installed: serde_json::Value = crate::pyconv::FromPy::from_py(&runtime_installed)?;
    let out = port::selftest_preflight_refusal(installed, runtime_installed)?;
    Ok(out)
}

/// `selftest_preflight_refusal`.
#[pyfunction]
#[pyo3(name = "selftest_preflight_refusal", signature = (installed, runtime_installed))]
fn selftest_preflight_refusal_py(
    py: Python<'_>,
    installed: Bound<'_, PyAny>,
    runtime_installed: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    selftest_preflight_refusal_inner(installed, runtime_installed)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[pyfunction]
#[pyo3(name = "selftest_failure_reason")]
fn selftest_failure_reason_py<'py>(
    returncode: Bound<'py, PyAny>,
    stderr: Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    port::selftest_failure_reason(&returncode, &stderr)
}

#[pyfunction]
#[pyo3(name = "selftest_failure")]
fn selftest_failure_py<'py>(
    returncode: Bound<'py, PyAny>,
    stderr: Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    port::selftest_failure(&returncode, &stderr)
}

#[pyfunction]
#[pyo3(name = "selftest_outcome")]
fn selftest_outcome_py<'py>(payload: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    port::selftest_outcome(&payload)
}

#[pyfunction]
#[pyo3(name = "selftest_exception_reason")]
fn selftest_exception_reason_py<'py>(error: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    port::selftest_exception_reason(&error)
}

#[pyfunction]
#[pyo3(name = "download_missing_file")]
fn download_missing_file_py<'py>(present_names: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    port::download_missing_file(&present_names)
}

#[pyfunction]
#[pyo3(name = "checkpoint_size_refusal")]
fn checkpoint_size_refusal_py<'py>(size: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    port::checkpoint_size_refusal(&size)
}

#[pyfunction]
#[pyo3(name = "missing_model_file_refusal")]
fn missing_model_file_refusal_py<'py>(name: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    port::missing_model_file_refusal(&name)
}

fn missing_shared_embedding_refusal_inner() -> Result<serde_json::Value, String> {
    let out = port::missing_shared_embedding_refusal()?;
    Ok(out)
}

/// `missing_shared_embedding_refusal`.
#[pyfunction]
#[pyo3(name = "missing_shared_embedding_refusal", signature = ())]
fn missing_shared_embedding_refusal_py(py: Python<'_>) -> PyResult<Py<PyAny>> {
    missing_shared_embedding_refusal_inner()
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[pyfunction]
#[pyo3(name = "shared_embedding_key")]
fn shared_embedding_key_py<'py>(keys: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    port::shared_embedding_key(&keys)
}

#[pyfunction]
#[pyo3(name = "shared_embedding_shape_refusal")]
fn shared_embedding_shape_refusal_py<'py>(shape: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    port::shared_embedding_shape_refusal(&shape)
}

fn ready_marker_text_inner() -> Result<serde_json::Value, String> {
    let out = port::ready_marker_text()?;
    Ok(out)
}

/// `ready_marker_text`.
#[pyfunction]
#[pyo3(name = "ready_marker_text", signature = ())]
fn ready_marker_text_py(py: Python<'_>) -> PyResult<Py<PyAny>> {
    ready_marker_text_inner()
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn remove_refusal_inner(
    model_is_symlink: Bound<'_, PyAny>,
    marker_present: Bound<'_, PyAny>,
    model_parent_is_root: Bound<'_, PyAny>,
    root_is_filesystem_root: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let model_is_symlink: serde_json::Value = crate::pyconv::FromPy::from_py(&model_is_symlink)?;
    let marker_present: serde_json::Value = crate::pyconv::FromPy::from_py(&marker_present)?;
    let model_parent_is_root: serde_json::Value =
        crate::pyconv::FromPy::from_py(&model_parent_is_root)?;
    let root_is_filesystem_root: serde_json::Value =
        crate::pyconv::FromPy::from_py(&root_is_filesystem_root)?;
    let out = port::remove_refusal(
        model_is_symlink,
        marker_present,
        model_parent_is_root,
        root_is_filesystem_root,
    )?;
    Ok(out)
}

/// `remove_refusal`.
#[pyfunction]
#[pyo3(name = "remove_refusal", signature = (model_is_symlink, marker_present, model_parent_is_root, root_is_filesystem_root))]
fn remove_refusal_py(
    py: Python<'_>,
    model_is_symlink: Bound<'_, PyAny>,
    marker_present: Bound<'_, PyAny>,
    model_parent_is_root: Bound<'_, PyAny>,
    root_is_filesystem_root: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    remove_refusal_inner(
        model_is_symlink,
        marker_present,
        model_parent_is_root,
        root_is_filesystem_root,
    )
    .map_err(crate::error)
    .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn remove_success_inner() -> Result<serde_json::Value, String> {
    let out = port::remove_success()?;
    Ok(out)
}

/// `remove_success`.
#[pyfunction]
#[pyo3(name = "remove_success", signature = ())]
fn remove_success_py(py: Python<'_>) -> PyResult<Py<PyAny>> {
    remove_success_inner()
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::language_code_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::translation_language_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::nllb_code_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::nllb_token_id_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::installed_state_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::model_status_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::bounded_prefix_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::bounded_suffix_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::install_root_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::install_storage_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::install_nested_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::install_symlink_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::install_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::dependency_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::download_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::install_files_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::install_selftest_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::install_success_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::selftest_preflight_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::selftest_failure_reason_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::selftest_failure_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::selftest_outcome_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::selftest_exception_reason_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::download_missing_file_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::checkpoint_size_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::missing_model_file_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(
        crate::missing_shared_embedding_refusal_py,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(crate::shared_embedding_key_py, m)?)?;
    m.add_function(wrap_pyfunction!(
        crate::shared_embedding_shape_refusal_py,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(crate::ready_marker_text_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::remove_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::remove_success_py, m)?)?;
    Ok(())
}
