//! The Rust port of `worker.py`.
//!
//! Every function is a faithful port of the frozen decision surface: identical
//! guard order, identical thresholds, identical strings. The Python semantics
//! that matter here (truthiness, `and`/`or` order, comparisons with the
//! interpreter's TypeError spellings, `float()`/`int()`/`len()`/iteration
//! rules, `str.strip()`, `str()`/`repr()` and banker's rounding) are
//! reproduced in the helpers below. The interpreter's own `os`, `shutil` and
//! `json` answer what the frozen lines ask of them, exactly as `remote-gpu-rs`
//! delegates them, and the original's own exception classes are raised by
//! their dotted path.

#![forbid(unsafe_code)]

use pyo3::prelude::*;
use serde_json::{Map, Value, json};
use std::cmp::Ordering;

// ---------------------------------------------------------------------------
// Frozen constants (quoted from worker.py)
// ---------------------------------------------------------------------------

/// The frozen module's own name, for its exception classes.
const MODULE: &str = "worker";
const SAMPLE_RATE: i64 = 16_000;
const WINDOW_MS_MIN: i64 = 2_000;
const WINDOW_MS_MAX: i64 = 20_000;
const WINDOW_MS_MAX_S: f64 = WINDOW_MS_MAX as f64 / 1000.0;
const POSITION_MS_MAX: i128 = 6 * 3600 * 1000;
const MAX_COUNTER_DIGITS: usize = 20;
const U64_MAX: i128 = (2i128 << 63) - 1;
const U32_MAX: i128 = (2i128 << 31) - 1;
const MAX_CUES: usize = 64;
const MAX_CUE_TEXT_BYTES: usize = 400;
const MAX_WORDS: usize = 256;
const MAX_WORDS_PER_SEGMENT: usize = 64;
const NATIVE_MAX_ENTRIES: usize = 1024;
/// Segment rounding may sit one sample past the audio.
const TOLERANCE_S: f64 = 0.001;
const IDENTITY_KEYS: [&str; 4] = ["media", "epoch", "revision", "generation"];
const DEVICES: [&str; 2] = ["cpu", "cuda"];
const BACKENDS: [&str; 2] = ["faster-whisper", "whisper-cpp"];
const ENTRY_FIELDS: [&str; 4] = ["offsets", "text", "timestamps", "tokens"];
const TOKEN_FIELDS: [&str; 6] = ["offsets", "text", "timestamps", "id", "p", "t_dtw"];
const NON_SPEECH_MARKER: &str = "[BLANK_AUDIO]";
const STDIO_PATHS: [&str; 4] = ["-", "/dev/stdin", "/dev/stdout", "/dev/stderr"];

// ---------------------------------------------------------------------------
// Python semantics helpers
// ---------------------------------------------------------------------------

/// `{key: value, ...}` in the ported insertion order.
fn obj(pairs: Vec<(&str, Value)>) -> Value {
    let mut map = Map::new();
    for (k, v) in pairs {
        map.insert(k.to_string(), v);
    }
    Value::Object(map)
}

/// The recorder's marker a one-key object stands for, when it has one.
fn marker(v: &Value) -> Option<&str> {
    match v {
        Value::Object(o) if o.len() == 1 => o
            .keys()
            .next()
            .map(String::as_str)
            .filter(|k| k.starts_with('$')),
        _ => None,
    }
}

/// Python `type(x).__name__` for the value shapes this surface sees.
fn type_name(v: &Value) -> String {
    match v {
        Value::Null => "NoneType".to_string(),
        Value::Bool(_) => "bool".to_string(),
        Value::Number(n) => if n.is_f64() { "float" } else { "int" }.to_string(),
        Value::String(_) => "str".to_string(),
        Value::Array(_) => "list".to_string(),
        Value::Object(_) => match marker(v) {
            Some("$float") | Some("$num") => "float".to_string(),
            Some("$int") => "int".to_string(),
            Some("$tuple") => "tuple".to_string(),
            Some("$set") => "set".to_string(),
            Some("$bytes") => "bytes".to_string(),
            Some("$utf16") | Some("$codepoints") => "str".to_string(),
            Some("$path") => "PosixPath".to_string(),
            _ => "dict".to_string(),
        },
    }
}

