//! Python bindings for `tv_epg.py`: generated from the signatures in `port.rs` by rust-anything.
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

/// Parse a message containing `\u{XXXX}` sentinels and rebuild it as a Python
/// str with actual surrogate code points, using the `$codepoints` marker
/// path. The plain `\uXXXX` spelling is Python's own repr escape and passes
/// through as TEXT (CP177: a KeyError's message is the key's repr, which
/// `ast.literal_eval` must read back).
fn parse_surrogate_escapes(py: Python<'_>, message: &str) -> PyResult<Py<PyAny>> {
    let mut parts: Vec<(bool, String)> = Vec::new(); // (is_surrogate, content)
    let mut remaining = message;
    while let Some(idx) = remaining.find("\\u{") {
        if idx > 0 {
            parts.push((false, remaining[..idx].to_string()));
        }
        // The sentinel is exactly `\u{` + four hex digits + `}`, wherever it
        // sits in the message (a trailing character must not hide it).
        let sentinel = remaining
            .get(idx + 3..idx + 7)
            .and_then(|hex| u32::from_str_radix(hex, 16).ok())
            .filter(|cp| (0xD800..=0xDFFF).contains(cp))
            .filter(|_| remaining.as_bytes().get(idx + 7) == Some(&b'}'));
        if let Some(cp) = sentinel {
            parts.push((true, format!("{{\"$codepoints\": [{}]}}", cp)));
            remaining = &remaining[idx + 8..];
            continue;
        }
        // Just the two escape characters: the prefix before them was already
        // pushed above (CP177 — the whole prefix pushed twice duplicated the
        // message).
        parts.push((false, remaining[idx..idx + 2].to_string()));
        remaining = &remaining[idx + 2..];
    }
    if !remaining.is_empty() {
        parts.push((false, remaining.to_string()));
    }

    // Build the Python string by concatenating parts
    let mut result: Option<Py<PyAny>> = None;
    for (is_surrogate, content) in parts {
        let part = if is_surrogate {
            // Parse the marker JSON and convert to Python str via pyconv
            let marker: serde_json::Value = serde_json::from_str(&content).unwrap();
            crate::pyconv::to_py(py, &marker)?
        } else {
            pyo3::types::PyString::new(py, &content).into_any().unbind()
        };
        result = match result {
            None => Some(part),
            Some(acc) => {
                let concat = acc
                    .bind(py)
                    .call_method1("__add__", (part.bind(py),))?
                    .unbind();
                Some(concat)
            }
        };
    }
    Ok(result.unwrap_or_else(|| pyo3::types::PyString::new(py, "").into_any().unbind()))
}

const ORIGINAL_PACKAGES: &[&str] = &["tv_epg"];

