//! The Rust port of `tv_timeshift.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical strings. The
//! Python semantics that matter here (Python truthiness, Python `and`
//! short-circuit order, Python `type(x) is int`, Python comparisons, the
//! interpreter's division and formatting) are reproduced in the helpers
//! below.

#![forbid(unsafe_code)]

use serde_json::{Map, Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from tv_timeshift.py)
// ---------------------------------------------------------------------------

/// The frozen reset values the replacement installs, transcribed as a plain
/// mapping: a cleared FIFO, a zero byte count, a negative unknown released
/// age, a zero released timestamp and a disabled notifier. The cleared FIFO
/// is the frozen empty tuple.
fn fifo_reset() -> Vec<(&'static str, Value)> {
    vec![
        ("buffered", json!({"$tuple": []})),
        ("bytes", json!(0)),
        ("released_age_ms", json!(-1)),
        ("released_at_ms", json!(0)),
        ("notifier_enabled", json!(false)),
    ]
}

/// The frozen tooltip sentence template (captions_overlay.py), quoted
/// verbatim as the adjacent literal pieces the original spells.
const CAPPED_TOOLTIP_TEMPLATE: &str = concat!(
    "Requested {requested_seconds:.1f} s; receiver ",
    "memory / timeshift capped the effective delay ",
    "at {effective_seconds:.1f} s."
);

/// The frozen pinned-status suffix for a capped delay, quoted verbatim (the
/// ``· `` separator and the sentence are the frozen text).
const MEMORY_TIMESHIFT_LIMIT_NOTE: &str = " · Memory/timeshift limit; rechecking.";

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

/// A str, including the recorder's lone-surrogate markers, which stand
/// for a str Rust's String cannot hold.
fn is_str_value(v: &Value) -> bool {
    match v {
        Value::String(_) => true,
        Value::Object(o) if o.len() == 1 => {
            o.contains_key("$utf16") || o.contains_key("$codepoints")
        }
        _ => false,
    }
}

/// A str that is a recorder marker for a lone surrogate (not a regular String).
#[allow(dead_code)]
fn is_str_marker(v: &Value) -> bool {
    match v {
        Value::Object(o) if o.len() == 1 => {
            o.contains_key("$utf16") || o.contains_key("$codepoints")
        }
        _ => false,
    }
}

