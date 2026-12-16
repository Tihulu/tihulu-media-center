//! The Rust port of `record_unified.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical strings. The
//! Python semantics that matter here (Python truthiness, Python `and`/`or`
//! short-circuit order, Python comparisons, `max`, floor division and
//! modulo, `len`, iteration, `str()` and the interpreter's `%` formatting)
//! are reproduced in the helpers below.

#![forbid(unsafe_code)]

use pyo3::prelude::*;
use serde_json::{Map, Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from record_unified.py)
// ---------------------------------------------------------------------------

/// The frozen capture kinds.
const CAPTURE_KIND_FFMPEG: &str = "ffmpeg";
const CAPTURE_KIND_DVB: &str = "dvb";

/// The frozen accepted URL schemes.
const ACCEPTED_SCHEMES: [&str; 2] = ["https", "http"];

/// The frozen capture bounds (record_unified.py lines 118-126).
const MIN_RECORDING_BYTES: i64 = 8192;
const MAX_LIBRARY_PATHS: usize = 500;
const MIB_DIVISOR: i64 = 1048576;
const FINALIZE_TIMEOUT_MS: i64 = 4000;
const FINALIZE_KILL_MS: i64 = 850;
const DESTRUCTOR_QUIT_WAIT_MS: i64 = 2200;
const DESTRUCTOR_TERMINATE_WAIT_MS: i64 = 600;

/// The frozen tooltip sentences, quoted verbatim as the adjacent literal
/// pieces the original spells.
const DVB_TOOLTIP_TEMPLATE: &str = concat!(
    "Native DVB recording elapsed %1:%2 · Kaffeine owns ",
    "saved file."
);
const FFMPEG_TOOLTIP_TEMPLATE: &str = concat!(
    "REC elapsed %1:%2 · saved %3 MiB. Live ",
    "recording has no known completion percentage."
);

/// The frozen report sentences the ported decisions return, quoted verbatim.
const NO_FILE_REFUSAL: &str = concat!(
    "No usable recording file was produced. Check the stream ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "and FFmpeg logs."
);
const AI_FAILURE_NOTE: &str = "Recording preserved. AI subtitles unavailable: %1";
const SRT_READY_NOTE: &str = "Subtitle SRT saved; embedding selectable track in MKV…";
const MKV_EXISTS_REFUSAL: &str = concat!(
    "SRT exists but MKV destination already exists; not ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "overwriting your recording."
);
const MKV_READY_NOTE: &str = "Subtitled MKV ready: %1";
const MKV_FAILURE_NOTE: &str = "Original and SRT preserved; MKV export failed: %1";

/// The frozen ffmpeg write command (quoted, never executed).
const FFMPEG_QUIT_COMMAND: &str = "q\n";

/// The frozen record-button labels and record folder suffix.
const RECORD_BUTTON_LABEL: &str = "● REC";
const STOP_BUTTON_LABEL: &str = "■ STOP REC";
const RECORDINGS_FOLDER_SUFFIX: &str = "/TIHULU Recordings";

/// The frozen translation-target limit.
const MAX_TARGETS: usize = 3;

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
        Value::Number(n) if !n.is_f64() => n.as_i64(),
        Value::Object(o) if o.len() == 1 => o.get("$int")?.as_str()?.parse::<i64>().ok(),
        _ => None,
    }
}

