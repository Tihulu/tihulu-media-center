//! The Rust port of `remote_mobile.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical sentences. The
//! Python semantics that matter here (Python truthiness, `and` short-circuit
//! order, `is not None`, `type(x) is bool/int/str`, the comparison chains,
//! `str()`, `int()`, iteration, `dict()`/`list()`, negative slicing,
//! `str.upper()` and the interpreter's error spellings) are reproduced in
//! the helpers below.

#![forbid(unsafe_code)]

use pyo3::prelude::*;
use serde_json::{Map, Value, json};

use crate::js;

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from remote_mobile.py)
// ---------------------------------------------------------------------------

/// The frozen freshness windows: a packet inside 8 seconds is live, a
/// service idle for 12 seconds expires.
const LIVE_WINDOW_S: i64 = 8;
const EXPIRE_WINDOW_S: i64 = 12;

/// The frozen history bounds: 24 entries and 90 seconds.
const HISTORY_LIMIT: usize = 24;
const HISTORY_WINDOW_MS: i64 = 90000;

/// The frozen caption caps.
const ORIGINAL_MAX_CHARS: usize = 1200;
const TRANSLATION_MAX_ITEMS: usize = 6;
const TRANSLATION_KEY_MAX_CHARS: usize = 8;
const TRANSLATION_VALUE_MAX_CHARS: usize = 1200;
const SOURCE_MAX_CHARS: usize = 50;
const SOURCE_LANGUAGE_MAX_CHARS: usize = 12;
const UNDETERMINED_LANGUAGE: &str = "und";

/// The frozen snapshot answers, quoted verbatim.
const CAPTION_SIDECAR_BACKEND: &str = "kaffeine_captions_sidecar";
const WEB_VIDEO_ANSWER: &str = "local_hls_from_Kaffeine_only";
const SUPPORTED_LANGUAGES: [&str; 3] = ["de", "en", "tr"];
const DEFAULT_PAGE: i64 = 150;
const DEFAULT_MODE: &str = "off";
const DEFAULT_SOURCE: &str = "auto";
const DVB_SOURCE_REASON: &str = "No DVB MPEG-TS packets from tuned host channel";
const STREAM_DISCLAIMER: &str = concat!(
    "Phone HLS and desktop libVLC use independent ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "buffers. Host buffer settings are inherited as caption ",
    "timing metadata, not a claim of synchronized ",
    "audiovisual PTS."
);

/// The frozen notify sentence.
const CHANNEL_SWITCH_NOTE: &str = concat!(
    "Live channel changed; restart mobile video ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "deliberately."
);

/// The frozen video-enable refusals.
const SHARING_NOT_ENABLED_REFUSAL: &str = "Enable trusted Wi-Fi sharing before video";
const NO_TS_SERVICE_REFUSAL: &str = concat!(
    "Watch a TV channel first; no current MPEG-TS ",
    "service detected"
);

/// The frozen remote-command gates and their sentences.
const INVALID_COMMAND_REFUSAL: &str = "Invalid remote media control";
const TARGET_REFUSAL: &str = "Target must be phone, host or both";
const PLAYBACK_TARGETS: [&str; 3] = ["phone", "host", "both"];
const VIDEO_BOOLEAN_REFUSAL: &str = "Video enabled must be boolean";
const DESKTOP_CONTROL_NOT_ATTACHED_REFUSAL: &str =
    concat!("Desktop caption control is not ", "attached");
const INVALID_DESKTOP_MODE_REFUSAL: &str = "Invalid desktop caption mode";
const DESKTOP_MODES: [&str; 5] = ["off", "teletext", "page", "asr", "auto"];
const OFFSET_REFUSAL: &str = "Desktop caption offset must be \u{00b1}10000 ms";
const OFFSET_MIN: i64 = -10000;
const OFFSET_MAX: i64 = 10000;
const BUFFER_REFUSAL: &str = "Desktop TV buffer must be 0\u{2013}20000 ms";
const BUFFER_MIN: i64 = 0;
const BUFFER_MAX: i64 = 20000;
const RUNNING_BOOLEAN_REFUSAL: &str = "Desktop subtitle running must be boolean";

/// The frozen allowlisted desktop-caption actions and the native player
/// passthrough actions, quoted verbatim.
const DESKTOP_CAPTION_ACTIONS: [&str; 4] = [
    "set_desktop_caption_mode",
    "set_desktop_caption_offset",
    "set_desktop_tv_buffer",
    "desktop_subtitles_running",
];
const NATIVE_PLAYER_ACTIONS: [&str; 7] = [
    "play",
    "pause",
    "stop",
    "next",
    "previous",
    "volume",
    "tv_channel",
];

/// The frozen unknown-action refusal, verbatim.
const UNKNOWN_ACTION_REFUSAL: &str = concat!(
    "This control needs the desktop's native DVB ",
    "bridge; not available from the caption sidecar. ",
    "No action taken."
);

