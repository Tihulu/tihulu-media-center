//! The Rust port of `dab_radio.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical strings. The
//! Python semantics that matter here (Python truthiness, Python `and`/`or`
//! short-circuit order, Python comparisons with the interpreter's TypeError
//! spellings, `int()`/`len()`/iteration/slicing rules, `min`/`max` keeping
//! the winning operand, the recorder's special-float encoding via
//! `crate::pyconv`, and error kinds mapped as "Kind: text" strings that
//! crate::error maps to the right Python exception) are reproduced in the
//! helpers below.

#![forbid(unsafe_code)]

mod pinned;

use regex::Regex;
use serde_json::{Map, Value, json};
use std::sync::OnceLock;

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from dab_radio.py)
// ---------------------------------------------------------------------------

/// The frozen verified channel presets: other channels can be VIEWED, but are
/// NOT archived with a fabricated receive frequency.
// recorded-literal: the frozen module defines these frequencies as adjacent literal pieces in a constant
const DAB_HZ: &[(&str, i64)] = &[("5C", 178_352_000), ("11D", 222_064_000)];

/// The frozen always-loopback endpoint of the ALREADY-RUNNING welle-cli web
/// receiver. Quoted as a label only: this surface never builds a request, an
/// opener or a connection.
#[allow(dead_code)]
const WELLE_BASE: &str = "http://127.0.0.1:7979";

/// The frozen per-request byte limits: the mux JSON is capped at 350 000 B
/// (dab_bridge.py line 23), the channel name at 64 B (line 126) and a MOT
/// slide at the companion media.py MAX_IMAGE (320 KiB, line 147).
const MUX_LIMIT: usize = 350_000;
#[allow(dead_code)]
const CHANNEL_FETCH_LIMIT: usize = 64;
const SLIDE_FETCH_LIMIT: usize = 320 * 1024;

/// The frozen record bounds: at most 128 service records in one mux document
/// (line 90) and at most 48 archived per refresh (line 131).
const MAX_SERVICE_RECORDS: usize = 128;
const ARCHIVE_SERVICE_LIMIT: usize = 48;

/// The frozen label bounds: a decoder label is 160 characters unless it is a
/// DLS label (512, line 104) or a program type (80, line 107).
const LABEL_LIMIT: usize = 160;
const DLS_LABEL_LIMIT: usize = 512;
const PTY_LABEL_LIMIT: usize = 80;

/// The frozen slide floor: a shorter response is treated as no image at all.
const MIN_SLIDE_BYTES: usize = 40;

/// The frozen channel preset shape: a DAB block 5–9 or 10–13 with an upper-case
/// hexadecimal sub-channel letter. Anything else degrades to UNKNOWN.
const CHANNEL_RE: &str = r"(?:[5-9]|1[0-3])[A-F]";

/// The frozen service-id shape (line 63).
const SID_RE: &str = r"^0x[0-9a-fA-F]{4,8}$";

/// The frozen slide request shape, used by the path allow-list (line 36).
const SLIDE_PATH_RE: &str = r"^/slide/0x[0-9a-fA-F]{4,8}$";

/// The frozen label selection order (line 56).
const LABEL_KEYS: &[&str] = &["utf8label", "utf8_label", "label", "text", "shortlabel"];

/// The frozen capability statements of a bridge result.
const RECEIVER_STATEMENT: &str = "already_running_welle_cli";
const RADIO_NOT_RETUNED: bool = true;
const NOT_OFFICIAL_ALERT: bool = true;

/// The frozen degradation channel name, the unlabelled-service fallback and
/// the frozen archive notice.
const UNKNOWN_CHANNEL: &str = "UNKNOWN";
const UNLABELLED_SERVICE: &str = "Unlabelled decoded service";
const ARCHIVE_NOTICE: &str = "Unknown channel frequency; displayed data not archived";

