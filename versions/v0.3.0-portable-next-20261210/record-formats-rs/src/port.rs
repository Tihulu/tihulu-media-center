//! The Rust port of `record_formats.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical strings. The
//! Python semantics that matter here (Python truthiness, `and`/`or`
//! returning the deciding operand, `str()`/`repr()` spellings, numeric and
//! sequence concatenation, `fnmatch` globbing, the listing's sort order and
//! the interpreter's error spellings) are reproduced in the helpers below.
//!
//! A recorded `moment` argument crosses as `{"$datetime": iso}` and decodes
//! back as a plain one-key dict, so the original saw a dict that has no
//! `strftime` — the port reproduces exactly that. A caller-supplied
//! `datetime.datetime` reaches the port through `lib.rs` as the bridge's own
//! `{"$moment": [year, month, day, hour, minute, second]}` marker, the fields
//! the frozen `strftime("%Y%m%dT%H%M%SZ")` reads.

#![forbid(unsafe_code)]

use serde_json::{Map, Value, json};

use crate::js;

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from record_formats.py)
// ---------------------------------------------------------------------------

/// The frozen medium markers (`record_formats.py` lines 152-153).
const MEDIUM_FM: &str = "fm";
const MEDIUM_TV: &str = "tv";

/// The frozen recording size cap (line 162): 1 GiB, after which the
/// recording file is closed and the live playback continues.
const MAX_RECORD_BYTES: i64 = 1_073_741_824;

/// The frozen recording-name shape (lines 176-183).
const SESSION_PREFIX_LENGTH: usize = 10;
const FM_NAME_MARKER: &str = "-FM-";
const TV_NAME_MARKER: &str = "-TV-";
const FM_EXTENSION: &str = ".mp3";
const TV_EXTENSION: &str = ".mp4";
const FM_NAME_GLOB: &str = "*-FM-*.mp3";
const TV_NAME_GLOB: &str = "*-TV-*.mp4";

/// The frozen listing and name caps (lines 186-187).
const MAX_LISTED_RECORDINGS: usize = 100;
const MAX_RECORDING_NAME_LENGTH: usize = 120;

/// The frozen output formats and labels (lines 197-199), quoted verbatim.
const FM_MIME_FORMAT: &str = "audio/mpeg";
const TV_MIME_FORMAT: &str = "video/mp4";
const FM_BACKEND_LABEL: &str = "rtl_fm \u{2192} ffmpeg libmp3lame";

/// The frozen radio encoder decision (lines 212-217), quoted verbatim:
/// s16le 32 kHz mono PCM in, video disabled, audio transcoded to libmp3lame
/// at 96k, mp3 out.
const FM_FFMPEG_ARGS: [&str; 19] = [
    "-hide_banner",
    "-loglevel",
    "error",
    "-f",
    "s16le",
    "-ar",
    "32000",
    "-ac",
    "1",
    "-i",
    "pipe:0",
    "-vn",
    "-codec:a",
    "libmp3lame",
    "-b:a",
    "96k",
    "-f",
    "mp3",
    "pipe:1",
];

/// The frozen TV relay/recording decision (lines 235-244), quoted verbatim:
/// the first video and the optional first audio stream, video transcoded to
/// libx264 at crf 29 for low latency, audio transcoded to aac at 96k,
/// fragmented mp4 out.
const TV_FFMPEG_HEAD_ARGS: [&str; 4] = ["-hide_banner", "-loglevel", "error", "-nostdin"];
const TV_FFMPEG_TAIL_ARGS: [&str; 27] = [
    "-map",
    "0:v:0",
    "-map",
    "0:a:0?",
    "-c:v",
    "libx264",
    "-preset",
    "ultrafast",
    "-tune",
    "zerolatency",
    "-crf",
    "29",
    "-pix_fmt",
    "yuv420p",
    "-threads",
    "2",
    "-c:a",
    "aac",
    "-b:a",
    "96k",
    "-ar",
    "44100",
    "-movflags",
    "frag_keyframe+empty_moov+default_base_moof",
    "-f",
    "mp4",
    "pipe:1",
];

/// The frozen optional PCM speech tap (lines 252-253), quoted verbatim: a
/// second mono 16-bit 32 kHz PCM pipe, appended only when a pipe descriptor
/// is supplied.
const TV_PCM_TAP_ARGS: [&str; 9] = [
    "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "32000", "-f", "s16le",
];

/// The frozen sentences (lines 256-264), quoted verbatim.
const FM_SIZE_LIMIT_NOTE: &str = "Recording size limit reached; live play continues";
const TV_SIZE_LIMIT_NOTE: &str = "TV recording reached 1 GiB; playback continues";
const FM_FFMPEG_MISSING_REFUSAL: &str = "ffmpeg missing; cannot encode browser MP3";
const TV_FFMPEG_MISSING_REFUSAL: &str = "ffmpeg missing";
const RTLSDR_MISSING_REFUSAL: &str = "rtl_fm missing";
const FM_FLAGS_REFUSAL: &str = "Record/subtitles flags must be Boolean";
const TV_FLAGS_REFUSAL: &str = "TV flags must be Boolean";
const TV_TUNER_LEASE_REFUSAL: &str = concat!(
    "User must confirm dedicated upstream TV tuner ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "lease"
);

// ---------------------------------------------------------------------------
// The value shapes the bridge crosses
// ---------------------------------------------------------------------------

fn obj(pairs: Vec<(&str, Value)>) -> Value {
    let mut map = Map::new();
    for (k, v) in pairs {
        map.insert(k.to_string(), v);
    }
    Value::Object(map)
}

/// The one-key marker a value carries when the bridge decodes it back into
/// a non-dict value (a number, a tuple, a set, bytes, a path, an instance);
/// markers the decoder leaves alone (a recorded `{"$datetime": iso}`, for
/// one) decode as the plain dicts they are.
fn decoded_marker(v: &Value) -> Option<&str> {
    match v {
        Value::Object(o) if o.len() == 1 => {
            let key = o.keys().next()?;
            match key.as_str() {
                "$num" | "$int" | "$float" | "$tuple" | "$set" | "$bytes" | "$path" | "$utf16"
                | "$codepoints" | "$undefined" | "$object" | "$moment" => Some(key),
                _ => None,
            }
        }
        _ => None,
    }
}

