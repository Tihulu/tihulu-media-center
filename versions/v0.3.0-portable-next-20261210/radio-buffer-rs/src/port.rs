//! The Rust port of `radio_buffer.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical strings. The
//! Python semantics that matter here (Python truthiness, Python `min`/
//! `max` keeping the winning operand, `int()`, the arithmetic operators,
//! Python comparisons, `sorted`, iteration and the interpreter's error
//! spellings) are reproduced in the helpers below.

#![forbid(unsafe_code)]

use serde_json::{Map, Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from radio_buffer.py)
// ---------------------------------------------------------------------------

/// The frozen buffer bounds and step (lines 1495-1496): an extra buffer
/// request only exists inside 0–60000 ms and moves in 500 ms steps.
const BUFFER_MIN_MS: i64 = 0;
const BUFFER_MAX_MS: i64 = 60000;
const BUFFER_STEP_MS: i64 = 500;

/// The frozen slider range (line 1512): 120 steps of the 500 ms step cover
/// the whole 0–60 s span, and the seconds-display bound of the spinbox
/// (line 4926, the frozen 60).
const SLIDER_MAX_STEPS: i64 = 120;
const SPINBOX_MAX_SECONDS: i64 = 60;

/// The frozen stored-preference fallback (line 1501): the legacy 12000 ms
/// network cache value is only remembered, never re-enabled.
const LEGACY_DEFAULT_BUFFER_MS: i64 = 12000;

/// The frozen advisory-estimate terms (line 6031): 6000 ms captured audio
/// plus the observed p80 plus the sentence carry, the 3000 ms safety
/// margin and the 499 ms rounding bias that lands on the 500 ms step.
const ESTIMATE_CAPTURE_MS: i64 = 6000;
const ESTIMATE_SAFETY_MARGIN_MS: i64 = 3000;
const ESTIMATE_ROUNDING_BIAS_MS: i64 = 499;

/// The frozen advisory thresholds (lines 6028-6046).
const LAG_SAMPLE_LIMIT: usize = 8;
const LAG_SAMPLE_MINIMUM: i64 = 4;
const AUTO_ADJUST_COOLDOWN_MS: i64 = 30000;
const ADVISORY_DELTA_MS: i64 = 1500;

/// The frozen worker overhead inside the latency estimate
/// (performance_lab.py line 53: ``+0.8``).
const ASR_OVERHEAD_S: f64 = 0.8;

/// The frozen apply outcomes (native_radio_tab.h lines 4934-4960).
const APPLY_UNCHANGED: &str = "unchanged";
const APPLY_REOPEN: &str = "reopen";
const APPLY_DEFERRED: &str = "deferred";
const APPLY_REFUSED: &str = "refused";

/// The frozen status strings (lines 4936-4937, 4957-4959), quoted verbatim
/// with their ``%1`` placeholders.
const STATUS_UNCHANGED: &str = "Radio extra buffer unchanged: %1 ms. No audio restart.";
const STATUS_REOPEN: &str = concat!(
    "Requested %1ms cache at media reopen; captions restarted ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "to discard old audio timeline. DAC delay unverified."
);
const STATUS_DEFERRED: &str = concat!(
    "Extra cache %1ms saved for the next station. ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "No receiver restart."
);

/// The frozen refusals (radio_ai.py 105-107; performance_lab.py 242-243),
/// quoted verbatim.
const HOST_CACHE_REFUSAL: &str = "Radio audio cache must be 0–60000 ms";
const BENCHMARK_BUFFER_REFUSAL: &str = "Invalid buffer";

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

/// A str, including the recorder's lone-surrogate markers, which stand for a
/// str Rust's `String` cannot hold: the interpreter sees the marker as a str
/// wherever one is expected.
fn is_str_value(v: &Value) -> bool {
    match v {
        Value::String(_) => true,
        Value::Object(o) if o.len() == 1 => {
            o.contains_key("$utf16") || o.contains_key("$codepoints")
        }
        _ => false,
    }
}