/// The frozen GUI-queue answer, quoted verbatim.
const GUI_QUEUE_NOTE: &str = "Queued for native Qt GUI; wait for status confirmation";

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

/// The recorder's one-key markers, each of which stands for the Python value
/// it encodes (a float, an int too large for JSON, bytes, a tuple, a set, a
/// dict with non-string keys, a path, an instance, a self-reference, a string
/// with lone surrogates or an absent argument) rather than for a mapping of
/// that name.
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

/// Python `isinstance(x, dict)`: a plain mapping, or the recorder's `$dict`
/// marker (a mapping whose keys are not all strings).
fn is_dict(v: &Value) -> bool {
    match v {
        Value::Object(_) => marker_key(v).is_none_or(|m| m == "$dict"),
        _ => false,
    }
}

/// Python `dict.get(key)`: the entry, or the interpreter's AttributeError
/// for a value that is not a mapping.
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

/// Python truthiness of the JSON-decoded value.
fn truthy(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(b) => *b,
        Value::Number(n) => n.as_f64().map(|f| f != 0.0).unwrap_or(false),
        Value::String(s) => !s.is_empty(),
        Value::Array(a) => !a.is_empty(),
        Value::Object(o) => match crate::pyconv::special_float(v) {
            // The special floats keep Python's truthiness: NaN is truthy,
            // the infinities are truthy and -0.0 is falsy.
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
fn int_of(v: &Value) -> Option<i64> {
    match v {
        Value::Bool(b) => Some(i64::from(*b)),
        Value::Number(n) if !n.is_f64() => n.as_i64().or_else(|| n.as_u64().map(|u| u as i64)),
        Value::Object(o) if o.len() == 1 => o.get("$int")?.as_str()?.parse::<i64>().ok(),
        _ => None,
    }
}

/// Python `type(x) is int` for the value gates.
fn is_int(v: &Value) -> bool {
    match v {
        Value::Bool(_) => true,
        Value::Number(n) => !n.is_f64(),
        Value::Object(o) => o.len() == 1 && o.get("$int").is_some(),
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
    py_str(v)
}

/// Python `str()` for the value shapes this surface sees, delegated to the
/// interpreter so the spelling is byte-exact by construction. A str (a
/// lone-surrogate marker included) is itself, so `rendered_str` returns the
/// marker unchanged and this spells only the shapes that have no Rust
/// spelling of their own.
fn py_str(v: &Value) -> Value {
    pyo3::Python::attach(|py| {
        let text = crate::pyconv::to_py(py, v)
            .map_err(|e| e.to_string())?
            .into_bound(py)
            .str()
            .map_err(|e| e.to_string())?;
        crate::pyconv::from_py(&text)
    })
    .unwrap_or_else(|error| json!({"$repr": error}))
}

/// Python `repr()` of a str's code points: the ASCII escape for a lone
/// surrogate (which a Rust char cannot hold) and the interpreter's escapes
/// for the rest.
fn repr_points(points: &[u32]) -> String {
    let escaped = |p: &u32| match char::from_u32(*p) {
        None => format!("\\u{p:04x}"),
        Some('\\') => "\\\\".to_string(),
        Some('\n') => "\\n".to_string(),
        Some('\r') => "\\r".to_string(),
        Some('\t') => "\\t".to_string(),
        Some('\'') => "\\'".to_string(),
        Some(c) if (c as u32) < 0x20 || (0x7F..0xA0).contains(&(c as u32)) => {
            format!("\\x{:02x}", c as u32)
        }
        Some(c) => c.to_string(),
    };
    format!("'{}'", points.iter().map(escaped).collect::<String>())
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

/// Python `==` on plain JSON values: numbers compare across int and float,
/// lists and dicts structurally, and every other pair is unequal.
/// Two strs compared by code point, so a lone surrogate orders as Python
/// orders it; `None` for any other pair.
fn str_cmp(a: &Value, b: &Value) -> Option<std::cmp::Ordering> {
    (js::is_str_value(a) && js::is_str_value(b)).then(|| js::str_points(a).cmp(&js::str_points(b)))
}

fn py_eq(a: &Value, b: &Value) -> bool {
    // Numbers compare across int, float and the special floats: NaN equals
    // nothing, not even itself, and -0.0 equals 0. Two exact ints compare
    // exactly, so an integer JSON cannot hold still compares aright.
    if let (Some(x), Some(y)) = (int_of(a), int_of(b)) {
        return x == y;
    }
    // Two strs compare code point by code point, so a lone surrogate on
    // either side answers exactly as the interpreter's `==` does.
    if let Some(order) = str_cmp(a, b) {
        return order.is_eq();
    }
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return x == y;
    }
    a == b
}

fn py_cmp_error(op: &str, left: &Value, right: &Value) -> String {
    format!(
        "TypeError: '{}' not supported between instances of '{}' and '{}'",
        op,
        type_name(left),
        type_name(right)
    )
}

/// Python `<` on plain JSON values, with the interpreter's rules.
fn py_lt(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (int_of(a), int_of(b)) {
        return Ok(x < y);
    }
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x < y);
    }
    if let Some(order) = str_cmp(a, b) {
        return Ok(order.is_lt());
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x < y),
        _ => Err(py_cmp_error("<", a, b)),
    }
}

