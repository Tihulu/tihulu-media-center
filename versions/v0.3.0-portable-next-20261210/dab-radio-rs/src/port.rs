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
/// hexadecimal sub-channel letter. Anything else degrades to UNKNOWN. The frozen
/// line matches it with `fullmatch`, so the port anchors it the same way.
const CHANNEL_RE: &str = r"^(?:[5-9]|1[0-3])[A-F]$";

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
                // A decoded `None` is falsy, whatever its marker object is.
                None if marker_key(v) == Some("$undefined") => false,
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
/// The integer a Python int-compatible value carries: a JSON int, a bool
/// (which is an int) and a Python int too large for JSON, which crosses as
/// the recorder's `$int` marker.
/// Python `type(x) is int` for the comparisons and the slice indices.
/// The recorder's single-key marker a mapping stands for, if any: the JSON
/// encoding of a bytes, a tuple, a set, a mapping with a non-string key, a
/// string with lone surrogates, an int beyond JSON's reach or a special float.
/// The port's parameters cross as Python objects, so `pyconv` rebuilds these
/// markers from the values the interpreter hands over.
fn marker_key(v: &Value) -> Option<&str> {
    match v {
        Value::Object(o) if o.len() == 1 => o.keys().next().map(String::as_str),
        _ => None,
    }
}

/// The Python type a decoded value stands for, when it is not the plain JSON
/// value it looks like. Every other one-key mapping is an ordinary dict, and a
/// mapping with several keys is one too.
fn container(v: &Value) -> Option<&'static str> {
    Some(match marker_key(v)? {
        "$bytes" => "bytes",
        "$tuple" => "tuple",
        "$set" => "set",
        "$dict" => "dict",
        "$utf16" | "$codepoints" => "str",
        "$undefined" => "NoneType",
        "$int" => "int",
        "$float" | "$num" => "float",
        "$path" => "PosixPath",
        _ => return None,
    })
}

/// True for a decoded value that stands for a scalar rather than a container: a
/// big int, a special float, the decoded `None` or a path. Those have no
/// subscript, no `len` and no iteration, whatever their mapping looks like.
fn is_scalar(v: &Value) -> bool {
    crate::pyconv::special_float(v).is_some()
        || matches!(container(v), Some("int" | "NoneType" | "PosixPath"))
}

/// True for a decoded value that is a Python mapping: a plain JSON object, or a
/// `$dict` marker standing for a mapping whose keys are not all strings.
fn is_mapping(v: &Value) -> bool {
    matches!(v, Value::Object(_))
        && !matches!(
            container(v),
            Some("bytes" | "tuple" | "set" | "str" | "NoneType" | "int" | "PosixPath")
        )
}

/// The byte values a `$bytes` marker stands for.
fn bytes_of(v: &Value) -> Vec<u8> {
    marker_numbers(v).iter().map(|b| *b as u8).collect()
}

/// The array a marker's payload holds.
fn marker_items(v: &Value, marker: &str) -> Vec<Value> {
    v.get(marker)
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default()
}

/// The numbers a marker's payload holds, for the list-of-numbers markers.
fn marker_numbers(v: &Value) -> Vec<u64> {
    match marker_key(v) {
        Some(marker) => marker_items(v, marker)
            .iter()
            .filter_map(serde_json::Value::as_u64)
            .collect(),
        None => Vec::new(),
    }
}

/// The `[key, value]` pairs a `$dict` marker stands for.
fn dict_pairs(v: &Value) -> Vec<(Value, Value)> {
    marker_items(v, "$dict")
        .iter()
        .filter_map(|pair| match pair.as_array().map(Vec::as_slice) {
            Some([k, value]) => Some((k.clone(), value.clone())),
            _ => None,
        })
        .collect()
}

/// The text a `$utf16`/`$codepoints` marker stands for: the interpreter's own
/// lone-surrogate string, whose units Rust cannot hold, kept as far as it goes.
/// A high then a low surrogate unit are one character, exactly as the
/// interpreter's own UTF-16 decoding reads them.
fn surrogate_text(v: &Value) -> String {
    let units = marker_numbers(v);
    // A `$codepoints` list holds whole characters; a `$utf16` list holds UTF-16
    // code units, where a surrogate pair stands for one.
    let pair_units = marker_key(v) == Some("$utf16");
    let mut out = String::new();
    let mut index = 0;
    while index < units.len() {
        let unit = units[index] as u32;
        index += 1;
        if pair_units
            && (0xD800..0xDC00).contains(&unit)
            && index < units.len()
            && (0xDC00..0xE000).contains(&(units[index] as u32))
        {
            let low = units[index] as u32;
            index += 1;
            let point = 0x1_0000 + ((unit - 0xD800) << 10) + (low - 0xDC00);
            out.push(char::from_u32(point).unwrap_or('\u{FFFD}'));
            continue;
        }
        out.push(char::from_u32(unit).unwrap_or('\u{FFFD}'));
    }
    out
}

