//! The Rust port of `tv_epg.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical strings. The
//! Python semantics that matter here (Python truthiness, Python `str`
//! membership and concatenation, Python `dict` lookups, Python `str.find`
//! on code points, Python slicing) are reproduced in the helpers below.

#![forbid(unsafe_code)]

use serde_json::{Map, Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from tv_epg.py)
// ---------------------------------------------------------------------------

/// The four frozen global EPG category tables and their frozen dimensions
/// (patch_upstream.py lines 2027-2031).
const EPG_GENRE_TABLES: [(&str, &str); 4] = [
    ("contentStr", "[16][16]"),
    ("nibble1Str", "[16]"),
    ("braNibble1Str", "[16]"),
    ("braNibble2Str", "[16][16]"),
];

/// The frozen ``};`` terminator, the frozen ``= {`` opening the value list
/// and the frozen call-site suffix and its lazy replacement.
const EPG_TABLE_TERMINATOR: &str = "};";
const VALUE_OPENING: &str = "= {";
const EPG_INDEX_CALL: &str = "[nibble1]";
const EPG_LAZY_INDEX_CALL: &str = "()[nibble1]";

/// The two frozen refusal sentences, verbatim.
const MISSING_TABLE_REFUSAL: &str = "Missing EPG genre table: ";
const UNTERMINATED_TABLE_REFUSAL: &str = "Unterminated EPG genre table: ";

// The frozen companion refusals: the original quotes them from compute.py as
// adjacent literals, and the port rebuilds the same sentences from the same
// pieces instead of inventing one.
/// The frozen capability row for the EPG identifier, quoted verbatim as the
/// frozen six-tuple (identifier, group, title, state, requirements,
// purpose).
const DAB_EPG_CAPABILITY: [&str; 6] = [
    "dab_epg",
    "Broadcast radio",
    "DAB+ EPG / SPI",
    "planned",
    "DAB decoder supporting programme/service information",
    "Schedule and programme guide",
];

/// The frozen identifier family this row is grouped with in the dependency
/// branch (capabilities.py line 129), quoted verbatim.
const DAB_METADATA_FAMILY: [&str; 5] = [
    "dab_dls",
    "dab_journaline",
    "dab_mot",
    "dab_epg",
    "dab_tpeg",
];

/// The frozen decoder key the branch probes, and the frozen hard-coded
/// ``False`` of line 132.
const DAB_DECODER_KEY: &str = "welle-cli";
const DAB_LIVE_METADATA_CONNECTED: bool = false;

/// The frozen ``"live_verified":False`` (capabilities.py line 115) is
/// hard-coded for every row in the catalogue, whatever the inventory says.
const LIVE_VERIFIED_ALWAYS_FALSE: bool = false;

/// The frozen band mapping and band label for the EPG identifier
/// (scan_catalog.py line 16; fm_survey.py line 42), quoted verbatim.
const EPG_SPECTRUM_BAND: &str = "dab";
const EPG_BAND_LABEL: &str = "DAB Band III / DLS / Journaline / MOT";

/// The frozen row defaults before any branch is taken (scan_catalog.py lines
/// 35-41), quoted verbatim in the frozen key order.
fn scan_row_defaults() -> Vec<(&'static str, Value)> {
    vec![
        ("medium", json!("unknown")),
        ("scan_type", json!("passive_dependency")),
        ("can_survey_now", json!(false)),
        ("can_decode_now", json!(false)),
        ("band", Value::Null),
        ("band_label", Value::Null),
        ("reason", json!("")),
    ]
}

/// The frozen spectrum-branch values (scan_catalog.py lines 49-52).
const SCAN_MEDIUM_RF: &str = "rf_receiver";
const SCAN_TYPE_RF_SPECTRUM: &str = "rf_spectrum";

/// The frozen set of identifiers whose reason keeps the explicit-decoder
/// confirmation (line 55). ``dab_epg`` is not in it.
const SPECTRUM_CONFIRM_IDENTIFIERS: [&str; 2] = ["fm_rds", "fm_rtplus"];

