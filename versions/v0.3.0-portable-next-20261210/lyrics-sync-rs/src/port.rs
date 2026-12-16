//! The Rust port of `lyrics_sync.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical strings. The
//! Python semantics that matter here (Python truthiness, `and`/`or` operand
//! semantics, chained comparisons with the interpreter's TypeError
//! spellings, `int()`/`len()`/iteration/slicing rules, `min`/`max` keeping
//! the winning operand, `str()`/`repr()` spellings, round-half-to-even,
//! `str.splitlines`/`strip`/`split` and the interpreter's set-iteration
//! order for `sorted(set(...))` under a fixed hash seed) are reproduced in
//! the helpers below.
//!
//! Two standard-library primitives are delegated to the interpreter this
//! module runs inside (a PyO3 extension, so the interpreter is already the
//! host): `unicodedata` normalization/folding and the two frozen `re`
//! patterns. They are byte-exact where a re-implementation could drift
//! (Unicode 15.1 tables, `\w` meaning `isalnum`), the same way the bridge's
//! own `pyconv` calls `os.fsencode` and `ast.literal_eval`.

#![forbid(unsafe_code)]

use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::PyDict;
use serde_json::{Map, Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (lyrics_sync.py, module level)
// ---------------------------------------------------------------------------

const MAX_RECORD_BYTES: i64 = 2_000_000;
const MAX_LRC_LINES: usize = 6000;
const MAX_CUE_LINES: usize = 1500;
const LYRIC_CHAR_LIMIT: usize = 700;
const STAMP_WINDOW_SECONDS: i64 = 36000;

const MIN_CUE_SECONDS: f64 = 0.1;
const MAX_CUE_SECONDS: f64 = 12.0;
const CUE_FALLBACK_SECONDS: f64 = 5.0;

const KARAOKE_LINE_MIN: usize = 1;
const KARAOKE_LINE_MAX: usize = 240;
const KARAOKE_TOKENS_MAX: usize = 90;
const KARAOKE_WORDS_MAX: usize = 120;
const KARAOKE_WORD_CHARS_MAX: usize = 100;
const KARAOKE_WINDOW_MIN: f64 = 6.0;
const KARAOKE_WINDOW_MAX: f64 = 15.0;
const KARAOKE_WINDOW_SLACK: f64 = 0.5;
const KARAOKE_MIN_PAIRS: usize = 2;
const KARAOKE_COVERAGE_FLOOR: f64 = 0.4;
const KARAOKE_DISTINCT_VOICES: usize = 2;
const EPOCH_MS_PER_SECOND: f64 = 1000.0;

const MATCH_TOKENS_MAX: usize = 90;

const PLAIN_ROWS_MAX: usize = 350;
const PLAIN_LINES_MAX: usize = 150;
const PLAIN_LINE_MIN: usize = 3;
const PLAIN_LINE_MAX: usize = 240;

const SRT_MS_PER_HOUR: i128 = 3_600_000;
const SRT_MS_PER_MINUTE: i128 = 60_000;
const SRT_MS_PER_SECOND: i128 = 1_000;

const LRC_REFUSAL: &str = "LRC content missing or exceeds safety limit";

/// The frozen `_KARAOKE_WORD` pattern (evaluated by the interpreter's `re`,
/// which owns `[^\W_]` = Unicode alphanumerics).
const _KARAOKE_WORD: &str = r"[^\W_]+(?:['’][^\W_]+)*";

/// The frozen word pattern of `_metadata_key`/`_lyric_tokens`.
const _METADATA_WORD: &str = r"[^\W_]+";

// ---------------------------------------------------------------------------
// Python semantics helpers (JSON value shapes)
// ---------------------------------------------------------------------------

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
fn marker_key(v: &Value) -> Option<&str> {
    let object = v.as_object()?;
    if object.len() == 1 {
        object.keys().next().map(String::as_str)
    } else {
        None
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
/// the recorder's `$int` marker. `None` when the digits do not fit an i64.
fn int_of(v: &Value) -> Option<i64> {
    match v {
        Value::Bool(b) => Some(i64::from(*b)),
        Value::Number(n) if !n.is_f64() => n.as_i64(),
        Value::Object(o) if o.len() == 1 => o.get("$int")?.as_str()?.parse::<i64>().ok(),
        _ => None,
    }
}

/// Python `type(x) is int`: the recorder's `$int` marker is an int however
/// large its digits are.
fn is_int(v: &Value) -> bool {
    match v {
        Value::Bool(_) => true,
        Value::Number(n) => !n.is_f64(),
        Value::Object(o) => o.len() == 1 && o.get("$int").is_some(),
        _ => false,
    }
}

/// Python `type(x) is float`.
fn is_float(v: &Value) -> bool {
    match v {
        Value::Number(n) => n.is_f64(),
        Value::Object(_) => crate::pyconv::special_float(v).is_some(),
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
        Value::Object(_) => match marker_key(v) {
            Some("$bytes") => "bytes",
            Some("$tuple") => "tuple",
            Some("$set") => "set",
            Some("$utf16" | "$codepoints") => "str",
            Some("$int") => "int",
            _ => "dict",
        }
        .to_string(),
    }
}

/// The `%.200s` spelling CPython's own C error messages use for a type:
/// `None`, not `NoneType`.
fn c_type_name(v: &Value) -> String {
    if v.is_null() {
        "None".to_string()
    } else {
        type_name(v)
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

/// Python `min(a, b)`: `b` only when `b < a`, so equals keep `a`.
fn py_min2(a: &Value, b: &Value) -> Result<Value, String> {
    if py_lt(b, a)? {
        Ok(b.clone())
    } else {
        Ok(a.clone())
    }
}

/// Python `max(a, b)`: `b` only when `b > a`, so equals keep `a`.
fn py_max2(a: &Value, b: &Value) -> Result<Value, String> {
    if py_gt(b, a)? {
        Ok(b.clone())
    } else {
        Ok(a.clone())
    }
}

/// Python `float(x)` for the value shapes this surface sees, with the
/// interpreter's refusals spelled as it spells them.
fn py_to_float(v: &Value) -> Result<f64, String> {
    match v {
        Value::Bool(b) => Ok(if *b { 1.0 } else { 0.0 }),
        Value::Number(n) => n
            .as_f64()
            .ok_or_else(|| "OverflowError: int too large to convert to float".to_string()),
        Value::Object(_) if matches!(marker_key(v), Some("$bytes" | "$utf16" | "$codepoints")) => {
            Python::attach(|py| -> PyResult<f64> {
                let value = crate::pyconv::to_py(py, v)?;
                py.get_type::<pyo3::types::PyFloat>()
                    .call1((value,))?
                    .extract()
            })
            .map_err(|error| error.to_string())
        }
        Value::Object(_) => Err(format!(
            "TypeError: float() argument must be a string or a real number, not '{}'",
            type_name(v)
        )),
        Value::String(s) => py_float_str(s),
        other => Err(format!(
            "TypeError: float() argument must be a string or a real number, not '{}'",
            type_name(other)
        )),
    }
}

/// Python `float(str)`: decimal spelling with optional surrounding
/// whitespace, `inf`/`infinity`/`nan` names, the interpreter's refusal.
fn py_float_str(s: &str) -> Result<f64, String> {
    let text = s.trim_matches(py_isspace_char);
    let lowered = text.to_ascii_lowercase();
    let (sign, body) = match lowered.strip_prefix('-') {
        Some(rest) => ("-", rest),
        None => match lowered.strip_prefix('+') {
            Some(rest) => ("+", rest),
            None => ("", lowered.as_str()),
        },
    };
    let value = match body {
        "inf" | "infinity" => f64::INFINITY,
        "nan" => f64::NAN,
        _ => {
            let mut ok = !body.is_empty();
            let mut seen_digit = false;
            let mut seen_dot = false;
            let mut seen_exp = false;
            let chars: Vec<char> = body.chars().collect();
            let mut index = 0;
            while index < chars.len() {
                let c = chars[index];
                if c.is_ascii_digit() {
                    seen_digit = true;
                } else if c == '.' && !seen_dot && !seen_exp {
                    seen_dot = true;
                } else if c == 'e' && !seen_exp && seen_digit {
                    seen_exp = true;
                    if index + 1 < chars.len()
                        && (chars[index + 1] == '+' || chars[index + 1] == '-')
                    {
                        index += 1;
                    }
                } else {
                    ok = false;
                    break;
                }
                index += 1;
            }
            if !ok || !seen_digit {
                return Err(format!(
                    "ValueError: could not convert string to float: {}",
                    py_str_repr(s)
                ));
            }
            // Rust parses the same decimal spellings to the nearest double.
            body.parse::<f64>().unwrap_or(f64::NAN)
        }
    };
    Ok(if sign == "-" { -value } else { value })
}

/// Python `round(x)`: the nearest integer, ties to even, as the exact
/// binary value rounds. `round(nan)`/`round(inf)` are refused by name.
fn py_round_to_int(x: f64) -> Result<i128, String> {
    if x.is_nan() {
        return Err("ValueError: cannot convert float NaN to integer".to_string());
    }
    if x.is_infinite() {
        return Err("OverflowError: cannot convert float infinity to integer".to_string());
    }
    let floored = x.floor();
    let fraction = x - floored;
    let base = floored as i128;
    let rounded = if fraction > 0.5 {
        base.checked_add(1)
    } else if fraction < 0.5 || base % 2 == 0 {
        Some(base)
    } else {
        base.checked_add(1)
    };
    // |x| beyond the port's integer room: the recorded inputs stay far
    // inside it, and the interpreter would print that exact huge integer.
    rounded.ok_or_else(|| "OverflowError: int too large for the port".to_string())
}

// ---------------------------------------------------------------------------
// Python `str()`/`repr()` spellings
// ---------------------------------------------------------------------------

/// Python `repr()` of a float: the shortest decimal that reads back equal,
/// fixed inside 1e-4..1e16, exponential outside, lowercase inf/nan.
fn py_float_repr(x: f64) -> String {
    if x.is_nan() {
        return "nan".to_string();
    }
    if x == f64::INFINITY {
        return "inf".to_string();
    }
    if x == f64::NEG_INFINITY {
        return "-inf".to_string();
    }
    if x == 0.0 {
        return if x.is_sign_negative() {
            "-0.0".to_string()
        } else {
            "0.0".to_string()
        };
    }
    // `{:e}` gives the shortest round-tripping digits: d[.ddd]e<exp>.
    let sci = format!("{:e}", x);
    let (mantissa, exp_text) = match sci.split_once('e') {
        Some(parts) => parts,
        None => return sci,
    };
    let exponent: i32 = exp_text.parse().unwrap_or(0);
    let negative = x < 0.0;
    let digits: String = mantissa.chars().filter(|c| c.is_ascii_digit()).collect();
    if (-4..16).contains(&exponent) {
        let mut body = String::new();
        if exponent < 0 {
            body.push_str("0.");
            body.push_str(&"0".repeat((-exponent - 1) as usize));
            body.push_str(&digits);
        } else {
            let point = exponent as usize + 1;
            if digits.len() <= point {
                body.push_str(&digits);
                body.push_str(&"0".repeat(point - digits.len()));
                body.push_str(".0");
            } else {
                body.push_str(&digits[..point]);
                body.push('.');
                body.push_str(&digits[point..]);
            }
        }
        if negative {
            body.insert(0, '-');
        }
        body
    } else {
        let sign = if exponent < 0 { '-' } else { '+' };
        let magnitude = exponent.abs();
        let mut body = if digits.len() == 1 {
            digits.clone()
        } else {
            format!("{}.{}", &digits[..1], &digits[1..])
        };
        if negative {
            body.insert(0, '-');
        }
        if magnitude < 10 {
            format!("{body}e{sign}0{magnitude}")
        } else {
            format!("{body}e{sign}{magnitude}")
        }
    }
}

/// Python `str().isprintable()`: false for the C0/C1 controls, the format
/// and separator characters and the private-use blocks, true for the rest.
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

/// Python `repr()` of a str: one of `''`/`""` (a quote the text does not
/// hold wins), backslash and quote escapes, `\n`/`\r`/`\t`, and `\xNN`,
/// `\uNNNN`, `\UNNNNNNNN` for every unprintable character.
fn py_str_repr(s: &str) -> String {
    let quote = if s.contains('\'') && !s.contains('"') {
        '"'
    } else {
        '\''
    };
    let mut out = String::with_capacity(s.len() + 2);
    out.push(quote);
    for c in s.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            _ if c == quote => {
                out.push('\\');
                out.push(c);
            }
            _ if py_isprintable(c) => out.push(c),
            _ => {
                let code = c as u32;
                if code < 0x100 {
                    out.push_str(&format!("\\x{code:02x}"));
                } else if code < 0x10000 {
                    out.push_str(&format!("\\u{code:04x}"));
                } else {
                    out.push_str(&format!("\\U{code:08x}"));
                }
            }
        }
    }
    out.push(quote);
    out
}

/// Python `repr()` for the value shapes this surface sees.
fn py_repr(v: &Value) -> String {
    match v {
        Value::String(s) => py_str_repr(s),
        _ if matches!(marker_key(v), Some("$utf16" | "$codepoints")) => Python::attach(|py| {
            crate::pyconv::to_py(py, v)?
                .bind(py)
                .repr()?
                .extract::<String>()
        })
        .unwrap_or_else(|_| py_str(v)),
        other => py_str(other),
    }
}

/// Python `str()` for the value shapes this surface sees.
fn py_str(v: &Value) -> String {
    match v {
        Value::Null => "None".to_string(),
        Value::Bool(b) => if *b { "True" } else { "False" }.to_string(),
        Value::Number(n) if !n.is_f64() => n.to_string(),
        Value::Number(_) => match crate::pyconv::special_float(v) {
            Some(f) => py_float_repr(f),
            None => py_float_repr(v.as_f64().unwrap_or(f64::NAN)),
        },
        Value::String(s) => s.clone(),
        Value::Array(a) => {
            let inner: Vec<String> = a.iter().map(py_repr).collect();
            format!("[{}]", inner.join(", "))
        }
        // The special floats stringify as the interpreter spells them.
        Value::Object(o) if o.len() == 1 => {
            if let Some(f) = crate::pyconv::special_float(v) {
                py_float_repr(f)
            } else if matches!(marker_key(v), Some("$bytes" | "$utf16" | "$codepoints")) {
                Python::attach(|py| {
                    crate::pyconv::to_py(py, v).map(|object| object.bind(py).to_string())
                })
                .unwrap_or_else(|_| v.to_string())
            } else if let Some(items) = o.get("$tuple").and_then(Value::as_array) {
                let inner: Vec<String> = items.iter().map(py_repr).collect();
                if items.len() == 1 {
                    format!("({},)", inner.join(", "))
                } else {
                    format!("({})", inner.join(", "))
                }
            } else if let Some(items) = o.get("$set").and_then(Value::as_array) {
                if items.is_empty() {
                    return "set()".to_string();
                }
                let texts: Vec<String> = items.iter().map(py_repr).collect();
                format!("{{{}}}", texts.join(", "))
            } else if let Some(pairs) = o.get("$dict").and_then(Value::as_array) {
                let inner: Vec<String> = pairs
                    .iter()
                    .map(|pair| match pair.as_array().map(Vec::as_slice) {
                        Some([k, val]) => format!("{}: {}", py_repr(k), py_repr(val)),
                        _ => String::new(),
                    })
                    .collect();
                format!("{{{}}}", inner.join(", "))
            } else {
                let inner: Vec<String> = o
                    .iter()
                    .map(|(k, val)| format!("'{}': {}", k, py_repr(val)))
                    .collect();
                format!("{{{}}}", inner.join(", "))
            }
        }
        Value::Object(o) => {
            let inner: Vec<String> = o
                .iter()
                .map(|(k, val)| format!("'{}': {}", k, py_repr(val)))
                .collect();
            format!("{{{}}}", inner.join(", "))
        }
    }
}

// ---------------------------------------------------------------------------
// `str.splitlines`, `str.strip`, `str.split` whitespace
// ---------------------------------------------------------------------------

/// Python `str.isspace()`.
fn py_isspace_char(c: char) -> bool {
    matches!(
        c,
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
}

/// Python `str.splitlines()`: the universal line boundaries without ends.
fn py_splitlines(s: &str) -> Vec<String> {
    let mut lines = Vec::new();
    let mut current = String::new();
    let chars: Vec<char> = s.chars().collect();
    let mut index = 0;
    while index < chars.len() {
        let c = chars[index];
        let (boundary, skip) = match c {
            '\n' => (true, 1),
            '\r' => {
                if index + 1 < chars.len() && chars[index + 1] == '\n' {
                    (true, 2)
                } else {
                    (true, 1)
                }
            }
            '\u{0b}' | '\u{0c}' | '\u{1c}' | '\u{1d}' | '\u{1e}' | '\u{85}' | '\u{2028}'
            | '\u{2029}' => (true, 1),
            _ => (false, 1),
        };
        if boundary {
            lines.push(std::mem::take(&mut current));
        } else {
            current.push(c);
        }
        index += skip;
    }
    lines.push(current);
    lines
}

/// Python `str.strip()`.
fn py_strip(s: &str) -> &str {
    s.trim_matches(py_isspace_char)
}

/// Python `str.split()` with no arguments: runs of whitespace, no empties.
fn py_split_whitespace(s: &str) -> Vec<String> {
    s.split(py_isspace_char)
        .filter(|p| !p.is_empty())
        .map(|p| p.to_string())
        .collect()
}

/// Python `str.splitlines()[:n]` bound and `str.strip()` on each line.
fn splitlines_bounded(s: &str, limit: usize) -> Vec<String> {
    py_splitlines(s).into_iter().take(limit).collect()
}

// ---------------------------------------------------------------------------
// The interpreter's set-iteration order for `sorted(set(lines), key=...)`.
//
// `set(...)` iterates in hash-slot order, and the frozen parser's stable
// sort keeps the order of equal stamps from that iteration. The hashes
// below are CPython 3.13's own: float hash (frexp over 2**61-1), str hash
// (SipHash-1-3 over the compact internal form, key zero for a fixed hash
// seed), the tuple combine of `tuplehash`, and `set_add_entry` probing.
// ---------------------------------------------------------------------------

const MASK64: u64 = u64::MAX;
const HASH_BITS: u32 = 61;
const HASH_MODULUS: u64 = (1 << HASH_BITS) - 1;
const XXPRIME_1: u64 = 0x9E37_79B1_85EB_CA87;
const XXPRIME_2: u64 = 0xC2B2_AE3D_27D4_EB4F;
const XXPRIME_5: u64 = 0x27D4_EB2F_1656_67C5;

fn rotl64(x: u64, r: u32) -> u64 {
    x.rotate_left(r)
}

/// CPython `float.__hash__`.
fn py_hash_float(v: f64) -> i64 {
    if v.is_nan() {
        return 0;
    }
    if v.is_infinite() {
        return if v > 0.0 { 314_159 } else { -314_159 };
    }
    let (mut mantissa, mut exponent) = frexp(v);
    let sign = if mantissa < 0.0 {
        mantissa = -mantissa;
        -1i64
    } else {
        1
    };
    let mut x: u64 = 0;
    while mantissa != 0.0 {
        x = ((x << 28) & HASH_MODULUS) | (x >> (HASH_BITS - 28));
        mantissa *= 268_435_456.0; // 2**28
        exponent -= 28;
        let y = mantissa as u64;
        mantissa -= y as f64;
        x = (x + y) % HASH_MODULUS;
    }
    exponent = if exponent >= 0 {
        exponent % HASH_BITS as i32
    } else {
        HASH_BITS as i32 - 1 - ((-1 - exponent) % HASH_BITS as i32)
    };
    let e = exponent as u32;
    x = ((x << e) & HASH_MODULUS) | (x >> (HASH_BITS - e));
    let signed = (x as i64).wrapping_mul(sign);
    if signed == -1 { -2 } else { signed }
}

/// C `frexp`: mantissa in [0.5, 1) and the binary exponent.
fn frexp(v: f64) -> (f64, i32) {
    if v == 0.0 || v.is_nan() || v.is_infinite() {
        return (v, 0);
    }
    let bits = v.to_bits();
    let raw_exponent = ((bits >> 52) & 0x7ff) as i32;
    if raw_exponent == 0 {
        // Subnormal: scale up into the normal range first.
        let scaled = v * f64::powi(2.0, 64);
        let (m, e) = frexp(scaled);
        return (m, e - 64);
    }
    let mantissa_bits = bits & ((1u64 << 52) - 1);
    let mantissa = f64::from_bits((mantissa_bits | (0x3fe << 52)) | (bits & (1 << 63)));
    (mantissa, raw_exponent - 1022)
}

/// The bytes CPython hashes for a `str`: its compact internal form.
fn py_str_hash_bytes(s: &str) -> Vec<u8> {
    let points: Vec<u32> = s.chars().map(|c| c as u32).collect();
    match points.iter().max() {
        None => Vec::new(),
        Some(max) if *max <= 0xFF => points.iter().map(|p| *p as u8).collect(),
        Some(max) if *max <= 0xFFFF => points
            .iter()
            .flat_map(|p| (*p as u16).to_le_bytes())
            .collect(),
        Some(_) => points.iter().flat_map(|p| p.to_le_bytes()).collect(),
    }
}

/// CPython's SipHash-1-3 (`_Py_siphash`) with the fixed zero key.
fn py_siphash13(data: &[u8]) -> i64 {
    let mut v0: u64 = 0x736f_6d65_7073_6575;
    let mut v1: u64 = 0x646f_7261_6e64_6f6d;
    let mut v2: u64 = 0x6c79_6765_6e65_7261;
    let mut v3: u64 = 0x7465_6462_7974_6573;
    let sipround = |v0: &mut u64, v1: &mut u64, v2: &mut u64, v3: &mut u64| {
        *v0 = v0.wrapping_add(*v1);
        *v1 = v1.rotate_left(13);
        *v1 ^= *v0;
        *v0 = v0.rotate_left(32);
        *v2 = v2.wrapping_add(*v3);
        *v3 = v3.rotate_left(16);
        *v3 ^= *v2;
        *v0 = v0.wrapping_add(*v3);
        *v3 = v3.rotate_left(21);
        *v3 ^= *v0;
        *v2 = v2.wrapping_add(*v1);
        *v1 = v1.rotate_left(17);
        *v1 ^= *v2;
        *v2 = v2.rotate_left(32);
    };
    let length = data.len();
    let left = length & 7;
    let mut index = 0;
    while index < length - left {
        let m = u64::from_le_bytes(data[index..index + 8].try_into().unwrap_or([0; 8]));
        v3 ^= m;
        sipround(&mut v0, &mut v1, &mut v2, &mut v3);
        v0 ^= m;
        index += 8;
    }
    let mut block = ((length & 0xFF) as u64) << 56;
    if left > 0 {
        // The tail bytes sit in the low byte positions.
        let mut bytes = [0u8; 8];
        bytes[..left].copy_from_slice(&data[length - left..]);
        block |= u64::from_le_bytes(bytes);
    }
    v3 ^= block;
    sipround(&mut v0, &mut v1, &mut v2, &mut v3);
    v0 ^= block;
    v2 ^= 0xFF;
    sipround(&mut v0, &mut v1, &mut v2, &mut v3);
    sipround(&mut v0, &mut v1, &mut v2, &mut v3);
    sipround(&mut v0, &mut v1, &mut v2, &mut v3);
    (v0 ^ v1 ^ v2 ^ v3) as i64
}

/// CPython `str.__hash__` (empty strings hash to 0), spelled by the live
/// interpreter: the string hash is seeded per process (`PYTHONHASHSEED`), and
/// the set order it feeds must match the original's in the very process that
/// compares the two sides. The seed-0 siphash below stays as the fallback for
/// a hash call that cannot run.
fn py_hash_str(s: &str) -> i64 {
    if s.is_empty() {
        return 0;
    }
    let live = Python::attach(|py| {
        pyo3::types::PyString::new(py, s)
            .hash()
            .map(|hash| hash as i64)
            .ok()
    });
    live.unwrap_or_else(|| py_siphash13(&py_str_hash_bytes(s)))
}

/// CPython 3.13 `tuplehash` for the (float, str) stamp pairs.
fn py_hash_tuple2(first: i64, second: i64) -> i64 {
    let mut acc: u64 = XXPRIME_5;
    for lane in [first as u64, second as u64] {
        acc = XXPRIME_1.wrapping_mul(rotl64(lane.wrapping_mul(XXPRIME_2).wrapping_add(acc), 31));
    }
    let acc = acc.wrapping_add(2u64 ^ (XXPRIME_5 ^ 3_527_539));
    if acc == MASK64 {
        return 1_546_275_796;
    }
    acc as i64
}

const PERTURB_SHIFT: u32 = 5;
const LINEAR_PROBES: usize = 9;
const SET_MINSIZE: usize = 8;

/// A faithful `set_add_entry` table: open addressing, the `i*5+1+perturb`
/// probe, nine-entry linear scans while they stay inside the table, and the
/// `fill*5 >= mask*3` resize to the smallest power of two over `used*4`.
struct CPythonSet<K> {
    mask: usize,
    table: Vec<Option<(i64, K)>>,
    fill: usize,
    used: usize,
}

impl<K: PartialEq + Clone> CPythonSet<K> {
    fn new() -> Self {
        CPythonSet {
            mask: SET_MINSIZE - 1,
            table: vec![None; SET_MINSIZE],
            fill: 0,
            used: 0,
        }
    }

    fn resize(&mut self, minused: usize) {
        let mut newsize = SET_MINSIZE;
        while newsize <= minused {
            newsize <<= 1;
        }
        let old = std::mem::replace(&mut self.table, vec![None; newsize]);
        self.mask = newsize - 1;
        self.fill = 0;
        self.used = 0;
        for entry in old.into_iter().flatten() {
            self.insert_clean(entry.0, entry.1);
        }
    }

    fn maybe_resize(&mut self) {
        if self.fill * 5 >= self.mask * 3 {
            let minused = if self.used > 50_000 {
                self.used * 2
            } else {
                self.used * 4
            };
            self.resize(minused);
        }
    }

    fn insert_clean(&mut self, hash: i64, key: K) {
        let mut perturb = hash as u64;
        let mut i = (hash as u64 & self.mask as u64) as usize;
        loop {
            if self.table[i].is_none() {
                self.table[i] = Some((hash, key));
                self.fill += 1;
                self.used += 1;
                return;
            }
            if i + LINEAR_PROBES <= self.mask {
                for j in i + 1..=i + LINEAR_PROBES {
                    if self.table[j].is_none() {
                        self.table[j] = Some((hash, key));
                        self.fill += 1;
                        self.used += 1;
                        return;
                    }
                }
            }
            perturb >>= PERTURB_SHIFT;
            i = ((i as u64)
                .wrapping_mul(5)
                .wrapping_add(1)
                .wrapping_add(perturb)
                & self.mask as u64) as usize;
        }
    }

    /// `set_add_entry`: `false` when the key was added, `true` for a dup.
    /// The frozen table never deletes, so there are no dummy slots.
    fn add(&mut self, hash: i64, key: K) -> bool {
        let mut perturb = hash as u64;
        let mut i = (hash as u64 & self.mask as u64) as usize;
        loop {
            match &self.table[i] {
                None => {
                    self.place(i, hash, key);
                    return false;
                }
                Some((entry_hash, entry_key)) => {
                    if *entry_hash == hash && *entry_key == key {
                        return true;
                    }
                }
            }
            if i + LINEAR_PROBES <= self.mask {
                for j in i + 1..=i + LINEAR_PROBES {
                    match &self.table[j] {
                        None => {
                            self.place(j, hash, key);
                            return false;
                        }
                        Some((entry_hash, entry_key)) => {
                            if *entry_hash == hash && *entry_key == key {
                                return true;
                            }
                        }
                    }
                }
            }
            perturb >>= PERTURB_SHIFT;
            i = ((i as u64)
                .wrapping_mul(5)
                .wrapping_add(1)
                .wrapping_add(perturb)
                & self.mask as u64) as usize;
        }
    }

    fn place(&mut self, i: usize, hash: i64, key: K) {
        self.table[i] = Some((hash, key));
        self.fill += 1;
        self.used += 1;
        self.maybe_resize();
    }

    fn items_in_order(&self) -> Vec<&K> {
        self.table.iter().flatten().map(|(_, key)| key).collect()
    }
}

/// `sorted(set(pairs), key=lambda item: item[0])`: dedup by tuple equality,
/// iterate in hash-slot order, then the stable sort by the stamp.
fn set_order_sorted(pairs: &[(f64, String)]) -> Vec<(f64, String)> {
    let mut set = CPythonSet::new();
    for (stamp, text) in pairs {
        let hash = py_hash_tuple2(py_hash_float(*stamp), py_hash_str(text));
        if set.add(hash, (*stamp, text.clone())) {
            continue;
        }
    }
    let mut ordered: Vec<(f64, String)> = set.items_in_order().into_iter().cloned().collect();
    ordered.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
    ordered
}

// ---------------------------------------------------------------------------
// The interpreter-owned primitives: unicodedata and the two frozen re
// patterns. The PyO3 module runs inside the interpreter, so `unicodedata`
// normalization (Unicode 15.1), `casefold`, `combining` and the `re`
// engine's `[^\W_]` (= `isalnum`) come back byte-exact. The raised
// `TypeError: normalize() argument 2 must be str, not X` is the
// interpreter's own spelling and crosses as `Kind: text`.
// ---------------------------------------------------------------------------

/// A globals dict with `re` and `unicodedata`, made once per interpreter.
fn py_globals<'py>(py: Python<'py>) -> Result<Bound<'py, PyDict>, String> {
    static GLOBALS: PyOnceLock<Py<PyDict>> = PyOnceLock::new();
    match GLOBALS.get(py) {
        Some(bound) => Ok(bound.bind(py).clone()),
        None => {
            let dict = PyDict::new(py);
            dict.set_item("re", py.import("re").map_err(|e| e.to_string())?)
                .map_err(|e| e.to_string())?;
            dict.set_item(
                "unicodedata",
                py.import("unicodedata").map_err(|e| e.to_string())?,
            )
            .map_err(|e| e.to_string())?;
            let _ = GLOBALS.set(py, dict.clone().unbind());
            Ok(dict)
        }
    }
}

/// One interpreter evaluation of `code` with `s` bound to `text`.
fn py_eval_with_s<'py>(
    py: Python<'py>,
    code: &str,
    text: &str,
) -> Result<Bound<'py, PyAny>, String> {
    let locals = PyDict::new(py);
    locals.set_item("s", text).map_err(|e| e.to_string())?;
    let globals = py_globals(py)?;
    let compiled = std::ffi::CString::new(code).unwrap_or_default();
    py.eval(compiled.as_c_str(), Some(&globals), Some(&locals))
        .map_err(|e| e.to_string())
}

