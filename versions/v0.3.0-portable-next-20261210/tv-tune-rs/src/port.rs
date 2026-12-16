//! The Rust port of `tv_tune.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical strings. The
//! Python semantics that matter here (Python truthiness, Python `and`/`or`
//! short-circuit order, Python comparisons with the interpreter's TypeError
//! spellings, `int()`/`len()`/iteration/slicing rules, `min`/`max` keeping
//! the winning operand, the recorder's special-float encoding via
//! `crate::pyconv`) are reproduced in the helpers below.

#![forbid(unsafe_code)]

use pyo3::prelude::*;
use serde_json::{Map, Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from tv_tune.py)
// ---------------------------------------------------------------------------

/// The frozen DvbT2 enum value the targeted source is prepended for.
const SOURCE_TYPE_T2: &str = "DvbT2";

/// The frozen targeted scan-source label, verbatim.
const TARGETED_SCAN_SOURCE: &str = "TIHULU tested: 538 / 586 / 626 MHz";

/// The frozen detected multiplex frequencies, in Hz, verbatim.
const TESTED_FREQUENCIES_HZ: [i64; 3] = [538000000, 586000000, 626000000];

/// The frozen typed DVB-T2 transponder properties, verbatim.
const T2_BANDWIDTH: &str = "Bandwidth8MHz";
const T2_MODULATION: &str = "ModulationAuto";
const T2_FEC_RATE_HIGH: &str = "FecAuto";
const T2_FEC_RATE_LOW: &str = "FecAuto";
const T2_TRANSMISSION_MODE: &str = "TransmissionModeAuto";
const T2_GUARD_INTERVAL: &str = "GuardIntervalAuto";
const T2_HIERARCHY: &str = "HierarchyAuto";

/// The frozen previously tested PLP: other PLPs require discovery.
const TESTED_PLP_STREAM_ID: i64 = 0;

/// The frozen reacquire bound and settling delay.
const MAX_REACQUIRE_ATTEMPTS: i64 = 2;
const REACQUIRE_BACKOFF_MS: i64 = 400;

/// The frozen reacquire outcomes.
const OUTCOME_RETRY: &str = "retry";
const OUTCOME_REFUSE: &str = "refuse";

/// The frozen refusal sentences, quoted verbatim.
const REFUSAL_RECORDING: &str = concat!(
    "Didn't find a device with valid settings or access ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "permissions are wrong.\n\n",
    "Please check the Configure Television window."
);
const REFUSAL_NO_TUNER: &str = concat!(
    "No connected DVB television tuner is available. ",
    "Check the USB device, its driver, and Television \u{2192} ",
    "Receiver / tuner diagnostics."
);
const REFUSAL_SOURCE_MISMATCH: &str = concat!(
    "This TV channel uses the source '%1', but no ",
    "connected DVB tuner has that exact source ",
    "name. Configured sources: %2.\n\n",
    "Open Television \u{2192} Configure Television and ",
    "match the DVB-T2 source Name used by the ",
    "saved channel, or rescan the service."
);
const REFUSAL_NOT_ACQUIRED: &str = concat!(
    "The DVB tuner was detected and its channel source ",
    "matches, but the tuner could not be acquired ",
    "after a short retry. Check whether another TV ",
    "program, a scan, or a driver operation is holding ",
    "the frontend.\n\n",
    "Run tihulu-media-center --diagnose-tuner. ",
    "No tuner reset or channel settings were performed."
);

/// The frozen diagnostic notes, verbatim.
const RETUNE_PENDING_NOTE: &str = concat!(
    "TIHULU DVB channel retune pending: source='%s', ",
    "attempt %d/2; waiting for the previous frontend ",
    "release."
);
const UNUSABLE_FRONTEND_NOTE: &str = concat!(
    "TIHULU no usable DVB frontend: requested channel ",
    "source='%s'; connected receivers=%d; ",
    "configured channel sources='%s'; source matches ",
    "connected tuner=%d; attempts=%d. ",
    "Inspect Configure Television and run ",
    "--diagnose-tuner."
);

/// The frozen refusal branch identifiers, in the frozen branch order.
const BRANCH_RECORDING: &str = "recording";
const BRANCH_NO_TUNER: &str = "no_tuner";
const BRANCH_SOURCE_MISMATCH: &str = "source_mismatch";
const BRANCH_NOT_ACQUIRED: &str = "not_acquired";

/// The frozen socket-name pattern, verbatim including `\Z`.
/// In Python regex, \Z matches end of string. In Rust regex, use ^...$ for full match.
const SOCKET_NAME_PATTERN: &str = r"^tihulu-dvb-([0-9]{1,10})\.sock$";

/// The frozen marker payload pattern, verbatim on bytes.
/// In Python regex, \Z matches end of string. In Rust regex, use $ for end of string.
const TUNE_MARKER_PATTERN: &str = r"([0-9]{1,19}) ([0-9]{1,5}) ([0-9]{1,5})\n?$";

/// The frozen marker naming halves and the frozen byte bounds.
#[allow(dead_code)]
const SOCKET_NAME_PREFIX: &str = "tihulu-dvb-";
#[allow(dead_code)]
const SOCKET_NAME_SUFFIX: &str = ".sock";
const MARKER_NAME_PREFIX: &str = "tihulu-tv-tune-";
const MARKER_NAME_SUFFIX: &str = ".txt";

/// The frozen refusal sizes.
const MARKER_MAX_BYTES: i64 = 80;
#[allow(dead_code)]
const MARKER_READ_LIMIT: i64 = 81;

/// The frozen id bounds.
const OWNER_EPOCH_MIN: i64 = 1;
const SERVICE_ID_MAX: i64 = 65535;
const TRANSPORT_STREAM_ID_MAX: i64 = 65535;