/// The text of a decoded string: a JSON string, or the string a lone-surrogate
/// marker stands for.
fn text_of(v: &Value) -> Option<String> {
    match v {
        Value::String(s) => Some(s.clone()),
        Value::Object(_) if matches!(marker_key(v), Some("$utf16") | Some("$codepoints")) => {
            Some(surrogate_text(v))
        }
        _ => None,
    }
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

/// Python `type(x).__name__` for a decoded value: the interpreter spells the
/// name of the container a marker stands for, never of the mapping itself
/// (a `$set` payload was named "dict" and a bytes payload "dict" too).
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
        Value::Object(_) => match container(v) {
            Some(name) => name.to_string(),
            None => "dict".to_string(),
        },
    }
}

/// Python `str()` for the value shapes this surface sees. A marker stringifies
/// as the Python value it stands for, so `service_source_id` spells a bytes sid
/// `b''` and a tuple sid `(1,)`, exactly as `str.format` does in the original.
fn py_str(v: &Value) -> String {
    match v {
        Value::Null => "None".to_string(),
        Value::Bool(b) => if *b { "True" } else { "False" }.to_string(),
        Value::Number(n) => n.to_string(),
        Value::String(s) => s.clone(),
        Value::Array(a) => {
            let inner: Vec<String> = a.iter().map(py_repr).collect();
            format!("[{}]", inner.join(", "))
        }
        Value::Object(o) => match crate::pyconv::special_float(v) {
            Some(f) => special_str(f),
            None => match marker_key(v) {
                Some("$bytes") => format_py_bytes(&bytes_of(v)),
                Some("$tuple") => format_py_tuple(&marker_items(v, "$tuple")),
                Some("$set") => {
                    let items = marker_items(v, "$set");
                    if items.is_empty() {
                        "set()".to_string()
                    } else {
                        let inner: Vec<String> = items.iter().map(py_repr).collect();
                        format!("{{{}}}", inner.join(", "))
                    }
                }
                Some("$dict") => format_py_dict(&dict_pairs(v)),
                Some("$utf16") | Some("$codepoints") => surrogate_text(v),
                Some("$undefined") => "None".to_string(),
                Some("$int") => o
                    .get("$int")
                    .and_then(Value::as_str)
                    .unwrap_or_default()
                    .to_string(),
                Some("$path") => o
                    .get("$path")
                    .and_then(Value::as_str)
                    .unwrap_or_default()
                    .to_string(),
                Some("$float") => {
                    // A float the recorder keeps as its own text stringifies as
                    // the interpreter spells a float.
                    let parsed = o
                        .get("$float")
                        .and_then(Value::as_str)
                        .and_then(|text| text.parse::<f64>().ok())
                        .unwrap_or(f64::NAN);
                    special_str(parsed)
                }
                _ => {
                    // A plain mapping: each key as its `repr`, in insertion
                    // order, exactly as the interpreter spells a dict.
                    let pairs: Vec<(Value, Value)> =
                        o.iter().map(|(k, val)| (json!(k), val.clone())).collect();
                    format_py_dict(&pairs)
                }
            },
        },
    }
}

/// Python `repr()` of a bytes object: the interpreter's own quote choice and
/// escapes, so a non-ASCII byte is `\xff` and never the lossy text of it.
fn format_py_bytes(bytes: &[u8]) -> String {
    let quote = if bytes.contains(&b'\'') && !bytes.contains(&b'"') {
        '"'
    } else {
        '\''
    };
    let mut out = format!("b{}", quote);
    for byte in bytes {
        match *byte {
            b if b == quote as u8 => out.push_str(&format!("\\{}", quote)),
            b'\\' => out.push_str("\\\\"),
            b'\n' => out.push_str("\\n"),
            b'\r' => out.push_str("\\r"),
            b'\t' => out.push_str("\\t"),
            b if b.is_ascii_graphic() || b == b' ' => out.push(b as char),
            b => out.push_str(&format!("\\x{:02x}", b)),
        }
    }
    out.push(quote);
    out
}

/// Python's `str` of a tuple: the empty one is `()`, a one-element tuple keeps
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

/// Python's `str` of a mapping: each key as its `repr`, in insertion order.
fn format_py_dict(pairs: &[(Value, Value)]) -> String {
    if pairs.is_empty() {
        return "{}".to_string();
    }
    let inner: Vec<String> = pairs
        .iter()
        .map(|(k, v)| format!("{}: {}", py_repr(k), py_repr(v)))
        .collect();
    format!("{{{}}}", inner.join(", "))
}

