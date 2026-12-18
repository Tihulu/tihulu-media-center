//! The Rust port of `radio_capture.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical shapes. The
//! Python semantics that matter here (Python truthiness, `and`/`or`
//! returning the deciding operand, the comparison chains, the arithmetic
//! operators, iteration, negative slicing and the interpreter's error
//! spellings) are reproduced in the helpers below.

#![forbid(unsafe_code)]

use serde_json::{Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from radio_capture.py)
// ---------------------------------------------------------------------------

/// The frozen queue-size bound (line 19): a capture budget is only a real
/// budget inside this window.
const MIN_QUEUE_SIZE: i64 = 2;
const MAX_QUEUE_SIZE: i64 = 16;

/// The frozen per-window read lengths (line 41): the first window is six
/// seconds of fresh audio, every later hop reads five seconds.
const FIRST_WINDOW_SECONDS: i64 = 6;
const HOP_SECONDS: i64 = 5;

/// The frozen budget refusal (line 20), quoted verbatim.
const CAPTURE_BUDGET_REFUSAL: &str = "Invalid radio capture budget";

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

/// Python `<` on plain JSON values, with the interpreter's rules.
fn py_lt(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x < y);
    }
    if let (Some((left_kind, x)), Some((right_kind, y))) = (container(a), container(b))
        && left_kind == right_kind
        && matches!(left_kind, "tuple" | "bytes")
    {
        for (left, right) in x.iter().zip(y) {
            if !py_eq(left, right) {
                return py_lt(left, right);
            }
        }
        return Ok(x.len() < y.len());
    }
    if is_str_value(a) && is_str_value(b) {
        return Ok(string_points(a) < string_points(b));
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

/// Python `a + b`: numbers add (int + int stays an int), strings, lists and
/// the recorder's bytes concatenate, and every other pair raises the
/// interpreter's operand TypeError named for the left operand.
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

/// Python `a * b`: numbers multiply (int * int stays an int), a str, a list
/// or bytes repeat by the integer operand, and every other pair raises the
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
    // lone-surrogate one included), a list or bytes times an int, and an int
    // times a str, a list or bytes. Any other pair is the operand TypeError.
    let times_of =
        |v: &Value| -> Option<usize> { int_of(v).map(|n| if n < 0 { 0 } else { n as usize }) };
    if let (Value::String(s), Some(times)) = (a, times_of(b)) {
        return Ok(json!(s.repeat(times)));
    }
    if let (Some(times), Value::String(s)) = (times_of(a), b) {
        return Ok(json!(s.repeat(times)));
    }
    if is_str_value(a)
        && !a.is_string()
        && let Some(times) = times_of(b)
    {
        return Ok(points_value(
            &string_points(a).unwrap_or_default().repeat(times),
        ));
    }
    if is_str_value(b)
        && !b.is_string()
        && let Some(times) = times_of(a)
    {
        return Ok(points_value(
            &string_points(b).unwrap_or_default().repeat(times),
        ));
    }
    if let (Value::Array(items), Some(times)) = (a, times_of(b)) {
        let mut out = Vec::with_capacity(items.len() * times);
        for _ in 0..times {
            out.extend(items.iter().cloned());
        }
        return Ok(json!(out));
    }
    if let (Some(times), Value::Array(items)) = (times_of(a), b) {
        let mut out = Vec::with_capacity(items.len() * times);
        for _ in 0..times {
            out.extend(items.iter().cloned());
        }
        return Ok(json!(out));
    }
    Err(py_op_error("*", a, b))
}

