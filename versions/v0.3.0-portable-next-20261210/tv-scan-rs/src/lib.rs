//! Python bindings for `tv_scan.py`: generated from the signatures in `port.rs` by rust-anything.
//! Regenerate with `rust-anything refresh` after changing them.

#![allow(clippy::too_many_arguments)]
// Without the module (a front door links the crate as a plain library) nothing calls these.
#![cfg_attr(not(feature = "python-module"), allow(dead_code, unused_imports))]

use pyo3::prelude::*;
use serde_json::json;

pub mod js;
pub mod port;
pub mod pyconv;
pub mod pynum;

#[allow(unused_imports)]
use pynum::Num;

const ORIGINAL_PACKAGES: &[&str] = &["tv_scan"];

/// Parse a message containing `\u{XXXX}` sentinels and rebuild it as a Python
/// str with actual surrogate code points, using the `$codepoints` marker
/// path. The plain `\uXXXX` spelling (Python's own repr escape) is TEXT and
/// passes through unchanged (CP177: int()'s refusal spells the repr, while a
// message that embeds the VALUE carries the sentinel).
fn parse_surrogate_escapes(py: Python<'_>, message: &str) -> PyResult<Py<PyAny>> {
    let mut parts: Vec<(bool, String)> = Vec::new(); // (is_surrogate, content)
    let mut remaining = message;
    while let Some(idx) = remaining.find("\\u{") {
        if idx > 0 {
            parts.push((false, remaining[..idx].to_string()));
        }
        // The braced sentinel: \u{ + four hex digits + }
        let inner = remaining[idx + 3..].strip_suffix('}');
        if let Some(hex) = inner
            && hex.len() == 4
            && let Ok(cp) = u32::from_str_radix(hex, 16)
            && (0xD800..=0xDFFF).contains(&cp)
        {
            parts.push((true, format!("{{\"$codepoints\": [{}]}}", cp)));
            remaining = &remaining[idx + 3 + 5..];
            continue;
        }
        // Not a sentinel, treat as literal text
        parts.push((false, remaining[..idx + 2].to_string()));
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
/// defaults are not `None`'s behaviour, so every parameter is bound by name
/// and the frozen default fills only the absent ones.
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
            None => {
                let required_before = required.iter().filter(|r| **r < index).count();
                defaults[index - required_before].clone()
            }
        })
        .collect())
}

