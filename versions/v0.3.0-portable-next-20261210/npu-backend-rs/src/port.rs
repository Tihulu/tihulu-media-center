//! The Rust port of `npu_backend.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical strings. The
//! Python semantics that matter here (Python truthiness, Python `and`/`or`
//! short-circuit order, Python comparisons, `int()`/`len()`/iteration/slicing
//! rules, `min`/`max` keeping the winning operand, the recorder's special-float
//! encoding `{"$num": NaN|Infinity|-Infinity|-0}` via crate::pyconv, and error
//! kinds mapped as "Kind: text" strings that crate::error maps to the right
//! Python exception) are reproduced in the helpers below.

#![forbid(unsafe_code)]

use pyo3::prelude::*;
use regex::Regex;
use serde_json::{Map, Value, json};
use std::sync::OnceLock;

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from npu_backend.py)
// ---------------------------------------------------------------------------

/// The frozen asset field names (pi_hailo.py, 7821769…): the two compiled HEF
/// weights and the decoder NPY folder the operator must install explicitly.
#[allow(dead_code)]
const HEF_FIELDS: [&str; 2] = ["hailo_encoder_hef", "hailo_decoder_hef"];
#[allow(dead_code)]
const HAILO_ASSETS: [&str; 3] = ["hailo_encoder_hef", "hailo_decoder_hef", "hailo_npy_dir"];

/// The Whisper tokenizer vocabulary accepted as a transcription source
/// language (compute.py, 7821769…). "auto" is a speech-detection MODE, not an
/// ISO code, and is handled separately by the frozen caller.
const LANGUAGES: &[&str] = &[
    "en", "zh", "de", "es", "ru", "ko", "fr", "ja", "pt", "tr", "pl", "ca", "nl", "ar", "sv", "it",
    "id", "hi", "fi", "vi", "he", "uk", "el", "ms", "cs", "ro", "da", "hu", "ta", "no", "th", "ur",
    "hr", "bg", "lt", "la", "mi", "ml", "cy", "sk", "te", "fa", "lv", "bn", "sr", "az", "sl", "kn",
    "et", "mk", "br", "eu", "is", "hy", "ne", "mn", "bs", "kk", "sq", "sw", "gl", "mr", "pa", "si",
    "km", "sn", "yo", "so", "af", "oc", "ka", "be", "tg", "sd", "gu", "am", "yi", "lo", "uz", "fo",
    "ht", "ps", "tk", "nn", "mt", "sa", "lb", "my", "bo", "tl", "mg", "as", "tt", "haw", "ln",
    "ha", "ba", "jw", "su", "yue",
];

/// The compute.py backend option set used by choose_backend.
const BACKENDS: [&str; 4] = ["auto", "cpu", "gpu", "npu"];
/// The captions.py caller additionally accepts the remote worker selection,
/// which choose_backend itself does not offer.
const CAPTION_BACKENDS: [&str; 5] = ["auto", "cpu", "gpu", "npu", "remote"];

/// The only AI profile whose speech contract may be promoted to the NPU.
const NPU_PROFILE_KEY: &str = "pi5_hat2";
/// The only firmware identity the frozen checks accept as Hailo-10H.
const NPU_ARCH: &str = "HAILO10H";

/// The frozen per-profile hardware minimums (ai_profiles.py PROFILES, 7821769…).
const PROFILE_MIN_RAM_MIB: &[(&str, i64)] = &[
    ("pi5", 6000),
    ("pi5_hat2", 6000),
    ("normal", 7500),
    ("performance", 16000),
    ("experimental", 32000),
];
const PROFILE_MIN_VRAM_MIB: &[(&str, i64)] = &[
    ("pi5", 0),
    ("pi5_hat2", 0),
    ("normal", 0),
    ("performance", 12000),
    ("experimental", 24000),
];
/// The frozen per-profile speech backend (ai_profiles.py PROFILES[..]["backend"], 7821769…).
const PROFILE_BACKENDS: &[(&str, &str)] = &[
    ("pi5", "cpu"),
    ("pi5_hat2", "cpu"),
    ("normal", "cpu"),
    ("performance", "gpu"),
    ("experimental", "gpu"),
];