/// Python truthiness of the decoded value.
fn truthy(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(b) => *b,
        Value::Number(n) => n.as_f64().is_some_and(|f| f != 0.0),
        Value::String(s) => !s.is_empty(),
        Value::Array(a) => !a.is_empty(),
        // The special floats keep Python's truthiness: NaN is truthy, the
        // infinities are truthy and -0.0 is falsy.
        Value::Object(o) => match crate::pyconv::special_float(v) {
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

/// The number a Python numeric value carries: a bool is an int, and the special
/// floats stand for the numbers they encode.
fn num(v: &Value) -> Option<f64> {
    match v {
        Value::Bool(b) => Some(if *b { 1.0 } else { 0.0 }),
        Value::Number(n) => n.as_f64(),
        Value::Object(_) => crate::pyconv::special_float(v),
        _ => None,
    }
}

/// Python `type(x) is int`: an int, never a bool.
fn is_int(v: &Value) -> bool {
    match v {
        Value::Bool(_) => false,
        Value::Number(n) => !n.is_f64(),
        Value::Object(o) => o.len() == 1 && o.contains_key("$int"),
        _ => false,
    }
}

/// Python `type(x) in (int, float)`: an int or a float, never a bool.
fn is_int_or_float(v: &Value) -> bool {
    match v {
        Value::Bool(_) => false,
        Value::Number(_) => true,
        Value::Object(o) => {
            o.len() == 1
                && (o.contains_key("$int") || o.contains_key("$num") || o.contains_key("$float"))
        }
        _ => false,
    }
}

/// A str the port cannot hold in a Rust `String`: one with a lone surrogate. It
/// is a str to the interpreter, so the frozen lines accept it and refuse its
/// text later.
fn is_surrogate(v: &Value) -> bool {
    matches!(marker(v), Some("$utf16") | Some("$codepoints"))
}

/// Python `isinstance(x, dict)`.
fn is_dict(v: &Value) -> bool {
    match v {
        Value::Object(o) => marker(v).is_none() && !(o.len() == 1 && o.contains_key("$undefined")),
        _ => false,
    }
}

/// The entries of a Python dict with string keys.
fn dict(v: &Value) -> Option<&Map<String, Value>> {
    match v {
        Value::Object(o) if marker(v).is_none() => Some(o),
        _ => None,
    }
}

/// The items of a Python list or tuple.
fn items(v: &Value) -> Option<&[Value]> {
    match v {
        Value::Array(a) => Some(a),
        Value::Object(o) if o.len() == 1 => {
            o.get("$tuple").and_then(Value::as_array).map(Vec::as_slice)
        }
        _ => None,
    }
}

/// Python's whitespace, which the C0 separators Rust leaves out also count as.
fn py_is_space(c: char) -> bool {
    c.is_whitespace() || matches!(c, '\u{1c}'..='\u{1f}')
}

/// Python `str.strip()`.
fn py_strip(s: &str) -> &str {
    s.trim_matches(py_is_space)
}

/// Python `len(x)`: characters for a str, elements for a sequence, keys for a
/// dict, bytes for bytes, and the interpreter's refusal for anything else.
fn py_len(v: &Value) -> Result<usize, String> {
    match v {
        Value::String(s) => Ok(s.chars().count()),
        Value::Array(a) => Ok(a.len()),
        Value::Object(o) => match (o.len(), marker(v)) {
            // A dict with string keys, or a marker that stands for a sequence:
            // the entries of the one-key mapping are its items.
            (1, Some("$tuple" | "$set" | "$bytes" | "$utf16" | "$codepoints")) => Ok(o
                .values()
                .next()
                .and_then(Value::as_array)
                .map_or(0, Vec::len)),
            (_, None) => Ok(o.len()),
            _ => Err(format!(
                "TypeError: object of type '{}' has no len()",
                type_name(v)
            )),
        },
        other => Err(format!(
            "TypeError: object of type '{}' has no len()",
            type_name(other)
        )),
    }
}

/// Python iteration: a list or tuple yields its items, a dict its keys, a string
/// its characters, and anything else raises the iteration error.
fn py_iter(v: &Value) -> Result<Vec<Value>, String> {
    match v {
        Value::Array(a) => Ok(a.clone()),
        Value::String(s) => Ok(s.chars().map(|c| json!(c.to_string())).collect()),
        Value::Object(o) => match marker(v) {
            None => Ok(o.keys().map(|k| json!(k.clone())).collect()),
            Some("$tuple") => Ok(o
                .get("$tuple")
                .and_then(Value::as_array)
                .cloned()
                .unwrap_or_default()),
            // A lone-surrogate string's characters are strings too, and the
            // first of them is already refused by the shape check: one item
            // stands for a non-empty string, none for an empty one.
            Some("$utf16") | Some("$codepoints") => Ok(vec![v.clone()]),
            // Python iterates bytes as their byte values (CP166: the port
            // refused them, while the original walks the ints).
            Some("$bytes") => Ok(o
                .get("$bytes")
                .and_then(Value::as_array)
                .cloned()
                .unwrap_or_default()),
            // A set iterates its items (CP170 deep probe: the port refused
            // the set, while the original's loop simply yields none for an
            // empty one and the post-loop code runs).
            Some("$set") => Ok(o
                .get("$set")
                .and_then(Value::as_array)
                .cloned()
                .unwrap_or_default()),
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

/// Python `mapping[key]` for a string key: the interpreter's KeyError for a
/// missing key and its subscript refusals for the rest.
fn py_index<'a>(v: &'a Value, key: &str) -> Result<&'a Value, String> {
    match v {
        Value::Object(_) if is_dict(v) => dict(v)
            .and_then(|d| d.get(key))
            .ok_or_else(|| format!("KeyError: '{}'", key)),
        Value::String(_) => {
            Err("TypeError: string indices must be integers, not 'str'".to_string())
        }
        Value::Array(_) => {
            Err("TypeError: list indices must be integers or slices, not str".to_string())
        }
        Value::Object(o) if o.len() == 1 && o.contains_key("$tuple") => {
            Err("TypeError: tuple indices must be integers or slices, not str".to_string())
        }
        // A bytes value is subscriptable by int, so the interpreter refuses
        // the string index by its own message (CP170 deep probe).
        Value::Object(o) if o.len() == 1 && o.contains_key("$bytes") => {
            Err("TypeError: byte indices must be integers or slices, not str".to_string())
        }
        other => Err(format!(
            "TypeError: '{}' object is not subscriptable",
            type_name(other)
        )),
    }
}

/// Python `mapping.get(key)`: the entry or None, and the interpreter's
/// AttributeError for an object without the method.
fn py_get<'a>(v: &'a Value, key: &str) -> Result<Option<&'a Value>, String> {
    match v {
        Value::Object(_) if is_dict(v) => Ok(py_index(v, key).ok()),
        other => Err(format!(
            "AttributeError: '{}' object has no attribute 'get'",
            type_name(other)
        )),
    }
}

/// Python `==` on the decoded values: numbers compare across int and float,
/// lists and dicts structurally, and every other pair is unequal.
fn py_eq(a: &Value, b: &Value) -> bool {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        // NaN equals nothing, not even itself, and -0.0 equals 0.
        return x == y;
    }
    match (a, b) {
        (Value::Null, Value::Null) => true,
        (Value::String(x), Value::String(y)) => x == y,
        (Value::Array(x), Value::Array(y)) => {
            x.len() == y.len() && x.iter().zip(y).all(|(p, q)| py_eq(p, q))
        }
        (Value::Object(x), Value::Object(y)) => {
            x.len() == y.len() && x.iter().all(|(k, v)| y.get(k).is_some_and(|w| py_eq(v, w)))
        }
        _ => false,
    }
}