/// The frozen `_fold_key`: NFKD, casefold, keep `isalnum` non-combining.
const PY_FOLD_KEY: &str = concat!(
    "\"\".join(c for c in unicodedata.normalize(\"NFKD\", s).casefold() ",
    "if c.isalnum() and not unicodedata.combining(c))"
);

/// `_fold_key(text)`.
fn fold_key(text: &str) -> Result<String, String> {
    Python::attach(|py| {
        let value = py_eval_with_s(py, PY_FOLD_KEY, text)?;
        value.extract::<String>().map_err(|e| e.to_string())
    })
}

/// `_metadata_key` after `str(value)`: NFKD, casefold, drop combining, then
/// the frozen `[^\W_]+` words joined by single spaces.
const PY_METADATA_KEY: &str = concat!(
    "\" \".join(re.findall(\"[^\\\\W_]+\", ",
    "\"\".join(c for c in unicodedata.normalize(\"NFKD\", s).casefold() ",
    "if not unicodedata.combining(c)), flags=re.UNICODE))"
);

/// `_metadata_key` of an already-`str()`ed value.
fn metadata_key_of_text(text: &str) -> Result<String, String> {
    Python::attach(|py| {
        let value = py_eval_with_s(py, PY_METADATA_KEY, text)?;
        value.extract::<String>().map_err(|e| e.to_string())
    })
}

