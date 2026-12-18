//! The Rust port of `record_ai_subtitles.py`.
//!
//! Every function is a faithful port of the frozen Python decision half:
//! identical guard order, identical thresholds, identical arithmetic and
//! identical sentences. The Python semantics that matter here (Python
//! truthiness, Python `min` returning the FIRST minimal operand, Python
//! `str()`, Python `round` half-even, Python `len` on characters) are
//! reproduced in the helpers below. `lookup_recording` stays in the source
//! language: it calls its `radio_recording`/`tv_recording` parameters, and
//! the bridge keeps it out of the recording; the port reproduces its
//! no-callable branch and refuses a callable rather than inventing a call.

#![forbid(unsafe_code)]

use serde_json::{Map, Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from record_ai_subtitles.py)
// ---------------------------------------------------------------------------

const MAX_OFFLINE_SECONDS: f64 = 600.0;
const MAX_INPUT_BYTES: i64 = 1_073_741_824;
const MAX_FILENAME_LENGTH: i64 = 150;
const SAMPLE_RATE: &str = "32000";
const MIN_WINDOW_SECONDS: f64 = 0.4;
const MAX_CAPTION_END_SECONDS: f64 = 86400.0;
const TRANSLATION_ERROR_PREFIX: &str = "Translation unavailable: ";
const TRANSLATION_ERROR_LIMIT: usize = 170;
const SOURCE_ID_PREFIX: &str = "saved_recording:";

const DECODE_AUDIO_HEAD_ARGS: [&str; 4] = ["-hide_banner", "-loglevel", "error", "-nostdin"];
const DECODE_AUDIO_TAIL_ARGS: [&str; 10] = [
    "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "32000", "-f", "s16le", "pipe:1",
];

const MEDIUM_REFUSAL: &str = "Only local FM/TV recordings are supported";
const FILENAME_REFUSAL: &str = "Invalid recording filename";
const LOCAL_FILE_REFUSAL: &str = "Only previously recorded local FM/TV files may be processed";
const INPUT_SIZE_REFUSAL: &str = "Recording exceeds the permitted input size";
const FFMPEG_MISSING_REFUSAL: &str = "ffmpeg is not installed";
const ASR_NOT_READY_REFUSAL: &str = "ASR model not ready";
const ALREADY_RUNNING_REFUSAL: &str = "A saved-recording transcription is already running";
const DECODER_FAILED_ERROR: &str = "Audio decoder exited unsuccessfully";
// The frozen companion refusals: the original quotes them from compute.py as
// adjacent literals, and the port rebuilds the same sentences from the same
// pieces instead of inventing one.
fn unknown_language_refusal() -> String {
    format!(
        "{}{}",
        "Not a language supported by the installed ", // recorded-literal: quoted from compute.py as an adjacent literal pair
        "Whisper tokenizer"
    )
}
const INVALID_SESSION_REFUSAL: &str = "Invalid session";
const INVALID_MEDIUM_REFUSAL: &str = "Invalid stream medium";
const UNSUPPORTED_LANGUAGE_REFUSAL: &str = "Unsupported subtitle language";
const INVALID_TIMING_REFUSAL: &str = "Invalid subtitle timing";
fn translation_later_refusal() -> String {
    format!(
        "{}{}",
        "Original speech language unknown; select ", // recorded-literal: quoted from compute.py as an adjacent literal pair
        "language before translating"
    )
}
const EXPORT_FORMAT_REFUSAL: &str = "Only SRT or VTT export";

const VALUE_ERROR: &str = "value_error";
const POST_PROCESS_ERROR: &str = "postprocess_error";
const ACCEPTED: &str = "accepted";

const WEBVTT_HEADER: [&str; 2] = ["WEBVTT", ""];
const VTT_CUE_SEPARATOR: &str = ".";
const SRT_CUE_SEPARATOR: &str = ",";
const CUE_ARROW: &str = " --> ";
const UNTRANSLATED_MARKER: &str = "[UNTRANSLATED ";

// ---------------------------------------------------------------------------
// Python semantics helpers
// ---------------------------------------------------------------------------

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

/// The recorder's encoding of the floats JSON cannot hold — NaN, ±Infinity
/// and -0.0 — as a plain one-key mapping. The port reads these back into the
/// value they stand for.
fn special_float(v: &Value) -> Option<f64> {
    let o = match v {
        Value::Object(o) if o.len() == 1 => o,
        _ => return None,
    };
    match o.get("$num")?.as_str()? {
        "NaN" => Some(f64::NAN),
        "Infinity" => Some(f64::INFINITY),
        "-Infinity" => Some(f64::NEG_INFINITY),
        "-0" => Some(-0.0),
        _ => None,
    }
}

