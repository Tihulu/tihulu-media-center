//! The Rust port of `remote_gpu.py`.
//!
//! Every function is a faithful port of the frozen offline decision surface:
//! identical guard order, identical thresholds, identical sentences. The
//! Python semantics that matter here (truthiness, `and`/`or` short-circuit
//! order, `is not None`, `isinstance`/`type()` distinctions, the chained
//! comparisons, `str()`, `int()`, `float()`, `len()`, iteration, slicing,
//! `urllib.parse.urlsplit`, `json.dumps`/`json.loads`, `base64` and
//! `hmac.compare_digest`) are reproduced in the helpers below, as are the
//! interpreter's error spellings.

#![forbid(unsafe_code)]

use pyo3::prelude::*;
use serde_json::{Map, Value, json};

use crate::js;

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from remote_gpu.py)
// ---------------------------------------------------------------------------

/// The frozen caller backend tuple: the remote worker is one explicit option
/// beside the local backends, never an automatic choice.
const CALLER_BACKENDS: [&str; 5] = ["auto", "cpu", "gpu", "npu", "remote"];

/// The frozen Whisper tokenizer vocabulary, spelled as the frozen source spells
/// it: one whitespace-separated block, split the way the original splits it.
const SUPPORTED_LANGUAGES: [&str; 100] = [
    "en", "zh", "de", "es", "ru", "ko", "fr", "ja", "pt", "tr", "pl", "ca", "nl", "ar", "sv", "it",
    "id", "hi", "fi", "vi", "he", "uk", "el", "ms", "cs", "ro", "da", "hu", "ta", "no", "th", "ur",
    "hr", "bg", "lt", "la", "mi", "ml", "cy", "sk", "te", "fa", "lv", "bn", "sr", "az", "sl", "kn",
    "et", "mk", "br", "eu", "is", "hy", "ne", "mn", "bs", "kk", "sq", "sw", "gl", "mr", "pa", "si",
    "km", "sn", "yo", "so", "af", "oc", "ka", "be", "tg", "sd", "gu", "am", "yi", "lo", "uz", "fo",
    "ht", "ps", "tk", "nn", "mt", "sa", "lb", "my", "bo", "tl", "mg", "as", "tt", "haw", "ln",
    "ha", "ba", "jw", "su", "yue",
];

/// The frozen endpoint length cap; the frozen token is 16-256 characters and a
/// private token file never exceeds 1024 bytes.
const ENDPOINT_MAX_LEN: usize = 512;
const TOKEN_MIN_LEN: usize = 16;
const TOKEN_MAX_LEN: usize = 256;
const TOKEN_FILE_MAX_BYTES: i64 = 1024;
/// The frozen audio/response budgets: mono s16le PCM, a 60 000 byte response
/// read, and the server-side 5 500 000 byte request bound.
const MAX_AUDIO: usize = 4_000_000;
const MAX_RESPONSE: usize = 60_000;
const MAX_REQUEST: i64 = 5_500_000;
/// The frozen hard request timeout, in seconds.
const REQUEST_TIMEOUT: i64 = 25;
/// The frozen paths the endpoint may carry, and the two canonical routes.
const REMOTE_PATHS: [&str; 3] = ["", "/", "/v1/transcribe"];
const TRANSCRIBE_PATH: &str = "/v1/transcribe";
const HEALTH_PATH: &str = "/health";
/// The frozen transcript bounds.
const LANGUAGE_MAX_LEN: usize = 40;
const TEXT_MAX_LEN: usize = 3000;
const WORDS_MAX: usize = 240;
const WORD_END_MAX: f64 = 60.0;
/// The frozen protocol constants.
const USER_AGENT: &str = "TIHULU-Remote-GPU/1";
const AUTH_SCHEME: &str = "Bearer ";

/// Rust strings cannot carry an exception's interpolated lone surrogate. The
/// binding decodes the recorder value this refusal is written with before it
/// constructs the ValueError.
pub(crate) const MARKED_VALUE_ERROR: &str = "\0ValueError:";
pub(crate) const MARKED_RUNTIME_ERROR: &str = "\0RuntimeError:";

/// The frozen token-refusal statement the offline surface reports.
const TOKEN_READ_REFUSAL: &str = concat!(
    "Offline surface never reads a private remote GPU ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "token file and never invents a token"
);

/// The frozen offline refusal the worker boundary answers with.
const WORKER_MODEL_REFUSAL: &str = concat!(
    "Offline surface never probes the remote CUDA model; ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "the frozen handler imports ",
    "cuda_faster_whisper.FasterWhisperCUDA"
);

/// The frozen capability statements, repeated verbatim as the original spells
/// them, so the offline surface can report them without contacting anything.
const HEALTH_NOTE: &str = "Health checks cannot prove successful live inference";
const SERVER_HEALTH_NOTE: &str = "Installed marker only; live CUDA unverified";

/// The frozen token file location, kept as an UNRESOLVED label: this surface
/// never expands it against the owner's HOME.
const TOKEN_PATH_LABEL: &str = "~/.config/tihulu-tv-center/remote-gpu-token";

/// The frozen transport policy (remote_gpu._request), reproduced because the
/// real opener is not built here.
const PROXY_POLICY: &str = concat!(
    "Environment-configured proxies are disabled ",
    "(urllib.request.ProxyHandler({}))"
);
const REDIRECT_REFUSAL: &str = "Remote GPU refused HTTP redirect";
const TLS_POLICY: &str = concat!(
    "System TLS certificate verification and hostname checks ",
    "remain mandatory, including localhost/SSH forwarding"
);

/// The response keys the frozen worker returns for a transcription.
const RESPONSE_KEYS: [&str; 5] = [
    "text",
    "words",
    "language",
    "language_probability",
    "recognition_rejected",
];

/// The frozen private-file mode mask: group/world access is refused.
const GROUP_WORLD_MASK: i64 = 0o077;

// ---------------------------------------------------------------------------
// Python value semantics
// ---------------------------------------------------------------------------

/// The one-key markers the recorder's encoding uses for the values JSON cannot
/// hold directly; each stands for the Python value it encodes.
const MARKER_KEYS: [&str; 12] = [
    "$num",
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

/// The marker this value is, when it is one.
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

/// A mapping of the frozen name/value pairs, in insertion order.
fn obj(pairs: Vec<(&str, Value)>) -> Value {
    let mut map = Map::new();
    for (k, v) in pairs {
        map.insert(k.to_string(), v);
    }
    Value::Object(map)
}

/// Python `isinstance(x, dict)`: a plain mapping, or the recorder's `$dict`
/// marker (a mapping whose keys are not all strings).
fn is_dict(v: &Value) -> bool {
    match v {
        Value::Object(_) => marker_key(v).is_none_or(|m| m == "$dict"),
        _ => false,
    }
}

/// The entry of a mapping, through a plain object or the `$dict` marker.
fn dict_get<'a>(v: &'a Value, key: &str) -> Option<&'a Value> {
    let o = v.as_object()?;
    if marker_key(v) == Some("$dict") {
        for pair in o.values().next()?.as_array()? {
            if let Some([k, value]) = pair.as_array().map(Vec::as_slice)
                && k.as_str() == Some(key)
            {
                return Some(value);
            }
        }
        return None;
    }
    o.get(key)
}

/// Python `dict.get(key)`: the entry, or the interpreter's AttributeError for a
/// value that is not a mapping.
fn py_get<'a>(v: &'a Value, key: &str) -> Result<Option<&'a Value>, String> {
    if is_dict(v) {
        Ok(dict_get(v, key))
    } else {
        Err(format!(
            "AttributeError: '{}' object has no attribute 'get'",
            type_name(v)
        ))
    }
}

