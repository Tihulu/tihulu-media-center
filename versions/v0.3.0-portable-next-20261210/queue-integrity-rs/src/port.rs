//! The Rust port of `queue_integrity.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical strings. The
//! Python semantics that matter here (Python truthiness, Python `and`/`or`
//! short-circuit order, Python comparisons, `max`, floor division and
//! modulo, `int()`/`len()`/iteration/slicing rules, `min`/`max` keeping the
//! winning operand, the recorder's special-float encoding {"$num": NaN|Infinity|-Infinity|-0}
//! via crate::pyconv, and error kinds mapped as "Kind: text" strings that
//! crate::error maps to the right Python exception) are reproduced in the
//! helpers below.

#![forbid(unsafe_code)]

use crate::pyconv::special_float;
use serde_json::{Map, Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from queue_integrity.py)
// ---------------------------------------------------------------------------

#[allow(dead_code)]
const TS_PACKET_BYTES: usize = 188;
#[allow(dead_code)]
const MIN_CLIP_PACKETS: usize = 300;
#[allow(dead_code)]
const MAX_TS_BYTES: usize = 24 * 1024 * 1024;
#[allow(dead_code)]
const DAMAGED_CRITICAL_GAPS: usize = 3;
#[allow(dead_code)]
const DAMAGED_INVALID_PACKETS: usize = 12;
#[allow(dead_code)]
const SEGMENT_QUALITY_KEYS: [&str; 4] = ["invalid", "duplicates", "gaps", "critical_gaps"];

// Regex patterns (exact from Python)
// Note: Rust regex doesn't support look-ahead, so SPELLED_TESTSEITE is implemented manually
// Python uses re.IGNORECASE, so we add (?i) flag
const TEST_PAGE_ONLY_PATTERN: &str = r"(?i)^\s*(?:testseite|t[\s.\-]+e[\s.\-]+s[\s.\-]+t[\s.\-]+s[\s.\-]+e[\s.\-]+i[\s.\-]+t[\s.\-]+e)\s*[:.\-]?\s*$";

/// Check if the text starts with the spelled-out TESTSEITE pattern.
/// Python regex: ^\s*T[\s.\-]+E[\s.\-]+S[\s.\-]+T[\s.\-]+S[\s.\-]+E[\s.\-]+I[\s.\-]+T[\s.\-]+E(?=\s|[,.!?;:\u2013\u2014]|$)[\s,.:;!\?\-\u2013\u2014]*
/// Returns (matched_length, removed_trailing_separators_length) or None if not matched.
fn match_spelled_testseite(text: &str) -> Option<(usize, usize)> {
    let chars: Vec<char> = text.chars().collect();
    let mut i = 0;
    let len = chars.len();

    // Skip leading whitespace
    while i < len && chars[i].is_whitespace() {
        i += 1;
    }
    let start = i;

    // Pattern: T <sep> E <sep> S <sep> T <sep> S <sep> E <sep> I <sep> T <sep> E
    // Where <sep> is one or more of [\s.\-]
    // After final E: look-ahead for boundary (\s|[,.!?;:\u2013\u2014]|$)
    // Then consume trailing [\s,.:;!\?\-\u2013\u2014]*

    let expected_letters = ['T', 'E', 'S', 'T', 'S', 'E', 'I', 'T', 'E'];
    let mut pos = i;

    for (idx, &expected) in expected_letters.iter().enumerate() {
        if pos >= len {
            return None;
        }
        // Case-insensitive match
        if !chars[pos].eq_ignore_ascii_case(&expected) {
            return None;
        }
        pos += 1;

        // If not the last letter, require at least one separator
        if idx < expected_letters.len() - 1 {
            let mut has_sep = false;
            while pos < len {
                let c = chars[pos];
                if c.is_whitespace() || c == '.' || c == '-' {
                    has_sep = true;
                    pos += 1;
                } else {
                    break;
                }
            }
            if !has_sep {
                return None;
            }
        }
    }

    // After final E, check look-ahead boundary
    // Boundary is: whitespace, punctuation [,.!?;:\u2013\u2014], or end of string
    let has_boundary = pos >= len
        || chars[pos].is_whitespace()
        || matches!(
            chars[pos],
            ',' | '.' | '!' | '?' | ';' | ':' | '\u{2013}' | '\u{2014}'
        );

    if !has_boundary {
        return None;
    }

    // Now consume trailing separators: [\s,.:;!\?\-\u2013\u2014]*
    let trailing_start = pos;
    while pos < len {
        let c = chars[pos];
        if c.is_whitespace()
            || matches!(
                c,
                ',' | '.' | ':' | ';' | '!' | '?' | '-' | '\u{2013}' | '\u{2014}'
            )
        {
            pos += 1;
        } else {
            break;
        }
    }

    let matched_len = pos - start;
    let trailing_seps_len = pos - trailing_start;
    Some((matched_len, trailing_seps_len))
}

