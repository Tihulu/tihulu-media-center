//! Python bindings for `model_market.py`: generated from the signatures in `port.rs` by rust-anything.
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
    const ORIGINAL_PACKAGES: &[&str] = &["model_market"];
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
#[pyo3(name="model_filename",signature=(key))]
fn model_filename_py<'p>(key: Value<'p>) -> PyResult<Value<'p>> {
    port::model_filename(key)
}
#[pyfunction]
#[pyo3(name="entry_refusal",signature=(key, catalog))]
fn entry_refusal_py<'p>(key: Value<'p>, catalog: Value<'p>) -> PyResult<Value<'p>> {
    port::entry_refusal(key, catalog)
}
#[pyfunction]
#[pyo3(name="model_file_path",signature=(root, filename))]
fn model_file_path_py<'p>(root: Value<'p>, filename: Value<'p>) -> PyResult<Value<'p>> {
    port::model_file_path(root, filename)
}
#[pyfunction]
#[pyo3(name="manifest_accepted",signature=(is_file, is_symlink, size_bytes))]
fn manifest_accepted_py<'p>(
    is_file: Value<'p>,
    is_symlink: Value<'p>,
    size_bytes: Value<'p>,
) -> PyResult<Value<'p>> {
    port::manifest_accepted(is_file, is_symlink, size_bytes)
}
#[pyfunction]
#[pyo3(name="verified_manifest_entry",signature=(key, desc))]
fn verified_manifest_entry_py<'p>(key: Value<'p>, desc: Value<'p>) -> PyResult<Value<'p>> {
    port::verified_manifest_entry(key, desc)
}
#[pyfunction]
#[pyo3(name="verified_manifest_catalog",signature=(saved))]
fn verified_manifest_catalog_py<'p>(saved: Value<'p>) -> PyResult<Value<'p>> {
    port::verified_manifest_catalog(saved)
}
#[pyfunction]
#[pyo3(name="refresh_metadata",signature=(catalog))]
fn refresh_metadata_py<'p>(catalog: Value<'p>) -> PyResult<Value<'p>> {
    port::refresh_metadata(catalog)
}
#[pyfunction]
#[pyo3(name="refresh_outcome",signature=(results))]
fn refresh_outcome_py<'p>(results: Value<'p>) -> PyResult<Value<'p>> {
    port::refresh_outcome(results)
}
#[pyfunction]
#[pyo3(name="add_local_guard_chain",signature=(key, catalog, source_is_dir, source_size))]
fn add_local_guard_chain_py<'p>(
    key: Value<'p>,
    catalog: Value<'p>,
    source_is_dir: Value<'p>,
    source_size: Value<'p>,
) -> PyResult<Value<'p>> {
    port::add_local_guard_chain(key, catalog, source_is_dir, source_size)
}
#[pyfunction]
#[pyo3(name="copy_size_refusal",signature=(total, max_bytes))]
fn copy_size_refusal_py<'p>(total: Value<'p>, max_bytes: Value<'p>) -> PyResult<Value<'p>> {
    port::copy_size_refusal(total, max_bytes)
}
#[pyfunction]
#[pyo3(name="digest_refusal",signature=(digest, expected_sha))]
fn digest_refusal_py<'p>(digest: Value<'p>, expected_sha: Value<'p>) -> PyResult<Value<'p>> {
    port::digest_refusal(digest, expected_sha)
}
#[pyfunction]
#[pyo3(name="download_entry_refusal",signature=(key, catalog))]
fn download_entry_refusal_py<'p>(key: Value<'p>, catalog: Value<'p>) -> PyResult<Value<'p>> {
    port::download_entry_refusal(key, catalog)
}
#[pyfunction]
#[pyo3(name="download_installed_refusal",signature=(already_installed))]
fn download_installed_refusal_py<'p>(already_installed: Value<'p>) -> PyResult<Value<'p>> {
    port::download_installed_refusal(already_installed)
}
#[pyfunction]
#[pyo3(name="download_guard_chain",signature=(key, catalog, already_installed))]
fn download_guard_chain_py<'p>(
    key: Value<'p>,
    catalog: Value<'p>,
    already_installed: Value<'p>,
) -> PyResult<Value<'p>> {
    port::download_guard_chain(key, catalog, already_installed)
}
#[pyfunction]
#[pyo3(name="download_redirect_refusal",signature=(final_url))]
fn download_redirect_refusal_py<'p>(final_url: Value<'p>) -> PyResult<Value<'p>> {
    port::download_redirect_refusal(final_url)
}
#[pyfunction]
#[pyo3(name="expected_download_length",signature=(raw_length, max_bytes))]
fn expected_download_length_py<'p>(
    raw_length: Value<'p>,
    max_bytes: Value<'p>,
) -> PyResult<Value<'p>> {
    port::expected_download_length(raw_length, max_bytes)
}
#[pyfunction]
#[pyo3(name="download_size_refusal",signature=(total, max_bytes))]
fn download_size_refusal_py<'p>(total: Value<'p>, max_bytes: Value<'p>) -> PyResult<Value<'p>> {
    port::download_size_refusal(total, max_bytes)
}
#[pyfunction]
#[pyo3(name="remove_symlink_refusal",signature=(key_is_symlink))]
fn remove_symlink_refusal_py<'p>(key_is_symlink: Value<'p>) -> PyResult<Value<'p>> {
    port::remove_symlink_refusal(key_is_symlink)
}
#[pyfunction]
#[pyo3(name="remove_guard_chain",signature=(key, catalog, key_is_symlink))]
fn remove_guard_chain_py<'p>(
    key: Value<'p>,
    catalog: Value<'p>,
    key_is_symlink: Value<'p>,
) -> PyResult<Value<'p>> {
    port::remove_guard_chain(key, catalog, key_is_symlink)
}
#[pyfunction]
#[pyo3(name="capability_report",signature=(devices, speech, argos_pairs, models))]
fn capability_report_py<'p>(
    devices: Value<'p>,
    speech: Value<'p>,
    argos_pairs: Value<'p>,
    models: Value<'p>,
) -> PyResult<Value<'p>> {
    port::capability_report(devices, speech, argos_pairs, models)
}
#[pyfunction]
#[pyo3(name="parse_remote_catalog",signature=(*args, **kwargs))]
fn parse_remote_catalog_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, pyo3::types::PyTuple>,
    kwargs: Option<&Bound<'p, pyo3::types::PyDict>>,
) -> PyResult<Value<'p>> {
    let bound = bind_args(
        args,
        kwargs,
        "parse_remote_catalog",
        &["entries", "search"],
        &[0],
        &[pyo3::types::PyString::new(py, "").into_any()],
        false,
    )
    .map_err(crate::error)?;
    port::parse_remote_catalog(bound[0].clone(), bound[1].clone())
}
#[pyfunction]
#[pyo3(name="remote_index_host_refusal",signature=(url))]
fn remote_index_host_refusal_py<'p>(url: Value<'p>) -> PyResult<Value<'p>> {
    port::remote_index_host_refusal(url)
}
#[pyfunction]
#[pyo3(name="remote_index_length_refusal",signature=(content_length))]
fn remote_index_length_refusal_py<'p>(content_length: Value<'p>) -> PyResult<Value<'p>> {
    port::remote_index_length_refusal(content_length)
}
#[pyfunction]
#[pyo3(name="remote_index_size_refusal",signature=(payload_length))]
fn remote_index_size_refusal_py<'p>(payload_length: Value<'p>) -> PyResult<Value<'p>> {
    port::remote_index_size_refusal(payload_length)
}
#[pyfunction]
#[pyo3(name="argos_pair_refusal",signature=(source, target))]
fn argos_pair_refusal_py<'p>(source: Value<'p>, target: Value<'p>) -> PyResult<Value<'p>> {
    port::argos_pair_refusal(source, target)
}
#[pyfunction]
#[pyo3(name="argos_lookup_refusal",signature=(found))]
fn argos_lookup_refusal_py<'p>(found: Value<'p>) -> PyResult<Value<'p>> {
    port::argos_lookup_refusal(found)
}
#[pyfunction]
#[pyo3(name="argos_pair_label",signature=(source, target))]
fn argos_pair_label_py<'p>(source: Value<'p>, target: Value<'p>) -> PyResult<Value<'p>> {
    port::argos_pair_label(source, target)
}
#[pyfunction]
#[pyo3(name="argos_available_entries",signature=(packages))]
fn argos_available_entries_py<'p>(packages: Value<'p>) -> PyResult<Value<'p>> {
    port::argos_available_entries(packages)
}
#[pyfunction]
#[pyo3(name="argos_installed_entries",signature=(packages))]
fn argos_installed_entries_py<'p>(packages: Value<'p>) -> PyResult<Value<'p>> {
    port::argos_installed_entries(packages)
}
#[pyfunction]
#[pyo3(name="argos_single_package_refusal",signature=(installed_count))]
fn argos_single_package_refusal_py<'p>(installed_count: Value<'p>) -> PyResult<Value<'p>> {
    port::argos_single_package_refusal(installed_count)
}
#[pyfunction]
#[pyo3(name="argos_home_refusal",signature=(location, home))]
fn argos_home_refusal_py<'p>(location: Value<'p>, home: Value<'p>) -> PyResult<Value<'p>> {
    port::argos_home_refusal(location, home)
}
#[pyfunction]
#[pyo3(name="argos_remove_guard_chain",signature=(installed_count, location, home))]
fn argos_remove_guard_chain_py<'p>(
    installed_count: Value<'p>,
    location: Value<'p>,
    home: Value<'p>,
) -> PyResult<Value<'p>> {
    port::argos_remove_guard_chain(installed_count, location, home)
}
#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::model_filename_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::entry_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::model_file_path_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::manifest_accepted_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::verified_manifest_entry_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::verified_manifest_catalog_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::refresh_metadata_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::refresh_outcome_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::add_local_guard_chain_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::copy_size_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::digest_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::download_entry_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::download_installed_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::download_guard_chain_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::download_redirect_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::expected_download_length_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::download_size_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::remove_symlink_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::remove_guard_chain_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::capability_report_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::parse_remote_catalog_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::remote_index_host_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::remote_index_length_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::remote_index_size_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::argos_pair_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::argos_lookup_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::argos_pair_label_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::argos_available_entries_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::argos_installed_entries_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::argos_single_package_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::argos_home_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::argos_remove_guard_chain_py, m)?)?;
    Ok(())
}
