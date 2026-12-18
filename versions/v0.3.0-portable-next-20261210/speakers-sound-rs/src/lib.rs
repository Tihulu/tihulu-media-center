//! Python bindings for `speakers_sound.py`: generated from the signatures in `port.rs` by rust-anything.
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
    const ORIGINAL_PACKAGES: &[&str] = &["speakers_sound"];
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

#[pyfunction]
#[pyo3(name="decode_mono_wave",signature=(pcm))]
fn decode_mono_wave_py(py: Python<'_>, pcm: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    let pcm = if pcm.is_instance_of::<pyo3::types::PyBytes>()
        || pcm.is_instance_of::<pyo3::types::PyByteArray>()
        || pcm.is_instance_of::<pyo3::types::PyMemoryView>()
    {
        pyconv::from_py(&pcm).map_err(error)?
    } else {
        serde_json::Value::Null
    };
    port::decode_mono_wave(pcm)
        .map_err(error)
        .and_then(|v| pyconv::ToPy::into_py(v, py))
}
#[pyfunction]
#[pyo3(name="rms",signature=(segment))]
fn rms_py(segment: Bound<'_, PyAny>) -> PyResult<f64> {
    let segment = pyconv::from_py(&segment).map_err(error)?;
    port::rms(segment).map_err(error)
}
#[pyfunction]
#[pyo3(name="vad_ok",signature=(segment))]
fn vad_ok_py(segment: Bound<'_, PyAny>) -> PyResult<bool> {
    let segment = pyconv::from_py(&segment).map_err(error)?;
    port::vad_ok(segment).map_err(error)
}
#[pyfunction]
#[pyo3(name="scan_voice_windows",signature=(*args, **kwargs))]
fn scan_voice_windows_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "scan_voice_windows",
        &["wave", "seconds"],
        &[0],
        &[serde_json::Value::Null],
        false,
    )
    .map_err(error)?;
    let [wave, seconds]: [serde_json::Value; 2] = bound
        .try_into()
        .map_err(|_| error("RuntimeError: invalid binder arity".into()))?;
    port::scan_voice_windows(wave, seconds)
        .map_err(error)
        .and_then(|v| pyconv::ToPy::into_py(v, py))
}
#[pyfunction]
#[pyo3(name="cluster_windows",signature=(windows, tracker, channel, max_seconds))]
fn cluster_windows_py(
    windows: Bound<'_, PyAny>,
    tracker: Bound<'_, PyAny>,
    channel: Bound<'_, PyAny>,
    max_seconds: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    port::cluster_windows(windows, tracker, channel, max_seconds)
}
fn pcm_length(pcm: &Bound<'_, PyAny>) -> PyResult<Option<usize>> {
    if pcm.is_instance_of::<pyo3::types::PyBytes>() {
        pcm.len().map(Some)
    } else {
        Ok(None)
    }
}
#[pyfunction]
#[pyo3(name="speaker_pcm_ok",signature=(pcm))]
fn speaker_pcm_ok_py(pcm: Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(port::speaker_pcm_ok(pcm_length(&pcm)?))
}
#[pyfunction]
#[pyo3(name="speaker_pcm_gate",signature=(pcm))]
fn speaker_pcm_gate_py(pcm: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    port::speaker_pcm_gate(pcm_length(&pcm)?).map_err(error)?;
    Ok(pcm.unbind())
}
#[pyfunction]
#[pyo3(name="separation_pcm_gate",signature=(pcm))]
fn separation_pcm_gate_py(pcm: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    port::separation_pcm_gate(pcm_length(&pcm)?).map_err(error)?;
    Ok(pcm.unbind())
}
#[pyfunction]
#[pyo3(name="acoustic_pcm_gate",signature=(pcm))]
fn acoustic_pcm_gate_py(pcm: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    port::acoustic_pcm_gate(pcm_length(&pcm)?).map_err(error)?;
    Ok(pcm.unbind())
}
#[pyfunction]
#[pyo3(name="speaker_provider",signature=(provider))]
fn speaker_provider_py(provider: Bound<'_, PyAny>) -> PyResult<String> {
    let provider = pyconv::from_py(&provider).map_err(error)?;
    port::speaker_provider(provider).map_err(error)
}
#[pyfunction]
#[pyo3(name="classify_event_scores",signature=(pairs))]
fn classify_event_scores_py(py: Python<'_>, pairs: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    let pairs = pyconv::from_py(&pairs).map_err(error)?;
    port::classify_event_scores(pairs)
        .map_err(error)
        .and_then(|v| pyconv::ToPy::into_py(v, py))
}
#[pyfunction]
#[pyo3(name="voice_prediction",signature=(*args, **kwargs))]
fn voice_prediction_py(
    py: Python<'_>,
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<PyAny>> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "voice_prediction",
        &["probabilities", "age_score"],
        &[0],
        &[serde_json::Value::Null],
        false,
    )
    .map_err(error)?;
    let [probabilities, age_score]: [serde_json::Value; 2] = bound
        .try_into()
        .map_err(|_| error("RuntimeError: invalid binder arity".into()))?;
    port::voice_prediction(probabilities, age_score)
        .map_err(error)
        .and_then(|v| pyconv::ToPy::into_py(v, py))
}
#[pyfunction]
#[pyo3(name="sound_prefix",signature=(*args, **kwargs))]
fn sound_prefix_py(
    args: Bound<'_, pyo3::types::PyTuple>,
    kwargs: Option<Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<String> {
    let bound = bind_args(
        &args,
        kwargs.as_ref(),
        "sound_prefix",
        &["events", "language"],
        &[0],
        &[serde_json::json!("en")],
        false,
    )
    .map_err(error)?;
    let [events, language]: [serde_json::Value; 2] = bound
        .try_into()
        .map_err(|_| error("RuntimeError: invalid binder arity".into()))?;
    port::sound_prefix(events, language).map_err(error)
}
#[pyfunction]
#[pyo3(name="decorate_caption",signature=(text, events, language))]
fn decorate_caption_py(
    py: Python<'_>,
    text: Bound<'_, PyAny>,
    events: Bound<'_, PyAny>,
    language: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    let text = pyconv::from_py(&text).map_err(error)?;
    let events = pyconv::from_py(&events).map_err(error)?;
    let language = pyconv::from_py(&language).map_err(error)?;
    port::decorate_caption(text, events, language)
        .map_err(error)
        .and_then(|v| pyconv::ToPy::into_py(v, py))
}
#[pyfunction]
#[pyo3(name="decorate_result",signature=(result, enabled))]
fn decorate_result_py(result: Bound<'_, PyAny>, enabled: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    port::decorate_result(result, enabled)
}
#[pyfunction]
#[pyo3(name="accept_two_transcripts",signature=(results))]
fn accept_two_transcripts_py(results: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    port::accept_two_transcripts(results)
}
#[cfg(feature = "python-module")]
#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let _ = crate::NATIVE.set(m.py(), m.clone().unbind());
    m.add_function(wrap_pyfunction!(crate::unpickled_error, m)?)?;
    m.add_function(wrap_pyfunction!(crate::decode_mono_wave_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::rms_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::vad_ok_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::scan_voice_windows_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::cluster_windows_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::speaker_pcm_ok_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::speaker_pcm_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::separation_pcm_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::acoustic_pcm_gate_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::speaker_provider_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::classify_event_scores_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::voice_prediction_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::sound_prefix_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::decorate_caption_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::decorate_result_py, m)?)?;
    m.add_function(wrap_pyfunction!(crate::accept_two_transcripts_py, m)?)?;
    Ok(())
}