/// Code points of a Python string. UTF-16 pairs represent one scalar; a pair
/// stored as explicit code points represents two Python characters. An
/// unpaired surrogate unit is its own code point, exactly as the interpreter
/// holds it.
fn string_points(value: &Value) -> Option<Vec<u32>> {
    if let Some(text) = value.as_str() {
        return Some(text.chars().map(u32::from).collect());
    }
    let object = value.as_object()?;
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

/// A Python string as a JSON value: the plain string when every code point is
/// one Rust can hold, the recorder's own `$codepoints` marker otherwise.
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

/// The code points `str(value)` spells: a lone-surrogate str by its own code
/// points, every other value by the text `py_str` renders.
fn py_str_points(value: &Value) -> Vec<u32> {
    if let Some(points) = string_points(value) {
        return points;
    }
    py_str(value).chars().map(u32::from).collect()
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

/// Python `type(x) is int`: a JSON integer that is not a bool and not a
/// float, and a Python int too large for JSON, which crosses as the
/// recorder's `$int` marker.
fn is_int(v: &Value) -> bool {
    match v {
        Value::Number(n) => !n.is_f64(),
        Value::Object(o) => o.len() == 1 && o.get("$int").is_some(),
        _ => false,
    }
}

/// Container markers carry the elements in Python iteration order.
fn container(v: &Value) -> Option<(&str, &[Value])> {
    let object = v.as_object()?;
    if object.len() != 1 {
        return None;
    }
    let (key, payload) = object.iter().next()?;
    let kind = match key.as_str() {
        "$set" => "set",
        "$tuple" => "tuple",
        "$bytes" => "bytes",
        _ => return None,
    };
    Some((kind, payload.as_array()?))
}

fn type_name(v: &Value) -> String {
    if let Some((kind, _)) = container(v) {
        return kind.to_owned();
    }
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
        // A lone-surrogate str is a str.
        Value::Object(_) if is_str_value(v) => "str".to_string(),
        Value::Object(_) => "dict".to_string(),
    }
}

/// Python `int(x)`: a bool is the int it is, a float truncates toward zero,
/// a non-finite float is refused by name, and a string is parsed with the
/// interpreter's own rules (optional surrounding blanks, an optional sign
/// and single underscores between digits).
fn py_int(v: &Value) -> Result<i64, String> {
    if let Some(("bytes", values)) = container(v) {
        let bytes: Vec<_> = values
            .iter()
            .map(|v| v.as_u64().unwrap_or_default() as u8)
            .collect();
        return std::str::from_utf8(&bytes)
            .ok()
            .filter(|s| s.is_ascii())
            .and_then(parse_py_int)
            .ok_or_else(|| {
                let shown: String = bytes_repr(values).chars().take(200).collect();
                format!("ValueError: invalid literal for int() with base 10: {shown}")
            });
    }
    // A str — a lone-surrogate one included — parses on its code points, and
    // the refused literal quotes the interpreter's own repr of it.
    if is_str_value(v) && !v.is_string() {
        let points = string_points(v).unwrap_or_default();
        return parse_py_int_points(&points).ok_or_else(|| {
            let shown: String = str_repr_points(&points).chars().take(200).collect();
            format!("ValueError: invalid literal for int() with base 10: {shown}")
        });
    }
    match v {
        Value::Bool(b) => Ok(i64::from(*b)),
        Value::Number(n) if !n.is_f64() => Ok(n.as_i64().unwrap_or(0)),
        Value::Number(n) => {
            let f = n.as_f64().unwrap_or(0.0);
            int_from_float(f)
        }
        Value::Object(_) => match crate::pyconv::special_float(v) {
            Some(f) => int_from_float(f),
            None => Err(int_refusal(v)),
        },
        Value::String(s) => parse_py_int(s).ok_or_else(|| {
            // The interpreter quotes the value with a 200-character
            // precision, so a long refused literal is clipped exactly
            // where the interpreter clips it — the closing quote itself
            // can be the character the precision drops.
            let shown: String = str_repr(s).chars().take(200).collect();
            format!(
                "ValueError: invalid literal for int() with base 10: {}",
                shown
            )
        }),
        other => Err(int_refusal(other)),
    }
}

/// Python's int() refusal for a value it cannot read, named for its type.
fn int_refusal(v: &Value) -> String {
    format!(
        "TypeError: int() argument must be a string, a bytes-like object or a real number, not '{}'",
        type_name(v)
    )
}

/// Python's int() refusals for the non-finite floats, spelled per value.
fn int_from_float(f: f64) -> Result<i64, String> {
    if f.is_nan() {
        return Err("ValueError: cannot convert float NaN to integer".to_string());
    }
    if f.is_infinite() {
        return Err("OverflowError: cannot convert float infinity to integer".to_string());
    }
    Ok(f.trunc() as i64)
}

/// Python's int() parsing of a decimal string, blanks and underscores
/// included, base 10 only.
fn parse_py_int(text: &str) -> Option<i64> {
    let body = text.trim();
    let (negative, digits) = match body.strip_prefix('-') {
        Some(rest) => (true, rest),
        None => (false, body.strip_prefix('+').unwrap_or(body)),
    };
    if digits.is_empty() {
        return None;
    }
    let mut value: i64 = 0;
    let mut previous_underscore = false;
    let mut seen_digit = false;
    for c in digits.chars() {
        if c == '_' {
            // An underscore must sit between two digits.
            if !seen_digit || previous_underscore {
                return None;
            }
            previous_underscore = true;
            continue;
        }
        let digit = c.to_digit(10)?;
        if previous_underscore {
            previous_underscore = false;
        }
        seen_digit = true;
        value = value.checked_mul(10)?.checked_add(i64::from(digit))?;
    }
    if previous_underscore || !seen_digit {
        return None;
    }
    Some(if negative { -value } else { value })
}

/// Python's int() parsing over code points: the same decimal spelling, with
/// the surrounding blanks Python's own `strip` takes (the C0 separators too).
fn parse_py_int_points(points: &[u32]) -> Option<i64> {
    let is_blank = |point: u32| -> bool {
        matches!(
            char::from_u32(point),
            Some(
                '\t' | '\n'
                    | '\u{0b}'
                    | '\u{0c}'
                    | '\r'
                    | '\u{1c}'
                    | '\u{1d}'
                    | '\u{1e}'
                    | '\u{1f}'
                    | ' '
                    | '\u{85}'
                    | '\u{a0}'
                    | '\u{1680}'
                    | '\u{2000}'
                    ..='\u{200a}' | '\u{2028}' | '\u{2029}' | '\u{202f}' | '\u{205f}' | '\u{3000}'
            )
        )
    };
    let start = points
        .iter()
        .position(|p| !is_blank(*p))
        .unwrap_or(points.len());
    let body = &points[start..];
    let end = body
        .iter()
        .rposition(|p| !is_blank(*p))
        .map_or(0, |last| last + 1);
    let body = &body[..end];
    let (negative, digits) = match body.first() {
        Some(0x2D) => (true, &body[1..]),
        Some(0x2B) => (false, &body[1..]),
        Some(_) => (false, body),
        None => return None,
    };
    if digits.is_empty() {
        return None;
    }
    let mut value: i64 = 0;
    let mut previous_underscore = false;
    let mut seen_digit = false;
    for point in digits {
        if *point == u32::from('_') {
            // An underscore must sit between two digits.
            if !seen_digit || previous_underscore {
                return None;
            }
            previous_underscore = true;
            continue;
        }
        let digit = char::from_u32(*point)?.to_digit(10)?;
        if previous_underscore {
            previous_underscore = false;
        }
        seen_digit = true;
        value = value.checked_mul(10)?.checked_add(i64::from(digit))?;
    }
    if previous_underscore || !seen_digit {
        return None;
    }
    Some(if negative { -value } else { value })
}

/// Python `repr()` of a str: the quote the interpreter picks and the
/// escapes it writes.
fn str_repr(s: &str) -> String {
    let quote = if s.contains('\'') && !s.contains('"') {
        '"'
    } else {
        '\''
    };
    let mut out = String::new();
    out.push(quote);
    for c in s.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 || c as u32 == 0x7f => {
                out.push_str(&format!("\\x{:02x}", c as u32));
            }
            c if c == quote => {
                out.push('\\');
                out.push(c);
            }
            c => out.push(c),
        }
    }
    out.push(quote);
    out
}