/// Whether the value is a mapping for the attribute and item decisions: a
/// plain object, or the recorder's `$dict` marker for non-str keys. The
/// other markers decode back into the non-mapping values they stand for.
fn dict_like(v: &Value) -> bool {
    match v {
        Value::Object(o) => {
            if o.len() == 1 && o.contains_key("$dict") {
                return true;
            }
            decoded_marker(v).is_none()
        }
        _ => false,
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
        Value::Object(o) => {
            if let Some(f) = crate::pyconv::special_float(v) {
                // The special floats keep Python's truthiness: NaN is
                // truthy, the infinities are truthy and -0.0 is falsy.
                return f != 0.0;
            }
            match decoded_marker(v) {
                Some("$tuple") | Some("$bytes") | Some("$set") | Some("$dict") | Some("$utf16")
                | Some("$codepoints") => o
                    .values()
                    .next()
                    .and_then(Value::as_array)
                    .is_some_and(|items| !items.is_empty()),
                Some("$int") | Some("$float") => o
                    .values()
                    .next()
                    .and_then(Value::as_str)
                    .and_then(|digits| digits.parse::<f64>().ok())
                    .is_some_and(|f| f != 0.0),
                Some("$undefined") => false,
                // A path is always truthy, and a datetime or an instance is
                // truthy unless its class says otherwise; the string markers
                // follow their own emptiness (CP166).
                Some("$path") | Some("$moment") | Some("$object") => true,
                // A plain dict — a recorded marker the decoder left alone
                // included — truthies by its key count.
                _ => !o.is_empty(),
            }
        }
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

/// The exact decimal digits of a Python int-compatible value: a JSON int, a
/// bool (which is an int) and a Python int too large for JSON, which
/// crosses as the recorder's `$int` marker.
fn decimal_of(v: &Value) -> Option<String> {
    match v {
        Value::Bool(b) => Some(i64::from(*b).to_string()),
        Value::Number(n) if !n.is_f64() => match n.as_i64() {
            Some(i) => Some(i.to_string()),
            None => n.as_u64().map(|u| u.to_string()),
        },
        Value::Object(o) if o.len() == 1 => o.get("$int")?.as_str().map(str::to_string),
        _ => None,
    }
}

/// A decimal string as the value the recorder hands back: a JSON int while
/// it fits, the recorder's `$int` marker for a Python int too large for it.
fn decimal_to_value(digits: String) -> Value {
    match digits.parse::<i64>() {
        Ok(i) => json!(i),
        Err(_) => json!({"$int": digits}),
    }
}

/// True when the non-negative digit string `a` compares `<=` `b`.
fn digits_le(a: &str, b: &str) -> bool {
    let a = a.trim_start_matches('0');
    let b = b.trim_start_matches('0');
    match a.len().cmp(&b.len()) {
        std::cmp::Ordering::Less => true,
        std::cmp::Ordering::Greater => false,
        std::cmp::Ordering::Equal => a <= b,
    }
}

/// True when the signed decimal `a` compares `<=` the signed decimal `b`.
fn decimal_le(a: &str, b: &str) -> bool {
    let (a_negative, a) = (a.starts_with('-'), a.trim_start_matches('-'));
    let (b_negative, b) = (b.starts_with('-'), b.trim_start_matches('-'));
    match (a_negative, b_negative) {
        (false, true) => false,
        (true, false) => true,
        (false, false) => digits_le(a, b),
        (true, true) => !digits_le(a, b),
    }
}

/// The exact decimal sum of two non-negative digit strings.
fn add_digits(a: &str, b: &str) -> String {
    let mut out = Vec::with_capacity(a.len().max(b.len()) + 1);
    let (mut i, mut j, mut carry) = (a.len(), b.len(), 0u8);
    while i > 0 || j > 0 || carry > 0 {
        let sum = carry
            + i.checked_sub(1)
                .map(|k| a.as_bytes()[k] - b'0')
                .unwrap_or(0)
            + j.checked_sub(1)
                .map(|k| b.as_bytes()[k] - b'0')
                .unwrap_or(0);
        out.push(b'0' + sum % 10);
        carry = sum / 10;
        i = i.saturating_sub(1);
        j = j.saturating_sub(1);
    }
    out.iter().rev().map(|d| *d as char).collect()
}

/// The exact decimal difference `a - b` of two non-negative digit strings
/// where `a >= b`.
fn subtract_digits(a: &str, b: &str) -> String {
    let mut out = Vec::with_capacity(a.len());
    let (mut i, mut j, mut borrow) = (a.len(), b.len(), 0i8);
    while i > 0 {
        i -= 1;
        let mut digit = (a.as_bytes()[i] - b'0') as i8 - borrow;
        if j > 0 {
            j -= 1;
            digit -= (b.as_bytes()[j] - b'0') as i8;
        }
        if digit < 0 {
            digit += 10;
            borrow = 1;
        } else {
            borrow = 0;
        }
        out.push(digit as u8 + b'0');
    }
    let text: String = out.iter().rev().map(|d| *d as char).collect();
    let trimmed = text.trim_start_matches('0');
    if trimmed.is_empty() {
        "0".to_string()
    } else {
        trimmed.to_string()
    }
}

fn split_sign(digits: &str) -> (bool, &str) {
    match digits.strip_prefix('-') {
        Some(rest) => (true, rest),
        None => (false, digits),
    }
}

/// The exact decimal sum of two signed decimal integers.
fn add_decimal(a: &str, b: &str) -> String {
    let (a_negative, a) = split_sign(a);
    let (b_negative, b) = split_sign(b);
    match (a_negative, b_negative) {
        (false, false) => add_digits(a, b),
        (true, true) => format!("-{}", add_digits(a, b)),
        // Opposite signs: the larger magnitude wins, minus the smaller,
        // under the larger's own sign.
        _ => {
            let (big, small, negative) = if digits_le(b, a) {
                (a, b, a_negative)
            } else {
                (b, a, b_negative)
            };
            let difference = subtract_digits(big, small);
            if negative && difference != "0" {
                format!("-{difference}")
            } else {
                difference
            }
        }
    }
}

fn type_name(v: &Value) -> String {
    match decoded_marker(v) {
        Some("$num") | Some("$float") => "float".to_string(),
        Some("$int") => "int".to_string(),
        Some("$tuple") => "tuple".to_string(),
        Some("$set") => "set".to_string(),
        Some("$bytes") => "bytes".to_string(),
        // A path crosses as a `pathlib.Path`, whose type name is PosixPath
        // on this platform.
        Some("$path") => "PosixPath".to_string(),
        Some("$utf16") | Some("$codepoints") => "str".to_string(),
        Some("$undefined") => "NoneType".to_string(),
        // An instance carries its own class name.
        Some("$object") => v
            .get("$object")
            .and_then(Value::as_str)
            .unwrap_or("object")
            .to_string(),
        // The bridge's marker for a caller-supplied datetime, the subject of
        // the frozen strftime; the interpreter names the C type in full.
        Some("$moment") => "datetime.datetime".to_string(),
        // Any other marker the decoder leaves alone is the dict it is.
        Some(_) => "dict".to_string(),
        None => match v {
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
            Value::Object(_) => "dict".to_string(),
        },
    }
}

/// Python `str()` of a float: the interpreter's shortest round-trip
/// spelling, fixed with a forced fraction inside the 1e-4..1e16 window and
/// scientific outside it.
fn py_float_str(x: f64) -> String {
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
    let negative = x < 0.0;
    let scientific = format!("{:e}", x.abs());
    let (mantissa, exponent) = match scientific.split_once('e') {
        Some(parts) => parts,
        None => (scientific.as_str(), "0"),
    };
    let exponent: i32 = exponent.parse().unwrap_or(0);
    let digits: String = mantissa.chars().filter(|c| c.is_ascii_digit()).collect();
    let body = if (-4..16).contains(&exponent) {
        // Fixed notation, always with a fraction.
        if exponent >= 0 {
            let point = (exponent as usize + 1).min(digits.len());
            let whole = &digits[..point];
            let fraction = &digits[point..];
            if fraction.is_empty() {
                format!("{whole}.0")
            } else {
                let padding = "0".repeat(exponent as usize + 1 - digits.len());
                format!("{whole}{padding}.{fraction}")
            }
        } else {
            format!("0.{}{digits}", "0".repeat((-exponent - 1) as usize))
        }
    } else {
        // Scientific notation with at least two exponent digits.
        let (first, rest) = digits.split_at(1);
        let mantissa = if rest.is_empty() {
            first.to_string()
        } else {
            format!("{first}.{rest}")
        };
        format!("{mantissa}e{exponent:+03}")
    };
    if negative { format!("-{body}") } else { body }
}

/// The escaped body of a Python string repr, quote and all, over the code
/// points of the str: the ASCII escape for a lone surrogate (which a Rust
/// char cannot hold) and the interpreter's escapes for the rest.
fn py_str_repr(points: &[u32]) -> String {
    let quote = if points.contains(&u32::from('\'')) && !points.contains(&u32::from('"')) {
        '"'
    } else {
        '\''
    };
    let mut out = String::with_capacity(points.len() + 2);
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
            Some(c) if (c as u32) < 0x20 || (0x7F..0xA0).contains(&(c as u32)) => {
                out.push_str(&format!("\\x{:02x}", c as u32));
            }
            Some(c) => out.push(c),
        }
    }
    out.push(quote);
    out
}