/// The code points of a str value (including marker values).
fn str_codepoints(v: &Value) -> Vec<char> {
    match v {
        Value::String(s) => s.chars().collect(),
        Value::Object(o) if o.len() == 1 => {
            if let Some(Value::Array(points)) = o.get("$codepoints") {
                return points
                    .iter()
                    .filter_map(|p| p.as_u64().and_then(|x| char::from_u32(x as u32)))
                    .collect();
            }
            if let Some(Value::Array(units)) = o.get("$utf16") {
                let mut chars = Vec::new();
                for unit in units {
                    if let Some(u) = unit.as_u64()
                        && let Some(c) = char::from_u32(u as u32)
                    {
                        chars.push(c);
                    }
                }
                return chars;
            }
            Vec::new()
        }
        _ => Vec::new(),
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
        Value::Object(o) => match special_float(v) {
            // The special floats keep Python's truthiness: NaN is truthy,
            // the infinities are truthy and -0.0 is falsy.
            Some(f) => f != 0.0,
            None => match recorder_container_empty(v) {
                Some(empty) => !empty,
                None => {
                    if is_str_value(v) {
                        !str_codepoints(v).is_empty()
                    } else {
                        !o.is_empty()
                    }
                }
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

/// The recorder's encoding of the floats JSON cannot hold — NaN, ±Infinity
/// and -0.0 — as a plain one-key mapping. The port reads these back into
/// the value they stand for.
fn special_float(v: &Value) -> Option<f64> {
    let o = match v {
        Value::Object(o) if o.len() == 1 => o,
        _ => return None,
    };
    match o.get("$num")?.as_str()? {
        "NaN" => Some(f64::NAN),
        "Infinity" => Some(f64::INFINITY), // recorded-literal: the recorder's own encoding of a non-finite float, spelled by the bridge library
        "-Infinity" => Some(f64::NEG_INFINITY), // recorded-literal: the recorder's own encoding of a non-finite float, spelled by the bridge library
        "-0" => Some(-0.0),
        _ => None,
    }
}

/// The number as f64, Python-comparable: a bool is an int in Python, and
/// the special floats are the numbers they stand for.
fn num(v: &Value) -> Option<f64> {
    match v {
        Value::Bool(b) => Some(if *b { 1.0 } else { 0.0 }),
        Value::Object(_) => special_float(v),
        other => other.as_f64(),
    }
}

fn type_name(v: &Value) -> &'static str {
    match v {
        Value::Null => "NoneType",
        Value::Bool(_) => "bool",
        Value::Number(n) => {
            if n.is_f64() {
                "float"
            } else {
                "int"
            }
        }
        Value::String(_) => "str",
        Value::Array(_) => "list",
        // The special floats stand for numbers, so they are named as floats.
        Value::Object(_) if special_float(v).is_some() => "float",
        // The recorder's single-key markers stand for the Python containers
        // JSON cannot hold, and the interpreter names them by their own type
        // (CP166: empty bytes/tuple/set never reached a recorded error, so the
        // ports had called every marker a dict).
        Value::Object(o) => match o.keys().next().map(String::as_str) {
            Some("$bytes") => "bytes",
            Some("$tuple") => "tuple",
            Some("$set") => "set",
            Some("$dict") => "dict",
            Some("$int") => "int",
            Some("$float") => "float",
            Some("$path") => "PosixPath",
            Some("$utf16") | Some("$codepoints") => "str",
            Some("$undefined") => "NoneType",
            _ => "dict",
        },
    }
}

/// The type name the interpreter prints for an instance the recorder wrote
/// as `{"$object": name, "attrs": {...}}`: its own class name.
fn py_type_name(v: &Value) -> String {
    if let Value::Object(o) = v
        && o.len() == 2
        && let Some(Value::String(name)) = o.get("$object")
    {
        return name.clone();
    }
    type_name(v).to_string()
}

/// Python `==` on plain JSON values: numbers compare across int and float,
/// lists and dicts structurally, and every other pair is unequal.
/// The code points of a str value, surrogates included: Python compares by
/// code point, and Rust's char cannot hold a lone surrogate (CP177).
fn str_cps(v: &Value) -> Option<Vec<u32>> {
    if !is_str_value(v) {
        return None;
    }
    Some(match v {
        Value::String(s) => s.chars().map(|c| c as u32).collect(),
        Value::Object(o) => {
            if let Some(Value::Array(points)) = o.get("$codepoints") {
                points
                    .iter()
                    .filter_map(|p| p.as_u64())
                    .map(|x| x as u32)
                    .collect()
            } else if let Some(Value::Array(units)) = o.get("$utf16") {
                let mut cps = Vec::new();
                let mut index = 0;
                while index < units.len() {
                    let unit = units[index].as_u64().unwrap_or(0) as u32;
                    if (0xD800..0xDC00).contains(&unit) && index + 1 < units.len() && {
                        let low = units[index + 1].as_u64().unwrap_or(0) as u32;
                        (0xDC00..0xE000).contains(&low)
                    } {
                        let low = units[index + 1].as_u64().unwrap_or(0) as u32;
                        cps.push(0x10000 + ((unit - 0xD800) << 10) + (low - 0xDC00));
                        index += 2;
                    } else {
                        cps.push(unit);
                        index += 1;
                    }
                }
                cps
            } else {
                Vec::new()
            }
        }
        _ => Vec::new(),
    })
}

/// Python `==` for two str values: the code points, surrogates included.
fn str_eq(a: &Value, b: &Value) -> Option<bool> {
    let (x, y) = (str_cps(a)?, str_cps(b)?);
    Some(x == y)
}

fn py_eq(a: &Value, b: &Value) -> bool {
    // Numbers compare across int, float and the special floats: NaN equals
    // nothing, not even itself, and -0.0 equals 0.
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return x == y;
    }
    if let Some(equal) = str_eq(a, b) {
        return equal;
    }
    a == b
}

/// Python `>=` on plain JSON values, with the interpreter's rules: the same
/// pairs the frozen comparisons use, and every other pair raises the `>=`
/// TypeError.
fn py_ge(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x >= y);
    }
    if let (Some(x), Some(y)) = (str_cps(a), str_cps(b)) {
        return Ok(x >= y);
    }
    match (a, b) {
        (Value::Array(x), Value::Array(y)) => {
            for (xa, ya) in x.iter().zip(y.iter()) {
                if !py_eq(xa, ya) {
                    return py_ge(xa, ya);
                }
            }
            Ok(x.len() >= y.len())
        }
        _ => Err(py_cmp_error(">=", a, b)),
    }
}