/// Python `str().isprintable()`: false for the C0/C1 controls, the format and
/// separator characters, the surrogates and the private-use blocks.
fn py_isprintable(c: char) -> bool {
    !matches!(
        c as u32,
        0x00..=0x1f | 0x7f..=0x9f
            | 0xa0
            | 0xad
            | 0x600..=0x605
            | 0x61c
            | 0x6dd
            | 0x70f
            | 0x8e2
            | 0x180e
            | 0x2000..=0x200f
            | 0x2028..=0x202f
            | 0x205f..=0x206f
            | 0x3000
            | 0xfeff
            | 0xfff9..=0xfffb
            | 0x110bd
            | 0x110cd
            | 0x13430..=0x1343f
            | 0x1bca0..=0x1bca3
            | 0x1d173..=0x1d17a
            | 0xe0001
            | 0xe0020..=0xe007f
            | 0xe000..=0xf8ff
            | 0xf0000..=0xffffd
            | 0x100000..=0x10fffd
    )
}

/// Python `repr()` of a str, spelled over code points so a lone surrogate
/// takes the `\\udNNNN` escape the interpreter writes for it.
fn str_repr_points(points: &[u32]) -> String {
    let has_single = points.iter().any(|p| *p == u32::from('\''));
    let has_double = points.iter().any(|p| *p == u32::from('"'));
    let quote = if has_single && !has_double { '"' } else { '\'' };
    let mut out = String::new();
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
            Some(c) if !py_isprintable(c) => {
                let code = u32::from(c);
                if code < 0x100 {
                    out.push_str(&format!("\\x{code:02x}"));
                } else if code < 0x10000 {
                    out.push_str(&format!("\\u{code:04x}"));
                } else {
                    out.push_str(&format!("\\U{code:08x}"));
                }
            }
            Some(c) => out.push(c),
        }
    }
    out.push(quote);
    out
}

/// Python's bytes literal uses printable ASCII and two-digit hexadecimal escapes.
fn bytes_repr(values: &[Value]) -> String {
    let bytes: Vec<_> = values
        .iter()
        .map(|v| v.as_u64().unwrap_or_default() as u8)
        .collect();
    let quote = if bytes.contains(&b'\'') && !bytes.contains(&b'"') {
        b'"'
    } else {
        b'\''
    };
    let mut repr = format!("b{}", char::from(quote));
    for b in bytes {
        match b {
            b'\t' => repr.push_str("\\t"),
            b'\r' => repr.push_str("\\r"),
            b'\n' => repr.push_str("\\n"),
            b if b == quote || b == b'\\' => {
                repr.push('\\');
                repr.push(char::from(b));
            }
            32..=126 => repr.push(char::from(b)),
            _ => repr.push_str(&format!("\\x{b:02x}")),
        }
    }
    repr.push(char::from(quote));
    repr
}