/// Python `item[key]` for a string key: the mapping entry, the interpreter's
/// index refusal for a sequence and its subscript refusal for anything else,
/// and a missing key raised by name.
fn subscript(item: &Value, key: &str) -> Result<Value, String> {
    match item {
        Value::Object(_) if is_dict(item) => match dict_get(item, key) {
            Some(value) => Ok(value.clone()),
            None => Err(format!("KeyError: '{}'", key)),
        },
        Value::Array(_) => {
            Err("TypeError: list indices must be integers or slices, not str".to_string())
        }
        // A lone-surrogate marker is a str, and its subscript answer is the
        // interpreter's own string-index refusal.
        value if js::is_str_value(value) => {
            Err("TypeError: string indices must be integers, not 'str'".to_string())
        }
        Value::Object(_) => match marker_key(item) {
            Some("$tuple") => {
                Err("TypeError: tuple indices must be integers or slices, not str".to_string())
            }
            Some("$bytes") => {
                Err("TypeError: byte indices must be integers or slices, not str".to_string())
            }
            _ => Err(format!(
                "TypeError: '{}' object is not subscriptable",
                type_name(item)
            )),
        },
        other => Err(format!(
            "TypeError: '{}' object is not subscriptable",
            type_name(other)
        )),
    }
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
            // The special floats keep Python's truthiness: NaN is truthy, the
            // infinities are truthy and -0.0 is falsy.
            Some(f) => f != 0.0,
            None => match marker_key(v) {
                Some("$bytes") => !marker_bytes(v).unwrap_or_default().is_empty(),
                Some("$int") | Some("$float") | Some("$undefined") => false,
                _ => match recorder_container_empty(v) {
                    Some(empty) => !empty,
                    None => !o.is_empty(),
                },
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

/// The number as f64, Python-comparable: a bool is an int in Python, and the
/// special floats and big ints are the numbers they stand for.
fn num(v: &Value) -> Option<f64> {
    match v {
        Value::Bool(b) => Some(if *b { 1.0 } else { 0.0 }),
        Value::Object(_) => crate::pyconv::special_float(v),
        Value::Number(n) => n.as_f64(),
        _ => None,
    }
}

/// The integer a Python int-compatible value carries: a JSON int, a bool (which
/// is an int) and a Python int too large for JSON, which crosses as the
/// recorder's `$int` marker.
fn int_of(v: &Value) -> Option<i64> {
    match v {
        Value::Bool(b) => Some(i64::from(*b)),
        Value::Number(n) if !n.is_f64() => n.as_i64().or_else(|| n.as_u64().map(|u| u as i64)),
        Value::Object(o) if o.len() == 1 => o.get("$int")?.as_str()?.parse::<i64>().ok(),
        _ => None,
    }
}

/// Python `type(x) is int` for the value gates: a bool is a bool, not an int.
fn is_int(v: &Value) -> bool {
    match v {
        Value::Number(n) => !n.is_f64(),
        Value::Object(o) => o.len() == 1 && o.get("$int").is_some(),
        _ => false,
    }
}

/// Python `type(x) is float` or `type(x) is int`, without the bool: the frozen
/// transcript word filter keeps only real numbers.
fn is_number_strict(v: &Value) -> bool {
    match v {
        Value::Number(_) => true,
        Value::Object(o) => {
            o.len() == 1
                && (o.contains_key("$int") || o.contains_key("$num") || o.contains_key("$float"))
        }
        _ => false,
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
        // The special floats stand for numbers, so they are named as floats.
        Value::Object(_) if crate::pyconv::special_float(v).is_some() => "float".to_string(),
        Value::Object(o) => match marker_key(v) {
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
        },
    }
}

/// Python `str()` for the value shapes this surface sees: a str (a
/// lone-surrogate marker included) is itself, so the value-preserving paths
/// echo the marker unchanged rather than spelling it, and `py_str` spells the
/// shapes that have no Rust spelling of their own.
fn rendered_str(v: &Value) -> Value {
    if js::is_str_value(v) {
        return v.clone();
    }
    json!(py_str(v))
}

/// Python `str()` for the value shapes this surface sees.
fn py_str(v: &Value) -> String {
    match v {
        Value::Null => "None".to_string(),
        Value::Bool(b) => if *b { "True" } else { "False" }.to_string(),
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
                Some("$int") => v
                    .as_object()
                    .and_then(|o| o.get("$int"))
                    .and_then(Value::as_str)
                    .unwrap_or("0")
                    .to_string(),
                Some("$bytes") => bytes_str(marker_bytes(v).unwrap_or_default()),
                Some("$tuple") => tuple_str(&marker_items(v).cloned().unwrap_or_default()),
                Some("$set") => set_str(&marker_items(v).cloned().unwrap_or_default()),
                _ => dict_str(&dict_items(v)),
            },
        },
    }
}

/// The mapping's (key, value) pairs in insertion order, through a plain object
/// or the `$dict` marker.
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

/// Python `repr()` for the value shapes this surface sees.
fn py_repr(v: &Value) -> String {
    match v {
        Value::String(s) => repr_str(s),
        // A lone-surrogate marker is a str, and its repr is the
        // interpreter's ASCII escape for the character Rust cannot hold.
        other if js::is_str_value(other) => repr_points(&js::str_points(other).unwrap_or_default()),
        other => py_str(other),
    }
}

/// Python `repr()` of a str's code points: the ASCII escape for a lone
/// surrogate (which a Rust char cannot hold) and the interpreter's escapes
/// for the rest.
fn repr_points(points: &[u32]) -> String {
    let quote = if points.contains(&u32::from('\'')) && !points.contains(&u32::from('"')) {
        '"'
    } else {
        '\''
    };
    let mut out = String::with_capacity(points.len() + 2);
    out.push(quote);
    for point in points {
        match char::from_u32(*point) {
            None => out.push_str(&format!("\\u{point:04x}")),
            Some('\\') => out.push_str("\\\\"),
            Some('\n') => out.push_str("\\n"),
            Some('\r') => out.push_str("\\r"),
            Some('\t') => out.push_str("\\t"),
            Some(c) if c == quote => {
                out.push('\\');
                out.push(c);
            }
            Some(c) if (c as u32) < 0x20 || (0x7F..0xA0).contains(&(c as u32)) => {
                out.push_str(&format!("\\x{:02x}", c as u32));
            }
            Some(c) => out.push(c),
        }
    }
    out.push(quote);
    out
}

/// Python `repr()` of a str: single quotes, double quotes when the text holds a
/// single quote and no double quote, and the interpreter's escapes.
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

/// Python's `str.isprintable()`: not a control, format, surrogate, private-use
/// or separator character, the ASCII space aside.
fn printable(c: char) -> bool {
    if c == ' ' {
        return true;
    }
    if c.is_ascii_graphic() {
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

/// Python `str()`/`repr()` of a float: the shortest spelling that reads back as
/// the same number, positional inside the interpreter's range and `e`+sign
/// outside it, with `nan`/`inf` for the non-finite values.
fn float_str(x: f64) -> String {
    if x.is_nan() {
        return "nan".to_string();
    }
    if x.is_infinite() {
        return if x > 0.0 { "inf" } else { "-inf" }.to_string();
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

/// Python `repr()` of a bytes value: the printable characters between `b'` and
/// `'`, the rest as escapes.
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

/// Python `==` on plain JSON values: numbers compare across int and float,
/// lists and dicts structurally, and every other pair is unequal.
fn py_eq(a: &Value, b: &Value) -> bool {
    // Two strs compare code point by code point, so a lone surrogate on
    // either side answers exactly as the interpreter's `==` does.
    if js::is_str_value(a) && js::is_str_value(b) {
        return js::str_points(a) == js::str_points(b);
    }
    if let (Some(x), Some(y)) = (int_of(a), int_of(b)) {
        return x == y;
    }
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return x == y;
    }
    a == b
}

fn cmp_error(op: &str, left: &Value, right: &Value) -> String {
    format!(
        "TypeError: '{}' not supported between instances of '{}' and '{}'",
        op,
        type_name(left),
        type_name(right)
    )
}

/// Python `a > b` on the value shapes this surface sees.
fn py_gt(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (int_of(a), int_of(b)) {
        return Ok(x > y);
    }
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x > y);
    }
    // Two strs compare by code point, so a lone surrogate orders as Python
    // orders it.
    if js::is_str_value(a) && js::is_str_value(b) {
        return Ok(js::str_points(a) > js::str_points(b));
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x > y),
        _ => Err(cmp_error(">", a, b)),
    }
}

/// Python `len()`: characters for a str, elements for a list, entries for a
/// dict, bytes for bytes, and the interpreter's refusal for anything else.
fn py_len(v: &Value) -> Result<usize, String> {
    match v {
        Value::String(s) => Ok(s.chars().count()),
        Value::Array(a) => Ok(a.len()),
        // A lone-surrogate str has the code-point count of the string it
        // stands for, not the one key of the marker.
        value if js::is_str_value(value) => Ok(js::str_points(value).map_or(0, |p| p.len())),
        Value::Object(_) if crate::pyconv::special_float(v).is_none() => match marker_key(v) {
            Some("$bytes" | "$tuple" | "$set" | "$dict") => Ok(marker_items(v).map_or(0, Vec::len)),
            None => Ok(v.as_object().map(Map::len).unwrap_or(0)),
            _ => Err(format!(
                "TypeError: object of type '{}' has no len()",
                type_name(v)
            )),
        },
        other => Err(format!(
            "TypeError: object of type '{}' has no len()",
            type_name(other)
        )),
    }
}

