//! The Rust port of `tv_web_tv.py`.
//!
//! Every function is a faithful port of the frozen offline decision surface:
//! identical guard order, identical thresholds, identical sentences. The
//! Python semantics that matter here (truthiness, `and`/`or` short-circuit
//! order, `isinstance`, the chained comparison, `str.strip`, `str.lower`,
//! `str()`/`repr()`, `rpartition`, character slicing, `in` membership with
//! the interpreter's refusals and the set difference/union) are reproduced
//! in the helpers below. The frozen `urlparse` call is delegated to the
//! interpreter's own `urllib.parse`, so the URL gate is byte-exact by
//! construction. The unit is a pure decision surface: synthetic input only,
//! no network, no file and no subprocess of any kind.

#![forbid(unsafe_code)]

use pyo3::prelude::*;
use serde_json::{Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from tv_web_tv.py)
// ---------------------------------------------------------------------------

/// The frozen reference commit of the anchor header.
#[allow(dead_code)]
const FROZEN_REF: &str = "7821769eb7aed576dd426ec18ffce3696d93a00d";

/// The frozen anchor file and its blob id, verified by the tests.
#[allow(dead_code)]
const FROZEN_DIALOG_PATH: &str = "source/installed-package/kaffeine_next/native_web_tv_dialog.h";
#[allow(dead_code)]
const FROZEN_DIALOG_BLOB: &str = "d447e0161e7bceb2a87df5b2f34bd0bda50ac964";

/// The frozen window title and dialog intro, verbatim (tr() strings).
#[allow(dead_code)]
const DIALOG_TITLE: &str = "Internet TV · online station directory";
#[allow(dead_code)]
const DIALOG_INTRO: &str = concat!(
    "Search real public internet TV streams without a DVB tuner. ",
    "The free directory is downloaded only on request; streams ",
    "may be offline or geo-restricted."
);

/// The frozen ownership comment (header lines 3-5), verbatim with the C
/// comment markers.
#[allow(dead_code)]
const CATALOG_OWNERSHIP_NOTE: &str = concat!(
    "/*\n * Internet TV channel catalogue. Never opens ",
    "a DVB frontend, never plays\n * a fake station, ",
    "and downloads a playlist only on the user's ",
    "explicit click.\n */"
);

/// The frozen country-code gate (`^[a-z]{2}$` after trim/lower) and its
/// refusal sentence.
#[allow(dead_code)]
const COUNTRY_REFUSAL: &str = "Enter a valid two-letter country code (or WW for worldwide).";

/// The frozen discoverable countries, in the frozen order, and the frozen
/// worldwide selector.
#[allow(dead_code)]
const COUNTRY_CODES: [&str; 7] = ["de", "tr", "gb", "fr", "it", "us", "ww"];
const WORLDWIDE_CODE: &str = "ww";

/// The frozen catalogue base, paths, header, agent and timeout.
const CATALOG_BASE: &str = "https://iptv-org.github.io";
const WORLDWIDE_PATH: &str = "/iptv/index.m3u";
const COUNTRY_PATH_TEMPLATE: &str = "/iptv/countries/{region}.m3u";
#[allow(dead_code)]
const CATALOG_USER_AGENT: &str = "TIHULU-Media-Center/0.2";
#[allow(dead_code)]
const CATALOG_TIMEOUT_MS: i64 = 20000;

/// The frozen download gate: a successful reply of at most 12 MiB.
const MAX_CATALOG_BYTES: i64 = 12 * 1024 * 1024;
#[allow(dead_code)]
const CATALOG_FAILED_TEMPLATE: &str = "Catalog failed: %1";

/// The frozen M3U decisions and their sentences.
const M3U_HEADER: &str = "#EXTM3U";
const EXTINF_PREFIX: &str = "#EXTINF:";
const UNRECOGNIZED_PLAYLIST_REFUSAL: &str = "Unrecognized M3U playlist; nothing imported.";
const LISTED_STREAMS_TEMPLATE: &str = concat!(
    "%1 listed streams. These are directory entries, ",
    "not verified live signals."
);
const MAX_TITLE_CHARS: usize = 130;
const MAX_LISTED_STREAMS: i64 = 4000;