/// The interpreter's comparison refusal, named for both operands.
fn cmp_error(op: &str, a: &Value, b: &Value) -> String {
    format!(
        "TypeError: '{}' not supported between instances of '{}' and '{}'",
        op,
        type_name(a),
        type_name(b)
    )
}

/// Python `<`, `<=`, `>` and `>=` on the decoded values. Only the number
/// comparisons this surface makes are needed; everything else is the
/// interpreter's refusal.
fn py_order(op: &str, a: &Value, b: &Value) -> Result<bool, String> {
    match (py_num(a), py_num(b)) {
        (Some(x), Some(y)) => Ok(match py_num_order(x, y) {
            Some(ordering) => match op {
                "<" => ordering == Ordering::Less,
                "<=" => ordering != Ordering::Greater,
                ">" => ordering == Ordering::Greater,
                _ => ordering != Ordering::Less,
            },
            // NaN answers false to every ordered comparison.
            None => false,
        }),
        _ => Err(cmp_error(op, a, b)),
    }
}

/// Python `str()` for the decoded values.
fn py_str(v: &Value) -> String {
    match v {
        Value::Null => "None".to_string(),
        Value::Bool(b) => if *b { "True" } else { "False" }.to_string(),
        Value::Number(n) => {
            if n.is_f64() {
                py_repr_float(n.as_f64().unwrap_or_default())
            } else {
                n.to_string()
            }
        }
        Value::String(s) => s.clone(),
        Value::Array(a) => {
            let inner: Vec<String> = a.iter().map(py_repr).collect();
            format!("[{}]", inner.join(", "))
        }
        Value::Object(o) => match crate::pyconv::special_float(v) {
            Some(f) => py_repr_float(f),
            None => {
                let inner: Vec<String> = o
                    .iter()
                    .map(|(k, val)| format!("'{}': {}", k, py_repr(val)))
                    .collect();
                format!("{{{}}}", inner.join(", "))
            }
        },
    }
}

/// Python `repr()` for the decoded values.
fn py_repr(v: &Value) -> String {
    match v {
        Value::String(s) => format!("'{}'", s),
        other => py_str(other),
    }
}

/// Python `repr()` of a float: fixed notation inside the interpreter's range and
/// its exponent spelling outside it.
fn py_repr_float(x: f64) -> String {
    if x.is_nan() {
        return "nan".to_string();
    }
    if x == f64::INFINITY {
        return "inf".to_string();
    }
    if x == f64::NEG_INFINITY {
        return "-inf".to_string();
    }
    // Rust's `{:e}` spells the shortest round-tripping digits and the exponent
    // of the leading digit, which is the interpreter's own decision point.
    let text = format!("{:e}", x);
    let (digits, exponent) = match text.split_once(['e', 'E']) {
        Some((m, e)) => (m.replace('.', ""), e.parse::<i32>().unwrap_or(0)),
        None => return text,
    };
    let decpt = exponent + 1;
    let negative = digits.starts_with('-');
    let digits = digits.trim_start_matches('-');
    if decpt <= -4 || decpt > 16 {
        let (head, rest) = digits.split_at(1);
        return format!(
            "{}{}{}{}e{}{:02}",
            if negative { "-" } else { "" },
            head,
            if rest.is_empty() { "" } else { "." },
            rest,
            if exponent < 0 { "-" } else { "+" },
            exponent.abs()
        );
    }
    let zeros_after = decpt.max(0) as usize;
    let body = if decpt <= 0 {
        format!("0.{}{}", "0".repeat((-decpt) as usize), digits)
    } else if zeros_after >= digits.len() {
        format!("{}{}.0", digits, "0".repeat(zeros_after - digits.len()))
    } else {
        format!("{}.{}", &digits[..zeros_after], &digits[zeros_after..])
    };
    format!("{}{}", if negative { "-" } else { "" }, body)
}

/// A number the frozen arithmetic carries: an int stays an int and a float
/// operand makes the sum a float. An int beyond `i128` stands at the ceiling,
/// which is already outside every bound the port compares it against.
#[derive(Clone, Copy)]
enum PyNum {
    Int(i128),
    Float(f64),
}

/// The number a decoded value carries, when it has one.
fn py_num(v: &Value) -> Option<PyNum> {
    match v {
        Value::Bool(b) => Some(PyNum::Int(i128::from(*b))),
        Value::Number(n) => {
            if n.is_f64() {
                n.as_f64().map(PyNum::Float)
            } else {
                n.as_i64().map(|i| PyNum::Int(i128::from(i)))
            }
        }
        Value::Object(o) if o.len() == 1 => {
            if let Some(text) = o.get("$int").and_then(Value::as_str) {
                return Some(PyNum::Int(text.parse().unwrap_or(i128::MAX)));
            }
            crate::pyconv::special_float(v).map(PyNum::Float)
        }
        _ => None,
    }
}

/// Python's ordering of two numbers, and None where the interpreter answers
/// false to every ordered comparison (a NaN operand).
fn py_num_order(a: PyNum, b: PyNum) -> Option<Ordering> {
    match (a, b) {
        (PyNum::Int(x), PyNum::Int(y)) => Some(x.cmp(&y)),
        (PyNum::Float(x), PyNum::Float(y)) => x.partial_cmp(&y),
        (PyNum::Int(x), PyNum::Float(y)) => (x as f64).partial_cmp(&y),
        (PyNum::Float(x), PyNum::Int(y)) => x.partial_cmp(&(y as f64)),
    }
}

/// Python `str()` of a number the arithmetic produced.
fn py_num_str(n: PyNum) -> String {
    match n {
        PyNum::Int(i) => i.to_string(),
        PyNum::Float(f) => py_repr_float(f),
    }
}