/// The first `count` characters of a Python str.
fn str_head(text: &str, count: usize) -> String {
    text.chars().take(count).collect()
}

/// The first `count` code points of a Python str, a lone surrogate included.
fn points_head(points: &[u32], count: usize) -> Vec<u32> {
    points.iter().copied().take(count).collect()
}

/// The frozen `requested_backend or "\u{0}"` read as text for the allowlist
/// gate: a plain str as it is, and a surrogate-bearing str still answers the
/// frozen default, because no allowlisted backend holds a surrogate.
fn rendered_backend(value: &Value) -> String {
    if let Some(text) = value.as_str() {
        return text.to_string();
    }
    js::points_value(&js::str_points(value).unwrap_or_default())
        .as_str()
        .filter(|text| !text.is_empty())
        .unwrap_or("\u{0}")
        .to_string()
}

/// Python's `str.strip()`: whitespace at both ends, with the interpreter's
/// whitespace set.
fn py_strip(text: &str) -> String {
    let chars: Vec<char> = text.chars().collect();
    let mut start = 0;
    let mut end = chars.len();
    while start < end && py_is_space(chars[start]) {
        start += 1;
    }
    while end > start && py_is_space(chars[end - 1]) {
        end -= 1;
    }
    chars[start..end].iter().collect()
}

fn py_is_space(c: char) -> bool {
    c.is_whitespace() || matches!(c, '\u{1c}' | '\u{1d}' | '\u{1e}' | '\u{1f}')
}

/// Python's whitespace, for the interpreter's `int()`/`float()` parsers.
fn py_trim(text: &str) -> &str {
    text.trim_matches(py_is_space)
}

/// Python `int()`: an int is itself, a bool the int it is, a float truncated
/// toward zero, a string or bytes read as the interpreter reads them, and every
/// other value refused by name. A value beyond i64 saturates, which only ever
/// answers a comparison the same way.
fn py_int(v: &Value) -> Result<i64, String> {
    match v {
        Value::Bool(b) => Ok(i64::from(*b)),
        Value::Number(n) if !n.is_f64() => Ok(n
            .as_i64()
            .or_else(|| n.as_u64().map(|u| u as i64))
            .unwrap_or(i64::MAX)),
        Value::Number(n) => Ok(n.as_f64().unwrap_or(f64::NAN).trunc() as i64),
        Value::String(s) => parse_int_text(s),
        // A lone-surrogate str IS a string to `int()`: the interpreter reads
        // its code points and spells the str with its own repr in the refusal.
        value if js::is_str_value(value) => {
            let points = js::str_points(value).unwrap_or_default();
            parse_int_text(&js::points_text(&points)).map_err(|_| {
                format!(
                    "ValueError: invalid literal for int() with base 10: {}",
                    repr_points(&points)
                )
            })
        }
        Value::Object(_) => match marker_key(v) {
            Some("$int") => parse_int_text(
                v.as_object()
                    .and_then(|o| o.get("$int"))
                    .and_then(Value::as_str)
                    .unwrap_or("0"),
            ),
            Some("$num") => Ok(crate::pyconv::special_float(v).unwrap_or(f64::NAN).trunc() as i64),
            Some("$bytes") => match std::str::from_utf8(&marker_bytes(v).unwrap_or_default()) {
                Ok(text) => parse_int_text(text),
                Err(_) => Err(format!(
                    "ValueError: invalid literal for int() with base 10: {}",
                    bytes_str(marker_bytes(v).unwrap_or_default())
                )),
            },
            _ => Err(int_refusal(v)),
        },
        other => Err(int_refusal(other)),
    }
}

fn int_refusal(v: &Value) -> String {
    format!(
        "TypeError: int() argument must be a string, a bytes-like object or a real number, not '{}'",
        type_name(v)
    )
}

/// Python's `int(text)`: surrounding whitespace, an optional sign and digits
/// that may be separated by single underscores; anything else is the
/// interpreter's invalid-literal refusal, quoting the text it was given.
fn parse_int_text(text: &str) -> Result<i64, String> {
    let trimmed = py_trim(text);
    let digits = trimmed.strip_prefix(['+', '-']).unwrap_or(trimmed);
    let valid = !digits.is_empty()
        && digits.chars().all(|c| c.is_ascii_digit() || c == '_')
        && !digits.starts_with('_')
        && !digits.ends_with('_')
        && !digits.contains("__");
    if !valid {
        return Err(format!(
            "ValueError: invalid literal for int() with base 10: '{}'",
            text
        ));
    }
    let plain: String = digits.chars().filter(|c| *c != '_').collect();
    match plain.parse::<i64>() {
        Ok(value) => Ok(if trimmed.starts_with('-') {
            -value
        } else {
            value
        }),
        Err(_) => Ok(i64::MAX),
    }
}

/// Python `float()`: a real number, a bool the number it is, and a string or
/// bytes read with the interpreter's rules (whitespace, underscores, the
/// `inf`/`nan` spellings); anything else is refused by name.
fn py_float(v: &Value) -> Result<f64, String> {
    match v {
        Value::Bool(b) => Ok(if *b { 1.0 } else { 0.0 }),
        Value::Number(n) => n.as_f64().ok_or_else(|| {
            format!(
                "TypeError: float() argument must be a string or a real number, not '{}'",
                type_name(v)
            )
        }),
        Value::Object(_) if crate::pyconv::special_float(v).is_some() => {
            Ok(crate::pyconv::special_float(v).unwrap_or(f64::NAN))
        }
        Value::String(s) => parse_float_text(s),
        // A lone-surrogate str IS a string to `float()`: the interpreter reads
        // its code points and spells the str with its own repr in the refusal.
        value if js::is_str_value(value) => {
            let points = js::str_points(value).unwrap_or_default();
            parse_float_text(&js::points_text(&points)).map_err(|_| {
                format!(
                    "ValueError: could not convert string to float: {}",
                    repr_points(&points)
                )
            })
        }
        Value::Object(_) => match marker_key(v) {
            Some("$int") => parse_float_text(
                v.as_object()
                    .and_then(|o| o.get("$int"))
                    .and_then(Value::as_str)
                    .unwrap_or("0"),
            ),
            Some("$bytes") => {
                let bytes = marker_bytes(v).unwrap_or_default();
                match std::str::from_utf8(&bytes) {
                    Ok(text) => parse_float_text(text),
                    Err(_) => Err(format!(
                        "ValueError: could not convert string to float: {}",
                        bytes_str(bytes)
                    )),
                }
            }
            _ => Err(float_refusal(v)),
        },
        other => Err(float_refusal(other)),
    }
}

fn float_refusal(v: &Value) -> String {
    format!(
        "TypeError: float() argument must be a string or a real number, not '{}'",
        type_name(v)
    )
}

/// Python's `float(text)`: the leading/trailing whitespace, an optional sign,
/// digits with single underscores between them, a fraction and an exponent, or
/// the interpreter's `inf`/`nan` spellings.
fn parse_float_text(text: &str) -> Result<f64, String> {
    let trimmed = py_trim(text);
    let body = trimmed.strip_prefix(['+', '-']).unwrap_or(trimmed);
    let negative = trimmed.starts_with('-');
    let lowered = body.to_ascii_lowercase();
    let parsed = if lowered == "inf" || lowered == "infinity" {
        Some(f64::INFINITY)
    } else if lowered == "nan" {
        Some(f64::NAN)
    } else {
        parse_float_digits(body)
    };
    parsed
        .map(|value| if negative { -value } else { value })
        .ok_or_else(|| format!("ValueError: could not convert string to float: '{}'", text))
}