/// The frozen accepted stream schemes, in the frozen comparison order.
const ACCEPTED_SCHEMES: [&str; 2] = ["http", "https"];

/// The frozen favorite markers.
#[allow(dead_code)]
const FAVORITE_STAR: &str = "★";
#[allow(dead_code)]
const EMPTY_STAR: &str = "☆";

/// The frozen play refusal sentence.
#[allow(dead_code)]
const PLAY_REFUSAL: &str = "Choose a channel or paste a valid HTTP(S) URL.";

/// The frozen fetch status and the discover label, verbatim.
#[allow(dead_code)]
const FETCHING_STATUS: &str = "Fetching a public playlist...";
#[allow(dead_code)]
const DISCOVER_LABEL: &str = "Discover TV channels";
#[allow(dead_code)]
const SEARCH_PLACEHOLDER: &str = "Filter discovered channels by name...";

// ---------------------------------------------------------------------------
// Python value semantics
// ---------------------------------------------------------------------------

/// The one-key markers the recorder's encoding uses for the values JSON
/// cannot hold directly; each stands for the Python value it encodes.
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

/// The str a value stands for: a JSON string, or the recorder's `$utf16` /
/// `$codepoints` markers, which the interpreter sees as `str` too.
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

/// Python truthiness of the JSON-decoded value.
fn truthy(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(b) => *b,
        Value::Number(n) => n.as_f64().map(|f| f != 0.0).unwrap_or(false),
        Value::String(s) => !s.is_empty(),
        Value::Array(a) => !a.is_empty(),
        Value::Object(o) => match num(v) {
            // The number markers keep Python's truthiness: NaN and the
            // infinities are truthy, -0.0 is falsy.
            Some(f) => f != 0.0,
            None => match marker_key(v) {
                Some("$bytes") => !marker_bytes(v).unwrap_or_default().is_empty(),
                Some("$undefined") => false,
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

/// The number as f64, Python-comparable: a bool is an int in Python, and
/// the recorder's number markers are the numbers they stand for.
fn num(v: &Value) -> Option<f64> {
    match v {
        Value::Bool(b) => Some(if *b { 1.0 } else { 0.0 }),
        Value::Number(n) => n.as_f64(),
        Value::Object(o) if o.len() == 1 => {
            if let Some(f) = crate::pyconv::special_float(v) {
                return Some(f);
            }
            if let Some(text) = o.get("$float").and_then(Value::as_str) {
                return text.parse::<f64>().ok();
            }
            o.get("$int")
                .and_then(Value::as_str)
                .and_then(|digits| digits.parse::<f64>().ok())
        }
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
        // The number markers stand for numbers, so they are named as such.
        Value::Object(o) => {
            if crate::pyconv::special_float(v).is_some() || o.contains_key("$float") {
                return "float".to_string();
            }
            match o.keys().next().map(String::as_str) {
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

/// Python `str.lower()`: per-character full lowercasing.
fn py_lower(text: &str) -> String {
    text.chars().flat_map(char::to_lowercase).collect()
}

/// The first `count` characters of a Python str.
fn str_head(text: &str, count: usize) -> String {
    text.chars().take(count).collect()
}

/// Python `==` on the value shapes the membership test sees: numbers
/// compare across int, float, bool and the recorder's number markers, bytes
/// as their bytes, and everything else structurally.
fn py_eq(a: &Value, b: &Value) -> bool {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return x == y;
    }
    if let (Some(x), Some(y)) = (marker_bytes(a), marker_bytes(b)) {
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

/// Python `<=` on the value shapes this surface sees, with the
/// interpreter's refusal spelling.
fn py_le(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x <= y);
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x <= y),
        _ => Err(cmp_error("<=", a, b)),
    }
}

/// Python hashability for the membership checks: a list, a dict or a set is
/// unhashable, a tuple only when one of its items is.
fn hashable(v: &Value) -> bool {
    match v {
        Value::Array(_) => false,
        Value::Object(_) => match marker_key(v) {
            None | Some("$dict") | Some("$set") => false,
            Some("$tuple") => marker_items(v)
                .map(|items| items.iter().all(hashable))
                .unwrap_or(true),
            _ => true,
        },
        _ => true,
    }
}

fn iterable_refusal(v: &Value) -> String {
    format!(
        "TypeError: argument of type '{}' is not iterable",
        type_name(v)
    )
}

/// Python `item in container` for the containers this surface sees: set,
/// tuple and list membership, dict key membership, the str/bytes substring
/// checks, and the interpreter's refusals for everything else.
/// Python's `int in bytes`: the value looked for among the byte values, and
/// None for every other shape (a float needle is refused, not searched).
fn bytes_membership_needle(v: &Value) -> Option<i128> {
    match v {
        Value::Bool(b) => Some(i128::from(*b)),
        Value::Number(n) if n.is_i64() || n.is_u64() => n.as_i64().map(i128::from),
        Value::Object(o) if o.len() == 1 => o
            .get("$int")
            .and_then(Value::as_str)
            .and_then(|digits| digits.parse::<i128>().ok()),
        _ => None,
    }
}

fn py_contains(container: &Value, item: &Value) -> Result<bool, String> {
    match container {
        Value::String(text) => match py_string(item) {
            Some(needle) => Ok(text.contains(&needle)),
            None => Err(format!(
                "TypeError: 'in <string>' requires string as left operand, not {}",
                type_name(item)
            )),
        },
        Value::Array(items) => Ok(items.iter().any(|element| py_eq(element, item))),
        Value::Object(_) => match marker_key(container) {
            Some("$set") => {
                if !hashable(item) {
                    return Err(format!("TypeError: unhashable type: '{}'", type_name(item)));
                }
                Ok(marker_items(container)
                    .unwrap_or(&Vec::new())
                    .iter()
                    .any(|element| py_eq(element, item)))
            }
            Some("$tuple") => Ok(marker_items(container)
                .unwrap_or(&Vec::new())
                .iter()
                .any(|element| py_eq(element, item))),
            Some("$bytes") => {
                let bytes = marker_bytes(container).unwrap_or_default();
                match bytes_membership_needle(item) {
                    // An int (a bool is one): Python looks for its value
                    // among the bytes (CP166: True in b"hi" is False, not a
                    // refusal).
                    Some(needle) => Ok(bytes.iter().any(|b| i128::from(*b) == needle)),
                    None => match marker_bytes(item) {
                        Some(needle) => Ok(bytes
                            .windows(needle.len().max(1))
                            .any(|window| window == needle.as_slice())),
                        None => Err(format!(
                            "TypeError: a bytes-like object is required, not '{}'",
                            type_name(item)
                        )),
                    },
                }
            }
            Some(_) => Err(iterable_refusal(container)),
            None => {
                // A plain dict (or the $dict marker): keys.
                if !hashable(item) {
                    return Err(format!("TypeError: unhashable type: '{}'", type_name(item)));
                }
                Ok(dict_items(container)
                    .iter()
                    .any(|(key, _)| py_eq(key, item)))
            }
        },
        _ => Err(iterable_refusal(container)),
    }
}

/// The recorder's error text for an interpreter exception: its own class
/// name and its own message, exactly as the frozen code would raise it.
fn interpreter_error(error: &pyo3::PyErr) -> String {
    Python::attach(|py| {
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

/// Python `urllib.parse.urlparse` on the stripped URL, delegated to the
/// interpreter's own parser so the scheme, netloc and host — and the
/// `ValueError` refusals — are exactly what the frozen call answers.
fn url_parts(url: &str) -> Result<(String, String, Option<String>), String> {
    Python::attach(|py| {
        let value = pyo3::types::PyString::new(py, url);
        match py
            .import("urllib.parse")
            .and_then(|module| module.getattr("urlparse"))
            .and_then(|function| function.call1((value,)))
        {
            Ok(parsed) => {
                let scheme = parsed
                    .getattr("scheme")
                    .and_then(|part| part.extract::<String>())
                    .map_err(|error| error.to_string())?;
                let netloc = parsed
                    .getattr("netloc")
                    .and_then(|part| part.extract::<String>())
                    .map_err(|error| error.to_string())?;
                let hostname = parsed
                    .getattr("hostname")
                    .and_then(|part| part.extract::<Option<String>>())
                    .map_err(|error| error.to_string())?;
                Ok((scheme, netloc, hostname))
            }
            Err(error) => Err(interpreter_error(&error)),
        }
    })
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// The frozen two-letter shape: `^[a-z]{2}$` after trim/lower.
fn country_code_ok(code: &str) -> bool {
    code.chars().count() == 2 && code.chars().all(|c| c.is_ascii_lowercase())
}

/// Port of `region_allowed` (`tv_web_tv.py:151`).
pub fn region_allowed(region: Value) -> Result<Value, String> {
    // The frozen guard: a str only, trimmed and lower-cased first.
    let Some(text) = py_string(&region) else {
        return Ok(json!(false));
    };
    Ok(json!(country_code_ok(&py_lower(&py_strip(&text)))))
}

/// Port of `catalog_path` (`tv_web_tv.py:163`).
pub fn catalog_path(region: Value) -> Result<Value, String> {
    let code = match py_string(&region) {
        Some(text) => py_lower(&py_strip(&text)),
        None => String::new(),
    };
    // An invalid code is refused instead of being guessed into a path.
    if !country_code_ok(&code) {
        return Ok(Value::Null);
    }
    if code == WORLDWIDE_CODE {
        return Ok(json!(WORLDWIDE_PATH));
    }
    Ok(json!(COUNTRY_PATH_TEMPLATE.replace("{region}", &code)))
}

/// Port of `catalog_url` (`tv_web_tv.py:178`).
pub fn catalog_url(region: Value) -> Result<Value, String> {
    let path = catalog_path(region)?;
    if path.is_null() {
        return Ok(Value::Null);
    }
    // A catalogue is never requested from this module, the URL is only decided.
    Ok(json!(format!(
        "{}{}",
        CATALOG_BASE,
        path.as_str().unwrap_or_default()
    )))
}

/// Port of `download_acceptable` (`tv_web_tv.py:190`).
pub fn download_acceptable(network_error: Value, size: Value) -> Result<Value, String> {
    // The frozen gate: no network error, then `0 <= size <= MAX_CATALOG_BYTES`.
    if truthy(&network_error) {
        return Ok(json!(false));
    }
    if !py_le(&json!(0), &size)? {
        return Ok(json!(false));
    }
    Ok(json!(py_le(&size, &json!(MAX_CATALOG_BYTES))?))
}

/// Port of `_stream_acceptable` (`tv_web_tv.py:202`): the frozen per-URL
/// gate, parsed by the interpreter's own urllib.parse. Valid, a non-empty
/// host, and `http` or `https` only.
fn stream_acceptable(url: &str) -> Result<bool, String> {
    if py_strip(url).is_empty() {
        return Ok(false);
    }
    let (scheme, netloc, hostname) = url_parts(&py_strip(url))?;
    // `not parsed.scheme or parsed.scheme not in ACCEPTED_SCHEMES`
    if scheme.is_empty() || !ACCEPTED_SCHEMES.contains(&scheme.as_str()) {
        return Ok(false);
    }
    Ok(!netloc.is_empty() && hostname.is_some_and(|host| !host.is_empty()))
}

/// Port of `_extinf_name` (`tv_web_tv.py:216`): the text after the LAST
/// comma, trimmed and capped at 130 characters.
fn extinf_name(attributes: &str) -> String {
    let after = match attributes.rfind(',') {
        Some(at) => &attributes[at + 1..],
        None => attributes,
    };
    str_head(&py_strip(after), MAX_TITLE_CHARS)
}

/// The text the frozen parse reads: a str is itself, bytes/bytearray decode
/// as UTF-8 with replacement, and every other shape is refused.
fn playlist_text(data: &Value) -> Option<String> {
    match data {
        Value::String(text) => Some(text.clone()),
        Value::Object(_) if marker_key(data) == Some("$bytes") => {
            Some(String::from_utf8_lossy(&marker_bytes(data)?).into_owned())
        }
        Value::Object(_) => py_string(data),
        _ => None,
    }
}

fn refused() -> Result<Value, String> {
    Ok(json!({"$tuple": [[], UNRECOGNIZED_PLAYLIST_REFUSAL]}))
}

/// Port of `parse_playlist` (`tv_web_tv.py:226`): the frozen M3U parsing
/// decisions, guard order verbatim.
pub fn parse_playlist(data: Value) -> Result<Value, String> {
    let Some(text) = playlist_text(&data) else {
        return refused();
    };
    // The header gate first.
    if !text.starts_with(M3U_HEADER) {
        return refused();
    }
    let mut entries: Vec<Value> = Vec::new();
    let mut pending_name = String::new();
    let mut count: i64 = 0;
    for raw in text.split('\n') {
        let line = py_strip(raw);
        if let Some(rest) = line.strip_prefix(EXTINF_PREFIX) {
            pending_name = extinf_name(rest);
            continue;
        }
        if line.starts_with('#') || line.is_empty() {
            continue;
        }
        if stream_acceptable(&line)? {
            // The pending name, or the host as the frozen fallback.
            let (_, _, hostname) = url_parts(&line)?;
            let name = if pending_name.is_empty() {
                hostname.map(Value::String).unwrap_or(Value::Null)
            } else {
                Value::String(pending_name.clone())
            };
            entries.push(json!({"$tuple": [line, name]}));
            count += 1;
        }
        pending_name = String::new();
        // The 4000-entry cap stops the parse on a huge catalogue.
        if count >= MAX_LISTED_STREAMS {
            break;
        }
    }
    Ok(json!({"$tuple": [entries, Value::Null]}))
}

/// Port of `catalog_status` (`tv_web_tv.py:267`).
pub fn catalog_status(count: Value) -> Result<Value, String> {
    // A listed stream count is presented as directory entries and never as
    // verified live signals.
    Ok(json!(
        LISTED_STREAMS_TEMPLATE.replace("%1", &py_str(&count))
    ))
}

/// Port of `play_url_decision` (`tv_web_tv.py:276`).
pub fn play_url_decision(address: Value) -> Result<Value, String> {
    // A valid HTTP(S) URL with a host is played; anything else is refused.
    match py_string(&address) {
        Some(text) => Ok(json!(stream_acceptable(&text)?)),
        None => Ok(json!(false)),
    }
}

/// Port of `filter_hidden` (`tv_web_tv.py:288`).
pub fn filter_hidden(name: Value, term: Value) -> Result<Value, String> {
    // An empty trimmed term shows everything.
    let needle = match py_string(&term) {
        Some(text) => py_strip(&text),
        None => String::new(),
    };
    if needle.is_empty() {
        return Ok(json!(false));
    }
    // Otherwise the name must contain the term case-insensitively.
    let Some(text) = py_string(&name) else {
        return Ok(json!(true));
    };
    let haystack = py_lower(&text);
    Ok(json!(!haystack.contains(&py_lower(&needle))))
}

/// Port of `toggle_favorite` (`tv_web_tv.py:302`): an empty URL is skipped,
/// a present URL is removed and an absent one inserted.
pub fn toggle_favorite(favorites: Value, url: Value) -> Result<Value, String> {
    if !truthy(&url) {
        return Ok(favorites);
    }
    let is_set = marker_key(&favorites) == Some("$set");
    // `url in favorites`, with the interpreter's refusals spelled.
    let found = py_contains(&favorites, &url)?;
    // The set literal `{url}` is built before the operator runs, so a url
    // Python cannot hash is refused here whatever the favorites are (CP166:
    // a tuple favorites reached the `|` message instead).
    if !hashable(&url) {
        return Err(format!("TypeError: unhashable type: '{}'", type_name(&url)));
    }
    if !found {
        if !is_set {
            return Err(format!(
                "TypeError: unsupported operand type(s) for |: '{}' and 'set'",
                type_name(&favorites)
            ));
        }
        let mut items = marker_items(&favorites).cloned().unwrap_or_default();
        items.push(url);
        return Ok(json!({"$set": items}));
    }
    if !is_set {
        return Err(format!(
            "TypeError: unsupported operand type(s) for -: '{}' and 'set'",
            type_name(&favorites)
        ));
    }
    let items = marker_items(&favorites).cloned().unwrap_or_default();
    Ok(json!({
        "$set": items
            .into_iter()
            .filter(|element| !py_eq(element, &url))
            .collect::<Vec<_>>()
    }))
}