/// `_lyric_tokens` of an already-`str()`ed value: the same fold, the frozen
/// word findall, the frozen token bound. A non-`str` never reaches here:
/// the interpreter's own `normalize() argument 2 must be str` TypeError has
/// already propagated from the normalize call.
const PY_LYRIC_TOKENS: &str = concat!(
    "re.findall(\"[^\\\\W_]+\", ",
    "\"\".join(c for c in unicodedata.normalize(\"NFKD\", s).casefold() ",
    "if not unicodedata.combining(c)), flags=re.UNICODE)"
);

/// `_lyric_tokens` of an already-`str()`ed value.
fn lyric_tokens_of_text(text: &str) -> Result<Vec<String>, String> {
    Python::attach(|py| {
        let value = py_eval_with_s(py, PY_LYRIC_TOKENS, text)?;
        value.extract::<Vec<String>>().map_err(|e| e.to_string())
    })
}

/// `_KARAOKE_WORD.finditer` spans, in code-point indices.
const PY_KARAOKE_SPANS: &str =
    "[m.span() for m in re.finditer(\"[^\\\\W_]+(?:['’][^\\\\W_]+)*\", s, flags=re.UNICODE)]";

/// The karaoke word spans of a line.
fn karaoke_spans(text: &str) -> Result<Vec<(usize, usize)>, String> {
    Python::attach(|py| {
        let value = py_eval_with_s(py, PY_KARAOKE_SPANS, text)?;
        value
            .extract::<Vec<(usize, usize)>>()
            .map_err(|e| e.to_string())
    })
}