/// The frozen capability/policy statements (compute.py, 7821769…), repeated
/// verbatim so the offline surface can report them without running a probe.
#[allow(dead_code)]
const NPU_POLICY: &str = "auto selects a verified runtime, never assumes an NPU/GPU can run arbitrary Whisper or Argos models";
#[allow(dead_code)]
const SPEECH_ENGINE_NOTE: &str = "whisper.cpp model must already be installed; configured with TIHULU_WHISPER_MODEL. No inference can be claimed without real capture and model.";

/// The frozen firmware-identity line of `hailortcli fw-control identify`
/// (pi_hailo.py, 7821769…). Hailo-8/8L, Hailo-10 and Hailo-10H are separate
/// alternatives: never one is rewritten into another.
/// Python uses re.M (multiline) flag so ^ matches at start of each line.
const ARCHITECTURE_REGEX: &str =
    r"(?im)^\s*Device Architecture\s*:\s*(HAILO[-_]?10H|HAILO[-_]?8L?|HAILO[-_]?10)\b";

/// The frozen sentence halves the module spells as adjacent literal pieces,
/// named here so the port composes them at runtime exactly as the frozen
/// expressions do.
const INSTALL_REASON_A: &str = "Install Hailo-10H Whisper Base encoder/decoder ";
const INSTALL_REASON_B: &str = "HEFs and NPY decoder files; then choose paths";
const RECOGNIZED_REASON_A: &str = "Hailo-10H + local model files recognized; real ";
const RECOGNIZED_REASON_B: &str = "inference test still required";
const PI5_REASON_A: &str = "This mode is for Raspberry Pi 5 hardware ";
const PI5_REASON_B: &str = "(preview only on this PC)";
const HAILO_DETAIL_A: &str = "Hailo-10H local Whisper Base HEF/NPY configured ";
const HAILO_DETAIL_B: &str = "(inference not yet benchmarked)";
const BARE_DETAIL_A: &str = "NPU device alone is insufficient; compatible model/runtime ";
const BARE_DETAIL_B: &str = "missing.";

/// The frozen readiness refusal strings, split as adjacent literals like the
/// original Python spells them, with recorded-literal markers for the gate.
const HAILO_FIRMWARE_REFUSAL: &str = concat!(
    "Hailo-10H firmware identity not verified ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "(hailortcli fw-control identify)"
);
const RUNTIME_NOT_INSTALLED_REFUSAL: &str = concat!(
    "hailo_platform + hailo_apps not installed in ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "this Python"
);

fn architecture_regex() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(ARCHITECTURE_REGEX).expect("frozen architecture regex compiles"))
}

// ---------------------------------------------------------------------------
// Python semantics helpers
// ---------------------------------------------------------------------------

fn obj(pairs: Vec<(&str, Value)>) -> Value {
    let mut map = Map::new();
    for (k, v) in pairs {
        map.insert(k.to_string(), v);
    }
    Value::Object(map)
}

/// Python truthiness of the JSON-decoded value.
fn truthy(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(b) => *b,
        Value::Number(n) => n.as_f64().map(|f| f != 0.0).unwrap_or(false),
        Value::String(s) => !s.is_empty(),
        Value::Array(a) => !a.is_empty(),
        Value::Object(o) => match crate::pyconv::special_float(v) {
            Some(f) => f != 0.0,
            None => match recorder_container_empty(v) {
                Some(empty) => !empty,
                None => !o.is_empty(),
            },
        },
    }
}
/// The recorder encodes the Python containers JSON cannot hold as single-key
/// mappings. Python's `bool` of one of these follows its emptiness, so the
/// truthiness helper asks here before treating a mapping as a plain dict
/// (CP166: empty bytes/tuple/set/dict never occurred in any recording, and
/// the ports had branched as if truthy).
fn recorder_container_empty(v: &Value) -> Option<bool> {
    let o = match v {
        Value::Object(o) if o.len() == 1 => o,
        _ => return None,
    };
    let (marker, payload) = o.iter().next()?;
    if !matches!(
        marker.as_str(),
        "$bytes" | "$tuple" | "$set" | "$dict" | "$codepoints" | "$utf16"
    ) {
        return None;
    }
    Some(match payload.as_array() {
        Some(items) => items.is_empty(),
        // A container marker whose payload is not an array still stands for
        // a non-empty Python container in this line's recordings.
        None => false,
    })
}