fn py_num_le(a: PyNum, b: PyNum) -> bool {
    py_num_order(a, b).is_some_and(|o| o != Ordering::Greater)
}

fn py_num_lt(a: PyNum, b: PyNum) -> bool {
    py_num_order(a, b) == Some(Ordering::Less)
}

/// Python `value + int`: a float operand makes the sum a float, and the
/// interpreter refuses every other left operand — a sequence with its own
/// concatenation spelling, anything else with the operand TypeError.
fn py_add_int(v: &Value, other: i128) -> Result<PyNum, String> {
    match v {
        Value::Bool(b) => Ok(PyNum::Int(i128::from(*b) + other)),
        Value::Number(n) => match n.as_i64() {
            Some(i) => Ok(PyNum::Int(i128::from(i) + other)),
            None => Ok(PyNum::Float(n.as_f64().unwrap_or_default() + other as f64)),
        },
        Value::Object(o) if o.len() == 1 => match crate::pyconv::special_float(v) {
            Some(f) => Ok(PyNum::Float(f + other as f64)),
            None if o.contains_key("$int") => {
                let text = o.get("$int").and_then(Value::as_str).unwrap_or("0");
                Ok(PyNum::Int(
                    text.parse::<i128>().unwrap_or(i128::MAX) + other,
                ))
            }
            None => Err(operand_error("+", v)),
        },
        // A str, list or tuple refuses the `+` in its own words.
        Value::String(_) | Value::Array(_) => Err(format!(
            "TypeError: can only concatenate {} (not \"int\") to {}",
            type_name(v),
            type_name(v)
        )),
        other => Err(operand_error("+", other)),
    }
}

/// The interpreter's operand refusal for anything its own `+` does not cover.
fn operand_error(op: &str, v: &Value) -> String {
    match marker(v) {
        Some("$tuple") => {
            "TypeError: can only concatenate tuple (not \"int\") to tuple".to_string()
        }
        _ => format!(
            "TypeError: unsupported operand type(s) for {}: '{}' and 'int'",
            op,
            type_name(v)
        ),
    }
}

/// Python `int(round(x))`: the banker's rounding of the float, then the
/// interpreter's refusals for a value it cannot make an int of.
fn py_round(x: f64) -> Result<i128, String> {
    if x.is_nan() {
        return Err("ValueError: cannot convert float NaN to integer".to_string());
    }
    if x.is_infinite() {
        return Err("OverflowError: cannot convert float infinity to integer".to_string());
    }
    Ok(x.round_ties_even() as i128)
}

/// Python `int(text)` for a decimal the frozen guards already checked.
fn py_int_text(text: &str) -> Result<i128, String> {
    text.parse::<i128>().map_err(|_| {
        format!(
            "ValueError: invalid literal for int() with base 10: '{}'",
            text
        )
    })
}

/// Python `float(x)`, with the interpreter's own refusals: the text forms it
/// reads come from the interpreter's parser, so both sides agree by
/// construction.
fn py_float(v: &Value) -> Result<f64, String> {
    match v {
        Value::Bool(b) => Ok(if *b { 1.0 } else { 0.0 }),
        Value::Number(n) => n
            .as_f64()
            .ok_or_else(|| "OverflowError: int too large to convert to float".to_string()),
        Value::Object(_) => match crate::pyconv::special_float(v) {
            Some(f) => Ok(f),
            None => Err(format!(
                "TypeError: float() argument must be a string or a real number, not '{}'",
                type_name(v)
            )),
        },
        Value::String(_) => py_float_text(v),
        other => Err(format!(
            "TypeError: float() argument must be a string or a real number, not '{}'",
            type_name(other)
        )),
    }
}

/// Python `float(text)`, delegated to the interpreter's own parser: the
/// accepted spellings and the refusal text are its own.
fn py_float_text(v: &Value) -> Result<f64, String> {
    pyo3::Python::attach(|py| {
        let obj = crate::pyconv::to_py(py, v).map_err(|e| e.to_string())?;
        match py
            .import("builtins")
            .and_then(|b| b.getattr("float"))
            .and_then(|f| f.call1((obj,)))
        {
            Ok(value) => value.extract::<f64>().map_err(|e| e.to_string()),
            Err(error) => Err(interpreter_error(&error)),
        }
    })
}