/// Python `>=` on plain JSON values, with the interpreter's rules.
fn py_ge(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (int_of(a), int_of(b)) {
        return Ok(x >= y);
    }
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x >= y);
    }
    if let Some(order) = str_cmp(a, b) {
        return Ok(order.is_ge());
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x >= y),
        _ => Err(py_cmp_error(">=", a, b)),
    }
}

/// Python `>` on plain JSON values, with the interpreter's rules.
fn py_gt(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (int_of(a), int_of(b)) {
        return Ok(x > y);
    }
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x > y);
    }
    if let Some(order) = str_cmp(a, b) {
        return Ok(order.is_gt());
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x > y),
        _ => Err(py_cmp_error(">", a, b)),
    }
}

/// Python's `str.strip()` emptiness over the code points of a str: a lone
/// surrogate is not whitespace, so it stays.
fn blank_points(points: &[u32]) -> bool {
    !points
        .iter()
        .any(|&p| char::from_u32(p).is_none_or(|c| !c.is_whitespace()))
}

/// Python iteration over a plain JSON value: a dict yields its keys, a string
/// its characters, a list its items, a tuple or a set its elements, bytes its
/// byte values, and anything else raises the interpreter's iteration error.
fn py_iter(v: &Value) -> Result<Vec<Value>, String> {
    match v {
        Value::Array(rows) => Ok(rows.clone()),
        // A str iterates its code points, a lone surrogate included.
        value if js::is_str_value(value) => Ok(js::str_points(value)
            .unwrap_or_default()
            .iter()
            .map(|p| js::points_value(&[*p]))
            .collect()),
        Value::Object(o) => match marker_key(v) {
            Some("$tuple") | Some("$set") => Ok(marker_items(v).cloned().unwrap_or_default()),
            Some("$bytes") => Ok(marker_bytes(v)
                .unwrap_or_default()
                .into_iter()
                .map(|b| json!(b))
                .collect()),
            Some("$dict") | None => Ok(o.keys().map(|k| json!(k.clone())).collect()),
            Some(_) => Err(format!(
                "TypeError: '{}' object is not iterable",
                type_name(v)
            )),
        },
        other => Err(format!(
            "TypeError: '{}' object is not iterable",
            type_name(other)
        )),
    }
}

/// Python `list(x)`.
fn py_list(v: &Value) -> Result<Value, String> {
    Ok(json!(py_iter(v)?))
}

/// Python `dict(x or {})`: a falsy value is the empty mapping.
fn py_dict_or_empty(v: &Value) -> Result<Value, String> {
    if truthy(v) { py_dict(v) } else { Ok(json!({})) }
}

/// Python `list(x or [])`: a falsy value is the empty list.
fn py_list_or_empty(v: &Value) -> Result<Value, String> {
    if truthy(v) { py_list(v) } else { Ok(json!([])) }
}

/// Python `dict(x)`: a mapping is copied, any other iterable is read as
/// (key, value) pairs, a string's characters are one-length sequences, and
/// every other value raises the interpreter's refusal.
fn py_dict(v: &Value) -> Result<Value, String> {
    match v {
        Value::Object(_) if is_dict(v) => Ok(v.clone()),
        // Every character of a non-empty string is a one-element sequence,
        // which the interpreter refuses by name.
        value if js::is_str_value(value) => {
            if js::str_points(value).unwrap_or_default().is_empty() {
                Ok(json!({}))
            } else {
                Err(
                    "ValueError: dictionary update sequence element #0 has length 1; 2 is required"
                        .to_string(),
                )
            }
        }
        Value::Array(_) => dict_from_pairs(py_iter(v)?),
        Value::Object(_) => match marker_key(v) {
            Some("$tuple") | Some("$set") | Some("$bytes") => dict_from_pairs(py_iter(v)?),
            _ => Err(format!(
                "TypeError: '{}' object is not iterable",
                type_name(v)
            )),
        },
        other => Err(format!(
            "TypeError: '{}' object is not iterable",
            type_name(other)
        )),
    }
}