/// The two frozen reason suffixes (scan_catalog.py lines 54 and 56),
/// quoted verbatim as the adjacent literal pieces the original spells.
const SPECTRUM_ENERGY_ONLY_SUFFIX: &str = concat!(
    ". Spectrum is energy-only; dedicated ", // recorded-literal: quoted from scan_catalog.py as an adjacent literal pair
    "protocol decoder not connected."
);
const SPECTRUM_CONFIRM_SUFFIX: &str = concat!(
    ". Confirm any candidate separately with explicit ", // recorded-literal: quoted from scan_catalog.py as an adjacent literal pair
    "rtl_fm/redsea decoding."
);

/// The frozen ``DVB_FEATURES`` set (scan_catalog.py line 20), quoted
/// verbatim: there is NO ``dvb_epg`` identifier in it.
const DVB_SCAN_FEATURES: [&str; 2] = ["dvb_teletext", "hbbtv"];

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
/// and -0.0 — as a plain one-key mapping. The port reads these back into
/// the value they stand for.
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
        Value::String(s) => s.clone(),
        // The special floats stringify as the interpreter spells them.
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
    match marker(v) {
        Some(("$tuple", Value::Array(items))) => {
            let parts: Vec<_> = items.iter().map(py_repr).collect();
            let comma = if parts.len() == 1 { "," } else { "" };
            return format!("({}{comma})", parts.join(", "));
        }
        Some(("$bytes", Value::Array(items))) => {
            let bytes: Vec<_> = items
                .iter()
                .filter_map(Value::as_u64)
                .map(|n| n as u8)
                .collect();
            let quote = if bytes.contains(&b'\'') && !bytes.contains(&b'"') {
                b'"'
            } else {
                b'\''
            };
            let mut repr = format!("b{}", char::from(quote));
            for byte in bytes {
                match byte {
                    b'\n' => repr.push_str("\\n"),
                    b'\r' => repr.push_str("\\r"),
                    b'\t' => repr.push_str("\\t"),
                    b if b == quote || b == b'\\' => {
                        repr.push('\\');
                        repr.push(char::from(b));
                    }
                    32..=126 => repr.push(char::from(byte)),
                    _ => repr.push_str(&format!("\\x{byte:02x}")),
                }
            }
            repr.push(char::from(quote));
            return repr;
        }
        Some(("$undefined", _)) => return "None".to_owned(),
        Some(("$int" | "$float", Value::String(number))) => return number.clone(),
        _ => {}
    }
    match v {
        Value::String(s) => format!("'{}'", s),
        other => py_str(other),
    }
}

fn marker(v: &Value) -> Option<(&str, &Value)> {
    let object = v.as_object()?;
    if object.len() != 1 {
        return None;
    }
    object
        .iter()
        .next()
        .map(|(key, value)| (key.as_str(), value))
}

fn type_name(v: &Value) -> &str {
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
        Value::Object(_) => match marker(v) {
            Some(("$num" | "$float", _)) => "float",
            Some(("$int", _)) => "int",
            Some(("$bytes", _)) => "bytes",
            Some(("$tuple", _)) => "tuple",
            Some(("$set", _)) => "set",
            Some(("$path", _)) => "PosixPath",
            Some(("$codepoints" | "$utf16", _)) => "str",
            Some(("$undefined", _)) => "NoneType",
            Some(("$object", name)) => name.as_str().unwrap_or("object"),
            _ => "dict",
        },
    }
}

/// The interpreter's concatenation refusal, named for the non-str operand.
fn concat_refusal(other: &Value) -> String {
    format!(
        "TypeError: can only concatenate str (not \"{}\") to str",
        type_name(other)
    )
}