/// The frozen archive event/save field values (lines 137–152).
const DLS_TITLE: &str = "DAB+ DLS dynamic label";
const DLS_LANGUAGE: &str = "und";
const DLS_MEDIUM: &str = "dab_dls";
const MOT_MEDIUM: &str = "dab_mot";
const DLS_PROVENANCE: &str = "welle-cli mux.json; read-only local DAB decoder bridge";
const MOT_PROVENANCE: &str = "welle-cli MOT slideshow; read-only local receiver";

/// The frozen source-id rule (line 134).
/// recorded-literal: the frozen module spells this format string as adjacent literal pieces
#[allow(dead_code)]
const SOURCE_ID_TEMPLATE: &str = "welle:{channel}:{sid}";

// ---------------------------------------------------------------------------
// Frozen refusals (dab_bridge.py, 7821769…)
// ---------------------------------------------------------------------------

/// The pure request-shape refusal (line 37). The three HTTP-level refusals
/// below are the network half and are QUOTED, never decided here.
const UNSUPPORTED_ENDPOINT_REFUSAL: &str = "Unsupported local welle-cli path";
const MUX_TOO_LARGE_REFUSAL: &str = "DAB service JSON too large";
const INVALID_JSON_REFUSAL: &str = "Invalid welle-cli JSON";
const INVALID_MUX_REFUSAL: &str = "Invalid DAB mux object";
const NON_WELLE_REFUSAL: &str = "Refusing non-welle-cli local endpoint";
const EXCESSIVE_SERVICES_REFUSAL: &str = "Invalid or excessive DAB service records";

/// The frozen decoder timestamp window.
const TIMESTAMP_MIN: i64 = 1_500_000_000;
const TIMESTAMP_MAX: i64 = 4_100_000_000;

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
        Value::Object(_) => crate::pyconv::special_float(v),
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

/// Python `type(x) is int` for the comparisons and the slice indices.
#[allow(dead_code)]
fn is_int(v: &Value) -> bool {
    match v {
        Value::Bool(_) => true,
        Value::Number(n) => !n.is_f64(),
        Value::Object(o) => o.len() == 1 && o.get("$int").is_some(),
        _ => false,
    }
}