/// Python `repr()` of the bytes the `$bytes` marker stands for.
fn py_bytes_repr(items: &[Value]) -> String {
    let mut out = String::from("b'");
    for item in items {
        let byte = item.as_u64().unwrap_or(0) as u8;
        match byte {
            b'\\' => out.push_str("\\\\"),
            b'\'' => out.push_str("\\'"),
            b'\n' => out.push_str("\\n"),
            b'\r' => out.push_str("\\r"),
            b'\t' => out.push_str("\\t"),
            0x20..=0x7E => out.push(byte as char),
            _ => out.push_str(&format!("\\x{byte:02x}")),
        }
    }
    out.push('\'');
    out
}

/// Python `str()` for the value shapes this surface sees: a str (a
/// lone-surrogate marker included) is itself, so the value-preserving paths
/// echo the marker unchanged rather than spelling it, and `py_str` spells the
/// shapes that have no Rust spelling of their own.
fn rendered_str(v: &Value) -> Value {
    if js::is_str_value(v) {
        return v.clone();
    }
    json!(py_str(v))
}

/// Python `str()` for the value shapes this surface sees.
fn py_str(v: &Value) -> String {
    match v {
        Value::Null => "None".to_string(),
        Value::Bool(b) => if *b { "True" } else { "False" }.to_string(),
        Value::Number(n) => match n.as_i64() {
            Some(i) if !n.is_f64() => i.to_string(),
            _ => match n.as_u64() {
                Some(u) if !n.is_f64() => u.to_string(),
                _ => py_float_str(n.as_f64().unwrap_or(f64::NAN)),
            },
        },
        Value::String(s) => s.clone(),
        Value::Array(a) => py_list_repr(a),
        Value::Object(o) => {
            if let Some(f) = crate::pyconv::special_float(v) {
                return py_float_str(f);
            }
            match decoded_marker(v) {
                Some("$int") | Some("$float") => {
                    return o
                        .values()
                        .next()
                        .and_then(Value::as_str)
                        .unwrap_or("0")
                        .to_string();
                }
                Some("$bytes") => {
                    return o
                        .get("$bytes")
                        .and_then(Value::as_array)
                        .map(|items| py_bytes_repr(items))
                        .unwrap_or_default();
                }
                Some("$tuple") => {
                    return o
                        .get("$tuple")
                        .and_then(Value::as_array)
                        .map(|items| py_tuple_repr(items))
                        .unwrap_or_default();
                }
                Some("$set") => {
                    return o
                        .get("$set")
                        .and_then(Value::as_array)
                        .map(|items| {
                            if items.is_empty() {
                                "set()".to_string()
                            } else {
                                let inner: Vec<String> = items.iter().map(py_repr).collect();
                                format!("{{{}}}", inner.join(", "))
                            }
                        })
                        .unwrap_or_default();
                }
                Some("$path") => {
                    return o
                        .get("$path")
                        .and_then(Value::as_str)
                        .unwrap_or_default()
                        .to_string();
                }
                // The caller-supplied moment prints the way the interpreter
                // spells a datetime.
                Some("$moment") => {
                    return o
                        .get("$moment")
                        .and_then(Value::as_array)
                        .and_then(|items| {
                            let fields: Vec<String> = items.iter().map(|f| f.to_string()).collect();
                            if fields.len() == 6 {
                                Some(format!(
                                    "{}-{}-{} {}:{}:{}+00:00",
                                    zero_pad(&fields[0], 4),
                                    zero_pad(&fields[1], 2),
                                    zero_pad(&fields[2], 2),
                                    zero_pad(&fields[3], 2),
                                    zero_pad(&fields[4], 2),
                                    zero_pad(&fields[5], 2)
                                ))
                            } else {
                                None
                            }
                        })
                        .unwrap_or_default();
                }
                _ => {}
            }
            // A dict, the recorder's $dict marker for non-str keys, a
            // recorded `{"$datetime": iso}` the decoder left alone, or an
            // instance: the dict spelling of what the bridge holds.
            py_dict_repr(v)
        }
    }
}

fn py_dict_repr(v: &Value) -> String {
    let pairs: Vec<(String, String)> = match v {
        Value::Object(o) => match o.get("$dict").and_then(Value::as_array) {
            Some(items) => items
                .iter()
                .filter_map(|pair| {
                    let pair = pair.as_array()?;
                    Some((py_repr(pair.first()?), py_repr(pair.get(1)?)))
                })
                .collect(),
            None => o
                .iter()
                .map(|(k, val)| (py_repr(&json!(k)), py_repr(val)))
                .collect(),
        },
        _ => Vec::new(),
    };
    let inner: Vec<String> = pairs
        .into_iter()
        .map(|(k, val)| format!("{k}: {val}"))
        .collect();
    format!("{{{}}}", inner.join(", "))
}

fn py_list_repr(items: &[Value]) -> String {
    let inner: Vec<String> = items.iter().map(py_repr).collect();
    format!("[{}]", inner.join(", "))
}

fn py_tuple_repr(items: &[Value]) -> String {
    let inner: Vec<String> = items.iter().map(py_repr).collect();
    if inner.len() == 1 {
        format!("({},)", inner[0])
    } else {
        format!("({})", inner.join(", "))
    }
}

/// Python `repr()` for the value shapes this surface sees.
fn py_repr(v: &Value) -> String {
    match v {
        // A lone-surrogate marker is a str, and its repr is the
        // interpreter's ASCII escape for the character Rust cannot hold.
        other if js::is_str_value(other) => py_str_repr(&js::str_points(other).unwrap_or_default()),
        other => py_str(other),
    }
}