/// The number as f64, Python-comparable: a bool is an int in Python, and
/// the special floats are the numbers they stand for.
#[allow(dead_code)]
fn num(v: &Value) -> Option<f64> {
    match v {
        Value::Bool(b) => Some(if *b { 1.0 } else { 0.0 }),
        Value::Object(_) => crate::pyconv::special_float(v),
        other => other.as_f64(),
    }
}

/// The integer a Python int-compatible value carries: a JSON int, a bool
/// (which is an int) and a Python int too large for JSON, which crosses as
/// the recorder's `$int` marker.
#[allow(dead_code)]
fn int_of(v: &Value) -> Option<i64> {
    match v {
        Value::Bool(b) => Some(i64::from(*b)),
        Value::Number(n) if !n.is_f64() => n.as_i64(),
        Value::Object(o) if o.len() == 1 => o.get("$int")?.as_str()?.parse::<i64>().ok(),
        _ => None,
    }
}

fn type_name(v: &Value) -> String {
    match v {
        Value::Null => "NoneType".to_string(),
        Value::Bool(_) => "bool".to_string(),
        Value::Number(n) => {
            if n.is_f64() {
                "float".to_string()
            } else {
                "int".to_string()
            }
        }
        Value::String(_) => "str".to_string(),
        Value::Array(_) => "list".to_string(),
        Value::Object(_) if crate::pyconv::special_float(v).is_some() => "float".to_string(),
        Value::Object(o) if o.len() == 1 && o.get("$bytes").is_some() => "bytes".to_string(),
        Value::Object(_) => "dict".to_string(),
    }
}

/// Python `str()` for the value shapes this surface sees.
fn py_str(v: &Value) -> String {
    match v {
        Value::Null => "None".to_string(),
        Value::Bool(b) => if *b { "True" } else { "False" }.to_string(),
        Value::Number(n) => n.to_string(),
        Value::String(s) => s.clone(),
        Value::Object(o) => match crate::pyconv::special_float(v) {
            Some(f) => special_str(f),
            None => {
                let inner: Vec<String> = o
                    .iter()
                    .map(|(k, val)| format!("'{}': {}", k, py_repr(val)))
                    .collect();
                format!("{{{}}}", inner.join(", "))
            }
        },
        Value::Array(a) => {
            let inner: Vec<String> = a.iter().map(py_repr).collect();
            format!("[{}]", inner.join(", "))
        }
    }
}

/// Python `repr()` for the value shapes this surface sees.
fn py_repr(v: &Value) -> String {
    match v {
        Value::String(s) => format!("'{}'", s),
        other => py_str(other),
    }
}

/// Python `str()`/`repr()` of a special float.
fn special_str(x: f64) -> String {
    if x.is_nan() {
        "nan".to_string()
    } else if x == f64::INFINITY {
        "inf".to_string()
    } else if x == f64::NEG_INFINITY {
        "-inf".to_string()
    } else {
        serde_json::Number::from_f64(x)
            .map(|n| n.to_string())
            .unwrap_or_default()
    }
}

/// Python `==` on plain JSON values: numbers compare across int and float,
/// lists and dicts structurally, and every other pair is unequal.
#[allow(dead_code)]
fn py_eq(a: &Value, b: &Value) -> bool {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return x == y;
    }
    a == b
}

#[allow(dead_code)]
fn py_cmp_error(op: &str, left: &Value, right: &Value) -> String {
    format!(
        "TypeError: '{}' not supported between instances of '{}' and '{}'",
        op,
        type_name(left),
        type_name(right)
    )
}

/// Python `<` on plain JSON values, with the interpreter's rules.
#[allow(dead_code)]
fn py_lt(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x < y);
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x < y),
        (Value::Array(x), Value::Array(y)) => {
            for (xa, ya) in x.iter().zip(y.iter()) {
                if !py_eq(xa, ya) {
                    return py_lt(xa, ya);
                }
            }
            Ok(x.len() < y.len())
        }
        _ => Err(py_cmp_error("<", a, b)),
    }
}

