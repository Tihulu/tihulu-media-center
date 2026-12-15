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
//!
//! The recorder hands a Python set/tuple/bytes/dict across as the one-key
//! marker it encodes it with (`{"$set": …}`, `{"$tuple": …}`, `{"$bytes": …}`,
//! `{"$dict": …}`, and `{"$utf16": …}`/`{"$codepoints": …}` for a str JSON
//! cannot hold). Every helper below therefore reasons about the type the
//! marker stands for — a set is unhashable and has no `get`, a tuple is
//! hashable and not subscriptable by a str, bytes iterate as ints — so a
//! marker never leaks into a decision, an error message or an output.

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

/// The one-key markers the recorder's encoding uses for the values JSON
/// cannot hold directly; each stands for the Python value it encodes, so a
/// marked value is the Python type its marker names.
const MARKER_KEYS: [&str; 13] = [
    "$num",
    "$float",
    "$int",
    "$bytes",
    "$tuple",
    "$set",
    "$dict",
    "$path",
    "$object",
    "$cycle",
    "$utf16",
    "$codepoints",
    "$undefined",
];

/// The marker this value is, when it is one. A JSON object that merely
/// happens to have one entry is not a marker, so the key must be one of the
/// recorder's.
fn marker_key(v: &Value) -> Option<&'static str> {
    let o = match v {
        Value::Object(o) if o.len() == 1 => o,
        _ => return None,
    };
    let key = o.keys().next()?.as_str();
    MARKER_KEYS.iter().find(|m| **m == key).copied()
}

/// The single array a one-key marker carries, when it carries one.
fn marker_items(v: &Value) -> Option<&Vec<Value>> {
    match marker_key(v)? {
        "$tuple" | "$set" | "$dict" | "$bytes" | "$utf16" | "$codepoints" => {
            v.as_object()?.values().next()?.as_array()
        }
        _ => None,
    }
}

/// The bytes the recorder's `$bytes` marker carries.
fn marker_bytes(v: &Value) -> Option<Vec<u8>> {
    let items = marker_items(v)?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        out.push(item.as_u64().map(|n| n as u8)?);
    }
    Some(out)
}

/// The str a value stands for: a JSON string, or the recorder's `$utf16` /
/// `$codepoints` markers, which the interpreter also sees as `str`.
fn py_string(v: &Value) -> Option<String> {
    match v {
        Value::String(s) => Some(s.clone()),
        Value::Object(o) if o.len() == 1 => {
            if let Some(units) = o.get("$utf16").and_then(Value::as_array) {
                let units: Vec<u16> = units
                    .iter()
                    .map(|u| u.as_u64().map(|u| u as u16))
                    .collect::<Option<Vec<_>>>()?;
                return String::from_utf16(&units).ok();
            }
            let points: Vec<char> = o
                .get("$codepoints")?
                .as_array()?
                .iter()
                .map(|c| c.as_u64().and_then(|c| char::from_u32(c as u32)))
                .collect::<Option<Vec<_>>>()?;
            Some(points.into_iter().collect())
        }
        _ => None,
    }
}

/// Whether the value is a mapping in Python: a plain object, or the `$dict`
/// marker, which the interpreter decodes back into a dict. Every other
/// marker stands for a type that has no `get`.
fn is_mapping(v: &Value) -> bool {
    match v {
        Value::Object(_) => marker_key(v).is_none_or(|m| m == "$dict"),
        _ => false,
    }
}

/// The mapping's (key, value) pairs in insertion order, through a plain
/// object or the `$dict` marker.
fn dict_items(v: &Value) -> Vec<(Value, Value)> {
    let Some(o) = v.as_object() else {
        return Vec::new();
    };
    if marker_key(v) == Some("$dict") {
        return o
            .values()
            .next()
            .and_then(Value::as_array)
            .map(|pairs| {
                pairs
                    .iter()
                    .filter_map(|pair| {
                        if let [k, value] = pair.as_array().map(Vec::as_slice)? {
                            Some((k.clone(), value.clone()))
                        } else {
                            None
                        }
                    })
                    .collect()
            })
            .unwrap_or_default();
    }
    o.iter()
        .map(|(k, value)| (json!(k.clone()), value.clone()))
        .collect()
}