/// Python `==` on plain JSON values: numbers compare across int and float,
/// lists and dicts structurally, and every other pair is unequal.
fn py_eq(a: &Value, b: &Value) -> bool {
    // Two strs compare code point by code point, so a lone surrogate on
    // either side answers exactly as the interpreter's `==` does.
    if js::is_str_value(a) && js::is_str_value(b) {
        return str_cmp(a, b) == Some(std::cmp::Ordering::Equal);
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

fn is_bytes(v: &Value) -> bool {
    decoded_marker(v) == Some("$bytes")
}

fn is_tuple(v: &Value) -> bool {
    decoded_marker(v) == Some("$tuple")
}

fn marker_items(v: &Value, key: &str) -> Vec<Value> {
    match v {
        Value::Object(o) => o
            .get(key)
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default(),
        _ => Vec::new(),
    }
}

/// Python's lexicographic `<` for two sequences, with the interpreter's
/// short-circuit order and the length tie-break.
fn sequence_lt(x: &[Value], y: &[Value]) -> Result<bool, String> {
    for (xa, ya) in x.iter().zip(y.iter()) {
        if !py_eq(xa, ya) {
            return py_lt(xa, ya);
        }
    }
    Ok(x.len() < y.len())
}

fn sequence_gt(x: &[Value], y: &[Value]) -> Result<bool, String> {
    for (xa, ya) in x.iter().zip(y.iter()) {
        if !py_eq(xa, ya) {
            return py_gt(xa, ya);
        }
    }
    Ok(x.len() > y.len())
}

fn sequence_le(x: &[Value], y: &[Value]) -> Result<bool, String> {
    for (xa, ya) in x.iter().zip(y.iter()) {
        if !py_eq(xa, ya) {
            return py_lt(xa, ya);
        }
    }
    Ok(x.len() <= y.len())
}

/// Python `<` on plain JSON values, with the interpreter's rules.
/// Two strs compared by code point, so a lone surrogate orders as Python
/// orders it; `None` for any other pair.
fn str_cmp(a: &Value, b: &Value) -> Option<std::cmp::Ordering> {
    (js::is_str_value(a) && js::is_str_value(b)).then(|| js::str_points(a).cmp(&js::str_points(b)))
}

fn py_lt(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x < y);
    }
    if let Some(order) = str_cmp(a, b) {
        return Ok(order.is_lt());
    }
    // A too-large int keeps its exact decimal comparison against the other
    // int; a mixed pair is the interpreter's refusal.
    if let (Some(x), Some(y)) = (decimal_of(a), decimal_of(b)) {
        return Ok(!decimal_le(&y, &x));
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x < y),
        (Value::Array(x), Value::Array(y)) => sequence_lt(x, y),
        (Value::Object(_), Value::Object(_)) if is_bytes(a) && is_bytes(b) => {
            sequence_lt(&marker_items(a, "$bytes"), &marker_items(b, "$bytes"))
        }
        (Value::Object(_), Value::Object(_)) if is_tuple(a) && is_tuple(b) => {
            sequence_lt(&marker_items(a, "$tuple"), &marker_items(b, "$tuple"))
        }
        _ => Err(py_cmp_error("<", a, b)),
    }
}

/// Python `>` on plain JSON values, with the interpreter's rules.
fn py_gt(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x > y);
    }
    if let Some(order) = str_cmp(a, b) {
        return Ok(order.is_gt());
    }
    if let (Some(x), Some(y)) = (decimal_of(a), decimal_of(b)) {
        return Ok(!decimal_le(&x, &y));
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x > y),
        (Value::Array(x), Value::Array(y)) => sequence_gt(x, y),
        (Value::Object(_), Value::Object(_)) if is_bytes(a) && is_bytes(b) => {
            sequence_gt(&marker_items(a, "$bytes"), &marker_items(b, "$bytes"))
        }
        (Value::Object(_), Value::Object(_)) if is_tuple(a) && is_tuple(b) => {
            sequence_gt(&marker_items(a, "$tuple"), &marker_items(b, "$tuple"))
        }
        _ => Err(py_cmp_error(">", a, b)),
    }
}

/// Python `<=` on plain JSON values, with the interpreter's rules.
fn py_le(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x <= y);
    }
    if let Some(order) = str_cmp(a, b) {
        return Ok(order.is_le());
    }
    if let (Some(x), Some(y)) = (decimal_of(a), decimal_of(b)) {
        return Ok(decimal_le(&x, &y));
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x <= y),
        (Value::Array(x), Value::Array(y)) => sequence_le(x, y),
        (Value::Object(_), Value::Object(_)) if is_bytes(a) && is_bytes(b) => {
            sequence_le(&marker_items(a, "$bytes"), &marker_items(b, "$bytes"))
        }
        (Value::Object(_), Value::Object(_)) if is_tuple(a) && is_tuple(b) => {
            sequence_le(&marker_items(a, "$tuple"), &marker_items(b, "$tuple"))
        }
        _ => Err(py_cmp_error("<=", a, b)),
    }
}

/// Python `a + b`: numbers add (int + int stays an int, exactly for a
/// too-large int), strings, lists, tuples and bytes concatenate, and every
/// other pair raises the interpreter's error named for the left operand.
fn py_add(a: &Value, b: &Value) -> Result<Value, String> {
    // Exact int addition, including a Python int too large for JSON.
    if let (Some(x), Some(y)) = (decimal_of(a), decimal_of(b)) {
        return Ok(decimal_to_value(add_decimal(&x, &y)));
    }
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(crate::pyconv::float(x + y));
    }
    // Two strs concatenate by code point, so a lone surrogate survives
    // instead of being replaced.
    if js::is_str_value(a) && js::is_str_value(b) {
        return Ok(js::join_text(&[a.clone(), b.clone()], ""));
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(json!(format!("{}{}", x, y))),
        (Value::Array(x), Value::Array(y)) => {
            let mut joined = x.clone();
            joined.extend(y.iter().cloned());
            Ok(json!(joined))
        }
        (Value::Object(_), Value::Object(_)) if is_bytes(a) && is_bytes(b) => {
            let mut joined = marker_items(a, "$bytes");
            joined.extend(marker_items(b, "$bytes"));
            Ok(json!({"$bytes": joined}))
        }
        (Value::Object(_), Value::Object(_)) if is_tuple(a) && is_tuple(b) => {
            let mut joined = marker_items(a, "$tuple");
            joined.extend(marker_items(b, "$tuple"));
            Ok(json!({"$tuple": joined}))
        }
        // A str, a list, a tuple or bytes on the left spells its
        // concatenation refusal, named for the left value; everything else
        // raises the operand error.
        (Value::Object(_), _) if js::is_str_value(a) => Err(format!(
            "TypeError: can only concatenate str (not \"{}\") to str",
            type_name(b)
        )),
        (Value::String(_), _) | (Value::Array(_), _) => Err(format!(
            "TypeError: can only concatenate {} (not \"{}\") to {}",
            type_name(a),
            type_name(b),
            type_name(a)
        )),
        (Value::Object(_), _) if is_bytes(a) => {
            Err(format!("TypeError: can't concat {} to bytes", type_name(b)))
        }
        (Value::Object(_), _) if is_tuple(a) => Err(format!(
            "TypeError: can only concatenate tuple (not \"{}\") to tuple",
            type_name(b)
        )),
        _ => Err(format!(
            "TypeError: unsupported operand type(s) for +: '{}' and '{}'",
            type_name(a),
            type_name(b)
        )),
    }
}