/// Python `<=` on plain JSON values, with the interpreter's rules.
fn py_le(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x <= y);
    }
    if let (Some(x), Some(y)) = (str_cps(a), str_cps(b)) {
        return Ok(x <= y);
    }
    match (a, b) {
        (Value::Array(x), Value::Array(y)) => {
            for (xa, ya) in x.iter().zip(y.iter()) {
                if !py_eq(xa, ya) {
                    return py_le(xa, ya);
                }
            }
            Ok(x.len() <= y.len())
        }
        _ => Err(py_cmp_error("<=", a, b)),
    }
}

fn py_cmp_error(op: &str, left: &Value, right: &Value) -> String {
    format!(
        "TypeError: '{}' not supported between instances of '{}' and '{}'",
        op,
        type_name(left),
        type_name(right)
    )
}

/// Python `type(x) is int`: a JSON integer that is not a bool and not a
/// float, and a Python int too large for JSON, which crosses as the
/// recorder's `$int` marker.
fn strict_int(v: &Option<Value>) -> Option<i64> {
    match v {
        Some(Value::Number(n)) if !n.is_f64() => n.as_i64(),
        Some(Value::Object(o)) if o.len() == 1 => o.get("$int")?.as_str()?.parse::<i64>().ok(),
        _ => None,
    }
}

/// Python `mapping.get(key)`: a missing key is None, and a value without
/// `.get` raises the interpreter's AttributeError.
fn mapping_get(mapping: &Value, key: &str) -> Result<Option<Value>, String> {
    match mapping {
        Value::Object(o) if special_float(mapping).is_none() => Ok(o.get(key).cloned()),
        other => Err(format!(
            "AttributeError: '{}' object has no attribute 'get'",
            type_name(other)
        )),
    }
}

/// The recorder's shape for an instance that keeps its fields in
/// `__dict__`: `{"$object": name, "attrs": {...}}`.
fn caption_attrs(config: &Value) -> Option<&Map<String, Value>> {
    let o = match config {
        Value::Object(o) if o.len() == 2 => o,
        _ => return None,
    };
    if o.get("$object")?.as_str()? != "CaptionConfig" {
        return None;
    }
    match o.get("attrs")? {
        Value::Object(attrs) => Some(attrs),
        _ => None,
    }
}

/// Python `config.playback_delay_ms`: only the frozen configuration object
/// carries the attribute; everything else raises the interpreter's
/// AttributeError named for its own type.
fn applied_delay_ms(config: &Value) -> Result<Value, String> {
    match caption_attrs(config) {
        Some(attrs) => Ok(attrs
            .get("playback_delay_ms")
            .cloned()
            .unwrap_or(Value::Null)),
        None => Err(format!(
            "AttributeError: '{}' object has no attribute 'playback_delay_ms'",
            py_type_name(config)
        )),
    }
}

/// The frozen `replace(config, playback_delay_ms=answer)`: the same
/// configuration with the measured delay, in the recorder's shape. The
/// dataclasses replace keeps every other field and the frozen field order.
fn replace_delay(config: &Value, answer: i64) -> Value {
    if let Some(attrs) = caption_attrs(config) {
        let mut next = attrs.clone();
        next.insert("playback_delay_ms".to_string(), json!(answer));
        if let Value::Object(o) = config
            && let Some(Value::String(name)) = o.get("$object")
        {
            return Value::Object(Map::from_iter([
                ("$object".to_string(), Value::String(name.clone())),
                ("attrs".to_string(), Value::Object(next)),
            ]));
        }
    }
    config.clone()
}