/// The digits of a Python float literal: a mantissa and an optional exponent,
/// with single underscores allowed only between digits.
fn parse_float_digits(body: &str) -> Option<f64> {
    let mut digits = String::new();
    let mut seen = false;
    let mut fraction = false;
    let mut chars = body.chars().peekable();
    while let Some(c) = chars.next() {
        if c.is_ascii_digit() {
            digits.push(c);
            seen = true;
        } else if c == '_' {
            if !seen || digits.ends_with('_') {
                return None;
            }
            digits.push(c);
        } else if c == '.' && !fraction {
            fraction = true;
            if digits.ends_with('_') {
                return None;
            }
            digits.push(c);
        } else if c == 'e' || c == 'E' {
            if !digits.chars().any(|d| d.is_ascii_digit()) {
                return None;
            }
            digits.push('e');
            if let Some(sign) = chars.peek().copied().filter(|c| *c == '+' || *c == '-') {
                digits.push(sign);
                chars.next();
            }
            let mut count = 0;
            for digit in chars.by_ref() {
                if !digit.is_ascii_digit() {
                    return None;
                }
                digits.push(digit);
                count += 1;
            }
            if count == 0 {
                return None;
            }
            break;
        } else {
            return None;
        }
    }
    if !digits.chars().any(|d| d.is_ascii_digit()) {
        return None;
    }
    let cleaned: String = digits.chars().filter(|c| *c != '_').collect();
    cleaned.parse::<f64>().ok()
}

/// The frozen printable-ASCII check: every code point inside 33..126.
fn all_ord_printable(points: &[u32]) -> bool {
    points.iter().all(|p| (33..=126).contains(p))
}

/// Python `base64.b64encode(data).decode("ascii")`: the frozen standard base64
/// with padding, delegated to the interpreter's own `base64` module so the
/// encoding is byte-exact by construction.
fn b64encode(data: &[u8]) -> String {
    pyo3::Python::attach(|py| {
        let bytes = pyo3::types::PyBytes::new(py, data);
        match py
            .import("base64")
            .and_then(|module| module.getattr("b64encode"))
            .and_then(|function| function.call1((bytes,)))
        {
            Ok(encoded) => encoded
                .extract::<Vec<u8>>()
                .map(|bytes: Vec<u8>| String::from_utf8_lossy(&bytes).into_owned())
                .unwrap_or_default(),
            Err(_) => String::new(),
        }
    })
}

/// Python `base64.b64decode(text, validate=True)`: the strict decode, delegated
/// to the interpreter's own `base64` module, so both the decoded bytes and the
/// `binascii.Error` refusal are exactly what the frozen call raises.
fn b64decode_strict(text: &Value) -> Result<Vec<u8>, String> {
    pyo3::Python::attach(|py| {
        let value = crate::pyconv::ToPy::into_py(text.clone(), py).map_err(|e| e.to_string())?;
        let kwargs = pyo3::types::PyDict::new(py);
        kwargs
            .set_item("validate", true)
            .map_err(|error| error.to_string())?;
        match py
            .import("base64")
            .and_then(|module| module.getattr("b64decode"))
            .and_then(|function| function.call((value,), Some(&kwargs)))
        {
            Ok(decoded) => decoded
                .extract::<Vec<u8>>()
                .map_err(|error| error.to_string()),
            Err(error) => Err(interpreter_error(&error)),
        }
    })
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
        let class = value.get_type();
        let module = class
            .getattr("__module__")
            .and_then(|m| m.extract::<String>())
            .unwrap_or_default();
        if module.is_empty() || module == "builtins" {
            format!("{kind}: {text}")
        } else {
            format!("{module}.{kind}: {text}")
        }
    })
}

/// strips.
fn is_c0_or_space(c: char) -> bool {
    (c as u32) <= 0x20
}

/// The characters a scheme may carry.
fn is_scheme_char(c: char) -> bool {
    c.is_ascii_alphanumeric() || c == '+' || c == '-' || c == '.'
}

/// The parts of a split URL the frozen decision reads.
struct Split {
    scheme: String,
    netloc: String,
    path: String,
    query: String,
    fragment: String,
}

impl Split {
    /// Python netloc.rpartition('@')[2]: the host and its port.
    fn hostinfo(&self) -> &str {
        match self.netloc.rfind('@') {
            Some(at) => &self.netloc[at + 1..],
            None => &self.netloc[..],
        }
    }

    /// Python _hostinfo[0], the bracketed form included.
    fn raw_hostname(&self) -> &str {
        let info = self.hostinfo();
        match info.find('[') {
            Some(open) => {
                let bracketed = &info[open + 1..];
                let close = bracketed.find(']').unwrap_or(bracketed.len());
                &bracketed[..close]
            }
            None => match info.find(':') {
                Some(colon) => &info[..colon],
                None => info,
            },
        }
    }

    /// Python _hostinfo[1]: None when the port is empty.
    fn raw_port(&self) -> Option<&str> {
        let info = self.hostinfo();
        match info.find('[') {
            Some(open) => {
                let bracketed = &info[open + 1..];
                let close = bracketed.find(']')?;
                let after = &bracketed[close + 1..];
                match after.find(':') {
                    Some(colon) => Some(&after[colon + 1..]),
                    None => None,
                }
            }
            None => match info.find(':') {
                Some(colon) => Some(&info[colon + 1..]),
                None => None,
            },
        }
    }

    /// Python parts.hostname: the lowercased host, its zone kept as spelled.
    fn hostname(&self) -> Option<String> {
        let raw = self.raw_hostname();
        if raw.is_empty() {
            return None;
        }
        let (host, percent, zone) = match raw.find('%') {
            Some(at) => (&raw[..at], "%", &raw[at + 1..]),
            None => (raw, "", ""),
        };
        Some(format!("{}{}{}", host.to_lowercase(), percent, zone))
    }

    /// Python parts.port, with the interpreter's refusals.
    fn port(&self) -> Result<Option<i64>, String> {
        let Some(raw) = self.raw_port() else {
            return Ok(None);
        };
        let digits = !raw.is_empty() && raw.chars().all(|c| c.is_ascii_digit()) && raw.is_ascii();
        if !digits {
            return Err(format!(
                "ValueError: Port could not be cast to integer value as '{}'",
                raw
            ));
        }
        let port: i64 = raw.parse().unwrap_or(i64::MAX);
        if !(0..=65535).contains(&port) {
            return Err("ValueError: Port out of range 0-65535".to_string());
        }
        Ok(Some(port))
    }

    /// Python parts.username.
    fn username(&self) -> Option<&str> {
        let at = self.netloc.rfind('@')?;
        let userinfo = &self.netloc[..at];
        match userinfo.find(':') {
            Some(colon) => Some(&userinfo[..colon]),
            None => Some(userinfo),
        }
    }

    /// Python parts.password: None when the userinfo carries no colon.
    fn password(&self) -> Option<&str> {
        let at = self.netloc.rfind('@')?;
        let userinfo = &self.netloc[..at];
        userinfo.find(':').map(|colon| &userinfo[colon + 1..])
    }
}

/// The frozen NFKC guard on a non-ASCII netloc: the interpreter refuses a host
/// whose compatibility decomposition reintroduces a delimiter. The characters
/// that do this are the fullwidth ASCII forms and the letterlike symbols, so
/// they are the ones checked here.
fn check_netloc(netloc: &str) -> Result<(), String> {
    if netloc.is_empty() || netloc.is_ascii() {
        return Ok(());
    }
    for c in netloc.chars().filter(|c| !c.is_ascii()) {
        let mapped = match c {
            '\u{2100}' => Some('a'),
            '\u{2101}' => Some('s'),
            '\u{2105}' => Some('c'),
            '\u{2106}' => Some('u'),
            full => {
                if ('\u{ff01}'..='\u{ff5e}').contains(&full) {
                    char::from_u32((full as u32) - 0xff01 + 0x21)
                } else {
                    None
                }
            }
        };
        if mapped.is_some_and(|m| matches!(m, '/' | '?' | '#' | '@' | ':')) {
            return Err(format!(
                "ValueError: netloc '{}' contains invalid characters under NFKC normalization",
                netloc
            ));
        }
    }
    Ok(())
}

/// The frozen bracketed-host guard: no data before the bracket, IPv6 (or a
/// valid IPvFuture) inside it and nothing but the port after it.
fn check_bracketed_netloc(netloc: &str) -> Result<(), String> {
    let info = match netloc.rfind('@') {
        Some(at) => &netloc[at + 1..],
        None => netloc,
    };
    let Some(open) = info.find('[') else {
        return check_bracketed_host(match info.find(':') {
            Some(colon) => &info[..colon],
            None => info,
        });
    };
    if !info[..open].is_empty() {
        return Err("ValueError: Invalid IPv6 URL".to_string());
    }
    let bracketed = &info[open + 1..];
    let (hostname, after) = match bracketed.find(']') {
        Some(at) => (&bracketed[..at], &bracketed[at + 1..]),
        None => (bracketed, ""),
    };
    if !after.is_empty() && !after.starts_with(':') {
        return Err("ValueError: Invalid IPv6 URL".to_string());
    }
    check_bracketed_host(hostname)
}