/// Python `str_value + other` where the left side is already the str the
/// frozen concatenation built: a str joins, and every other right operand
/// raises the interpreter's concatenation refusal.
/// Python iteration over a plain JSON value: a dict yields its keys, a
/// string its characters, a list or tuple its items, bytes its ints, and
/// anything else raises the interpreter's iteration error.
fn py_iter(items: &Value) -> Result<Vec<Value>, String> {
    match items {
        Value::Array(rows) => Ok(rows.clone()),
        Value::String(s) => Ok(s.chars().map(|c| json!(c.to_string())).collect()),
        // A lone-surrogate str iterates its code points.
        value if js::is_str_value(value) => Ok(js::str_points(value)
            .unwrap_or_default()
            .iter()
            .map(|p| js::points_value(&[*p]))
            .collect()),
        Value::Object(o) if dict_like(items) => {
            if let Some(pairs) = o.get("$dict").and_then(Value::as_array) {
                return Ok(pairs
                    .iter()
                    .filter_map(|pair| pair.as_array().and_then(|p| p.first().cloned()))
                    .collect());
            }
            Ok(o.keys().map(|k| json!(k.clone())).collect())
        }
        Value::Object(_) => match decoded_marker(items) {
            Some(marker @ ("$tuple" | "$bytes" | "$set")) => Ok(marker_items(items, marker)),
            _ => Err(format!(
                "TypeError: '{}' object is not iterable",
                type_name(items)
            )),
        },
        other => Err(format!(
            "TypeError: '{}' object is not iterable",
            type_name(other)
        )),
    }
}