fn error(message: String) -> PyErr {
    use pyo3::exceptions as e;
    const ORIGINAL_PACKAGES: &[&str] = &["tv_scan"];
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
    let has_surrogate_escape = text.contains("\\u")
        && text.as_bytes().windows(6).any(|w| {
            w.len() == 6
                && w[0] == b'\\'
                && w[1] == b'u'
                && w[2].is_ascii_hexdigit()
                && w[3].is_ascii_hexdigit()
                && w[4].is_ascii_hexdigit()
                && w[5].is_ascii_hexdigit()
        });
    if has_surrogate_escape {
        Python::attach(|py| {
            match parse_surrogate_escapes(py, &text) {
                Ok(py_obj) => {
                    // Create the exception directly with the Python string object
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

fn key_error_py(_py: Python<'_>, py_str: Py<PyAny>) -> PyErr {
    // For KeyError with a string key, just use the string directly
    pyo3::exceptions::PyKeyError::new_err(py_str)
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

mod py_str {
    use pyo3::prelude::*;
    use pyo3::types::PyString;

    fn lone(obj: &Bound<'_, PyAny>) -> bool {
        obj.is_instance_of::<PyString>() && obj.extract::<String>().is_err()
    }

    fn refused(name: &str) -> PyErr {
        pyo3::exceptions::PyTypeError::new_err(format!(
            "argument '{name}': str holds a lone surrogate, which a Rust String cannot hold"
        ))
    }

    #[allow(dead_code)]
    fn one(obj: &Bound<'_, PyAny>, name: &str) -> PyResult<String> {
        obj.extract::<String>()
            .map_err(|e| if lone(obj) { refused(name) } else { e })
    }

    #[allow(dead_code)]
    fn optional(obj: &Bound<'_, PyAny>, name: &str) -> PyResult<Option<String>> {
        if obj.is_none() {
            Ok(None)
        } else {
            one(obj, name).map(Some)
        }
    }

    #[allow(dead_code)]
    fn list(obj: &Bound<'_, PyAny>, name: &str) -> PyResult<Vec<String>> {
        obj.extract::<Vec<String>>().map_err(|e| {
            let holds_lone = !obj.is_instance_of::<PyString>()
                && obj
                    .try_iter()
                    .is_ok_and(|items| items.flatten().any(|x| lone(&x)));
            if holds_lone { refused(name) } else { e }
        })
    }

    #[allow(dead_code)]
    pub fn one_source(obj: &Bound<'_, PyAny>) -> PyResult<String> {
        one(obj, "source")
    }
}

fn dvb_menu_actions_inner() -> Result<serde_json::Value, String> {
    let out = port::dvb_menu_actions()?;
    Ok(out)
}

/// `dvb_menu_actions`.
#[pyfunction]
#[pyo3(name = "dvb_menu_actions", signature = ())]
fn dvb_menu_actions_py(py: Python<'_>) -> PyResult<Py<PyAny>> {
    dvb_menu_actions_inner()
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn channels_menu_label_inner() -> Result<serde_json::Value, String> {
    let out = port::channels_menu_label()?;
    Ok(out)
}

/// `channels_menu_label`.
#[pyfunction]
#[pyo3(name = "channels_menu_label", signature = ())]
fn channels_menu_label_py(py: Python<'_>) -> PyResult<Py<PyAny>> {
    channels_menu_label_inner()
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn full_scan_request_decision_inner(
    scan_dialog_open: Bound<'_, PyAny>,
    live_device_owned: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let scan_dialog_open: serde_json::Value = crate::pyconv::FromPy::from_py(&scan_dialog_open)?;
    let live_device_owned: serde_json::Value = crate::pyconv::FromPy::from_py(&live_device_owned)?;
    let out = port::full_scan_request_decision(scan_dialog_open, live_device_owned)?;
    Ok(out)
}

/// `full_scan_request_decision`.
#[pyfunction]
#[pyo3(name = "full_scan_request_decision", signature = (scan_dialog_open, live_device_owned))]
fn full_scan_request_decision_py(
    py: Python<'_>,
    scan_dialog_open: Bound<'_, PyAny>,
    live_device_owned: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    full_scan_request_decision_inner(scan_dialog_open, live_device_owned)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn full_scan_confirmed_inner(answer: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let answer: serde_json::Value = crate::pyconv::FromPy::from_py(&answer)?;
    let out = port::full_scan_confirmed(answer)?;
    Ok(out)
}

/// `full_scan_confirmed`.
#[pyfunction]
#[pyo3(name = "full_scan_confirmed", signature = (answer))]
fn full_scan_confirmed_py(py: Python<'_>, answer: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    full_scan_confirmed_inner(answer)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn full_scan_request_needs_confirmation_inner(
    live_device_owned: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let live_device_owned: serde_json::Value = crate::pyconv::FromPy::from_py(&live_device_owned)?;
    let out = port::full_scan_request_needs_confirmation(live_device_owned)?;
    Ok(out)
}

/// `full_scan_request_needs_confirmation`.
#[pyfunction]
#[pyo3(name = "full_scan_request_needs_confirmation", signature = (live_device_owned))]
fn full_scan_request_needs_confirmation_py(
    py: Python<'_>,
    live_device_owned: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    full_scan_request_needs_confirmation_inner(live_device_owned)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn full_scan_plan_inner(
    scan_dialog_open: serde_json::Value,
    live_device_owned: serde_json::Value,
    answer: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let out = port::full_scan_plan(scan_dialog_open, live_device_owned, answer)?;
    Ok(out)
}

/// `full_scan_plan`.
#[pyfunction]
#[pyo3(name = "full_scan_plan", signature = (*args, **kwargs))]
fn full_scan_plan_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "full_scan_plan",
        &["scan_dialog_open", "live_device_owned", "answer"],
        &[0, 1],
        &[json!(port::CONFIRM_DEFAULT_ANSWER)],
        false,
    )
    .map_err(crate::error)?;
    full_scan_plan_inner(bound[0].clone(), bound[1].clone(), bound[2].clone())
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn release_settle_delay_ms_inner() -> Result<serde_json::Value, String> {
    let out = port::release_settle_delay_ms()?;
    Ok(out)
}

/// `release_settle_delay_ms`.
#[pyfunction]
#[pyo3(name = "release_settle_delay_ms", signature = ())]
fn release_settle_delay_ms_py(py: Python<'_>) -> PyResult<Py<PyAny>> {
    release_settle_delay_ms_inner()
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn scan_dialog_open_decision_inner(
    scan_dialog_open: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let scan_dialog_open: serde_json::Value = crate::pyconv::FromPy::from_py(&scan_dialog_open)?;
    let out = port::scan_dialog_open_decision(scan_dialog_open)?;
    Ok(out)
}

/// `scan_dialog_open_decision`.
#[pyfunction]
#[pyo3(name = "scan_dialog_open_decision", signature = (scan_dialog_open))]
fn scan_dialog_open_decision_py(
    py: Python<'_>,
    scan_dialog_open: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    scan_dialog_open_decision_inner(scan_dialog_open)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn scan_dialog_window_contract_inner() -> Result<serde_json::Value, String> {
    let out = port::scan_dialog_window_contract()?;
    Ok(out)
}

/// `scan_dialog_window_contract`.
#[pyfunction]
#[pyo3(name = "scan_dialog_window_contract", signature = ())]
fn scan_dialog_window_contract_py(py: Python<'_>) -> PyResult<Py<PyAny>> {
    scan_dialog_window_contract_inner()
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn is_scanning_inner(internal_present: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let internal_present: serde_json::Value = crate::pyconv::FromPy::from_py(&internal_present)?;
    let out = port::is_scanning(internal_present)?;
    Ok(out)
}

/// `is_scanning`.
#[pyfunction]
#[pyo3(name = "is_scanning", signature = (internal_present))]
fn is_scanning_py(py: Python<'_>, internal_present: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    is_scanning_inner(internal_present)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn scan_owner_refusal_inner(
    action: serde_json::Value,
    scan_dialog_open: serde_json::Value,
    scanning: serde_json::Value,
    checked: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let out = port::scan_owner_refusal(action, scan_dialog_open, scanning, checked)?;
    Ok(out)
}

/// `scan_owner_refusal`.
#[pyfunction]
#[pyo3(name = "scan_owner_refusal", signature = (*args, **kwargs))]
fn scan_owner_refusal_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "scan_owner_refusal",
        &["action", "scan_dialog_open", "scanning", "checked"],
        &[0, 1, 2],
        &[json!(true)],
        false,
    )
    .map_err(crate::error)?;
    scan_owner_refusal_inner(
        bound[0].clone(),
        bound[1].clone(),
        bound[2].clone(),
        bound[3].clone(),
    )
    .map_err(crate::error)
    .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn scan_dialog_teardown_steps_inner(
    device: Bound<'_, PyAny>,
    is_live: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let device: serde_json::Value = crate::pyconv::FromPy::from_py(&device)?;
    let is_live: serde_json::Value = crate::pyconv::FromPy::from_py(&is_live)?;
    let out = port::scan_dialog_teardown_steps(device, is_live)?;
    Ok(out)
}

/// `scan_dialog_teardown_steps`.
#[pyfunction]
#[pyo3(name = "scan_dialog_teardown_steps", signature = (device, is_live))]
fn scan_dialog_teardown_steps_py(
    py: Python<'_>,
    device: Bound<'_, PyAny>,
    is_live: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    scan_dialog_teardown_steps_inner(device, is_live)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn status_tick_allowed_inner(
    device_present: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let device_present: serde_json::Value = crate::pyconv::FromPy::from_py(&device_present)?;
    let out = port::status_tick_allowed(device_present)?;
    Ok(out)
}

/// `status_tick_allowed`.
#[pyfunction]
#[pyo3(name = "status_tick_allowed", signature = (device_present))]
fn status_tick_allowed_py(py: Python<'_>, device_present: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    status_tick_allowed_inner(device_present)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn found_channel_allowed_inner(
    channel_present: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let channel_present: serde_json::Value = crate::pyconv::FromPy::from_py(&channel_present)?;
    let out = port::found_channel_allowed(channel_present)?;
    Ok(out)
}

/// `found_channel_allowed`.
#[pyfunction]
#[pyo3(name = "found_channel_allowed", signature = (channel_present))]
fn found_channel_allowed_py(
    py: Python<'_>,
    channel_present: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    found_channel_allowed_inner(channel_present)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn scan_finish_allowed_inner(scanning: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let scanning: serde_json::Value = crate::pyconv::FromPy::from_py(&scanning)?;
    let out = port::scan_finish_allowed(scanning)?;
    Ok(out)
}

/// `scan_finish_allowed`.
#[pyfunction]
#[pyo3(name = "scan_finish_allowed", signature = (scanning))]
fn scan_finish_allowed_py(py: Python<'_>, scanning: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    scan_finish_allowed_inner(scanning)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn dialog_accepted_steps_inner(scanning: Bound<'_, PyAny>) -> Result<serde_json::Value, String> {
    let scanning: serde_json::Value = crate::pyconv::FromPy::from_py(&scanning)?;
    let out = port::dialog_accepted_steps(scanning)?;
    Ok(out)
}

/// `dialog_accepted_steps`.
#[pyfunction]
#[pyo3(name = "dialog_accepted_steps", signature = (scanning))]
fn dialog_accepted_steps_py(py: Python<'_>, scanning: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    dialog_accepted_steps_inner(scanning)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn default_scan_source_index_inner(
    is_gen2: Bound<'_, PyAny>,
    transmission_type: Bound<'_, PyAny>,
    configured_source: Bound<'_, PyAny>,
    source_index: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let is_gen2: serde_json::Value = crate::pyconv::FromPy::from_py(&is_gen2)?;
    let transmission_type: serde_json::Value = crate::pyconv::FromPy::from_py(&transmission_type)?;
    let configured_source: serde_json::Value = crate::pyconv::FromPy::from_py(&configured_source)?;
    let source_index: serde_json::Value = crate::pyconv::FromPy::from_py(&source_index)?;
    let out = port::default_scan_source_index(
        is_gen2,
        transmission_type,
        configured_source,
        source_index,
    )?;
    Ok(out)
}

/// `default_scan_source_index`.
#[pyfunction]
#[pyo3(name = "default_scan_source_index", signature = (is_gen2, transmission_type, configured_source, source_index))]
fn default_scan_source_index_py(
    py: Python<'_>,
    is_gen2: Bound<'_, PyAny>,
    transmission_type: Bound<'_, PyAny>,
    configured_source: Bound<'_, PyAny>,
    source_index: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    default_scan_source_index_inner(is_gen2, transmission_type, configured_source, source_index)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn auto_t2_normal_applies_inner(
    is_gen2: Bound<'_, PyAny>,
    transmission_type: Bound<'_, PyAny>,
    configured_source: Bound<'_, PyAny>,
) -> Result<serde_json::Value, String> {
    let is_gen2: serde_json::Value = crate::pyconv::FromPy::from_py(&is_gen2)?;
    let transmission_type: serde_json::Value = crate::pyconv::FromPy::from_py(&transmission_type)?;
    let configured_source: serde_json::Value = crate::pyconv::FromPy::from_py(&configured_source)?;
    let out = port::auto_t2_normal_applies(is_gen2, transmission_type, configured_source)?;
    Ok(out)
}

/// `auto_t2_normal_applies`.
#[pyfunction]
#[pyo3(name = "auto_t2_normal_applies", signature = (is_gen2, transmission_type, configured_source))]
fn auto_t2_normal_applies_py(
    py: Python<'_>,
    is_gen2: Bound<'_, PyAny>,
    transmission_type: Bound<'_, PyAny>,
    configured_source: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    auto_t2_normal_applies_inner(is_gen2, transmission_type, configured_source)
        .map_err(crate::error)
        .and_then(|v| crate::pyconv::ToPy::into_py(v, py))
}

fn sql_free_key_fixed_inner(source: Bound<'_, PyAny>) -> Result<String, String> {
    // The port takes the object as it arrives, not a str: Python's `in`
    // decides per shape (CP166: a bytes source is refused by `in` itself, a
    // container answers by membership).
    let source: serde_json::Value = crate::pyconv::FromPy::from_py(&source)?;
    let out = port::sql_free_key_fixed(source)?;
    Ok(out)
}

/// `sql_free_key_fixed`.
#[pyfunction]
#[pyo3(name = "sql_free_key_fixed", signature = (source))]
fn sql_free_key_fixed_py(source: Bound<'_, PyAny>) -> PyResult<String> {
    sql_free_key_fixed_inner(source).map_err(crate::error)
}

#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::dvb_menu_actions_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::channels_menu_label_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::full_scan_request_decision_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::full_scan_confirmed_py, m)?)?;
    m.add_function(wrap_pyfunction!(
        crate::full_scan_request_needs_confirmation_py,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(crate::full_scan_plan_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::release_settle_delay_ms_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::scan_dialog_open_decision_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::scan_dialog_window_contract_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::is_scanning_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::scan_owner_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::scan_dialog_teardown_steps_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::status_tick_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::found_channel_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::scan_finish_allowed_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::dialog_accepted_steps_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::default_scan_source_index_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::auto_t2_normal_applies_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::sql_free_key_fixed_py, m)?)?;
    Ok(())
}