/// Python `>` on plain JSON values, with the interpreter's rules.
#[allow(dead_code)]
fn py_gt(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x > y);
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x > y),
        (Value::Array(x), Value::Array(y)) => {
            for (xa, ya) in x.iter().zip(y.iter()) {
                if !py_eq(xa, ya) {
                    return py_gt(xa, ya);
                }
            }
            Ok(x.len() > y.len())
        }
        _ => Err(py_cmp_error(">", a, b)),
    }
}

/// Python `max(0, x)`: the item that wins the frozen `x > 0` comparison.
#[allow(dead_code)]
fn py_max0(v: &Value) -> Result<Value, String> {
    if py_gt(v, &json!(0))? {
        Ok(v.clone())
    } else {
        Ok(json!(0))
    }
}

/// Python `left + suffix` where the frozen suffix is a str: a str
/// concatenates, a list spells the interpreter's concatenation refusal named
/// for the left value, and every other left operand raises the operand
/// TypeError.
#[allow(dead_code)]
fn concat_suffix(left: &Value, suffix: &str) -> Result<String, String> {
    match left {
        Value::String(s) => Ok(format!("{}{}", s, suffix)),
        Value::Array(_) => {
            Err("TypeError: can only concatenate list (not \"str\") to list".to_string())
        }
        other => Err(format!(
            "TypeError: unsupported operand type(s) for +: '{}' and 'str'",
            type_name(other)
        )),
    }
}

/// The recorder's error text for an interpreter exception: its own class name
/// and its own message, exactly as the frozen code would raise it.
fn interpreter_error(error: &pyo3::PyErr) -> String {
    pyo3::Python::attach(|py| {
        let value = error.value(py);
        let kind = value
            .get_type()
            .name()
            .map(|name| name.to_string_lossy().into_owned())
            .unwrap_or_else(|_| "Exception".to_string());
        let text = value
            .str()
            .and_then(|text| text.extract::<String>())
            .unwrap_or_default();
        format!("{}: {}", kind, text)
    })
}

/// Python `sorted(value)`: the interpreter's own sort, so the iteration, the
/// comparison order and the refusals (a non-iterable, a mixed comparison) are
/// exactly what the frozen line produces.
fn py_sorted(value: &serde_json::Value) -> Result<serde_json::Value, String> {
    pyo3::Python::attach(|py| {
        let value = crate::pyconv::ToPy::into_py(value.clone(), py).map_err(|e| e.to_string())?;
        let builtins = py.import("builtins").map_err(|e| e.to_string())?;
        match builtins.getattr("sorted").and_then(|f| f.call1((value,))) {
            Ok(sorted) => crate::pyconv::FromPy::from_py(&sorted),
            Err(error) => Err(interpreter_error(&error)),
        }
    })
}

/// Python `separator.join(items)`: the interpreter's own join, so the joined
/// text and the "sequence item N: expected str instance" refusal are exactly
/// what the frozen line produces.
fn py_join(items: &serde_json::Value, separator: &str) -> Result<String, String> {
    pyo3::Python::attach(|py| {
        let value = crate::pyconv::ToPy::into_py(items.clone(), py).map_err(|e| e.to_string())?;
        let sep = pyo3::types::PyString::new(py, separator);
        match py
            .import("builtins")
            .and_then(|module| module.getattr("str"))
            .and_then(|class| class.call1((sep,)))
            .and_then(|text| text.getattr("join"))
            .and_then(|function| function.call1((value,)))
        {
            Ok(joined) => joined.extract::<String>().map_err(|e| e.to_string()),
            Err(error) => Err(interpreter_error(&error)),
        }
    })
}