/// The recorder's error text for an interpreter exception: its own class name
/// and its own message, exactly as the frozen code would raise it.
fn interpreter_error(error: &PyErr) -> String {
    pyo3::Python::attach(|py| {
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

/// Python `os.path.<kind>(path)`, delegated to the interpreter's own `os` so
/// the file-system answer is the interpreter's.
fn os_path(kind: &str, path: &str) -> bool {
    pyo3::Python::attach(|py| {
        py.import("os")
            .and_then(|os| os.getattr("path"))
            .and_then(|p| p.getattr(kind))
            .and_then(|f| f.call1((path,)))
            .and_then(|v| v.extract::<bool>())
            .unwrap_or(false)
    })
}

/// Python `os.access(path, mode)`, delegated with the interpreter's own mode
/// constant, so the answer is the interpreter's on every platform.
fn os_access(path: &str, mode: &str) -> bool {
    pyo3::Python::attach(|py| {
        let os = py.import("os").ok()?;
        let mode = os.getattr(mode).ok()?;
        os.getattr("access")
            .ok()?
            .call1((path, mode))
            .ok()?
            .extract::<bool>()
            .ok()
    })
    .unwrap_or(false)
}

/// Python `shutil.which(name)`: the interpreter's own PATH search.
fn py_which(name: &str) -> Option<String> {
    pyo3::Python::attach(|py| {
        let found = py
            .import("shutil")
            .and_then(|s| s.getattr("which"))
            .and_then(|f| f.call1((name,)))
            .ok()?;
        if found.is_none() {
            return None;
        }
        found.extract::<String>().ok()
    })
}

/// Python `json.dumps(document)`, delegated so the escaping and the separators
/// are the interpreter's own.
fn py_json_dumps(v: &Value) -> Result<String, String> {
    pyo3::Python::attach(|py| {
        let obj = crate::pyconv::to_py(py, v).map_err(|e| e.to_string())?;
        py.import("json")
            .and_then(|m| m.getattr("dumps"))
            .and_then(|f| f.call1((obj,)))
            .and_then(|v| v.extract::<String>())
            .map_err(|e| e.to_string())
    })
}

/// The frozen graceful refusal, as the recorder spells it: the original's own
/// class by its dotted path, which the bindings raise.
fn refusal(class: &str, code: &str) -> String {
    format!("{}.{}: {}", MODULE, class, code)
}

fn backend(code: &str) -> String {
    refusal("BackendError", code)
}

/// The frozen local-path guard: a str, non-empty, at most 1024 characters, no
/// scheme, the stdio names the frozen line lists, and then whatever the
/// interpreter's `os` answers about this path.
fn validate_path(
    path: &Value,
    code: &str,
    stdio: bool,
    check: &dyn Fn(&str) -> bool,
) -> Option<String> {
    let text = match path {
        Value::String(s) => s.as_str(),
        _ => return Some(code.to_string()),
    };
    if text.is_empty()
        || text.chars().count() > 1024
        || text.contains("://")
        || (stdio && STDIO_PATHS.contains(&text))
        || !check(text)
    {
        return Some(code.to_string());
    }
    None
}

/// `encoded[:400].decode("utf-8", "ignore")`: the byte bound, and a character
/// the bound splits is dropped rather than repaired.
fn bounded_text_str(text: &str) -> String {
    if text.len() <= MAX_CUE_TEXT_BYTES {
        return text.to_string();
    }
    let mut cut = MAX_CUE_TEXT_BYTES;
    while cut > 0 && !text.is_char_boundary(cut) {
        cut -= 1;
    }
    text[..cut].to_string()
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `bounded_ms` (`worker.py:163`).
pub fn bounded_ms(value: Value) -> Result<i64, String> {
    // The frozen `value <= 0` and `value > U32_MAX` comparisons refuse a value
    // the u32 bound cannot be compared with, exactly as the interpreter does.
    if py_order("<=", &value, &json!(0))? {
        return Ok(0);
    }
    if py_order(">", &value, &json!(U32_MAX as i64))? {
        return Ok(U32_MAX as i64);
    }
    // `int(value)`: a float truncates toward zero, and a non-finite float is
    // refused by name.
    match num(&value) {
        Some(x) if x.is_nan() => Err("ValueError: cannot convert float NaN to integer".to_string()),
        Some(x) if x.is_infinite() => {
            Err("OverflowError: cannot convert float infinity to integer".to_string())
        }
        Some(x) => Ok(x.trunc() as i64),
        None => Ok(0),
    }
}

/// Port of `decimal_str` (`worker.py:273`).
pub fn decimal_str(value: Value) -> Result<bool, String> {
    // The frozen `isinstance(value, str) and DECIMALS.fullmatch(value)`: ASCII
    // digits only, and at least one of them.
    Ok(match &value {
        Value::String(s) => !s.is_empty() && s.chars().all(|c| c.is_ascii_digit()),
        _ => false,
    })
}

/// The frozen `1 <= len(value) <= MAX_COUNTER_DIGITS`, digits only, and within
/// range — the length guard runs before any parse.
fn counter_str(value: &Value, digits: usize, limit: i128) -> bool {
    match value {
        Value::String(s) => {
            let len = s.chars().count();
            (1..=digits).contains(&len)
                && s.chars().all(|c| c.is_ascii_digit())
                && s.parse::<i128>().is_ok_and(|v| v <= limit)
        }
        _ => false,
    }
}

/// Port of `u64_str` (`worker.py:278`).
pub fn u64_str(value: Value) -> Result<bool, String> {
    Ok(counter_str(&value, MAX_COUNTER_DIGITS, U64_MAX))
}

/// Port of `u32_str` (`worker.py:284`).
pub fn u32_str(value: Value) -> Result<bool, String> {
    Ok(counter_str(&value, 10, U32_MAX))
}

/// Port of `position_str` (`worker.py:291`).
pub fn position_str(value: Value) -> Result<bool, String> {
    Ok(counter_str(&value, MAX_COUNTER_DIGITS, POSITION_MS_MAX))
}

/// Port of `valid_source` (`worker.py:298`).
pub fn valid_source(value: Value) -> Result<bool, String> {
    if py_eq(&value, &json!("auto")) {
        return Ok(true);
    }
    // The frozen `[a-z]{2,3}` fullmatch: two or three ASCII lowercase letters.
    Ok(match &value {
        Value::String(s) => {
            (2..=3).contains(&s.chars().count()) && s.chars().all(|c| c.is_ascii_lowercase())
        }
        _ => false,
    })
}

/// Port of `parse_identity_argument` (`worker.py:304`).
pub fn parse_identity_argument(value: Value) -> Result<Value, String> {
    let text = match &value {
        Value::String(s) => s.as_str(),
        _ => return Ok(Value::Null),
    };
    let parts: Vec<&str> = text.split(',').collect();
    if parts.len() != IDENTITY_KEYS.len() {
        return Ok(Value::Null);
    }
    let mut identity: Vec<(String, Value)> = Vec::with_capacity(parts.len());
    for (key, part) in IDENTITY_KEYS.iter().zip(&parts) {
        if !counter_str(&json!(*part), MAX_COUNTER_DIGITS, U64_MAX) {
            return Ok(Value::Null);
        }
        identity.push(((*key).to_string(), json!((*part).to_string())));
    }
    Ok(Value::Object(identity.into_iter().collect()))
}

/// Port of `validate_media_file` (`worker.py:326`).
pub fn validate_media_file(path: Value) -> Result<Option<String>, String> {
    Ok(validate_path(&path, "bad_media", true, &|p| {
        os_path("isfile", p) && os_access(p, "R_OK")
    }))
}

/// Port of `validate_executable` (`worker.py:337`).
pub fn validate_executable(path: Value) -> Result<Option<String>, String> {
    Ok(validate_path(&path, "bad_decoder", false, &|p| {
        os_path("isfile", p) && os_access(p, "X_OK")
    }))
}

/// Port of `validate_model_dir` (`worker.py:348`).
pub fn validate_model_dir(path: Value) -> Result<Option<String>, String> {
    Ok(validate_path(&path, "bad_model", false, &|p| {
        os_path("isdir", p)
    }))
}

/// Port of `validate_device` (`worker.py:358`).
pub fn validate_device(device: Value) -> Result<Option<String>, String> {
    // The frozen `device in DEVICES`: only the explicit CLI selection.
    Ok(if DEVICES.iter().any(|d| py_eq(&device, &json!(d))) {
        None
    } else {
        Some("bad_device".to_string())
    })
}

/// Port of `validate_backend` (`worker.py:362`).
pub fn validate_backend(backend: Value) -> Result<Option<String>, String> {
    Ok(if BACKENDS.iter().any(|b| py_eq(&backend, &json!(b))) {
        None
    } else {
        Some("bad_backend".to_string())
    })
}

/// Port of `validate_whisper_cli` (`worker.py:367`).
pub fn validate_whisper_cli(path: Value) -> Result<Option<String>, String> {
    Ok(validate_path(&path, "bad_whisper_cli", false, &|p| {
        os_path("isfile", p) && os_access(p, "X_OK")
    }))
}

/// Port of `validate_model_file` (`worker.py:378`).
pub fn validate_model_file(path: Value) -> Result<Option<String>, String> {
    Ok(validate_path(&path, "bad_model", true, &|p| {
        os_path("isfile", p) && os_access(p, "R_OK")
    }))
}

/// One pinned whisper.cpp entry or token, strictly typed: the pinned keys, the
/// offsets shape, the exact integer typing (a bool is not an int here), the
/// reported range, and a real text field.
fn whisper_triple(entry: &Value, allowed: &[&str]) -> Result<Value, String> {
    let entries = match dict(entry) {
        Some(d) => d,
        None => return Err(backend("bad_timestamps")),
    };
    if !(entries.contains_key("offsets") && entries.contains_key("text"))
        || !entries.keys().all(|k| allowed.contains(&k.as_str()))
    {
        return Err(backend("bad_timestamps"));
    }
    let offsets = match dict(&entries["offsets"]) {
        Some(o) => o,
        None => return Err(backend("bad_timestamps")),
    };
    if offsets.len() != 2 || !offsets.contains_key("from") || !offsets.contains_key("to") {
        return Err(backend("bad_timestamps"));
    }
    let start_ms = &offsets["from"];
    let end_ms = &offsets["to"];
    // ``type(...) is int``, not isinstance: bool is an int subclass here, and
    // the reported offsets are used exactly as they are.
    let mut reported = [0i128; 2];
    for (slot, value) in reported.iter_mut().zip([start_ms, end_ms]) {
        match py_num(value) {
            Some(PyNum::Int(i)) if is_int(value) && (0..=U64_MAX).contains(&i) => *slot = i,
            _ => return Err(backend("bad_timestamps")),
        }
    }
    let [start, end] = reported;
    if end < start {
        return Err(backend("bad_timestamps"));
    }
    let text = match &entries["text"] {
        Value::String(s) => s.clone(),
        _ => return Err(backend("bad_text")),
    };
    Ok(json!({"$tuple": [
        crate::pyconv::float(start as f64 / 1000.0),
        crate::pyconv::float(end as f64 / 1000.0),
        text,
    ]}))
}

/// Port of `whisper_entry` (`worker.py:389`).
pub fn whisper_entry(entry: Value) -> Result<Value, String> {
    whisper_triple(&entry, &ENTRY_FIELDS)
}

/// Port of `is_non_speech_marker` (`worker.py:421`).
pub fn is_non_speech_marker(text: Value) -> Result<bool, String> {
    let trimmed = match &text {
        Value::String(s) => py_strip(s),
        // A bytes value strips in Python too, but never equals the str
        // marker (CP170 deep probe).
        Value::Object(o) if o.len() == 1 && o.contains_key("$bytes") => return Ok(false),
        // A lone surrogate is a str, and never the marker.
        Value::Object(_) if is_surrogate(&text) => return Ok(false),
        other => {
            return Err(format!(
                "AttributeError: '{}' object has no attribute 'strip'",
                type_name(other)
            ));
        }
    };
    Ok(trimmed == NON_SPEECH_MARKER)
}

/// Port of `whisper_word` (`worker.py:437`).
pub fn whisper_word(token: Value) -> Result<Value, String> {
    whisper_triple(&token, &TOKEN_FIELDS)
}

/// Port of `whisper_words` (`worker.py:469`).
pub fn whisper_words(entry: Value) -> Result<Value, String> {
    let tokens = py_get(&entry, "tokens")?.cloned().unwrap_or(Value::Null);
    // A tuple is not a list here, and the pinned bound counts its items.
    let list = match &tokens {
        Value::Array(list) if list.len() <= NATIVE_MAX_ENTRIES => list,
        _ => return Err(backend("bad_timestamps")),
    };
    let mut words: Vec<Value> = Vec::with_capacity(list.len());
    for token in list {
        words.push(whisper_triple(token, &TOKEN_FIELDS)?);
    }
    Ok(json!({"$tuple": words}))
}

/// Port of `resolve_decoder` (`worker.py:885`).
pub fn resolve_decoder(ffmpeg: Value) -> Result<String, String> {
    let text = match &ffmpeg {
        Value::String(s) => s.clone(),
        _ => String::new(),
    };
    if ffmpeg.is_null() {
        // `shutil.which` is the interpreter's own PATH search.
        return match py_which("ffmpeg") {
            Some(found) => Ok(found),
            None => Err(refusal("DecoderError", "no_decoder")),
        };
    }
    match validate_executable(ffmpeg)? {
        Some(error) => Err(refusal("DecoderError", &error)),
        None => Ok(text),
    }
}

/// Port of `error_response` (`worker.py:906`).
///
/// `request_id`, `identity` and `retry_window_ms` default to `None` in the source.
pub fn error_response(
    code: Value,
    request_id: Value,
    identity: Value,
    retry_window_ms: Value,
) -> Result<Value, String> {
    let mut response = obj(vec![
        ("ok", json!(false)),
        ("request_id", request_id),
        ("identity", identity),
        ("analyzed_start_ms", json!("0")),
        ("analyzed_end_ms", json!("0")),
        ("cues", json!([])),
        ("eof", json!(false)),
        ("error", code),
    ]);
    if !retry_window_ms.is_null() {
        // Fail closed: an invalid hint is never emitted. Type and range are
        // enforced here; the strictly-above-the-request bound is the caller's.
        if !is_int(&retry_window_ms) {
            return Err(refusal("WorkerError", "bad_request"));
        }
        let window = py_num(&retry_window_ms)
            .and_then(|n| match n {
                PyNum::Int(i) => Some(i),
                PyNum::Float(_) => None,
            })
            .unwrap_or(0);
        if !((WINDOW_MS_MIN as i128..=WINDOW_MS_MAX as i128).contains(&window)) {
            return Err(refusal("WorkerError", "bad_request"));
        }
        if let Some(map) = response.as_object_mut() {
            map.insert("retry_window_ms".to_string(), json!(window as i64));
        }
    }
    Ok(response)
}

/// Port of `bounded_text` (`worker.py:930`).
pub fn bounded_text(text: Value) -> Result<String, String> {
    match &text {
        Value::String(s) => Ok(bounded_text_str(s)),
        // A lone surrogate never encodes: the frozen UnicodeEncodeError.
        Value::Object(_) if is_surrogate(&text) => Err(backend("bad_text")),
        other => Err(format!(
            "AttributeError: '{}' object has no attribute 'encode'",
            type_name(other)
        )),
    }
}

/// The bounded, strictly validated word-level items of ONE segment
/// (`worker.py:938`).
#[allow(clippy::too_many_arguments)]
fn segment_words(
    raw: &[Value],
    position_ms: &Value,
    start_s: f64,
    end_s: f64,
    start_ms: PyNum,
    end_ms: PyNum,
    words_total: usize,
    previous_end_ms: Option<i128>,
) -> Result<Vec<Value>, String> {
    let mut words: Vec<Value> = Vec::new();
    let mut previous_end = previous_end_ms;
    for word in raw {
        if words.len() >= MAX_WORDS_PER_SEGMENT || words_total + words.len() >= MAX_WORDS {
            break; // bounded; the remainder is dropped, never unbounded
        }
        let parts = match items(word) {
            Some(parts) if parts.len() == 3 => parts,
            _ => return Err(backend("bad_timestamps")),
        };
        if !is_int_or_float(&parts[0]) || !is_int_or_float(&parts[1]) {
            return Err(backend("bad_timestamps"));
        }
        let word_start_s = match py_float(&parts[0]) {
            Ok(v) => v,
            Err(_) => return Err(backend("bad_timestamps")),
        };
        let word_end_s = match py_float(&parts[1]) {
            Ok(v) => v,
            Err(_) => return Err(backend("bad_timestamps")),
        };
        if !(word_start_s.is_finite() && word_end_s.is_finite()) {
            return Err(backend("bad_timestamps"));
        }
        if word_start_s < 0.0 || word_end_s < word_start_s {
            return Err(backend("bad_timestamps"));
        }
        // The reported offsets are never clamped into the segment window.
        if word_start_s < start_s - TOLERANCE_S || word_end_s > end_s + TOLERANCE_S {
            return Err(backend("bad_timestamps"));
        }
        let word_start_ms = py_add_int(position_ms, py_round(word_start_s * 1000.0)?)?;
        let word_end_ms = py_add_int(position_ms, py_round(word_end_s * 1000.0)?)?;
        let text = match &parts[2] {
            Value::String(s) => s.as_str(),
            // A lone surrogate is a str, and its text is refused only here.
            v if is_surrogate(v) => return Err(backend("bad_text")),
            _ => return Err(backend("bad_text")),
        };
        let text = py_strip(text);
        let output_text = bounded_text_str(text);
        if py_num_le(word_end_ms, word_start_ms) {
            continue; // no duration: not a word. Nothing is invented for it.
        }
        if py_num_lt(word_start_ms, start_ms) || py_num_lt(end_ms, word_end_ms) {
            return Err(backend("bad_timestamps"));
        }
        if text.is_empty() || text == NON_SPEECH_MARKER {
            continue; // no text, or the CLI's padding: not a word
        }
        if let Some(previous) = previous_end
            && py_num_lt(word_start_ms, PyNum::Int(previous))
        {
            return Err(backend("bad_timestamps"));
        }
        previous_end = Some(match word_end_ms {
            PyNum::Int(i) => i,
            PyNum::Float(f) => f as i128,
        });
        words.push(obj(vec![
            ("start_ms", json!(py_num_str(word_start_ms))),
            ("end_ms", json!(py_num_str(word_end_ms))),
            ("text", json!(output_text)),
        ]));
    }
    Ok(words)
}

/// Port of `cue_response` (`worker.py:1009`).
///
/// `word_times` defaults to `False` in the source.
#[allow(clippy::too_many_arguments)]
pub fn cue_response(
    request_id: Value,
    identity: Value,
    position_ms: Value,
    decoded_pcm: Value,
    window_ms: Value,
    segments: Value,
    word_times: Value,
) -> Result<Value, String> {
    let word_times = truthy(&word_times);
    let decoded_frames = py_len(&decoded_pcm)? / 2;
    let decoded_seconds = decoded_frames as f64 / SAMPLE_RATE as f64;
    let mut cues: Vec<Value> = Vec::new();
    let mut words_total: usize = 0;
    let mut previous_word_end_ms: Option<i128> = None;
    let mut exceeds_audio = false;
    for segment in py_iter(&segments)? {
        if cues.len() >= MAX_CUES {
            break; // bounded; the remainder is dropped, never unbounded
        }
        // validate_segment_shape: the pinned arity, word-level or ordinary.
        let parts = match items(&segment) {
            Some(parts) if parts.len() == 3 || (word_times && parts.len() == 4) => parts,
            _ => return Err(backend("bad_timestamps")),
        };
        let start_s = match py_float(&parts[0]) {
            Ok(v) => v,
            Err(_) => return Err(backend("bad_timestamps")),
        };
        let end_s = match py_float(&parts[1]) {
            Ok(v) => v,
            Err(_) => return Err(backend("bad_timestamps")),
        };
        // The word tokens are the optional fourth element of a word-level
        // segment; an ordinary 3-tuple segment simply carries none.
        let raw_words: &[Value] = if !word_times {
            &[]
        } else {
            match parts.get(3) {
                None => &[],
                Some(words) => match items(words) {
                    Some(list) => list,
                    None => return Err(backend("bad_timestamps")),
                },
            }
        };
        if !(start_s.is_finite() && end_s.is_finite()) {
            return Err(backend("bad_timestamps"));
        }
        if start_s < 0.0 || end_s < start_s {
            return Err(backend("bad_timestamps"));
        }
        if end_s > decoded_seconds + TOLERANCE_S {
            if end_s > WINDOW_MS_MAX_S {
                return Err(backend("bad_timestamps"));
            }
            // Validate the cue and its words before considering a larger window.
            exceeds_audio = true;
        }
        let start_ms = py_add_int(&position_ms, py_round(start_s * 1000.0)?)?;
        let end_ms = py_add_int(&position_ms, py_round(end_s * 1000.0)?)?;
        if py_num_le(end_ms, start_ms) {
            return Err(backend("bad_timestamps"));
        }
        let text = match &parts[2] {
            Value::String(s) => s.as_str(),
            v if is_surrogate(v) => return Err(backend("bad_text")),
            _ => return Err(backend("bad_text")),
        };
        let text = py_strip(text);
        if text.is_empty() {
            continue; // silence/empty segment: no cue, not an error
        }
        let mut cue = obj(vec![
            ("start_ms", json!(py_num_str(start_ms))),
            ("end_ms", json!(py_num_str(end_ms))),
            ("text", json!(bounded_text_str(text))),
        ]);
        if word_times {
            let words = segment_words(
                raw_words,
                &position_ms,
                start_s,
                end_s,
                start_ms,
                end_ms,
                words_total,
                previous_word_end_ms,
            )?;
            if let Some(last) = words.last() {
                let text = last.get("end_ms").and_then(Value::as_str).unwrap_or("0");
                previous_word_end_ms = Some(py_int_text(text)?);
            }
            words_total += words.len();
            if let Some(map) = cue.as_object_mut() {
                map.insert("words".to_string(), json!(words));
            }
        }
        cues.push(cue);
    }
    if exceeds_audio {
        return Err(refusal("AudioWindowExceeded", "bad_timestamps"));
    }
    let decoded_ms = py_round(decoded_seconds * 1000.0)?;
    // Identity is echoed only after every check above passed.
    let mut echo: Vec<(String, Value)> = Vec::with_capacity(IDENTITY_KEYS.len());
    for key in IDENTITY_KEYS {
        echo.push((key.to_string(), py_index(&identity, key)?.clone()));
    }
    let eof = match num(&window_ms) {
        Some(window) => (decoded_ms as f64) < window,
        None => {
            return Err(format!(
                "TypeError: '<' not supported between instances of 'int' and '{}'",
                type_name(&window_ms)
            ));
        }
    };
    Ok(obj(vec![
        ("ok", json!(true)),
        ("request_id", request_id),
        ("identity", Value::Object(echo.into_iter().collect())),
        ("analyzed_start_ms", json!(py_str(&position_ms))),
        (
            "analyzed_end_ms",
            json!(py_num_str(py_add_int(&position_ms, decoded_ms)?)),
        ),
        ("cues", json!(cues)),
        ("eof", json!(eof)),
        ("error", Value::Null),
    ]))
}

/// Port of `startup_error` (`worker.py:1456`).
///
/// The original prints: the port writes what it prints to the `stdout` it is
/// handed, which the caller then prints.
pub fn startup_error(code: Value, stdout: &mut String) -> Result<i64, String> {
    let response = error_response(code, Value::Null, Value::Null, Value::Null)?;
    stdout.push_str(&py_json_dumps(&response)?);
    stdout.push('\n');
    Ok(2)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn repr_matches_the_interpreter() {
        for (value, want) in [
            (0.5, "0.5"),
            (1e16, "1e+16"),
            (1234567890123456.0, "1234567890123456.0"),
            (0.0001, "0.0001"),
            (1e-5, "1e-05"),
            (-0.0, "-0.0"),
            (100.0, "100.0"),
        ] {
            assert_eq!(py_repr_float(value), want);
        }
    }

    #[test]
    fn round_matches_the_interpreter() {
        assert_eq!(py_round(0.5).unwrap(), 0);
        assert_eq!(py_round(2.5).unwrap(), 2);
        assert_eq!(py_round(-1.5).unwrap(), -2);
    }
}
