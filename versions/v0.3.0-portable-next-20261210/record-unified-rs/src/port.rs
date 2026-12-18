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

/// A str, including the recorder's lone-surrogate markers, which stand for a
/// str Rust's String cannot hold.
fn is_str_value(v: &Value) -> bool {
    match v {
        Value::String(_) => true,
        Value::Object(o) if o.len() == 1 => {
            o.contains_key("$utf16") || o.contains_key("$codepoints")
        }
        _ => false,
    }
}

/// The code points of a str, marker included: a UTF-16 pair stands for the
/// one scalar it encodes, and a `$codepoints` payload holds the code points
/// themselves, so a pair there is two Python characters.
fn str_points(v: &Value) -> Option<Vec<u32>> {
    if let Some(text) = v.as_str() {
        return Some(text.chars().map(u32::from).collect());
    }
    let object = v.as_object()?;
    if object.len() != 1 {
        return None;
    }
    if let Some(points) = object.get("$codepoints") {
        return points
            .as_array()?
            .iter()
            .map(|n| u32::try_from(n.as_u64()?).ok())
            .collect();
    }
    if let Some(items) = object.get("$utf16")?.as_array() {
        let units: Option<Vec<_>> = items
            .iter()
            .map(|n| u16::try_from(n.as_u64()?).ok())
            .collect();
        return Some(
            char::decode_utf16(units?)
                .map(|c| match c {
                    Ok(c) => u32::from(c),
                    Err(e) => u32::from(e.unpaired_surrogate()),
                })
                .collect(),
        );
    }
    None
}

/// The code points as a Python value: the plain text when every point is a
/// scalar, the recorder's `$codepoints` marker when a lone surrogate is among
/// them (which is how the original's own str crosses back).
fn points_value(points: &[u32]) -> Value {
    match points
        .iter()
        .copied()
        .map(char::from_u32)
        .collect::<Option<String>>()
    {
        Some(text) => Value::String(text),
        None => json!({"$codepoints": points}),
    }
}

/// Join already-rendered Python strings, code point by code point, so a lone
/// surrogate survives the concatenation instead of being replaced.
fn join_text(parts: &[Value], separator: &str) -> Value {
    let mut points = Vec::new();
    for (index, part) in parts.iter().enumerate() {
        if index > 0 {
            points.extend(separator.chars().map(u32::from));
        }
        points.extend(str_points(part).unwrap_or_default());
    }
    points_value(&points)
}

/// Python `str.strip()` on the code points: the interpreter's whitespace at
/// both ends. A lone surrogate is not whitespace, so it stays.
fn strip_points(points: &[u32]) -> &[u32] {
    let nonspace = |&point: &u32| char::from_u32(point).is_none_or(|c| !c.is_whitespace());
    let start = points.iter().position(nonspace).unwrap_or(points.len());
    let end = points.iter().rposition(nonspace).map_or(start, |i| i + 1);
    &points[start..end]
}

/// Python `startswith(prefix)` on the code points.
fn points_startswith(points: &[u32], prefix: &str) -> bool {
    let prefix: Vec<u32> = prefix.chars().map(u32::from).collect();
    points.len() >= prefix.len() && points[..prefix.len()] == prefix[..]
}

/// Python `split_once(separator)` on the code points.
fn points_split_once<'a>(points: &'a [u32], separator: &[u32]) -> Option<(&'a [u32], &'a [u32])> {
    let width = separator.len();
    points
        .windows(width)
        .position(|window| window == separator)
        .map(|at| (&points[..at], &points[at + width..]))
}

/// Python `text.split(",")` on the code points, the empty parts included.
fn split_commas(points: &[u32]) -> Vec<&[u32]> {
    let mut parts = Vec::new();
    let mut start = 0usize;
    for (index, point) in points.iter().enumerate() {
        if char::from_u32(*point) == Some(',') {
            parts.push(&points[start..index]);
            start = index + 1;
        }
    }
    parts.push(&points[start..]);
    parts
}