/// Python `x / 1000`: the true division, with the interpreter's operand
/// TypeError for a value it cannot carry and the interpreter's overflow
/// refusal for an int too large to become a float.
fn py_div(value: &Value, by: i64) -> Result<f64, String> {
    match value {
        Value::Bool(b) => Ok(if *b { 1.0 } else { 0.0 } / by as f64),
        Value::Number(n) => match n.as_f64() {
            Some(f) => Ok(f / by as f64),
            None => Err("OverflowError: integer division result too large for a float".to_string()),
        },
        Value::Object(_) => match special_float(value) {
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

/// Python `"{:.1f}".format(x)`: one decimal, and the interpreter's lowercase
/// spellings for the non-finite values.
fn py_fmt_1(x: f64) -> String {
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

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `effective_cue_config` (`tv_timeshift.py:168`).
pub fn effective_cue_config(
    config: serde_json::Value,
    native_status: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen guard order, verbatim: a non-mapping status, a non-int
    // requested_ms or a request that does not match the applied
    // configuration returns the config unchanged — a status from an older
    // user request is never trusted.
    if !matches!(&native_status, Value::Object(_)) {
        return Ok(config);
    }
    let requested = strict_int(&mapping_get(&native_status, "requested_ms")?);
    let requested = match requested {
        Some(requested) => requested,
        None => return Ok(config),
    };
    let applied = applied_delay_ms(&config)?;
    if !py_eq(&json!(requested), &applied) {
        return Ok(config);
    }
    // A non-int effective_ms or one outside 0 … playback_delay_ms returns
    // the config unchanged.
    let actual = strict_int(&mapping_get(&native_status, "effective_ms")?);
    let actual = match actual {
        Some(actual) => actual,
        None => return Ok(config),
    };
    if !(py_le(&json!(0), &json!(actual))? && py_le(&json!(actual), &applied)?) {
        return Ok(config);
    }
    // Only an acknowledged (primed), fresh (release_fresh) release
    // measurement inside the same window replaces the target duration.
    let observed = mapping_get(&native_status, "released_age_ms")?;
    let primed = mapping_get(&native_status, "primed")?
        .as_ref()
        .map(truthy)
        .unwrap_or(false);
    let fresh = mapping_get(&native_status, "release_fresh")?
        .as_ref()
        .map(truthy)
        .unwrap_or(false);
    let mut answer = actual;
    // The frozen guard short-circuits in this order: the primed flag, the
    // int check, the window, then the freshness flag.
    if primed
        && let Some(observed) = strict_int(&observed)
        && py_le(&json!(0), &json!(observed))?
        && py_le(&json!(observed), &applied)?
        && fresh
    {
        answer = observed;
    }
    Ok(replace_delay(&config, answer))
}

/// Port of `timeshift_write_fifo_reset` (`tv_timeshift.py:247`).
pub fn timeshift_write_fifo_reset() -> Result<serde_json::Value, String> {
    // The frozen reset mapping, in the frozen key order.
    Ok(obj(fifo_reset()))
}

/// Port of `capped_tooltip` (`tv_timeshift.py:284`).
pub fn capped_tooltip(
    requested_ms: serde_json::Value,
    effective_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // Only a smaller APPLIED delay earns the sentence: a full delay answers
    // None instead of inventing a cap.
    if py_ge(&effective_ms, &requested_ms)? {
        return Ok(Value::Null);
    }
    let requested_seconds = py_div(&requested_ms, 1000)?;
    let effective_seconds = py_div(&effective_ms, 1000)?;
    let text = CAPPED_TOOLTIP_TEMPLATE
        .replace("{requested_seconds:.1f}", &py_fmt_1(requested_seconds))
        .replace("{effective_seconds:.1f}", &py_fmt_1(effective_seconds));
    Ok(json!(text))
}

/// Port of `capped_status_suffix` (`tv_timeshift.py:297`).
pub fn capped_status_suffix(
    effective_ms: serde_json::Value,
    requested_ms: serde_json::Value,
    capped: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen branch order: the comparison first, then the capped flag.
    if py_ge(&effective_ms, &requested_ms)? {
        return Ok(Value::Null);
    }
    if truthy(&capped) {
        return Ok(json!(MEMORY_TIMESHIFT_LIMIT_NOTE));
    }
    Ok(Value::Null)
}