/// Python `mapping.get(key)`: the value the mapping holds under a str key,
/// `None` when the key is absent, and the interpreter's refusal when the
/// value has no `get`.
fn py_get<'v>(v: &'v Value, key: &str) -> Result<Option<&'v Value>, String> {
    if !is_mapping(v) {
        return Err(format!(
            "AttributeError: '{}' object has no attribute 'get'",
            type_name(v)
        ));
    }
    if let Value::Object(o) = v
        && marker_key(v) != Some("$dict")
    {
        return Ok(o.get(key));
    }
    // A `$dict` marker: the pair whose key equals the str key.
    for pair in marker_items(v).into_iter().flatten() {
        if let Some([k, value]) = pair.as_array().map(Vec::as_slice)
            && py_eq(k, &json!(key))
        {
            return Ok(Some(value));
        }
    }
    Ok(None)
}

/// Python truthiness of the value the interpreter hands over: an empty
/// container is false, a non-empty one true, zero false, and the recorder's
/// container markers follow the emptiness of the container they stand for.
fn truthy(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(b) => *b,
        Value::Number(n) => n.as_f64().map(|f| f != 0.0).unwrap_or(false),
        Value::String(s) => !s.is_empty(),
        Value::Array(a) => !a.is_empty(),
        Value::Object(o) => match marker_key(v) {
            // A plain mapping: false exactly when it is empty.
            None => !o.is_empty(),
            // A container: the emptiness of the container it encodes.
            Some("$tuple" | "$set" | "$bytes" | "$dict" | "$utf16" | "$codepoints") => {
                marker_items(v).is_none_or(|items| !items.is_empty())
            }
            // A number: false at zero, like every other number.
            Some("$num" | "$float" | "$int") => num(v).is_some_and(|x| x != 0.0),
            // An instance, a path and a cycle marker are objects: always true.
            Some(_) => true,
        },
    }
}

/// Python's type name for the value the interpreter hands over, so a
/// refusal names the type the frozen line would name.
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
        // The number markers stand for numbers, so they are named as such.
        Value::Object(o) => {
            if crate::pyconv::special_float(v).is_some() || o.contains_key("$float") {
                return "float".to_string();
            }
            match marker_key(v) {
                Some("$int") => "int".to_string(),
                Some("$bytes") => "bytes".to_string(),
                Some("$tuple") => "tuple".to_string(),
                Some("$set") => "set".to_string(),
                Some("$path") => "PosixPath".to_string(),
                Some("$utf16") | Some("$codepoints") => "str".to_string(),
                Some("$undefined") => "NoneType".to_string(),
                Some("$object") => o
                    .get("$object")
                    .and_then(Value::as_str)
                    .unwrap_or("object")
                    .to_string(),
                _ => "dict".to_string(),
            }
        }
    }
}