/// Python `repr()` of a str's code points: the ASCII escape for a lone
/// surrogate (which a Rust char cannot hold) and the interpreter's escapes
/// for the rest, exactly as `repr()` spells them.
fn repr_points(points: &[u32]) -> String {
    let mut out = String::from("'");
    for point in points {
        match char::from_u32(*point) {
            None => out.push_str(&format!("\\u{point:04x}")),
            Some('\\') => out.push_str("\\\\"),
            Some('\n') => out.push_str("\\n"),
            Some('\r') => out.push_str("\\r"),
            Some('\t') => out.push_str("\\t"),
            Some('\'') => out.push_str("\\'"),
            Some(c) if (c as u32) < 0x20 || (0x7F..0xA0).contains(&(c as u32)) => {
                out.push_str(&format!("\\x{:02x}", c as u32));
            }
            Some(c) => out.push(c),
        }
    }
    out.push('\'');
    out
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
        // A lone-surrogate marker is a str, and its repr is the interpreter's
        // ASCII escape for the character Rust cannot hold.
        other if is_str_value(other) => repr_points(&str_points(other).unwrap_or_default()),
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
    // Two strs compare code point by code point, so a lone surrogate on
    // either side answers exactly as the interpreter's `==` does.
    if is_str_value(a) && is_str_value(b) {
        return str_points(a) == str_points(b);
    }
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
    // Two strs compare by code point, so a lone surrogate orders as Python
    // orders it.
    if is_str_value(a) && is_str_value(b) {
        return Ok(str_points(a) < str_points(b));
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
    if is_str_value(a) && is_str_value(b) {
        return Ok(str_points(a) > str_points(b));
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
        // A lone-surrogate str has the code-point count of the string it
        // stands for, not the one key of the marker.
        value if is_str_value(value) => Ok(str_points(value).map_or(0, |p| p.len())),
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

/// Python `left + suffix` with a fixed string right operand: a str echoes its
/// own code points (a lone surrogate included), and every other left operand
/// spells its own concatenation refusal.
fn concat_suffix(left: &Value, suffix: &str) -> Result<Value, String> {
    if is_str_value(left) {
        return Ok(join_text(&[left.clone(), json!(suffix)], ""));
    }
    match left {
        Value::String(s) => Ok(json!(format!("{}{}", s, suffix))),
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

/// The frozen scheme pattern `^[a-zA-Z][a-zA-Z0-9+.-]*://` on the code
/// points of a str, exactly as the interpreter matches it.
fn has_scheme_prefix(points: &[u32]) -> bool {
    let mut rest = points.iter().copied();
    match rest.next().and_then(char::from_u32) {
        Some(c) if c.is_ascii_alphabetic() => {}
        _ => return false,
    }
    for (index, point) in points.iter().enumerate().skip(1) {
        match char::from_u32(*point) {
            Some(':') => {
                // The scheme characters never include ':', so the first colon
                // ends the scheme and the frozen pattern needs "://" there.
                return points_startswith(&points[index..], "://");
            }
            Some(c) if c.is_ascii_alphanumeric() || c == '+' || c == '-' || c == '.' => {}
            _ => return false,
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
    if !is_str_value(&path) {
        if type_name(&path) == "bytes" {
            return Err(
                "TypeError: cannot use a string pattern on a bytes-like object".to_string(),
            );
        }
        return Err(format!(
            "TypeError: expected string or bytes-like object, got '{}'",
            type_name(&path)
        ));
    }
    // The frozen pattern runs on the code points of the str, a lone surrogate
    // included: the interpreter's `re` matches it just as any other str.
    let points = str_points(&path).unwrap_or_default();
    Ok(json!(!has_scheme_prefix(&points)))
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
    let points = if is_str_value(&url) {
        str_points(&url).unwrap_or_default()
    } else {
        // A truthy non-str was already refused by is_local_file above.
        return Ok(json!(false));
    };
    let separator: Vec<u32> = b"://".iter().map(|b| u32::from(*b)).collect();
    let Some((scheme, rest)) = points_split_once(&points, &separator) else {
        return Ok(json!(false));
    };
    let scheme: String = scheme
        .iter()
        .filter_map(|p| char::from_u32(*p))
        .flat_map(char::to_lowercase)
        .collect();
    if !ACCEPTED_SCHEMES.contains(&scheme.as_str()) {
        return Ok(json!(false));
    }
    let host_end = rest
        .iter()
        .position(|p| char::from_u32(*p) == Some('/'))
        .unwrap_or(rest.len());
    Ok(json!(!rest[..host_end].is_empty()))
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
        // A str (a lone surrogate included) strips on its code points, so a
        // path holding one is answered exactly like any other str.
        value if is_str_value(value) => {
            strip_points(&str_points(value).unwrap_or_default()).is_empty()
        }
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
    concat_suffix(&base, RECORDINGS_FOLDER_SUFFIX)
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
    // The frozen isinstance check: only a str carries a tail, and a
    // lone-surrogate str carries one too.
    let points = if is_str_value(&text) {
        str_points(&text).unwrap_or_default()
    } else {
        return Ok(json!(""));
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
    let tail: Vec<u32> = if limit == 0 {
        // -0 is 0, so the slice reads the whole text, exactly as the
        // interpreter's `text[-0:]`.
        points
    } else if limit > 0 {
        let start = points.len().saturating_sub(limit as usize);
        points[start..].to_vec()
    } else {
        points
            .iter()
            .skip(limit.unsigned_abs() as usize)
            .copied()
            .collect()
    };
    Ok(points_value(&tail))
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
    let points = if truthy(&targets) {
        // A truthy str (a lone surrogate included) strips and splits on its
        // code points; a truthy non-str has no `strip` to call.
        if is_str_value(&targets) {
            str_points(&targets).unwrap_or_default()
        } else {
            return Err(format!(
                "AttributeError: '{}' object has no attribute 'strip'",
                type_name(&targets)
            ));
        }
    } else {
        Vec::new()
    };
    let points = strip_points(&points);
    if points.is_empty() {
        return Ok(json!(true));
    }
    let count = split_commas(points)
        .iter()
        .filter(|part| !strip_points(part).is_empty())
        .count();
    Ok(json!(count <= MAX_TARGETS))
}