/// Python `repr()` for the value shapes this surface sees.
fn py_repr(v: &Value) -> String {
    match v {
        Value::String(s) => format_py_str(s),
        // A lone-surrogate str reprs by its own code points: the ASCII escape
        // the interpreter spells, `'\ud800'`-shaped.
        _ if is_str_value(v) => format_py_str_points(&string_points(v).unwrap_or_default()),
        other => py_str(other),
    }
}

/// Python's own `repr` of a `str`, spelled over code points so a lone
/// surrogate takes the `\udNNNN` escape the interpreter writes for it.
fn format_py_str_points(points: &[u32]) -> String {
    let has_single = points.iter().any(|p| *p == u32::from('\''));
    let has_double = points.iter().any(|p| *p == u32::from('"'));
    let quote = if has_single && !has_double { '"' } else { '\'' };
    let mut out = String::from(quote);
    for point in points {
        let c = char::from_u32(*point);
        match c {
            None => {
                // A lone surrogate: Python does not count it printable and
                // spells it with the four-digit lowercase escape.
                out.push_str(&format!("\\u{point:04x}"));
            }
            Some('\\') => out.push_str("\\\\"),
            Some('\n') => out.push_str("\\n"),
            Some('\r') => out.push_str("\\r"),
            Some('\t') => out.push_str("\\t"),
            Some(c) if c == quote => out.push_str(&format!("\\{quote}")),
            Some(c) if !py_printable(c) => {
                let point = u32::from(c);
                if point < 0x100 {
                    out.push_str(&format!("\\x{point:02x}"));
                } else if point < 0x1_0000 {
                    out.push_str(&format!("\\u{point:04x}"));
                } else {
                    out.push_str(&format!("\\U{point:08x}"));
                }
            }
            Some(c) => out.push(c),
        }
    }
    out.push(quote);
    out
}

/// Python's own `repr` of a `str`: the quote it picks, the escapes it writes and
/// the way it spells a character it does not consider printable.
fn format_py_str(s: &str) -> String {
    // Python picks a double quote only when the text holds a single quote and
    // no double quote, so the result never escapes a quote it could avoid.
    let quote = if s.contains('\'') && !s.contains('"') {
        '"'
    } else {
        '\''
    };
    let mut out = String::from(quote);
    for c in s.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c == quote => out.push_str(&format!("\\{quote}")),
            // A character Python does not count as printable is spelled by its
            // code point, with the escape the interpreter's width uses.
            c if !py_printable(c) => {
                let point = c as u32;
                if point < 0x100 {
                    out.push_str(&format!("\\x{point:02x}"));
                } else if point < 0x1_0000 {
                    out.push_str(&format!("\\u{point:04x}"));
                } else {
                    out.push_str(&format!("\\U{point:08x}"));
                }
            }
            c => out.push(c),
        }
    }
    out.push(quote);
    out
}