/// The karaoke words of one heard record (`len(findall(word)) != 1` guard).
fn karaoke_words(text: &str) -> Result<Vec<String>, String> {
    karaoke_spans(text).map(|spans| {
        let chars: Vec<char> = text.chars().collect();
        spans
            .iter()
            .map(|(start, end)| chars[*start..*end].iter().collect())
            .collect()
    })
}

// ---------------------------------------------------------------------------
// difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
// ---------------------------------------------------------------------------

/// The longest match sweep of `find_longest_match` with no junk: the b2j
/// walk with the j2len chain, then the two no-junk extension loops.
fn find_longest_match(
    a: &[String],
    b: &[String],
    b2j: &B2J,
    alo: usize,
    ahi: usize,
    blo: usize,
    bhi: usize,
) -> (usize, usize, usize) {
    let mut besti = alo;
    let mut bestj = blo;
    let mut bestsize: usize = 0;
    let mut j2len: std::collections::HashMap<usize, usize> = std::collections::HashMap::new();
    // CPython's `for i in range(alo, ahi)` walk over `a[i]`; the index is
    // the decision (i - k + 1 names the match start).
    #[allow(clippy::needless_range_loop)]
    for i in alo..ahi {
        let mut newj2len: std::collections::HashMap<usize, usize> =
            std::collections::HashMap::new();
        if let Some(indices) = b2j.get(&a[i]) {
            for j in indices {
                if *j < blo {
                    continue;
                }
                if *j >= bhi {
                    break;
                }
                let k = j2len.get(&j.wrapping_sub(1)).copied().unwrap_or(0) + 1;
                newj2len.insert(*j, k);
                if k > bestsize {
                    besti = i + 1 - k;
                    bestj = j + 1 - k;
                    bestsize = k;
                }
            }
        }
        j2len = newj2len;
    }
    while besti > alo && bestj > blo && a[besti - 1] == b[bestj - 1] {
        besti -= 1;
        bestj -= 1;
        bestsize += 1;
    }
    while besti + bestsize < ahi
        && bestj + bestsize < bhi
        && a[besti + bestsize] == b[bestj + bestsize]
    {
        bestsize += 1;
    }
    (besti, bestj, bestsize)
}

