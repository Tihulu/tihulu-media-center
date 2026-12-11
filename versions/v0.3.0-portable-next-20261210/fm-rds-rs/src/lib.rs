//! Python bindings for `fm_rds.py`: generated from the signatures in `port.rs` by rust-anything.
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
    const ORIGINAL_PACKAGES: &[&str] = &["fm_rds"];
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

use pyo3::IntoPyObjectExt;
use pyo3::types::{PyDict, PyTuple};
/// Bind only absent arguments to their defaults; explicit None is an operand.
fn bind_args<'p>(
    name: &str,
    args: &Bound<'p, PyTuple>,
    kwargs: Option<&Bound<'p, PyDict>>,
    params: &[&str],
    pos: usize,
    required: usize,
    defaults: Vec<Bound<'p, PyAny>>,
) -> PyResult<Vec<Bound<'p, PyAny>>> {
    let err = |text: String| crate::error(format!("TypeError: {name}() {text}"));
    let mut slots = vec![None; params.len()];
    let n = args.len();
    for (slot, value) in slots.iter_mut().zip(args.iter()).take(pos) {
        *slot = Some(value);
    }
    if let Some(kw) = kwargs {
        for (key, value) in kw.iter() {
            let key = key.extract::<String>()?;
            let i = params
                .iter()
                .position(|p| *p == key)
                .ok_or_else(|| err(format!("got an unexpected keyword argument '{key}'")))?;
            if slots[i].replace(value).is_some() {
                return Err(err(format!("got multiple values for argument '{key}'")));
            }
        }
    }
    if n > pos {
        let min = pos.min(required);
        let expected = if min == pos {
            pos.to_string()
        } else {
            format!("from {min} to {pos}")
        };
        let plural = if pos == 1 { "" } else { "s" };
        let kw = slots[pos..].iter().flatten().count();
        let verb = if n == 1 && kw == 0 { "was" } else { "were" };
        let given = if kw == 0 {
            n.to_string()
        } else {
            format!(
                "{n} positional argument{} (and {kw} keyword-only argument{})",
                if n == 1 { "" } else { "s" },
                if kw == 1 { "" } else { "s" }
            )
        };
        return Err(err(format!(
            "takes {expected} positional argument{plural} but {given} {verb} given"
        )));
    }
    for (slot, value) in slots[required..].iter_mut().zip(defaults) {
        if slot.is_none() {
            *slot = Some(value);
        }
    }
    for (kind, first, last) in [("positional", 0, pos), ("keyword-only", pos, params.len())] {
        let missing: Vec<_> = (first..last)
            .filter(|i| slots[*i].is_none())
            .map(|i| format!("'{}'", params[i]))
            .collect();
        if let Some((last, head)) = missing.split_last() {
            let names = match head {
                [] => last.clone(),
                [one] => format!("{one} and {last}"),
                _ => format!("{}, and {last}", head.join(", ")),
            };
            return Err(err(format!(
                "missing {} required {kind} argument{}: {names}",
                missing.len(),
                if missing.len() == 1 { "" } else { "s" }
            )));
        }
    }
    Ok(slots.into_iter().flatten().collect())
}
#[pyfunction(name = "station_label")]
fn station_label_py<'p>(
    py: Python<'p>,
    ps: &Bound<'p, PyAny>,
    hz: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::station_label(py, ps, hz)
}
#[pyfunction(name = "event_title")]
fn event_title_py<'p>(
    py: Python<'p>,
    rich: &Bound<'p, PyAny>,
    is_text: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::event_title(py, rich, is_text)
}
#[pyfunction(name = "validate_request")]
fn validate_request_py<'p>(
    py: Python<'p>,
    frequency_mhz: &Bound<'p, PyAny>,
    duration: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::validate_request(py, frequency_mhz, duration)
}
#[pyfunction(name = "validate_rds2_option")]
fn validate_rds2_option_py<'p>(
    py: Python<'p>,
    rds2_images: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::validate_rds2_option(py, rds2_images)
}
#[pyfunction(name = "availability")]
fn availability_py<'p>(
    py: Python<'p>,
    inventory: &Bound<'p, PyAny>,
    conflicts: &Bound<'p, PyAny>,
    lookup: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::availability(py, inventory, conflicts, lookup)
}
#[pyfunction(name="start_gate",signature=(*args, **kwargs))]
fn start_gate_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, PyTuple>,
    kwargs: Option<&Bound<'p, PyDict>>,
) -> PyResult<Bound<'p, PyAny>> {
    let values = bind_args(
        "start_gate",
        args,
        kwargs,
        &[
            "frequency_mhz",
            "duration",
            "rds2_images",
            "inventory",
            "conflicts",
            "lookup",
            "active",
        ],
        7,
        6,
        vec![false.into_bound_py_any(py)?],
    )?;
    port::start_gate(
        py, &values[0], &values[1], &values[2], &values[3], &values[4], &values[5], &values[6],
    )
}
#[pyfunction(name="build_commands",signature=(*args, **kwargs))]
fn build_commands_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, PyTuple>,
    kwargs: Option<&Bound<'p, PyDict>>,
) -> PyResult<Bound<'p, PyAny>> {
    let values = bind_args(
        "build_commands",
        args,
        kwargs,
        &["rtl_fm", "redsea", "hz", "rds2_images"],
        4,
        3,
        vec![false.into_bound_py_any(py)?],
    )?;
    port::build_commands(py, &values[0], &values[1], &values[2], &values[3])
}
#[pyfunction(name="decode_rds_group",signature=(*args, **kwargs))]
fn decode_rds_group_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, PyTuple>,
    kwargs: Option<&Bound<'p, PyDict>>,
) -> PyResult<Bound<'p, PyAny>> {
    let values = bind_args(
        "decode_rds_group",
        args,
        kwargs,
        &["group", "hz", "observed_at"],
        3,
        2,
        vec![py.None().into_bound(py)],
    )?;
    port::decode_rds_group(py, &values[0], &values[1], &values[2])
}
#[pyfunction(name = "rds2_image_group")]
fn rds2_image_group_py<'p>(py: Python<'p>, data: &Bound<'p, PyAny>) -> PyResult<Bound<'p, PyAny>> {
    port::rds2_image_group(py, data)
}
#[pyfunction(name="rds2_image_plan",signature=(*args, **kwargs))]
fn rds2_image_plan_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, PyTuple>,
    kwargs: Option<&Bound<'p, PyDict>>,
) -> PyResult<Bound<'p, PyAny>> {
    let values = bind_args(
        "rds2_image_plan",
        args,
        kwargs,
        &["group", "hz", "observed_at"],
        3,
        2,
        vec![py.None().into_bound(py)],
    )?;
    port::rds2_image_plan(py, &values[0], &values[1], &values[2])
}
#[pyfunction(name = "record_fingerprint")]
fn record_fingerprint_py<'p>(
    py: Python<'p>,
    event: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::record_fingerprint(py, event)
}
#[pyfunction(name = "record_admitted")]
fn record_admitted_py<'p>(
    py: Python<'p>,
    fingerprint: &Bound<'p, PyAny>,
    seen: &Bound<'p, PyAny>,
    saved_items: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::record_admitted(py, fingerprint, seen, saved_items)
}
#[pyfunction(name="json_line_accepted",signature=(*args, **kwargs))]
fn json_line_accepted_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, PyTuple>,
    kwargs: Option<&Bound<'p, PyDict>>,
) -> PyResult<Bound<'p, PyAny>> {
    let values = bind_args(
        "json_line_accepted",
        args,
        kwargs,
        &["raw", "rds2_images"],
        2,
        1,
        vec![false.into_bound_py_any(py)?],
    )?;
    port::json_line_accepted(py, &values[0], &values[1])
}
#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::station_label_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::event_title_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_request_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::validate_rds2_option_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::availability_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::start_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::build_commands_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::decode_rds_group_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::rds2_image_group_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::rds2_image_plan_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::record_fingerprint_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::record_admitted_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::json_line_accepted_py, m)?)?;
    Ok(())
}