/// Python `str()` for the value shapes this surface sees.
fn py_str(v: &Value) -> String {
    if let Some((kind, values)) = container(v) {
        if kind == "bytes" {
            return bytes_repr(values);
        }
        let body = values.iter().map(py_repr).collect::<Vec<_>>().join(", ");
        return match (kind, values.len()) {
            ("tuple", 1) => format!("({body},)"),
            ("tuple", _) => format!("({body})"),
            (_, 0) => "set()".to_owned(),
            _ => format!("{{{body}}}"),
        };
    }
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
                    .map(|(k, val)| format!("{}: {}", str_repr(k), py_repr(val)))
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
        Value::String(s) => str_repr(s),
        // A lone-surrogate str reprs by its own code points: the ASCII escape
        // the interpreter spells, `'\\ud800'`-shaped.
        _ if is_str_value(v) => str_repr_points(&string_points(v).unwrap_or_default()),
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
    // A str equals a str by its code points, a lone-surrogate one included.
    if is_str_value(a) && is_str_value(b) {
        return string_points(a) == string_points(b);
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

/// Python `<=` on plain JSON values, with the interpreter's rules.
fn py_le(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x <= y);
    }
    if is_str_value(a) && is_str_value(b) {
        return Ok(string_points(a) <= string_points(b));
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

/// Python `>=` on plain JSON values, with the interpreter's rules.
fn py_ge(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x >= y);
    }
    if is_str_value(a) && is_str_value(b) {
        return Ok(string_points(a) >= string_points(b));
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

/// Python `a - b`: numbers subtract, and every other pair raises the
/// interpreter's operand TypeError.
fn py_sub(a: &Value, b: &Value) -> Result<Value, String> {
    if let (Some(x), Some(y)) = (int_of(a), int_of(b)) {
        return Ok(match x.checked_sub(y) {
            Some(difference) => json!(difference),
            None => json!(x as f64 - y as f64),
        });
    }
    match (num(a), num(b)) {
        (Some(x), Some(y)) => Ok(crate::pyconv::float(x - y)),
        _ => Err(py_op_error("-", a, b)),
    }
}

/// Python `a * b`: numbers multiply (int * int stays an int), a str or a
/// list repeats by the integer operand, and every other pair raises the
/// interpreter's operand TypeError.
fn py_mul(a: &Value, b: &Value) -> Result<Value, String> {
    if let (Some(x), Some(y)) = (int_of(a), int_of(b)) {
        return Ok(match x.checked_mul(y) {
            Some(product) => json!(product),
            None => json!(x as f64 * y as f64),
        });
    }
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(crate::pyconv::float(x * y));
    }
    for (sequence, count) in [(a, b), (b, a)] {
        if let Some((kind @ ("tuple" | "bytes"), values)) = container(sequence)
            && let Some(n) = int_of(count)
        {
            let repeated: Vec<_> = (0..n).flat_map(|_| values.iter()).collect();
            let key = if kind == "bytes" { "$bytes" } else { "$tuple" };
            return Ok(json!({(key): repeated}));
        }
    }
    // A repetition repeats by the integer operand on EITHER side: a str (a
    // lone-surrogate one included) or a list times an int, and an int times a
    // str or a list. Any other pair is the operand TypeError.
    let times_of =
        |v: &Value| -> Option<usize> { int_of(v).map(|n| if n < 0 { 0 } else { n as usize }) };
    for (sequence, times) in [(a, times_of(b)), (b, times_of(a))] {
        let Some(times) = times else {
            continue;
        };
        if let Some(points) = string_points(sequence) {
            return Ok(points_value(&points.repeat(times)));
        }
        let items = match sequence {
            Value::Array(items) => items,
            _ => continue,
        };
        let mut out = Vec::with_capacity(items.len() * times);
        for _ in 0..times {
            out.extend(items.iter().cloned());
        }
        return Ok(json!(out));
    }
    Err(py_op_error("*", a, b))
}

/// Python `a + b`: numbers add (int + int stays an int), strings and lists
/// concatenate, and every other pair raises the interpreter's operand
/// TypeError named for the left operand.
fn py_add(a: &Value, b: &Value) -> Result<Value, String> {
    if let (Some(x), Some(y)) = (int_of(a), int_of(b)) {
        return Ok(match x.checked_add(y) {
            Some(sum) => json!(sum),
            None => json!(x as f64 + y as f64),
        });
    }
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(crate::pyconv::float(x + y));
    }
    if let Some((kind @ ("tuple" | "bytes"), left)) = container(a) {
        if let Some((right_kind, right)) = container(b)
            && kind == right_kind
        {
            let key = if kind == "bytes" { "$bytes" } else { "$tuple" };
            let joined = [left, right].concat();
            return Ok(json!({(key): joined}));
        }
        return Err(if kind == "bytes" {
            format!("TypeError: can't concat {} to bytes", type_name(b))
        } else {
            format!(
                "TypeError: can only concatenate tuple (not \"{}\") to tuple",
                type_name(b)
            )
        });
    }
    match (a, b) {
        // Strings concatenate on the code points, a lone-surrogate one
        // included, so the built text is a marker again when one flows
        // through; every other right operand is the concatenation refusal.
        _ if is_str_value(a) && is_str_value(b) => {
            let mut points = string_points(a).unwrap_or_default();
            points.extend(string_points(b).unwrap_or_default());
            Ok(points_value(&points))
        }
        _ if is_str_value(a) => Err(format!(
            "TypeError: can only concatenate str (not \"{}\") to str",
            type_name(b)
        )),
        (Value::String(x), Value::String(y)) => Ok(json!(format!("{}{}", x, y))),
        (Value::Array(x), Value::Array(y)) => {
            let mut joined = x.clone();
            joined.extend(y.iter().cloned());
            Ok(json!(joined))
        }
        (Value::String(_) | Value::Array(_), _) => Err(format!(
            "TypeError: can only concatenate {} (not \"{}\") to {}",
            type_name(a),
            type_name(b),
            type_name(a)
        )),
        _ => Err(py_op_error("+", a, b)),
    }
}