/// Python `left + suffix` where the frozen suffix is a str: a str
/// concatenates, a list spells the interpreter's concatenation refusal
/// named for the left value, and every other left operand raises the
/// operand TypeError.
fn concat_suffix(left: &Value, suffix: &str) -> Result<Value, String> {
    match left {
        Value::String(s) => Ok(json!(format!("{}{}", s, suffix))),
        v if is_str_value(v) => {
            // A lone-surrogate str concatenates by code points, and the
            // result keeps the marker (CP177).
            let mut points: Vec<u32> = str_cps(v);
            points.extend(suffix.chars().map(|c| c as u32));
            Ok(if points.iter().any(|cp| (0xD800..=0xDFFF).contains(cp)) {
                json!({"$codepoints": points})
            } else {
                json!(
                    points
                        .iter()
                        .filter_map(|&cp| char::from_u32(cp))
                        .collect::<String>()
                )
            })
        }
        v if type_name(v) == "bytes" => Err("TypeError: can't concat str to bytes".into()),
        v if type_name(v) == "tuple" => {
            Err("TypeError: can only concatenate tuple (not \"str\") to tuple".into())
        }
        Value::Array(_) => {
            Err("TypeError: can only concatenate list (not \"str\") to list".to_string())
        }
        other => Err(format!(
            "TypeError: unsupported operand type(s) for +: '{}' and 'str'",
            type_name(other)
        )),
    }
}

/// Python `str.find(sub, start)` on code points, as the frozen text surgery
/// works on characters.
fn py_find(haystack: &str, needle: &str, start: usize) -> Option<usize> {
    let chars: Vec<char> = haystack.chars().collect();
    let needle: Vec<char> = needle.chars().collect();
    let start = start.min(chars.len());
    if needle.is_empty() {
        return Some(start);
    }
    if needle.len() > chars.len() {
        return None;
    }
    (start..=chars.len() - needle.len()).find(|&i| chars[i..i + needle.len()] == needle[..])
}

/// Python `text[from:to]` on code points, clamped as the interpreter clamps.
fn py_slice(text: &str, from: usize, to: usize) -> String {
    let chars: Vec<char> = text.chars().collect();
    let to = to.min(chars.len());
    if from >= to {
        return String::new();
    }
    chars[from..to].iter().collect()
}

/// The code points of a str value (including marker values).
fn str_codepoints(v: &Value) -> Vec<char> {
    match v {
        Value::String(s) => s.chars().collect(),
        Value::Object(o) if o.len() == 1 => {
            if let Some(Value::Array(points)) = o.get("$codepoints") {
                return points
                    .iter()
                    .filter_map(|p| p.as_u64().and_then(|x| char::from_u32(x as u32)))
                    .collect();
            }
            if let Some(Value::Array(units)) = o.get("$utf16") {
                let mut chars = Vec::new();
                for unit in units {
                    if let Some(u) = unit.as_u64()
                        && let Some(c) = char::from_u32(u as u32)
                    {
                        chars.push(c);
                    }
                }
                return chars;
            }
            Vec::new()
        }
        _ => Vec::new(),
    }
}

/// A str, including the recorder's lone-surrogate markers, which stand
/// for a str Rust's String cannot hold.
fn is_str_value(v: &Value) -> bool {
    match v {
        Value::String(_) => true,
        Value::Object(o) if o.len() == 1 => {
            o.contains_key("$utf16") || o.contains_key("$codepoints")
        }
        _ => false,
    }
}

/// The code points of a str value (including marker values) as a String.
fn str_codepoints_str(v: &Value) -> String {
    str_codepoints(v).into_iter().collect()
}

/// The code points of a str value, surrogates included (CP177: Rust's char
/// cannot hold a lone surrogate, so the comparisons keep the numbers).
fn str_cps(v: &Value) -> Vec<u32> {
    match v {
        Value::String(s) => s.chars().map(|c| c as u32).collect(),
        Value::Object(o) if o.len() == 1 => {
            if let Some(Value::Array(points)) = o.get("$codepoints") {
                points
                    .iter()
                    .filter_map(|p| p.as_u64())
                    .map(|x| x as u32)
                    .collect()
            } else if let Some(Value::Array(units)) = o.get("$utf16") {
                units
                    .iter()
                    .filter_map(|u| u.as_u64())
                    .map(|x| x as u32)
                    .collect()
            } else {
                Vec::new()
            }
        }
        _ => Vec::new(),
    }
}