/// The frozen request bound and the frozen loopback port window.
const TV_SOURCE_URL_MAX_CHARS: i64 = 600;
const LOOPBACK_HOST: &str = "127.0.0.1";
const LOOPBACK_PORT_MIN: i64 = 1024;
const LOOPBACK_PORT_MAX: i64 = 65535;
const TV_STREAM_PATH_PREFIX: &str = "/stream/";

/// The frozen channel-configuration bounds.
const CHANNEL_CONFIG_VERSION: i64 = 1;
const MAX_CHANNELS: usize = 64;
#[allow(dead_code)]
const CHANNEL_FILE_MAX_BYTES: i64 = 24000;
const CHANNEL_KEY_PATTERN: &str = r"^[a-z0-9_-]{1,32}$";
const CHANNEL_NAME_MAX_CHARS: usize = 100;
const CHANNEL_SOURCE_STATUS: &str = "operator_configured_not_rf_verified";

/// The frozen refusal sentences, verbatim.
const TV_SOURCE_LONG_REFUSAL: &str = "TV source URL too long or missing";
const TV_SOURCE_LOOPBACK_REFUSAL: &str =
    concat!("TV source must be loopback HTTP without ", "credentials");
const TV_SOURCE_PORT_REFUSAL: &str = "TV source port must be explicit, unprivileged";
const TV_SOURCE_PATH_REFUSAL: &str = "TV stream path must be /stream/<known channel>";
const TV_SOURCE_CHARS_REFUSAL: &str = concat!(
    "TV source URL queries and control characters ",
    "are disabled"
);

/// The frozen availability reasons, verbatim.
const AVAILABILITY_NO_CHANNELS: &str = "No authorized upstream TV channel stream configured";
const AVAILABILITY_NO_FFMPEG: &str = "ffmpeg missing";
const AVAILABILITY_ALREADY_ACTIVE: &str = "TV stream already active";
const AVAILABILITY_READY: &str = concat!(
    "Configured upstream MPEG-TS relay available (not a ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "DVB tuner lock)"
);

/// The frozen owner-authorization refusal and the frozen unknown channel refusal.
const UPSTREAM_LEASE_REFUSAL: &str = "User must confirm dedicated upstream TV tuner lease";
const UNKNOWN_CHANNEL_REFUSAL: &str = "Unknown configured TV channel";

/// The frozen flag-type refusal.
const TV_FLAGS_REFUSAL: &str = "TV flags must be Boolean";

/// The frozen state-level source-status statements.
#[allow(dead_code)]
const STATE_NO_SOURCE: &str = "no source configured";
#[allow(dead_code)]
const STATE_NOT_DVB_VERIFIED: &str = "operator_configured_upstream_stream_not_dvb_verified";

/// The frozen capability statements, quoted verbatim.
#[allow(dead_code)]
const REAL_TV_NOTE: &str = concat!(
    "**Real TV:** upstream Kaffeine owns USB DVB device, ",
    "discovery/scanning, EPG, favorites, DVR/timeshift, ",
    "built-in Teletext and existing libVLC player. The user's ",
    "Kaffeine scan results, not new synthetic channel ",
    "catalogs, are the starting point."
);
#[allow(dead_code)]
const SAME_TUNER_NOTE: &str = concat!(
    "No second frontend open, scan or PID filter; slow AI ",
    "consumers drop their own copies and cannot block ",
    "ordinary TV playback."
);
#[allow(dead_code)]
const NO_SECOND_FRONTEND_NOTE: &str =
    concat!("No caption process ever opens or takes the DVB ", "tuner.");