/// Python `str()` for the value shapes this surface sees.
fn py_str(v: &Value) -> String {
    match v {
        Value::Null => "None".to_string(),
        Value::Bool(b) => {
            if *b {
                "True".to_string()
            } else {
                "False".to_string()
            }
        }
        Value::Number(n) => {
            if n.is_f64() {
                float_str(n.as_f64().unwrap_or(f64::NAN))
            } else {
                n.to_string()
            }
        }
        Value::String(s) => s.clone(),
        Value::Array(a) => {
            let inner: Vec<String> = a.iter().map(py_repr).collect();
            format!("[{}]", inner.join(", "))
        }
        Value::Object(_) => match crate::pyconv::special_float(v) {
            Some(f) => float_str(f),
            None => match marker_key(v) {
                Some("$float") => float_str(
                    v.as_object()
                        .and_then(|o| o.get("$float"))
                        .and_then(Value::as_str)
                        .and_then(|text| text.parse::<f64>().ok())
                        .unwrap_or(f64::NAN),
                ),
                Some("$int") => v
                    .as_object()
                    .and_then(|o| o.get("$int"))
                    .and_then(Value::as_str)
                    .unwrap_or("0")
                    .to_string(),
                Some("$bytes") => bytes_str(marker_bytes(v).unwrap_or_default()),
                Some("$tuple") => tuple_str(&marker_items(v).cloned().unwrap_or_default()),
                Some("$set") => set_str(&marker_items(v).cloned().unwrap_or_default()),
                // A str and a `None` spell themselves.
                Some("$utf16") | Some("$codepoints") | Some("$undefined") => match py_string(v) {
                    Some(text) => text,
                    None => "None".to_string(),
                },
                Some("$path") => v
                    .as_object()
                    .and_then(|o| o.get("$path"))
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string(),
                _ => dict_str(&dict_items(v)),
            },
        },
    }
}

/// Python `repr()` for the value shapes this surface sees.
fn py_repr(v: &Value) -> String {
    match py_string(v) {
        Some(text) => repr_str(&text),
        None => py_str(v),
    }
}

/// Python `repr()` of a str: single quotes, double quotes when the text
/// holds a single quote and no double quote, and the interpreter's escapes.
fn repr_str(text: &str) -> String {
    let quote = if text.contains('\'') && !text.contains('"') {
        '"'
    } else {
        '\''
    };
    format!("{}{}{}", quote, escaped(text, quote), quote)
}

/// The text between the quotes, with Python's repr escapes.
fn escaped(text: &str, quote: char) -> String {
    let mut out = String::new();
    for c in text.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c == quote => out.push_str(&format!("\\{}", c)),
            c if printable(c) => out.push(c),
            c => {
                let code = c as u32;
                if code < 0x100 {
                    out.push_str(&format!("\\x{:02x}", code));
                } else if code < 0x10000 {
                    out.push_str(&format!("\\u{:04x}", code));
                } else {
                    out.push_str(&format!("\\U{:08x}", code));
                }
            }
        }
    }
    out
}

/// Python's `str.isprintable()`: not a control, format, surrogate,
/// private-use or separator character, the ASCII space aside.
fn printable(c: char) -> bool {
    if c == ' ' || c.is_ascii_graphic() {
        return true;
    }
    let code = c as u32;
    if code < 0x20 || code == 0x7f || (0x80..0xa0).contains(&code) {
        return false;
    }
    !matches!(
        code,
        0xa0 | 0x1680 | 0x2028 | 0x2029 | 0x202f | 0x205f | 0x3000
    ) && !(0x2000..=0x200a).contains(&code)
}

/// Python `str()`/`repr()` of a float: the shortest spelling that reads back
/// as the same number, positional inside the interpreter's range and `e`+sign
/// outside it, with `nan`/`inf` for the non-finite values.
fn float_str(x: f64) -> String {
    if x.is_nan() {
        return "nan".to_string();
    }
    if x.is_infinite() {
        return if x > 0.0 {
            "inf".to_string()
        } else {
            "-inf".to_string()
        };
    }
    let shortest = format!("{:e}", x);
    let exp: i32 = shortest
        .split_once('e')
        .and_then(|(_, e)| e.parse().ok())
        .unwrap_or(0);
    if (-4..16).contains(&exp) {
        let text = format!("{}", x);
        if text.contains('.') || text.contains('e') {
            text
        } else {
            format!("{}.0", text)
        }
    } else {
        let (mantissa, _) = shortest.split_once('e').unwrap_or((&shortest, "0"));
        let digits = exp.unsigned_abs().to_string();
        let digits = if digits.len() < 2 {
            format!("0{}", digits)
        } else {
            digits
        };
        format!("{}e{}{}", mantissa, if exp < 0 { '-' } else { '+' }, digits)
    }
}