/// The b2j mapping of `__chain_b` (no junk, autojunk off).
type B2J = std::collections::HashMap<String, Vec<usize>>;

fn chain_b(b: &[String]) -> B2J {
    let mut b2j: B2J = std::collections::HashMap::new();
    for (index, word) in b.iter().enumerate() {
        b2j.entry(word.clone()).or_default().push(index);
    }
    b2j
}

/// `get_matching_blocks`: the LIFO queue of `find_longest_match` calls, the
/// lexicographic sort, the non-adjacent merge and the trailing sentinel.
fn matching_blocks(a: &[String], b: &[String]) -> Vec<(usize, usize, usize)> {
    let b2j = chain_b(b);
    let la = a.len();
    let lb = b.len();
    let mut queue: Vec<(usize, usize, usize, usize)> = vec![(0, la, 0, lb)];
    let mut blocks: Vec<(usize, usize, usize)> = Vec::new();
    while let Some((alo, ahi, blo, bhi)) = queue.pop() {
        let (i, j, k) = find_longest_match(a, b, &b2j, alo, ahi, blo, bhi);
        if k > 0 {
            blocks.push((i, j, k));
            if alo < i && blo < j {
                queue.push((alo, i, blo, j));
            }
            if i + k < ahi && j + k < bhi {
                queue.push((i + k, ahi, j + k, bhi));
            }
        }
    }
    blocks.sort();
    let mut non_adjacent: Vec<(usize, usize, usize)> = Vec::new();
    let mut i1 = 0;
    let mut j1 = 0;
    let mut k1 = 0;
    for (i2, j2, k2) in blocks {
        if i1 + k1 == i2 && j1 + k1 == j2 {
            k1 += k2;
        } else {
            if k1 > 0 {
                non_adjacent.push((i1, j1, k1));
            }
            i1 = i2;
            j1 = j2;
            k1 = k2;
        }
    }
    if k1 > 0 {
        non_adjacent.push((i1, j1, k1));
    }
    non_adjacent.push((la, lb, 0));
    non_adjacent
}

// ---------------------------------------------------------------------------
// Value helpers for the shared folds and the cue model
// ---------------------------------------------------------------------------

/// The karaoke match spans of a line, bounded by the frozen token bound.
fn bounded_spans(line: &str) -> Result<Vec<(usize, usize)>, String> {
    Ok(karaoke_spans(line)?
        .into_iter()
        .take(KARAOKE_TOKENS_MAX)
        .collect())
}

/// UTF-16 code units of a code-point prefix (`encode("utf-16-le") // 2`).
fn utf16_units(prefix: &str) -> usize {
    prefix
        .chars()
        .map(|c| if (c as u32) > 0xFFFF { 2 } else { 1 })
        .sum()
}

/// One cue's `cue.end` / `cue.start` / `cue.text` attribute: the materialized
/// values are plain dicts and friends, and the interpreter names their type.
fn attribute(value: &Value, name: &str) -> Result<Value, String> {
    match value {
        Value::Object(_) if crate::pyconv::special_float(value).is_some() => Err(format!(
            "AttributeError: 'float' object has no attribute '{name}'"
        )),
        _ => Err(format!(
            "AttributeError: '{}' object has no attribute '{}'",
            type_name(value),
            name
        )),
    }
}

/// `LrcCue.__repr__` spelled as the class spells it. The template is the
/// frozen class's own `%r` layout with `{}` placeholders.
// recorded-literal: the frozen LrcCue.__repr__ format, the class spells it with %r fields
fn lrc_cue_repr(start: f64, end: f64, text: &str, provenance: &Value) -> String {
    format!(
        "LrcCue(start={}, end={}, text={}, provenance={}, language=None)",
        py_float_repr(start),
        py_float_repr(end),
        py_str_repr(text),
        py_repr(provenance)
    )
}

