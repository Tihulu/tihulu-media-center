//! Frozen translation market decisions. Python protocol operations (subscription,
//! membership and tokenizer calls) use the supplied object at the binding boundary.
#![forbid(unsafe_code)]
use pyo3::exceptions::{PyAttributeError, PyValueError};
use pyo3::{
    prelude::*,
    types::{PyDict, PyInt, PyString, PyTuple},
};
use serde_json::{Value, json};
type Decision = Result<Value, String>;
const MODEL_REVISION: &str = "a3e77be725cf30383f1faeb8d2f0b0ea98ac554e";
const LICENSE: &str = "CC-BY-NC-4.0 (non-commercial use)";
const MODEL_NAME: &str = "NLLB-200 distilled 600M";
const RUNTIME_DESCRIPTION: &str = "local Transformers PyTorch (CPU or detected CUDA)";
const ROOT_INSTALL_REFUSAL: &str = "Do not install translation models as root";
const UNSAFE_STORAGE_REFUSAL: &str = "Refusing unsafe translator storage path";
const UNSAFE_NESTED_REFUSAL: &str = "Unsafe nested translator model path";
const UNSAFE_SYMLINK_REFUSAL: &str = "Refusing symlink model directory";
const MISSING_FILES_REFUSAL: &str = "NLLB safetensors or tokenizer files missing";
const UNVERIFIED_REMOVAL_REFUSAL: &str = "Refusing to remove unverified translator model";
const UNSAFE_REMOVAL_REFUSAL: &str = "Translator model storage path unsafe; removal refused";
const REMOVE_SUCCESS: &str = "Managed NLLB translator removed; Argos packages preserved";
const MISSING_DOWNLOAD_FILE_REFUSAL: &str = "Expected NLLB model file missing: ";
const SHORT_CHECKPOINT_REFUSAL: &str = concat!(
    "NLLB checkpoint unexpectedly short; ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "refusing ready marker"
);
const MISSING_SHARED_REFUSAL: &str = "NLLB genuine shared embedding checkpoint missing";
const INVALID_SHARED_SHAPE_REFUSAL: &str = "NLLB checkpoint shared embedding shape invalid";
const SELFTEST_NOT_INSTALLED_REASON: &str = "Install NLLB model first";
const SELFTEST_NO_RUNTIME_REASON: &str = "Managed translator Python missing";
const SELFTEST_INVALID_RESULT_REASON: &str = "NLLB self-test returned invalid result";
const DOWNLOAD_FILE_ORDER: &[&str] = &["model.safetensors", "config.json", "tokenizer_config.json"];
const SHARED_EMBEDDING_ALIASES: &[&str] = &[
    "model.shared.weight",
    "model.encoder.embed_tokens.weight",
    "model.decoder.embed_tokens.weight",
    "lm_head.weight",
    "shared.weight",
];
const SELFTEST_EXCEPTION_PREFIXES: &[&str] = &[
    "RuntimeError:",
    "OSError:",
    "ValueError:",
    "ImportError:",
    "ModuleNotFoundError:",
    "NotImplementedError:",
    "TypeError:",
    "KeyError:",
    "AssertionError:",
    "CUDA",
];
const ISO_639_1: &[&str] = &[
    "aa", "ab", "ae", "af", "ak", "am", "an", "ar", "as", "av", "ay", "az", "ba", "be", "bg", "bh",
    "bi", "bm", "bn", "bo", "br", "bs", "ca", "ce", "ch", "co", "cr", "cs", "cu", "cv", "cy", "da",
    "de", "dv", "dz", "ee", "el", "en", "eo", "es", "et", "eu", "fa", "ff", "fi", "fj", "fo", "fr",
    "fy", "ga", "gd", "gl", "gn", "gu", "gv", "ha", "he", "hi", "ho", "hr", "ht", "hu", "hy", "hz",
    "ia", "id", "ie", "ig", "ii", "ik", "io", "is", "it", "iu", "ja", "jv", "ka", "kg", "ki", "kj",
    "kk", "kl", "km", "kn", "ko", "kr", "ks", "ku", "kv", "kw", "ky", "la", "lb", "lg", "li", "ln",
    "lo", "lt", "lu", "lv", "mg", "mh", "mi", "mk", "ml", "mn", "mr", "ms", "mt", "my", "na", "nb",
    "nd", "ne", "ng", "nl", "nn", "no", "nr", "nv", "ny", "oc", "oj", "om", "or", "os", "pa", "pi",
    "pl", "ps", "pt", "qu", "rm", "rn", "ro", "ru", "rw", "sa", "sc", "sd", "se", "sg", "si", "sk",
    "sl", "sm", "sn", "so", "sq", "sr", "ss", "st", "su", "sv", "sw", "ta", "te", "tg", "th", "ti",
    "tk", "tl", "tn", "to", "tr", "ts", "tt", "tw", "ty", "ug", "uk", "ur", "uz", "ve", "vi", "vo",
    "wa", "wo", "xh", "yi", "yo", "za", "zh", "zu",
];
const LANG: &[(&str, &str)] = &[
    ("de", "deu_Latn"),
    ("en", "eng_Latn"),
    ("tr", "tur_Latn"),
    ("fr", "fra_Latn"),
    ("es", "spa_Latn"),
    ("it", "ita_Latn"),
    ("nl", "nld_Latn"),
    ("pl", "pol_Latn"),
    ("pt", "por_Latn"),
    ("ru", "rus_Cyrl"),
    ("uk", "ukr_Cyrl"),
    ("ar", "arb_Arab"),
    ("ja", "jpn_Jpan"),
    ("ko", "kor_Hang"),
    ("zh", "zho_Hans"),
    ("hi", "hin_Deva"),
    ("sv", "swe_Latn"),
    ("da", "dan_Latn"),
    ("fi", "fin_Latn"),
    ("el", "ell_Grek"),
    ("cs", "ces_Latn"),
    ("ro", "ron_Latn"),
    ("hu", "hun_Latn"),
    ("sk", "slk_Latn"),
    ("bg", "bul_Cyrl"),
    ("hr", "hrv_Latn"),
    ("sr", "srp_Cyrl"),
    ("ca", "cat_Latn"),
    ("he", "heb_Hebr"),
    ("id", "ind_Latn"),
    ("vi", "vie_Latn"),
    ("th", "tha_Thai"),
];
const LANGUAGE_ALIASES: &[(&str, &str)] = &[
    ("deu", "de"),
    ("ger", "de"),
    ("eng", "en"),
    ("tur", "tr"),
    ("fra", "fr"),
    ("fre", "fr"),
    ("spa", "es"),
    ("ita", "it"),
    ("nld", "nl"),
    ("dut", "nl"),
    ("pol", "pl"),
    ("por", "pt"),
    ("rus", "ru"),
    ("ukr", "uk"),
    ("ara", "ar"),
    ("zho", "zh"),
    ("chi", "zh"),
    ("jpn", "ja"),
    ("kor", "ko"),
    ("hin", "hi"),
    ("swe", "sv"),
    ("nor", "no"),
    ("dan", "da"),
    ("fin", "fi"),
    ("ell", "el"),
    ("gre", "el"),
    ("ces", "cs"),
    ("cze", "cs"),
    ("ron", "ro"),
    ("rum", "ro"),
    ("hun", "hu"),
    ("slk", "sk"),
    ("slo", "sk"),
    ("bul", "bg"),
    ("hrv", "hr"),
    ("srp", "sr"),
    ("cat", "ca"),
    ("heb", "he"),
    ("ind", "id"),
    ("vie", "vi"),
    ("tha", "th"),
];
fn truthy(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(v) => *v,
        Value::Number(v) => v.as_f64() != Some(0.),
        Value::String(s) => !s.is_empty(),
        Value::Array(a) => !a.is_empty(),
        Value::Object(o) => {
            if let Some(f) = crate::pyconv::special_float(v) {
                return f != 0.;
            }
            if o.len() == 1 {
                for key in ["$tuple", "$set", "$bytes", "$dict", "$utf16", "$codepoints"] {
                    if let Some(a) = v.get(key).and_then(Value::as_array) {
                        return !a.is_empty();
                    }
                }
            }
            !o.is_empty()
        }
    }
}
fn strip_space(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}
fn lookup<'a>(table: &[(&str, &'a str)], key: &str) -> Option<&'a str> {
    table.iter().find(|(k, _)| *k == key).map(|(_, v)| *v)
}
fn normalize(code: &Value, nllb: bool) -> Result<String, String> {
    let shape_error =
        "ValueError: Language must be a 2/3-letter ISO code; NLLB also accepts eng_Latn";
    if code.get("$utf16").is_some() || code.get("$codepoints").is_some() {
        return Err(shape_error.into());
    }
    let text = code
        .as_str()
        .ok_or("ValueError: Choose an ISO language code such as es, pl, ar or ja")?
        .trim_matches(strip_space);
    if nllb
        && let [a, b, c, b'_', script, d, e, f] = text.as_bytes()
        && script.is_ascii_uppercase()
        && [a, b, c, d, e, f].iter().all(|c| c.is_ascii_lowercase())
    {
        return Ok(text.into());
    }
    let lower = text.to_lowercase().replace('-', "_");
    if !(2..=3).contains(&lower.len()) || !lower.bytes().all(|c| c.is_ascii_lowercase()) {
        return Err(shape_error.into());
    }
    let iso = lookup(LANGUAGE_ALIASES, &lower).unwrap_or(&lower);
    if iso.len() == 2 && !ISO_639_1.contains(&iso) {
        return Err(format!("ValueError: Unknown ISO language code: {lower}"));
    }
    Ok(iso.into())
}
pub fn language_code(code: Value, nllb: Value) -> Decision {
    normalize(&code, truthy(&nllb)).map(Value::String)
}
pub fn translation_language(code: Value) -> Decision {
    Ok(json!(normalize(&code, true).is_ok()))
}
fn token_code(language: &Value) -> Result<String, String> {
    let requested = normalize(language, true)?;
    Ok(lookup(LANG, &requested)
        .unwrap_or(if requested.contains('_') {
            &requested
        } else {
            ""
        })
        .into())
}
pub fn nllb_code(language: Value) -> Decision {
    token_code(&language).map(Value::String)
}
type Obj<'py> = Bound<'py, PyAny>;
fn optional_attr<'py>(obj: &Obj<'py>, key: &str) -> PyResult<Obj<'py>> {
    match obj.getattr(key) {
        Err(e) if e.is_instance_of::<PyAttributeError>(obj.py()) => {
            Ok(obj.py().None().into_bound(obj.py()))
        }
        r => r,
    }
}
pub fn nllb_token_id<'py>(capability: &Obj<'py>, language: &Obj<'py>) -> PyResult<Obj<'py>> {
    let py = language.py();
    let code = token_code(&crate::pyconv::from_py(language).map_err(crate::error)?)
        .map_err(crate::error)?;
    if code.is_empty() {
        return Err(PyValueError::new_err(format!(
            "No NLLB mapping for {}; enter a complete NLLB code",
            language.str()?
        )));
    }
    let unsupported = || {
        PyValueError::new_err(format!(
            "Chosen NLLB language is unsupported by installed tokenizer: {code}"
        ))
    };
    let mapping = optional_attr(capability, "lang_code_to_id")?;
    let token = if mapping.is_instance_of::<PyDict>() {
        if !mapping.contains(&code)? {
            return Err(unsupported());
        }
        mapping.get_item(&code)?
    } else {
        let token = capability.call_method1("convert_tokens_to_ids", (&code,))?;
        if token.is_none()
            || token.eq(optional_attr(capability, "unk_token_id")?)?
            || !token.is_exact_instance_of::<PyInt>()
            || token.lt(0)?
        {
            return Err(unsupported());
        }
        token
    };
    Ok((code, token).into_pyobject(py)?.into_any())
}
pub fn installed_state(
    marker_present: Value,
    weights_present: Value,
    config_present: Value,
) -> Decision {
    Ok(json!(
        truthy(&marker_present) && truthy(&weights_present) && truthy(&config_present)
    ))
}
pub fn model_status(installed: Value, path: Value) -> Decision {
    Ok(
        json!({"installed":installed,"path":path,"name":MODEL_NAME,"license":LICENSE,"approx_disk_gb":2.5,"minimum_ram_gb_recommended":6,"runtime":RUNTIME_DESCRIPTION}),
    )
}
// Preserve the receiver's subscription protocol (including dict keys and bytes).
fn slice<'py>(
    text: &Obj<'py>,
    start: Option<&Obj<'py>>,
    end: Option<&Obj<'py>>,
) -> PyResult<Obj<'py>> {
    let key = text
        .py()
        .get_type::<pyo3::types::PySlice>()
        .call1((start, end))?;
    text.get_item(key)
}
pub fn bounded_prefix<'py>(text: &Obj<'py>, limit: &Obj<'py>) -> PyResult<Obj<'py>> {
    slice(text, None, Some(limit))
}
pub fn bounded_suffix<'py>(text: &Obj<'py>, limit: &Obj<'py>) -> PyResult<Obj<'py>> {
    slice(text, Some(&limit.neg()?), None)
}
fn refusal(failed: bool, msg: &str) -> Value {
    if failed { json!(msg) } else { Value::Null }
}
pub fn install_root_refusal(euid: Value) -> Decision {
    Ok(refusal(
        euid.as_f64() == Some(0.)
            || euid.as_bool() == Some(false)
            || crate::pyconv::special_float(&euid) == Some(0.),
        ROOT_INSTALL_REFUSAL,
    ))
}
pub fn install_storage_refusal(root_is_symlink: Value, root_is_filesystem_root: Value) -> Decision {
    Ok(refusal(
        truthy(&root_is_symlink) || truthy(&root_is_filesystem_root),
        UNSAFE_STORAGE_REFUSAL,
    ))
}
pub fn install_nested_refusal(model_parent_is_root: Value) -> Decision {
    Ok(refusal(
        !truthy(&model_parent_is_root),
        UNSAFE_NESTED_REFUSAL,
    ))
}
pub fn install_symlink_refusal(model_is_symlink: Value) -> Decision {
    Ok(refusal(truthy(&model_is_symlink), UNSAFE_SYMLINK_REFUSAL))
}
pub fn install_refusal(
    euid: Value,
    root_is_symlink: Value,
    root_is_filesystem_root: Value,
    model_parent_is_root: Value,
    model_is_symlink: Value,
) -> Decision {
    Ok([
        install_root_refusal(euid)?,
        install_storage_refusal(root_is_symlink, root_is_filesystem_root)?,
        install_nested_refusal(model_parent_is_root)?,
        install_symlink_refusal(model_is_symlink)?,
    ]
    .into_iter()
    .find(|v| !v.is_null())
    .unwrap_or_default())
}
fn tail_message<'py>(prefix: &str, detail: &Obj<'py>, limit: i32) -> PyResult<Obj<'py>> {
    let py = detail.py();
    PyString::new(py, prefix).add(bounded_suffix(
        detail,
        &limit.into_pyobject(py)?.into_any(),
    )?)
}
pub fn dependency_refusal<'py>(detail: &Obj<'py>) -> PyResult<Obj<'py>> {
    tail_message("NLLB dependencies failed: ", detail, 500)
}
pub fn download_refusal<'py>(detail: &Obj<'py>) -> PyResult<Obj<'py>> {
    tail_message("NLLB model download failed: ", detail, 600)
}
pub fn install_files_refusal(installed_after_download: Value) -> Decision {
    Ok(refusal(
        !truthy(&installed_after_download),
        MISSING_FILES_REFUSAL,
    ))
}
pub fn install_selftest_refusal<'py>(check: &Obj<'py>) -> PyResult<Obj<'py>> {
    let py = check.py();
    if check.call_method1("get", ("ready",))?.is_truthy()? {
        return Ok(py.None().into_bound(py));
    }
    let reason = check.call_method1("get", ("reason",))?;
    let reason = if reason.is_truthy()? {
        reason.str()?
    } else {
        PyString::new(py, "unknown failure")
    };
    let head = bounded_prefix(reason.as_any(), &360_i32.into_pyobject(py)?.into_any())?;
    PyString::new(
        py,
        "NLLB weights downloaded, but real offline inference failed: ",
    )
    .add(head)?
    .add(". Original files kept; Argos stays available.")
}
pub fn install_success<'py>(check: &Obj<'py>) -> PyResult<Obj<'py>> {
    PyString::new(check.py(), "NLLB real offline inference VERIFIED (")
        .add(check.call_method1("get", ("device",))?.str()?)?
        .add("). Select NLLB and Save settings.")
}
pub fn selftest_preflight_refusal(installed: Value, runtime_installed: Value) -> Decision {
    if !truthy(&installed) {
        return Ok(json!(SELFTEST_NOT_INSTALLED_REASON));
    }
    Ok(refusal(
        !truthy(&runtime_installed),
        SELFTEST_NO_RUNTIME_REASON,
    ))
}
pub fn selftest_failure_reason<'py>(
    returncode: &Obj<'py>,
    stderr: &Obj<'py>,
) -> PyResult<Obj<'py>> {
    let py = stderr.py();
    let mut lines = Vec::new();
    for line in stderr.call_method0("splitlines")?.try_iter()? {
        let stripped = line?.call_method0("strip")?;
        if stripped.is_truthy()? {
            lines.push(stripped)
        }
    }
    if returncode.lt(0)? && lines.is_empty() {
        return PyString::new(py, "NLLB subprocess terminated by signal ")
            .add(returncode.neg()?.str()?)?
            .add(" (possible memory pressure; check available RAM)");
    }
    if let Some(last) = lines.last() {
        let prefixes = PyTuple::new(py, SELFTEST_EXCEPTION_PREFIXES)?;
        for line in lines.iter().rev() {
            if line.call_method1("startswith", (&prefixes,))?.is_truthy()? {
                return Ok(line.clone());
            }
        }
        return Ok(last.clone());
    }
    PyString::new(py, "NLLB offline self-test exited with code ").add(returncode.str()?)
}
pub fn selftest_failure<'py>(returncode: &Obj<'py>, stderr: &Obj<'py>) -> PyResult<Obj<'py>> {
    let py = stderr.py();
    let out = PyDict::new(py);
    out.set_item("ready", false)?;
    out.set_item(
        "reason",
        bounded_prefix(
            &selftest_failure_reason(returncode, stderr)?,
            &600_i32.into_pyobject(py)?.into_any(),
        )?,
    )?;
    out.set_item("exit_code", returncode)?;
    out.set_item(
        "traceback_tail",
        bounded_suffix(stderr, &3000_i32.into_pyobject(py)?.into_any())?,
    )?;
    Ok(out.into_any())
}
pub fn selftest_outcome<'py>(payload: &Obj<'py>) -> PyResult<Obj<'py>> {
    if payload.is_instance_of::<PyDict>() && payload.call_method1("get", ("ready",))?.is_truthy()? {
        return Ok(payload.clone());
    }
    let result = PyDict::new(payload.py());
    result.set_item("ready", false)?;
    result.set_item("reason", SELFTEST_INVALID_RESULT_REASON)?;
    Ok(result.into_any())
}
pub fn selftest_exception_reason<'py>(error: &Obj<'py>) -> PyResult<Obj<'py>> {
    bounded_prefix(
        error.str()?.as_any(),
        &300_i32.into_pyobject(error.py())?.into_any(),
    )
}
fn probe_order<'py>(container: &Obj<'py>, order: &[&str], present: bool) -> PyResult<Obj<'py>> {
    for name in order {
        if container.contains(name)? == present {
            return Ok(PyString::new(container.py(), name).into_any());
        }
    }
    Ok(container.py().None().into_bound(container.py()))
}
pub fn download_missing_file<'py>(present_names: &Obj<'py>) -> PyResult<Obj<'py>> {
    probe_order(present_names, DOWNLOAD_FILE_ORDER, false)
}
pub fn shared_embedding_key<'py>(keys: &Obj<'py>) -> PyResult<Obj<'py>> {
    probe_order(keys, SHARED_EMBEDDING_ALIASES, true)
}
pub fn missing_model_file_refusal<'py>(name: &Obj<'py>) -> PyResult<Obj<'py>> {
    PyString::new(name.py(), MISSING_DOWNLOAD_FILE_REFUSAL).add(name)
}
pub fn missing_shared_embedding_refusal() -> Decision {
    Ok(json!(MISSING_SHARED_REFUSAL))
}
pub fn shared_embedding_shape_refusal<'py>(shape: &Obj<'py>) -> PyResult<Obj<'py>> {
    if shape.len()? != 2 || shape.get_item(0)?.lt(100_000)? || shape.get_item(1)?.lt(500)? {
        Ok(PyString::new(shape.py(), INVALID_SHARED_SHAPE_REFUSAL).into_any())
    } else {
        Ok(shape.py().None().into_bound(shape.py()))
    }
}
pub fn ready_marker_text() -> Decision {
    Ok(json!(format!(
        "TIHULU managed optional NLLB; revision={MODEL_REVISION}\n"
    )))
}
pub fn remove_refusal(
    model_is_symlink: Value,
    marker_present: Value,
    model_parent_is_root: Value,
    root_is_filesystem_root: Value,
) -> Decision {
    if truthy(&model_is_symlink) || !truthy(&marker_present) {
        return Ok(json!(UNVERIFIED_REMOVAL_REFUSAL));
    }
    Ok(refusal(
        !truthy(&model_parent_is_root) || truthy(&root_is_filesystem_root),
        UNSAFE_REMOVAL_REFUSAL,
    ))
}
pub fn remove_success() -> Decision {
    Ok(json!(REMOVE_SUCCESS))
}
pub fn checkpoint_size_refusal<'py>(size: &Obj<'py>) -> PyResult<Obj<'py>> {
    if size.lt(200_000_000)? {
        Ok(PyString::new(size.py(), SHORT_CHECKPOINT_REFUSAL).into_any())
    } else {
        Ok(size.py().None().into_bound(size.py()))
    }
}