fn py_op_error(op: &str, left: &Value, right: &Value) -> String {
    format!(
        "TypeError: unsupported operand type(s) for {}: '{}' and '{}'",
        op,
        type_name(left),
        type_name(right)
    )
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

/// Python `pcm[start:]` on code points, bytes or items: the open end reads
/// to the end, the zero index reads the whole value (-0 is 0), and both a
/// positive and a negative index select from their own start position.
fn py_tail(v: &Value, count: &Value) -> Result<Value, String> {
    let start = int_of(count)
        .ok_or("TypeError: slice indices must be integers or None or have an __index__ method")?;
    if let Some((kind @ ("tuple" | "bytes"), values)) = container(v) {
        let len = values.len() as i64;
        let from = if start < 0 { len + start } else { start }.clamp(0, len) as usize;
        let key = if kind == "bytes" { "$bytes" } else { "$tuple" };
        return Ok(json!({(key): &values[from..]}));
    }
    // A str slices on its code points, a lone-surrogate one included, so the
    // tail is a marker again when one flows through.
    if is_str_value(v) && !v.is_string() {
        let points = string_points(v).unwrap_or_default();
        let from = if start == 0 {
            0
        } else if start > 0 {
            (start as usize).min(points.len())
        } else {
            (points.len() as i64 + start).max(0) as usize
        };
        return Ok(points_value(&points[from..]));
    }
    match v {
        Value::String(text) => {
            let chars: Vec<char> = text.chars().collect();
            let from = if start == 0 {
                0
            } else if start > 0 {
                (start as usize).min(chars.len())
            } else {
                (chars.len() as i64 + start).max(0) as usize
            };
            Ok(json!(chars[from..].iter().collect::<String>()))
        }
        Value::Array(items) => {
            let from = if start == 0 {
                0
            } else if start > 0 {
                (start as usize).min(items.len())
            } else {
                (items.len() as i64 + start).max(0) as usize
            };
            Ok(json!(items[from..].to_vec()))
        }
        other => Err(format!(
            "TypeError: '{}' object is not subscriptable",
            type_name(other)
        )),
    }
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `validate_capture_budget` (`radio_capture.py:161`).
pub fn validate_capture_budget(
    samples_per_second: serde_json::Value,
    queue_size: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The queue bound is evaluated FIRST and short-circuits, so an
    // out-of-bound capacity is refused with the frozen message even when
    // the sample rate would raise its own TypeError — the frozen `or`
    // never reaches the rate comparison then.
    if !(py_le(&json!(MIN_QUEUE_SIZE), &queue_size)? && py_le(&queue_size, &json!(MAX_QUEUE_SIZE))?)
    {
        return Err(format!("ValueError: {}", CAPTURE_BUDGET_REFUSAL));
    }
    if py_le(&samples_per_second, &json!(0))? {
        return Err(format!("ValueError: {}", CAPTURE_BUDGET_REFUSAL));
    }
    // Anything the frozen budget guard accepts is handed back unchanged.
    Ok(json!({"$tuple": [samples_per_second, queue_size]}))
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

/// Port of `window_seconds` (`radio_capture.py:184`).
pub fn window_seconds(index: serde_json::Value) -> Result<serde_json::Value, String> {
    // The first window of a capture reads six seconds of fresh audio; every
    // following hop reads five seconds.
    Ok(json!(if py_eq(&index, &json!(0)) {
        FIRST_WINDOW_SECONDS
    } else {
        HOP_SECONDS
    }))
}

/// Port of `fresh_bytes` (`radio_capture.py:196`).
pub fn fresh_bytes(
    index: serde_json::Value,
    samples_per_second: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // One read is the window length times the sample rate times two bytes
    // per 16-bit sample.
    let seconds = window_seconds(index)?;
    let per_second = py_mul(&seconds, &samples_per_second)?;
    py_mul(&per_second, &json!(2))
}

/// Port of `carry_bytes` (`radio_capture.py:208`).
pub fn carry_bytes(samples_per_second: serde_json::Value) -> Result<serde_json::Value, String> {
    // Exactly one second of 16-bit audio is carried from one window into
    // the next.
    py_mul(&samples_per_second, &json!(2))
}

/// Port of `is_short_read` (`radio_capture.py:218`).
pub fn is_short_read(
    length: serde_json::Value,
    samples_per_second: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // A read shorter than one second of 16-bit audio ends the reader.
    let one_second = py_mul(&samples_per_second, &json!(2))?;
    Ok(json!(py_lt(&length, &one_second)?))
}

/// Port of `reader_stops` (`radio_capture.py:229`).
pub fn reader_stops(
    stopping: serde_json::Value,
    length: serde_json::Value,
    samples_per_second: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen loop breaks when the capture is stopping OR when the read
    // came back short: `or` hands back the deciding operand itself.
    if truthy(&stopping) {
        return Ok(stopping);
    }
    is_short_read(length, samples_per_second)
}

/// Port of `compose_window` (`radio_capture.py:239`).
pub fn compose_window(
    overlap: serde_json::Value,
    fresh: serde_json::Value,
    samples_per_second: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // A window is the carried overlap followed by the fresh read, and the
    // next carry is the last second of the composed window. The frozen
    // `-samples_per_second*2` applies the unary minus FIRST (it binds
    // tighter than `*`), so a value the minus refuses is refused there.
    let pcm = py_add(&overlap, &fresh)?;
    let negated = negate(&samples_per_second)?;
    let one_second = py_mul(&negated, &json!(2))?;
    let next_overlap = py_tail(&pcm, &one_second)?;
    Ok(json!({"$tuple": [pcm, next_overlap]}))
}

/// Python's unary minus on the frozen slice bound.
fn negate(v: &Value) -> Result<Value, String> {
    match int_of(v) {
        Some(n) => Ok(json!(-n)),
        None => match num(v) {
            Some(f) => Ok(crate::pyconv::float(-f)),
            None => Err(format!(
                "TypeError: bad operand type for unary -: '{}'",
                type_name(v)
            )),
        },
    }
}

/// Port of `window_item` (`radio_capture.py:257`).
pub fn window_item(
    index: serde_json::Value,
    pcm: serde_json::Value,
    captured_at: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // One captured window is the frozen triple: the absolute hop, the
    // composed PCM and the capture stamp.
    Ok(json!({"$tuple": [index, pcm, captured_at]}))
}

/// Port of `bounded_admission` (`radio_capture.py:270`).
///
/// `second_admission` defaults to `True` in the source.
pub fn bounded_admission(
    held: &mut serde_json::Value,
    item: serde_json::Value,
    capacity: serde_json::Value,
    second_admission: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen `held=list(held)` copies the queue model, so the caller's
    // own list is never touched by this decision.
    let mut queue = py_iter(held)?;
    let below = py_lt(&json!(queue.len() as i64), &capacity)?;
    if below {
        queue.push(item);
        return Ok(json!({"$tuple": [queue, 0]}));
    }
    // At capacity the OLDEST window is evicted, never the newest — and the
    // frozen pop raises when the queue model is empty.
    if queue.is_empty() {
        return Err("IndexError: pop from empty list".to_string());
    }
    queue.remove(0);
    let mut dropped_windows = 1;
    if truthy(&second_admission) {
        queue.push(item);
    } else {
        // The frozen second attempt failed too: the newest window is lost
        // and counted, after the eviction already happened.
        dropped_windows += 1;
    }
    Ok(json!({"$tuple": [queue, dropped_windows]}))
}

/// Port of `window_limit_reached` (`radio_capture.py:309`).
pub fn window_limit_reached(
    index: serde_json::Value,
    max_windows: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // A capture with a positive max_windows stops after that many produced
    // windows; a bound of 0 leaves production unbounded.
    let bounded = py_gt(&max_windows, &json!(0))?;
    Ok(json!(bounded && py_ge(&index, &max_windows)?))
}

/// Port of `next_returns_none` (`radio_capture.py:320`).
pub fn next_returns_none(
    stopping: serde_json::Value,
    finished: serde_json::Value,
    empty: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // `next` answers None exactly when the capture is stopped, or when the
    // reader has finished AND the queue is drained; the frozen `or`/`and`
    // hand back the deciding operand itself.
    if truthy(&stopping) {
        return Ok(stopping);
    }
    if !truthy(&finished) {
        return Ok(finished);
    }
    Ok(empty)
}