/// The recorder's encoding of a cue value: the class name and the instance's
/// repr, which materializes back into the live object (`pyconv::into_py`).
// recorded-literal: the frozen LrcCue.__repr__ format, the class spells it with %r fields
fn lrc_cue_marker(start: f64, end: f64, text: &str, provenance: &Value) -> Value {
    let mut map = Map::new();
    map.insert("$repr".to_string(), json!("LrcCue"));
    map.insert(
        "text".to_string(),
        json!(lrc_cue_repr(start, end, text, provenance)),
    );
    Value::Object(map)
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `parse_lrc` (`lyrics_sync.py:233`).
///
/// `duration` defaults to `None` in the source (an explicit `None` behaves
/// the same), `provenance` to `"local"` when the argument is left out (an
/// explicit `None` is stored as the cue's provenance).
pub fn parse_lrc(
    content: serde_json::Value,
    duration: Option<serde_json::Value>,
    provenance: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    // The frozen isinstance guard: a missing or non-str document, or one
    // over the byte cap, is refused with the frozen sentence.
    let text = match &content {
        Value::String(s) => s.clone(),
        _ => return Err(format!("ValueError: {LRC_REFUSAL}")),
    };
    if text.chars().count() as i64 > MAX_RECORD_BYTES {
        return Err(format!("ValueError: {LRC_REFUSAL}"));
    }
    let provenance = match provenance {
        Some(value) => value,
        None => json!("local"),
    };
    let mut lines: Vec<(f64, String)> = Vec::new();
    for line in splitlines_bounded(&text, MAX_LRC_LINES) {
        let mut remainder = py_strip(&line).to_string();
        let mut stamps: Vec<f64> = Vec::new();
        loop {
            match lrc_line_match(&remainder) {
                None => break,
                Some((mins, secs, fraction, rest)) => {
                    if secs >= 60 {
                        break;
                    }
                    // `(fraction or "0")`
                    // `(fraction or "0")`
                    let decimal: String = fraction.unwrap_or_else(|| "0".to_string());
                    // `(...).ljust(3, "0")[:3]`
                    let mut padded = decimal.clone();
                    while padded.chars().count() < 3 {
                        padded.push('0');
                    }
                    let padded: String = padded.chars().take(3).collect();
                    let decimal_value: i64 = padded.parse().unwrap_or(0);
                    // `60 * int(mins) + int(secs) + int(decimal) / 1000`
                    let stamp = (60 * mins + secs) as f64 + decimal_value as f64 / 1000.0;
                    stamps.push(stamp);
                    remainder = py_strip(&rest).to_string();
                }
            }
        }
        let lyric = py_strip(&remainder).to_string();
        if stamps.is_empty() || lyric.is_empty() {
            continue;
        }
        if lyric.starts_with('[') && lyric.ends_with(']') {
            continue;
        }
        let lyric = if lyric.chars().count() > LYRIC_CHAR_LIMIT {
            lyric.chars().take(LYRIC_CHAR_LIMIT).collect()
        } else {
            lyric
        };
        for stamp in stamps {
            // `if 0 <= stamp <= STAMP_WINDOW_SECONDS`
            if 0.0 <= stamp && stamp <= STAMP_WINDOW_SECONDS as f64 {
                lines.push((stamp, lyric.clone()));
            }
        }
    }
    let lines = set_order_sorted(&lines);
    let lines = &lines[..lines.len().min(MAX_CUE_LINES)];
    let mut cues: Vec<Value> = Vec::with_capacity(lines.len());
    for (index, (stamp, text)) in lines.iter().enumerate() {
        let following = match lines.get(index + 1) {
            Some((next, _)) => *next,
            None => stamp + CUE_FALLBACK_SECONDS,
        };
        let following = match &duration {
            Some(value) if !value.is_null() => {
                py_min2(&json!(following), &json!(py_to_float(value)?))?
            }
            _ => json!(following),
        };
        // `max(stamp + 0.1, min(stamp + 12, following))`
        let inner = py_min2(&json!(stamp + MAX_CUE_SECONDS), &following)?;
        let end = py_max2(&json!(stamp + MIN_CUE_SECONDS), &inner)?;
        let end = num(&end).unwrap_or(f64::NAN);
        cues.push(lrc_cue_marker(*stamp, end, text, &provenance));
    }
    Ok(Value::Array(cues))
}

/// The frozen `_LRC_LINE.match`: `^\[(\d{1,3}):(\d{2})(?:\.(\d{1,3}))?\](.*)$`
/// with the interpreter's greedy backtracking, on code points. The remainder
/// never holds a line boundary, so `$` is the end of the string.
fn lrc_line_match(remainder: &str) -> Option<(i64, i64, Option<String>, String)> {
    let chars: Vec<char> = remainder.chars().collect();
    let at = |index: usize| chars.get(index).copied();
    let digit = |index: usize| at(index).is_some_and(|c| c.is_ascii_digit());
    let span_text =
        |from: usize, width: usize| -> String { chars[from..from + width].iter().collect() };
    if at(0) != Some('[') {
        return None;
    }
    // (\d{1,3}): greedy, backtracking to the colon.
    let mut mins: Option<(i64, usize)> = None;
    for width in (1..=3).rev() {
        if !(1..=width).all(digit) {
            continue;
        }
        if at(width + 1) == Some(':') {
            mins = Some((span_text(1, width).parse().unwrap_or(0), width));
            break;
        }
    }
    let (mins, mins_width) = mins?;
    let base = mins_width + 2; // past '[', the digits and ':'
    // (\d{2}): exactly two.
    if !digit(base) || !digit(base + 1) {
        return None;
    }
    let secs: i64 = span_text(base, 2).parse().unwrap_or(0);
    let cursor = base + 2;
    // (?:\.(\d{1,3}))? greedy with backtracking to the ']'.
    let mut fraction: Option<(String, usize)> = None;
    if at(cursor) == Some('.') {
        for width in (1..=3).rev() {
            if (1..=width).all(|offset| digit(cursor + offset))
                && at(cursor + width + 1) == Some(']')
            {
                fraction = Some((span_text(cursor + 1, width), width));
                break;
            }
        }
    }
    let rest_start = match &fraction {
        Some((_, width)) => cursor + width + 2, // past '.', the digits and ']'
        None => {
            if at(cursor) != Some(']') {
                return None;
            }
            cursor + 1
        }
    };
    Some((
        mins,
        secs,
        fraction.map(|(text, _)| text),
        chars[rest_start..].iter().collect(),
    ))
}

fn py_iter(value: &Value) -> Result<Vec<Value>, String> {
    match value {
        Value::Array(items) => Ok(items.clone()),
        Value::String(text) => Ok(text.chars().map(|c| json!(c.to_string())).collect()),
        Value::Object(_)
            if matches!(
                marker_key(value),
                Some("$bytes" | "$set" | "$tuple" | "$dict" | "$utf16" | "$codepoints")
            ) =>
        {
            Python::attach(|py| {
                let object = crate::pyconv::to_py(py, value).map_err(|e| e.to_string())?;
                object
                    .bind(py)
                    .try_iter()
                    .map_err(|e| e.to_string())?
                    .map(|item| crate::pyconv::from_py(&item.map_err(|e| e.to_string())?))
                    .collect()
            })
        }
        Value::Object(o) if type_name(value) == "dict" => {
            Ok(o.keys().map(|key| json!(key)).collect())
        }
        _ => Err(format!(
            "TypeError: '{}' object is not iterable",
            type_name(value)
        )),
    }
}

/// Port of `cue_at` (`lyrics_sync.py:282`).
pub fn cue_at(
    cues: serde_json::Value,
    position: serde_json::Value,
) -> Result<serde_json::Value, String> {
    if !truthy(&cues) {
        return Ok(Value::Null);
    }
    if py_lt(&position, &json!(0))? {
        return Ok(Value::Null);
    }
    // `starts = [cue.start for cue in cues]`: the attribute is named for the
    // interpreter, so a non-cue element (every materialized value) refuses.
    let elements = py_iter(&cues)?;
    let mut starts: Vec<Value> = Vec::with_capacity(elements.len());
    for element in &elements {
        starts.push(attribute(element, "start")?);
    }
    // `bisect_right(starts, position) - 1` with the interpreter's walk.
    let mut lo = 0usize;
    let mut hi = starts.len();
    while lo < hi {
        let mid = (lo + hi) / 2;
        if py_lt(&position, &starts[mid])? {
            hi = mid;
        } else {
            lo = mid + 1;
        }
    }
    if lo == 0 {
        return Ok(Value::Null);
    }
    let index = lo - 1;
    let cue = &elements[index];
    let end = attribute(cue, "end")?;
    if py_lt(&position, &end)? {
        return Ok(cue.clone());
    }
    Ok(Value::Null)
}

/// Port of `aligned_karaoke_word_anchors` (`lyrics_sync.py:306`).
///
/// `window_seconds` defaults to `KARAOKE_WINDOW_MIN` in the source; an
/// explicit `None` crosses as `Some(Value::Null)` and trips the type guard.
pub fn aligned_karaoke_word_anchors(
    lyric_line: serde_json::Value,
    observed_words: serde_json::Value,
    capture_end_epoch_ms: serde_json::Value,
    window_seconds: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    let window = match &window_seconds {
        Some(value) => value.clone(),
        None => json!(KARAOKE_WINDOW_MIN),
    };
    // The frozen input-shape and window-bounds guard, guard for guard.
    let line = match &lyric_line {
        Value::String(s) if (KARAOKE_LINE_MIN..=KARAOKE_LINE_MAX).contains(&s.chars().count()) => {
            s.clone()
        }
        _ => return Ok(json!([])),
    };
    let words = match &observed_words {
        Value::Array(items) => items.clone(),
        _ => return Ok(json!([])),
    };
    if !is_int(&capture_end_epoch_ms) {
        return Ok(json!([]));
    }
    let capture_end = int_of(&capture_end_epoch_ms).unwrap_or(0);
    if capture_end <= 0 {
        return Ok(json!([]));
    }
    if !is_int(&window) && !is_float(&window) {
        return Ok(json!([]));
    }
    if !py_finite(&window)? {
        return Ok(json!([]));
    }
    let window_value = match num(&window) {
        Some(value) => value,
        None => return Ok(json!([])),
    };
    // `not 1 <= window_seconds <= KARAOKE_WINDOW_MAX`
    if !py_le(&json!(1), &window)? || !py_le(&window, &json!(KARAOKE_WINDOW_MAX))? {
        return Ok(json!([]));
    }

    // The lyric tokens: the karaoke word spans with the frozen bound, then
    // the fold key, then the empty folds drop.
    let spans = bounded_spans(&line)?;
    let chars: Vec<char> = line.chars().collect();
    let mut lyric_tokens: Vec<((usize, usize), String)> = Vec::new();
    for (start, end) in spans {
        let word: String = chars[start..end].iter().collect();
        let folded = fold_key(&word)?;
        if !folded.is_empty() {
            lyric_tokens.push(((start, end), folded));
        }
    }
    if lyric_tokens.len() < KARAOKE_MIN_PAIRS {
        return Ok(json!([]));
    }

    // The heard words: the frozen record validation, then the fold and the
    // float start the epoch math uses.
    let mut heard: Vec<(String, f64)> = Vec::new();
    for record in words.iter().take(KARAOKE_WORDS_MAX) {
        let text = match record.get("text") {
            Some(value) => value,
            None => continue,
        };
        let start = match record.get("start") {
            Some(value) => value.clone(),
            None => Value::Null,
        };
        let end = match record.get("end") {
            Some(value) => value.clone(),
            None => Value::Null,
        };
        let word = match text {
            Value::String(s) if s.chars().count() <= KARAOKE_WORD_CHARS_MAX => s.clone(),
            _ => continue,
        };
        if karaoke_words(&word)?.len() != 1 {
            continue;
        }
        if !is_float(&start) && !is_int(&start) {
            continue;
        }
        if !is_float(&end) && !is_int(&end) {
            continue;
        }
        if !py_finite(&start)? || !py_finite(&end)? {
            continue;
        }
        let start_value = num(&start).unwrap_or(f64::NAN);
        let end_value = num(&end).unwrap_or(f64::NAN);
        // `not 0 <= start < end <= window_seconds + KARAOKE_WINDOW_SLACK`
        if !(0.0 <= start_value
            && start_value < end_value
            && end_value <= window_value + KARAOKE_WINDOW_SLACK)
        {
            continue;
        }
        let normalized = fold_key(&word)?;
        if !normalized.is_empty() {
            heard.push((normalized, py_to_float(&start)?));
        }
    }
    if heard.len() < KARAOKE_MIN_PAIRS {
        return Ok(json!([]));
    }

    // The SequenceMatcher blocks over the folded tokens and the heard folds.
    let a: Vec<String> = lyric_tokens.iter().map(|(_, text)| text.clone()).collect();
    let b: Vec<String> = heard.iter().map(|(word, _)| word.clone()).collect();
    let blocks = matching_blocks(&a, &b);
    let mut pairs: Vec<(usize, usize)> = Vec::new();
    for (block_a, block_b, size) in blocks {
        for offset in 0..size {
            pairs.push((block_a + offset, block_b + offset));
        }
    }
    // `len(pairs) < 2 or len(pairs) / len(heard) < .4 or < 2 distinct folds>`
    if pairs.len() < KARAOKE_MIN_PAIRS {
        return Ok(json!([]));
    }
    if (pairs.len() as f64) / (heard.len() as f64) < KARAOKE_COVERAGE_FLOOR {
        return Ok(json!([]));
    }
    let distinct: std::collections::HashSet<&str> =
        pairs.iter().map(|(_, j)| heard[*j].0.as_str()).collect();
    if distinct.len() < KARAOKE_DISTINCT_VOICES {
        return Ok(json!([]));
    }

    // The anchors: strictly increasing capture-clock epochs, UTF-16 offsets.
    let mut anchors: Vec<Value> = Vec::new();
    let mut last_epoch: i128 = -1;
    for (line_index, heard_index) in pairs {
        let (start, end) = lyric_tokens[line_index].0;
        let heard_start = heard[heard_index].1;
        let delta = py_round_to_int((window_value - heard_start) * EPOCH_MS_PER_SECOND)?;
        let epoch = capture_end as i128 - delta;
        if epoch <= last_epoch {
            continue;
        }
        let start_units = utf16_units(&chars[..start].iter().collect::<String>());
        let end_units = utf16_units(&chars[..end].iter().collect::<String>());
        let mut anchor = Map::new();
        anchor.insert("start".to_string(), json!(start_units));
        anchor.insert("end".to_string(), json!(end_units));
        anchor.insert("epoch_ms".to_string(), json_int(epoch));
        anchors.push(Value::Object(anchor));
        last_epoch = epoch;
    }
    if anchors.len() >= KARAOKE_MIN_PAIRS {
        Ok(Value::Array(anchors))
    } else {
        Ok(json!([]))
    }
}

/// `math.isfinite(x)` for the value shapes the guard chain sees: an int is
/// finite when the interpreter can carry it (the huge ones overflow to the
/// interpreter's own refusal), a float by its bits.
fn py_finite(v: &Value) -> Result<bool, String> {
    match crate::pyconv::special_float(v) {
        Some(f) => Ok(f.is_finite()),
        None => {
            if let Some(digits) = int_digits(v) {
                // Python converts before asking: past 2**1024 it refuses.
                if digits.trim_start_matches('-').len() > 309 {
                    return Err("OverflowError: int too large to convert to float".to_string());
                }
                return Ok(true);
            }
            match v {
                Value::Number(n) => Ok(n.as_f64().is_some_and(|f| f.is_finite())),
                _ => Ok(false),
            }
        }
    }
}

/// The digit text of a Python int value (`$int` markers included).
fn int_digits(v: &Value) -> Option<String> {
    match v {
        Value::Number(n) if !n.is_f64() => Some(n.to_string()),
        Value::Object(o) if o.len() == 1 => {
            o.get("$int").and_then(Value::as_str).map(str::to_string)
        }
        _ => None,
    }
}

/// A Python int as a JSON value: the plain number inside i64, the
/// recorder's own `$int` marker beyond it.
fn json_int(value: i128) -> Value {
    match i64::try_from(value) {
        Ok(fits) => json!(fits),
        Err(_) => {
            let mut map = Map::new();
            map.insert("$int".to_string(), json!(value.to_string()));
            Value::Object(map)
        }
    }
}

/// Port of `metadata_key` (`lyrics_sync.py:391`).
pub fn metadata_key(value: serde_json::Value) -> Result<serde_json::Value, String> {
    // `str(value)` first, so a non-str folds by its spelling.
    let text = py_str(&value);
    Ok(json!(metadata_key_of_text(&text)?))
}

/// Port of `matches_record` (`lyrics_sync.py:398`).
pub fn matches_record(
    record: serde_json::Value,
    title: serde_json::Value,
    artist: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // `record.get("trackName", "")`: the attribute is named for the
    // interpreter, so a non-dict record refuses before any folding.
    let missing = Value::String(String::new());
    let track = dict_get(&record, &json!("trackName"), &missing)?;
    if metadata_key_of_text(&py_str(&track))? != metadata_key_of_text(&py_str(&title))? {
        return Ok(json!(false));
    }
    let artist_field = dict_get(&record, &json!("artistName"), &missing)?;
    Ok(json!(
        metadata_key_of_text(&py_str(&artist_field))? == metadata_key_of_text(&py_str(&artist))?
    ))
}

/// `dict.get(key, default)`: a plain mapping's str key, a `$dict` mapping's
/// key by equality, the interpreter's AttributeError elsewhere.
fn dict_get(record: &Value, key: &Value, default: &Value) -> Result<Value, String> {
    match record {
        Value::Object(o) if type_name(record) == "dict" => {
            if marker_key(record) == Some("$dict")
                && let Some(pairs) = o.get("$dict").and_then(Value::as_array)
            {
                for pair in pairs {
                    if let Some([k, v]) = pair.as_array().map(Vec::as_slice)
                        && py_eq(k, key)
                    {
                        return Ok(v.clone());
                    }
                }
            } else if let Some(found) = key.as_str().and_then(|k| o.get(k)) {
                return Ok(found.clone());
            }
            Ok(default.clone())
        }
        other => Err(format!(
            "AttributeError: '{}' object has no attribute 'get'",
            type_name(other)
        )),
    }
}

/// Port of `clean_plain` (`lyrics_sync.py:406`).
pub fn clean_plain(raw: serde_json::Value) -> Result<serde_json::Value, String> {
    let text = match &raw {
        Value::String(s) => s.clone(),
        _ => return Ok(json!([])),
    };
    let mut cleaned: Vec<Value> = Vec::new();
    for row in splitlines_bounded(&text, PLAIN_ROWS_MAX) {
        // `" ".join(row.strip().split())`
        let line = py_split_whitespace(py_strip(&row)).join(" ");
        let length = line.chars().count();
        if (PLAIN_LINE_MIN..=PLAIN_LINE_MAX).contains(&length)
            && !(line.starts_with('[') && line.ends_with(']'))
        {
            cleaned.push(json!(line));
        }
        if cleaned.len() >= PLAIN_LINES_MAX {
            break;
        }
    }
    Ok(Value::Array(cleaned))
}

/// Port of `lyric_tokens` (`lyrics_sync.py:421`).
pub fn lyric_tokens(text: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen normalize requires a str: the interpreter's own TypeError
    // (`normalize() argument 2 must be str, not X`) names the value.
    let plain = match &text {
        Value::String(s) => s.clone(),
        other => {
            return Err(format!(
                "TypeError: normalize() argument 2 must be str, not {}",
                c_type_name(other)
            ));
        }
    };
    let tokens = lyric_tokens_of_text(&plain)?;
    let tokens: Vec<Value> = tokens
        .into_iter()
        .take(MATCH_TOKENS_MAX)
        .map(Value::String)
        .collect();
    Ok(Value::Array(tokens))
}

/// Port of `srt_timestamp` (`lyrics_sync.py:428`).
pub fn srt_timestamp(seconds: serde_json::Value) -> Result<serde_json::Value, String> {
    // `ms = max(0, int(round(seconds * 1000)))`: int*int stays an int, a
    // str/list repeat, and every other `*` pair or non-roundable type is
    // refused with the interpreter's own spelling.
    let product = py_mul_int(&seconds, 1000)?;
    let rounded = match &product {
        Product::Int(value) => *value,
        Product::Float(value) => py_round_to_int(*value)?,
        Product::Unroundable(name) => {
            return Err(format!(
                "TypeError: type {name} doesn't define __round__ method"
            ));
        }
    };
    let ms = if rounded < 0 { 0 } else { rounded };
    let hours = ms / SRT_MS_PER_HOUR;
    let minutes = (ms / SRT_MS_PER_MINUTE) % 60;
    let secs = (ms / SRT_MS_PER_SECOND) % 60;
    let millis = ms % SRT_MS_PER_SECOND;
    Ok(json!(format!(
        "{hours:02}:{minutes:02}:{secs:02},{millis:03}"
    )))
}

/// Python `x * 1000` where 1000 is an int: numbers multiply (an int stays
/// an int), a str and a list repeat by the int, everything else raises the
/// interpreter's operand error named for the left value.
enum Product {
    Int(i128),
    Float(f64),
    /// A type `round()` refuses (`str`, `list`).
    Unroundable(String),
}

fn py_mul_int(left: &Value, times: i64) -> Result<Product, String> {
    let times = times as i128;
    match left {
        Value::Null => {
            Err("TypeError: unsupported operand type(s) for *: 'NoneType' and 'int'".to_string())
        }
        Value::Bool(b) => Ok(Product::Int(i128::from(u8::from(*b)) * times)),
        Value::Number(n) if !n.is_f64() => {
            let value = n
                .as_i128()
                .ok_or_else(|| "OverflowError: int too large for the port".to_string())?;
            value
                .checked_mul(times)
                .map(Product::Int)
                .ok_or_else(|| "OverflowError: int too large for the port".to_string())
        }
        Value::Number(_) => Ok(Product::Float(
            crate::pyconv::special_float(left).unwrap_or(left.as_f64().unwrap_or(f64::NAN))
                * times as f64,
        )),
        Value::String(_) | Value::Array(_) => Ok(Product::Unroundable(type_name(left))),
        Value::Object(_)
            if matches!(
                marker_key(left),
                Some("$tuple" | "$bytes" | "$utf16" | "$codepoints")
            ) =>
        {
            Ok(Product::Unroundable(type_name(left)))
        }
        Value::Object(_) => match crate::pyconv::special_float(left) {
            Some(f) => Ok(Product::Float(f * times as f64)),
            None => {
                if let Some(digits) = int_digits(left) {
                    digits
                        .parse::<i128>()
                        .ok()
                        .and_then(|value| value.checked_mul(times))
                        .map(Product::Int)
                        .ok_or_else(|| "OverflowError: int too large for the port".to_string())
                } else {
                    Err(format!(
                        "TypeError: unsupported operand type(s) for *: '{}' and 'int'",
                        type_name(left)
                    ))
                }
            }
        },
    }
}

/// Port of `srt_cue_blocks` (`lyrics_sync.py:440`).
///
/// `translations` defaults to `None` and `include_original` to `True` in
/// the source; both keep their truthiness, so an explicit `None` behaves
/// like the absent default.
pub fn srt_cue_blocks(
    cues: serde_json::Value,
    translations: Option<serde_json::Value>,
    include_original: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    let translations = translations.unwrap_or(Value::Null);
    let include_original = include_original.unwrap_or(Value::Null);
    let elements = py_iter(&cues)?;
    let mut lines: Vec<Value> = Vec::new();
    for (position, cue) in elements.iter().enumerate() {
        let index = position + 1; // `enumerate(cues, 1)`
        let end = attribute(cue, "end")?;
        let start = attribute(cue, "start")?;
        // `if cue.end <= cue.start: continue`
        if py_le(&end, &start)? {
            continue;
        }
        // `translated = translations.get(i) if translations else None`
        let translated = match &translations {
            value if truthy(value) => dict_get(value, &json!(index), &Value::Null)?,
            _ => Value::Null,
        };
        // `text = cue.text if include_original or not translated else ""`
        let text = if truthy(&include_original) || !truthy(&translated) {
            attribute(cue, "text")?
        } else {
            json!("")
        };
        // `if translated: text += ("\n" if text else "") + translated`
        let text = if truthy(&translated) {
            let text = py_str(&text);
            if text.is_empty() {
                py_str(&translated)
            } else {
                format!("{text}\n{}", py_str(&translated))
            }
        } else {
            py_str(&text)
        };
        lines.push(json!(format!(
            "{index}\n{} --> {}\n{text}\n",
            srt_timestamp(start.clone())?,
            srt_timestamp(end.clone())?
        )));
    }
    Ok(Value::Array(lines))
}