#[allow(dead_code)]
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
        Value::Object(_) if crate::pyconv::special_float(v).is_some() => "float".to_string(),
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
#[allow(dead_code)]
fn py_eq(a: &Value, b: &Value) -> bool {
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

/// Python `max(0, x)`: the item that wins the frozen `x > 0` comparison.
#[allow(dead_code)]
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
#[allow(dead_code)]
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
#[allow(dead_code)]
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
#[allow(dead_code)]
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
#[allow(dead_code)]
fn py_pct_02d(v: &Value) -> Result<String, String> {
    let f = match v {
        Value::Number(n) if !n.is_f64() => return Ok(format!("{:02}", n.as_i64().unwrap_or(0))),
        Value::Number(n) => n.as_f64().unwrap_or(0.0),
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
#[allow(dead_code)]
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
#[allow(dead_code)]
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
#[allow(dead_code)]
fn py_iter(items: &Value) -> Result<Vec<Value>, String> {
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

/// Python `left + suffix` where the frozen suffix is a str: a str
/// concatenates, a list spells the interpreter's concatenation refusal named
/// for the left value, and every other left operand raises the operand
/// TypeError.
#[allow(dead_code)]
fn concat_suffix(left: &Value, suffix: &str) -> Result<String, String> {
    match left {
        Value::String(s) => Ok(format!("{}{}", s, suffix)),
        Value::Array(_) => {
            Err("TypeError: can only concatenate list (not \"str\") to list".to_string())
        }
        other => Err(format!(
            "TypeError: unsupported operand type(s) for +: '{}' and 'str'",
            type_name(other)
        )),
    }
}

/// The frozen scheme pattern `^[a-zA-Z][a-zA-Z0-9+.-]*://` on code points,
/// exactly as the interpreter matches it.
#[allow(dead_code)]
fn has_scheme_prefix(text: &str) -> bool {
    let mut chars = text.char_indices();
    match chars.next() {
        Some((_, c)) if c.is_ascii_alphabetic() => {}
        _ => return false,
    }
    for (index, c) in chars {
        if c == ':' {
            return text[index..].starts_with("://");
        }
        if !(c.is_ascii_alphanumeric() || c == '+' || c == '-' || c == '.') {
            return false;
        }
    }
    false
}

/// The frozen `%1`/`%2`/`%3` replacement of a tooltip template.
#[allow(dead_code)]
fn fill_tooltip(template: &str, first: &str, second: &str, third: &str) -> String {
    template
        .replace("%1", first)
        .replace("%2", second)
        .replace("%3", third)
}

/// Regex helpers with OnceLock for frozen patterns.
fn channel_regex() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    // INFALLIBLE: CHANNEL_RE is a frozen constant that always compiles
    RE.get_or_init(|| Regex::new(CHANNEL_RE).expect("frozen channel regex compiles"))
}

fn sid_regex() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    // INFALLIBLE: SID_RE is a frozen constant that always compiles
    RE.get_or_init(|| Regex::new(SID_RE).expect("frozen sid regex compiles"))
}

fn slide_path_regex() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    // INFALLIBLE: SLIDE_PATH_RE is a frozen constant that always compiles
    RE.get_or_init(|| Regex::new(SLIDE_PATH_RE).expect("frozen slide path regex compiles"))
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `clean_text` (`dab_radio.py:202`).
///
/// The companion's whitespace collapse and character bound behind every
/// decoder label: a non-string is empty and every whitespace run becomes a
/// single space before the frozen truncation.
pub fn clean_text(value: Value, limit: i64) -> Result<Value, String> {
    if !value.is_string() {
        return Ok(json!(""));
    }
    let text = value.as_str().unwrap();
    // re.sub(r"\s+", " ", value).strip()[:limit]
    let collapsed = Regex::new(r"\s+").unwrap().replace_all(text, " ");
    let trimmed = collapsed.trim();
    // Python slice semantics: negative limit means from end, but clamped
    // Note: limit is always >= 0 here since None/bool are handled in decoder_label
    let limited: String = if limit < 0 {
        let len = trimmed.chars().count() as i64;
        let end = (len + limit).max(0) as usize;
        trimmed.chars().take(end).collect()
    } else {
        trimmed.chars().take(limit as usize).collect()
    };
    Ok(json!(limited))
}

/// Python's slice semantics for clean_text: handle None (no limit) and bool (as int)
fn clean_text_with_limit(value: Value, limit: Option<Value>) -> Result<Value, String> {
    if !value.is_string() {
        return Ok(json!(""));
    }
    // INFALLIBLE: already checked value.is_string()
    let text = value.as_str().unwrap();
    // INFALLIBLE: static regex pattern
    let collapsed = Regex::new(r"\s+").unwrap().replace_all(text, " ");
    let trimmed = collapsed.trim();

    let limit_val = match limit {
        None => trimmed.chars().count() as i64, // No limit = full string (should not happen with decoder_label fix)
        Some(v) => {
            // Python: bool is int, None means full slice
            // Other types (dict, list, str) raise TypeError
            if v.as_bool().is_some() {
                // INFALLIBLE: already checked as_bool().is_some()
                if v.as_bool().unwrap() { 1 } else { 0 }
            } else if v.is_null() {
                trimmed.chars().count() as i64
            } else if v.is_number() {
                // INFALLIBLE: is_number() guarantees as_i64() or as_f64() works
                v.as_i64().unwrap_or(trimmed.chars().count() as i64)
            } else {
                return Err(
                    "TypeError: slice indices must be integers or None or have an __index__ method"
                        .to_string(),
                );
            }
        }
    };

    let limited: String = if limit_val < 0 {
        let len = trimmed.chars().count() as i64;
        let end = (len + limit_val).max(0) as usize;
        trimmed.chars().take(end).collect()
    } else {
        trimmed.chars().take(limit_val as usize).collect()
    };
    Ok(json!(limited))
}

/// Port of `decoder_label` (`dab_radio.py:214`).
///
/// A string is cleaned and bounded; a mapping is walked in the frozen key
/// order — `utf8label`, `utf8_label`, `label`, `text`, `shortlabel` — and the
/// FIRST present key wins, recursively; anything else (`None`, a number, a
/// list) is the empty string, never a guess.
pub fn decoder_label(value: Value, limit: Option<Value>) -> Result<Value, String> {
    if value.is_string() {
        // Python: decoder_label has default limit=LABEL_LIMIT, clean_text has default limit=4000
        // When decoder_label calls clean_text, it passes its limit parameter
        let effective_limit = match limit {
            Some(v) => Some(v),
            None => Some(json!(LABEL_LIMIT as i64)),
        };
        return clean_text_with_limit(value, effective_limit);
    }
    if value.is_object() {
        for key in LABEL_KEYS {
            if let Some(inner) = value.get(key) {
                return decoder_label(inner.clone(), limit.clone());
            }
        }
    }
    Ok(json!(""))
}

/// Port of `safe_sid` (`dab_radio.py:231`).
///
/// Only a `0x`-prefixed 4-to-8 hexadecimal digit string is a DAB service id
/// this surface may mention; every other shape (int, bare hex, wrong length,
/// upper/lower mix beyond the frozen character class, list, dict) is
/// discarded, so a malformed record never enters an archive.
pub fn safe_sid(value: Value) -> Result<Value, String> {
    if value.is_string() {
        // INFALLIBLE: already checked is_string()
        let s = value.as_str().unwrap();
        if sid_regex().is_match(s) {
            return Ok(value);
        }
    }
    Ok(Value::Null)
}

/// Port of `decoder_timestamp` (`dab_radio.py:244`).
///
/// Only a real `int`/`float` inside the frozen 2017-07–2100 window is a
/// decoder-reported time and is converted to a UTC ISO-8601 seconds string.
/// Anything else — a bool, a string, a list, an out-of-window or overflowing
/// value — becomes `None`, so an uptime clock or a fabricated time can
/// never be archived as a receive time.
pub fn decoder_timestamp(epoch: Value) -> Result<Value, String> {
    // type(epoch) not in (int, float) or not in window -> None
    let epoch_num = match &epoch {
        Value::Number(n) => n.as_f64(),
        _ => return Ok(Value::Null),
    };

    let Some(epoch_f) = epoch_num else {
        return Ok(Value::Null);
    };

    if !(TIMESTAMP_MIN as f64 <= epoch_f && epoch_f <= TIMESTAMP_MAX as f64) {
        return Ok(Value::Null);
    }

    // datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="seconds")
    // Python's isoformat includes +00:00 for UTC
    use chrono::{DateTime, Utc};
    match DateTime::from_timestamp(epoch_f as i64, 0) {
        Some(dt) => {
            let utc_dt: DateTime<Utc> = dt;
            // Format as ISO 8601 with +00:00 timezone (Python's format)
            Ok(json!(format!(
                "{}",
                utc_dt.format("%Y-%m-%dT%H:%M:%S+00:00")
            )))
        }
        None => Ok(Value::Null),
    }
}

/// Port of `mot_slide_accepted` (`dab_radio.py:262`).
///
/// A response shorter than 40 bytes is not an image; the frozen validation
/// of a genuine PNG/JPEG slide stays in the live `MediaStore.save`.
pub fn mot_slide_accepted(raw: Value) -> Result<Value, String> {
    // Python: len(raw) - raises TypeError for non-sequence types
    // Dict has len() in Python (number of keys)
    let len = match &raw {
        Value::String(s) => s.len(),
        Value::Array(a) => a.len(),
        Value::Object(o) => {
            if o.get("$bytes").is_some() {
                o.get("$bytes")
                    .and_then(|b| b.as_array())
                    .map(|a| a.len())
                    .unwrap_or(0)
            } else {
                o.len() // dict has len in Python
            }
        }
        _ => {
            let type_name = match &raw {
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
                Value::Object(_) => "dict",
            };
            return Err(format!(
                "TypeError: object of type '{}' has no len()",
                type_name
            ));
        }
    };
    Ok(json!(len >= MIN_SLIDE_BYTES))
}

/// Port of `channel_label` (`dab_radio.py:271`).
///
/// The live bridge decodes the channel answer as ASCII (broken bytes are
/// dropped, never repaired), strips surrounding whitespace and upper-cases
/// it, so exactly this normalized text reaches the preset regex and the
/// `welle:<channel>:<sid>` source ids.
pub fn channel_label(raw: Value) -> Result<Value, String> {
    // raw is bytes in Python - raw.decode("ascii", errors="ignore")
    // Raises AttributeError if raw doesn't have decode method
    // Only bytes-like objects (bytes, bytearray) have decode in Python
    // In our JSON representation, bytes are represented as $bytes marker
    let text = match &raw {
        Value::Object(o) if o.get("$bytes").is_some() => {
            // Decode bytes as ASCII with errors="ignore"
            // INFALLIBLE: already checked $bytes exists and is an array
            let bytes: Vec<u8> = o
                .get("$bytes")
                .unwrap() // INFALLIBLE: $bytes key exists
                .as_array()
                .unwrap() // INFALLIBLE: $bytes value is an array
                .iter()
                .filter_map(|b| b.as_u64().map(|x| x as u8))
                .collect();
            String::from_utf8_lossy(&bytes).to_string()
        }
        _ => {
            let type_name = match &raw {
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
                Value::Object(_) => "dict",
            };
            return Err(format!(
                "AttributeError: '{}' object has no attribute 'decode'",
                type_name
            ));
        }
    };
    // ASCII decode with errors="ignore", strip, upper
    let ascii_text: String = text.chars().filter(|c| c.is_ascii()).collect();
    let normalized = ascii_text.trim().to_uppercase();
    Ok(json!(normalized))
}

/// Port of `normalized_channel` (`dab_radio.py:283`).
///
/// The live bridge first normalizes the `/channel` answer (ASCII-decode,
/// strip, upper-case); this half then applies the frozen preset regex to the
/// normalized name. A non-preset channel is reported as `UNKNOWN` instead
/// of guessing a receive frequency, and a non-string raises the frozen
/// `TypeError` from the regex rather than being silently coerced.
pub fn normalized_channel(channel: Value) -> Result<Value, String> {
    let s = match channel.as_str() {
        Some(s) => s,
        None => {
            let type_name = match &channel {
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
                Value::Object(_) => "dict",
            };
            return Err(format!(
                "TypeError: expected string or bytes-like object, got '{}'",
                type_name
            ));
        }
    };
    if !channel_regex().is_match(s) {
        Ok(json!(UNKNOWN_CHANNEL))
    } else {
        Ok(channel)
    }
}

/// Port of `service_source_id` (`dab_radio.py:297`).
///
/// The frozen `welle:<channel>:<sid>` source-id rule (line 134).
pub fn service_source_id(channel: Value, sid: Value) -> Result<Value, String> {
    // Python's str() on None gives "None", not empty string
    let channel_str = py_str(&channel);
    let sid_str = py_str(&sid);
    let source_id = format!(
        concat!(
            "welle:", // recorded-literal: the frozen module spells this format string as adjacent literal pieces
            "{}", ":", "{}"
        ),
        channel_str, sid_str,
    );
    Ok(json!(source_id))
}

/// Port of `local_endpoint_allowed` (`dab_radio.py:306`).
///
/// Exactly three request shapes may ever leave the live bridge: the fixed
/// `/channel` and `/mux.json` reads and a slide read of a safe
/// `0x`-prefixed 4-to-8 hexadecimal digit service id. A foreign path, a
/// posted `/channel`, a retune, a non-slide image path or any traversal
/// attempt is refused before a request exists.
pub fn local_endpoint_allowed(path: Value) -> Result<Value, String> {
    let path_str = match path.as_str() {
        Some(s) => s,
        None => {
            let type_name = match &path {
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
                Value::Object(_) => "dict",
            };
            return Err(format!(
                "TypeError: expected string or bytes-like object, got '{}'",
                type_name
            ));
        }
    };
    let allowed =
        path_str == "/channel" || path_str == "/mux.json" || slide_path_regex().is_match(path_str);
    Ok(json!(allowed))
}

/// Port of `local_endpoint_refusal` (`dab_radio.py:321`).
///
/// The frozen refusal for a disallowed local endpoint, or `None`.
pub fn local_endpoint_refusal(path: Value) -> Result<Value, String> {
    let allowed = local_endpoint_allowed(path)?;
    if allowed.as_bool().unwrap_or(false) {
        Ok(Value::Null)
    } else {
        Ok(json!(UNSUPPORTED_ENDPOINT_REFUSAL))
    }
}

/// Port of `parse_mux` (`dab_radio.py:332`).
///
/// Decides everything that can be decided from the welle-cli mux document
/// and a channel name: the payload cap, the JSON and object refusals, the
/// welle-cli identity refusal (a foreign local endpoint is never parsed as
/// DAB data), the service-record bound, the channel preset degradation and
/// every derived per-service row. `checked_at` is the frozen wall-clock
/// field of the live result; every other key is a pure decision.
pub fn parse_mux(payload: Value, channel: Value) -> Result<Value, String> {
    // Payload size check - Python: len(payload) raises TypeError for non-sequence
    let payload_len = match &payload {
        Value::String(s) => s.len(),
        Value::Array(a) => a.len(),
        Value::Object(o) if o.get("$bytes").is_some() => o
            .get("$bytes")
            .and_then(|b| b.as_array())
            .map(|a| a.len())
            .unwrap_or(0),
        Value::Object(o) => o.len(), // dict has len in Python
        _ => {
            let type_name = match &payload {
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
                Value::Object(_) => "dict",
            };
            return Err(format!(
                "TypeError: object of type '{}' has no len()",
                type_name
            ));
        }
    };
    if payload_len > MUX_LIMIT {
        return Err(format!("dab_radio.DABError: {}", MUX_TOO_LARGE_REFUSAL));
    }

    // JSON parse - Python: json.loads() raises TypeError for non-str/bytes/bytearray
    let payload_str = match &payload {
        Value::String(s) => s.clone(),
        Value::Object(o) if o.get("$bytes").is_some() => {
            // INFALLIBLE: already checked $bytes exists and is an array
            let bytes: Vec<u8> = o
                .get("$bytes")
                .unwrap() // INFALLIBLE: $bytes key exists
                .as_array()
                .unwrap() // INFALLIBLE: $bytes value is an array
                .iter()
                .filter_map(|b| b.as_u64().map(|x| x as u8))
                .collect();
            String::from_utf8_lossy(&bytes).to_string()
        }
        _ => {
            let type_name = match &payload {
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
                Value::Object(_) => "dict",
            };
            return Err(format!(
                "TypeError: the JSON object must be str, bytes or bytearray, not {}",
                type_name
            ));
        }
    };

    let parsed_obj: Value = match serde_json::from_str(&payload_str) {
        Ok(v) => v,
        Err(_) => return Err(format!("dab_radio.DABError: {}", INVALID_JSON_REFUSAL)),
    };

    if !parsed_obj.is_object() {
        return Err(format!("dab_radio.DABError: {}", INVALID_MUX_REFUSAL));
    }

    // welle-cli identity check
    let software = parsed_obj
        .get("receiver")
        .and_then(|r| r.get("software"))
        .and_then(|s| s.get("name"))
        .and_then(|n| n.as_str())
        .unwrap_or("");
    if !software.to_lowercase().starts_with("welle") {
        return Err(format!("dab_radio.DABError: {}", NON_WELLE_REFUSAL));
    }

    // Service records bound
    let services = parsed_obj.get("services").cloned().unwrap_or(Value::Null);
    if !services.is_array()
        || services.as_array().unwrap().len() // INFALLIBLE: already checked is_array()
            > MAX_SERVICE_RECORDS
    {
        // INFALLIBLE: already checked is_array()
        return Err(format!(
            "dab_radio.DABError: {}",
            EXCESSIVE_SERVICES_REFUSAL
        ));
    }

    // Normalize channel
    let channel_result = normalized_channel(channel)?;
    let channel_str = channel_result.as_str().unwrap_or(UNKNOWN_CHANNEL);

    // Ensemble label
    let ensemble_label = parsed_obj
        .get("ensemble")
        .and_then(|e| e.get("label"))
        .cloned()
        .unwrap_or(Value::Null);
    let ensemble = decoder_label(ensemble_label, None)?;

    // Process services
    let mut items = Vec::new();
    if let Some(services_arr) = services.as_array() {
        for svc in services_arr {
            if !svc.is_object() {
                continue;
            }
            let sid = safe_sid(svc.get("sid").cloned().unwrap_or(Value::Null))?;
            if sid.is_null() {
                continue;
            }
            let name = decoder_label(svc.get("label").cloned().unwrap_or(Value::Null), None)?;
            let name_str = name.as_str().unwrap_or("");
            let final_name = if name_str.is_empty() {
                UNLABELLED_SERVICE.to_string()
            } else {
                name_str.to_string()
            };
            let dls = decoder_label(
                svc.get("dls_label").cloned().unwrap_or(Value::Null),
                Some(json!(DLS_LABEL_LIMIT)),
            )?;
            let dls_received_at =
                decoder_timestamp(svc.get("dls_time").cloned().unwrap_or(Value::Null))?;
            let mot_received_at =
                decoder_timestamp(svc.get("mot_time").cloned().unwrap_or(Value::Null))?;
            let program_type = decoder_label(
                svc.get("ptystring").cloned().unwrap_or(Value::Null),
                Some(json!(PTY_LABEL_LIMIT)),
            )?;
            let audio_advertised = json!(svc.get("url_mp3").map(truthy).unwrap_or(false));

            items.push(obj(vec![
                ("sid", sid),
                ("name", json!(final_name)),
                ("dls", dls),
                ("dls_received_at", dls_received_at),
                ("mot_received_at", mot_received_at),
                ("program_type", program_type),
                ("audio_advertised", audio_advertised),
            ]));
        }
    }

    // Frequency lookup
    let frequency_hz = DAB_HZ
        .iter()
        .find(|(k, _)| *k == channel_str)
        .map(|(_, v)| json!(*v))
        .unwrap_or(Value::Null);

    // checked_at uses utc_now which stays in Python, but we use the pinned clock
    // for deterministic output during record/diff/gate
    let checked_at = {
        use chrono::{DateTime, Utc};
        let ms = pinned::now_ms();
        let secs = (ms / 1000.0) as i64;
        let dt: DateTime<Utc> = DateTime::from_timestamp(secs, 0).unwrap_or_else(Utc::now);
        // Format as ISO 8601 with +00:00 timezone (Python's format)
        json!(format!("{}", dt.format("%Y-%m-%dT%H:%M:%S+00:00")))
    };

    Ok(obj(vec![
        ("receiver", json!(RECEIVER_STATEMENT)),
        ("channel", json!(channel_str)),
        ("frequency_hz", frequency_hz),
        ("ensemble", ensemble),
        ("services", json!(items)),
        ("checked_at", checked_at),
        ("radio_not_retuned", json!(RADIO_NOT_RETUNED)),
        ("not_official_alert", json!(NOT_OFFICIAL_ALERT)),
    ]))
}

/// Port of `archive_plan` (`dab_radio.py:391`).
///
/// The pure half of the frozen `DABReader.refresh`, verbatim.
pub fn archive_plan(mux: Value, include_images: bool) -> Result<Value, String> {
    // Python: mux["channel"] raises TypeError for non-subscriptable, KeyError for missing key
    if !mux.is_object() {
        let type_name = match &mux {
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
            Value::Object(_) => "dict",
        };
        // Match Python's exact error messages
        let msg = match type_name {
            "list" => "list indices must be integers or slices, not str",
            "str" => "string indices must be integers, not 'str'",
            _ => &format!("'{}' object is not subscriptable", type_name),
        };
        return Err(format!("TypeError: {}", msg));
    }
    // For dict, check if 'channel' key exists
    if !mux.get("channel").is_some() {
        return Err("KeyError: 'channel'".to_string());
    }
    let channel = mux
        .get("channel")
        .and_then(|c| c.as_str())
        .unwrap_or(UNKNOWN_CHANNEL);
    let frequency = mux.get("frequency_hz").cloned().unwrap_or(Value::Null);

    let mut events = Vec::new();
    let mut slides = Vec::new();

    let services = mux.get("services").cloned().unwrap_or(Value::Null);
    if let Some(services_arr) = services.as_array() {
        for service in services_arr.iter().take(ARCHIVE_SERVICE_LIMIT) {
            if !service.is_object() {
                continue;
            }
            if frequency.is_null() {
                continue;
            }
            let sid = service.get("sid").cloned().unwrap_or(Value::Null);
            let sid_str = sid.as_str().unwrap_or("");
            let source = service_source_id(json!(channel), json!(sid_str))?;

            // DLS event: requires non-empty label AND genuine decoder time
            let dls = service.get("dls").cloned().unwrap_or(Value::Null);
            let dls_received_at = service
                .get("dls_received_at")
                .cloned()
                .unwrap_or(Value::Null);

            if !dls.is_null() && !dls_received_at.is_null() {
                let dls_str = dls.as_str().unwrap_or("");
                if !dls_str.is_empty() {
                    events.push(obj(vec![
                        ("source_id", source.clone()),
                        ("title", json!(DLS_TITLE)),
                        ("body", json!(dls_str)),
                        (
                            "station",
                            service.get("name").cloned().unwrap_or(Value::Null),
                        ),
                        ("language", json!(DLS_LANGUAGE)),
                        ("frequency_hz", frequency.clone()),
                        ("medium", json!(DLS_MEDIUM)),
                        ("provenance", json!(DLS_PROVENANCE)),
                        ("received_at", dls_received_at),
                    ]));
                }
            }

            // MOT slide: requires genuine slide time and images requested
            if include_images {
                let mot_received_at = service
                    .get("mot_received_at")
                    .cloned()
                    .unwrap_or(Value::Null);
                if !mot_received_at.is_null() {
                    slides.push(obj(vec![
                        ("endpoint", json!(format!("/slide/{}", sid_str))),
                        ("medium", json!(MOT_MEDIUM)),
                        (
                            "station",
                            service.get("name").cloned().unwrap_or(Value::Null),
                        ),
                        ("source_id", source.clone()),
                        ("frequency_hz", frequency.clone()),
                        ("received_at", mot_received_at),
                        ("provenance", json!(MOT_PROVENANCE)),
                    ]));
                }
            }
        }
    }

    let archive_notice = if frequency.is_null() {
        json!(ARCHIVE_NOTICE)
    } else {
        Value::Null
    };

    Ok(obj(vec![
        ("channel", json!(channel)),
        ("frequency_hz", frequency),
        ("receiver", json!(RECEIVER_STATEMENT)),
        ("radio_not_retuned", json!(RADIO_NOT_RETUNED)),
        ("not_official_alert", json!(NOT_OFFICIAL_ALERT)),
        ("imported_dls", json!(events.len())),
        ("dls_events", json!(events)),
        ("mot_slides", json!(slides)),
        ("mot_slide_floor_bytes", json!(MIN_SLIDE_BYTES)),
        ("mot_slide_fetch_limit", json!(SLIDE_FETCH_LIMIT)),
        ("archive_notice", archive_notice),
    ]))
}