/// Python's `str.isprintable()`: every character except the control, format,
/// separator, private-use and non-character categories; ASCII space itself is
/// printable.
fn py_printable(c: char) -> bool {
    if c.is_ascii() {
        return c == ' ' || c.is_ascii_graphic();
    }
    let point = c as u32;
    !matches!(
        point,
        0x80..=0x9f | 0xa0 | 0xad | 0x61c | 0x1680 | 0x2000..=0x200f | 0x2028..=0x202f
            | 0x205f | 0x2060..=0x2064 | 0x2066..=0x206f | 0x3000 | 0xfeff | 0xfff9..=0xfffb
            | 0xd800..=0xdfff | 0xfdd0..=0xfdef | 0xfffe..=0xffff | 0xe000..=0xf8ff
            | 0xf0000..=0x10ffff
    )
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
/// Python `<` on plain JSON values, with the interpreter's rules.
/// Python `>` on plain JSON values, with the interpreter's rules.
/// Python `max(0, x)`: the item that wins the frozen `x > 0` comparison.
/// Python `a // b`: the floor division. Integer operands stay integers (the
/// division floors toward negative infinity) and the interpreter's operand
/// TypeError refuses every other pair.
/// Python `a % b`: the floored modulo, whose result carries the divisor's
/// sign.
/// Python `x / n`: the true division, with the interpreter's operand
/// TypeError for a value it cannot carry and the overflow refusal for an int
/// too large to become a float.
/// Python `"%02d" % x`: two digits, zero padded, from an int or the truncated
/// float the frozen formatting accepts — and a non-finite float is refused
/// by name, exactly as the interpreter's `%d` refuses it.
/// Python `"%0.1f" % x`: one decimal, and the interpreter's lowercase
/// spellings for the non-finite values.
/// Python `x[key]`: a mapping reads the key (a missing key is the KeyError) and
/// every other container spells its own subscript refusal, so a `$set` payload
/// is "'set' object is not subscriptable" and a `$tuple` payload names tuple
/// indices, never the mapping's.
fn py_index(row: &Value, key: &str) -> Result<Value, String> {
    match row {
        // A scalar a marker stands for is not subscriptable at all.
        Value::Object(_) if is_scalar(row) => Err(format!(
            "TypeError: '{}' object is not subscriptable",
            type_name(row)
        )),
        Value::Object(o) => match marker_key(row) {
            // A bytes value is subscriptable by int only, and a tuple or a
            // set is not subscriptable at all.
            Some("$bytes") => {
                Err("TypeError: byte indices must be integers or slices, not str".to_string())
            }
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
            // A path is not subscriptable either.
            Some("$path") => Err(format!(
                "TypeError: '{}' object is not subscriptable",
                type_name(row)
            )),
            // A `$dict` marker stands for a mapping with non-string keys: its
            // own payload is the mapping to read.
            Some("$dict") => dict_pairs(row)
                .into_iter()
                .find(|(k, _)| k.as_str() == Some(key))
                .map(|(_, v)| v)
                .ok_or_else(|| format!("KeyError: '{}'", key)),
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

/// Python `len(x)`: characters for a str, elements for a list, keys for a
/// mapping, byte values for bytes — and the interpreter's refusal for anything
/// else, so a special float has no `len`.
fn py_len(v: &Value) -> Result<usize, String> {
    let no_len = || format!("TypeError: object of type '{}' has no len()", type_name(v));
    match v {
        Value::String(s) => Ok(s.chars().count()),
        Value::Array(a) => Ok(a.len()),
        Value::Object(_) if crate::pyconv::special_float(v).is_some() => Err(no_len()),
        Value::Object(_) => match container(v) {
            Some("bytes") => Ok(bytes_of(v).len()),
            Some("tuple") => Ok(marker_items(v, "$tuple").len()),
            Some("set") => Ok(marker_items(v, "$set").len()),
            Some("dict") => Ok(dict_pairs(v).len()),
            // A str's length is its code-point count, surrogates included.
            Some("str") => Ok(string_points(v).unwrap_or_default().len()),
            // A big int, a special float, a decoded `None` or a path has none.
            Some("int" | "float" | "NoneType" | "PosixPath") => Err(no_len()),
            // Every other mapping is an ordinary dict, whose `len` is its keys.
            _ => Ok(v.as_object().map_or(0, serde_json::Map::len)),
        },
        _ => Err(no_len()),
    }
}

/// Python's slice bound for `text[:limit]`: an int (a bool is an int) bounds
/// the slice, `None` leaves it unbounded, and every other type is the
/// interpreter's slice refusal. None means "no bound".
fn slice_bound(limit: &Value) -> Result<Option<i128>, String> {
    match limit {
        Value::Null => Ok(None),
        Value::Bool(b) => Ok(Some(i128::from(*b))),
        Value::Number(n) if !n.is_f64() => Ok(Some(i128::from(n.as_i64().unwrap_or(0)))),
        Value::Object(o) if o.len() == 1 && o.get("$int").is_some() => {
            // An int beyond JSON's reach keeps its value, so the slice reads it.
            let digits = o.get("$int").and_then(Value::as_str).unwrap_or("0");
            Ok(Some(digits.parse::<i128>().unwrap_or(0)))
        }
        _ => Err(
            "TypeError: slice indices must be integers or None or have an __index__ method"
                .to_string(),
        ),
    }
}

/// Python's `prefix + value` where the frozen prefix is a str: only a str
/// concatenates, and every other type is the interpreter's own concatenation
/// refusal, named after the value it could not carry.
fn concat_str(prefix: &str, value: &Value) -> Result<Value, String> {
    match string_points(value) {
        Some(text) => {
            let mut points: Vec<u32> = prefix.chars().map(u32::from).collect();
            points.extend(text);
            Ok(points_value(&points))
        }
        None => Err(format!(
            "TypeError: can only concatenate str (not \"{}\") to str",
            type_name(value)
        )),
    }
}
/// tuple is sliced, a mapping is subscripted by the slice itself and refuses it
/// as an unhashable key, and anything else — a set included — is not
/// subscriptable at all.
fn py_slice_take(v: &Value, limit: usize) -> Result<Vec<Value>, String> {
    let items = match v {
        Value::Array(items) => items.clone(),
        Value::String(s) => s.chars().map(|c| json!(c.to_string())).collect(),
        // A str slices into its one-character strings, a lone-surrogate one
        // included: each code point is one item.
        _ if is_str_value(v) => string_points(v)
            .unwrap_or_default()
            .iter()
            .map(|p| points_value(&[*p]))
            .collect(),
        Value::Object(_) if is_scalar(v) || matches!(marker_key(v), Some("$set")) => {
            return Err(format!(
                "TypeError: '{}' object is not subscriptable",
                type_name(v)
            ));
        }
        Value::Object(_) => match marker_key(v) {
            Some("$bytes") => bytes_of(v).iter().map(|b| json!(b)).collect(),
            Some("$tuple") => marker_items(v, "$tuple"),
            // A mapping read by a slice key: the interpreter spells the
            // KeyError with the slice itself, not with its own type refusal.
            _ => {
                return Err(format!("KeyError: slice(None, {limit}, None)"));
            }
        },
        other => {
            return Err(format!(
                "TypeError: '{}' object is not subscriptable",
                type_name(other)
            ));
        }
    };
    Ok(items.into_iter().take(limit).collect())
}

/// Python iteration over a plain JSON value: a dict yields its keys, a string
/// its characters, a list its items, and anything else raises the
/// interpreter's iteration error.
/// Python `left + suffix` where the frozen suffix is a str: a str
/// concatenates, a list spells the interpreter's concatenation refusal named
/// for the left value, and every other left operand raises the operand
/// TypeError.
/// The frozen scheme pattern `^[a-zA-Z][a-zA-Z0-9+.-]*://` on code points,
/// exactly as the interpreter matches it.
/// The frozen `%1`/`%2`/`%3` replacement of a tooltip template.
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
/// single space before the frozen truncation. `limit` is `None` when the caller
/// left the argument out, so the frozen default applies, and the decoded `None`
/// when it passed one, which leaves the slice unbounded — the two are different
/// calls in Python and stay different here.
pub fn clean_text(value: Value, limit: Option<Value>) -> Result<Value, String> {
    let limit = match limit {
        None => Some(json!(CLEAN_TEXT_DEFAULT_LIMIT)),
        given => given,
    };
    clean_text_with_limit(value, limit)
}

/// The frozen character bound of `clean_text` when no limit is passed.
const CLEAN_TEXT_DEFAULT_LIMIT: i64 = 4000;

/// The frozen label bound `decoder_label` hands to `clean_text`.
const LABEL_DEFAULT_LIMIT: i64 = LABEL_LIMIT as i64;

/// Python's slice semantics for `clean_text`: the value must be a string (a
/// lone-surrogate one is a string too), and a limit the interpreter cannot use
/// as a slice index is its own refusal, raised only once the value is known to
/// be a string — exactly where the original's `[:limit]` stands.
fn clean_text_with_limit(value: Value, limit: Option<Value>) -> Result<Value, String> {
    let Some(points) = string_points(&value) else {
        return Ok(json!(""));
    };
    let bound = match limit {
        Some(limit) => slice_bound(&limit)?,
        None => None,
    };
    // The frozen `re.sub(r"\s+", " ", text)`: each whitespace run becomes one
    // space. The `regex` crate's `\s` is the Unicode whitespace property, the
    // same set `char::is_whitespace` reads, so the point-wise walk here agrees
    // with the compiled pattern on every string it can hold.
    let mut collapsed: Vec<u32> = Vec::with_capacity(points.len());
    let mut in_run = false;
    for point in points {
        let space = char::from_u32(point).is_some_and(char::is_whitespace);
        if space {
            in_run = true;
            continue;
        }
        if in_run {
            collapsed.push(u32::from(' '));
            in_run = false;
        }
        collapsed.push(point);
    }
    if in_run {
        collapsed.push(u32::from(' '));
    }
    // `str.strip()`: the surrounding whitespace goes.
    let trimmed_start = collapsed
        .iter()
        .position(|p| !char::from_u32(*p).is_some_and(char::is_whitespace))
        .unwrap_or(collapsed.len());
    let trimmed = &collapsed[trimmed_start..];
    let trimmed_end = trimmed
        .iter()
        .rposition(|p| !char::from_u32(*p).is_some_and(char::is_whitespace))
        .map_or(0, |last| last + 1);
    let trimmed = &trimmed[..trimmed_end];
    let len = trimmed.len() as i128;
    let limited: &[u32] = match bound {
        // A negative bound counts from the end and clamps at the start.
        Some(bound) if bound < 0 => {
            let keep = (len + bound).max(0) as usize;
            &trimmed[..keep.min(trimmed.len())]
        }
        Some(bound) => &trimmed[..(bound as usize).min(trimmed.len())],
        None => trimmed,
    };
    Ok(points_value(limited))
}

/// Port of `decoder_label` (`dab_radio.py:214`).
///
/// A string is cleaned and bounded; a mapping is walked in the frozen key
/// order — `utf8label`, `utf8_label`, `label`, `text`, `shortlabel` — and the
/// FIRST present key wins, recursively; anything else (`None`, a number, a
/// list) is the empty string, never a guess.
pub fn decoder_label(value: Value, limit: Option<Value>) -> Result<Value, String> {
    if is_str_value(&value) {
        // Python: decoder_label has default limit=LABEL_LIMIT, clean_text has default limit=4000
        // When decoder_label calls clean_text, it passes its limit parameter.
        // An absent limit is the frozen default; a decoded `None` keeps the
        // slice unbounded, as `clean_text(value, None)` does.
        let effective_limit = match limit {
            Some(given) => Some(given),
            None => Some(json!(LABEL_DEFAULT_LIMIT)),
        };
        return clean_text_with_limit(value, effective_limit);
    }
    if is_mapping(&value) {
        for key in LABEL_KEYS {
            if let Some(inner) = dict_get(&value, key) {
                return decoder_label(inner, limit.clone());
            }
        }
    }
    Ok(json!(""))
}

/// A `dict.get(key)`: the value, or `None` when the key is absent — the shape
/// every derived field of a parsed service record reads.
fn field<'a>(dict: &'a Value, key: &str) -> Option<&'a Value> {
    dict.get(key)
}

/// The value a mapping read gives for `key`: the mapping's own key, or the key
/// of the mapping a `$dict` marker stands for. `None` when the key is absent.
fn dict_get(mapping: &Value, key: &str) -> Option<Value> {
    if let Some(found) = mapping.get(key) {
        return Some(found.clone());
    }
    dict_pairs(mapping)
        .into_iter()
        .find(|(k, _)| k.as_str() == Some(key))
        .map(|(_, v)| v)
}

/// Port of `safe_sid` (`dab_radio.py:231`).
///
/// Only a `0x`-prefixed 4-to-8 hexadecimal digit string is a DAB service id
/// this surface may mention; every other shape (int, bare hex, wrong length,
/// upper/lower mix beyond the frozen character class, list, dict) is
/// discarded, so a malformed record never enters an archive.
pub fn safe_sid(value: Value) -> Result<Value, String> {
    // A str — a lone-surrogate one included, which never matches the frozen
    // hexadecimal shape — is matched as text; the accepted one is handed back
    // unchanged, so a marker keeps its own form.
    if is_str_value(&value) {
        // INFALLIBLE: already checked is_str_value()
        let s = text_of(&value).unwrap_or_default();
        if sid_regex().is_match(&s) {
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
    // Python: `len(raw)` on the decoded value — characters for a str, keys for
    // a mapping, byte values for bytes — refuses a number by the interpreter's
    // own message.
    Ok(json!(py_len(&raw)? >= MIN_SLIDE_BYTES))
}

/// Port of `channel_label` (`dab_radio.py:271`).
///
/// The live bridge decodes the channel answer as ASCII (broken bytes are
/// dropped, never repaired), strips surrounding whitespace and upper-cases
/// it, so exactly this normalized text reaches the preset regex and the
/// `welle:<channel>:<sid>` source ids.
pub fn channel_label(raw: Value) -> Result<Value, String> {
    // raw is bytes in Python - raw.decode("ascii", errors="ignore"). Only a
    // bytes-like object has `decode`, so every other type is the interpreter's
    // own AttributeError, named by the type a marker stands for.
    let bytes = match &raw {
        Value::Object(_) if marker_key(&raw) == Some("$bytes") => bytes_of(&raw),
        _ => {
            return Err(format!(
                "AttributeError: '{}' object has no attribute 'decode'",
                type_name(&raw)
            ));
        }
    };
    // ASCII decode with errors="ignore", strip, upper
    let ascii_text: String = String::from_utf8_lossy(&bytes)
        .chars()
        .filter(|c| c.is_ascii())
        .collect();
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
    let text = channel_text(&channel)?;
    if !channel_regex().is_match(&text) {
        Ok(json!(UNKNOWN_CHANNEL))
    } else {
        // The answer is the channel the interpreter holds: the string itself,
        // carried through with its own form (a marker stays the marker).
        Ok(channel)
    }
}

/// The text a str parameter holds, or the interpreter's own refusal when the
/// value cannot be matched against the frozen str pattern: a bytes value is
/// refused by the pattern itself and every other type by `re`'s argument check.
fn channel_text(value: &Value) -> Result<String, String> {
    if let Some(text) = text_of(value) {
        return Ok(text);
    }
    Err(if matches!(marker_key(value), Some("$bytes")) {
        "TypeError: cannot use a string pattern on a bytes-like object".to_string()
    } else {
        format!(
            "TypeError: expected string or bytes-like object, got '{}'",
            type_name(value)
        )
    })
}

/// Port of `service_source_id` (`dab_radio.py:297`).
///
/// The frozen `welle:<channel>:<sid>` source-id rule (line 134).
pub fn service_source_id(channel: Value, sid: Value) -> Result<Value, String> {
    // Python's str() on None gives "None", not empty string, and `str.format`
    // spells a bytes `b''`, a tuple `(1,)` and a set `{1}` — which `py_str`
    // gives — and a lone-surrogate str keeps its code points, so the built
    // text is a marker again when one flows through.
    let mut points: Vec<u32> = "welle:".chars().map(u32::from).collect();
    points.extend(py_str_points(&channel));
    points.push(u32::from(':'));
    points.extend(py_str_points(&sid));
    Ok(points_value(&points))
}

/// The code points `str(value)` spells: a lone-surrogate str by its own code
/// points, every other value by the text `py_str` renders (which never holds a
/// surrogate).
fn py_str_points(value: &Value) -> Vec<u32> {
    if let Some(points) = string_points(value) {
        return points;
    }
    py_str(value).chars().map(u32::from).collect()
}

/// Port of `local_endpoint_allowed` (`dab_radio.py:306`).
///
/// Exactly three request shapes may ever leave the live bridge: the fixed
/// `/channel` and `/mux.json` reads and a slide read of a safe
/// `0x`-prefixed 4-to-8 hexadecimal digit service id. A foreign path, a
/// posted `/channel`, a retune, a non-slide image path or any traversal
/// attempt is refused before a request exists.
pub fn local_endpoint_allowed(path: Value) -> Result<Value, String> {
    // The frozen membership test comes first and never matches a bytes value,
    // so the pattern is what refuses it.
    let path_str = channel_text(&path)?;
    let allowed =
        path_str == "/channel" || path_str == "/mux.json" || slide_path_regex().is_match(&path_str);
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

/// The text `json.loads` reads from a decoded payload: a str as it is, bytes
/// through the interpreter's own encoding detection, and every other type
/// refused by `json.loads`'s message. Bytes that do not decode to text give no
/// text, which is then an invalid JSON payload, exactly as the interpreter's.
fn payload_text(payload: &Value) -> Result<String, String> {
    if let Some(text) = text_of(payload) {
        return Ok(text);
    }
    let bytes = match payload {
        Value::Object(_) if marker_key(payload) == Some("$bytes") => bytes_of(payload),
        _ => {
            return Err(format!(
                "TypeError: the JSON object must be str, bytes or bytearray, not {}",
                type_name(payload)
            ));
        }
    };
    Ok(decode_json_bytes(&bytes).unwrap_or_default())
}

/// The encoding `json.loads` picks for a bytes payload: the interpreter's own
/// detection — a byte-order mark first, then a zero byte among the leading
/// positions, and UTF-8 otherwise.
fn json_encoding(bytes: &[u8]) -> &'static str {
    let starts = |mark: &[u8]| bytes.starts_with(mark);
    if starts(&[0, 0, 0xFE, 0xFF]) || (starts(&[0xFF, 0xFE, 0, 0]) && bytes.len() >= 4) {
        return "utf-32";
    }
    if starts(&[0xFE, 0xFF]) || starts(&[0xFF, 0xFE]) || bytes.first() == Some(&0) {
        return "utf-16";
    }
    "utf-8"
}

/// A bytes payload as the text `json.loads` decodes it to: UTF-8 as it is (its
/// byte-order mark dropped as `utf-8-sig` drops it), and UTF-16/32 by their
/// code units. A payload that does not decode at all gives no text, which is
/// then an invalid JSON payload — the same refusal the interpreter raises.
fn decode_json_bytes(bytes: &[u8]) -> Option<String> {
    let width = match json_encoding(bytes) {
        "utf-16" => 2,
        "utf-32" => 4,
        // The UTF-8 byte-order mark is a prefix of the text, dropped here.
        _ => {
            let text = String::from_utf8(bytes.to_vec()).ok()?;
            return Some(text.strip_prefix('\u{feff}').unwrap_or(&text).to_string());
        }
    };
    // The code units, little-endian: a byte-order mark is its own unit value in
    // the other endianness, so it falls away with the decoded text here.
    let mut units: Vec<u64> = bytes
        .chunks_exact(width)
        .map(|chunk| {
            let mut wide = [0u8; 8];
            wide[..width].copy_from_slice(chunk);
            u64::from_le_bytes(wide)
        })
        .collect();
    if units.first() == Some(&0xFEFF) {
        units.remove(0);
    }
    if width == 4 {
        return units.iter().map(|u| char::from_u32(*u as u32)).collect();
    }
    Some(
        units
            .iter()
            .map(|unit| char::from_u32(*unit as u32).unwrap_or('\u{FFFD}'))
            .collect(),
    )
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
    // Payload size check - Python: `len(payload)` on the decoded value, which
    // counts characters for a str, byte values for bytes and keys for a mapping
    // and refuses every other type.
    let payload_len = py_len(&payload)?;
    if payload_len > MUX_LIMIT {
        return Err(format!("dab_radio.DABError: {}", MUX_TOO_LARGE_REFUSAL));
    }

    // JSON parse - Python: `json.loads()` reads str and bytes, and refuses every
    // other type by the interpreter's own message, naming the real type.
    let payload_text = payload_text(&payload)?;

    let parsed_obj: Value = match serde_json::from_str(&payload_text) {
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

    // Normalize channel: the normalized name is the value itself (a
    // lone-surrogate marker stays the marker), and the frequency lookup
    // compares its code points with the frozen preset names.
    let channel_result = normalized_channel(channel)?;
    let channel_points = string_points(&channel_result).unwrap_or_default();
    let is_preset =
        |name: &str| channel_points == name.chars().map(u32::from).collect::<Vec<u32>>();

    // Ensemble label
    let ensemble_label = field(
        field(&parsed_obj, "ensemble").unwrap_or(&Value::Null),
        "label",
    )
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
            let sid = safe_sid(field(svc, "sid").cloned().unwrap_or(Value::Null))?;
            if sid.is_null() {
                continue;
            }
            let name = decoder_label(field(svc, "label").cloned().unwrap_or(Value::Null), None)?;
            let name_str = name.as_str().unwrap_or("");
            let final_name = if name_str.is_empty() {
                UNLABELLED_SERVICE.to_string()
            } else {
                name_str.to_string()
            };
            let dls = decoder_label(
                field(svc, "dls_label").cloned().unwrap_or(Value::Null),
                Some(json!(DLS_LABEL_LIMIT)),
            )?;
            let dls_received_at =
                decoder_timestamp(field(svc, "dls_time").cloned().unwrap_or(Value::Null))?;
            let mot_received_at =
                decoder_timestamp(field(svc, "mot_time").cloned().unwrap_or(Value::Null))?;
            let program_type = decoder_label(
                field(svc, "ptystring").cloned().unwrap_or(Value::Null),
                Some(json!(PTY_LABEL_LIMIT)),
            )?;
            let audio_advertised = json!(field(svc, "url_mp3").map(truthy).unwrap_or(false));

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
        .find(|(k, _)| is_preset(k))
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
        ("channel", channel_result),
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
pub fn archive_plan(mux: Value, include_images: Option<Value>) -> Result<Value, String> {
    // The frozen reads are subscripts: a non-subscriptable mux is the
    // interpreter's own refusal named for the type the caller passed, a
    // missing key is the KeyError, and a bytes or tuple mux spells its own
    // index refusal rather than being read as a mapping.
    let channel = py_index(&mux, "channel")?;
    let frequency = py_index(&mux, "frequency_hz")?;
    // The frozen images flag is a Python truth test: a str, a list or a
    // decoded `None` turns the slides off, and an absent one defaults to True.
    let images = match &include_images {
        None => true,
        Some(given) => truthy(given),
    };
    // The frozen frequency precondition is `if not frequency`, so any falsy
    // value — an absent, None, empty or zero frequency — keeps the service out
    // of the archive, exactly as the interpreter's truth test decides.
    let archived = truthy(&frequency);

    let mut events = Vec::new();
    let mut slides = Vec::new();

    let rows = py_slice_take(&py_index(&mux, "services")?, ARCHIVE_SERVICE_LIMIT)?;
    for service in rows {
        if !archived {
            continue;
        }
        let sid = py_index(&service, "sid")?;
        let source = service_source_id(channel.clone(), sid.clone())?;

        // DLS event: requires non-empty label AND genuine decoder time
        let dls = py_index(&service, "dls")?;
        let dls_received_at = py_index(&service, "dls_received_at")?;
        if truthy(&dls) && truthy(&dls_received_at) {
            events.push(obj(vec![
                ("source_id", source.clone()),
                ("title", json!(DLS_TITLE)),
                ("body", dls),
                ("station", py_index(&service, "name")?),
                ("language", json!(DLS_LANGUAGE)),
                ("frequency_hz", frequency.clone()),
                ("medium", json!(DLS_MEDIUM)),
                ("provenance", json!(DLS_PROVENANCE)),
                ("received_at", dls_received_at),
            ]));
        }

        // MOT slide: requires genuine slide time and images requested
        if images {
            let mot_received_at = py_index(&service, "mot_received_at")?;
            if truthy(&mot_received_at) {
                slides.push(obj(vec![
                    ("endpoint", concat_str("/slide/", &sid)?),
                    ("medium", json!(MOT_MEDIUM)),
                    ("station", py_index(&service, "name")?),
                    ("source_id", source.clone()),
                    ("frequency_hz", frequency.clone()),
                    ("received_at", mot_received_at),
                    ("provenance", json!(MOT_PROVENANCE)),
                ]));
            }
        }
    }

    let archive_notice = if !archived {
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