#[allow(dead_code)]
const SCAN_ENGINE_NOTE: &str = concat!(
    "Use Kaffeine's OWN DVB scan engine; absolutely no ",
    "w_scan_cpp, dvbv5-scan background child, or second ",
    "frontend ownership. These multiplexes were physically ",
    "detected on the original local setup. The user opts ",
    "into this targeted source from native Configure ",
    "Television."
);
#[allow(dead_code)]
const RETUNE_SETTLE_NOTE: &str = concat!(
    "A channel switch may release the old DVB frontend ",
    "and immediately reacquire it for a different ",
    "multiplex. Allow the USB/backend release to ",
    "settle, but NEVER retry a nonconfigured source ",
    "or steal a tuner from recordings. The guard is ",
    "scoped to the selected channel generation."
);
#[allow(dead_code)]
const MARKER_NOT_A_COMMAND_NOTE: &str = concat!(
    "One-way notification of the DVB owner's ",
    "selected channel. It is an atomic, private ",
    "runtime marker, NOT a tuner command or second ",
    "receiver. The captions panel can invalidate ",
    "old-PID work immediately, even before a new ",
    "multiplex supplies its next PAT packet."
);
#[allow(dead_code)]
const VERIFICATION_NOTE: &str = concat!(
    "Passing CI does not prove successful physical channel ",
    "retuning or accurate audio/video PTS on the user's ",
    "Pop!_OS / Hauppauge DVB-T2 receiver."
);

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
        Value::Object(o) if o.len() == 1 => match o.keys().next().map(String::as_str) {
            Some("$bytes") => "bytes",
            Some("$tuple") => "tuple",
            Some("$set") => "set",
            Some("$int") => "int",
            Some("$float" | "$num") => "float",
            Some("$path") => "PosixPath",
            Some("$utf16" | "$codepoints") => "str",
            Some("$undefined") => "NoneType",
            Some("$object") => o["$object"].as_str().unwrap_or("object"),
            _ => "dict",
        }
        .to_string(),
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
        Value::Object(_) if recorder_container_empty(v).is_some() => Python::attach(|py| {
            crate::pyconv::to_py(py, v)
                .and_then(|value| Ok(value.bind(py).str()?.to_string_lossy().into_owned()))
                .unwrap_or_else(|e| e.to_string())
        }),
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
fn py_eq(a: &Value, b: &Value) -> bool {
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

/// Python `<=` on plain JSON values: a <= b is equivalent to a < b or a == b.
fn py_le(a: &Value, b: &Value) -> Result<bool, String> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Ok(x <= y);
    }
    match (a, b) {
        (Value::String(x), Value::String(y)) => Ok(x <= y),
        (Value::Array(x), Value::Array(y)) => {
            for (xa, ya) in x.iter().zip(y.iter()) {
                if !py_eq(xa, ya) {
                    return py_lt(xa, ya);
                }
            }
            Ok(x.len() <= y.len())
        }
        _ => Err(py_cmp_error("<=", a, b)),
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
fn py_iter(items: &Value) -> Result<Vec<Value>, String> {
    match items {
        Value::Array(rows) => Ok(rows.clone()),
        Value::String(s) => Ok(s.chars().map(|c| json!(c.to_string())).collect()),
        Value::Object(_) if recorder_container_empty(items).is_some() => Python::attach(|py| {
            let decoded = crate::pyconv::to_py(py, items).map_err(|e| e.to_string())?;
            decoded
                .bind(py)
                .try_iter()
                .map_err(|e| e.to_string())?
                .map(|item| crate::pyconv::from_py(&item.map_err(|e| e.to_string())?))
                .collect()
        }),
        Value::Object(o) if type_name(items) == "dict" => {
            Ok(o.keys().map(|k| json!(k.clone())).collect())
        }
        other => Err(format!(
            "TypeError: '{}' object is not iterable",
            type_name(other)
        )),
    }
}

/// Python `bool(x)` for a value: the same as truthy.
fn py_bool(v: &Value) -> bool {
    truthy(v)
}

/// Convert a value to string using Python's str() semantics.
fn to_str(v: &Value) -> String {
    py_str(v)
}

/// Convert a value to int using Python's int() semantics (truncates toward zero).
fn to_int(v: &Value) -> Result<i64, String> {
    match v {
        Value::Bool(b) => Ok(i64::from(*b)),
        Value::Number(n) if !n.is_f64() => n.as_i64().ok_or_else(|| "OverflowError".to_string()),
        Value::Number(n) => Ok(n.as_f64().unwrap_or(0.0).trunc() as i64),
        Value::String(s) => s.trim().parse::<i64>().map_err(|_| {
            format!(
                "ValueError: invalid literal for int() with base 10: '{}'",
                s
            )
        }),
        value if type_name(value) == "bytes" => Python::attach(|py| {
            let bytes = crate::pyconv::to_py(py, value)?;
            py.import("builtins")?
                .getattr("int")?
                .call1((bytes,))?
                .extract::<i64>()
        })
        .map_err(|e| e.to_string()),
        Value::Object(o) if o.len() == 1 && o.get("$int").is_some() => o
            .get("$int")
            .and_then(|v| v.as_str())
            .and_then(|s| s.parse::<i64>().ok())
            .ok_or_else(|| "ValueError".to_string()),
        other => Err(format!(
            "TypeError: int() argument must be a string, a bytes-like object or a real number, not '{}'",
            type_name(other)
        )),
    }
}

/// Python `isinstance(x, bool)` exact check.
fn is_bool(v: &Value) -> bool {
    matches!(v, Value::Bool(_))
}

/// The recorder's marker key of a value that stands for one, if any: a
/// one-key mapping whose key is not a marker is a plain dict with that key,
/// so only a `$`-key counts.
fn marker_key(v: &Value) -> Option<&str> {
    match v {
        Value::Object(o) if o.len() == 1 => o.keys().next().map(String::as_str),
        _ => None,
    }
}

/// Python `isinstance(x, dict)`: a plain mapping, or the recorder's `$dict`
/// marker for a mapping whose keys are not all strings. Every other marker
/// stands for a Python value that is NOT a mapping (bytes, tuple, set, str,
/// a number, a path, an instance), and the frozen surface never reads one of
/// those as a dict.
fn is_dict(v: &Value) -> bool {
    match v {
        Value::Object(_) => match marker_key(v) {
            Some(key) => !key.starts_with('$') || key == "$dict",
            None => true,
        },
        _ => false,
    }
}

/// The entries of a mapping, in the order Python iterates them. The recorder
/// writes a mapping whose keys are not all strings as its `$dict` pairs.
fn dict_entries(v: &Value) -> Vec<(Value, Value)> {
    match v {
        Value::Object(o) => match marker_key(v) {
            Some("$dict") => o
                .get("$dict")
                .and_then(Value::as_array)
                .map(|pairs| {
                    pairs
                        .iter()
                        .filter_map(|pair| match pair.as_array().map(Vec::as_slice) {
                            Some([key, value]) => Some((key.clone(), value.clone())),
                            _ => None,
                        })
                        .collect()
                })
                .unwrap_or_default(),
            _ => o
                .iter()
                .map(|(key, value)| (json!(key.clone()), value.clone()))
                .collect(),
        },
        _ => Vec::new(),
    }
}

/// Python `row.get(key)`: a mapping answers the key's value, and every other
/// type raises the interpreter's `AttributeError`, spelled with the value's
/// own Python type name — the frozen surface never guesses a mapping.
fn py_get(row: &Value, key: &str) -> Result<Option<Value>, String> {
    match row {
        Value::Object(_) => match marker_key(row) {
            // A recorder marker stands for a Python value that is not a
            // mapping (bytes, tuple, set, str, a number, a path...), so its
            // `.get` is the interpreter's refusal, by its own type.
            Some(marker) if marker.starts_with('$') && marker != "$dict" => Err(format!(
                "AttributeError: '{}' object has no attribute 'get'",
                type_name(row)
            )),
            _ => Ok(dict_entries(row)
                .into_iter()
                .find(|(k, _)| k.as_str() == Some(key))
                .map(|(_, value)| value)),
        },
        other => Err(format!(
            "AttributeError: '{}' object has no attribute 'get'",
            type_name(other)
        )),
    }
}

/// The frozen keyword-only parameter names of `marker_read_allowed`, in the
/// frozen signature order: the order the interpreter lists them in when it
/// reports the missing ones.
const MARKER_READ_PARAMS: [&str; 5] = [
    "regular_file",
    "symlink",
    "owner_uid",
    "expected_uid",
    "size",
];

/// Python's `marker_read_allowed(**file_facts)` binding, spelled as the
/// interpreter spells each refusal, in the interpreter's own order:
/// 1. the value after `**` must be a mapping;
/// 2. its keys must be strings;
/// 3. an unexpected keyword is refused before a missing one;
/// 4. a missing keyword-only argument is listed in signature order.
fn unpack_marker_read_allowed(facts: &Value) -> Result<Vec<Value>, String> {
    if !is_dict(facts) {
        return Err(format!(
            "TypeError: tv_tune.marker_read_allowed() argument after ** must be a mapping, not {}",
            type_name(facts)
        ));
    }
    let entries = dict_entries(facts);
    if entries
        .iter()
        .any(|(key, _)| !matches!(key, Value::String(_)))
    {
        return Err("TypeError: keywords must be strings".to_string());
    }
    let mut bound: Vec<Option<Value>> = vec![None; MARKER_READ_PARAMS.len()];
    for (key, value) in entries {
        // INFALLIBLE: every key is a String: checked just above
        let key = key.as_str().expect("string key checked");
        match MARKER_READ_PARAMS.iter().position(|param| *param == key) {
            Some(index) => bound[index] = Some(value),
            None => {
                return Err(format!(
                    "TypeError: marker_read_allowed() got an unexpected keyword argument '{}'",
                    key
                ));
            }
        }
    }
    let missing: Vec<&str> = MARKER_READ_PARAMS
        .iter()
        .enumerate()
        .filter(|(index, _)| bound[*index].is_none())
        .map(|(_, name)| *name)
        .collect();
    if !missing.is_empty() {
        return Err(format!(
            "TypeError: marker_read_allowed() missing {} required keyword-only argument{}: {}",
            missing.len(),
            if missing.len() == 1 { "" } else { "s" },
            crate::listed_names(&missing)
        ));
    }
    Ok(bound.into_iter().flatten().collect())
}

// ---------------------------------------------------------------------------
// Placeholder rendering (ported from tv_tune.py)
// ---------------------------------------------------------------------------

/// The frozen `QString::arg(...)` argument chain, in effect.
fn render_placeholders(template: &Value, values: &[Value]) -> Result<String, String> {
    let mut rendered = py_str(template);
    for (index, value) in values.iter().enumerate() {
        let placeholder = format!("%{}", index + 1);
        rendered = rendered.replace(&placeholder, &py_str(value));
    }
    Ok(rendered)
}

/// The frozen `qCWarning`/`qPrintable` substitution, in effect.
fn render_diagnostic(template: &Value, values: &[Value]) -> Result<String, String> {
    let mut rendered = py_str(template);
    for value in values {
        let found = [(rendered.find("%s"), "%s"), (rendered.find("%d"), "%d")];
        let found: Vec<_> = found.into_iter().filter(|(pos, _)| pos.is_some()).collect();
        if found.is_empty() {
            break;
        }
        // Safe because found is non-empty and all positions are Some
        // INFALLIBLE: found is non-empty (checked above) and all positions are Some (filtered)
        let (pos_opt, spec) = found
            .into_iter()
            .min_by_key(|(pos, _)| *pos)
            .expect("non-empty"); // INFALLIBLE: found is non-empty (checked above)
        // INFALLIBLE: pos_opt is Some because we filtered for Some positions
        let pos = pos_opt.expect("filtered for Some"); // INFALLIBLE: pos_opt is Some (filtered)
        rendered = rendered[..pos].to_string() + &py_str(value) + &rendered[pos + spec.len()..];
    }
    Ok(rendered)
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `scan_source_list` (`tv_tune.py:352`).
pub fn scan_source_list(sources: Value, source_type: Value) -> Result<Value, String> {
    // The frozen `list(source) for source in sources`
    let items = py_iter(&sources)?;
    let listed: Vec<Value> = items.into_iter().map(|v| json!(to_str(&v))).collect();
    if py_eq(&source_type, &json!(SOURCE_TYPE_T2)) {
        let mut result = vec![json!(TARGETED_SCAN_SOURCE)];
        result.extend(listed);
        Ok(json!(result))
    } else {
        Ok(json!(listed))
    }
}

/// Port of `is_targeted_scan_source` (`tv_tune.py:368`).
pub fn is_targeted_scan_source(source_name: Value) -> Result<Value, String> {
    Ok(json!(py_eq(&source_name, &json!(TARGETED_SCAN_SOURCE))))
}

/// Port of `t2_transponder_properties` (`tv_tune.py:378`).
pub fn t2_transponder_properties(frequency_hz: Value) -> Result<Value, String> {
    let freq = to_int(&frequency_hz)?;
    Ok(obj(vec![
        ("frequency", json!(freq)),
        ("bandwidth", json!(T2_BANDWIDTH)),
        ("modulation", json!(T2_MODULATION)),
        ("fec_rate_high", json!(T2_FEC_RATE_HIGH)),
        ("fec_rate_low", json!(T2_FEC_RATE_LOW)),
        ("transmission_mode", json!(T2_TRANSMISSION_MODE)),
        ("guard_interval", json!(T2_GUARD_INTERVAL)),
        ("hierarchy", json!(T2_HIERARCHY)),
        ("stream_id", json!(TESTED_PLP_STREAM_ID)),
    ]))
}

/// Port of `targeted_transponders` (`tv_tune.py:400`).
pub fn targeted_transponders() -> Result<Value, String> {
    let mut result = Vec::new();
    for &freq in &TESTED_FREQUENCIES_HZ {
        result.push(t2_transponder_properties(json!(freq))?);
    }
    Ok(json!(result))
}

/// Port of `_device_present` helper (`tv_tune.py:415`).
fn device_present(entry: &Value) -> bool {
    // The frozen `isinstance(entry, dict)` gate: a value that is not a
    // mapping has no device entry at all, and its `.get` is never read.
    if !is_dict(entry) {
        return false;
    }
    match py_get(entry, "device") {
        Ok(Some(v)) => !v.is_null(),
        _ => false,
    }
}

/// Port of `_configured_source_name` helper (`tv_tune.py:433`).
fn configured_source_name(configured: &Value) -> Option<String> {
    // A configured source is its plain name string, or an object carrying a
    // `name` key; anything else — including an empty or absent name — has no
    // usable source name.
    if type_name(configured) == "str" {
        return Some(py_str(configured));
    }
    if is_dict(configured)
        && let Ok(Some(name)) = py_get(configured, "name")
        && type_name(&name) == "str"
    {
        return Some(py_str(&name));
    }
    None
}

/// Port of `connected_frontend_count` (`tv_tune.py:422`).
pub fn connected_frontend_count(device_configs: Value) -> Result<Value, String> {
    let items = py_iter(&device_configs)?;
    let count = items.iter().filter(|entry| device_present(entry)).count();
    Ok(json!(count as i64))
}

/// Port of `usable_source_names` (`tv_tune.py:449`).
pub fn usable_source_names(device_configs: Value) -> Result<Value, String> {
    let items = py_iter(&device_configs)?;
    let mut names = Vec::new();
    for entry in items {
        if !device_present(&entry) {
            continue;
        }
        // `entry.get("configs", ())`: the frozen default is an empty tuple,
        // and only a list or a tuple is ever walked.
        let configs = py_get(&entry, "configs")?.unwrap_or_else(|| json!([]));
        let configs_iter = match &configs {
            Value::Array(a) => a.clone(),
            // A tuple iterates its items; every other type (a mapping, a set,
            // a string, a number) skips the device entirely.
            value if type_name(value) == "tuple" => py_iter(value)?,
            _ => continue,
        };
        for configured in configs_iter {
            if let Some(name) = configured_source_name(&configured)
                && !name.is_empty()
            {
                names.push(json!(name));
            }
        }
    }
    Ok(json!(names))
}

/// Port of `source_matches_connected` (`tv_tune.py:472`).
pub fn source_matches_connected(
    requested_source: Value,
    usable_names: Value,
) -> Result<Value, String> {
    let items = py_iter(&usable_names)?;
    let matches = items.iter().any(|name| py_eq(name, &requested_source));
    Ok(json!(matches))
}

/// Port of `reacquire_retry_delay_ms` (`tv_tune.py:488`).
pub fn reacquire_retry_delay_ms(attempt: Value) -> Result<Value, String> {
    let attempt_val = to_int(&attempt)?;
    Ok(json!(attempt_val * REACQUIRE_BACKOFF_MS))
}

/// Port of `retry_still_valid` (`tv_tune.py:499`).
pub fn retry_still_valid(
    captured_epoch: Value,
    current_epoch: Value,
    channel_selected: Value,
) -> Result<Value, String> {
    let epoch_eq = py_eq(&current_epoch, &captured_epoch);
    let channel_bool = py_bool(&channel_selected);
    Ok(json!(epoch_eq && channel_bool))
}

/// Port of `tune_reacquire_decision` (`tv_tune.py:512`).
pub fn tune_reacquire_decision(
    has_matching_source: Value,
    recording: Value,
    attempts_used: Value,
) -> Result<Value, String> {
    let has_match = py_bool(&has_matching_source);
    let is_recording = py_bool(&recording);

    // Python's short-circuit evaluation:
    // 1. bool(has_matching_source) - if falsy, skip rest and go to else branch
    // 2. not recording - if truthy, skip rest and go to else branch
    // 3. attempts_used < MAX_REACQUIRE_ATTEMPTS - only evaluated if above are true
    // 4. int(attempts_used) - called in both branches

    if has_match && !is_recording {
        // Only now do the comparison (may throw TypeError)
        let cmp_result = py_lt(&attempts_used, &json!(MAX_REACQUIRE_ATTEMPTS))?;
        if cmp_result {
            // Then int() conversion (may throw TypeError/ValueError)
            let attempts = to_int(&attempts_used)?;
            let attempt = attempts + 1;
            let delay = attempt * REACQUIRE_BACKOFF_MS;
            Ok(json!({"$tuple": [json!(OUTCOME_RETRY), json!(attempt), json!(delay)]}))
        } else {
            // Comparison succeeded but was false - still need int() for else branch
            let attempts = to_int(&attempts_used)?;
            Ok(json!({"$tuple": [json!(OUTCOME_REFUSE), json!(attempts), json!(0)]}))
        }
    } else {
        // Short-circuited - comparison never evaluated, but int() still called
        let attempts = to_int(&attempts_used)?;
        Ok(json!({"$tuple": [json!(OUTCOME_REFUSE), json!(attempts), json!(0)]}))
    }
}

/// Port of `frontend_refusal_branch` (`tv_tune.py:539`).
pub fn frontend_refusal_branch(
    recording: Value,
    connected_frontends: Value,
    has_matching_source: Value,
) -> Result<Value, String> {
    let is_recording = py_bool(&recording);
    // Python's == with int never throws - it returns False for incompatible types
    let frontends_zero = py_eq(&connected_frontends, &json!(0));
    let has_match = py_bool(&has_matching_source);

    if is_recording {
        Ok(json!(BRANCH_RECORDING))
    } else if frontends_zero {
        Ok(json!(BRANCH_NO_TUNER))
    } else if !has_match {
        Ok(json!(BRANCH_SOURCE_MISMATCH))
    } else {
        Ok(json!(BRANCH_NOT_ACQUIRED))
    }
}

/// Port of `frontend_refusal_message` (`tv_tune.py:560`).
pub fn frontend_refusal_message(
    recording: Value,
    connected_frontends: Value,
    has_matching_source: Value,
    requested_source: Option<Value>,
    usable_names: Value, // Raw Value to distinguish explicit null from default
) -> Result<Value, String> {
    let branch = frontend_refusal_branch(recording, connected_frontends, has_matching_source)?;
    let branch_str = branch.as_str().unwrap_or("");

    if branch_str == BRANCH_RECORDING {
        Ok(json!(REFUSAL_RECORDING))
    } else if branch_str == BRANCH_NO_TUNER {
        Ok(json!(REFUSAL_NO_TUNER))
    } else if branch_str == BRANCH_SOURCE_MISMATCH {
        let req = requested_source.unwrap_or(Value::Null);
        // If usable_names is Value::Null (explicitly null), py_iter will throw TypeError
        // If usable_names is array (default or explicit), iterate normally
        let names_list = py_iter(&usable_names)?
            .iter()
            .map(to_str)
            .collect::<Vec<_>>()
            .join(", ");
        let template = Value::String(REFUSAL_SOURCE_MISMATCH.to_string());
        let values = vec![req, json!(names_list)];
        let rendered = render_placeholders(&template, &values)?;
        Ok(json!(rendered))
    } else {
        Ok(json!(REFUSAL_NOT_ACQUIRED))
    }
}

/// Port of `retune_pending_note` (`tv_tune.py:583`).
pub fn retune_pending_note(requested_source: Value, attempt: Value) -> Result<Value, String> {
    let template = Value::String(RETUNE_PENDING_NOTE.to_string());
    let attempt_val = to_int(&attempt)?; // Propagate TypeError/ValueError
    let values = vec![json!(to_str(&requested_source)), json!(attempt_val)];
    let rendered = render_diagnostic(&template, &values)?;
    Ok(json!(rendered))
}

/// Port of `unusable_frontend_note` (`tv_tune.py:593`).
pub fn unusable_frontend_note(
    requested_source: Value,
    connected_frontends: Value,
    usable_names: Value,
    has_matching_source: Value,
    attempts_used: Value,
) -> Result<Value, String> {
    let template = Value::String(UNUSABLE_FRONTEND_NOTE.to_string());
    // Python evaluates arguments left-to-right:
    // 1. str(requested_source)
    // 2. int(connected_frontends) - throws TypeError for None, etc.
    // 3. ", ".join(str(name) for name in usable_names) - throws TypeError for non-iterable
    // 4. int(bool(has_matching_source))
    // 5. int(attempts_used)
    let req_str = to_str(&requested_source);
    let connected = to_int(&connected_frontends)?; // This throws before usable_names iteration
    let names_list = py_iter(&usable_names)?
        .iter()
        .map(to_str)
        .collect::<Vec<_>>()
        .join(", ");
    let has_match = if py_bool(&has_matching_source) { 1 } else { 0 };
    let attempts = to_int(&attempts_used)?;
    let values = vec![
        json!(req_str),
        json!(connected),
        json!(names_list),
        json!(has_match),
        json!(attempts),
    ];
    let rendered = render_diagnostic(&template, &values)?;
    Ok(json!(rendered))
}

/// Port of `socket_owner_pid` (`tv_tune.py:614`).
pub fn socket_owner_pid(socket_name: Value) -> Result<Value, String> {
    let name_str = match &socket_name {
        Value::String(s) => s.clone(),
        _ => return Ok(Value::Null),
    };
    // Use regex to match the pattern
    let re = regex::Regex::new(SOCKET_NAME_PATTERN).map_err(|e| e.to_string())?;
    if let Some(caps) = re.captures(&name_str)
        && let Some(pid) = caps.get(1)
    {
        return Ok(json!(pid.as_str()));
    }
    Ok(Value::Null)
}

/// Port of `marker_name_for_socket` (`tv_tune.py:629`).
pub fn marker_name_for_socket(
    socket_path: Value,
    absolute_path: Option<Value>,
) -> Result<Value, String> {
    // Try to extract the path name - handle string, $path marker
    let path_str = match &socket_path {
        Value::String(s) => s.clone(),
        Value::Object(o) if o.len() == 1 && o.get("$path").is_some() => {
            // Handle $path marker
            let inner = o.get("$path").unwrap();
            match inner {
                Value::String(s) => s.clone(),
                Value::Object(inner_o) if inner_o.len() == 1 && inner_o.get("$bytes").is_some() => {
                    // Non-UTF8 path - convert bytes to string (lossy)
                    let bytes: Vec<u8> = inner_o
                        .get("$bytes")
                        .unwrap()
                        .as_array()
                        .unwrap()
                        .iter()
                        .filter_map(|v| v.as_u64().map(|b| b as u8))
                        .collect();
                    String::from_utf8_lossy(&bytes).to_string()
                }
                _ => return Ok(Value::Null),
            }
        }
        _ => return Ok(Value::Null),
    };

    // Get the filename (last component)
    let name = std::path::Path::new(&path_str)
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("");

    let owner = socket_owner_pid(json!(name))?;
    if owner.is_null() {
        return Ok(Value::Null);
    }

    let is_absolute = match absolute_path {
        Some(v) => py_bool(&v),
        None => std::path::Path::new(&path_str).is_absolute(),
    };

    if !is_absolute {
        return Ok(Value::Null);
    }

    let owner_str = owner.as_str().unwrap_or("");
    Ok(json!(format!(
        "{}{}{}",
        MARKER_NAME_PREFIX, owner_str, MARKER_NAME_SUFFIX
    )))
}

/// Port of `marker_read_allowed` (`tv_tune.py:656`).
pub fn marker_read_allowed(
    regular_file: Value,
    symlink: Value,
    owner_uid: Value,
    expected_uid: Value,
    size: Value,
) -> Result<Value, String> {
    let regular = py_bool(&regular_file);
    let is_symlink = py_bool(&symlink);

    if !regular {
        return Ok(json!(false));
    }
    if is_symlink {
        return Ok(json!(false));
    }
    // Python's != for incompatible types returns True (not TypeError)
    if !py_eq(&owner_uid, &expected_uid) {
        return Ok(json!(false));
    }
    // Python's <= throws TypeError for incompatible types
    let max_bytes = json!(MARKER_MAX_BYTES);
    let le_result = py_le(&size, &max_bytes)?;
    Ok(json!(le_result))
}

/// Port of `tune_marker_identity` (`tv_tune.py:676`).
pub fn tune_marker_identity(raw: Value) -> Result<Value, String> {
    // The frozen `isinstance(raw, (bytes, bytearray))` gate: a str, a list or
    // any other type is refused before the grammar is read, never coerced.
    let bytes: Vec<u8> = match &raw {
        Value::Object(o) if o.len() == 1 && o.get("$bytes").is_some() => {
            let inner = o.get("$bytes").unwrap();
            if let Value::Array(arr) = inner {
                let mut result = Vec::new();
                for item in arr {
                    if let Some(n) = item.as_u64() {
                        result.push(n as u8);
                    } else {
                        return Ok(Value::Null);
                    }
                }
                result
            } else {
                return Ok(Value::Null);
            }
        }
        _ => return Ok(Value::Null),
    };

    let text = std::str::from_utf8(&bytes).map_err(|_| "invalid utf-8".to_string())?;
    let re = regex::Regex::new(TUNE_MARKER_PATTERN).map_err(|e| e.to_string())?;

    if let Some(caps) = re.captures(text) {
        // Ensure the match covers the entire string (Python's fullmatch behavior)
        let m = caps.get(0).unwrap();
        if m.start() != 0 || m.end() != text.len() {
            return Ok(Value::Null);
        }
        let epoch = caps
            .get(1)
            .and_then(|m| m.as_str().parse::<i64>().ok())
            .unwrap_or(0);
        let service = caps
            .get(2)
            .and_then(|m| m.as_str().parse::<i64>().ok())
            .unwrap_or(0);
        let multiplex = caps
            .get(3)
            .and_then(|m| m.as_str().parse::<i64>().ok())
            .unwrap_or(0);

        if epoch < OWNER_EPOCH_MIN
            || service > SERVICE_ID_MAX
            || multiplex > TRANSPORT_STREAM_ID_MAX
            || (service == 0 && multiplex != 0)
        {
            return Ok(Value::Null);
        }

        // Return a $tuple marker like Python's tuple
        return Ok(json!({"$tuple": [json!(epoch), json!(service), json!(multiplex)]}));
    }

    Ok(Value::Null)
}

/// Port of `observe_owner_marker` (`tv_tune.py:701`).
pub fn observe_owner_marker(
    socket_path: Value,
    marker_bytes: Value,
    absolute_path: Option<Value>,
    file_facts: Option<Value>,
) -> Result<Value, String> {
    let name = marker_name_for_socket(socket_path, absolute_path)?;
    if name.is_null() {
        return Ok(Value::Null);
    }

    if let Some(facts) = file_facts.filter(|value| !value.is_null()) {
        // The frozen `marker_read_allowed(**file_facts)`: the interpreter's
        // own `**` binding decides, and it answers the missing-required and
        // unexpected-keyword refusals itself rather than a default.
        let bound = unpack_marker_read_allowed(&facts)?;
        let allowed = marker_read_allowed(
            bound[0].clone(),
            bound[1].clone(),
            bound[2].clone(),
            bound[3].clone(),
            bound[4].clone(),
        )?;
        if !py_bool(&allowed) {
            return Ok(Value::Null);
        }
    }

    tune_marker_identity(marker_bytes)
}

/// Port of `local_tv_url_allowed` (`tv_tune.py:733`).
pub fn local_tv_url_allowed(value: Value) -> Result<Value, String> {
    let url_str = match &value {
        Value::String(s) => s.clone(),
        _ => return Err(TV_SOURCE_LONG_REFUSAL.to_string()),
    };

    if url_str.len() as i64 > TV_SOURCE_URL_MAX_CHARS {
        return Err(TV_SOURCE_LONG_REFUSAL.to_string());
    }

    // Parse URL using url crate logic (simplified)
    let (scheme, rest) = match url_str.split_once("://") {
        Some((s, r)) => (s.to_lowercase(), r),
        None => return Err(TV_SOURCE_LOOPBACK_REFUSAL.to_string()),
    };

    if scheme != "http" {
        return Err(TV_SOURCE_LOOPBACK_REFUSAL.to_string());
    }

    // Split host:port/path
    let (host_port, path) = match rest.split_once('/') {
        Some((h, p)) => (h, format!("/{}", p)),
        None => (rest, "/".to_string()),
    };

    // Check for credentials and fragment
    if host_port.contains('@') || url_str.contains('#') {
        return Err(TV_SOURCE_LOOPBACK_REFUSAL.to_string());
    }

    let (host, port_str) = match host_port.split_once(':') {
        Some((h, p)) => (h, p),
        None => return Err(TV_SOURCE_PORT_REFUSAL.to_string()),
    };

    if host != LOOPBACK_HOST {
        return Err(TV_SOURCE_LOOPBACK_REFUSAL.to_string());
    }

    // Empty port (e.g., "http://127.0.0.1:/stream/news") is not allowed
    if port_str.is_empty() {
        return Err(TV_SOURCE_PORT_REFUSAL.to_string());
    }

    // Match Python's urllib.parse error messages for port
    let port = match port_str.parse::<i64>() {
        Ok(p) => p,
        Err(_) => {
            return Err(format!(
                "ValueError: Port could not be cast to integer value as '{}'",
                port_str
            ));
        }
    };
    if port > LOOPBACK_PORT_MAX {
        // Python's urllib.parse raises this for port > 65535
        return Err("ValueError: Port out of range 0-65535".to_string());
    }
    if port < LOOPBACK_PORT_MIN {
        // Privileged ports (< 1024) use the generic refusal
        return Err(TV_SOURCE_PORT_REFUSAL.to_string());
    }

    if !path.starts_with(TV_STREAM_PATH_PREFIX) || path == TV_STREAM_PATH_PREFIX {
        return Err(TV_SOURCE_PATH_REFUSAL.to_string());
    }

    if url_str.contains('?') {
        return Err(TV_SOURCE_CHARS_REFUSAL.to_string());
    }

    // Check for control characters (ord < 33 or > 126)
    for ch in url_str.chars() {
        let code = ch as u32;
        if !(33..=126).contains(&code) {
            return Err(TV_SOURCE_CHARS_REFUSAL.to_string());
        }
    }

    Ok(json!(url_str))
}

/// Port of `channel_entries_allowed` (`tv_tune.py:761`).
pub fn channel_entries_allowed(payload: Value) -> Result<Value, String> {
    // The frozen payload gate: a version-1 object whose `channels` member is
    // a LIST. Anything else is unconfigured, and a non-mapping payload is
    // never read as one.
    if !is_dict(&payload) {
        return Ok(json!([]));
    }
    let version = py_get(&payload, "version")?.unwrap_or(Value::Null);
    if !py_eq(&version, &json!(CHANNEL_CONFIG_VERSION)) {
        return Ok(json!([]));
    }
    let channels = py_get(&payload, "channels")?.unwrap_or(Value::Null);
    let Value::Array(channel_list) = channels else {
        return Ok(json!([]));
    };

    let mut result = Vec::new();
    let mut identifiers = std::collections::HashSet::new();
    let key_re = regex::Regex::new(CHANNEL_KEY_PATTERN).map_err(|e| e.to_string())?;

    for item in channel_list.into_iter().take(MAX_CHANNELS) {
        if !is_dict(&item) {
            continue;
        }

        let key = py_get(&item, "id")?.unwrap_or(Value::Null);
        let name = py_get(&item, "name")?.unwrap_or(Value::Null);

        // Validate URL first (frozen order matters)
        let url_valid = match local_tv_url_allowed(py_get(&item, "url")?.unwrap_or(Value::Null)) {
            Ok(v) => v,
            Err(_) => continue,
        };

        // Validate key
        let key_str = match &key {
            Value::String(s) => s.clone(),
            _ => continue,
        };

        if !key_re.is_match(&key_str) {
            continue;
        }

        if identifiers.contains(&key_str) {
            continue;
        }

        // Validate name
        let name_str = match &name {
            Value::String(s) => s.trim(),
            _ => continue,
        };

        if name_str.is_empty() {
            continue;
        }

        identifiers.insert(key_str.clone());

        let truncated_name = name_str
            .chars()
            .take(CHANNEL_NAME_MAX_CHARS)
            .collect::<String>();

        result.push(obj(vec![
            ("id", json!(key_str)),
            ("name", json!(truncated_name)),
            ("url", url_valid),
            ("source_status", json!(CHANNEL_SOURCE_STATUS)),
        ]));
    }

    Ok(json!(result))
}

/// Port of `tv_relay_availability` (`tv_tune.py:802`).
pub fn tv_relay_availability(
    channels: Value,
    ffmpeg_available: Value,
    active: Value,
) -> Result<Value, String> {
    let has_channels = py_bool(&channels);
    let has_ffmpeg = py_bool(&ffmpeg_available);
    let is_active = py_bool(&active);

    if !has_channels {
        return Ok(obj(vec![
            ("ready", json!(false)),
            ("reason", json!(AVAILABILITY_NO_CHANNELS)),
        ]));
    }

    if !has_ffmpeg {
        return Ok(obj(vec![
            ("ready", json!(false)),
            ("reason", json!(AVAILABILITY_NO_FFMPEG)),
        ]));
    }

    if is_active {
        return Ok(obj(vec![
            ("ready", json!(false)),
            ("reason", json!(AVAILABILITY_ALREADY_ACTIVE)),
        ]));
    }

    Ok(obj(vec![
        ("ready", json!(true)),
        ("reason", json!(AVAILABILITY_READY)),
    ]))
}

/// Port of `requires_boolean_flags` (`tv_tune.py:820`).
pub fn requires_boolean_flags(
    record: Value,
    subtitles: Value,
    upstream_authorized: Value,
) -> Result<Value, String> {
    if !is_bool(&record) || !is_bool(&subtitles) || !is_bool(&upstream_authorized) {
        return Err(TV_FLAGS_REFUSAL.to_string());
    }
    Ok(json!(true))
}

/// Port of `require_upstream_lease` (`tv_tune.py:845`).
pub fn require_upstream_lease(upstream_authorized: Value) -> Result<Value, String> {
    if !py_bool(&upstream_authorized) {
        // Use the full module path so the error mapper finds the exception class
        return Err(format!(
            "tv_tune.UpstreamLeaseRefused: {}",
            UPSTREAM_LEASE_REFUSAL
        ));
    }
    Ok(upstream_authorized)
}

/// Port of `selected_relay_channel` (`tv_tune.py:858`).
pub fn selected_relay_channel(channels: Value, channel_id: Value) -> Result<Value, String> {
    let channel_list = py_iter(&channels)?;

    for channel in channel_list {
        // The frozen `channel.get("id")`: a value that is not a mapping has
        // no `.get`, and the interpreter names it by its own Python type (a
        // set, bytes, a tuple, a number...), never as a dict. An absent id
        // reads as `None`, which still compares equal to a `None` channel id.
        let id = py_get(&channel, "id")?.unwrap_or(Value::Null);
        if py_eq(&id, &channel_id) {
            return Ok(channel);
        }
    }

    Err(UNKNOWN_CHANNEL_REFUSAL.to_string())
}