fn error(message: String) -> PyErr {
    use pyo3::exceptions as e;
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
    let kind = kind.to_string();
    let message = message.to_string();
    // If the message contains surrogate escapes (\udXXXX), parse them and build
    // a Python str with actual surrogate code points.
    let make_err = |text: String, kind: &str, message: &str| -> PyErr {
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
            _ => named_error(kind, &text)
                .unwrap_or_else(|| e::PyValueError::new_err(message.to_string())),
        }
    };
    // Check if the text contains surrogate escapes
    let has_surrogate_escape = text.contains("\\u{")
        && text.as_bytes().windows(8).any(|w| {
            w.len() == 8
                && w[0] == b'\\'
                && w[1] == b'u'
                && w[2] == b'{'
                && w[3].is_ascii_hexdigit()
                && w[4].is_ascii_hexdigit()
                && w[5].is_ascii_hexdigit()
                && w[6].is_ascii_hexdigit()
                && w[7] == b'}'
        });
    if has_surrogate_escape {
        Python::attach(|py| {
            match parse_surrogate_escapes(py, &text) {
                Ok(py_obj) => {
                    // py_obj is already Py<PyAny> which is Send + Sync
                    // Create the exception directly with the Python string object (Py<PyAny> implements PyErrArguments)
                    match kind.as_str() {
                        "TypeError" => e::PyTypeError::new_err(py_obj.clone_ref(py)),
                        "KeyError" => key_error_py(py, py_obj.clone_ref(py)),
                        "IndexError" => e::PyIndexError::new_err(py_obj.clone_ref(py)),
                        "OverflowError" => e::PyOverflowError::new_err(py_obj.clone_ref(py)),
                        "ZeroDivisionError" => {
                            e::PyZeroDivisionError::new_err(py_obj.clone_ref(py))
                        }
                        "AttributeError" => e::PyAttributeError::new_err(py_obj.clone_ref(py)),
                        "RuntimeError" => e::PyRuntimeError::new_err(py_obj.clone_ref(py)),
                        "NotImplementedError" => {
                            e::PyNotImplementedError::new_err(py_obj.clone_ref(py))
                        }
                        "LookupError" => e::PyLookupError::new_err(py_obj.clone_ref(py)),
                        "ArithmeticError" => e::PyArithmeticError::new_err(py_obj.clone_ref(py)),
                        "UnicodeError" => e::PyUnicodeError::new_err(py_obj.clone_ref(py)),
                        "ValueError" => e::PyValueError::new_err(py_obj.clone_ref(py)),
                        _ => named_error_py(py, &kind, py_obj.clone_ref(py))
                            .unwrap_or_else(|| e::PyValueError::new_err(py_obj.clone_ref(py))),
                    }
                }
                Err(_) => make_err(text, &kind, &message),
            }
        })
    } else {
        make_err(text, &kind, &message)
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
            .ok();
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
        return str.__repr__(self)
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

fn key_error_py(py: Python<'_>, py_str: Py<PyAny>) -> PyErr {
    // The message carries the key's repr (the port spells it, quotes and
    // all): read it back as the key itself, so `str(KeyError)` re-spells the
    // same repr (CP177: a surrogate key's repr escape decodes back to the
    // real character).
    let key: Py<PyAny> = py
        .import("ast")
        .ok()
        .and_then(|ast| ast.call_method1("literal_eval", (&py_str,)).ok())
        .map(|value| value.unbind())
        .unwrap_or(py_str);
    pyo3::exceptions::PyKeyError::new_err(key)
}

fn named_error_py(py: Python<'_>, kind: &str, py_str: Py<PyAny>) -> Option<PyErr> {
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
            Err(_) if ORIGINAL_PACKAGES.contains(&top) => py.import(module).ok()?.into_any(),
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
    let bound_str = py_str.bind(py);
    let value = match class.call1((bound_str,)) {
        Ok(value) if value.is_instance(&class).ok()? => value,
        _ => {
            let builtins = py.import("builtins").ok()?;
            let base_str = builtins
                .getattr("BaseException")
                .ok()?
                .getattr("__str__")
                .ok()?;
            let target = if class.getattr("__str__").ok()?.is(&base_str) {
                class.clone()
            } else {
                // Simplified: just use the class directly
                class.clone()
            };
            let value = target.call_method1("__new__", (&target, bound_str)).ok()?;
            if !value.is_instance(&class).ok()? {
                return None;
            }
            builtins
                .getattr("BaseException")
                .ok()?
                .getattr("args")
                .ok()?
                .call_method1("__set__", (&value, (bound_str,)))
                .ok()?;
            value
        }
    };
    Some(PyErr::from_value(value))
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

fn epg_table_qualifier_inner(name: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let name: serde_json::Value = crate::pyconv::FromPy::from_py(&name)?;
    let out = port::epg_table_qualifier(name)?;
    Ok(out)
}

/// `epg_table_qualifier`.
#[pyfunction]
#[pyo3(name = "epg_table_qualifier", signature = (name))]
fn epg_table_qualifier_py(py: Python<'_>, name: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    epg_table_qualifier_inner(name)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn epg_table_declaration_inner(name: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let name: serde_json::Value = crate::pyconv::FromPy::from_py(&name)?;
    let out = port::epg_table_declaration(name)?;
    Ok(out)
}

/// `epg_table_declaration`.
#[pyfunction]
#[pyo3(name = "epg_table_declaration", signature = (name))]
fn epg_table_declaration_py(py: Python<'_>, name: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    epg_table_declaration_inner(name)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn epg_genre_table_rewrite_inner(source: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let source: serde_json::Value = crate::pyconv::FromPy::from_py(&source)?;
    let out = port::epg_genre_table_rewrite(source)?;
    Ok(out)
}

/// `epg_genre_table_rewrite`.
#[pyfunction]
#[pyo3(name = "epg_genre_table_rewrite", signature = (source))]
fn epg_genre_table_rewrite_py(py: Python<'_>, source: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    epg_genre_table_rewrite_inner(source)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn epg_genre_call_rewrite_inner(
    name: Bound<'_, PyAny>,
    source: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let name: serde_json::Value = crate::pyconv::FromPy::from_py(&name)?;
    let source: serde_json::Value = crate::pyconv::FromPy::from_py(&source)?;
    let out = port::epg_genre_call_rewrite(name, source)?;
    Ok(out)
}

/// `epg_genre_call_rewrite`.
#[pyfunction]
#[pyo3(name = "epg_genre_call_rewrite", signature = (name, source))]
fn epg_genre_call_rewrite_py(
    py: Python<'_>,
    name: Bound<'_, PyAny>,
    source: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    epg_genre_call_rewrite_inner(name, source)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn epg_capability_row_inner(
    inventory: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    let inventory: Option<serde_json::Value> = match &inventory {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::epg_capability_row(inventory)?;
    Ok(out)
}

/// `epg_capability_row`.
#[pyfunction]
#[pyo3(name = "epg_capability_row", signature = (inventory=None))]
fn epg_capability_row_py(
    py: Python<'_>,
    inventory: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    epg_capability_row_inner(inventory)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn epg_scan_row_inner(availability: Option<Bound<'_, PyAny>>) -> Result<serde_json::Value, String> {
    let availability: Option<serde_json::Value> = match &availability {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::epg_scan_row(availability)?;
    Ok(out)
}

/// `epg_scan_row`.
#[pyfunction]
#[pyo3(name = "epg_scan_row", signature = (availability=None))]
fn epg_scan_row_py(py: Python<'_>, availability: Option<Bound<'_, PyAny>>) -> PyResult<Py<PyAny>> {
    epg_scan_row_inner(availability)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn epg_readiness_inner(
    inventory: Option<Bound<'_, PyAny>>,
    availability: Option<Bound<'_, PyAny>>,
) -> Result<serde_json::Value, String> {
    let inventory: Option<serde_json::Value> = match &inventory {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let availability: Option<serde_json::Value> = match &availability {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::epg_readiness(inventory, availability)?;
    Ok(out)
}

/// `epg_readiness`.
#[pyfunction]
#[pyo3(name = "epg_readiness", signature = (inventory=None, availability=None))]
fn epg_readiness_py(
    py: Python<'_>,
    inventory: Option<Bound<'_, PyAny>>,
    availability: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    epg_readiness_inner(inventory, availability)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::epg_table_qualifier_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::epg_table_declaration_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::epg_genre_table_rewrite_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::epg_genre_call_rewrite_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::epg_capability_row_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::epg_scan_row_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::epg_readiness_py, m)?)?;
    Ok(())
}