/// Python `type(x) is int` for the comparisons and the slice indices.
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
        Value::Object(o) if o.len() == 1 => match o.keys().next().map(String::as_str) {
            Some("$bytes") => "bytes",
            Some("$tuple") => "tuple",
            Some("$set") => "set",
            Some("$int") => "int",
            Some("$float" | "$num") => "float",
            Some("$path") => "PosixPath",
            Some("$utf16" | "$codepoints") => "str",
            Some("$undefined") => "NoneType",
            Some("$object") => o["$object"].as_str().unwrap_or("object"),
            _ => "dict",
        }
        .to_string(),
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
        // The special floats stringify as the interpreter spells them.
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
fn py_eq(a: &Value, b: &Value) -> bool {
    // Numbers compare across int, float and the special floats: NaN equals
    // nothing, not even itself, and -0.0 equals 0.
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
fn py_max0(v: &Value) -> Result<Value, String> {
    if py_gt(v, &json!(0))? {
        Ok(v.clone())
    } else {
        Ok(json!(0))
    }
}

/// Python `a // b`: the floor division. Integer operands stay integers (the
/// division floors toward negative infinity) and the interpreter's operand
/// TypeError refuses every other pair.
fn py_floordiv(a: &Value, b: &Value) -> Result<Value, String> {
    if let (Some(x), Some(y)) = (int_of(a), int_of(b))
        && y != 0
    {
        return Ok(json!(x.div_euclid(y)));
    }
    match (num(a), num(b)) {
        (Some(x), Some(y)) => Ok(crate::pyconv::float((x / y).floor())),
        _ => Err(format!(
            "TypeError: unsupported operand type(s) for //: '{}' and '{}'",
            type_name(a),
            type_name(b)
        )),
    }
}

/// Python `a % b`: the floored modulo, whose result carries the divisor's
/// sign.
fn py_mod(a: &Value, b: &Value) -> Result<Value, String> {
    if let (Some(x), Some(y)) = (int_of(a), int_of(b))
        && y != 0
    {
        return Ok(json!(x.rem_euclid(y)));
    }
    match (num(a), num(b)) {
        (Some(x), Some(y)) => {
            let rest = x % y;
            Ok(crate::pyconv::float(
                if rest != 0.0 && (rest < 0.0) != (y < 0.0) {
                    rest + y
                } else {
                    rest
                },
            ))
        }
        _ => Err(format!(
            "TypeError: unsupported operand type(s) for %: '{}' and '{}'",
            type_name(a),
            type_name(b)
        )),
    }
}

/// Python `x / n`: the true division, with the interpreter's operand
/// TypeError for a value it cannot carry and the overflow refusal for an int
/// too large to become a float.
fn py_div(value: &Value, by: i64) -> Result<f64, String> {
    match value {
        Value::Bool(b) => Ok(if *b { 1.0 } else { 0.0 } / by as f64),
        Value::Number(n) => match n.as_f64() {
            Some(f) => Ok(f / by as f64),
            None => Err("OverflowError: integer division result too large for a float".to_string()),
        },
        Value::Object(_) => match crate::pyconv::special_float(value) {
            Some(f) => Ok(f / by as f64),
            None => Err(format!(
                "TypeError: unsupported operand type(s) for /: '{}' and 'int'",
                type_name(value)
            )),
        },
        other => Err(format!(
            "TypeError: unsupported operand type(s) for /: '{}' and 'int'",
            type_name(other)
        )),
    }
}

/// Python `"%02d" % x`: two digits, zero padded, from an int or the truncated
/// float the frozen formatting accepts — and a non-finite float is refused
/// by name, exactly as the interpreter's `%d` refuses it.
fn py_pct_02d(v: &Value) -> Result<String, String> {
    let f = match v {
        Value::Number(n) if !n.is_f64() => return Ok(format!("{:02}", n.as_i64().unwrap_or(0))),
        Value::Number(n) => n.as_f64().unwrap_or(0.0),
        // A bool is the int it is.
        Value::Bool(b) => {
            return Ok(format!("{:02}", i64::from(*b)));
        }
        other => match int_of(other) {
            Some(i) => return Ok(format!("{:02}", i)),
            None => num(other).unwrap_or(0.0),
        },
    };
    if f.is_nan() {
        return Err("ValueError: cannot convert float NaN to integer".to_string());
    }
    if f.is_infinite() {
        return Err("ValueError: cannot convert float infinity to integer".to_string());
    }
    Ok(format!("{:02}", f.trunc() as i64))
}

/// Python `"%0.1f" % x`: one decimal, and the interpreter's lowercase
/// spellings for the non-finite values.
fn py_pct_1f(x: f64) -> String {
    if x.is_nan() {
        "nan".to_string()
    } else if x == f64::INFINITY {
        "inf".to_string()
    } else if x == f64::NEG_INFINITY {
        "-inf".to_string()
    } else {
        format!("{:.1}", x)
    }
}

/// Python `len(x)`: characters for a str, elements for a list, keys for a
/// dict, and the interpreter's refusal for anything else.
fn py_len(v: &Value) -> Result<usize, String> {
    match v {
        Value::String(s) => Ok(s.chars().count()),
        Value::Array(a) => Ok(a.len()),
        Value::Object(o) if crate::pyconv::special_float(v).is_none() => Ok(o.len()),
        other => Err(format!(
            "TypeError: object of type '{}' has no len()",
            type_name(other)
        )),
    }
}

/// Python iteration over a plain JSON value: a dict yields its keys, a string
/// its characters, a list its items, and anything else raises the
/// interpreter's iteration error.
fn py_iter(items: &Value) -> Result<Vec<Value>, String> {
    match items {
        Value::Array(rows) => Ok(rows.clone()),
        Value::String(s) => Ok(s.chars().map(|c| json!(c.to_string())).collect()),
        Value::Object(_) if recorder_container_empty(items).is_some() => Python::attach(|py| {
            let decoded = crate::pyconv::to_py(py, items).map_err(|e| e.to_string())?;
            decoded
                .bind(py)
                .try_iter()
                .map_err(|e| e.to_string())?
                .map(|item| crate::pyconv::from_py(&item.map_err(|e| e.to_string())?))
                .collect()
        }),
        Value::Object(o) if type_name(items) == "dict" => {
            Ok(o.keys().map(|k| json!(k.clone())).collect())
        }
        other => Err(format!(
            "TypeError: '{}' object is not iterable",
            type_name(other)
        )),
    }
}

/// Python `left + suffix` with a fixed string right operand.
fn concat_suffix(left: &Value, suffix: &str) -> Result<String, String> {
    match left {
        Value::String(s) => Ok(format!("{}{}", s, suffix)),
        Value::Array(_) => {
            Err("TypeError: can only concatenate list (not \"str\") to list".to_string())
        }
        other => match type_name(other).as_str() {
            "tuple" => Err("TypeError: can only concatenate tuple (not \"str\") to tuple".into()),
            "bytes" => Err("TypeError: can't concat str to bytes".into()),
            name => Err(format!(
                "TypeError: unsupported operand type(s) for +: '{name}' and 'str'"
            )),
        },
    }
}

/// The frozen scheme pattern `^[a-zA-Z][a-zA-Z0-9+.-]*://` on code points,
/// exactly as the interpreter matches it.
fn has_scheme_prefix(text: &str) -> bool {
    let mut chars = text.char_indices();
    match chars.next() {
        Some((_, c)) if c.is_ascii_alphabetic() => {}
        _ => return false,
    }
    for (index, c) in chars {
        if c == ':' {
            // The scheme characters never include ':', so the first colon
            // ends the scheme and the frozen pattern needs "://" there.
            return text[index..].starts_with("://");
        }
        if !(c.is_ascii_alphanumeric() || c == '+' || c == '-' || c == '.') {
            return false;
        }
    }
    false
}

/// The frozen `%1`/`%2`/`%3` replacement of a tooltip template.
fn fill_tooltip(template: &str, first: &str, second: &str, third: &str) -> String {
    template
        .replace("%1", first)
        .replace("%2", second)
        .replace("%3", third)
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `is_local_file` (`record_unified.py:214`).
pub fn is_local_file(path: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen `bool(path) and not re.match(...)`: a falsy path short-
    // circuits before the pattern, and a truthy non-str is refused by the
    // interpreter's match, named for its type.
    if !truthy(&path) {
        return Ok(json!(false));
    }
    let text = match &path {
        Value::String(s) => s.clone(),
        other if type_name(other) == "bytes" => {
            return Err(
                "TypeError: cannot use a string pattern on a bytes-like object".to_string(),
            );
        }
        other => {
            return Err(format!(
                "TypeError: expected string or bytes-like object, got '{}'",
                type_name(other)
            ));
        }
    };
    Ok(json!(!has_scheme_prefix(&text)))
}

/// Port of `supported_input` (`record_unified.py:219`).
pub fn supported_input(
    url: serde_json::Value,
    local_file_exists: serde_json::Value,
) -> Result<serde_json::Value, String> {
    if !truthy(&url) {
        return Ok(json!(false));
    }
    if is_local_file(url.clone())?.as_bool().unwrap_or(false) {
        return Ok(json!(truthy(&local_file_exists)));
    }
    // A local-file path never reaches here, so the url is a str past the
    // match: the frozen scheme split and the host answer follow.
    let text = match &url {
        Value::String(s) => s.clone(),
        // A truthy non-str was already refused by is_local_file above.
        _ => return Ok(json!(false)),
    };
    let (scheme, rest) = match text.split_once("://") {
        Some((scheme, rest)) => (scheme.to_lowercase(), rest),
        None => return Ok(json!(false)),
    };
    if !ACCEPTED_SCHEMES.contains(&scheme.as_str()) {
        return Ok(json!(false));
    }
    let host = rest.split('/').next().unwrap_or("");
    Ok(json!(!host.is_empty()))
}

/// Port of `live_tv` (`record_unified.py:236`).
pub fn live_tv(live_view_with_device: serde_json::Value) -> Result<serde_json::Value, String> {
    Ok(json!(truthy(&live_view_with_device)))
}

/// Port of `start_busy` (`record_unified.py:241`).
pub fn start_busy(
    active_capture: serde_json::Value,
    active_ai: serde_json::Value,
    active_mux: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen `bool(a or b or c)`: the first truthy operand decides.
    Ok(json!(
        truthy(&active_capture) || truthy(&active_ai) || truthy(&active_mux)
    ))
}

/// Port of `nothing_recordable` (`record_unified.py:246`).
pub fn nothing_recordable(
    live: serde_json::Value,
    url_ok: serde_json::Value,
    playing: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // A live DVB source is judged by its device instead of the player URL.
    if truthy(&live) {
        return Ok(json!(false));
    }
    Ok(json!(!truthy(&url_ok) || !truthy(&playing)))
}

/// Python bytes.strip() removes only the six ASCII whitespace bytes.
fn bytes_strip_empty(v: &Value) -> Option<bool> {
    let object = v.as_object()?;
    if object.len() != 1 {
        return None;
    }
    let bytes = object.get("$bytes")?.as_array()?;
    Some(
        bytes
            .iter()
            .all(|b| matches!(b.as_u64(), Some(9..=13 | 32))),
    )
}

/// Port of `folder_usable` (`record_unified.py:257`).
pub fn folder_usable(
    folder: serde_json::Value,
    mkpath_ok: serde_json::Value,
) -> Result<serde_json::Value, String> {
    if !truthy(&folder) {
        return Ok(json!(false));
    }
    let blank = match &folder {
        Value::String(s) => s.trim().is_empty(),
        bytes if let Some(empty) = bytes_strip_empty(bytes) => empty,
        other => {
            return Err(format!(
                "AttributeError: '{}' object has no attribute 'strip'",
                type_name(other)
            ));
        }
    };
    Ok(json!(!blank && truthy(&mkpath_ok)))
}

/// Port of `capture_kind` (`record_unified.py:264`).
pub fn capture_kind(live: serde_json::Value) -> Result<serde_json::Value, String> {
    Ok(json!(if truthy(&live) {
        CAPTURE_KIND_DVB
    } else {
        CAPTURE_KIND_FFMPEG
    }))
}

/// Port of `destination_ok` (`record_unified.py:269`).
pub fn destination_ok(
    path: serde_json::Value,
    exists: serde_json::Value,
) -> Result<serde_json::Value, String> {
    Ok(json!(truthy(&path) && !truthy(&exists)))
}

/// Port of `stop_decision` (`record_unified.py:278`).
pub fn stop_decision(
    recording: serde_json::Value,
    kind: serde_json::Value,
    finalizing: serde_json::Value,
) -> Result<serde_json::Value, String> {
    if !truthy(&recording) {
        return Ok(obj(vec![("action", json!("no-op"))]));
    }
    if py_eq(&kind, &json!(CAPTURE_KIND_DVB)) {
        return Ok(obj(vec![("action", json!("dvb-toggle"))]));
    }
    if truthy(&finalizing) {
        return Ok(obj(vec![("action", json!("no-op"))]));
    }
    Ok(obj(vec![
        ("action", json!("finalize")),
        ("write", json!(FFMPEG_QUIT_COMMAND)),
        ("terminate_after_ms", json!(FINALIZE_TIMEOUT_MS)),
        ("kill_after_ms", json!(FINALIZE_KILL_MS)),
    ]))
}

/// Port of `destructor_order` (`record_unified.py:295`).
pub fn destructor_order(running: serde_json::Value) -> Result<serde_json::Value, String> {
    let capture = if truthy(&running) {
        obj(vec![
            ("write", json!(FFMPEG_QUIT_COMMAND)),
            ("wait_ms", json!(DESTRUCTOR_QUIT_WAIT_MS)),
            ("terminate", json!(true)),
            ("kill_after_ms", json!(DESTRUCTOR_TERMINATE_WAIT_MS)),
        ])
    } else {
        Value::Null
    };
    Ok(obj(vec![
        ("capture", capture),
        ("ai", json!("kill")),
        ("mux", json!("kill")),
    ]))
}

/// Port of `source_changed` (`record_unified.py:309`).
pub fn source_changed(
    kind: serde_json::Value,
    recording_url_valid: serde_json::Value,
    recordable_url: serde_json::Value,
    current_url: serde_json::Value,
) -> Result<serde_json::Value, String> {
    if !py_eq(&kind, &json!(CAPTURE_KIND_FFMPEG)) {
        return Ok(json!(false));
    }
    if !truthy(&recording_url_valid) {
        return Ok(json!(false));
    }
    Ok(json!(!py_eq(&recordable_url, &current_url)))
}

/// Port of `capture_finished` (`record_unified.py:326`).
pub fn capture_finished(
    kind: serde_json::Value,
    exit_code: serde_json::Value,
    intentional_stop: serde_json::Value,
    path: serde_json::Value,
    size: serde_json::Value,
) -> Result<serde_json::Value, String> {
    if !py_eq(&kind, &json!(CAPTURE_KIND_FFMPEG)) {
        return Ok(obj(vec![("action", json!("none"))]));
    }
    // The non-zero exit is reported (with the error tail) only when the stop
    // was NOT intentional.
    let report_exit = !py_eq(&exit_code, &json!(0)) && !truthy(&intentional_stop);
    // A missing or too-small file is refused.
    if !truthy(&path) || py_lt(&size, &json!(MIN_RECORDING_BYTES))? {
        return Ok(obj(vec![
            ("action", json!("refuse")),
            ("sentence", json!(NO_FILE_REFUSAL)),
            ("report_exit", json!(report_exit)),
        ]));
    }
    Ok(obj(vec![
        ("action", json!("library-add")),
        ("report_exit", json!(report_exit)),
        (
            "generate_captions",
            json!(py_eq(&exit_code, &json!(0)) || truthy(&intentional_stop)),
        ),
        ("recorded", json!(true)),
    ]))
}

/// Port of `captions_gate` (`record_unified.py:348`).
pub fn captions_gate(
    requested: serde_json::Value,
    wanted: serde_json::Value,
    clean_exit: serde_json::Value,
) -> Result<serde_json::Value, String> {
    Ok(json!(
        truthy(&requested) && truthy(&wanted) && truthy(&clean_exit)
    ))
}

/// Port of `ai_finished` (`record_unified.py:353`).
pub fn ai_finished(
    exit_code: serde_json::Value,
    srt_path: serde_json::Value,
    srt_exists: serde_json::Value,
    mkv_exists: serde_json::Value,
) -> Result<serde_json::Value, String> {
    if !py_eq(&exit_code, &json!(0)) || !truthy(&srt_path) || !truthy(&srt_exists) {
        return Ok(obj(vec![
            ("action", json!("preserve")),
            ("sentence", json!(AI_FAILURE_NOTE)),
        ]));
    }
    if truthy(&mkv_exists) {
        return Ok(obj(vec![
            ("action", json!("refuse")),
            ("sentence", json!(MKV_EXISTS_REFUSAL)),
        ]));
    }
    Ok(obj(vec![
        ("action", json!("mux")),
        ("sentence", json!(SRT_READY_NOTE)),
    ]))
}

/// Port of `mux_finished` (`record_unified.py:362`).
pub fn mux_finished(
    exit_code: serde_json::Value,
    path: serde_json::Value,
    exists: serde_json::Value,
) -> Result<serde_json::Value, String> {
    if py_eq(&exit_code, &json!(0)) && truthy(&path) && truthy(&exists) {
        return Ok(obj(vec![
            ("action", json!("library-add")),
            ("sentence", json!(MKV_READY_NOTE)),
        ]));
    }
    Ok(obj(vec![
        ("action", json!("preserve")),
        ("sentence", json!(MKV_FAILURE_NOTE)),
    ]))
}

/// Port of `library_add` (`record_unified.py:369`).
pub fn library_add(
    path: serde_json::Value,
    size: serde_json::Value,
    items: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen `list(items or [])` runs on both branches: a truthy
    // non-iterable is refused by the interpreter's iteration error.
    let mut entries = match truthy(&items) {
        true => py_iter(&items)?,
        false => Vec::new(),
    };
    if !truthy(&path) || !truthy(&size) {
        return Ok(obj(vec![
            ("items", json!(entries)),
            ("changed", json!(false)),
        ]));
    }
    // An existing entry is not duplicated: the first equal entry goes.
    if let Some(position) = entries.iter().position(|entry| py_eq(entry, &path)) {
        entries.remove(position);
    }
    entries.insert(0, path);
    entries.truncate(MAX_LIBRARY_PATHS);
    Ok(obj(vec![
        ("items", json!(entries)),
        ("changed", json!(true)),
    ]))
}

/// Port of `library_cap` (`record_unified.py:390`).
pub fn library_cap(items: serde_json::Value) -> Result<serde_json::Value, String> {
    Ok(json!(py_len(&items)? <= MAX_LIBRARY_PATHS))
}

/// Port of `recordings_folder` (`record_unified.py:394`).
pub fn recordings_folder(
    saved: serde_json::Value,
    movies_location: serde_json::Value,
    home_path: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The saved folder wins; otherwise the Movies location with the frozen
    // suffix; otherwise the home path with the same suffix.
    if truthy(&saved) {
        return Ok(saved);
    }
    let base = if truthy(&movies_location) {
        movies_location
    } else if truthy(&home_path) {
        home_path
    } else {
        json!("")
    };
    Ok(json!(concat_suffix(&base, RECORDINGS_FOLDER_SUFFIX)?))
}

/// Port of `button_label` (`record_unified.py:412`).
pub fn button_label(recording: serde_json::Value) -> Result<serde_json::Value, String> {
    Ok(json!(if truthy(&recording) {
        STOP_BUTTON_LABEL
    } else {
        RECORD_BUTTON_LABEL
    }))
}

/// Port of `tooltip` (`record_unified.py:417`).
pub fn tooltip(
    kind: serde_json::Value,
    seconds: serde_json::Value,
    bytes_saved: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The DVB kind reports the elapsed time and Kaffeine's ownership; the
    // FFmpeg kind reports the saved MiB and never claims a completion
    // percentage. The frozen `max(0, ...)` refuses a value the zero cannot
    // compare with, and the floor division keeps the operand's type, so an
    // int stay an int and a float prints with its own str().
    let elapsed = py_max0(&seconds)?;
    let minutes = py_floordiv(&elapsed, &json!(60))?;
    let rest = py_mod(&elapsed, &json!(60))?;
    let minutes_text = py_str(&minutes);
    let rest_text = py_pct_02d(&rest)?;
    if py_eq(&kind, &json!(CAPTURE_KIND_DVB)) {
        return Ok(json!(fill_tooltip(
            DVB_TOOLTIP_TEMPLATE,
            &minutes_text,
            &rest_text,
            ""
        )));
    }
    let saved = py_max0(&bytes_saved)?;
    let mib = py_pct_1f(py_div(&saved, MIB_DIVISOR)?);
    Ok(json!(fill_tooltip(
        FFMPEG_TOOLTIP_TEMPLATE,
        &minutes_text,
        &rest_text,
        &mib
    )))
}

/// Port of `error_tail` (`record_unified.py:427`).
///
/// `limit` defaults to `200` in the source.
pub fn error_tail(
    text: serde_json::Value,
    limit: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen isinstance check: only a str carries a tail.
    let text = match &text {
        Value::String(s) => s.clone(),
        _ => return Ok(json!("")),
    };
    // Negation runs before the slice checks its index type.
    if !is_int(&limit) {
        if num(&limit).is_none() {
            return Err(format!(
                "TypeError: bad operand type for unary -: '{}'",
                type_name(&limit)
            ));
        }
        return Err(
            "TypeError: slice indices must be integers or None or have an __index__ method"
                .to_string(),
        );
    }
    // Out-of-range integers still clip to the appropriate end of the string.
    let limit = int_of(&limit).unwrap_or_else(|| {
        if limit
            .get("$int")
            .and_then(Value::as_str)
            .is_some_and(|s| s.starts_with('-'))
        {
            i64::MIN
        } else {
            i64::MAX
        }
    });
    let chars: Vec<char> = text.chars().collect();
    let tail = if limit == 0 {
        // -0 is 0, so the slice reads the whole text, exactly as the
        // interpreter's `text[-0:]`.
        text.clone()
    } else if limit > 0 {
        let start = chars.len().saturating_sub(limit as usize);
        chars[start..].iter().collect::<String>()
    } else {
        chars
            .iter()
            .skip(limit.unsigned_abs() as usize)
            .collect::<String>()
    };
    Ok(json!(tail))
}

/// Port of `targets_allowed` (`record_unified.py:434`).
pub fn targets_allowed(targets: serde_json::Value) -> Result<serde_json::Value, String> {
    if let Some(blank) = bytes_strip_empty(&targets) {
        return if blank {
            Ok(json!(true))
        } else {
            // bytes.split(",") requires a bytes-like separator.
            Err("TypeError: a bytes-like object is required, not 'str'".into())
        };
    }
    let text = match truthy(&targets) {
        true => match &targets {
            Value::String(s) => s.clone(),
            other => {
                return Err(format!(
                    "AttributeError: '{}' object has no attribute 'strip'",
                    type_name(other)
                ));
            }
        },
        false => String::new(),
    };
    let text = text.trim();
    if text.is_empty() {
        return Ok(json!(true));
    }
    let count = text
        .split(',')
        .filter(|part| !part.trim().is_empty())
        .count();
    Ok(json!(count <= MAX_TARGETS))
}