/// The pairs of a `dict(...)` update sequence read into a mapping: the
/// interpreter's per-element refusals, the last equal key winning, and a
/// non-string key kept through the recorder's `$dict` marker.
fn dict_from_pairs(items: Vec<Value>) -> Result<Value, String> {
    let mut pairs: Vec<(Value, Value)> = Vec::new();
    for (index, item) in items.iter().enumerate() {
        let (key, value) = match pair_of(item, index)? {
            Some(pair) => pair,
            // An element that is not a sequence at all is refused by name,
            // exactly as the interpreter's `dict()` refuses it.
            None => {
                return Err(format!(
                    "TypeError: cannot convert dictionary update sequence element #{} to a sequence",
                    index
                ));
            }
        };
        if !hashable(&key) {
            return Err(format!("TypeError: unhashable type: '{}'", type_name(&key)));
        }
        // A key that is already there is overwritten by the later pair.
        pairs.retain(|(k, _)| !py_eq(k, &key));
        pairs.push((key, value));
    }
    if pairs.iter().all(|(k, _)| k.is_string()) {
        let mut map = Map::new();
        for (k, v) in pairs {
            map.insert(k.as_str().unwrap_or_default().to_string(), v);
        }
        Ok(Value::Object(map))
    } else {
        let encoded: Vec<Value> = pairs.into_iter().map(|(k, v)| json!([k, v])).collect();
        Ok(json!({"$dict": encoded}))
    }
}

/// One element of a `dict(...)` update sequence as a (key, value) pair:
/// `Ok(None)` for an element that is not a sequence at all, `Err` with the
/// interpreter's length refusal for a sequence of another length.
fn pair_of(item: &Value, index: usize) -> Result<Option<(Value, Value)>, String> {
    let elements = match item {
        Value::Array(items) => items.clone(),
        // A str's characters are one-element sequences, code point by code
        // point, a lone surrogate included.
        value if js::is_str_value(value) => js::str_points(value)
            .unwrap_or_default()
            .iter()
            .map(|p| js::points_value(&[*p]))
            .collect(),
        Value::Object(_) => match marker_key(item) {
            Some("$tuple") | Some("$set") => marker_items(item).cloned().unwrap_or_default(),
            Some("$bytes") => marker_bytes(item)
                .unwrap_or_default()
                .into_iter()
                .map(|b| json!(b))
                .collect(),
            Some("$dict") | None | Some(_) => {
                // A dict unpacks its KEYS as the pair, and its length drives
                // the frozen ValueError (CP170 deep probe: a plain dict element
                // answered "not a pair" instead of the length refusal).
                match item {
                    Value::Object(o) => o.keys().map(|k| json!(k.clone())).collect(),
                    _ => return Ok(None),
                }
            }
        },
        _ => return Ok(None),
    };
    match elements.len() {
        2 => Ok(Some((elements[0].clone(), elements[1].clone()))),
        length => Err(format!(
            "ValueError: dictionary update sequence element #{} has length {}; 2 is required",
            index, length
        )),
    }
}

/// Python hashability: everything the recorder can hand over is hashable but
/// a list, a set, a mapping and an instance.
fn hashable(v: &Value) -> bool {
    match v {
        Value::Array(_) => false,
        Value::Object(o) => {
            crate::pyconv::special_float(v).is_none()
                && !matches!(
                    marker_key(v),
                    Some("$set") | Some("$object") | Some("$cycle") | Some("$dict")
                )
                && !(o.len() == 1 && o.contains_key("$dict"))
        }
        _ => true,
    }
}

/// Python `int()`: an int is itself, a bool the int it is, a float truncated
/// toward zero, a string or bytes read as the interpreter reads them, and
/// every other value refused by name.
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
            Some("$bytes") => {
                let bytes = marker_bytes(v).unwrap_or_default();
                // Python's int(bytes) shows the bytes repr in the error (b'...'), not the decoded string.
                let bytes_repr = bytes_str(bytes.clone());
                match std::str::from_utf8(&bytes) {
                    Ok(text) => parse_int_text(text).map_err(|_| {
                        format!(
                            "ValueError: invalid literal for int() with base 10: {}",
                            bytes_repr
                        )
                    }),
                    Err(_) => Err(format!(
                        "ValueError: invalid literal for int() with base 10: {}",
                        bytes_repr
                    )),
                }
            }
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
    let trimmed = text.trim();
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

