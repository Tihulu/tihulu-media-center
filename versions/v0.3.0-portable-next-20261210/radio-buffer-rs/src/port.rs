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

/// Python `<=` on plain JSON values, with the interpreter's rules.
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

/// Python `>=` on plain JSON values, with the interpreter's rules.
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
    // A repetition only repeats by the integer operand; any other right
    // operand is the operand TypeError.
    let times = match int_of(b) {
        Some(n) if n >= 0 => n as usize,
        Some(_) => 0,
        None => return Err(py_op_error("*", a, b)),
    };
    match a {
        Value::String(s) => Ok(json!(s.repeat(times))),
        Value::Array(items) => {
            let mut out = Vec::with_capacity(items.len() * times);
            for _ in 0..times {
                out.extend(items.iter().cloned());
            }
            Ok(json!(out))
        }
        _ => Err(py_op_error("*", a, b)),
    }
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
/// digits, the whole identifier consumed.
fn is_playing_sid(sid: &str) -> bool {
    let body = match sid.strip_prefix("0x") {
        Some(rest) => rest,
        None => sid,
    };
    (1..=8).contains(&body.chars().count()) && body.chars().all(|c| c.is_ascii_hexdigit())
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
    // `.arg()` call.
    if let Some(("bytes", _)) = container(&format_text) {
        return Err("TypeError: a bytes-like object is required, not 'str'".to_owned());
    }
    let text = match &format_text {
        Value::String(s) => s.clone(),
        other => {
            return Err(format!(
                "AttributeError: '{}' object has no attribute 'replace'",
                type_name(other)
            ));
        }
    };
    Ok(json!(text.replacen("%1", &py_str(&value), 1)))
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
    let ok = match &sid {
        Value::String(s) => is_playing_sid(s),
        _ => false,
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