/// Python `str.replace(from_, to_)` on code points, surrogates included: the
/// answer keeps the recorder's marker when one rides along (CP177).
fn str_replace(v: &Value, from_: &str, to_: &str) -> Value {
    let points = str_cps(v);
    let needle: Vec<u32> = from_.chars().map(|c| c as u32).collect();
    let replacement: Vec<u32> = to_.chars().map(|c| c as u32).collect();
    let mut out: Vec<u32> = Vec::new();
    let mut index = 0;
    while index < points.len() {
        if needle.is_empty() {
            out.extend_from_slice(&points[index..]);
            break;
        }
        if index + needle.len() <= points.len() && points[index..index + needle.len()] == needle[..]
        {
            out.extend_from_slice(&replacement);
            index += needle.len();
        } else {
            out.push(points[index]);
            index += 1;
        }
    }
    if out.iter().any(|cp| (0xD800..=0xDFFF).contains(cp)) {
        json!({"$codepoints": out})
    } else {
        json!(
            out.iter()
                .filter_map(|&cp| char::from_u32(cp))
                .collect::<String>()
        )
    }
}

/// A str value as the port hands it on: the text itself, or the recorder's
/// marker when a lone surrogate rides along (Rust's String cannot hold one).
fn str_value(v: &Value) -> Value {
    match v {
        Value::String(s) => json!(s),
        Value::Object(o) if o.len() == 1 => {
            if let Some(Value::Array(points)) = o.get("$codepoints") {
                return json!({"$codepoints": points});
            }
            if let Some(Value::Array(units)) = o.get("$utf16") {
                return json!({"$utf16": units});
            }
            Value::Null
        }
        _ => Value::Null,
    }
}

/// A str value (including markers) rendered for error messages: surrogate
/// code points are spelled as the six-character ASCII escapes `\udXXXX`.
/// One surrogate code point as the frozen messages spell it: the plain
/// repr escape, or the braced sentinel the boundary turns into the real
/// character.
fn escape_cp(cp: u32, sentinel: bool) -> String {
    if sentinel {
        format!("\\u{{{:04x}}}", cp)
    } else {
        format!("\\u{:04x}", cp)
    }
}

fn err_str(v: &Value) -> String {
    err_spelled(v, false)
}

/// The same spelling for a message that EMBEDS the value: a lone surrogate
/// becomes the `\u{XXXX}` sentinel, which lib.rs's error() turns back into
/// the real character (CP177; a repr keeps the plain `\uXXXX` text).
fn err_value(v: &Value) -> String {
    err_spelled(v, true)
}

fn err_spelled(v: &Value, sentinel: bool) -> String {
    if let Value::String(s) = v {
        return s
            .chars()
            .map(|c| {
                let cp = c as u32;
                if (0xD800..=0xDFFF).contains(&cp) {
                    escape_cp(cp, sentinel)
                } else {
                    c.to_string()
                }
            })
            .collect();
    }
    // Marker: extract raw code points (including surrogates) and render surrogates as escapes.
    let mut out = String::new();
    if let Value::Object(o) = v
        && o.len() == 1
    {
        if let Some(Value::Array(points)) = o.get("$codepoints") {
            for p in points {
                if let Some(cp) = p.as_u64() {
                    let cp = cp as u32;
                    if (0xD800..=0xDFFF).contains(&cp) {
                        out.push_str(&escape_cp(cp, sentinel));
                    } else if let Some(c) = char::from_u32(cp) {
                        out.push(c);
                    }
                }
            }
            return out;
        }
        if let Some(Value::Array(units)) = o.get("$utf16") {
            for u in units {
                if let Some(cp) = u.as_u64() {
                    let cp = cp as u32;
                    if (0xD800..=0xDFFF).contains(&cp) {
                        out.push_str(&escape_cp(cp, sentinel));
                    } else if let Some(c) = char::from_u32(cp) {
                        out.push(c);
                    }
                }
            }
            return out;
        }
    }
    out
}

/// Python `mapping.get(key)`: a missing key is None, and a value without
/// `.get` raises the interpreter's AttributeError.
fn mapping_get(mapping: &Value, key: &str) -> Result<Option<Value>, String> {
    match mapping {
        Value::Object(o) if type_name(mapping) == "dict" => {
            if let Some(("$dict", Value::Array(pairs))) = marker(mapping) {
                return Ok(pairs
                    .iter()
                    .rev()
                    .find(|pair| pair[0].as_str() == Some(key))
                    .and_then(|pair| pair.get(1))
                    .cloned());
            }
            Ok(o.get(key).cloned())
        }
        other => Err(format!(
            "AttributeError: '{}' object has no attribute 'get'",
            type_name(other)
        )),
    }
}