/// Python `a / b`: the true division, with the interpreter's operand
/// TypeError for a value it cannot carry.
fn py_div(a: &Value, b: &Value) -> Result<f64, String> {
    match (num(a), num(b)) {
        (Some(x), Some(y)) => Ok(x / y),
        _ => Err(py_op_error("/", a, b)),
    }
}

fn py_op_error(op: &str, left: &Value, right: &Value) -> String {
    format!(
        "TypeError: unsupported operand type(s) for {}: '{}' and '{}'",
        op,
        type_name(left),
        type_name(right)
    )
}

/// Python `a // b`: the floor division. Integer operands stay integers (the
/// division floors toward negative infinity).
fn py_floordiv(a: &Value, b: &Value) -> Result<Value, String> {
    if let (Some(x), Some(y)) = (int_of(a), int_of(b))
        && y != 0
    {
        return Ok(json!(x.div_euclid(y)));
    }
    match (num(a), num(b)) {
        (Some(x), Some(y)) => Ok(crate::pyconv::float((x / y).floor())),
        _ => Err(py_op_error("//", a, b)),
    }
}

/// Python `math.ceil(x)`: an int stays itself, a float rounds up, a
/// non-finite float raises the interpreter's OverflowError and a value that
/// is not a real number is refused with math.ceil's own message.
fn py_ceil(v: &Value) -> Result<Value, String> {
    let rounded = match num(v) {
        Some(f) => f,
        None => {
            return Err(format!(
                "TypeError: must be real number, not {}",
                type_name(v)
            ));
        }
    };
    int_from_float(rounded.ceil())
        .map(|i| json!(i))
        .map_err(|_| "OverflowError: cannot convert float infinity to integer".to_string())
}

/// Python iteration over a plain JSON value: a dict yields its keys, a string
/// its characters, a list its items, and anything else raises the
/// interpreter's iteration error.
fn py_iter(items: &Value) -> Result<Vec<Value>, String> {
    if let Some((_, values)) = container(items) {
        return Ok(values.to_vec());
    }
    match items {
        Value::Array(rows) => Ok(rows.clone()),
        Value::String(s) => Ok(s.chars().map(|c| json!(c.to_string())).collect()),
        // A str iterates its characters, a lone-surrogate one included: each
        // code point is one character.
        _ if is_str_value(items) => Ok(string_points(items)
            .unwrap_or_default()
            .iter()
            .map(|p| points_value(&[*p]))
            .collect()),
        Value::Object(o) if crate::pyconv::special_float(items).is_none() => {
            Ok(o.keys().map(|k| json!(k.clone())).collect())
        }
        other => Err(format!(
            "TypeError: '{}' object is not iterable",
            type_name(other)
        )),
    }
}