// ---------------------------------------------------------------------------
// Python semantics helpers
// ---------------------------------------------------------------------------

#[allow(dead_code)]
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
        Value::Object(o) => match special_float(v) {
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
        Value::Object(_) => special_float(v),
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
        Value::Object(_) if special_float(v).is_some() => "float".to_string(),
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
        Value::Object(o) => match special_float(v) {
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
    // Numbers compare across int, float and the special floats: NaN equals
    // nothing, not even itself, and -0.0 equals 0.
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

/// Python `<=` on plain JSON values, with the interpreter's rules.
#[allow(dead_code)]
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

/// Python `>=` on plain JSON values, with the interpreter's rules.
#[allow(dead_code)]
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

/// Python `max(0, x)`: the item that wins the frozen `x > 0` comparison.
#[allow(dead_code)]
fn py_max0(v: &Value) -> Result<Value, String> {
    if py_gt(v, &json!(0))? {
        Ok(v.clone())
    } else {
        Ok(json!(0))
    }
}

/// Python `a / n`: the true division, with the interpreter's operand
/// TypeError for a value it cannot carry and the overflow refusal for an int
/// too large to become a float.
#[allow(dead_code)]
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

/// Python `float(value)`: the interpreter's float() conversion.
fn py_float(v: &Value) -> Result<f64, String> {
    match v {
        Value::Number(n) => n
            .as_f64()
            .ok_or_else(|| "OverflowError: int too large to convert to float".to_string()),
        Value::Bool(b) => Ok(if *b { 1.0 } else { 0.0 }),
        Value::String(s) => s
            .parse::<f64>()
            .map_err(|_| format!("ValueError: could not convert string to float: '{}'", s)),
        Value::Object(_) => special_float(v).ok_or_else(|| {
            format!(
                "TypeError: float() argument must be a string or a real number, not '{}'",
                type_name(v)
            )
        }),
        other => Err(format!(
            "TypeError: float() argument must be a string or a real number, not '{}'",
            type_name(other)
        )),
    }
}

/// Python `int(value)`: the interpreter's int() conversion (truncates toward zero).
#[allow(dead_code)]
fn py_int(v: &Value) -> Result<i64, String> {
    match v {
        Value::Number(n) => {
            if let Some(i) = n.as_i64() {
                Ok(i)
            } else if let Some(f) = n.as_f64() {
                if f.is_nan() || f.is_infinite() {
                    Err("ValueError: cannot convert float NaN to integer".to_string())
                } else {
                    Ok(f.trunc() as i64)
                }
            } else {
                Err("OverflowError: int too large to convert to int".to_string())
            }
        }
        Value::Bool(b) => Ok(if *b { 1 } else { 0 }),
        Value::String(s) => s.parse::<i64>().map_err(|_| {
            format!(
                "ValueError: invalid literal for int() with base 10: '{}'",
                s
            )
        }),
        Value::Object(_) => match special_float(v) {
            Some(f) => {
                if f.is_nan() || f.is_infinite() {
                    Err("ValueError: cannot convert float NaN to integer".to_string())
                } else {
                    Ok(f.trunc() as i64)
                }
            }
            None => Err(format!(
                "TypeError: int() argument must be a string, a bytes-like object or a real number, not '{}'",
                type_name(v)
            )),
        },
        other => Err(format!(
            "TypeError: int() argument must be a string, a bytes-like object or a real number, not '{}'",
            type_name(other)
        )),
    }
}

/// Python `len(x)`: characters for a str, elements for a list, keys for a
/// dict, and the interpreter's refusal for anything else.
#[allow(dead_code)]
fn py_len(v: &Value) -> Result<usize, String> {
    match v {
        Value::String(s) => Ok(s.chars().count()),
        Value::Array(a) => Ok(a.len()),
        Value::Object(o) if special_float(v).is_none() => Ok(o.len()),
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
        Value::Object(o) if special_float(items).is_none() => {
            Ok(o.keys().map(|k| json!(k.clone())).collect())
        }
        other => Err(format!(
            "TypeError: '{}' object is not iterable",
            type_name(other)
        )),
    }
}

/// Python `getattr(obj, attr, default)` for the shapes we see.
#[allow(clippy::collapsible_if)]
fn py_getattr(obj: &Value, attr: &str, default: &Value) -> Value {
    if let Value::Object(o) = obj {
        if let Some(v) = o.get(attr) {
            return v.clone();
        }
    }
    default.clone()
}

/// Python `_number(field, value, default)` helper from the frozen module.
fn py_number(_field: &str, value: &Value, default: f64) -> f64 {
    // The frozen `_number` catches ValueError, TypeError, OverflowError.
    // We try float conversion and fall back to default.
    py_float(value).unwrap_or(default)
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `accepted_whisper_segments` (`queue_integrity.py:229`).
///
/// `source_language` defaults to `"auto"` in the source.
///
/// `detected_probability` defaults to `None` in the source.
///
/// `music_mode` defaults to `False` in the source.
///
/// `speech_priority` defaults to `False` in the source.
pub fn accepted_whisper_segments(
    segments: Value,
    source_language: String,
    detected_probability: Option<Value>,
    music_mode: bool,
    speech_priority: bool,
) -> Result<Value, String> {
    // Python: if source_language == "auto" and detected_probability is not None:
    #[allow(clippy::collapsible_if)]
    if source_language == "auto" {
        if let Some(ref prob) = detected_probability {
            if !prob.is_null() {
                let confidence = py_number("lang", prob, 0.0);
                if confidence < 0.50 {
                    // Return tuple: ([], "uncertain_auto_detect_language")
                    return Ok(
                        json!({"$tuple": [json!([]), json!("uncertain_auto_detect_language")]}),
                    );
                }
            }
        }
    }

    let mut accepted = Vec::new();
    let mut reasons = Vec::new();

    // Iterate over segments (Python: for segment in segments:)
    // Use Python iteration semantics: dict -> keys, str -> chars, list -> items
    let segment_list = py_iter(&segments)?;

    for segment in segment_list {
        // text = str(getattr(segment, "text", "") or "").strip()
        let text_attr = py_getattr(&segment, "text", &json!(""));
        let text_str = if truthy(&text_attr) {
            py_str(&text_attr)
        } else {
            String::new()
        };
        let text = text_str.trim().to_string();

        if text.is_empty() {
            continue;
        }

        let tokens: Vec<&str> = text.split_whitespace().collect();

        // no_speech = _number("no_speech", getattr(segment, "no_speech_prob", 0.), 0.)
        let no_speech = py_number(
            "no_speech",
            &py_getattr(&segment, "no_speech_prob", &json!(0.)),
            0.,
        );
        let logprob = py_number(
            "logprob",
            &py_getattr(&segment, "avg_logprob", &json!(0.)),
            0.,
        );
        let compression = py_number(
            "compression",
            &py_getattr(&segment, "compression_ratio", &json!(0.)),
            0.,
        );
        let start = py_number("start", &py_getattr(&segment, "start", &json!(0.)), 0.);
        let end = py_number("end", &py_getattr(&segment, "end", &json!(start)), start);
        let duration = if end > start { end - start } else { 0.0 };

        let mut reason: Option<&str> = None;

        // confident_mixed_dialogue = (
        //     speech_priority and not music_mode and
        //     len(tokens) >= 4 and duration >= 1.2 and
        //     no_speech < 0.78 and logprob >= -0.38 and
        //     compression <= 2.5)
        let confident_mixed_dialogue = speech_priority
            && !music_mode
            && tokens.len() >= 4
            && duration >= 1.2
            && no_speech < 0.78
            && logprob >= -0.38
            && compression <= 2.5;

        let silence_limit = if music_mode { 0.87 } else { 0.65 };

        // First condition: probable_silence_or_background_audio
        if (no_speech >= silence_limit && !confident_mixed_dialogue)
            || (!music_mode && no_speech >= 0.43 && logprob < -0.35)
        {
            reason = Some("probable_silence_or_background_audio");
        }
        // Second condition: low_ASR_confidence
        else if logprob < -1.0 {
            reason = Some("low_ASR_confidence");
        }
        // Third condition: repetitive_ASR_hallucination
        else if compression > 2.8 {
            reason = Some("repetitive_ASR_hallucination");
        }
        // Fourth condition: unverified_short_phrase
        else if !music_mode
            && tokens.len() <= 3
            && duration < 1.1
            && (no_speech > 0.18 || logprob < -0.40)
            && !(speech_priority && duration >= 0.65 && no_speech < 0.48 && logprob >= -0.18)
        {
            reason = Some("unverified_short_phrase");
        }
        // Fifth condition: unverified_short_numeric_phrase
        else if !music_mode
            && tokens.len() <= 3
            && tokens
                .iter()
                .filter(|t| t.chars().any(|c| c.is_ascii_digit()))
                .count()
                >= 2
            && (no_speech > 0.12 || logprob < -0.35 || duration < 1.3)
        {
            reason = Some("unverified_short_numeric_phrase");
        }

        if let Some(r) = reason {
            reasons.push(r);
        } else {
            // Keep the original segment object (Python returns the caller's own object)
            accepted.push(segment);
        }
    }

    let accepted_val = json!(accepted);
    let reason_val = if !accepted.is_empty() {
        Value::Null
    } else if !reasons.is_empty() {
        json!(reasons[0])
    } else {
        json!("no_speech_detected")
    };

    Ok(json!({"$tuple": [accepted_val, reason_val]}))
}

/// Port of `strip_test_page_artifact` (`queue_integrity.py:314`).
///
/// `broadcaster` defaults to `False` in the source.
pub fn strip_test_page_artifact(text: Value, broadcaster: bool) -> Result<Value, String> {
    // Python: if not isinstance(text, str) or not text: return text, False
    if !text.is_string() || text.as_str().map(|s| s.is_empty()).unwrap_or(true) {
        return Ok(json!({"$tuple": [text, json!(false)]}));
    }

    let text_str = text.as_str().unwrap();

    // Python: if broadcaster and _TEST_PAGE_ONLY.fullmatch(text): return "", True
    if broadcaster {
        let test_page_re =
            regex::Regex::new(TEST_PAGE_ONLY_PATTERN).map_err(|e| format!("Regex error: {}", e))?;
        if test_page_re.is_match(text_str) {
            return Ok(json!({"$tuple": [json!(""), json!(true)]}));
        }
    }

    // Python: cleaned, removed = _SPELLED_TESTSEITE.subn("", text, count=1)
    // Use manual matching since Rust regex doesn't support look-ahead
    if let Some((matched_len, _trailing_seps_len)) = match_spelled_testseite(text_str) {
        // Remove the matched portion (including trailing separators)
        let cleaned = text_str[matched_len..].trim_start().to_string();
        Ok(json!({"$tuple": [json!(cleaned), json!(true)]}))
    } else {
        Ok(json!({"$tuple": [json!(text_str), json!(false)]}))
    }
}