/// Python `mapping[key]` on the availability answer: a missing key is the
/// KeyError, and a non-mapping raises the subscript error.
fn subscript(mapping: &Value, key: &str) -> Result<Value, String> {
    mapping_get(mapping, key)?.ok_or_else(|| format!("KeyError: '{}'", key))
}

/// The frozen qualifier tables by name, and the frozen `const` rule:
/// braNibble2Str is the only table declared without ``const``.
fn is_genre_table(name: &str) -> bool {
    EPG_GENRE_TABLES.iter().any(|(frozen, _)| *frozen == name)
}

fn dimensions_of(name: &str) -> Option<&'static str> {
    EPG_GENRE_TABLES
        .iter()
        .find(|(frozen, _)| *frozen == name)
        .map(|(_, dimensions)| *dimensions)
}

/// The frozen membership check needs a str: the set lookup hashes the name
/// first, so an unhashable one raises by type and a hashable non-str reaches
/// the refusal sentence's concatenation.
fn table_name(name: &Value) -> Result<String, String> {
    // Set membership accepts a mutable set as a frozenset lookup key.
    if type_name(name) != "set" {
        require_hashable(name)?;
    }
    // For string values (including markers), extract the code points and check.
    // For non-string hashable values (int, bool, etc.), raise the concatenation refusal.
    if is_str_value(name) {
        let codepoints: String = str_codepoints(name).into_iter().collect();
        let text = err_value(name);
        if is_genre_table(&codepoints) {
            Ok(codepoints)
        } else {
            Err(format!("ValueError: {}{}", MISSING_TABLE_REFUSAL, text))
        }
    } else {
        // Non-string hashable value: raise concatenation refusal like Python does
        Err(concat_refusal(name))
    }
}