/// Python `callable(x)` for a value the bridge can deliver: the recorder
/// hands a callable argument over as its plain object marker (a mapping of
/// the callee's class name and fields), which is exactly what the original's
/// caller saw there — not callable. Nothing else the bridge carries is
/// callable either, so the desktop gates answer their not-attached refusal.
fn callable(_v: &Value) -> bool {
    false
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `service_change_decision` (`remote_mobile.py:190`).
pub fn service_change_decision(
    previous_pid: serde_json::Value,
    new_pid: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen guard: a NEW program id stops the phone HLS; the same
    // service (or no service id at all) keeps the active stream.
    if !new_pid.is_null() && !py_eq(&previous_pid, &new_pid) {
        return Ok(obj(vec![
            ("stop_stream", json!(true)),
            ("switch_service", json!(true)),
            ("notify", json!(CHANNEL_SWITCH_NOTE)),
        ]));
    }
    Ok(obj(vec![
        ("stop_stream", json!(false)),
        ("switch_service", json!(false)),
        ("notify", Value::Null),
    ]))
}

/// Port of `is_live` (`remote_mobile.py:205`).
pub fn is_live(
    service_id: serde_json::Value,
    seconds_since_packet: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // A service with no measured packet age is not live, exactly like the
    // frozen answer for a never-seen packet.
    if seconds_since_packet.is_null() {
        return Ok(json!(false));
    }
    // The frozen `bool(service_id and seconds < 8)`: a falsy service id
    // short-circuits before the comparison.
    if !truthy(&service_id) {
        return Ok(json!(false));
    }
    Ok(json!(py_lt(&seconds_since_packet, &json!(LIVE_WINDOW_S))?))
}

/// Port of `is_streaming` (`remote_mobile.py:216`).
pub fn is_streaming(
    service_id: serde_json::Value,
    seconds_since_packet: serde_json::Value,
    has_streamer: serde_json::Value,
    has_directory: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // A phone stream exists only when the service is live, a streamer is
    // attached and the streamer has a directory.
    if !is_live(service_id, seconds_since_packet)?
        .as_bool()
        .unwrap_or(false)
    {
        return Ok(json!(false));
    }
    if !truthy(&has_streamer) {
        return Ok(json!(false));
    }
    Ok(json!(truthy(&has_directory)))
}

/// Port of `should_expire` (`remote_mobile.py:228`).
pub fn should_expire(
    service_id: serde_json::Value,
    seconds_since_packet: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen `service_id is not None and seconds >= 12`: a None service
    // id answers False, and only then is the window compared.
    if service_id.is_null() {
        return Ok(json!(false));
    }
    Ok(json!(py_ge(
        &seconds_since_packet,
        &json!(EXPIRE_WINDOW_S)
    )?))
}

/// Port of `mobile_source` (`remote_mobile.py:237`).
pub fn mobile_source(
    source_id: serde_json::Value,
    live: serde_json::Value,
    streaming: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The DVB row carries the live/streaming answers and the no-packets
    // reason when there is no service; the captions row is always available.
    if py_eq(&source_id, &json!("dvb")) {
        let reason = if truthy(&live) { "" } else { DVB_SOURCE_REASON };
        return Ok(obj(vec![
            ("id", json!("dvb")),
            ("label", json!("Current host DVB-T2 channel")),
            ("available", live),
            ("streamable", streaming),
            ("reason", json!(reason)),
        ]));
    }
    Ok(obj(vec![
        ("id", json!("captions")),
        ("label", json!("Captions only (no phone audio/video)")),
        ("available", json!(true)),
        ("streamable", json!(true)),
    ]))
}

/// Port of `snapshot_answer` (`remote_mobile.py:252`).
///
/// `service_id` defaults to `None` in the source.
///
/// `seconds_since_packet` defaults to `None` in the source.
///
/// `streaming` defaults to `False` in the source.
///
/// `options` defaults to `None` in the source.
///
/// `caption` defaults to `None` in the source.
///
/// `caption_timing` defaults to `None` in the source.
///
/// `caption_events` defaults to `None` in the source.
///
/// `mode` defaults to `"phone"` in the source.
///
/// `server_epoch_ms` defaults to `None` in the source.
pub fn snapshot_answer(
    service_id: serde_json::Value,
    seconds_since_packet: serde_json::Value,
    streaming: serde_json::Value,
    options: serde_json::Value,
    caption: serde_json::Value,
    caption_timing: serde_json::Value,
    caption_events: serde_json::Value,
    mode: serde_json::Value,
    server_epoch_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen `options = options or {}`: a falsy options mapping is the
    // empty one, and a truthy value that is not a mapping is refused by the
    // interpreter's `.get` below.
    let options = if truthy(&options) { options } else { json!({}) };
    let live = is_live(service_id.clone(), seconds_since_packet)?
        .as_bool()
        .unwrap_or(false);
    // The snapshot rows are built in the frozen order, so the first value
    // the interpreter refuses is the one that raises.
    let mut out = Map::new();
    out.insert(
        "source".to_string(),
        json!(if live { "live_native_dvb" } else { "offline" }),
    );
    out.insert(
        "channel".to_string(),
        if live {
            js::join_text(
                &[json!("Kaffeine DVB service "), rendered_str(&service_id)],
                "",
            )
        } else {
            Value::Null
        },
    );
    out.insert("caption".to_string(), py_dict_or_empty(&caption)?);
    out.insert(
        "desktop_control_capabilities".to_string(),
        obj(vec![
            ("mode", json!(true)),
            ("offset", json!(true)),
            ("buffer", json!(true)),
            ("start_stop", json!(true)),
            ("backend", json!(CAPTION_SIDECAR_BACKEND)),
        ]),
    );
    let mut settings = Map::new();
    settings.insert(
        "mode".to_string(),
        option_row(&options, "mode", json!(DEFAULT_MODE))?,
    );
    settings.insert(
        "source".to_string(),
        option_row(&options, "source", json!(DEFAULT_SOURCE))?,
    );
    // The frozen `list(options.get("targets", ()))`: the empty tuple default
    // lists as empty, and a present value lists whatever it iterates.
    settings.insert(
        "targets".to_string(),
        match dict_get(&options, "targets") {
            Some(value) => py_list(value)?,
            None => json!([]),
        },
    );
    settings.insert(
        "page".to_string(),
        option_row(&options, "page", json!(DEFAULT_PAGE))?,
    );
    settings.insert(
        "requested_buffer_ms".to_string(),
        option_row(&options, "playback_delay_ms", json!(0))?,
    );
    settings.insert(
        "offset_ms".to_string(),
        option_row(&options, "offset_ms", json!(0))?,
    );
    settings.insert(
        "on_video".to_string(),
        option_row(&options, "on_video", json!(true))?,
    );
    out.insert(
        "desktop_caption_settings".to_string(),
        Value::Object(settings),
    );
    out.insert(
        "caption_timing".to_string(),
        py_dict_or_empty(&caption_timing)?,
    );
    out.insert(
        "caption_events".to_string(),
        py_list_or_empty(&caption_events)?,
    );
    out.insert("server_epoch_ms".to_string(), server_epoch_ms);
    out.insert("mobile_video".to_string(), streaming.clone());
    out.insert("playback_target".to_string(), mode);
    out.insert(
        "mobile_sources".to_string(),
        json!([
            mobile_source(json!("dvb"), json!(live), streaming.clone())?,
            mobile_source(json!("captions"), json!(true), json!(true))?
        ]),
    );
    out.insert("stream_disclaimer".to_string(), json!(STREAM_DISCLAIMER));
    out.insert(
        "subtitle_mode".to_string(),
        option_row(&options, "mode", json!(DEFAULT_MODE))?,
    );
    out.insert(
        "teletext_page".to_string(),
        option_row(&options, "page", json!(DEFAULT_PAGE))?,
    );
    out.insert(
        "supported_languages".to_string(),
        json!(SUPPORTED_LANGUAGES),
    );
    out.insert("web_video".to_string(), json!(WEB_VIDEO_ANSWER));
    out.insert("pi5_hardware_verified".to_string(), json!(false));
    Ok(Value::Object(out))
}

/// One `options.get(key, default)` row of the frozen settings answer.
fn option_row(options: &Value, key: &str, default: Value) -> Result<Value, String> {
    Ok(match py_get(options, key)? {
        Some(value) => value.clone(),
        None => default,
    })
}

/// Python `str(x or default)[:count]`, capped on the code points of the str.
fn caption_cap(value: Option<&Value>, default: &str, count: usize) -> Value {
    let text = match value {
        Some(v) if truthy(v) => rendered_str(v),
        _ => json!(default),
    };
    js::points_value(&js::points_head(
        &js::str_points(&text).unwrap_or_default(),
        count,
    ))
}

/// Python `str(value)[:count]` over the code points of a str, a lone
/// surrogate included, and the interpreter's repr of a key's own `str()`.
fn caption_row(value: &Value) -> Value {
    js::points_value(&js::points_head(
        &js::str_points(value).unwrap_or_default(),
        TRANSLATION_VALUE_MAX_CHARS,
    ))
}

/// Port of `caption_event` (`remote_mobile.py:304`).
pub fn caption_event(
    result: serde_json::Value,
    sequence: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // A non-mapping caption is refused.
    if !is_dict(&result) {
        return Err("ValueError: Caption event must be a decoded mapping".to_string());
    }
    // The original is capped at 1200 characters, and a falsy or missing one
    // is the empty string.
    let original = caption_cap(dict_get(&result, "original"), "", ORIGINAL_MAX_CHARS);
    // The translations keep only non-empty strings, capped at six entries
    // with 8-character keys and 1200-character values. The frozen slice
    // takes the first six entries BEFORE filtering, so a dropped entry
    // still consumes a slot.
    let translations = match dict_get(&result, "translations") {
        Some(value) if truthy(value) => value.clone(),
        _ => json!({}),
    };
    let translations = if is_dict(&translations) {
        translations
    } else {
        json!({})
    };
    let mut kept = Map::new();
    // A `$dict` marker's pairs, or a plain object's entries, in insertion
    // order: the frozen slice takes the first six BEFORE filtering.
    let rows = match translations.as_object() {
        Some(o) if marker_key(&translations) == Some("$dict") => o
            .values()
            .next()
            .and_then(Value::as_array)
            .map(|pairs| {
                pairs
                    .iter()
                    .filter_map(|pair| pair.as_array().and_then(|p| p.first().cloned()))
                    .collect::<Vec<Value>>()
            })
            .unwrap_or_default(),
        Some(o) => o.iter().map(|(k, v)| json!([k, v.clone()])).collect(),
        None => Vec::new(),
    };
    for row in rows.iter().take(TRANSLATION_MAX_ITEMS) {
        let (key, value) = (row[0].clone(), row[1].clone());
        // The frozen isinstance keeps a str only, and its own emptiness
        // decides, code point by code point.
        if !js::is_str_value(&value) {
            continue;
        }
        let points = js::str_points(&value).unwrap_or_default();
        if blank_points(&points) {
            continue;
        }
        let text = value;
        let key = caption_cap(Some(&key), "", TRANSLATION_KEY_MAX_CHARS);
        // A repeated key keeps the LAST pair, as the interpreter's dict
        // comprehension does.
        kept.insert(
            key.as_str().unwrap_or_default().to_string(),
            caption_row(&text),
        );
    }
    // The joined `translated` line uses the frozen `[KEY] value` shape, with
    // the interpreter's full uppercase mapping of the key.
    // The joined `translated` line is a str, so a lone surrogate in either
    // the key or the value survives the join.
    let translated: Vec<Value> = kept
        .iter()
        .map(|(key, value)| {
            let upper: Vec<u32> = js::str_points(&json!(key.clone()))
                .unwrap_or_default()
                .iter()
                .filter_map(|p| char::from_u32(*p))
                .flat_map(|c| c.to_uppercase().map(u32::from).collect::<Vec<_>>())
                .collect();
            js::join_text(
                &[
                    json!("["),
                    js::points_value(&upper),
                    json!("] "),
                    value.clone(),
                ],
                "",
            )
        })
        .collect();
    let translated = js::join_text(&translated, "\n");
    let source = caption_cap(dict_get(&result, "source"), "none", SOURCE_MAX_CHARS);
    let source_language = caption_cap(
        dict_get(&result, "source_language"),
        UNDETERMINED_LANGUAGE,
        SOURCE_LANGUAGE_MAX_CHARS,
    );
    Ok(obj(vec![
        ("original", original),
        ("translated", translated),
        ("translations", Value::Object(kept)),
        ("source", source),
        ("source_language", source_language),
        ("sequence", sequence),
    ]))
}

/// Port of `history_resets` (`remote_mobile.py:338`).
pub fn history_resets(source: serde_json::Value) -> Result<serde_json::Value, String> {
    Ok(json!(
        py_eq(&source, &json!("stopped")) || py_eq(&source, &json!("channel_changed"))
    ))
}

/// Port of `host_buffer_verified` (`remote_mobile.py:343`).
pub fn host_buffer_verified(
    native_state: serde_json::Value,
    requested_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The effective host buffer is published only when the native state
    // answers THIS request and reports `primed`; a stale or unconfirmed
    // state leaves the answer unverified instead of claiming a buffer.
    if is_dict(&native_state)
        && py_eq(
            dict_get(&native_state, "requested_ms").unwrap_or(&Value::Null),
            &requested_ms,
        )
        && dict_get(&native_state, "primed") == Some(&json!(true))
    {
        return Ok(dict_get(&native_state, "effective_ms")
            .cloned()
            .unwrap_or(Value::Null));
    }
    Ok(Value::Null)
}

/// Port of `history_keeps` (`remote_mobile.py:357`).
pub fn history_keeps(
    item: serde_json::Value,
    now_epoch_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen `item["received_epoch_ms"] > int(now) - 90000`: the entry
    // is read first, then the caller's clock reading, then the window.
    let received = subscript(&item, "received_epoch_ms")?;
    let now = py_int(&now_epoch_ms)?;
    Ok(json!(py_gt(
        &received,
        &json!(now.saturating_sub(HISTORY_WINDOW_MS))
    )?))
}

/// Python `item[key]` for a string key: the mapping entry, the interpreter's
/// index refusal for a sequence and its subscript refusal for anything
/// else, and a missing key raised by name.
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

/// Port of `caption_history_bounded` (`remote_mobile.py:362`).
pub fn caption_history_bounded(history: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen `list(history)[-24:]`: the last 24 entries, or all of them.
    let items = py_iter(&history)?;
    let start = items.len().saturating_sub(HISTORY_LIMIT);
    Ok(json!(&items[start..]))
}

/// Port of `remote_command_gate` (`remote_mobile.py:371`).
pub fn remote_command_gate(
    action: serde_json::Value,
    params: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // A non-mapping params or a non-string action is refused before any
    // control is considered.
    if !is_dict(&params) || !js::is_str_value(&action) {
        return Err(format!("ValueError: {}", INVALID_COMMAND_REFUSAL));
    }
    Ok(action)
}

/// Port of `desktop_caption_gate` (`remote_mobile.py:382`).
pub fn desktop_caption_gate(
    action: serde_json::Value,
    params: serde_json::Value,
    gui_attached: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The four desktop actions need an attached GUI command: without one,
    // each of them answers the frozen not-attached refusal.
    if !callable(&gui_attached) {
        return Err(format!(
            "RuntimeError: {}",
            DESKTOP_CONTROL_NOT_ATTACHED_REFUSAL
        ));
    }
    if py_eq(&action, &json!("set_desktop_caption_mode")) {
        let mode = py_get(&params, "mode")?.cloned().unwrap_or(Value::Null);
        if !DESKTOP_MODES.iter().any(|m| py_eq(&mode, &json!(m))) {
            return Err(format!("ValueError: {}", INVALID_DESKTOP_MODE_REFUSAL));
        }
    } else if py_eq(&action, &json!("set_desktop_caption_offset")) {
        let value = py_get(&params, "offset_ms")?
            .cloned()
            .unwrap_or(Value::Null);
        // A real int only: a bool is an int in Python but not by `type()`.
        if !is_int(&value)
            || !int_of(&value).is_some_and(|v| (OFFSET_MIN..=OFFSET_MAX).contains(&v))
        {
            return Err(format!("ValueError: {}", OFFSET_REFUSAL));
        }
    } else if py_eq(&action, &json!("set_desktop_tv_buffer")) {
        let value = py_get(&params, "buffer_ms")?
            .cloned()
            .unwrap_or(Value::Null);
        if !is_int(&value)
            || !int_of(&value).is_some_and(|v| (BUFFER_MIN..=BUFFER_MAX).contains(&v))
        {
            return Err(format!("ValueError: {}", BUFFER_REFUSAL));
        }
    } else {
        let running = py_get(&params, "running")?.cloned().unwrap_or(Value::Null);
        if !matches!(running, Value::Bool(_)) {
            return Err(format!("ValueError: {}", RUNNING_BOOLEAN_REFUSAL));
        }
    }
    Ok(obj(vec![
        ("queued", json!(true)),
        ("action", action),
        ("note", json!(GUI_QUEUE_NOTE)),
    ]))
}

/// Port of `command_class` (`remote_mobile.py:408`).
pub fn command_class(action: serde_json::Value) -> Result<serde_json::Value, String> {
    if PLAYBACK_LOCAL.iter().any(|a| py_eq(&action, &json!(a))) {
        return Ok(json!("local"));
    }
    if DESKTOP_CAPTION_ACTIONS
        .iter()
        .any(|a| py_eq(&action, &json!(a)))
    {
        return Ok(json!("desktop_caption"));
    }
    if NATIVE_PLAYER_ACTIONS
        .iter()
        .any(|a| py_eq(&action, &json!(a)))
    {
        return Ok(json!("native_player"));
    }
    Err(format!("RuntimeError: {}", UNKNOWN_ACTION_REFUSAL))
}

/// The frozen local actions, quoted verbatim.
const PLAYBACK_LOCAL: [&str; 3] = ["sources", "player_target", "video"];

/// Port of `player_target_gate` (`remote_mobile.py:425`).
pub fn player_target_gate(mode: serde_json::Value) -> Result<serde_json::Value, String> {
    if !PLAYBACK_TARGETS.iter().any(|m| py_eq(&mode, &json!(m))) {
        return Err(format!("ValueError: {}", TARGET_REFUSAL));
    }
    Ok(mode)
}

/// Port of `video_enabled_gate` (`remote_mobile.py:432`).
pub fn video_enabled_gate(enabled: serde_json::Value) -> Result<serde_json::Value, String> {
    // A real boolean only: an int, a string and None are refused.
    if !matches!(enabled, Value::Bool(_)) {
        return Err(format!("ValueError: {}", VIDEO_BOOLEAN_REFUSAL));
    }
    Ok(enabled)
}

/// Port of `video_enable_gates` (`remote_mobile.py:439`).
pub fn video_enable_gates(
    sharing_enabled: serde_json::Value,
    service_id: serde_json::Value,
    seconds_since_packet: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // Trusted sharing first, then a live service with the frozen sentence,
    // then the already-streaming idempotence. The freshness comparison runs
    // only when there is a service id, exactly like the frozen `or`.
    if !truthy(&sharing_enabled) {
        return Err(format!("RuntimeError: {}", SHARING_NOT_ENABLED_REFUSAL));
    }
    if !truthy(&service_id) || py_ge(&seconds_since_packet, &json!(LIVE_WINDOW_S))? {
        return Err(format!("RuntimeError: {}", NO_TS_SERVICE_REFUSAL));
    }
    Ok(obj(vec![("start", json!(true)), ("note", Value::Null)]))
}