/// Python `len(x)`: characters for a str, elements for a list or tuple,
/// keys for a dict, bytes for bytes, and the interpreter's refusal for
/// anything else.
fn py_len(v: &Value) -> Result<usize, String> {
    match v {
        Value::String(s) => Ok(s.chars().count()),
        Value::Array(a) => Ok(a.len()),
        // A lone-surrogate str has the code-point count of the string it
        // stands for, not the one key of the marker.
        value if js::is_str_value(value) => Ok(js::str_points(value).map_or(0, |p| p.len())),
        Value::Object(o) if dict_like(v) => {
            if let Some(pairs) = o.get("$dict").and_then(Value::as_array) {
                return Ok(pairs.len());
            }
            Ok(o.len())
        }
        Value::Object(_) => match decoded_marker(v) {
            Some(marker @ ("$tuple" | "$bytes" | "$set")) => Ok(marker_items(v, marker).len()),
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

/// Python `value[:10]` for the frozen session prefix: the first ten
/// characters, bytes or items; a dict refuses the slice key; anything
/// without a length refuses the subscript.
fn py_head(v: &Value, count: usize) -> Result<Value, String> {
    match v {
        Value::String(s) => Ok(json!(s.chars().take(count).collect::<String>())),
        // A lone-surrogate str slices on its code points.
        value if js::is_str_value(value) => {
            let points = js::str_points(value).unwrap_or_default();
            Ok(js::points_value(&points[..count.min(points.len())]))
        }
        Value::Array(items) => Ok(json!(items.iter().take(count).cloned().collect::<Vec<_>>())),
        Value::Object(_) if dict_like(v) => {
            // A dict is subscripted with the slice object itself, which is
            // not one of its keys.
            Err("KeyError: slice(None, 10, None)".to_string())
        }
        Value::Object(_) => match decoded_marker(v) {
            Some(marker @ ("$tuple" | "$bytes")) => Ok(json!({marker: marker_items(v, marker)
                .into_iter()
                .take(count)
                .collect::<Vec<_>>()})),
            _ => Err(format!(
                "TypeError: '{}' object is not subscriptable",
                type_name(v)
            )),
        },
        other => Err(format!(
            "TypeError: '{}' object is not subscriptable",
            type_name(other)
        )),
    }
}

/// The fields the frozen `strftime("%Y%m%dT%H%M%SZ")` reads, when the value
/// is the bridge's marker for a caller-supplied datetime.
fn moment_fields(v: &Value) -> Option<[i64; 6]> {
    let items = v.get("$moment")?.as_array()?;
    if items.len() != 6 {
        return None;
    }
    let mut fields = [0i64; 6];
    for (slot, item) in fields.iter_mut().zip(items.iter()) {
        *slot = item.as_i64()?;
    }
    Some(fields)
}

/// The frozen `moment.strftime(RECORDING_TIMESTAMP_FORMAT)`: the stamp a
/// caller-supplied moment renders, or the interpreter's attribute refusal
/// for anything that has no `strftime`.
fn py_strftime_stamp(moment: &Value) -> Result<String, String> {
    if let Some([year, month, day, hour, minute, second]) = moment_fields(moment) {
        return Ok(format!(
            "{year:04}{month:02}{day:02}T{hour:02}{minute:02}{second:02}Z"
        ));
    }
    Err(format!(
        "AttributeError: '{}' object has no attribute 'strftime'",
        type_name(moment)
    ))
}

/// `fnmatch.fnmatchcase(name, pattern)`: case-sensitive glob matching with
/// the frozen patterns' `*` (any run of characters, including `/` and a
/// newline), `?` (any one character) and `[...]` classes, anchored whole.
/// The name and the pattern are read as code points, so a lone surrogate on
/// the name side is one character to the match, exactly as the interpreter
/// sees it.
fn fnmatchcase(name: &[u32], pattern: &str) -> bool {
    let pattern: Vec<u32> = pattern.chars().map(u32::from).collect();
    let mut name_at = 0usize;
    let mut pattern_at = 0usize;
    // The last `*` seen and where the name read was then, for backtracking.
    let mut star_at: Option<usize> = None;
    let mut star_name_at = 0usize;
    while name_at < name.len() {
        if pattern_at < pattern.len() && pattern[pattern_at] == u32::from('*') {
            star_at = Some(pattern_at);
            star_name_at = name_at;
            pattern_at += 1;
        } else if pattern_at < pattern.len() && glob_matches(name[name_at], &pattern, pattern_at) {
            name_at += 1;
            pattern_at = next_pattern_index(&pattern, pattern_at);
        } else if let Some(star) = star_at {
            pattern_at = star + 1;
            star_name_at += 1;
            name_at = star_name_at;
        } else {
            return false;
        }
    }
    while pattern_at < pattern.len() && pattern[pattern_at] == u32::from('*') {
        pattern_at += 1;
    }
    pattern_at == pattern.len()
}

/// The pattern length the one element at `at` consumes.
fn next_pattern_index(pattern: &[u32], at: usize) -> usize {
    if pattern[at] == u32::from('[') {
        // A class runs to its closing bracket; an unclosed one is literal.
        let mut j = if at + 1 < pattern.len() && pattern[at + 1] == u32::from('!') {
            at + 2
        } else {
            at + 1
        };
        if j < pattern.len() && pattern[j] == u32::from(']') {
            j += 1;
        }
        while j < pattern.len() && pattern[j] != u32::from(']') {
            j += 1;
        }
        if j < pattern.len() {
            return j + 1;
        }
    }
    at + 1
}

/// Whether the name code point matches the one pattern element at `at`.
fn glob_matches(c: u32, pattern: &[u32], at: usize) -> bool {
    if pattern[at] == u32::from('?') {
        return true;
    }
    if pattern[at] == u32::from('[') {
        let end = next_pattern_index(pattern, at);
        if end > at + 2 {
            let mut i = at + 1;
            let negated = pattern[i] == u32::from('!');
            if negated {
                i += 1;
            }
            let mut first = true;
            let mut matched = false;
            while i < end - 1 {
                if pattern[i] == u32::from(']') && first {
                    // A leading ] is a literal member.
                    if c == u32::from(']') {
                        matched = true;
                    }
                } else if i + 2 < end - 1 && pattern[i + 1] == u32::from('-') {
                    let low = pattern[i];
                    let high = pattern[i + 2];
                    if low <= c && c <= high {
                        matched = true;
                    }
                    i += 2;
                } else if c == pattern[i] {
                    matched = true;
                }
                i += 1;
                first = false;
            }
            return matched != negated;
        }
    }
    c == pattern[at]
}

/// Python `entry.get(key)` on the entry mapping: the value or `None`, or
/// the interpreter's attribute refusal for a non-mapping entry.
fn entry_get(entry: &Value, key: &str) -> Result<Value, String> {
    match entry {
        Value::Object(o) if dict_like(entry) => {
            if let Some(pairs) = o.get("$dict").and_then(Value::as_array) {
                for pair in pairs {
                    if let Some([k, v]) = pair.as_array().map(Vec::as_slice)
                        && k.as_str() == Some(key)
                    {
                        return Ok(v.clone());
                    }
                }
                return Ok(Value::Null);
            }
            Ok(o.get(key).cloned().unwrap_or(Value::Null))
        }
        other => Err(format!(
            "AttributeError: '{}' object has no attribute 'get'",
            type_name(other)
        )),
    }
}

/// CPython's binary insertion sort over `(key, entry)` pairs, ascending and
/// stable: each pivot compares against the middle of the sorted prefix
/// first, exactly as the interpreter's list sort does, so a mixed-type key
/// pair is refused with the same spelling.
fn binary_sort(items: &mut Vec<(Value, Value)>) -> Result<(), String> {
    for index in 1..items.len() {
        let (pivot_key, pivot_entry) = items[index].clone();
        let (mut lo, mut bound) = (0usize, index);
        while lo < bound {
            let mid = lo + (bound - lo) / 2;
            if py_lt(&pivot_key, &items[mid].0)? {
                bound = mid;
            } else {
                lo = mid + 1;
            }
        }
        items.remove(index);
        items.insert(lo, (pivot_key, pivot_entry));
    }
    Ok(())
}

/// The frozen listing decision (`record_formats.py:460`), verbatim for both
/// media: match, sort in reverse, cap at 100, and only then drop the
/// zero-size entries — so an empty file still consumes one of the 100 slots.
fn recordings_listed(entries: &Value, glob_pattern: &str) -> Result<Value, String> {
    // The frozen `entries or []`: a falsy listing is the empty list, a
    // truthy non-iterable is refused.
    let items = if truthy(entries) {
        py_iter(entries)?
    } else {
        Vec::new()
    };
    let mut matched: Vec<Value> = Vec::new();
    for entry in &items {
        let raw_name = entry_get(entry, "name")?;
        let name = if truthy(&raw_name) {
            raw_name.clone()
        } else {
            json!("")
        };
        // The frozen `fnmatch.fnmatchcase(name, pattern)`: a name the
        // pattern cannot run on is refused by the interpreter's match.
        let text: Vec<u32> = match &name {
            value if js::is_str_value(value) => js::str_points(value).unwrap_or_default(),
            value if is_bytes(value) => {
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
        if fnmatchcase(&text, glob_pattern) {
            matched.push(entry.clone());
        }
    }
    // The frozen `sorted(..., key=name or "", reverse=True)`: the list is
    // reversed, stable-sorted ascending and reversed back, so equal names
    // keep their original order. A mixed pair of names is refused where the
    // sort's own first comparison refuses it.
    matched.reverse();
    let mut keyed: Vec<(Value, Value)> = matched
        .into_iter()
        .map(|entry| {
            let raw = entry_get(&entry, "name")?;
            let key = if truthy(&raw) { raw } else { json!("") };
            Ok((key, entry))
        })
        .collect::<Result<Vec<_>, String>>()?;
    binary_sort(&mut keyed)?;
    keyed.reverse();
    keyed.truncate(MAX_LISTED_RECORDINGS);
    let mut listed = Vec::with_capacity(keyed.len());
    for (_, entry) in &keyed {
        let bytes = entry_get(entry, "bytes")?;
        // The frozen `entry.get("bytes") and entry.get("bytes") > 0`: a
        // falsy size drops out before the comparison runs.
        if truthy(&bytes) && py_gt(&bytes, &json!(0))? {
            let name = entry_get(entry, "name")?;
            listed.push(obj(vec![("name", name), ("bytes", bytes)]));
        }
    }
    Ok(json!(listed))
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `fm_encode_argv` (`record_formats.py:270`).
pub fn fm_encode_argv(binary: Value) -> Result<Value, String> {
    // The frozen `[binary] + list(FM_FFMPEG_ARGS)`: any binary value joins
    // the front of a fresh copy of the frozen list.
    let mut args = Vec::with_capacity(FM_FFMPEG_ARGS.len() + 1);
    args.push(binary);
    args.extend(FM_FFMPEG_ARGS.iter().map(|a| json!(a)));
    Ok(json!(args))
}

/// Port of `tv_pcm_tap_argv` (`record_formats.py:279`).
pub fn tv_pcm_tap_argv(pcm_fd: Value) -> Result<Value, String> {
    // The tap exists only when a pipe descriptor is supplied; otherwise the
    // recording keeps exactly the frozen output streams.
    if pcm_fd.is_null() {
        return Ok(json!([]));
    }
    let mut args: Vec<Value> = TV_PCM_TAP_ARGS.iter().map(|a| json!(a)).collect();
    // The frozen `"pipe:%s" % (pcm_fd,)`: the descriptor's own str(), which
    // echoes a str (a lone surrogate included) as itself.
    args.push(js::join_text(&[json!("pipe:"), rendered_str(&pcm_fd)], ""));
    Ok(json!(args))
}

/// Port of `tv_encode_argv` (`record_formats.py:290`).
///
/// `pcm_fd` defaults to `None` in the source.
pub fn tv_encode_argv(binary: Value, url: Value, pcm_fd: Value) -> Result<Value, String> {
    // The frozen head, the URL input, the frozen tail, then the optional
    // PCM tap appended last, exactly as the frozen `args +=` does.
    let mut args = Vec::with_capacity(
        1 + TV_FFMPEG_HEAD_ARGS.len() + 2 + TV_FFMPEG_TAIL_ARGS.len() + TV_PCM_TAP_ARGS.len() + 1,
    );
    args.push(binary);
    args.extend(TV_FFMPEG_HEAD_ARGS.iter().map(|a| json!(a)));
    args.push(json!("-i"));
    args.push(url);
    args.extend(TV_FFMPEG_TAIL_ARGS.iter().map(|a| json!(a)));
    args.extend(py_iter(&tv_pcm_tap_argv(pcm_fd)?)?);
    Ok(json!(args))
}

/// Port of `fm_recording_name` (`record_formats.py:309`).
pub fn fm_recording_name(
    record: Value,
    frequency_hz: Value,
    session: Value,
    moment: Value,
) -> Result<Value, String> {
    // The frozen conditional expression binds to the WHOLE concatenation, so
    // no recording means no name at all and the moment is never touched.
    if !truthy(&record) {
        return Ok(Value::Null);
    }
    // The frozen line reads strftime + "-FM-" + str(hz) + "-" + session[:10]
    // + ".mp3", evaluated left to right: every str() of a non-str goes through
    // the interpreter's own spelling, and a str joining the concatenation
    // echoes its own code points (a lone surrogate included).
    let stamp = py_strftime_stamp(&moment)?;
    let prefix = py_head(&session, SESSION_PREFIX_LENGTH)?;
    Ok(js::join_text(
        &[
            json!(format!("{stamp}{FM_NAME_MARKER}")),
            rendered_str(&frequency_hz),
            json!("-"),
            prefix,
            json!(FM_EXTENSION),
        ],
        "",
    ))
}

/// Port of `tv_recording_name` (`record_formats.py:325`).
pub fn tv_recording_name(
    record: Value,
    channel_id: Value,
    session: Value,
    moment: Value,
) -> Result<Value, String> {
    // The same frozen shape and the same conditional precedence, with the
    // channel identifier used as-is and the TV extension.
    if !truthy(&record) {
        return Ok(Value::Null);
    }
    let stamp = py_strftime_stamp(&moment)?;
    let prefix = py_head(&session, SESSION_PREFIX_LENGTH)?;
    // The frozen concatenation echoes the channel identifier as-is, so a
    // non-str spells the interpreter's own refusal and a str joins on its
    // own code points.
    Ok(js::join_text(
        &[
            py_add(&json!(format!("{stamp}{TV_NAME_MARKER}")), &channel_id)?,
            json!("-"),
            prefix,
            json!(TV_EXTENSION),
        ],
        "",
    ))
}

/// Port of `session_prefix` (`record_formats.py:339`).
pub fn session_prefix(session: Value) -> Result<Value, String> {
    // The frozen session prefix, verbatim (the first ten characters).
    py_head(&session, SESSION_PREFIX_LENGTH)
}

/// Port of `fm_record_flags_allowed` (`record_formats.py:348`).
pub fn fm_record_flags_allowed(record: Value, subtitles: Value) -> Result<Value, String> {
    // `type(x) is not bool` rejects truthy stand-ins before any recording
    // decision is taken; `None` means the flags are accepted.
    if !matches!(record, Value::Bool(_)) || !matches!(subtitles, Value::Bool(_)) {
        return Ok(json!(FM_FLAGS_REFUSAL));
    }
    Ok(Value::Null)
}

/// Port of `tv_record_flags_allowed` (`record_formats.py:361`).
pub fn tv_record_flags_allowed(
    record: Value,
    subtitles: Value,
    upstream_authorized: Value,
) -> Result<Value, String> {
    // The frozen check covers three flags in one expression, including the
    // upstream-authorization flag, and is reproduced as a single guard.
    if !matches!(record, Value::Bool(_))
        || !matches!(subtitles, Value::Bool(_))
        || !matches!(upstream_authorized, Value::Bool(_))
    {
        return Ok(json!(TV_FLAGS_REFUSAL));
    }
    Ok(Value::Null)
}

/// Port of `tv_tuner_lease_refusal` (`record_formats.py:373`).
pub fn tv_tuner_lease_refusal(upstream_authorized: Value) -> Result<Value, String> {
    // A TV recording never starts before the operator confirmed the
    // dedicated upstream tuner lease; the frozen sentence is the refusal.
    if !truthy(&upstream_authorized) {
        return Ok(json!(TV_TUNER_LEASE_REFUSAL));
    }
    Ok(Value::Null)
}

/// Port of `fm_encoder_refusal` (`record_formats.py:384`).
pub fn fm_encoder_refusal(rtl_fm_present: Value, ffmpeg_present: Value) -> Result<Value, String> {
    // The frozen tool gates, in the frozen order.
    if !truthy(&rtl_fm_present) {
        return Ok(json!(RTLSDR_MISSING_REFUSAL));
    }
    if !truthy(&ffmpeg_present) {
        return Ok(json!(FM_FFMPEG_MISSING_REFUSAL));
    }
    Ok(Value::Null)
}

/// Port of `tv_encoder_refusal` (`record_formats.py:400`).
pub fn tv_encoder_refusal(ffmpeg_present: Value) -> Result<Value, String> {
    // The frozen sentence is the bare `ffmpeg missing`.
    if !truthy(&ffmpeg_present) {
        return Ok(json!(TV_FFMPEG_MISSING_REFUSAL));
    }
    Ok(Value::Null)
}

/// Port of `recording_size_ok` (`record_formats.py:417`).
pub fn recording_size_ok(recorded_bytes: Value, chunk_length: Value) -> Result<Value, String> {
    // The frozen write gate: `recorded_bytes + len(chunk) <=
    // MAX_RECORD_BYTES`, inclusive, so a chunk that lands exactly on the
    // cap is still written.
    let sum = py_add(&recorded_bytes, &chunk_length)?;
    Ok(json!(py_le(&sum, &json!(MAX_RECORD_BYTES))?))
}

/// The frozen `_record_write` decision shared by both media: under the cap
/// the chunk is written and the byte count grows; at or over the cap the
/// file closes, the flag clears and the frozen sentence is recorded.
fn record_write(
    recorded_bytes: Value,
    chunk_length: Value,
    limit_note: &str,
) -> Result<Value, String> {
    if recording_size_ok(recorded_bytes.clone(), chunk_length.clone())?.as_bool() == Some(true) {
        let sum = py_add(&recorded_bytes, &chunk_length)?;
        return Ok(obj(vec![
            ("write", json!(true)),
            ("close", json!(false)),
            ("recorded_bytes", sum),
            ("recording", json!(true)),
            ("error", Value::Null),
        ]));
    }
    Ok(obj(vec![
        ("write", json!(false)),
        ("close", json!(true)),
        ("recorded_bytes", recorded_bytes),
        ("recording", json!(false)),
        ("error", json!(limit_note)),
    ]))
}

/// Port of `fm_record_write` (`record_formats.py:444`).
pub fn fm_record_write(recorded_bytes: Value, chunk_length: Value) -> Result<Value, String> {
    record_write(recorded_bytes, chunk_length, FM_SIZE_LIMIT_NOTE)
}

/// Port of `tv_record_write` (`record_formats.py:450`).
pub fn tv_record_write(recorded_bytes: Value, chunk_length: Value) -> Result<Value, String> {
    // The frozen TV sentence is the only textual difference between the two
    // frozen halves.
    record_write(recorded_bytes, chunk_length, TV_SIZE_LIMIT_NOTE)
}

/// Port of `fm_recordings_listed` (`record_formats.py:481`).
pub fn fm_recordings_listed(entries: Value) -> Result<Value, String> {
    recordings_listed(&entries, FM_NAME_GLOB)
}

/// Port of `tv_recordings_listed` (`record_formats.py:486`).
///
/// `archive_exists` defaults to `True` in the source.
pub fn tv_recordings_listed(entries: Value, archive_exists: Value) -> Result<Value, String> {
    // The frozen method first returns an empty list when the archive
    // directory does not exist.
    if !truthy(&archive_exists) {
        return Ok(json!([]));
    }
    recordings_listed(&entries, TV_NAME_GLOB)
}

/// Port of `fm_recording_allowed` (`record_formats.py:498`).
pub fn fm_recording_allowed(name: Value) -> Result<Value, String> {
    // The frozen order: the type and the traversal check first, then the
    // extension, then the name marker, then the 120-character length.
    let text = match &name {
        Value::String(s) => s,
        _ => return Ok(json!(false)),
    };
    if text.contains('/') || text.contains('\\') || text.contains("..") {
        return Ok(json!(false));
    }
    if !text.ends_with(FM_EXTENSION) || !text.contains(FM_NAME_MARKER) {
        return Ok(json!(false));
    }
    Ok(json!(py_len(&name)? <= MAX_RECORDING_NAME_LENGTH))
}

/// Port of `tv_recording_allowed` (`record_formats.py:514`).
pub fn tv_recording_allowed(name: Value) -> Result<Value, String> {
    // The traversal and type guard is identical, but the frozen second
    // check orders its terms differently — length first, then the
    // extension, then the name marker.
    let text = match &name {
        Value::String(s) => s,
        _ => return Ok(json!(false)),
    };
    if text.contains('/') || text.contains('\\') || text.contains("..") {
        return Ok(json!(false));
    }
    if py_len(&name)? > MAX_RECORDING_NAME_LENGTH
        || !text.ends_with(TV_EXTENSION)
        || !text.contains(TV_NAME_MARKER)
    {
        return Ok(json!(false));
    }
    Ok(json!(true))
}

/// Port of `medium_format` (`record_formats.py:534`).
pub fn medium_format(kind: Value) -> Result<Value, String> {
    // `audio/mpeg` for the radio recording and `video/mp4` for the TV
    // recording; an unknown medium is never guessed into a format.
    if py_eq(&kind, &json!(MEDIUM_FM)) {
        return Ok(json!(FM_MIME_FORMAT));
    }
    if py_eq(&kind, &json!(MEDIUM_TV)) {
        return Ok(json!(TV_MIME_FORMAT));
    }
    Ok(Value::Null)
}

/// Port of `medium_backend` (`record_formats.py:547`).
pub fn medium_backend(kind: Value) -> Result<Value, String> {
    // The frozen TV state carries no backend label, so an unknown medium is
    // never given one here.
    if py_eq(&kind, &json!(MEDIUM_FM)) {
        return Ok(json!(FM_BACKEND_LABEL));
    }
    Ok(Value::Null)
}

/// Port of `recording_name_guard` (`record_formats.py:558`).
pub fn recording_name_guard(kind: Value, name: Value) -> Result<Value, String> {
    // The frozen medium-appropriate name guard, verbatim in both orders.
    if py_eq(&kind, &json!(MEDIUM_FM)) {
        return fm_recording_allowed(name);
    }
    if py_eq(&kind, &json!(MEDIUM_TV)) {
        return tv_recording_allowed(name);
    }
    Ok(json!(false))
}

/// Port of `recording_write` (`record_formats.py:567`).
pub fn recording_write(
    kind: Value,
    recorded_bytes: Value,
    chunk_length: Value,
) -> Result<Value, String> {
    // The frozen medium-appropriate recording write decision.
    if py_eq(&kind, &json!(MEDIUM_FM)) {
        return fm_record_write(recorded_bytes, chunk_length);
    }
    if py_eq(&kind, &json!(MEDIUM_TV)) {
        return tv_record_write(recorded_bytes, chunk_length);
    }
    Ok(Value::Null)
}

/// Port of `recording_name` (`record_formats.py:576`).
pub fn recording_name(
    kind: Value,
    record: Value,
    subject: Value,
    session: Value,
    moment: Value,
) -> Result<Value, String> {
    // The frozen medium-appropriate recording-name decision.
    if py_eq(&kind, &json!(MEDIUM_FM)) {
        return fm_recording_name(record, subject, session, moment);
    }
    if py_eq(&kind, &json!(MEDIUM_TV)) {
        return tv_recording_name(record, subject, session, moment);
    }
    Ok(Value::Null)
}

/// Port of `utc_moment` (`record_formats.py:585`).
pub fn utc_moment(
    year: Value,
    month: Value,
    day: Value,
    hour: Value,
    minute: Value,
    second: Value,
) -> Result<Value, String> {
    // A caller-supplied UTC moment for the naming decisions: the port never
    // reads a clock, so the caller supplies the fields. The constructor
    // validates its arguments in order, exactly as the interpreter's
    // `datetime` does — each argument through `__index__` first.
    let year = index_arg(&year)?;
    let month = index_arg(&month)?;
    let day = index_arg(&day)?;
    let hour = index_arg(&hour)?;
    let minute = index_arg(&minute)?;
    let second = index_arg(&second)?;
    if !decimal_le(&year, "9999") || !decimal_le("1", &year) {
        return Err(format!("ValueError: year {year} is out of range"));
    }
    if !decimal_le(&month, "12") || !decimal_le("1", &month) {
        return Err("ValueError: month must be in 1..12".to_string());
    }
    let month_days = days_in_month(&year, &month)?;
    if !decimal_le(&day, &month_days) || !decimal_le("1", &day) {
        return Err("ValueError: day is out of range for month".to_string());
    }
    if !decimal_le(&hour, "23") || !decimal_le("0", &hour) {
        return Err("ValueError: hour must be in 0..23".to_string());
    }
    if !decimal_le(&minute, "59") || !decimal_le("0", &minute) {
        return Err("ValueError: minute must be in 0..59".to_string());
    }
    if !decimal_le(&second, "59") || !decimal_le("0", &second) {
        return Err("ValueError: second must be in 0..59".to_string());
    }
    // The frozen `tzinfo=datetime.timezone.utc` moment, spelled the way the
    // interpreter's isoformat spells it (the bridge reads it back as the
    // datetime it stands for).
    let iso = format!(
        "{}-{}-{}T{}:{}:{}+00:00",
        zero_pad(&year, 4),
        zero_pad(&month, 2),
        zero_pad(&day, 2),
        zero_pad(&hour, 2),
        zero_pad(&minute, 2),
        zero_pad(&second, 2)
    );
    Ok(json!({"$datetime": iso}))
}

/// One `datetime` constructor argument: an int through `__index__`, where a
/// bool is the int it is and anything else is the interpreter's refusal.
fn index_arg(v: &Value) -> Result<String, String> {
    match decimal_of(v) {
        Some(digits) => Ok(digits),
        None => Err(format!(
            "TypeError: '{}' object cannot be interpreted as an integer",
            type_name(v)
        )),
    }
}

/// The month length the interpreter's calendar uses, leap years included.
fn days_in_month(year: &str, month: &str) -> Result<String, String> {
    let year_number: u64 = year.trim_start_matches('0').parse().unwrap_or(0);
    let leap = year_number.is_multiple_of(4)
        && (!year_number.is_multiple_of(100) || year_number.is_multiple_of(400));
    let month_number: u64 = month.trim_start_matches('0').parse().unwrap_or(0);
    if month_number == 2 && leap {
        return Ok("29".to_string());
    }
    let lengths = [
        "31", "28", "31", "30", "31", "30", "31", "31", "30", "31", "30", "31",
    ];
    Ok(lengths
        .get(month_number.saturating_sub(1) as usize)
        .copied()
        .unwrap_or("31")
        .to_string())
}

/// The decimal string left-padded to at least `width` digits, as the
/// interpreter's zero-padded formats spell it.
fn zero_pad(digits: &str, width: usize) -> String {
    let negative = digits.starts_with('-');
    let body = digits.trim_start_matches('-').trim_start_matches('0');
    let body = if body.is_empty() { "0" } else { body };
    if negative {
        return format!("-{:0>width$}", body, width = width);
    }
    format!("{:0>width$}", body, width = width)
}