fn require_hashable(value: &Value) -> Result<(), String> {
    match type_name(value) {
        kind @ ("dict" | "list" | "set") => Err(format!("TypeError: unhashable type: '{kind}'")),
        "tuple" => {
            if let Some(items) = value["$tuple"].as_array() {
                items.iter().try_for_each(require_hashable)?;
            }
            Ok(())
        }
        _ => Ok(()),
    }
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `epg_table_qualifier` (`tv_epg.py:248`).
pub fn epg_table_qualifier(name: serde_json::Value) -> Result<serde_json::Value, String> {
    let text = table_name(&name)?;
    // table_name now returns the actual codepoints string on success.
    Ok(json!(if text != "braNibble2Str" {
        "const "
    } else {
        ""
    }))
}

/// Port of `epg_table_declaration` (`tv_epg.py:260`).
pub fn epg_table_declaration(name: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen `dict(EPG_GENRE_TABLES)[name]` runs first: an unknown name
    // is the KeyError, an unhashable one the TypeError, and only then the
    // qualifier decision.
    // First, check if the name is hashable (like Python's dict lookup does).
    if type_name(&name) != "set" {
        require_hashable(&name)?;
    }
    // For string values (including markers), do the lookup.
    if is_str_value(&name) {
        let name_str = err_str(&name);
        let codepoints: String = str_codepoints(&name).into_iter().collect();
        let dimensions = match dimensions_of(&codepoints) {
            Some(d) => d,
            None => return Err(format!("KeyError: '{}'", name_str)),
        };
        let qualifier = epg_table_qualifier(name.clone())?;
        Ok(json!(format!(
            "static {}QByteArray {}{} = {{",
            qualifier.as_str().unwrap_or(""),
            name_str,
            dimensions
        )))
    } else {
        // Non-string hashable value (int, bool, etc.): not in the table, so KeyError.
        // Use py_repr to get the Python repr of the value.
        Err(format!("KeyError: {}", py_repr(&name)))
    }
}

/// Port of `epg_genre_table_rewrite` (`tv_epg.py:272`).
pub fn epg_genre_table_rewrite(source: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen guard order, exactly the frozen order: locate the
    // declaration, refuse when it is missing; locate the ``};``
    // terminator, refuse when it is missing; only then rewrite.
    let mut text = match &source {
        Value::String(s) => s.clone(),
        v if is_str_value(v) => str_codepoints_str(v),
        v if type_name(v) == "bytes" => {
            return Err(
                "TypeError: argument should be integer or bytes-like object, not 'str'".into(),
            );
        }
        other => {
            return Err(format!(
                "AttributeError: '{}' object has no attribute 'find'",
                type_name(other)
            ));
        }
    };
    for (name, dimensions) in EPG_GENRE_TABLES {
        let qualifier = epg_table_qualifier(json!(name))?;
        let declaration = epg_table_declaration(json!(name))?
            .as_str()
            .unwrap_or("")
            .to_string();
        let first = match py_find(&text, &declaration, 0) {
            Some(first) => first,
            None => {
                return Err(format!(
                    "ValueError: {}{}",
                    MISSING_TABLE_REFUSAL,
                    err_value(&json!(name))
                ));
            }
        };
        let terminator_at = py_find(&text, EPG_TABLE_TERMINATOR, first);
        let close = match terminator_at {
            Some(close) => close,
            None => {
                return Err(format!(
                    "ValueError: {}{}",
                    UNTERMINATED_TABLE_REFUSAL, name
                ));
            }
        };
        let original = py_slice(&text, first, close + EPG_TABLE_TERMINATOR.chars().count());
        // INFALLIBLE: the declaration itself ends with the value opening, so
        // the frozen split always finds it inside `original`.
        let values = original
            .split_once(VALUE_OPENING)
            .map(|(_, rest)| rest)
            .unwrap_or_default();
        let values_head = py_slice(
            values,
            0,
            values
                .chars()
                .count()
                .saturating_sub(EPG_TABLE_TERMINATOR.chars().count()),
        );
        let function = format!(
            "static {}QByteArray (&{}()){}\n{{\n\tstatic {}QByteArray values{} = {{{}}};\n\treturn values;\n}}",
            qualifier.as_str().unwrap_or(""),
            name,
            dimensions,
            qualifier.as_str().unwrap_or(""),
            dimensions,
            values_head
        );
        let tail_from = close + EPG_TABLE_TERMINATOR.chars().count();
        let tail = py_slice(&text, tail_from, text.chars().count());
        text = format!("{}{}{}", py_slice(&text, 0, first), function, tail);
        text = epg_genre_call_rewrite(json!(name), json!(text))?
            .as_str()
            .unwrap_or("")
            .to_string();
    }
    Ok(json!(text))
}

/// Port of `epg_genre_call_rewrite` (`tv_epg.py:311`).
pub fn epg_genre_call_rewrite(
    name: serde_json::Value,
    source: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // The frozen membership check runs before the rewrite, so an unknown
    // name is refused by name first.
    let text = table_name(&name)?;
    if !is_genre_table(&text) {
        return Err(format!(
            "ValueError: {}{}",
            MISSING_TABLE_REFUSAL,
            err_value(&name)
        ));
    }
    let src = match &source {
        Value::String(s) => json!(s),
        v if is_str_value(v) => str_value(v),
        v if type_name(v) == "bytes" => {
            return Err("TypeError: a bytes-like object is required, not 'str'".into());
        }
        other => {
            return Err(format!(
                "AttributeError: '{}' object has no attribute 'replace'",
                type_name(other)
            ));
        }
    };
    Ok(str_replace(
        &src,
        &format!("{}{}", text, EPG_INDEX_CALL),
        &format!("{}{}", text, EPG_LAZY_INDEX_CALL),
    ))
}

/// Port of `epg_capability_row` (`tv_epg.py:368`).
///
/// `inventory` defaults to `None` in the source.
pub fn epg_capability_row(
    inventory: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    let (identifier, group, title, state, required, purpose) = (
        DAB_EPG_CAPABILITY[0],
        DAB_EPG_CAPABILITY[1],
        DAB_EPG_CAPABILITY[2],
        DAB_EPG_CAPABILITY[3],
        DAB_EPG_CAPABILITY[4],
        DAB_EPG_CAPABILITY[5],
    );
    // The frozen `inventory or {}` keeps a truthy inventory and answers
    // from an empty mapping otherwise.
    let inv = match &inventory {
        Some(v) if truthy(v) => v.clone(),
        _ => json!({}),
    };
    let decoders = match mapping_get(&inv, "decoders")? {
        Some(v) if truthy(&v) => v,
        _ => json!({}),
    };
    let mut item = obj(vec![
        ("id", json!(identifier)),
        ("group", json!(group)),
        ("title", json!(title)),
        ("state", json!(state)),
        ("requirements", json!(required)),
        ("purpose", json!(purpose)),
        ("live_verified", json!(LIVE_VERIFIED_ALWAYS_FALSE)),
    ]);
    // `dab_epg` is in the frozen family, so the dependency branch is always
    // attached; the second key is the frozen False constant, never a
    // computed answer.
    if DAB_METADATA_FAMILY.contains(&identifier) {
        let installed = match mapping_get(&decoders, DAB_DECODER_KEY)? {
            Some(v) => truthy(&v),
            None => false,
        };
        item["dependency_status"] = obj(vec![
            ("welle_cli_installed", json!(installed)),
            (
                "live_dab_metadata_connected",
                json!(DAB_LIVE_METADATA_CONNECTED),
            ),
        ]);
    }
    Ok(item)
}

/// Port of `epg_scan_row` (`tv_epg.py:460`).
///
/// `availability` defaults to `None` in the source.
pub fn epg_scan_row(availability: Option<serde_json::Value>) -> Result<serde_json::Value, String> {
    let identifier = DAB_EPG_CAPABILITY[0];
    let mut row = obj(vec![
        ("id", json!(identifier)),
        ("title", json!(DAB_EPG_CAPABILITY[2])),
        ("group", json!(DAB_EPG_CAPABILITY[1])),
        ("implementation", json!(DAB_EPG_CAPABILITY[3])),
        ("requirements", json!(DAB_EPG_CAPABILITY[4])),
    ]);
    // The frozen `row.update(SCAN_ROW_DEFAULTS)` appends the seven defaults in
    // the frozen key order.
    if let Value::Object(map) = &mut row {
        for (key, value) in scan_row_defaults() {
            map.insert(key.to_string(), value);
        }
    }
    let availability = match &availability {
        Some(v) if truthy(v) => v.clone(),
        _ => json!({}),
    };
    if DVB_SCAN_FEATURES.contains(&identifier) {
        // The frozen DVB branch is quoted for contrast only: no frozen EPG
        // identifier belongs here, so an EPG row never reaches it.
        row["medium"] = json!("dvb_receiver");
        row["scan_type"] = json!("dvb_service_adapter_pending");
        return Ok(row);
    }
    // The frozen spectrum branch: the DAB band and its label, a survey
    // answer taken from the already-computed availability, and a decode
    // answer that is ALWAYS False.
    let ready = match mapping_get(&availability, "ready")? {
        Some(v) => truthy(&v),
        None => false,
    };
    let reason = subscript(&availability, "reason")?;
    let suffix = if SPECTRUM_CONFIRM_IDENTIFIERS.contains(&identifier) {
        SPECTRUM_CONFIRM_SUFFIX
    } else {
        SPECTRUM_ENERGY_ONLY_SUFFIX
    };
    let reason = concat_suffix(&reason, suffix)?;
    row["medium"] = json!(SCAN_MEDIUM_RF);
    row["scan_type"] = json!(SCAN_TYPE_RF_SPECTRUM);
    row["can_survey_now"] = json!(ready);
    row["can_decode_now"] = json!(false);
    row["band"] = json!(EPG_SPECTRUM_BAND);
    row["band_label"] = json!(EPG_BAND_LABEL);
    row["reason"] = reason;
    Ok(row)
}

/// Port of `epg_readiness` (`tv_epg.py:503`).
///
/// `inventory` defaults to `None` in the source.
///
/// `availability` defaults to `None` in the source.
pub fn epg_readiness(
    inventory: Option<serde_json::Value>,
    availability: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    Ok(obj(vec![
        ("capability", epg_capability_row(inventory)?),
        ("scan", epg_scan_row(availability)?),
    ]))
}