/// The frozen playing-station guard `(?:0x)?[A-Fa-f0-9]{1,8}` applied with
/// full-match semantics: an optional ``0x`` prefix and at most eight hex
/// digits, the whole identifier consumed. A str is matched on its code
/// points, a lone-surrogate one included (no surrogate is a hex digit).
fn is_playing_sid_points(points: &[u32]) -> bool {
    let body = if points.first() == Some(&u32::from('0')) && points.get(1) == Some(&u32::from('x'))
    {
        &points[2..]
    } else {
        points
    };
    let hex = |point: &u32| char::from_u32(*point).is_some_and(|c| c.is_ascii_hexdigit());
    (1..=8).contains(&body.len()) && body.iter().all(hex)
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `clamp_buffer_ms` (`radio_buffer.py:274`).
pub fn clamp_buffer_ms(value: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen `max(BUFFER_MIN_MS, min(int(value), BUFFER_MAX_MS))`:
    // the int() conversion runs first, so an unreadable value is refused
    // by name, and the min/max keep their winning operands.
    let bounded = py_int(&value)?;
    Ok(json!(bounded.clamp(BUFFER_MIN_MS, BUFFER_MAX_MS)))
}

/// Port of `selected_buffer_ms` (`radio_buffer.py:288`).
///
/// `units_seconds` defaults to `False` in the source.
pub fn selected_buffer_ms(
    buffer_ms: serde_json::Value,
    units_seconds: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen ternary multiplies by 1000 only for a truthy units flag,
    // exactly like the frozen `(1000 if units_seconds else 1)`.
    let factor = if truthy(&units_seconds) {
        json!(1000)
    } else {
        json!(1)
    };
    let scaled = py_mul(&buffer_ms, &factor)?;
    clamp_buffer_ms(scaled)
}

/// Port of `requested_playback_buffer_ms` (`radio_buffer.py:298`).
pub fn requested_playback_buffer_ms(
    enabled: serde_json::Value,
    selected_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // An enabled gate requests the SELECTED value — read through the
    // clamped one — and a disabled gate requests NO extra cache at all.
    if truthy(&enabled) {
        clamp_buffer_ms(selected_ms)
    } else {
        Ok(json!(0))
    }
}

/// Port of `stored_buffer_preference` (`radio_buffer.py:310`).
///
/// `legacy_ms` defaults to `None` in the source.
pub fn stored_buffer_preference(
    desired_ms: serde_json::Value,
    legacy_ms: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    // The remembered desired value wins when present; otherwise the legacy
    // value is remembered; otherwise the frozen 12000 ms default applies.
    if desired_ms.is_null() {
        return match &legacy_ms {
            Some(legacy) if !legacy.is_null() => Ok(json!(py_int(legacy)?)),
            _ => Ok(json!(LEGACY_DEFAULT_BUFFER_MS)),
        };
    }
    Ok(json!(py_int(&desired_ms)?))
}

/// Port of `initial_spinbox_value` (`radio_buffer.py:326`).
///
/// `desired_ms` defaults to `None` in the source.
///
/// `legacy_ms` defaults to `None` in the source.
pub fn initial_spinbox_value(
    desired_ms: Option<serde_json::Value>,
    legacy_ms: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    let desired = desired_ms.unwrap_or(Value::Null);
    clamp_buffer_ms(stored_buffer_preference(desired, legacy_ms)?)
}

/// Port of `slider_step_for_buffer` (`radio_buffer.py:340`).
pub fn slider_step_for_buffer(buffer_ms: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen rounding bias +250 rounds to the NEAREST 500 ms step,
    // clamped to the 120-step slider.
    let bounded = py_int(&buffer_ms)?;
    let stepped = py_floordiv(&json!(bounded + 250), &json!(BUFFER_STEP_MS))?;
    Ok(json!(
        stepped.as_i64().unwrap_or(0).clamp(0, SLIDER_MAX_STEPS)
    ))
}

/// Port of `buffer_ms_for_slider_step` (`radio_buffer.py:352`).
pub fn buffer_ms_for_slider_step(step: serde_json::Value) -> Result<serde_json::Value, String> {
    // One slider step is exactly 500 ms.
    Ok(json!(py_int(&step)? * BUFFER_STEP_MS))
}

/// Port of `display_value_for_buffer` (`radio_buffer.py:361`).
///
/// `units_seconds` defaults to `False` in the source.
pub fn display_value_for_buffer(
    buffer_ms: serde_json::Value,
    units_seconds: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The pending value is clamped to the frozen window first, then shown
    // in the spinbox: seconds units round UP to the next whole second with
    // the frozen +500 bias clamped to 60.
    let bounded = clamp_buffer_ms(buffer_ms)?;
    if truthy(&units_seconds) {
        let seconds = py_floordiv(&json!(bounded.as_i64().unwrap_or(0) + 500), &json!(1000))?;
        Ok(json!(
            seconds.as_i64().unwrap_or(0).clamp(0, SPINBOX_MAX_SECONDS)
        ))
    } else {
        Ok(bounded)
    }
}

/// Port of `render_status` (`radio_buffer.py:375`).
pub fn render_status(
    format_text: serde_json::Value,
    value: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // Exactly one placeholder is substituted, like the frozen single
    // `.arg()` call. The text and the substituted spelling join on the code
    // points, so a lone surrogate in either flows through.
    if let Some(("bytes", _)) = container(&format_text) {
        return Err("TypeError: a bytes-like object is required, not 'str'".to_owned());
    }
    let text_points = match string_points(&format_text) {
        Some(points) => points,
        None => {
            return Err(format!(
                "AttributeError: '{}' object has no attribute 'replace'",
                type_name(&format_text)
            ));
        }
    };
    let value_points = py_str_points(&value);
    let needle = [u32::from('%'), u32::from('1')];
    let mut points: Vec<u32> = Vec::with_capacity(text_points.len() + value_points.len());
    let mut rest: &[u32] = &text_points;
    if let Some(position) = rest.windows(2).position(|window| window == needle) {
        points.extend_from_slice(&rest[..position]);
        points.extend_from_slice(&value_points);
        rest = &rest[position + 2..];
    }
    points.extend_from_slice(rest);
    Ok(points_value(&points))
}

/// Port of `buffer_persistence` (`radio_buffer.py:392`).
pub fn buffer_persistence(
    enabled: serde_json::Value,
    selected_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // Applying writes exactly three values: the DESIRED selection is always
    // remembered, the gate state is remembered and the playback cache is
    // the GATED value.
    let desired = requested_playback_buffer_ms(enabled.clone(), selected_ms.clone())?;
    Ok(obj(vec![
        ("radioBufferDesiredMs", clamp_buffer_ms(selected_ms)?),
        ("radioBufferEnabled", json!(truthy(&enabled))),
        ("playbackBufferMs", desired),
    ]))
}

/// Port of `is_valid_playing_sid` (`radio_buffer.py:411`).
pub fn is_valid_playing_sid(sid: serde_json::Value) -> Result<serde_json::Value, String> {
    // Only a well-formed welle station identifier may trigger a media
    // reopen: a non-str is refused by the isinstance check.
    let ok = match string_points(&sid) {
        Some(points) => is_playing_sid_points(&points),
        None => false,
    };
    Ok(json!(ok))
}

/// Port of `apply_radio_buffer_decision` (`radio_buffer.py:424`).
pub fn apply_radio_buffer_decision(
    enabled: serde_json::Value,
    selected_ms: serde_json::Value,
    active_ms: serde_json::Value,
    playing: serde_json::Value,
    sid: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen order: the desired value is the GATED one, an unchanged
    // request never restarts audio, a malformed station identifier refuses
    // the reopen while playing, otherwise the media REOPEN, and with
    // nothing playing the request is DEFERRED to the next station.
    let desired = requested_playback_buffer_ms(enabled, selected_ms)?;
    let triple = |outcome: &str, status: Value| -> Result<Value, String> {
        Ok(json!({"$tuple": [outcome, desired.clone(), status]}))
    };
    if py_eq(&desired, &active_ms) {
        let status = render_status(json!(STATUS_UNCHANGED), desired.clone())?;
        return triple(APPLY_UNCHANGED, status);
    }
    if truthy(&playing) {
        if !is_valid_playing_sid(sid)?.as_bool().unwrap_or(false) {
            return triple(APPLY_REFUSED, Value::Null);
        }
        let status = render_status(json!(STATUS_REOPEN), desired.clone())?;
        return triple(APPLY_REOPEN, status);
    }
    let status = render_status(json!(STATUS_DEFERRED), desired.clone())?;
    triple(APPLY_DEFERRED, status)
}

/// Port of `rolling_lag_samples` (`radio_buffer.py:460`).
pub fn rolling_lag_samples(samples: serde_json::Value) -> Result<serde_json::Value, String> {
    // At most the last eight observed inference samples are kept.
    let kept = py_iter(&samples)?;
    let start = kept.len().saturating_sub(LAG_SAMPLE_LIMIT);
    Ok(json!(kept[start..].to_vec()))
}

/// Port of `p80_lag_sample` (`radio_buffer.py:471`).
pub fn p80_lag_sample(samples: serde_json::Value) -> Result<serde_json::Value, String> {
    // The sorted window's element at frozen index `size()*4/5` — the same
    // truncated integer arithmetic the C++ uses. An empty window has no
    // p80 and answers None.
    let observed = py_iter(&samples)?;
    let mut values: Vec<i64> = Vec::with_capacity(observed.len());
    for sample in &observed {
        values.push(py_int(sample)?);
    }
    values.sort_unstable();
    if values.is_empty() {
        return Ok(Value::Null);
    }
    let index = (values.len() as i64 * 4 / 5) as usize;
    Ok(json!(values[index]))
}

/// Port of `recommended_buffer_ms` (`radio_buffer.py:484`).
pub fn recommended_buffer_ms(
    p80_ms: serde_json::Value,
    sentence_hold_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // 6000 ms of captured audio plus the observed p80 plus the sentence
    // carry delay plus a 3000 ms safety margin, rounded UP onto the 500 ms
    // step with the frozen 499 bias, then clamped to the ceiling.
    let raw = raw_estimate(&p80_ms, &sentence_hold_ms)?;
    clamp_buffer_ms(raw)
}

/// Port of `recommendation_above_ceiling` (`radio_buffer.py:504`).
pub fn recommendation_above_ceiling(
    p80_ms: serde_json::Value,
    sentence_hold_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // True exactly when the RAW rounded estimate exceeds the frozen
    // ceiling.
    let raw = raw_estimate(&p80_ms, &sentence_hold_ms)?;
    Ok(json!(raw.as_i64().unwrap_or(0) > BUFFER_MAX_MS))
}

/// The frozen raw estimate the recommendation and the ceiling notice share.
fn raw_estimate(p80_ms: &Value, sentence_hold_ms: &Value) -> Result<Value, String> {
    let p80 = py_int(p80_ms)?;
    let hold = py_int(sentence_hold_ms)?;
    let total =
        ESTIMATE_CAPTURE_MS + p80 + hold + ESTIMATE_SAFETY_MARGIN_MS + ESTIMATE_ROUNDING_BIAS_MS;
    let stepped = py_floordiv(&json!(total), &json!(BUFFER_STEP_MS))?;
    Ok(json!(stepped.as_i64().unwrap_or(0) * BUFFER_STEP_MS))
}

/// Port of `auto_adjusts_now` (`radio_buffer.py:512`).
pub fn auto_adjusts_now(
    enabled: serde_json::Value,
    sample_count: serde_json::Value,
    now_ms: serde_json::Value,
    last_adjustment_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // An estimate is only produced when the owner enabled auto size, at
    // least four samples were observed and the last adjustment is older
    // than the frozen 30 s cooldown.
    if !truthy(&enabled) {
        return Ok(json!(false));
    }
    if !py_ge(&sample_count, &json!(LAG_SAMPLE_MINIMUM))? {
        return Ok(json!(false));
    }
    let since = py_sub(&now_ms, &last_adjustment_ms)?;
    Ok(json!(py_gt(&since, &json!(AUTO_ADJUST_COOLDOWN_MS))?))
}

/// Python `>` on plain JSON values, with the interpreter's rules.
fn py_gt(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x > y);
    }
    if is_str_value(a) && is_str_value(b) {
        return Ok(string_points(a) > string_points(b));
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

/// Port of `advisory_difference_noticed` (`radio_buffer.py:525`).
pub fn advisory_difference_noticed(
    recommended_ms: serde_json::Value,
    selected_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // A suggestion is only surfaced when it differs from the selected value
    // by at least the frozen 1500 ms.
    let difference = py_int(&recommended_ms)? - py_int(&selected_ms)?;
    Ok(json!(difference.abs() >= ADVISORY_DELTA_MS))
}

/// Port of `validate_host_audio_cache` (`radio_buffer.py:539`).
pub fn validate_host_audio_cache(
    host_audio_cache_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The host may only report an INTEGER cache inside 0–60000 ms: a bool,
    // a float, a string or an out-of-bound number is refused with the
    // frozen message. The accepted value is handed back unchanged.
    if !is_int(&host_audio_cache_ms)
        || !(py_le(&host_audio_cache_ms, &json!(BUFFER_MAX_MS))?
            && py_le(&json!(BUFFER_MIN_MS), &host_audio_cache_ms)?)
    {
        return Err(format!("ValueError: {}", HOST_CACHE_REFUSAL));
    }
    Ok(host_audio_cache_ms)
}

/// Port of `validate_benchmark_buffer` (`radio_buffer.py:554`).
pub fn validate_benchmark_buffer(
    current_buffer_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The offline benchmark only runs with a buffer argument inside
    // 0–60000 ms; a value the bounds cannot compare with raises the
    // interpreter's comparison TypeError, not the frozen refusal.
    if !(py_le(&json!(BUFFER_MIN_MS), &current_buffer_ms)?
        && py_le(&current_buffer_ms, &json!(BUFFER_MAX_MS))?)
    {
        return Err(format!("ValueError: {}", BENCHMARK_BUFFER_REFUSAL));
    }
    Ok(current_buffer_ms)
}

/// Port of `end_to_end_latency_s` (`radio_buffer.py:566`).
pub fn end_to_end_latency_s(
    asr_s: serde_json::Value,
    translation_s: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The measured ASR time plus the measured translation time plus the
    // frozen 0.8 s overhead.
    let asr = py_add(&asr_s, &translation_s)?;
    py_add(&asr, &json!(ASR_OVERHEAD_S))
}

/// Port of `suggested_buffer_ms` (`radio_buffer.py:577`).
pub fn suggested_buffer_ms(
    latency_s: serde_json::Value,
    current_buffer_ms: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // Without a latency the existing buffer is the suggestion; otherwise the
    // suggestion is the latency rounded UP to the next half second in
    // milliseconds, but NEVER below the existing buffer. The frozen max()
    // reads its first argument (the existing buffer as an int) before the
    // estimate, so an unreadable buffer is refused first.
    let current = py_int(&current_buffer_ms)?;
    if latency_s.is_null() {
        return Ok(json!(current));
    }
    // math.ceil(latency_s*2)/2*1000: the ceiling is taken on the DOUBLED
    // latency, then halved and scaled to milliseconds.
    let doubled = py_mul(&latency_s, &json!(2))?;
    let ceiling = py_ceil(&doubled)?;
    let halved = py_div(&ceiling, &json!(2))?;
    let milliseconds = py_mul(&json!(halved), &json!(1000))?;
    let estimate = num(&milliseconds).unwrap_or(0.0);
    Ok(json!(if estimate > current as f64 {
        py_int(&milliseconds)?
    } else {
        current
    }))
}