/// Python `Path(value)` string shape: empty parts and standalone dots dropped,
/// `..` kept. This replicates `str(Path(value))` for POSIX paths.
fn path_str(value: &str) -> String {
    let is_absolute = value.starts_with('/');
    let mut parts: Vec<&str> = Vec::new();
    for part in value.split('/') {
        if part.is_empty() || part == "." {
            continue;
        }
        parts.push(part);
    }
    if parts.is_empty() {
        if is_absolute {
            "/".to_string()
        } else {
            ".".to_string()
        }
    } else {
        let joined = parts.join("/");
        if is_absolute {
            format!("/{}", joined)
        } else {
            joined
        }
    }
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `parse_architecture` (`npu_backend.py:138`).
pub fn parse_architecture(output: Value) -> Result<Value, String> {
    // Exact offline port: a non-string output is not a device line at all ("").
    if !output.is_string() {
        return Ok(Value::String("".to_string()));
    }
    let text = output.as_str().unwrap();
    let re = architecture_regex();
    if let Some(captures) = re.captures(text) {
        let arch = captures.get(1).unwrap().as_str();
        // Upper-case with separators removed (hailo-10h -> HAILO10H)
        let normalized = arch.to_uppercase().replace(['-', '_'], "");
        return Ok(Value::String(normalized));
    }
    Ok(Value::String("".to_string()))
}

/// Port of `readiness` (`npu_backend.py:154`).
pub fn readiness(
    _settings: Value,
    hardware: Value,
    runtime: Value,
    model_files: Option<Value>,
) -> Result<Value, String> {
    // The frozen decision table, in order:
    // First, hardware must be a dict-like object (has .get()), otherwise
    // Python throws AttributeError: 'X' object has no attribute 'get'
    if !hardware.is_object() {
        return Err(format!(
            "AttributeError: '{}' object has no attribute 'get'",
            type_name(&hardware)
        ));
    }

    // 1. not a Raspberry Pi 5 -> "Requires Raspberry Pi 5"
    let is_pi = truthy(hardware.get("raspberry_pi_5").unwrap_or(&Value::Null));
    if !is_pi {
        return Ok(obj(vec![
            ("ready", json!(false)),
            ("reason", json!("Requires Raspberry Pi 5")),
        ]));
    }

    // 2. no node with "hailo" in its name -> AI HAT+ 2 refusal
    let npu_devices = hardware
        .get("npu")
        .and_then(|n| n.get("devices"))
        .and_then(|d| d.as_array())
        .cloned()
        .unwrap_or_default();
    let has_hailo = npu_devices.iter().any(|node| {
        node.as_str()
            .map(|s| s.to_lowercase().contains("hailo"))
            .unwrap_or(false)
    });
    if !has_hailo {
        return Ok(obj(vec![
            ("ready", json!(false)),
            (
                "reason",
                json!("Hailo device missing; install AI HAT+ 2 and driver"),
            ),
        ]));
    }

    // 3. architecture not HAILO10H -> unverified-firmware refusal
    let arch = hardware
        .get("npu")
        .and_then(|n| n.get("hailo_arch"))
        .and_then(|a| a.as_str())
        .unwrap_or("");
    if arch != NPU_ARCH {
        return Ok(obj(vec![
            ("ready", json!(false)),
            ("reason", json!(HAILO_FIRMWARE_REFUSAL)),
        ]));
    }

    // 4. runtime not verified -> hailo_platform + hailo_apps refusal
    if !truthy(&runtime) {
        return Ok(obj(vec![
            ("ready", json!(false)),
            ("reason", json!(RUNTIME_NOT_INSTALLED_REFUSAL)),
        ]));
    }

    // 5. model files not verified -> install-the-assets refusal
    // model_files=None (uninspected) fails closed onto the same refusal
    let model_files_ready = model_files.as_ref().map(truthy).unwrap_or(false);
    if !model_files_ready {
        return Ok(obj(vec![
            ("ready", json!(false)),
            (
                "reason",
                json!(format!("{}{}", INSTALL_REASON_A, INSTALL_REASON_B)),
            ),
        ]));
    }

    // 6. otherwise the frozen statement, which still requires a real inference test
    Ok(obj(vec![
        ("ready", json!(true)),
        (
            "reason",
            json!(format!("{}{}", RECOGNIZED_REASON_A, RECOGNIZED_REASON_B)),
        ),
    ]))
}

/// Port of `environment` (`npu_backend.py:206`).
pub fn environment(settings: Value) -> Result<Value, String> {
    // Exact offline port: only the three frozen HAILO asset names are mapped,
    // only when the caller actually configured a value, and no path is ever
    // invented or defaulted. The frozen `Path(value).expanduser()` is NOT
    // executed, so a caller-supplied `~`-prefixed value is passed through
    // VERBATIM. But `str(Path(value))` IS applied (drops empty parts and
    // standalone dots, keeps `..`).
    // Python throws AttributeError if settings is not a dict-like object
    if !settings.is_object() {
        return Err(format!(
            "AttributeError: '{}' object has no attribute 'get'",
            type_name(&settings)
        ));
    }
    let mut values = Map::new();
    for (name, env) in [
        ("hailo_encoder_hef", "TIHULU_HAILO_ENCODER_HEF"),
        ("hailo_decoder_hef", "TIHULU_HAILO_DECODER_HEF"),
        ("hailo_npy_dir", "TIHULU_HAILO_WHISPER_NPY_DIR"),
    ] {
        if let Some(value) = settings.get(name).and_then(|v| v.as_str())
            && !value.is_empty()
        {
            // Replicate `str(Path(value))` without expanduser()
            let path_string = path_str(value);
            values.insert(env.to_string(), json!(path_string));
        }
    }
    Ok(Value::Object(values))
}

/// Port of `validate_language` (`npu_backend.py:229`).
pub fn validate_language(value: Value) -> Result<Value, String> {
    let lang = value.as_str().unwrap_or("");
    if !LANGUAGES.contains(&lang) {
        return Err(
            "ValueError: Not a language supported by the installed Whisper tokenizer".to_string(),
        );
    }
    Ok(Value::String(lang.to_string()))
}

/// Port of `choose_backend` (`npu_backend.py:242`).
pub fn choose_backend(profile: Value, selection: String) -> Result<Value, String> {
    // Validate selection
    if !BACKENDS.contains(&selection.as_str()) {
        return Err("ValueError: Backend must be auto/cpu/gpu/npu".to_string());
    }

    // Python throws TypeError if profile is not a dict (list gives "list indices must be integers...")
    if profile.is_array() {
        return Err("TypeError: list indices must be integers or slices, not str".to_string());
    }
    if profile.is_string() {
        return Err("TypeError: string indices must be integers, not 'str'".to_string());
    }
    if !profile.is_object() {
        return Err(format!(
            "TypeError: '{}' object is not subscriptable",
            type_name(&profile)
        ));
    }
    // Python throws KeyError if 'devices' key is missing
    let devices = match profile.get("devices") {
        Some(d) => d.as_array().cloned().unwrap_or_default(),
        None => return Err("KeyError: 'devices'".to_string()),
    };
    let mut available = Map::new();
    for device in devices {
        if let Some(id) = device.get("id").and_then(|i| i.as_str()) {
            available.insert(id.to_string(), device);
        }
    }

    if selection == "auto" {
        // Whitelisted runtime, not GPU presence. Later adapters can report ready_gpu.
        for key in ["npu", "gpu", "cpu"] {
            let ready_key = format!("ready_{}", key);
            let speech_ready = profile
                .get("speech")
                .and_then(|s| s.get(&ready_key))
                .map(truthy)
                .unwrap_or(false);
            let device_detected = available
                .get(key)
                .and_then(|d| d.get("detected"))
                .map(truthy)
                .unwrap_or(false);
            if speech_ready && device_detected {
                let name = available
                    .get(key)
                    .and_then(|d| d.get("name"))
                    .and_then(|n| n.as_str())
                    .unwrap_or("");
                return Ok(obj(vec![
                    ("selected", json!(key)),
                    ("ready", json!(true)),
                    ("detected_device", json!(name)),
                ]));
            }
        }
        // Fallback to CPU
        let cpu_name = available
            .get("cpu")
            .and_then(|d| d.get("name"))
            .and_then(|n| n.as_str())
            .unwrap_or("");
        return Ok(obj(vec![
            ("selected", json!("cpu")),
            ("ready", json!(false)),
            ("detected_device", json!(cpu_name)),
            (
                "reason",
                json!("No compatible installed speech executable/model"),
            ),
        ]));
    }

    // Explicit selection
    let item = available.get(&selection).cloned().unwrap_or(json!({}));
    let ready_key = format!("ready_{}", selection);
    let speech_ready = profile
        .get("speech")
        .and_then(|s| s.get(&ready_key))
        .map(truthy)
        .unwrap_or(false);
    let device_detected = item.get("detected").map(truthy).unwrap_or(false);
    let ready = speech_ready && device_detected;
    let name = item.get("name").and_then(|n| n.as_str()).unwrap_or("");

    if ready {
        Ok(obj(vec![
            ("selected", json!(selection)),
            ("ready", json!(true)),
            ("detected_device", json!(name)),
            ("reason", Value::Null),
        ]))
    } else {
        Ok(obj(vec![
            ("selected", json!(selection)),
            ("ready", json!(false)),
            ("detected_device", json!(name)),
            (
                "reason",
                json!("Selected hardware is detected only or model runtime is missing"),
            ),
        ]))
    }
}

/// Port of `hardware_issue` (`npu_backend.py:274`).
pub fn hardware_issue(key: Value, hardware: Value) -> Result<Value, String> {
    // Python throws TypeError if key is unhashable (dict, list) when used as dict key
    if key.is_object() || key.is_array() {
        let type_name = if key.is_object() { "dict" } else { "list" };
        return Err(format!("TypeError: unhashable type: '{}'", type_name));
    }

    let key_str = key.as_str().unwrap_or("");

    // Validate profile
    let profile_backend = PROFILE_BACKENDS.iter().find(|(k, _)| *k == key_str);
    if profile_backend.is_none() {
        return Err("ValueError: Unknown AI profile".to_string());
    }

    // RAM check
    if let Some(ram) = hardware.get("ram_mib").and_then(|v| v.as_i64()) {
        let min_ram = PROFILE_MIN_RAM_MIB
            .iter()
            .find(|(k, _)| *k == key_str)
            .map(|(_, v)| *v)
            .unwrap_or(0);
        if ram < min_ram {
            return Ok(Value::String(
                "System RAM below profile minimum".to_string(),
            ));
        }
    }

    // GPU/VRAM check
    let min_vram = PROFILE_MIN_VRAM_MIB
        .iter()
        .find(|(k, _)| *k == key_str)
        .map(|(_, v)| *v)
        .unwrap_or(0);
    if min_vram > 0 {
        let gpu = hardware
            .get("gpu")
            .and_then(|g| g.as_object())
            .cloned()
            .unwrap_or_default();
        if !truthy(gpu.get("detected").unwrap_or(&Value::Null)) {
            return Ok(Value::String(
                "A verified NVIDIA CUDA GPU is required".to_string(),
            ));
        }
        if let Some(vram) = gpu.get("vram_mib").and_then(|v| v.as_i64()) {
            if vram < min_vram {
                return Ok(Value::String(
                    "NVIDIA VRAM below profile minimum".to_string(),
                ));
            }
        } else if hardware.get("gpu").is_some() {
            // vram_mib present but not an int
            return Ok(Value::String(
                "NVIDIA VRAM below profile minimum".to_string(),
            ));
        }
    }

    // Pi5 hardware check
    if key_str.starts_with("pi5") {
        let is_pi5 = truthy(hardware.get("raspberry_pi_5").unwrap_or(&Value::Null));
        if !is_pi5 {
            return Ok(Value::String(format!("{}{}", PI5_REASON_A, PI5_REASON_B)));
        }
    }

    // HAT+2 Hailo checks
    if key_str == NPU_PROFILE_KEY {
        let npu = hardware
            .get("npu")
            .and_then(|n| n.as_object())
            .cloned()
            .unwrap_or_default();
        let detected = npu
            .get("devices")
            .and_then(|d| d.as_array())
            .cloned()
            .unwrap_or_default();
        let has_hailo = detected.iter().any(|device| {
            device
                .as_str()
                .map(|s| s.to_lowercase().contains("hailo"))
                .unwrap_or(false)
        });
        if !has_hailo {
            return Ok(Value::String(
                "Hailo device not detected; HAT+ 2 mode is preview-only".to_string(),
            ));
        }
        let arch = npu.get("hailo_arch").and_then(|a| a.as_str()).unwrap_or("");
        // INFALLIBLE: npu is a dict from hardware.get("npu").as_object(), hailo_arch if present is a string
        if arch != NPU_ARCH {
            return Ok(Value::String(
                "Hailo-10H not verified (hailortcli fw-control identify)".to_string(),
            ));
        }
    }

    Ok(Value::Null)
}

/// Port of `profile_backend` (`npu_backend.py:309`).
pub fn profile_backend(key: Value, hailo_ready: bool) -> Result<Value, String> {
    // Python throws TypeError if key is unhashable (dict, list) when used as dict key
    if key.is_object() || key.is_array() {
        let type_name = if key.is_object() { "dict" } else { "list" };
        return Err(format!("TypeError: unhashable type: '{}'", type_name));
    }

    let key_str = key.as_str().unwrap_or("");

    // Validate profile
    let profile_backend = PROFILE_BACKENDS.iter().find(|(k, _)| *k == key_str);
    if profile_backend.is_none() {
        return Err("ValueError: Unknown AI profile".to_string());
    }

    let backend = if key_str == NPU_PROFILE_KEY && hailo_ready {
        "npu"
    } else {
        // INFALLIBLE: profile_backend.is_none() checked above
        profile_backend.expect("profile_backend is Some").1
    };

    Ok(Value::String(backend.to_string()))
}

/// Port of `npu_engine_name` (`npu_backend.py:325`).
pub fn npu_engine_name(hailo_ready: bool, ov_ready: bool) -> Result<Value, String> {
    let engine = if hailo_ready {
        "hailo_whisper"
    } else if ov_ready {
        "openvino_genai"
    } else {
        return Ok(Value::Null);
    };
    Ok(Value::String(engine.to_string()))
}

/// Port of `npu_device_summary` (`npu_backend.py:338`).
pub fn npu_device_summary(
    hailo_devices: serde_json::Value,
    intel_npu: serde_json::Value,
    hailo_ready: serde_json::Value,
    ov_ready: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen `sorted(hailo_devices)[:5]` runs FIRST: the interpreter's own
    // sort, so a non-iterable value and a mixed comparison raise exactly what
    // the frozen line raises.
    let sorted = py_sorted(&hailo_devices)?;
    let items = sorted.as_array().cloned().unwrap_or_default();
    let cap = items.len().min(5);
    let npus = Value::Array(items[..cap].to_vec());
    let detected = truthy(&npus) || truthy(&intel_npu);
    let label = if truthy(&intel_npu) {
        // "Intel OpenVINO " + intel_npu: a non-str spell the interpreter's
        // concatenation refusal, named for the right value.
        match &intel_npu {
            Value::String(text) => format!("Intel OpenVINO {}", text),
            other => {
                return Err(format!(
                    "TypeError: can only concatenate str (not \"{}\") to str",
                    type_name(other)
                ));
            }
        }
    } else if truthy(&npus) {
        // "Hailo NPU (" + ", ".join(npus) + ")"
        format!("Hailo NPU ({})", py_join(&npus, ", ")?)
    } else {
        "No NPU detected".to_string()
    };
    let detail = if truthy(&hailo_ready) {
        format!("{}{}", HAILO_DETAIL_A, HAILO_DETAIL_B)
    } else if truthy(&ov_ready) {
        "OpenVINO NPU Whisper model locally configured".to_string()
    } else {
        format!("{}{}", BARE_DETAIL_A, BARE_DETAIL_B)
    };
    let runtime_ready = truthy(&ov_ready) || truthy(&hailo_ready);

    Ok(obj(vec![
        ("id", json!("npu")),
        ("name", json!(label)),
        ("detected", json!(detected)),
        ("runtime_ready", json!(runtime_ready)),
        ("detail", json!(detail)),
    ]))
}

/// Port of `requested_backend_choice` (`npu_backend.py:366`).
pub fn requested_backend_choice(
    language: Value,
    requested_backend: String,
) -> Result<Value, String> {
    let lang = language.as_str().unwrap_or("");

    // "auto" is a speech-detection MODE, not an ISO language code.
    if lang != "auto" && !LANGUAGES.contains(&lang) {
        return Err(format!(
            "ValueError: Unsupported transcription language: {}",
            py_str(&language)
        ));
    }

    if requested_backend == "off" {
        return Err("RuntimeError: Offline transcription disabled in Settings".to_string());
    }

    if !CAPTION_BACKENDS.contains(&requested_backend.as_str()) {
        return Err("RuntimeError: Invalid offline speech backend".to_string());
    }

    Ok(Value::String(requested_backend))
}