/// Python `repr()` of a bytes value: the printable characters between `b'`
/// and `'`, the rest as escapes.
fn bytes_str(bytes: Vec<u8>) -> String {
    let mut out = String::from("b'");
    for byte in bytes {
        match byte {
            b'\'' => out.push_str("\\'"),
            b'\\' => out.push_str("\\\\"),
            0x20..=0x7e => out.push(byte as char),
            b'\n' => out.push_str("\\n"),
            b'\r' => out.push_str("\\r"),
            b'\t' => out.push_str("\\t"),
            other => out.push_str(&format!("\\x{:02x}", other)),
        }
    }
    out.push('\'');
    out
}

/// Python `str()` of a tuple: the items' reprs, with the one-item comma.
fn tuple_str(items: &[Value]) -> String {
    let inner: Vec<String> = items.iter().map(py_repr).collect();
    if inner.len() == 1 {
        format!("({},)", inner[0])
    } else {
        format!("({})", inner.join(", "))
    }
}

/// Python `str()` of a set: the items' reprs, or `set()` when it is empty.
fn set_str(items: &[Value]) -> String {
    if items.is_empty() {
        return "set()".to_string();
    }
    let inner: Vec<String> = items.iter().map(py_repr).collect();
    format!("{{{}}}", inner.join(", "))
}

/// Python `str()` of a mapping: `'key': value` pairs, or `{}`.
fn dict_str(pairs: &[(Value, Value)]) -> String {
    if pairs.is_empty() {
        return "{}".to_string();
    }
    let inner: Vec<String> = pairs
        .iter()
        .map(|(k, v)| format!("{}: {}", py_repr(k), py_repr(v)))
        .collect();
    format!("{{{}}}", inner.join(", "))
}

/// Python hashability: a list, a dict and a set are unhashable, a tuple only
/// when one of its items is, and the innermost unhashable item is the type
/// the interpreter names.
fn unhashable_type(v: &Value) -> Option<String> {
    match v {
        Value::Array(_) => Some("list".to_string()),
        Value::Object(_) => match marker_key(v) {
            None | Some("$dict") => Some("dict".to_string()),
            Some("$set") => Some("set".to_string()),
            Some("$tuple") => {
                marker_items(v).and_then(|items| items.iter().find_map(unhashable_type))
            }
            _ => None,
        },
        _ => None,
    }
}

/// Python `value[key]` for a str key: the subscript refusal of every type
/// that has no str keys, and `KeyError` for a mapping without the key.
fn py_get_item(v: &Value, key: &str) -> Result<Value, String> {
    if is_mapping(v) {
        return match py_get(v, key)? {
            Some(value) => Ok(value.clone()),
            None => Err(format!("KeyError: '{}'", key)),
        };
    }
    Err(match v {
        Value::Array(_) => {
            "TypeError: list indices must be integers or slices, not str".to_string()
        }
        Value::Object(_) => match marker_key(v) {
            Some("$tuple") => {
                "TypeError: tuple indices must be integers or slices, not str".to_string()
            }
            Some("$bytes") => {
                "TypeError: byte indices must be integers or slices, not str".to_string()
            }
            _ => format!("TypeError: '{}' object is not subscriptable", type_name(v)),
        },
        // A str (and the `$utf16`/`$codepoints` markers that spell one) has its
        // own refusal, named for the key's kind.
        _ if py_string(v).is_some() => {
            "TypeError: string indices must be integers, not 'str'".to_string()
        }
        _ => format!("TypeError: '{}' object is not subscriptable", type_name(v)),
    })
}