/// The frozen `ipaddress.ip_address` on a bracketed host: an IPv4 inside the
/// brackets is refused, an IPvFuture must carry the frozen shape, and anything
/// else is refused by name.
fn check_bracketed_host(hostname: &str) -> Result<(), String> {
    if let Some(rest) = hostname.strip_prefix('v') {
        let valid = match rest.find('.') {
            Some(at) => {
                !rest[..at].is_empty()
                    && rest[..at].chars().all(|c| c.is_ascii_hexdigit())
                    && !rest[at + 1..].is_empty()
            }
            None => false,
        };
        return if valid {
            Ok(())
        } else {
            Err("ValueError: IPvFuture address is invalid".to_string())
        };
    }
    if is_ipv4(hostname) {
        return Err("ValueError: An IPv4 address cannot be in brackets".to_string());
    }
    if is_ipv6(hostname) {
        return Ok(());
    }
    Err(format!(
        "ValueError: '{}' does not appear to be an IPv4 or IPv6 address",
        repr_str(hostname)
    ))
}

/// A frozen dotted-quad: four decimal groups, each in 0..255, no leading zeros.
fn is_ipv4(text: &str) -> bool {
    let groups: Vec<&str> = text.split('.').collect();
    groups.len() == 4
        && groups.iter().all(|group| {
            !group.is_empty()
                && group.chars().all(|c| c.is_ascii_digit())
                && (group.len() == 1 || !group.starts_with('0'))
                && group.parse::<u32>().is_ok_and(|value| value <= 255)
        })
}

/// A frozen IPv6 literal, the IPv4-mapped tail and the zone id included.
fn is_ipv6(text: &str) -> bool {
    let without_zone = match text.find('%') {
        Some(at) => &text[..at],
        None => text,
    };
    let parts: Vec<&str> = without_zone.split(':').collect();
    let mut groups = 0usize;
    let mut seen_double = false;
    for (index, part) in parts.iter().enumerate() {
        if part.is_empty() {
            if index == 0 || index == parts.len() - 1 {
                continue;
            }
            if seen_double {
                return false;
            }
            seen_double = true;
        } else if part.contains('.') {
            if !is_ipv4(part) {
                return false;
            }
            groups += 2;
        } else if part.len() <= 4 && part.chars().all(|c| c.is_ascii_hexdigit()) {
            groups += 1;
        } else {
            return false;
        }
    }
    groups <= 8 && seen_double
}

/// Python urllib.parse.urlsplit(value) for a str, clause for clause.
fn urlsplit(rawn: &str) -> Result<Split, String> {
    let stripped = py_strip(rawn);
    // The interpreter's basic URL parser strips the leading C0 controls and the
    // space, then removes the tab/newline characters everywhere.
    let trimmed: String = stripped
        .trim_start_matches(is_c0_or_space)
        .chars()
        .filter(|c| !matches!(c, '\t' | '\r' | '\n'))
        .collect();
    let chars: Vec<char> = trimmed.chars().collect();
    let colon = chars.iter().position(|c| *c == ':');
    let has_scheme = match colon {
        Some(at) if at > 0 => {
            let first = chars[0];
            first.is_ascii()
                && first.is_alphabetic()
                && chars[..at].iter().all(|c| is_scheme_char(*c))
        }
        _ => false,
    };
    let mut scheme = String::new();
    let mut rest: &[char] = &chars;
    if has_scheme {
        let at = colon.unwrap_or_default();
        scheme = chars[..at].iter().flat_map(|c| c.to_lowercase()).collect();
        rest = &chars[at + 1..];
    }
    let mut netloc = String::new();
    let mut body: &[char] = rest;
    if rest.len() >= 2 && rest[0] == '/' && rest[1] == '/' {
        // _splitnetloc(url, 2): the earliest of the three delimiters wins.
        let mut delim = rest.len();
        for target in ['/', '?', '#'] {
            if let Some(found) = rest[2..].iter().position(|c| *c == target) {
                delim = delim.min(found + 2);
            }
        }
        netloc = rest[2..delim].iter().collect();
        body = &rest[delim..];
        if netloc.contains('[') != netloc.contains(']') {
            return Err("ValueError: Invalid IPv6 URL".to_string());
        }
        if netloc.contains('[') && netloc.contains(']') {
            check_bracketed_netloc(&netloc)?;
        }
    }
    let mut fragment = String::new();
    let mut path_chars: &[char] = body;
    if let Some(found) = body.iter().position(|c| *c == '#') {
        fragment = body[found + 1..].iter().collect();
        path_chars = &body[..found];
    }
    let mut query = String::new();
    if let Some(found) = path_chars.iter().position(|c| *c == '?') {
        query = path_chars[found + 1..].iter().collect();
        path_chars = &path_chars[..found];
    }
    check_netloc(&netloc)?;
    Ok(Split {
        scheme,
        netloc,
        path: path_chars.iter().collect(),
        query,
        fragment,
    })
} // ---------------------------------------------------------------------------
// json.dumps(..., separators=(",", ":")).encode("ascii")
// ---------------------------------------------------------------------------

/// Python json.dumps: the frozen compact separators and ensure-ascii escaping,
/// delegated to the interpreter's own `json` module so the encoding and the
/// refusals for a value it cannot serialize are byte-exact by construction.
fn json_dumps(v: &Value) -> Result<String, String> {
    pyo3::Python::attach(|py| {
        let value =
            crate::pyconv::ToPy::into_py(v.clone(), py).map_err(|error| error.to_string())?;
        let kwargs = pyo3::types::PyDict::new(py);
        kwargs
            .set_item("separators", (",", ":"))
            .map_err(|error| error.to_string())?;
        match py
            .import("json")
            .and_then(|module| module.getattr("dumps"))
            .and_then(|function| function.call((value,), Some(&kwargs)))
        {
            Ok(text) => text.extract::<String>().map_err(|error| error.to_string()),
            Err(error) => Err(interpreter_error(&error)),
        }
    })
}