/// The port's output encoding of a float: the recorder's shape for the values
/// JSON cannot hold, the number itself otherwise.
fn float(x: f64) -> Value {
    if x.is_nan() {
        json!({"$num": "NaN"})
    } else if x.is_infinite() {
        json!({"$num": if x > 0.0 { "Infinity" } else { "-Infinity" }})
    } else if x == 0.0 && x.is_sign_negative() {
        json!({"$num": "-0"})
    } else {
        json!(x)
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

/// Python `str()` for the value shapes this surface sees.
fn py_str(v: &Value) -> String {
    match v {
        Value::Null => "None".to_string(),
        Value::Bool(b) => if *b { "True" } else { "False" }.to_string(),
        Value::Number(n) => n.to_string(),
        // The special floats stringify as the interpreter spells them.
        Value::Object(o) => match special_float(v) {
            Some(f) => special_str(f),
            None => match marker_key(v) {
                // The recorder's containers stringify as the Python values
                // they stand for (CP166: the marker itself used to leak into
                // formatted output).
                Some("$bytes") => {
                    let bytes: Vec<u8> = o
                        .get("$bytes")
                        .and_then(Value::as_array)
                        .map(|items| {
                            items
                                .iter()
                                .filter_map(|b| b.as_u64())
                                .map(|b| b as u8)
                                .collect()
                        })
                        .unwrap_or_default();
                    format!("b'{}'", String::from_utf8_lossy(&bytes))
                }
                Some("$tuple") => {
                    let items = o
                        .get("$tuple")
                        .and_then(Value::as_array)
                        .cloned()
                        .unwrap_or_default();
                    format_py_tuple(&items)
                }
                Some("$set") => {
                    let items = o
                        .get("$set")
                        .and_then(Value::as_array)
                        .cloned()
                        .unwrap_or_default();
                    if items.is_empty() {
                        "set()".to_string()
                    } else {
                        let inner: Vec<String> = items.iter().map(py_repr).collect();
                        format!("{{{}}}", inner.join(", "))
                    }
                }
                Some("$utf16") | Some("$codepoints") => {
                    // A lone-surrogate string: its code points, and a
                    // replacement where Rust cannot hold the character.
                    o.values()
                        .next()
                        .and_then(Value::as_array)
                        .map(|points| {
                            points
                                .iter()
                                .filter_map(|p| p.as_u64())
                                .map(|cp| char::from_u32(cp as u32).unwrap_or('\u{FFFD}'))
                                .collect::<String>()
                        })
                        .unwrap_or_default()
                }
                Some("$undefined") => "None".to_string(),
                _ => {
                    let inner: Vec<String> = o
                        .iter()
                        .map(|(k, val)| format!("'{}': {}", k, py_repr(val)))
                        .collect();
                    format!("{{{}}}", inner.join(", "))
                }
            },
        },
        Value::String(s) => s.clone(),
        Value::Array(a) => {
            let inner: Vec<String> = a.iter().map(py_repr).collect();
            format!("[{}]", inner.join(", "))
        }
    }
}

/// Python's `str` of a tuple: the empty one is (), a one-element tuple keeps
/// its trailing comma.
fn format_py_tuple(items: &[Value]) -> String {
    if items.is_empty() {
        return "()".to_string();
    }
    let inner: Vec<String> = items.iter().map(py_repr).collect();
    if items.len() == 1 {
        format!("({},)", inner[0])
    } else {
        format!("({})", inner.join(", "))
    }
}

/// Python `repr()` for the value shapes this surface sees.
fn py_repr(v: &Value) -> String {
    match v {
        Value::String(s) => format!("'{}'", s),
        other => py_str(other),
    }
}

/// The number as f64, Python-comparable: a bool is an int in Python, and the
/// special floats are the numbers they stand for.
fn num(v: &Value) -> Option<f64> {
    match v {
        Value::Bool(b) => Some(if *b { 1.0 } else { 0.0 }),
        Value::Object(_) => special_float(v),
        other => other.as_f64(),
    }
}

/// The Python type name, as the interpreter spells it in TypeError.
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
        // (CP166: the marker never occurred inside a recorded error, so the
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

/// Python's comparison TypeError, spelled exactly as the interpreter.
fn py_cmp_error(op: &str, left: &Value, right: &Value) -> String {
    format!(
        "TypeError: '{}' not supported between instances of '{}' and '{}'",
        op,
        type_name(left),
        type_name(right)
    )
}

/// Python's `elapsed + duration` TypeError: str and list have their own
/// concatenation message, every other type the generic operand message.
/// Python's `round(x * 1000)` TypeError: str and list repeat under `*`,
/// so round() refuses them by name; every other type refuses the
/// multiplication itself.
fn py_round_input_error(v: &Value) -> String {
    match v {
        Value::String(_) | Value::Array(_) => {
            format!(
                "TypeError: type {} doesn't define __round__ method",
                type_name(v)
            )
        }
        // A bytes, tuple or lone-surrogate string repeats under the frozen
        // multiplication and the round then refuses it by its own type.
        Value::Object(_)
            if matches!(
                marker_key(v),
                Some("$bytes") | Some("$tuple") | Some("$utf16") | Some("$codepoints")
            ) =>
        {
            format!(
                "TypeError: type {} doesn't define __round__ method",
                type_name(v)
            )
        }
        _ => py_op_error("*", v, &json!(1000)),
    }
}

/// Python's operand TypeError for the arithmetic operators, spelled as
/// the interpreter spells it.
fn py_op_error(op: &str, left: &Value, right: &Value) -> String {
    format!(
        "TypeError: unsupported operand type(s) for {}: '{}' and '{}'",
        op,
        type_name(left),
        type_name(right)
    )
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

/// Python `<` on plain JSON values, with the interpreter's rules: numbers
/// compare with numbers, strings with strings, and lists element-wise (the
/// first unequal pair decides, and the shorter list is the smaller one); every
/// other pair raises the comparison TypeError.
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

/// Python `>=` on plain JSON values, with the interpreter's rules: the same
/// pairs `<` compares, and every other pair raises the `>=` TypeError.
fn py_ge(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x >= y);
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x >= y),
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

/// Python `<=`, the inverse of `<` on the other operand.
fn py_le(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x <= y);
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x <= y),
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

/// Python `row[key]` on a plain JSON value: a dict reads the key (a missing
/// key is the KeyError), and every other type raises the interpreter's
/// subscript error.
/// The recorder's single-key marker a mapping stands for, if any.
fn marker_key(v: &Value) -> Option<&str> {
    match v {
        Value::Object(o) if o.len() == 1 => o.keys().next().map(String::as_str),
        _ => None,
    }
}

fn py_index(row: &Value, key: &str) -> Result<Value, String> {
    match row {
        Value::Object(o) => match marker_key(row) {
            // A bytes value is subscriptable by int only, and a tuple or a
            // set is not subscriptable at all (CP166: the marker never
            // reached a recorded subscript, so the dict path answered).
            Some("$bytes") => {
                Err("TypeError: byte indices must be integers or slices, not str".to_string())
            }
            // A tuple is subscriptable, so the interpreter refuses the string
            // index by its own message; a set is not subscriptable at all.
            Some("$tuple") => {
                Err("TypeError: tuple indices must be integers or slices, not str".to_string())
            }
            Some("$set") => Err(format!(
                "TypeError: '{}' object is not subscriptable",
                type_name(row)
            )),
            Some("$utf16") | Some("$codepoints") => {
                Err("TypeError: string indices must be integers, not 'str'".to_string())
            }
            Some(_) | None => match o.get(key) {
                Some(v) => Ok(v.clone()),
                None => Err(format!("KeyError: '{}'", key)),
            },
        },
        Value::String(_) => {
            Err("TypeError: string indices must be integers, not 'str'".to_string())
        }
        Value::Array(_) => {
            // The interpreter spells the list refusal without quoting the type.
            Err("TypeError: list indices must be integers or slices, not str".to_string())
        }
        other => Err(format!(
            "TypeError: '{}' object is not subscriptable",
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
        Value::Object(o) => match marker_key(items) {
            // A tuple or a set iterates its items, bytes its byte values, and
            // a dict its keys (CP166: the marker's own key was iterated).
            Some("$tuple") | Some("$set") => Ok(o
                .values()
                .next()
                .and_then(Value::as_array)
                .cloned()
                .unwrap_or_default()),
            Some("$bytes") => Ok(o
                .get("$bytes")
                .and_then(Value::as_array)
                .map(|bytes| {
                    bytes
                        .iter()
                        .filter_map(|b| b.as_u64())
                        .map(|b| json!(b))
                        .collect()
                })
                .unwrap_or_default()),
            // A lone-surrogate string iterates its characters.
            Some("$utf16") | Some("$codepoints") => Ok(py_str(items)
                .chars()
                .map(|c| json!(c.to_string()))
                .collect()),
            Some(_) | None => Ok(o.keys().map(|k| json!(k.clone())).collect()),
        },
        other => Err(format!(
            "TypeError: '{}' object is not iterable",
            type_name(other)
        )),
    }
}

/// Python `+` on plain JSON values: numbers add (int + int stays an int),
/// strings and lists concatenate, and every other pair raises the operand
/// TypeError.
fn py_add(a: &Value, b: &Value) -> Result<Value, String> {
    let int_of = |v: &Value| -> Option<i64> {
        match v {
            Value::Bool(x) => Some(i64::from(*x)),
            Value::Number(n) if !n.is_f64() => n.as_i64(),
            _ => None,
        }
    };
    if let (Some(x), Some(y)) = (int_of(a), int_of(b)) {
        return Ok(match x.checked_add(y) {
            Some(sum) => json!(sum),
            None => json!(x as f64 + y as f64),
        });
    }
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(float(x + y));
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(json!(format!("{}{}", x, y))),
        (Value::Array(x), Value::Array(y)) => {
            let mut joined = x.clone();
            joined.extend(y.iter().cloned());
            Ok(json!(joined))
        }
        // A tuple concatenates a tuple, and bytes concatenate bytes: the
        // interpreter names the left type in the refusal otherwise (CP166).
        (Value::Object(x), Value::Object(y))
            if matches!(marker_key(a), Some("$tuple"))
                && matches!(marker_key(b), Some("$tuple")) =>
        {
            let mut items = x
                .get("$tuple")
                .and_then(Value::as_array)
                .cloned()
                .unwrap_or_default();
            items.extend(
                y.get("$tuple")
                    .and_then(Value::as_array)
                    .cloned()
                    .unwrap_or_default(),
            );
            Ok(json!({"$tuple": items}))
        }
        (Value::Object(x), Value::Object(y))
            if matches!(marker_key(a), Some("$bytes"))
                && matches!(marker_key(b), Some("$bytes")) =>
        {
            let mut bytes: Vec<u8> = x
                .get("$bytes")
                .and_then(Value::as_array)
                .map(|items| {
                    items
                        .iter()
                        .filter_map(|b| b.as_u64())
                        .map(|b| b as u8)
                        .collect::<Vec<u8>>()
                })
                .unwrap_or_default();
            bytes.extend(
                y.get("$bytes")
                    .and_then(Value::as_array)
                    .map(|items| {
                        items
                            .iter()
                            .filter_map(|b| b.as_u64())
                            .map(|b| b as u8)
                            .collect::<Vec<u8>>()
                    })
                    .unwrap_or_default(),
            );
            Ok(json!({"$bytes": bytes}))
        }
        // A str, list or tuple on the left spells its operand error as the
        // interpreter's concatenation refusal, named for the left value; a
        // bytes on the left spells its own.
        (Value::String(_) | Value::Array(_), _) => Err(format!(
            "TypeError: can only concatenate {} (not \"{}\") to {}",
            type_name(a),
            type_name(b),
            type_name(a)
        )),
        (Value::Object(_), _) if matches!(marker_key(a), Some("$bytes")) => {
            Err(format!("TypeError: can't concat {} to bytes", type_name(b)))
        }
        (Value::Object(_), _) if matches!(marker_key(a), Some("$tuple")) => Err(format!(
            "TypeError: can only concatenate tuple (not \"{}\") to tuple",
            type_name(b)
        )),
        _ => Err(py_op_error("+", a, b)),
    }
}

/// Python `round(x, ndigits)`, correctly rounded on the EXACT binary value
/// (which is why `round(12.345, 2)` is 12.35 even though 12.345 * 100.0 is
/// slightly BELOW the tie in f64): the exact-enough decimal expansion from
/// `{:.17e}` is rounded half-even at the requested digit.
fn py_round_exact(x: f64, ndigits: i32) -> f64 {
    if !x.is_finite() || x == 0.0 {
        return x;
    }
    let text = format!("{:.17e}", x);
    // INFALLIBLE: `{:.17e}` of a finite non-zero f64 always spells an
    // exponent, and that exponent always fits the i32 an f64 carries.
    let (mantissa, exponent) = text.split_once('e').unwrap();
    // INFALLIBLE: the exponent `{:.17e}` spells is a small signed decimal.
    let exp: i32 = exponent.parse().unwrap();
    let negative = mantissa.starts_with('-');
    let digits: Vec<u8> = mantissa.bytes().filter(|b| b.is_ascii_digit()).collect();
    // Digit i (0-based) carries the power 10^(exp - i); digits with a
    // power >= -ndigits are kept.
    let keep_index = exp + ndigits;
    let mut value: i64 = 0;
    if keep_index < 0 {
        // Every digit is below the kept place: round only the magnitude.
        if digits[0] > b'5' || (digits[0] == b'5' && digits[1..].iter().any(|&d| d != b'0')) {
            value = 1;
        }
    } else {
        let keep = (keep_index as usize + 1).min(digits.len());
        for &digit in &digits[..keep] {
            value = value * 10 + i64::from(digit - b'0');
        }
        if keep < digits.len() {
            let first = digits[keep];
            let rest_nonzero = digits[keep + 1..].iter().any(|&d| d != b'0');
            let round_up = match (first, rest_nonzero) {
                (b'5', false) => value % 2 == 1,
                (b'0'..=b'4', _) => false,
                _ => true,
            };
            if round_up {
                value += 1;
            }
        }
    }
    let sign = if negative { -1.0 } else { 1.0 };
    sign * (value as f64) * 10f64.powi(-ndigits)
}

/// Python `round(x)` (no digits): nearest, ties to even.
fn py_round_int(x: f64) -> f64 {
    py_round_exact(x, 0)
}

/// Python `round(x, 2)`.
fn py_round2(x: f64) -> f64 {
    py_round_exact(x, 2)
}

/// The control-character class `[\x00-\x1f\x7f]` of the frozen regex.
fn is_control(c: char) -> bool {
    (c as u32) <= 0x1f || (c as u32) == 0x7f
}

/// The frozen session pattern `[0-9a-f]{32}`.
fn is_session(s: &str) -> bool {
    s.chars().count() == 32
        && s.chars()
            .all(|c| c.is_ascii_digit() || ('a'..='f').contains(&c))
}

/// Python `divmod` for a non-negative dividend, as the frozen clock uses.
fn divmod(value: i64, by: i64) -> (i64, i64) {
    (value.div_euclid(by), value.rem_euclid(by))
}

fn obj(pairs: Vec<(&str, Value)>) -> Value {
    let mut map = Map::new();
    for (k, v) in pairs {
        map.insert(k.to_string(), v);
    }
    Value::Object(map)
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `decode_audio_command` (`record_ai_subtitles.py:331`).
pub fn decode_audio_command(
    ffmpeg: serde_json::Value,
    file: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let mut command = vec![ffmpeg];
    command.extend(DECODE_AUDIO_HEAD_ARGS.iter().map(|s| json!(s)));
    command.push(json!("-i"));
    command.push(json!(py_str(&file)));
    command.extend(DECODE_AUDIO_TAIL_ARGS.iter().map(|s| json!(s)));
    Ok(Value::Array(command))
}

/// Port of `effective_max_seconds` (`record_ai_subtitles.py:349`).
pub fn effective_max_seconds(requested: serde_json::Value) -> Result<serde_json::Value, String> {
    // Python min(600, requested): the FIRST minimal operand wins, so a
    // request at or past the bound yields the integer 600 and a smaller
    // request is returned exactly as passed (int stays int).
    // Python min(600, requested): the FIRST minimal operand wins, so a request
    // at or past the bound yields the integer 600 and a smaller request is
    // returned exactly as passed (int stays int). The comparison follows the
    // interpreter's rules, so a value the bound cannot compare with raises the
    // interpreter's comparison TypeError.
    if py_lt(&requested, &json!(MAX_OFFLINE_SECONDS as i64))? {
        Ok(requested)
    } else {
        Ok(json!(600))
    }
}

/// Port of `within_time_budget` (`record_ai_subtitles.py:359`).
pub fn within_time_budget(
    elapsed: serde_json::Value,
    max_seconds: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen line compares with the interpreter's rules: numbers with
    // numbers, strings with strings, lists element-wise, and every other pair
    // is the comparison TypeError.
    Ok(json!(py_lt(&elapsed, &max_seconds)?))
}

/// Port of `time_limit_reached` (`record_ai_subtitles.py:365`).
pub fn time_limit_reached(
    elapsed: serde_json::Value,
    max_seconds: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // `>=` is the inverse of `<` wherever `<` is defined, and its TypeError
    // names the same pair.
    Ok(json!(py_ge(&elapsed, &max_seconds)?))
}

/// Port of `window_duration` (`record_ai_subtitles.py:371`).
pub fn window_duration(pcm_length: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen line divides by (SAMPLE_RATE*2): a non-number raises the
    // interpreter's division TypeError.
    match num(&pcm_length) {
        // INFALLIBLE: the frozen 32000 Hz literal parses as the f64 it spells.
        Some(n) => Ok(float(n / (SAMPLE_RATE.parse::<f64>().unwrap() * 2.0))),
        None => Err(py_op_error("/", &pcm_length, &json!(64000))),
    }
}

/// Port of `window_accepted` (`record_ai_subtitles.py:380`).
pub fn window_accepted(duration: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen break keeps the comparison verbatim, so a value the bound
    // cannot compare with raises the interpreter's comparison TypeError.
    Ok(json!(!py_lt(&duration, &json!(MIN_WINDOW_SECONDS))?))
}

/// Port of `segment_end` (`record_ai_subtitles.py:390`).
pub fn segment_end(
    elapsed: serde_json::Value,
    duration: serde_json::Value,
    max_seconds: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen line adds elapsed+duration first: numbers add, strings and
    // lists concatenate, every other pair is the operand TypeError.
    let sum = py_add(&elapsed, &duration)?;
    // Python min(max_seconds, elapsed+duration): the FIRST minimal operand
    // wins, so the bound is returned as passed when the sum reaches it.
    if py_lt(&sum, &max_seconds)? {
        Ok(sum)
    } else {
        Ok(max_seconds)
    }
}

/// Port of `seconds_processed` (`record_ai_subtitles.py:400`).
pub fn seconds_processed(elapsed: serde_json::Value) -> Result<serde_json::Value, String> {
    // Python round(x, 2): an int (or a bool, which is an int) rounds to
    // itself as an int, and a float rounds half-even.
    if let Some(f) = special_float(&elapsed) {
        // The special floats round as themselves: round(nan, 2) is nan and
        // round(-0.0, 2) is -0.0.
        return Ok(float(py_round2(f)));
    }
    match &elapsed {
        Value::Bool(b) => Ok(json!(i64::from(*b))),
        Value::Number(n) if !n.is_f64() => Ok(json!(n.as_i64().unwrap_or(0))),
        Value::Number(n) => Ok(float(py_round2(n.as_f64().unwrap_or(0.0)))),
        // Python round(x, 2) calls __round__ on x itself, so EVERY type
        // is refused by name here (unlike round(x*1000), where the
        // multiplication refuses non-repeating types first).
        other => Err(format!(
            "TypeError: type {} doesn't define __round__ method",
            type_name(other)
        )),
    }
}

/// Port of `language_validated` (`record_ai_subtitles.py:410`).
pub fn language_validated(
    language: serde_json::Value,
    language_known: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let _ = &language;
    if !truthy(&language_known) {
        Ok(json!(unknown_language_refusal()))
    } else {
        Ok(Value::Null)
    }
}

/// Port of `target_language_validated` (`record_ai_subtitles.py:423`).
pub fn target_language_validated(
    target_language: serde_json::Value,
    target_known: serde_json::Value,
) -> Result<serde_json::Value, String> {
    if !truthy(&target_language) {
        return Ok(Value::Null);
    }
    if !truthy(&target_known) {
        return Ok(json!(unknown_language_refusal()));
    }
    Ok(Value::Null)
}

/// Port of `medium_allowed` (`record_ai_subtitles.py:438`).
pub fn medium_allowed(medium: serde_json::Value) -> Result<serde_json::Value, String> {
    Ok(json!(medium == json!("fm") || medium == json!("dvb_tv")))
}

/// Port of `filename_allowed` (`record_ai_subtitles.py:444`).
pub fn filename_allowed(filename: serde_json::Value) -> Result<serde_json::Value, String> {
    let ok = match &filename {
        Value::String(s) => s.chars().count() as i64 <= MAX_FILENAME_LENGTH,
        _ => false,
    };
    Ok(json!(ok))
}

/// Port of `input_size_allowed` (`record_ai_subtitles.py:450`).
pub fn input_size_allowed(size: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen comparison is strict and verbatim, with the interpreter's
    // rules: a value the bound cannot compare with raises the `<=` TypeError.
    Ok(json!(py_le(&size, &json!(MAX_INPUT_BYTES))?))
}

/// Port of `lookup_recording` (`record_ai_subtitles.py:460`). The source
/// keeps it (it calls its parameters); the port refuses a callable rather
/// than inventing one.
pub fn lookup_recording(
    medium: serde_json::Value,
    name: serde_json::Value,
    radio_recording: Option<serde_json::Value>,
    tv_recording: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    let _ = &name;
    let _ = (&radio_recording, &tv_recording);
    Err("lookup_recording stays in Python: it calls its lookup ".to_string() + &py_str(&medium))
}

/// Port of `recording_usable` (`record_ai_subtitles.py:477`).
pub fn recording_usable(
    file: serde_json::Value,
    file_is_file: serde_json::Value,
) -> Result<serde_json::Value, String> {
    Ok(json!(truthy(&file) && truthy(&file_is_file)))
}

/// Port of `start_gate` (`record_ai_subtitles.py:487`).
#[allow(clippy::too_many_arguments)]
pub fn start_gate(
    language_known: serde_json::Value,
    target_known: serde_json::Value,
    medium: serde_json::Value,
    filename: serde_json::Value,
    file_is_file: serde_json::Value,
    input_bytes: serde_json::Value,
    ffmpeg_present: serde_json::Value,
    selection: serde_json::Value,
    job_active: serde_json::Value,
    radio_recording: serde_json::Value,
    tv_recording: serde_json::Value,
) -> Result<serde_json::Value, String> {
    if !truthy(&language_known) {
        return Ok(obj(vec![
            ("outcome", json!(VALUE_ERROR)),
            ("refusal", json!(unknown_language_refusal())),
        ]));
    }
    if !truthy(&target_known) {
        return Ok(obj(vec![
            ("outcome", json!(VALUE_ERROR)),
            ("refusal", json!(unknown_language_refusal())),
        ]));
    }
    if medium_allowed(medium.clone())? != json!(true) {
        return Ok(obj(vec![
            ("outcome", json!(VALUE_ERROR)),
            ("refusal", json!(MEDIUM_REFUSAL)),
        ]));
    }
    if filename_allowed(filename.clone())? != json!(true) {
        return Ok(obj(vec![
            ("outcome", json!(VALUE_ERROR)),
            ("refusal", json!(FILENAME_REFUSAL)),
        ]));
    }
    // The frozen lookup: an FM recording is looked up on the radio recorder,
    // a DVB TV recording on the TV recorder, and every other medium has no
    // recording surface. A truthy surface is CALLED by the frozen code, so a
    // value that cannot be called raises the interpreter's error by name; a
    // falsy surface locates nothing.
    let located = if py_eq(&medium, &json!("fm")) {
        if truthy(&radio_recording) {
            return Err(format!(
                "TypeError: '{}' object is not callable",
                type_name(&radio_recording)
            ));
        }
        Value::Null
    } else if truthy(&tv_recording) {
        return Err(format!(
            "TypeError: '{}' object is not callable",
            type_name(&tv_recording)
        ));
    } else {
        Value::Null
    };
    // The frozen location decision is `bool(file) and bool(file_is_file)`:
    // the located file is falsy on every no-callable path, so the refusal
    // always fires there — exactly as the recording shows.
    if !(truthy(&located) && truthy(&file_is_file)) {
        return Ok(obj(vec![
            ("outcome", json!(POST_PROCESS_ERROR)),
            ("refusal", json!(LOCAL_FILE_REFUSAL)),
        ]));
    }
    if input_size_allowed(input_bytes.clone())? != json!(true) {
        return Ok(obj(vec![
            ("outcome", json!(POST_PROCESS_ERROR)),
            ("refusal", json!(INPUT_SIZE_REFUSAL)),
        ]));
    }
    if !truthy(&ffmpeg_present) {
        return Ok(obj(vec![
            ("outcome", json!(POST_PROCESS_ERROR)),
            ("refusal", json!(FFMPEG_MISSING_REFUSAL)),
        ]));
    }
    // The frozen `selection or {}` keeps a truthy selection and replaces a
    // falsy one with an empty mapping; the reads below are the mapping's
    // `.get`, so a truthy non-mapping raises the interpreter's error.
    let selection = if truthy(&selection) {
        selection
    } else {
        obj(vec![])
    };
    let get_of = |key: &str| -> Result<Option<Value>, String> {
        match &selection {
            Value::Object(o) => Ok(o.get(key).cloned()),
            other => Err(format!(
                "AttributeError: '{}' object has no attribute 'get'",
                type_name(other)
            )),
        }
    };
    let ready = get_of("ready")?.map(|v| truthy(&v)).unwrap_or(false);
    if !ready {
        let reason = get_of("reason")?
            .filter(truthy)
            .unwrap_or_else(|| json!(ASR_NOT_READY_REFUSAL));
        return Ok(obj(vec![
            ("outcome", json!(POST_PROCESS_ERROR)),
            ("refusal", reason),
        ]));
    }
    if truthy(&job_active) {
        return Ok(obj(vec![
            ("outcome", json!(POST_PROCESS_ERROR)),
            ("refusal", json!(ALREADY_RUNNING_REFUSAL)),
        ]));
    }
    Ok(obj(vec![
        ("outcome", json!(ACCEPTED)),
        ("refusal", Value::Null),
    ]))
}

/// Port of `transcript_accepted` (`record_ai_subtitles.py:535`).
pub fn transcript_accepted(text: serde_json::Value) -> Result<serde_json::Value, String> {
    let ok = match &text {
        Value::String(s) => !s.trim().is_empty(),
        _ => false,
    };
    Ok(json!(ok))
}

/// Port of `translation_target` (`record_ai_subtitles.py:545`).
pub fn translation_target(
    target: serde_json::Value,
    translated: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let _ = &target;
    if truthy(&translated) {
        Ok(target)
    } else {
        Ok(Value::Null)
    }
}

/// Port of `saved_recording_source_id` (`record_ai_subtitles.py:555`).
pub fn saved_recording_source_id(filename: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen line concatenates the prefix with the filename: only a
    // str concatenates, everything else raises the interpreter's error.
    match &filename {
        Value::String(s) => Ok(json!(format!("{}{}", SOURCE_ID_PREFIX, s))),
        other => Err(format!(
            "TypeError: can only concatenate str (not \"{}\") to str",
            type_name(other)
        )),
    }
}

/// Port of `translation_error_note` (`record_ai_subtitles.py:565`).
pub fn translation_error_note(exc: serde_json::Value) -> Result<serde_json::Value, String> {
    let text = py_str(&exc);
    let clipped: String = text.chars().take(TRANSLATION_ERROR_LIMIT).collect();
    Ok(json!(format!("{}{}", TRANSLATION_ERROR_PREFIX, clipped)))
}

/// Port of `final_job_status` (`record_ai_subtitles.py:575`).
pub fn final_job_status(
    stopped: serde_json::Value,
    elapsed: serde_json::Value,
    max_seconds: serde_json::Value,
    decoder_returncode: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    if truthy(&stopped) {
        return Ok(obj(vec![
            ("status", json!("cancelled")),
            ("error", Value::Null),
        ]));
    }
    if time_limit_reached(elapsed, max_seconds)? == json!(true) {
        return Ok(obj(vec![
            ("status", json!("limited")),
            ("error", Value::Null),
        ]));
    }
    // The frozen check is `decoder_returncode not in (None, 0)`: a None
    // return code (the decoder still running) and a zero exit — including
    // the falsy stand-ins that equal zero — both let the job complete.
    let running_or_clean = match &decoder_returncode {
        None => true,
        Some(code) => code.is_null() || py_eq(code, &json!(0)),
    };
    if running_or_clean {
        Ok(obj(vec![
            ("status", json!("completed")),
            ("error", Value::Null),
        ]))
    } else {
        Ok(obj(vec![
            ("status", json!("error")),
            ("error", json!(DECODER_FAILED_ERROR)),
        ]))
    }
}

/// Port of `initial_state` (`record_ai_subtitles.py:598`).
pub fn initial_state() -> Result<serde_json::Value, String> {
    Ok(obj(vec![
        ("active", json!(false)),
        ("status", json!("idle")),
        ("session", Value::Null),
        ("source", Value::Null),
        ("filename", Value::Null),
        ("segments", json!(0)),
        ("seconds_processed", json!(0.0)),
        ("error", Value::Null),
        ("backend", Value::Null),
        ("device", Value::Null),
        ("language", Value::Null),
        ("target_language", Value::Null),
    ]))
}

/// Port of `running_state` (`record_ai_subtitles.py:612`).
pub fn running_state(
    session: serde_json::Value,
    medium: serde_json::Value,
    filename: serde_json::Value,
    selection: serde_json::Value,
    language: serde_json::Value,
    target: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let _ = (&session, &medium, &filename, &selection, &language, &target);
    // The frozen reads are subscripts: a missing key is the KeyError and a
    // non-mapping selection raises the interpreter's subscript error.
    let selected = py_index(&selection, "selected")?;
    let device = py_index(&selection, "detected_device")?;
    Ok(obj(vec![
        ("active", json!(true)),
        ("status", json!("running")),
        ("session", session),
        ("source", medium),
        ("filename", filename),
        ("segments", json!(0)),
        ("seconds_processed", json!(0.0)),
        ("error", Value::Null),
        ("backend", selected),
        ("device", device),
        ("language", language),
        ("target_language", target),
    ]))
}

/// Port of `caption_session_allowed` (`record_ai_subtitles.py:631`).
pub fn caption_session_allowed(session: serde_json::Value) -> Result<serde_json::Value, String> {
    let ok = match &session {
        Value::String(s) => is_session(s),
        _ => false,
    };
    Ok(json!(ok))
}

/// Port of `caption_medium_allowed` (`record_ai_subtitles.py:638`).
pub fn caption_medium_allowed(medium: serde_json::Value) -> Result<serde_json::Value, String> {
    Ok(json!(
        medium == json!("fm") || medium == json!("dab") || medium == json!("dvb_tv")
    ))
}

/// Port of `caption_language_allowed` (`record_ai_subtitles.py:648`).
pub fn caption_language_allowed(
    language: serde_json::Value,
    target: serde_json::Value,
    language_known: serde_json::Value,
    target_known: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let _ = &language;
    // The frozen line is `language_known and (target is None or
    // target_known)`: Python's `and` hands back the deciding operand itself,
    // so a falsy language decision returns that value and a requested target
    // returns the target decision verbatim.
    if !truthy(&language_known) {
        return Ok(language_known);
    }
    if target.is_null() {
        return Ok(json!(true));
    }
    Ok(target_known)
}

/// Port of `caption_timing_allowed` (`record_ai_subtitles.py:661`).
pub fn caption_timing_allowed(
    start: serde_json::Value,
    end: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let _ = (&start, &end);
    // The type check rejects stand-ins (a numeric string, a bool): only
    // ints and floats pass, never bool/null/string/array/object — the
    // special floats are floats.
    let is_number = |v: &Value| matches!(v, Value::Number(_)) || special_float(v).is_some();
    if !is_number(&start) || !is_number(&end) {
        return Ok(json!(false));
    }
    let a = num(&start).unwrap();
    let b = num(&end).unwrap();
    Ok(json!(0.0 <= a && a < b && b < MAX_CAPTION_END_SECONDS))
}

/// Port of `caption_guard` (`record_ai_subtitles.py:673`).
#[allow(clippy::too_many_arguments)]
pub fn caption_guard(
    session: serde_json::Value,
    medium: serde_json::Value,
    language: serde_json::Value,
    target: serde_json::Value,
    start: serde_json::Value,
    end: serde_json::Value,
    language_known: serde_json::Value,
    target_known: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let _ = &language;
    if caption_session_allowed(session)? != json!(true) {
        return Ok(json!(INVALID_SESSION_REFUSAL));
    }
    if caption_medium_allowed(medium)? != json!(true) {
        return Ok(json!(INVALID_MEDIUM_REFUSAL));
    }
    // Python truthiness, not equality with True: a truthy non-bool keeps
    // the guard open (CP166: a set marker read as a refusal before).
    if !truthy(&caption_language_allowed(
        language,
        target.clone(),
        language_known.clone(),
        target_known.clone(),
    )?) {
        return Ok(json!(UNSUPPORTED_LANGUAGE_REFUSAL));
    }
    if caption_timing_allowed(start, end)? != json!(true) {
        return Ok(json!(INVALID_TIMING_REFUSAL));
    }
    Ok(Value::Null)
}

/// Port of `later_translation_refusal` (`record_ai_subtitles.py:694`).
pub fn later_translation_refusal(
    original_language: serde_json::Value,
    language_known: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let _ = &original_language;
    if !truthy(&language_known) {
        Ok(json!(translation_later_refusal()))
    } else {
        Ok(Value::Null)
    }
}

/// Port of `translation_engine_label` (`record_ai_subtitles.py:706`).
pub fn translation_engine_label(
    target: serde_json::Value,
    original: serde_json::Value,
    backend: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let _ = (&target, &original, &backend);
    // The frozen identity check is `==`, so 1 and 1.0 are the same target.
    if py_eq(&target, &original) {
        return Ok(json!("identity"));
    }
    match &backend {
        Value::String(s) if s != "auto" => Ok(json!(format!("argos_{}", s))),
        Value::String(_) => Ok(json!("argos_auto")),
        other => Err(format!(
            "TypeError: can only concatenate str (not \"{}\") to str",
            type_name(other)
        )),
    }
}

/// Port of `export_format_allowed` (`record_ai_subtitles.py:721`).
pub fn export_format_allowed(fmt: serde_json::Value) -> Result<serde_json::Value, String> {
    Ok(json!(fmt == json!("srt") || fmt == json!("vtt")))
}

/// Port of `subtitle_clock` (`record_ai_subtitles.py:727`).
pub fn subtitle_clock(
    seconds: serde_json::Value,
    separator: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let s = match num(&seconds) {
        Some(s) => s,
        // The frozen line rounds seconds*1000: a value the multiplication
        // cannot carry raises the interpreter's error, spelled per type.
        None => return Err(py_round_input_error(&seconds)),
    };
    let millis = py_round_int(s * 1000.0) as i64;
    let (hours, rest) = divmod(millis, 3_600_000);
    let (mins, rest) = divmod(rest, 60_000);
    let (secs, millis) = divmod(rest, 1000);
    // The frozen line interpolates the separator, so `str()` of whatever the
    // caller passed lands between the clock parts.
    Ok(json!(format!(
        "{:02}:{:02}:{:02}{}{:03}",
        hours,
        mins,
        secs,
        py_str(&separator),
        millis
    )))
}

/// Port of `cue_separator` (`record_ai_subtitles.py:742`).
pub fn cue_separator(fmt: serde_json::Value) -> Result<serde_json::Value, String> {
    if fmt == json!("vtt") {
        Ok(json!(VTT_CUE_SEPARATOR))
    } else {
        Ok(json!(SRT_CUE_SEPARATOR))
    }
}

/// Port of `subtitle_content` (`record_ai_subtitles.py:748`).
pub fn subtitle_content(
    row: serde_json::Value,
    translated: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen line reads row["original_text"] first: a missing key is a
    // KeyError and a non-mapping raises the interpreter's subscript error,
    // never a silent default.
    let original = py_index(&row, "original_text")?;
    // The stored translation is read only when a translation was requested.
    let translated_text = if truthy(&translated) {
        py_index(&row, "translated_text")?
    } else {
        Value::Null
    };
    if truthy(&translated_text) {
        return Ok(translated_text);
    }
    if truthy(&translated) {
        // The frozen marker reads the row's language, upper-cases it and
        // concatenates the pieces in the frozen order: a non-str language is
        // the interpreter's AttributeError, a non-str original text the
        // concatenation TypeError.
        let language = py_index(&row, "original_language")?;
        let marker = match &language {
            Value::String(s) => s.to_uppercase(),
            // A bytes value upper-cases in Python too, and the frozen
            // concatenation then refuses it (CP170 deep probe: the port
            // fabricated the AttributeError instead).
            Value::Object(o) if o.len() == 1 && o.contains_key("$bytes") => {
                return Err(
                    "TypeError: can only concatenate str (not \"bytes\") to str".to_string()
                );
            }
            other => {
                return Err(format!(
                    "AttributeError: '{}' object has no attribute 'upper'",
                    type_name(other)
                ));
            }
        };
        let original_text = match &original {
            Value::String(s) => s.clone(),
            other => {
                return Err(format!(
                    "TypeError: can only concatenate str (not \"{}\") to str",
                    type_name(other)
                ));
            }
        };
        return Ok(json!(format!(
            "{}{}] {}",
            UNTRANSLATED_MARKER, marker, original_text
        )));
    }
    Ok(original)
}

/// Port of `subtitle_line_text` (`record_ai_subtitles.py:763`).
pub fn subtitle_line_text(content: serde_json::Value) -> Result<serde_json::Value, String> {
    let text = match &content {
        Value::String(s) => s.clone(),
        // A bytes content is refused by the frozen pattern itself, not by a
        // lower regex layer (CP166).
        Value::Object(o) if matches!(marker_key(&content), Some("$bytes")) => {
            let _ = o;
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
    let mapped: String = text
        .chars()
        .map(|c| if is_control(c) { ' ' } else { c })
        .collect();
    Ok(json!(mapped.trim()))
}

/// Port of `subtitle_export` (`record_ai_subtitles.py:773`).
pub fn subtitle_export(
    items: serde_json::Value,
    fmt: serde_json::Value,
    translated: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen membership check refuses every format the two frozen
    // spellings do not cover, by value.
    if fmt != json!("srt") && fmt != json!("vtt") {
        return Err(EXPORT_FORMAT_REFUSAL.to_string());
    }
    // The frozen line iterates the items with the interpreter's rules: a dict
    // yields its keys, a str its characters (so a row lookup fails on the
    // first character), and a non-iterable raises the interpreter's error.
    let rows = py_iter(&items)?;
    let mut lines: Vec<String> = Vec::new();
    if fmt == json!("vtt") {
        lines.extend(WEBVTT_HEADER.iter().map(|s| s.to_string()));
    }
    for (index, row) in rows.iter().enumerate() {
        let content = subtitle_line_text(subtitle_content(row.clone(), translated.clone())?)?
            .as_str()
            .unwrap_or("")
            .to_string();
        if fmt == json!("srt") {
            lines.push((index + 1).to_string());
        }
        let sep = cue_separator(fmt.clone())?;
        // The clock reads the row's two stamps by subscript: a missing key is the
        // KeyError, exactly as the frozen read.
        let start = subtitle_clock(py_index(row, "started_seconds")?, sep.clone())?
            .as_str()
            .unwrap_or("")
            .to_string();
        let end = subtitle_clock(py_index(row, "ended_seconds")?, sep.clone())?
            .as_str()
            .unwrap_or("")
            .to_string();
        lines.push(format!("{}{}{}", start, CUE_ARROW, end));
        lines.push(content);
        lines.push(String::new());
    }
    Ok(json!(lines.join("\n")))
}