/// Python `for item in value`: the items the interpreter iterates, and its
/// refusal for a value that cannot be iterated at all.
fn py_iter(v: &Value) -> Result<Vec<Value>, String> {
    if let Value::Array(items) = v {
        return Ok(items.clone());
    }
    // A str spells its characters, through the `$utf16`/`$codepoints` markers
    // as well.
    if let Some(text) = py_string(v) {
        return Ok(text.chars().map(|c| json!(c.to_string())).collect());
    }
    let items = match v {
        Value::Object(_) => match marker_key(v) {
            Some("$tuple") | Some("$set") => marker_items(v).cloned().unwrap_or_default(),
            Some("$bytes") => marker_bytes(v)
                .unwrap_or_default()
                .into_iter()
                .map(|b| json!(b))
                .collect(),
            // Iterating a mapping yields its keys, in insertion order.
            None => dict_items(v).into_iter().map(|(k, _)| k).collect(),
            _ => return Err(not_iterable(v)),
        },
        _ => return Err(not_iterable(v)),
    };
    Ok(items)
}

/// Python's refusal for a value that cannot be iterated at all.
fn not_iterable(v: &Value) -> String {
    format!("TypeError: '{}' object is not iterable", type_name(v))
}

/// The number as f64, Python-comparable: a bool is an int in Python, and
/// the special floats are the numbers they stand for.
/// The number a Python int-compatible value carries: a JSON int, a bool
/// (which is an int), a float, and a Python int too large for JSON, which
/// crosses as the recorder's `$int` marker.
#[allow(dead_code)]
fn num(v: &Value) -> Option<f64> {
    match v {
        Value::Bool(b) => Some(if *b { 1.0 } else { 0.0 }),
        Value::Object(o) if o.len() == 1 => {
            if let Some(text) = o.get("$float").and_then(Value::as_str) {
                return text.parse::<f64>().ok();
            }
            o.get("$int")
                .and_then(Value::as_str)
                .and_then(|digits| digits.parse::<f64>().ok())
                .or_else(|| crate::pyconv::special_float(v))
        }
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

/// Python `==` on the value shapes this surface sees: numbers compare across
/// int and float, lists and dicts structurally, bytes as their bytes, and
/// every other pair is unequal.
#[allow(dead_code)]
fn py_eq(a: &Value, b: &Value) -> bool {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return x == y;
    }
    if let (Some(x), Some(y)) = (marker_bytes(a), marker_bytes(b)) {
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
    let Some(text) = py_string(&output) else {
        return Ok(Value::String("".to_string()));
    };
    let re = architecture_regex();
    if let Some(captures) = re.captures(&text) {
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
    // The frozen decision table reads all three state values BEFORE its first
    // refusal: `hardware.get("raspberry_pi_5")`, then
    // `hardware.get("npu", {}).get("devices", [])` and
    // `hardware.get("npu", {}).get("hailo_arch", "")`. A hardware value (or
    // its `npu`) that has no `get` is therefore refused by the interpreter
    // before the "Requires Raspberry Pi 5" refusal is reached.
    let is_pi = match py_get(&hardware, "raspberry_pi_5")? {
        Some(value) => truthy(value),
        None => false,
    };
    let npu = match py_get(&hardware, "npu")? {
        Some(npu) => npu.clone(),
        None => json!({}),
    };
    // The frozen reads only ASSIGN these two: the device list is iterated by
    // the `any(...)` line below, so a non-iterable one is refused only once the
    // table reaches that line.
    let nodes = py_get(&npu, "devices")?
        .cloned()
        .unwrap_or_else(|| json!([]));
    let arch = match py_get(&npu, "hailo_arch")? {
        Some(value) => value.clone(),
        None => json!(""),
    };

    // 1. not a Raspberry Pi 5 -> "Requires Raspberry Pi 5"
    if !is_pi {
        return Ok(obj(vec![
            ("ready", json!(false)),
            ("reason", json!("Requires Raspberry Pi 5")),
        ]));
    }

    // 2. no node with "hailo" in its name -> AI HAT+ 2 refusal
    let has_hailo = py_iter(&nodes)?.iter().any(|node| {
        py_str(node)
            .chars()
            .flat_map(char::to_lowercase)
            .collect::<String>()
            .contains("hailo")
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
    if !py_eq(&arch, &json!(NPU_ARCH)) {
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
    let model_files_ready = model_files.as_ref().is_some_and(truthy);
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
    // Python throws AttributeError if settings is not a dict-like object, and
    // `Path(value)` refuses anything that is not a str or a path.
    let mut values = Map::new();
    for (name, env) in [
        ("hailo_encoder_hef", "TIHULU_HAILO_ENCODER_HEF"),
        ("hailo_decoder_hef", "TIHULU_HAILO_DECODER_HEF"),
        ("hailo_npy_dir", "TIHULU_HAILO_WHISPER_NPY_DIR"),
    ] {
        let value = match py_get(&settings, name)? {
            Some(value) if truthy(value) => value.clone(),
            _ => continue,
        };
        let text = match py_string(&value) {
            Some(text) => text,
            // `Path(value)`: the interpreter's refusal, named for the value.
            None if marker_key(&value) == Some("$path") => py_str(&value),
            None => {
                return Err(format!(
                    "TypeError: argument should be a str or an os.PathLike object where \
                     __fspath__ returns a str, not '{}'",
                    type_name(&value)
                ));
            }
        };
        // Replicate `str(Path(value))` without expanduser()
        values.insert(env.to_string(), json!(path_str(&text)));
    }
    Ok(Value::Object(values))
}

/// Port of `validate_language` (`npu_backend.py:229`).
pub fn validate_language(value: Value) -> Result<Value, String> {
    // `value not in LANGUAGES`: tuple membership, so a str compares and every
    // other shape (a set, a dict, a number) never equals a language code.
    let lang = py_string(&value).unwrap_or_default();
    if !LANGUAGES.contains(&lang.as_str()) {
        return Err(
            "ValueError: Not a language supported by the installed Whisper tokenizer".to_string(),
        );
    }
    Ok(Value::String(lang))
}

/// The `{x["id"]: x for x in devices}` mapping, in the frozen comprehension's
/// key order, with the interpreter's refusals: a non-iterable device list, an
/// unsubscriptable item and an unhashable id.
fn device_map(devices: &Value) -> Result<Vec<(Value, Value)>, String> {
    let mut available: Vec<(Value, Value)> = Vec::new();
    for device in py_iter(devices)? {
        let id = py_get_item(&device, "id")?;
        if let Some(kind) = unhashable_type(&id) {
            return Err(format!("TypeError: unhashable type: '{}'", kind));
        }
        // A repeated id keeps its first position and takes the last value.
        if let Some(slot) = available.iter_mut().find(|(key, _)| py_eq(key, &id)) {
            slot.1 = device;
        } else {
            available.push((id, device));
        }
    }
    Ok(available)
}

/// The value the frozen comprehension holds under a str key.
fn device_of<'a>(available: &'a [(Value, Value)], key: &str) -> Option<&'a Value> {
    available
        .iter()
        .find(|(id, _)| py_eq(id, &json!(key)))
        .map(|(_, device)| device)
}

/// Port of `choose_backend` (`npu_backend.py:242`).
pub fn choose_backend(profile: Value, selection: Value) -> Result<Value, String> {
    // `selection not in BACKENDS`: tuple membership, so a str compares and no
    // other shape (a set, a dict, a number) is ever a backend.
    let selection = py_string(&selection)
        .filter(|s| BACKENDS.contains(&s.as_str()))
        .ok_or_else(|| "ValueError: Backend must be auto/cpu/gpu/npu".to_string())?;

    // `available = {x["id"]: x for x in profile["devices"]}`: the subscript
    // refusals come from the profile itself, the iteration from the device
    // list, then the comprehension's own.
    let devices = py_get_item(&profile, "devices")?;
    let available = device_map(&devices)?;

    if selection == "auto" {
        // Whitelisted runtime, not GPU presence. Later adapters can report ready_gpu.
        for key in ["npu", "gpu", "cpu"] {
            // `profile["speech"].get("ready_" + key) and available[key]["detected"]`:
            // the frozen `and` stops before the device when the runtime is not ready.
            let speech = py_get_item(&profile, "speech")?;
            let speech_ready = py_get(&speech, &format!("ready_{}", key))?
                .map(truthy)
                .unwrap_or(false);
            if !speech_ready {
                continue;
            }
            let device =
                device_of(&available, key).ok_or_else(|| format!("KeyError: '{}'", key))?;
            if truthy(&py_get_item(device, "detected")?) {
                let name = py_get_item(device, "name")?;
                return Ok(obj(vec![
                    ("selected", json!(key)),
                    ("ready", json!(true)),
                    ("detected_device", name),
                ]));
            }
        }
        // Fallback to CPU: the frozen reason, with the CPU device's name.
        let cpu = device_of(&available, "cpu").ok_or_else(|| "KeyError: 'cpu'".to_string())?;
        let cpu_name = py_get_item(cpu, "name")?;
        return Ok(obj(vec![
            ("selected", json!("cpu")),
            ("ready", json!(false)),
            ("detected_device", cpu_name),
            (
                "reason",
                json!("No compatible installed speech executable/model"),
            ),
        ]));
    }

    // Explicit selection
    let item = device_of(&available, &selection)
        .cloned()
        .ok_or_else(|| format!("KeyError: '{}'", selection))?;
    // `bool(profile["speech"].get("ready_" + selection) and item["detected"])`
    let speech = py_get_item(&profile, "speech")?;
    let speech_ready = py_get(&speech, &format!("ready_{}", selection))?
        .map(truthy)
        .unwrap_or(false);
    let ready = speech_ready && truthy(&py_get_item(&item, "detected")?);
    let name = py_get_item(&item, "name")?;

    Ok(obj(vec![
        ("selected", json!(selection)),
        ("ready", json!(ready)),
        ("detected_device", name),
        (
            "reason",
            if ready {
                Value::Null
            } else {
                json!("Selected hardware is detected only or model runtime is missing")
            },
        ),
    ]))
}

/// Port of `hardware_issue` (`npu_backend.py:274`).
pub fn hardware_issue(key: Value, hardware: Value) -> Result<Value, String> {
    // `key not in PROFILE_BACKENDS`: the interpreter hashes the key first, so
    // an unhashable one is refused by name, and every hashable one that is not
    // a profile key is refused as an unknown profile.
    let key_str = match unhashable_type(&key) {
        Some(kind) => return Err(format!("TypeError: unhashable type: '{}'", kind)),
        None => py_string(&key).unwrap_or_default(),
    };
    // Validate profile
    let profile_backend = PROFILE_BACKENDS.iter().find(|(k, _)| *k == key_str);
    if profile_backend.is_none() {
        return Err("ValueError: Unknown AI profile".to_string());
    }

    // RAM check: `isinstance(ram, int) and ram < PROFILE_MIN_RAM_MIB[key]`, and
    // a bool is an int in Python.
    let ram = py_get(&hardware, "ram_mib")?
        .cloned()
        .unwrap_or(Value::Null);
    if let Some(ram) = int_of(&ram) {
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

    // GPU/VRAM check: `gpu = hardware.get("gpu") or {}`, so a false gpu value
    // leaves the frozen empty mapping.
    let gpu = match py_get(&hardware, "gpu")? {
        Some(gpu) if truthy(gpu) => gpu.clone(),
        _ => json!({}),
    };
    let min_vram = PROFILE_MIN_VRAM_MIB
        .iter()
        .find(|(k, _)| *k == key_str)
        .map(|(_, v)| *v)
        .unwrap_or(0);
    if min_vram > 0 {
        if !truthy(py_get(&gpu, "detected")?.unwrap_or(&Value::Null)) {
            return Ok(Value::String(
                "A verified NVIDIA CUDA GPU is required".to_string(),
            ));
        }
        let vram = py_get(&gpu, "vram_mib")?.cloned().unwrap_or(Value::Null);
        if int_of(&vram).is_none_or(|vram| vram < min_vram) {
            return Ok(Value::String(
                "NVIDIA VRAM below profile minimum".to_string(),
            ));
        }
    }

    // Pi5 hardware check
    if key_str.starts_with("pi5") {
        let is_pi5 = truthy(py_get(&hardware, "raspberry_pi_5")?.unwrap_or(&Value::Null));
        if !is_pi5 {
            return Ok(Value::String(format!("{}{}", PI5_REASON_A, PI5_REASON_B)));
        }
    }

    // HAT+2 Hailo checks
    if key_str == NPU_PROFILE_KEY {
        // `npu = hardware.get("npu", {})`, `detected = npu.get("devices") or []`:
        // both only assign, so a non-iterable device list is refused by the
        // `any(...)` line below, not here.
        let npu = match py_get(&hardware, "npu")? {
            Some(npu) => npu.clone(),
            None => json!({}),
        };
        let detected = match py_get(&npu, "devices")? {
            Some(devices) if truthy(devices) => devices.clone(),
            _ => json!([]),
        };
        let has_hailo = py_iter(&detected)?.iter().any(|device| {
            py_str(device)
                .chars()
                .flat_map(char::to_lowercase)
                .collect::<String>()
                .contains("hailo")
        });
        if !has_hailo {
            return Ok(Value::String(
                "Hailo device not detected; HAT+ 2 mode is preview-only".to_string(),
            ));
        }
        let arch = py_get(&npu, "hailo_arch")?.cloned().unwrap_or(Value::Null);
        if !py_eq(&arch, &json!(NPU_ARCH)) {
            return Ok(Value::String(
                "Hailo-10H not verified (hailortcli fw-control identify)".to_string(),
            ));
        }
    }

    Ok(Value::Null)
}

/// Port of `profile_backend` (`npu_backend.py:309`).
pub fn profile_backend(key: Value, hailo_ready: Value) -> Result<Value, String> {
    // `key not in PROFILE_BACKENDS`: an unhashable key is refused by name, a
    // hashable one that is not a profile key is an unknown profile.
    let key_str = match unhashable_type(&key) {
        Some(kind) => return Err(format!("TypeError: unhashable type: '{}'", kind)),
        None => py_string(&key).unwrap_or_default(),
    };
    let profile_backend = PROFILE_BACKENDS
        .iter()
        .find(|(k, _)| *k == key_str)
        .ok_or_else(|| "ValueError: Unknown AI profile".to_string())?;

    let backend = if key_str == NPU_PROFILE_KEY && truthy(&hailo_ready) {
        "npu"
    } else {
        profile_backend.1
    };

    Ok(Value::String(backend.to_string()))
}

/// Port of `npu_engine_name` (`npu_backend.py:325`).
pub fn npu_engine_name(hailo_ready: Value, ov_ready: Value) -> Result<Value, String> {
    if truthy(&hailo_ready) {
        return Ok(Value::String("hailo_whisper".to_string()));
    }
    if truthy(&ov_ready) {
        return Ok(Value::String("openvino_genai".to_string()));
    }
    Ok(Value::Null)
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
    requested_backend: Value,
) -> Result<Value, String> {
    let lang = py_string(&language).unwrap_or_default();

    // "auto" is a speech-detection MODE, not an ISO language code.
    // `language not in LANGUAGES`: tuple membership, so only a str compares,
    // and the refusal spells the language exactly as `str()` does.
    if lang != "auto" && !LANGUAGES.contains(&lang.as_str()) {
        return Err(format!(
            "ValueError: Unsupported transcription language: {}",
            py_str(&language)
        ));
    }

    let backend = py_string(&requested_backend).unwrap_or_default();

    if backend == "off" {
        return Err("RuntimeError: Offline transcription disabled in Settings".to_string());
    }

    if !CAPTION_BACKENDS.contains(&backend.as_str()) {
        return Err("RuntimeError: Invalid offline speech backend".to_string());
    }

    Ok(Value::String(backend))
}