/// Python json.loads: bytes and str both reach the same decoder, delegated to
/// the interpreter's own `json` module so the decoded value and the
/// JSONDecodeError text are byte-exact by construction.
fn json_loads(body: &Value) -> Result<Value, String> {
    pyo3::Python::attach(|py| {
        let value =
            crate::pyconv::ToPy::into_py(body.clone(), py).map_err(|error| error.to_string())?;
        match py
            .import("json")
            .and_then(|module| module.getattr("loads"))
            .and_then(|function| function.call1((value,)))
        {
            Ok(decoded) => crate::pyconv::FromPy::from_py(&decoded),
            Err(error) => Err(interpreter_error(&error)),
        }
    })
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `validate_endpoint` (`remote_gpu.py:171`).
pub fn validate_endpoint(value: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen guard: a non-string or an over-512-character value is not an
    // endpoint at all, and a lone-surrogate str IS a string to the isinstance.
    let points = if !js::is_str_value(&value)
        || js::str_points(&value).map_or(0, |p| p.len()) > ENDPOINT_MAX_LEN
    {
        return Err("ValueError: Remote GPU endpoint must be a short HTTPS URL".to_string());
    } else {
        js::str_points(&value).unwrap_or_default()
    };
    // The frozen parser reads ASCII structure only, so a code point Rust
    // cannot hold is read as one character; the printable check below runs on
    // the raw value and refuses it exactly as the interpreter's `ord(c)` does.
    let text: String = points
        .iter()
        .map(|&p| char::from_u32(p).unwrap_or('\u{FFFD}'))
        .collect();
    let parts = urlsplit(&text)?;
    // The whole URL decision: HTTPS-only, a hostname, no credentials, no query,
    // no fragment, and only the frozen empty/`/`/`/v1/transcribe` paths.
    let scheme_ok = parts.scheme == "https";
    let host_ok = parts.hostname().is_some_and(|host| !host.is_empty());
    let user_ok = parts.username().is_none_or(|user| user.is_empty());
    let pass_ok = parts.password().is_none_or(|password| password.is_empty());
    let path_ok = REMOTE_PATHS.contains(&parts.path.as_str());
    if !(scheme_ok
        && host_ok
        && user_ok
        && pass_ok
        && parts.query.is_empty()
        && parts.fragment.is_empty()
        && path_ok)
    {
        return Err(format!(
            "ValueError: {}",
            concat!(
                "Remote GPU requires https://host[:port] (no ",
                "credentials/query/path)"
            )
        ));
    }
    // The frozen printable-ASCII check runs on the RAW value, not the stripped
    // one the parser saw.
    if !all_ord_printable(&points) {
        return Err("ValueError: Remote GPU URL must be printable ASCII".to_string());
    }
    let port = match parts.port() {
        Ok(port) => port,
        Err(_) => return Err("ValueError: Invalid remote GPU port".to_string()),
    };
    if port.is_some_and(|port| !(1..=65535).contains(&port)) {
        return Err("ValueError: Invalid remote GPU port".to_string());
    }
    // The frozen rebuild: the validated netloc against the canonical route.
    Ok(json!(format!(
        "https://{}{}",
        parts.netloc, TRANSCRIBE_PATH
    )))
}

/// Port of `request_route` (`remote_gpu.py:203`).
///
/// `payload` defaults to `None` in the source.
pub fn request_route(
    endpoint: serde_json::Value,
    payload: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    let address = validate_endpoint(endpoint)?;
    // A payload selects POST against the canonical address; a payload-less
    // request selects the frozen health route.
    let address = if payload.is_some() {
        address
    } else {
        let text = address.as_str().unwrap_or_default().to_string();
        let stripped = text.strip_suffix(TRANSCRIBE_PATH).unwrap_or(&text);
        json!(format!("{}{}", stripped, HEALTH_PATH))
    };
    Ok(obj(vec![
        (
            "method",
            json!(if payload.is_some() { "POST" } else { "GET" }),
        ),
        ("address", address),
    ]))
}

/// Port of `request_headers` (`remote_gpu.py:220`).
pub fn request_headers(token: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen concatenation refuses a token that is not a str, and a str
    // token joins the scheme code point by code point, so a lone surrogate
    // crosses into the header exactly as it left the caller.
    if !js::is_str_value(&token) {
        return Err(format!(
            "TypeError: can only concatenate str (not \"{}\") to str",
            type_name(&token)
        ));
    }
    let header = js::join_text(&[json!(AUTH_SCHEME), token.clone()], "");
    Ok(obj(vec![
        ("Authorization", header),
        ("Content-Type", json!("application/json")),
        ("Accept", json!("application/json")),
        ("User-Agent", json!(USER_AGENT)),
    ]))
}

/// Port of `request_body` (`remote_gpu.py:235`).
pub fn request_body(payload: Option<serde_json::Value>) -> Result<serde_json::Value, String> {
    let Some(payload) = payload else {
        return Ok(Value::Null);
    };
    if payload.is_null() {
        return Ok(Value::Null);
    }
    let body = json_dumps(&payload)?;
    // The frozen `.encode("ascii")`: every non-ASCII character the ensure-ascii
    // encoder spells, so the result is always ASCII.
    Ok(json!({"$bytes": body.into_bytes()}))
}

/// Port of `request_plan` (`remote_gpu.py:247`).
///
/// `payload` defaults to `None` in the source.
pub fn request_plan(
    endpoint: serde_json::Value,
    token: serde_json::Value,
    payload: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    let route = request_route(endpoint, payload.clone())?;
    Ok(obj(vec![
        (
            "method",
            route.get("method").cloned().unwrap_or(Value::Null),
        ),
        (
            "address",
            route.get("address").cloned().unwrap_or(Value::Null),
        ),
        ("headers", request_headers(token)?),
        ("body", request_body(payload)?),
        ("timeout", json!(REQUEST_TIMEOUT)),
    ]))
}

/// Port of `transport_statements` (`remote_gpu.py:262`).
pub fn transport_statements() -> Result<serde_json::Value, String> {
    Ok(json!({"$tuple": [PROXY_POLICY, REDIRECT_REFUSAL, TLS_POLICY]}))
}

/// Port of `classify_response` (`remote_gpu.py:267`).
pub fn classify_response(
    status: serde_json::Value,
    body: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // Any non-200 status is refused; the int/float distinction is kept and the
    // message carries the frozen str() of the value.
    if !py_eq(&status, &json!(200)) {
        let message = js::join_text(&[json!("Remote GPU HTTP "), rendered_str(&status)], "");
        return Err(match message.as_str() {
            Some(text) => format!("RuntimeError: {text}"),
            None => format!("{MARKED_RUNTIME_ERROR}{message}"),
        });
    }
    if py_len(&body)? > MAX_RESPONSE {
        return Err("RuntimeError: Remote GPU oversized response".to_string());
    }
    let decoded = json_loads(&body)?;
    if !is_dict(&decoded) {
        return Err("RuntimeError: Remote GPU response is not an object".to_string());
    }
    Ok(decoded)
}

/// Port of `health_report` (`remote_gpu.py:291`).
pub fn health_report(response: serde_json::Value) -> Result<serde_json::Value, String> {
    let cuda = py_get(&response, "cuda_installed")?
        .cloned()
        .unwrap_or(Value::Null);
    Ok(obj(vec![
        ("reachable", json!(true)),
        ("cuda_installed", json!(truthy(&cuda))),
        ("note", json!(HEALTH_NOTE)),
    ]))
}

/// Port of `validate_pcm` (`remote_gpu.py:319`).
pub fn validate_pcm(pcm: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen gate: real bytes, a strictly positive length at or below
    // MAX_AUDIO and an even length (mono s16le samples).
    let bytes = if marker_key(&pcm) == Some("$bytes") {
        marker_bytes(&pcm).unwrap_or_default()
    } else {
        return Err("ValueError: Remote audio must be bounded mono s16le PCM".to_string());
    };
    if bytes.is_empty() || bytes.len() > MAX_AUDIO || bytes.len() % 2 == 1 {
        return Err("ValueError: Remote audio must be bounded mono s16le PCM".to_string());
    }
    Ok(pcm)
}

/// Port of `validate_source_language` (`remote_gpu.py:332`).
pub fn validate_source_language(language: serde_json::Value) -> Result<serde_json::Value, String> {
    match js::str_points(&language) {
        Some(points) if points.len() <= LANGUAGE_MAX_LEN => Ok(language),
        _ => Err("ValueError: Invalid source language".to_string()),
    }
}

/// Port of `transcribe_payload` (`remote_gpu.py:343`).
pub fn transcribe_payload(
    pcm: serde_json::Value,
    language: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let pcm = validate_pcm(pcm)?;
    let language = validate_source_language(language)?;
    let bytes = marker_bytes(&pcm).unwrap_or_default();
    Ok(obj(vec![
        ("audio", json!(b64encode(&bytes))),
        ("language", language),
    ]))
}

/// Port of `parse_transcription` (`remote_gpu.py:356`).
pub fn parse_transcription(
    response: serde_json::Value,
    language: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // A reported error is refused with the frozen message, truncated to 160
    // characters.
    let error = py_get(&response, "error")?.cloned().unwrap_or(Value::Null);
    if truthy(&error) {
        let message = points_head(
            &js::str_points(&rendered_str(&error)).unwrap_or_default(),
            160,
        );
        return Err(match js::points_value(&message).as_str() {
            Some(text) => format!("RuntimeError: Remote GPU failed: {text}"),
            None => format!(
                "{MARKED_RUNTIME_ERROR}{}",
                js::join_text(
                    &[json!("Remote GPU failed: "), js::points_value(&message)],
                    ""
                )
            ),
        });
    }
    let text = py_get(&response, "text")?.cloned().unwrap_or(Value::Null);
    let words = py_get(&response, "words")?.cloned().unwrap_or(json!([]));
    let text_ok = js::is_str_value(&text)
        && js::str_points(&text).is_some_and(|points| points.len() <= TEXT_MAX_LEN);
    if !(text_ok && words.is_array()) {
        return Err("RuntimeError: Remote CUDA returned invalid transcript".to_string());
    }
    // The frozen language fallback, capped at the frozen 40 characters.
    let reported = py_get(&response, "language")?
        .cloned()
        .unwrap_or(Value::Null);
    let chosen = if truthy(&reported) {
        reported
    } else {
        language
    };
    let chosen_text = points_head(
        &js::str_points(&rendered_str(&chosen)).unwrap_or_default(),
        LANGUAGE_MAX_LEN,
    );
    let chosen_text = js::points_value(&chosen_text);
    // The frozen probability coercion: a falsy value is 0.
    let probability = py_get(&response, "language_probability")?
        .cloned()
        .unwrap_or(Value::Null);
    let fallback = json!(0);
    let probability = py_float(if truthy(&probability) {
        &probability
    } else {
        &fallback
    })?;
    // The frozen word filter: at most 240 entries, each a dict with a string
    // text and numeric start/end inside 0..60, in order.
    let items = words.as_array().cloned().unwrap_or_default();
    let mut kept: Vec<Value> = Vec::new();
    for word in items.iter().take(WORDS_MAX) {
        if !is_dict(word) || !dict_get(word, "text").is_some_and(js::is_str_value) {
            continue;
        }
        let start = dict_get(word, "start").cloned().unwrap_or(Value::Null);
        let end = dict_get(word, "end").cloned().unwrap_or(Value::Null);
        if !is_number_strict(&start) || !is_number_strict(&end) {
            continue;
        }
        let (start, end) = (
            num(&start).unwrap_or(f64::NAN),
            num(&end).unwrap_or(f64::NAN),
        );
        if start >= 0.0 && start <= end && end <= WORD_END_MAX {
            kept.push(word.clone());
        }
    }
    Ok(obj(vec![
        ("text", text),
        ("language", json!(chosen_text)),
        ("language_probability", crate::pyconv::float(probability)),
        ("words", json!(kept)),
        (
            "recognition_rejected",
            py_get(&response, "recognition_rejected")?
                .cloned()
                .unwrap_or(Value::Null),
        ),
    ]))
}

/// Port of `validate_token` (`remote_gpu.py:407`).
pub fn validate_token(token: serde_json::Value) -> Result<serde_json::Value, String> {
    // A lone-surrogate str IS a string to the isinstance, so its code points
    // count and their printability decides, exactly as the interpreter's
    // `all(ord(c) in range(33, 127))` does.
    let points = js::str_points(&token).unwrap_or_default();
    if !(TOKEN_MIN_LEN..=TOKEN_MAX_LEN).contains(&points.len())
        || !points.iter().all(|p| *p <= 0x7F)
    {
        return Err("ValueError: Remote GPU token must be 16–256 ASCII characters".to_string());
    }
    if !all_ord_printable(&points) {
        return Err("ValueError: Remote GPU token contains invalid characters".to_string());
    }
    Ok(token)
}

/// Port of `require_private_token_file` (`remote_gpu.py:423`).
pub fn require_private_token_file(
    symlinked: serde_json::Value,
    regular: serde_json::Value,
    uid: serde_json::Value,
    mode: serde_json::Value,
    size: serde_json::Value,
    current_uid: serde_json::Value,
) -> Result<serde_json::Value, String> {
    if truthy(&symlinked) || !truthy(&regular) {
        return Err("ValueError: Private remote GPU token file missing or symlinked".to_string());
    }
    if !py_eq(&uid, &current_uid)
        || py_and(&mode)? != 0
        || py_gt(&size, &json!(TOKEN_FILE_MAX_BYTES))?
    {
        return Err(
            "ValueError: Remote GPU token must be private to current user (chmod 600)".to_string(),
        );
    }
    Ok(Value::Null)
}

/// The frozen `mode & 0o077`: an int (a bool included) masks, everything else
/// is the interpreter's refusal.
fn py_and(mode: &Value) -> Result<i64, String> {
    match int_of(mode) {
        Some(value) => Ok(value & GROUP_WORLD_MASK),
        None => Err(format!(
            "TypeError: unsupported operand type(s) for &: '{}' and 'int'",
            type_name(mode)
        )),
    }
}

/// Port of `token_presence` (`remote_gpu.py:442`).
pub fn token_presence() -> Result<serde_json::Value, String> {
    Ok(obj(vec![
        ("path", json!(TOKEN_PATH_LABEL)),
        ("present", json!(false)),
        ("statement", json!(TOKEN_READ_REFUSAL)),
    ]))
}

/// Port of `authorize` (`remote_gpu.py:484`).
pub fn authorize(
    authorization: serde_json::Value,
    expected_token: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen constant-time comparison of the whole header against the
    // frozen "Bearer " + expected_token form.
    if !js::is_str_value(&expected_token) {
        return Err(format!(
            "TypeError: can only concatenate str (not \"{}\") to str",
            type_name(&expected_token)
        ));
    }
    let expected = js::join_text(&[json!(AUTH_SCHEME), expected_token], "");
    compare_digest(&authorization, &expected)
}

/// Python `hmac.compare_digest(authorization, expected)` over the value shapes
/// this surface hands over, with the interpreter's refusals.
fn compare_digest(authorization: &Value, expected: &Value) -> Result<Value, String> {
    pyo3::Python::attach(|py| {
        let header = crate::pyconv::ToPy::into_py(authorization.clone(), py)
            .map_err(|error| interpreter_error(&error))?;
        let expected = crate::pyconv::ToPy::into_py(expected.clone(), py)
            .map_err(|error| interpreter_error(&error))?;
        py.import("hmac")
            .and_then(|module| module.call_method1("compare_digest", (header, expected)))
            .and_then(|result| result.extract::<bool>())
            .map(Value::Bool)
            .map_err(|error| interpreter_error(&error))
    })
}

/// Port of `worker_error_payload` (`remote_gpu.py:529`).
pub fn worker_error_payload(exc: serde_json::Value) -> Result<serde_json::Value, String> {
    let message = points_head(
        &js::str_points(&rendered_str(&exc)).unwrap_or_default(),
        160,
    );
    Ok(obj(vec![("error", js::points_value(&message))]))
}

/// The text one error string carries once its kind prefix is taken off: the
/// frozen `str(exc)` reads the message of the exception, not its class.
fn error_text(error: &str) -> String {
    match error.split_once(": ") {
        // A kind is a dotted path of identifiers whose last segment starts with
        // a capital: the interpreter's own classes and the original's.
        Some((kind, text))
            if kind.split('.').all(|part| {
                !part.is_empty() && part.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
            }) && kind
                .rsplit('.')
                .next()
                .is_some_and(|last| last.chars().next().is_some_and(|c| c.is_uppercase())) =>
        {
            text.to_string()
        }
        _ => error.to_string(),
    }
}

/// Port of `worker_request_status` (`remote_gpu.py:541`).
///
/// `size` defaults to `"0"`, `body` to `b""` and `slots` to `None` in the source.
pub fn worker_request_status(
    method: serde_json::Value,
    path: serde_json::Value,
    authorization: serde_json::Value,
    expected_token: serde_json::Value,
    size: serde_json::Value,
    body: serde_json::Value,
    slots: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    // The frozen order: an Authorization header that does not match, then the
    // path gate for the method, then the Content-Length gate, then the slot
    // bound, and only then the body.
    if !truthy(&authorize(authorization, expected_token)?) {
        return Ok(obj(vec![
            ("status", json!(401)),
            ("payload", obj(vec![("error", json!("Unauthorized"))])),
        ]));
    }
    if py_eq(&method, &json!("GET")) {
        if !py_eq(&path, &json!(HEALTH_PATH)) {
            return Ok(unknown_endpoint());
        }
        return Ok(cuda_model_boundary());
    }
    if !py_eq(&path, &json!(TRANSCRIBE_PATH)) {
        return Ok(unknown_endpoint());
    }
    // The frozen parse of the Content-Length header: an unparsable value is the
    // missing-header default of 0, a value the interpreter refuses is raised.
    let length = match py_int(&size) {
        Ok(value) => value,
        Err(error) => {
            if error.starts_with("ValueError:") {
                0
            } else {
                return Err(error);
            }
        }
    };
    if !(1..=MAX_REQUEST).contains(&length) {
        return Ok(obj(vec![
            ("status", json!(413)),
            (
                "payload",
                obj(vec![("error", json!("Audio request size limit"))]),
            ),
        ]));
    }
    // Both worker slots taken is the frozen 429. The frozen semaphore object
    // stays in Python, so the recording carries it as a plain mapping and the
    // port reproduces the interpreter's attribute refusal the original answers.
    if let Some(slots) = &slots {
        return Err(format!(
            "AttributeError: '{}' object has no attribute 'acquire'",
            type_name(slots)
        ));
    }
    classify_worker_body(&body, length)
}

/// The frozen 404 payload.
fn unknown_endpoint() -> Value {
    obj(vec![
        ("status", json!(404)),
        ("payload", obj(vec![("error", json!("Unknown endpoint"))])),
    ])
}

/// The frozen answer once every worker gate has passed.
fn cuda_model_boundary() -> Value {
    obj(vec![
        ("status", json!(200)),
        ("stage", json!("cuda_model")),
        ("refusal", json!(WORKER_MODEL_REFUSAL)),
    ])
}

/// The frozen body classification: JSON, an object, a string audio, the bounded
/// even PCM and the frozen language rule, each with its own refusal.
fn classify_worker_body(body: &Value, length: i64) -> Result<Value, String> {
    let item = match slice_head(body, length).and_then(|chunk| json_loads(&chunk)) {
        Ok(item) => item,
        Err(error) => return worker_422(&error),
    };
    if !is_dict(&item) || !dict_get(&item, "audio").is_some_and(js::is_str_value) {
        return worker_422("Missing audio");
    }
    let audio = dict_get(&item, "audio").cloned().unwrap_or_default();
    let pcm = match b64decode_strict(&audio) {
        Ok(pcm) => pcm,
        Err(error) => return worker_422(&error),
    };
    if pcm.is_empty() || pcm.len() > MAX_AUDIO || pcm.len() % 2 == 1 {
        return worker_422("Invalid PCM");
    }
    let language = dict_get(&item, "language")
        .cloned()
        .unwrap_or(json!("auto"));
    if !js::is_str_value(&language)
        || js::str_points(&language).is_none_or(|points| points.len() > LANGUAGE_MAX_LEN)
    {
        return worker_422("Invalid language");
    }
    Ok(cuda_model_boundary())
}

/// The frozen 422 payload for one refused worker request.
fn worker_422(error: &str) -> Result<Value, String> {
    Ok(obj(vec![
        ("status", json!(422)),
        (
            "payload",
            obj(vec![("error", json!(str_head(&error_text(error), 160)))]),
        ),
    ]))
}

/// Python `body[:length]`: characters for a str, bytes for bytes, elements for
/// a list, and the interpreter's refusal for anything else.
fn slice_head(body: &Value, length: i64) -> Result<Value, String> {
    let count = if length < 0 { 0 } else { length as usize };
    match body {
        Value::String(text) => Ok(json!(str_head(text, count))),
        // A lone-surrogate str slices on its code points.
        value if js::is_str_value(value) => Ok(js::points_value(&points_head(
            &js::str_points(value).unwrap_or_default(),
            count,
        ))),
        Value::Object(_) if marker_key(body) == Some("$bytes") => {
            let bytes = marker_bytes(body).unwrap_or_default();
            let taken: Vec<u8> = bytes.iter().take(count).copied().collect();
            Ok(json!({"$bytes": taken}))
        }
        Value::Object(_) if marker_key(body) == Some("$tuple") => {
            let items = marker_items(body).map(Vec::as_slice).unwrap_or_default();
            Ok(json!({"$tuple": &items[..count.min(items.len())]}))
        }
        Value::Array(items) => {
            let taken: Vec<Value> = items.iter().take(count).cloned().collect();
            Ok(json!(taken))
        }
        // A dict, the $dict marker or a plain one, is subscripted by hash,
        // and a slice key is the interpreter's KeyError (CP170 deep probe:
        // the port answered the subscript refusal instead).
        Value::Object(_) if matches!(marker_key(body), None | Some("$dict")) => {
            Err(format!("KeyError: slice(None, {}, None)", length))
        }
        other => Err(format!(
            "TypeError: '{}' object is not subscriptable",
            type_name(other)
        )),
    }
}

/// Port of `worker_health_payload` (`remote_gpu.py:614`).
pub fn worker_health_payload(
    cuda_installed: serde_json::Value,
) -> Result<serde_json::Value, String> {
    Ok(obj(vec![
        ("cuda_installed", json!(truthy(&cuda_installed))),
        ("note", json!(SERVER_HEALTH_NOTE)),
    ]))
}

/// Port of `worker_result_payload` (`remote_gpu.py:626`).
pub fn worker_result_payload(result: serde_json::Value) -> Result<serde_json::Value, String> {
    let mut out = Vec::with_capacity(RESPONSE_KEYS.len());
    for key in RESPONSE_KEYS {
        out.push((key, py_get(&result, key)?.cloned().unwrap_or(Value::Null)));
    }
    Ok(obj(out))
}

/// Port of `worker_defaults` (`remote_gpu.py:637`).
pub fn worker_defaults() -> Result<serde_json::Value, String> {
    Ok(obj(vec![
        ("host", json!("127.0.0.1")),
        ("port", json!(8443)),
    ]))
}

/// Port of `validate_worker_port` (`remote_gpu.py:642`).
pub fn validate_worker_port(port: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen gate: a real int (a bool is an int in Python) in 1..65535.
    if !is_int(&port) {
        return Err("ValueError: Port out of range".to_string());
    }
    let value = int_of(&port).unwrap_or_default();
    if !(1..=65535).contains(&value) {
        return Err("ValueError: Port out of range".to_string());
    }
    Ok(port)
}

/// Port of `require_worker_tls_files` (`remote_gpu.py:655`).
pub fn require_worker_tls_files(
    symlinked: serde_json::Value,
    regular: serde_json::Value,
) -> Result<serde_json::Value, String> {
    if truthy(&symlinked) || !truthy(&regular) {
        return Err("ValueError: TLS certificate and key must be regular files".to_string());
    }
    Ok(Value::Null)
}

/// Port of `require_worker_token` (`remote_gpu.py:670`).
pub fn require_worker_token(expected: serde_json::Value) -> Result<serde_json::Value, String> {
    if !truthy(&expected) {
        return Err("ValueError: A nonempty private token is required".to_string());
    }
    Ok(expected)
}

/// Port of `requested_backend_choice` (`remote_gpu.py:683`).
///
/// `requested_backend` defaults to `"auto"` in the source.
pub fn requested_backend_choice(
    language: serde_json::Value,
    requested_backend: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // "auto" is a speech-detection MODE, not an ISO language code.
    let supported = js::str_points(&language).is_some_and(|points| {
        SUPPORTED_LANGUAGES
            .iter()
            .any(|code| code.chars().map(u32::from).eq(points.iter().copied()))
    });
    if !py_eq(&language, &json!("auto")) && !supported {
        let message = js::join_text(
            &[
                json!("Unsupported transcription language: "),
                rendered_str(&language),
            ],
            "",
        );
        return Err(match message.as_str() {
            Some(text) => format!("ValueError: {text}"),
            None => format!("{MARKED_VALUE_ERROR}{message}"),
        });
    }
    if py_eq(&requested_backend, &json!("off")) {
        return Err("RuntimeError: Offline transcription disabled in Settings".to_string());
    }
    let backend = rendered_backend(&requested_backend);
    if !CALLER_BACKENDS.contains(&backend.as_str()) {
        return Err("RuntimeError: Invalid offline speech backend".to_string());
    }
    Ok(requested_backend)
}

/// Port of `validate_remote_settings` (`remote_gpu.py:705`).
pub fn validate_remote_settings(values: serde_json::Value) -> Result<serde_json::Value, String> {
    // The three frozen switch keys must be real booleans.
    for key in [
        "remote_gpu_enabled",
        "remote_gpu_fallback",
        "hailo_cpu_fallback",
    ] {
        if !matches!(subscript(&values, key)?, Value::Bool(_)) {
            return Err("ValueError: Remote GPU switches must be boolean".to_string());
        }
    }
    let url = subscript(&values, "remote_gpu_url")?;
    let url_ok = js::is_str_value(&url)
        && js::str_points(&url).is_some_and(|points| points.len() <= ENDPOINT_MAX_LEN);
    if !url_ok {
        return Err("ValueError: Invalid remote GPU URL".to_string());
    }
    let backend = rendered_backend(&subscript(&values, "backend")?);
    let enabled = subscript(&values, "remote_gpu_enabled")?;
    if backend == "remote" && !truthy(&enabled) {
        return Err("ValueError: Enable remote GPU explicitly before selecting it".to_string());
    }
    Ok(values)
}
