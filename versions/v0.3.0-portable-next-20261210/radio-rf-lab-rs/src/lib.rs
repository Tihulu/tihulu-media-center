//! Python bindings for `radio_rf_lab.py`: generated from the signatures in `port.rs` by rust-anything.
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
    const ORIGINAL_PACKAGES: &[&str] = &["radio_rf_lab"];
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
#[pyfunction(name = "survey_band")]
fn survey_band_py<'p>(py: Python<'p>, band: &Bound<'p, PyAny>) -> PyResult<Bound<'p, PyAny>> {
    port::survey_band(py, band)
}
#[pyfunction(name = "survey_bands")]
fn survey_bands_py<'p>(py: Python<'p>) -> PyResult<Bound<'p, PyAny>> {
    port::survey_bands(py)
}
#[pyfunction(name = "survey_bounds")]
fn survey_bounds_py<'p>(py: Python<'p>, band: &Bound<'p, PyAny>) -> PyResult<Bound<'p, PyAny>> {
    port::survey_bounds(py, band)
}
#[pyfunction(name = "survey_range")]
fn survey_range_py<'p>(py: Python<'p>, band: &Bound<'p, PyAny>) -> PyResult<Bound<'p, PyAny>> {
    port::survey_range(py, band)
}
#[pyfunction(name = "direct_sampling_required")]
fn direct_sampling_required_py<'p>(
    py: Python<'p>,
    band: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::direct_sampling_required(py, band)
}
#[pyfunction(name="build_survey_command",signature=(*args, **kwargs))]
fn build_survey_command_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, PyTuple>,
    kwargs: Option<&Bound<'p, PyDict>>,
) -> PyResult<Bound<'p, PyAny>> {
    let values = bind_args(
        "build_survey_command",
        args,
        kwargs,
        &["executable", "band"],
        2,
        1,
        vec!["fm".into_bound_py_any(py)?],
    )?;
    port::build_survey_command(py, &values[0], &values[1])
}
#[pyfunction(name = "candidate_cap")]
fn candidate_cap_py<'p>(py: Python<'p>, limit: &Bound<'p, PyAny>) -> PyResult<Bound<'p, PyAny>> {
    port::candidate_cap(py, limit)
}
#[pyfunction(name = "peak_is_candidate")]
fn peak_is_candidate_py<'p>(
    py: Python<'p>,
    reading: &Bound<'p, PyAny>,
    previous: &Bound<'p, PyAny>,
    following: &Bound<'p, PyAny>,
    threshold: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::peak_is_candidate(py, reading, previous, following, threshold)
}
#[pyfunction(name="parse_power_csv",signature=(*args, **kwargs))]
fn parse_power_csv_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, PyTuple>,
    kwargs: Option<&Bound<'p, PyDict>>,
) -> PyResult<Bound<'p, PyAny>> {
    let values = bind_args(
        "parse_power_csv",
        args,
        kwargs,
        &["payload", "limit", "band"],
        1,
        1,
        vec![24.into_bound_py_any(py)?, "fm".into_bound_py_any(py)?],
    )?;
    port::parse_power_csv(py, &values[0], &values[1], &values[2])
}
#[pyfunction(name = "conflict_names")]
fn conflict_names_py<'p>(
    py: Python<'p>,
    conflicts: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::conflict_names(py, conflicts)
}
#[pyfunction(name = "survey_available_reason")]
fn survey_available_reason_py<'p>(
    py: Python<'p>,
    band: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::survey_available_reason(py, band)
}
#[pyfunction(name="survey_availability",signature=(*args, **kwargs))]
fn survey_availability_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, PyTuple>,
    kwargs: Option<&Bound<'p, PyDict>>,
) -> PyResult<Bound<'p, PyAny>> {
    let values = bind_args(
        "survey_availability",
        args,
        kwargs,
        &["inventory", "rds", "conflicts", "rtl_power", "band"],
        0,
        1,
        vec![
            py.None().into_bound(py),
            py.None().into_bound(py),
            py.None().into_bound(py),
            "fm".into_bound_py_any(py)?,
        ],
    )?;
    port::survey_availability(
        py, &values[0], &values[1], &values[2], &values[3], &values[4],
    )
}
#[pyfunction(name = "survey_idle_state")]
fn survey_idle_state_py<'p>(py: Python<'p>) -> PyResult<Bound<'p, PyAny>> {
    port::survey_idle_state(py)
}
#[pyfunction(name = "survey_running_note")]
fn survey_running_note_py<'p>(
    py: Python<'p>,
    band: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::survey_running_note(py, band)
}
#[pyfunction(name = "survey_running_state")]
fn survey_running_state_py<'p>(
    py: Python<'p>,
    band: &Bound<'p, PyAny>,
    session: &Bound<'p, PyAny>,
    started_at: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::survey_running_state(py, band, session, started_at)
}
#[pyfunction(name = "survey_snapshot")]
fn survey_snapshot_py<'p>(py: Python<'p>, state: &Bound<'p, PyAny>) -> PyResult<Bound<'p, PyAny>> {
    port::survey_snapshot(py, state)
}
#[pyfunction(name = "survey_stop_state")]
fn survey_stop_state_py<'p>(
    py: Python<'p>,
    state: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::survey_stop_state(py, state)
}
#[pyfunction(name="survey_finalize_state",signature=(*args, **kwargs))]
fn survey_finalize_state_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, PyTuple>,
    kwargs: Option<&Bound<'p, PyDict>>,
) -> PyResult<Bound<'p, PyAny>> {
    let values = bind_args(
        "survey_finalize_state",
        args,
        kwargs,
        &["state", "status", "ended_at", "error", "data"],
        5,
        4,
        vec![py.None().into_bound(py)],
    )?;
    port::survey_finalize_state(
        py, &values[0], &values[1], &values[2], &values[3], &values[4],
    )
}
#[pyfunction(name = "survey_start_refusal")]
fn survey_start_refusal_py<'p>(
    py: Python<'p>,
    active: &Bound<'p, PyAny>,
    availability: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::survey_start_refusal(py, active, availability)
}
#[pyfunction(name="survey_preflight_refusal",signature=(*args, **kwargs))]
fn survey_preflight_refusal_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, PyTuple>,
    kwargs: Option<&Bound<'p, PyDict>>,
) -> PyResult<Bound<'p, PyAny>> {
    let values = bind_args(
        "survey_preflight_refusal",
        args,
        kwargs,
        &["conflicts", "rds"],
        2,
        1,
        vec![py.None().into_bound(py)],
    )?;
    port::survey_preflight_refusal(py, &values[0], &values[1])
}
#[pyfunction(name = "survey_binary_refusal")]
fn survey_binary_refusal_py<'p>(
    py: Python<'p>,
    binary: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::survey_binary_refusal(py, binary)
}
#[pyfunction(name = "survey_read_budget")]
fn survey_read_budget_py<'p>(py: Python<'p>) -> PyResult<Bound<'p, PyAny>> {
    port::survey_read_budget(py)
}
#[pyfunction(name = "survey_output_refusal")]
fn survey_output_refusal_py<'p>(
    py: Python<'p>,
    byte_length: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::survey_output_refusal(py, byte_length)
}
#[pyfunction(name = "survey_stop_reason")]
fn survey_stop_reason_py<'p>(
    py: Python<'p>,
    stop_requested: &Bound<'p, PyAny>,
) -> PyResult<Bound<'p, PyAny>> {
    port::survey_stop_reason(py, stop_requested)
}
#[pyfunction(name="survey_deadline_reached",signature=(*args, **kwargs))]
fn survey_deadline_reached_py<'p>(
    py: Python<'p>,
    args: &Bound<'p, PyTuple>,
    kwargs: Option<&Bound<'p, PyDict>>,
) -> PyResult<Bound<'p, PyAny>> {
    let values = bind_args(
        "survey_deadline_reached",
        args,
        kwargs,
        &["elapsed_seconds", "max_seconds"],
        2,
        1,
        vec![18.into_bound_py_any(py)?],
    )?;
    port::survey_deadline_reached(py, &values[0], &values[1])
}
#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_band_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_bands_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_bounds_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_range_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::direct_sampling_required_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::build_survey_command_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::candidate_cap_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::peak_is_candidate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::parse_power_csv_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::conflict_names_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_available_reason_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_availability_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_idle_state_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_running_note_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_running_state_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_snapshot_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_stop_state_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_finalize_state_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_start_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_preflight_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_binary_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_read_budget_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_output_refusal_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_stop_reason_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::survey_deadline_reached_py, m)?)?;
    Ok(())
}
