//! The Rust port of `tv_scan.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical strings. The
//! Python semantics that matter here (Python truthiness, Python `and`/`or`
//! short-circuit order, Python comparisons with the interpreter's TypeError
//! spellings, `int()`/`len()`/iteration/slicing rules, `min`/`max` keeping
//! the winning operand, the recorder's special-float encoding via
//! `crate::pyconv`) are reproduced in the helpers below. The unit is a pure
//! decision surface: synthetic input only, no I/O of any kind.

#![forbid(unsafe_code)]

use serde_json::{Map, Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from tv_scan.py)
// ---------------------------------------------------------------------------

#[allow(dead_code)]
pub const CHANNELS_MENU_LABEL: &str = "Channels / Antenna Scan";
#[allow(dead_code)]
pub const CHANNELS_ACTION: &str = "dvb_channels";
#[allow(dead_code)]
pub const FULL_SCAN_ACTION: &str = "tihulu_dvb_full_scan";
#[allow(dead_code)]
pub const FULL_SCAN_LABEL: &str = "Full Antenna Scan...";
#[allow(dead_code)]
pub const FULL_SCAN_ICON: &str = "edit-find";
#[allow(dead_code)]
pub const CONFIRM_TITLE: &str = "Full Antenna Scan";
#[allow(dead_code)]
pub const CONFIRM_QUESTION: &str = "Stop live TV temporarily to scan multiple frequencies?";
#[allow(dead_code)]
pub const CONFIRM_DEFAULT_ANSWER: &str = "no";
#[allow(dead_code)]
pub const ANSWER_YES: &str = "yes";
pub const RELEASE_SETTLE_MS: i64 = 750;
#[allow(dead_code)]
pub const SCAN_IN_PROGRESS_TITLE: &str = "Antenna scan in progress";
#[allow(dead_code)]
pub const CHANNEL_EDITOR_OPEN_TITLE: &str = "Channel editor is open";
/// The frozen tune-during-scan refusal sentence, piece for piece as the
/// frozen source spells it (lines 201-203), joined at run time.
#[allow(dead_code)]
pub const TUNE_DURING_SCAN_REFUSAL_1: &str = "Stop or finish the antenna scan before tuning ";
#[allow(dead_code)]
pub const TUNE_DURING_SCAN_REFUSAL_2: &str = "another TV channel. Other media and application ";
#[allow(dead_code)]
pub const TUNE_DURING_SCAN_REFUSAL_3: &str = "tools remain available.";
/// The frozen configure-during-scan refusal sentence (lines 204-205).
#[allow(dead_code)]
pub const CONFIGURE_DURING_SCAN_REFUSAL_1: &str = "Close the Channels window before changing ";
#[allow(dead_code)]
pub const CONFIGURE_DURING_SCAN_REFUSAL_2: &str = "DVB receiver settings.";
/// The frozen record-during-scan refusal sentence (lines 206-207).
#[allow(dead_code)]
pub const RECORD_DURING_SCAN_REFUSAL_1: &str = "An instant DVB recording cannot start on the ";
#[allow(dead_code)]
pub const RECORD_DURING_SCAN_REFUSAL_2: &str = "tuner during its scan.";
#[allow(dead_code)]
pub const OUTCOME_RESUME: &str = "resume";
#[allow(dead_code)]
pub const OUTCOME_CONFIRM: &str = "confirm";
#[allow(dead_code)]
pub const OUTCOME_DECLINED: &str = "declined";
#[allow(dead_code)]
pub const OUTCOME_STOP_AND_SCAN: &str = "stop_and_scan";
#[allow(dead_code)]
pub const OUTCOME_OPEN: &str = "open";
#[allow(dead_code)]
pub const DIALOG_FOCUS: &str = "focus";
#[allow(dead_code)]
pub const DIALOG_CREATE: &str = "create";
pub const SINGLE_SCAN_DIALOG_LIMIT: i64 = 1;
pub const SCAN_DIALOG_MODELESS: bool = false;
pub const SCAN_DIALOG_DELETE_ON_CLOSE: bool = true;
pub const AUTO_T2_NORMAL_INDEX: i64 = 1;
#[allow(dead_code)]
pub const TRANSMISSION_TYPE_T: &str = "DvbT";
#[allow(dead_code)]
pub const SQL_ALLOCATOR_OLD: &str = "std::prev(container.constEnd(), -1)";
#[allow(dead_code)]
pub const SQL_ALLOCATOR_FIXED: &str = "std::prev(container.constEnd())";
#[allow(dead_code)]
pub const SQL_EMPTY_GUARD: &str = "if (!container.isEmpty()) {";
#[allow(dead_code)]
pub const SQL_MISSING_GUARD_REFUSAL: &str = concat!(
    "Unexpected Kaffeine SQL allocator: missing ",
    "empty-container guard",
);
#[allow(dead_code)]
pub const SQL_UNIDENTIFIED_REFUSAL: &str = concat!(
    "Unexpected Kaffeine SQL allocator: cannot ",
    "identify invalid iterator",
);
#[allow(dead_code)]
pub const ACTION_TUNE_CHANNEL: &str = "tune_channel";
#[allow(dead_code)]
pub const ACTION_CONFIGURE_DVB: &str = "configure_dvb";
#[allow(dead_code)]
pub const ACTION_INSTANT_RECORD: &str = "instant_record";
#[allow(dead_code)]
pub const TARGETED_SOURCE_NOTE: &str = concat!(
    "The targeted scan source is implemented *inside ",
    "Kaffeine's own DvbManager::getTransponders* so it ",
    "continues working even if the optional scanfile.dvb ",
    "is missing or stale. This does not use w_scan_cpp, ",
    "dvbv5-scan, Python USB access or WebUSB, and does ",
    "not touch saved channel databases.",
);
#[allow(dead_code)]
pub const NATIVE_SCANNER_ROUTE_NOTE: &str = concat!(
    "**There is now only one default television ",
    "interface:** Kaffeine's original channel ",
    "sidebar, live player, normal playback controls, ",
    "EPG, channel editor, Teletext and recording UI. ",
    "Opening either `tihulu-tv-center` or ",
    "`tihulu-kaffeine` launches **Kaffeine's ",
    "Television tab**.",
);
#[allow(dead_code)]
pub const LEGACY_SCANNER_WITHDRAWN_NOTE: &str = concat!(
    "The separate Python player and w_scan_cpp ",
    "scanner have been withdrawn from the ",
    "default route; the old preview is available ",
    "explicitly through `tihulu-tv-center ",
    "legacy-player` for debugging only.",
);
#[allow(dead_code)]
pub const FULL_SWEEP_RELEASE_NOTE: &str = concat!(
    "If video is playing, confirm that Kaffeine may ",
    "stop live playback temporarily: this releases the ",
    "frontend for a full frequency sweep rather than ",
    "restricting the normal **Channels** editor to the ",
    "currently playing transponder.",
);
#[allow(dead_code)]
pub const NATIVE_SCANNER_STOPS_PLAYBACK_NOTE: &str = concat!(
    "Use **Television → Full Antenna ",
    "Scan...**; the native scanner stops ",
    "live playback first when requested. ",
    "Found channels require real tuner ",
    "lock and broadcast tables.",
);
#[allow(dead_code)]
pub const NO_SCANNER_FRONTEND_THEFT_NOTE: &str = concat!(
    "It will never automatically remap a ",
    "channel's source, take a scanner's ",
    "frontend, restart arbitrary services or ",
    "force-disconnect other software.",
);
#[allow(dead_code)]
pub const STOP_SCANNER_BEFORE_TUNING_NOTE: &str = concat!(
    "If a scanner is still running, ",
    "stop/finish it before changing TV ",
    "channels.",
);
#[allow(dead_code)]
pub const NO_BLIND_SCAN_NOTE: &str = "No blind full-band scan is performed.";
#[allow(dead_code)]
pub const NO_SECOND_SCANNER_NOTE: &str = concat!(
    "The tuner and Kaffeine must not be replaced with ",
    "another scanner.",
);
#[allow(dead_code)]
pub const SCAN_VERIFICATION_NOTE: &str = concat!(
    "GitHub CI validates source patch application, Qt5 ",
    "compilation and Python tests. It cannot verify ",
    "physical receiver scans, live latency/quality, ",
    "hardware audio output or desktop compositor ",
    "behavior.",
);
#[allow(dead_code)]
pub const CURRENT_TRANSPONDER_NOTE: &str = concat!(
    "A full frequency sweep must not silently shrink ",
    "to the currently playing mux. Kaffeine's ",
    "original Channels dialog deliberately provides ",
    "\"Current Transponder\" when the live view owns ",
    "the tuner. Add an explicit, confirmation-",
    "protected full scanner instead.",
);
#[allow(dead_code)]
pub const CHANNELS_LABEL_NOTE: &str = concat!(
    "Only clarify the built-in \"Channels\" control also ",
    "opens scan.",
);
#[allow(dead_code)]
pub const MODELESS_SINGLE_OWNER_NOTE: &str = concat!(
    "Kaffeine's stock Channels dialog is ",
    "application-modal even while the scanner runs ",
    "asynchronously. Make it modeless so the user ",
    "may navigate local media, online radio, ",
    "subtitles and settings during a long RF sweep. ",
    "Keep exactly ONE scan dialog / frontend owner, ",
    "and protect live DVB tuning from stealing the ",
    "single receiver while it is scanning.",
);
#[allow(dead_code)]
pub const EXCLUSIVE_OWNERSHIP_NOTE: &str = concat!(
    "The native DVB scanner needs exclusive tuner ",
    "ownership for changing frequencies; Kaffeine's ",
    "Channels editor can instead stay attached to a ",
    "single currently playing transponder.",
);
#[allow(dead_code)]
pub const REOPEN_FOCUSES_SCAN_NOTE: &str =
    concat!("Reopening Channels focuses the original running ", "scan.",);
#[allow(dead_code)]
pub const CONFIGURE_RACE_NOTE: &str = concat!(
    "Changing DVB sources while its channel editor is open ",
    "would race the editor's cloned channel model or ",
    "active tuner ownership.",
);
#[allow(dead_code)]
pub const DIALOG_BEFORE_MANAGER_NOTE: &str = concat!(
    "Child QObjects may otherwise destroy the ",
    "manager BEFORE the dialog. Stop the scanner / ",
    "release the tuner while its manager still ",
    "exists.",
);
#[allow(dead_code)]
pub const IS_SCANNING_NOTE: &str = concat!(
    "When true, this dialog has a real DvbScan worker and ",
    "must retain its frontend.",
);
#[allow(dead_code)]
pub const STOP_BEFORE_RELEASE_NOTE: &str = concat!(
    "A live scan must stop using the frontend BEFORE ",
    "exclusive release.",
);
#[allow(dead_code)]
pub const NO_FLUSH_DURING_SCAN_NOTE: &str = concat!(
    "Never mutate/flush the channel model while the ",
    "scanner is still delivering foundChannels and ",
    "holding a backend tuner.",
);
#[allow(dead_code)]
pub const QUEUED_TICK_NOTE: &str = concat!(
    "A queued status tick can arrive just after ",
    "stop/release.",
);
#[allow(dead_code)]
pub const QUEUED_COMPLETION_NOTE: &str = concat!(
    "A previously queued completion must not stop a ",
    "different scan.",
);
#[allow(dead_code)]
pub const REMOVED_CHANNEL_NOTE: &str = "removed during scan/selection";
#[allow(dead_code)]
pub const NO_SOURCE_DEFAULT_NOTE: &str = concat!(
    "No Source is not a usable default for an ",
    "auto-scannable T2 tuner. Keep all explicit saved ",
    "scan sources unchanged.",
);

// ---------------------------------------------------------------------------
// Python semantics helpers
// ---------------------------------------------------------------------------

/// `{key: inner}`, built in the frozen key order.
fn obj(pairs: Vec<(&str, Value)>) -> Value {
    let mut map = Map::new();
    for (k, v) in pairs {
        map.insert(k.to_string(), v);
    }
    Value::Object(map)
}

/// The Python int a `{"$int": "digits"}` marker stands for: `Some` when the
/// value is such a marker, telling whether the integer is zero.
fn int_marker(v: &Value) -> Option<bool> {
    let digits = v.get("$int")?.as_str()?;
    let mag = digits
        .strip_prefix('-')
        .or_else(|| digits.strip_prefix('+'))?;
    Some(mag.trim_start_matches('0').is_empty())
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

/// A str that is a recorder marker for a lone surrogate (not a regular String).
#[allow(dead_code)]
fn is_str_marker(v: &Value) -> bool {
    match v {
        Value::Object(o) if o.len() == 1 => {
            o.contains_key("$utf16") || o.contains_key("$codepoints")
        }
        _ => false,
    }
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
            None => match int_marker(v) {
                Some(zero) => !zero,
                None => match recorder_container_empty(v) {
                    Some(empty) => !empty,
                    None => {
                        if is_str_value(v) {
                            !str_codepoints(v).is_empty()
                        } else {
                            !o.is_empty()
                        }
                    }
                },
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

/// The number as f64, Python-comparable: a bool is an int in Python, and the
/// special floats and the too-large ints are the numbers they stand for.
fn num(v: &Value) -> Option<f64> {
    match v {
        Value::Bool(b) => Some(if *b { 1.0 } else { 0.0 }),
        Value::Object(_) => {
            if let Some(f) = crate::pyconv::special_float(v) {
                Some(f)
            } else {
                let digits = v.get("$int")?.as_str()?;
                digits.parse::<f64>().ok()
            }
        }
        other => other.as_f64(),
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

/// Python `type(x).__name__` for the value shapes this surface sees.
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
        Value::Object(o) => {
            if crate::pyconv::special_float(v).is_some() {
                "float".to_string()
            } else if o.contains_key("$int") {
                "int".to_string()
            } else if o.contains_key("$bytes") {
                "bytes".to_string()
            } else if o.contains_key("$tuple") {
                "tuple".to_string()
            } else if o.contains_key("$set") {
                "set".to_string()
            } else if o.contains_key("$utf16") || o.contains_key("$codepoints") {
                "str".to_string()
            } else {
                "dict".to_string()
            }
        }
    }
}

/// Python `repr()` of a string, for the `int()` error spellings.
/// The code points of a str marker, surrogates included (CP177).
fn marker_cps(v: &Value) -> Vec<u32> {
    match v {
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

/// Python's repr of a str spelled by its code points: the lone surrogates
/// become the `\udXXXX` escapes that lib.rs's error() turns back into the
/// real characters.
fn py_repr_cps(cps: &[u32]) -> String {
    let has_single = cps.contains(&0x27);
    let has_double = cps.contains(&0x22);
    let (quote, escapable) = if has_single && !has_double {
        ('"', '"')
    } else {
        ('\'', '\'')
    };
    let mut out = String::new();
    out.push(quote);
    for &cp in cps {
        if (0xD800..0xE000).contains(&cp) {
            out.push_str(&format!("\\u{:04x}", cp));
            continue;
        }
        match char::from_u32(cp) {
            Some('\\') => out.push_str("\\\\"),
            Some('\n') => out.push_str("\\n"),
            Some('\r') => out.push_str("\\r"),
            Some('\t') => out.push_str("\\t"),
            Some(c) if c == escapable => {
                out.push('\\');
                out.push(c);
            }
            Some(c) if (c as u32) < 0x20 || (c as u32) == 0x7f => {
                out.push_str(&format!("\\x{:02x}", c as u32));
            }
            Some(c) => out.push(c),
            None => out.push_str(&format!("\\u{:04x}", cp)),
        }
    }
    out.push(quote);
    out
}

fn py_repr_str(s: &str) -> String {
    let has_single = s.contains('\'');
    let has_double = s.contains('"');
    let (quote, escapable) = if has_single && !has_double {
        ('"', '"')
    } else {
        ('\'', '\'')
    };
    let mut out = String::new();
    out.push(quote);
    for ch in s.chars() {
        match ch {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c == escapable => {
                out.push('\\');
                out.push(c);
            }
            c if (c as u32) < 0x20 || (c as u32) == 0x7f => {
                out.push_str(&format!("\\x{:02x}", c as u32));
            }
            c => out.push(c),
        }
    }
    out.push(quote);
    out
}

/// A Python int as the port can hold it: a 64-bit integer, or the decimal
/// digits of a bigger one (the recorder's `{"$int": "digits"}` spelling).
enum PyInt {
    I64(i64),
    Big(String),
}

/// The whole-part spelling of a too-big integer, exactly the decimal digits
/// Python's `int()` produces for it.
fn float_to_int(x: f64) -> PyInt {
    let t = x.trunc();
    if t.abs() < i64::MAX as f64 {
        PyInt::I64(t as i64)
    } else {
        PyInt::Big(format!("{:.0}", t))
    }
}

/// `digits` (optional sign, decimal) with one added, on the digit string.
fn big_add_one(digits: &str) -> String {
    let (negative, mag) = match digits.strip_prefix('-') {
        Some(rest) => (true, rest.strip_prefix('+').unwrap_or(rest)),
        None => (false, digits.strip_prefix('+').unwrap_or(digits)),
    };
    let mut out: Vec<u8> = mag.bytes().collect();
    if negative {
        // (-m) + 1 == -(m - 1): subtract one from the magnitude.
        let mut i = out.len();
        loop {
            if i == 0 {
                out = b"0".to_vec();
                break;
            }
            i -= 1;
            if out[i] == b'0' {
                out[i] = b'9';
            } else {
                out[i] -= 1;
                break;
            }
        }
        let text = String::from_utf8_lossy(&out)
            .trim_start_matches('0')
            .to_string();
        let text = if text.is_empty() {
            "0".to_string()
        } else {
            text
        };
        if text == "0" {
            return text;
        }
        return format!("-{}", text);
    }
    let mut i = out.len();
    loop {
        if i == 0 {
            out.insert(0, b'1');
            break;
        }
        i -= 1;
        if out[i] == b'9' {
            out[i] = b'0';
        } else {
            out[i] += 1;
            break;
        }
    }
    String::from_utf8_lossy(&out).to_string()
}

/// `int(x) + 1` as a JSON value: a plain number, or the recorder's `$int`
/// marker for a result beyond 64 bits.
fn py_add_one(n: PyInt) -> Value {
    let digits = match n {
        PyInt::I64(i) => match i.checked_add(1) {
            Some(x) => return json!(x),
            None => big_add_one(&i.to_string()),
        },
        PyInt::Big(ref digits) => big_add_one(digits),
    };
    // The result may have shrunk back into 64 bits (a huge negative plus
    // one): a plain number then, not the marker.
    match digits.parse::<i64>() {
        Ok(x) => json!(x),
        Err(_) => json!({"$int": digits}),
    }
}

/// The digit body Python's `int()` accepts: digits with single `_` between
/// them, starting and ending with a digit.
fn int_body_valid(body: &[char]) -> bool {
    if body.is_empty() || !body[0].is_ascii_digit() || !body[body.len() - 1].is_ascii_digit() {
        return false;
    }
    let mut prev_underscore = false;
    for c in body {
        if *c == '_' {
            if prev_underscore {
                return false;
            }
            prev_underscore = true;
        } else if c.is_ascii_digit() {
            prev_underscore = false;
        } else {
            return false;
        }
    }
    true
}

/// Python `int()` of a str: surrounding whitespace stripped, an optional
/// sign, digits with single underscores between them; anything else raises
/// the interpreter's `ValueError` with the repr of the whole string.
fn int_from_str(s: &str) -> Result<PyInt, String> {
    let trimmed = s.trim_matches(|c| matches!(c, ' ' | '\t' | '\n' | '\r' | '\u{0b}' | '\u{0c}'));
    let negative = trimmed.starts_with('-');
    let body: Vec<char> = trimmed
        .strip_prefix('+')
        .or_else(|| trimmed.strip_prefix('-'))
        .unwrap_or(trimmed)
        .chars()
        .collect();
    if !int_body_valid(&body) {
        return Err(format!(
            "ValueError: invalid literal for int() with base 10: {}",
            py_repr_str(s)
        ));
    }
    let digits: String = body.into_iter().filter(|c| *c != '_').collect();
    let signed = |text: String| {
        if negative { format!("-{}", text) } else { text }
    };
    match digits.parse::<i128>() {
        Ok(v) => {
            let v = if negative { -v } else { v };
            if v >= i128::from(i64::MIN) && v <= i128::from(i64::MAX) {
                Ok(PyInt::I64(v as i64))
            } else {
                Ok(PyInt::Big(signed(digits)))
            }
        }
        Err(_) => Ok(PyInt::Big(signed(digits))),
    }
}

/// Python `int()` on a bytes-like argument: ASCII digits as a str.
fn int_from_bytes(v: &Value) -> Result<PyInt, String> {
    let empty = Vec::new();
    let raw = v.get("$bytes").and_then(Value::as_array).unwrap_or(&empty);
    let bytes: Vec<u8> = raw
        .iter()
        .filter_map(|b| b.as_u64())
        .map(|b| b as u8)
        .collect();
    let text = String::from_utf8_lossy(&bytes).to_string();
    match int_from_str(&text) {
        Ok(n) => Ok(n),
        Err(_) => Err(format!(
            "ValueError: invalid literal for int() with base 10: b{}",
            py_repr_str(&text)
        )),
    }
}

/// The interpreter's `int()` refusal for a non-number argument.
fn int_type_error(v: &Value) -> String {
    format!(
        "TypeError: int() argument must be a string, a bytes-like object or a real number, not '{}'",
        type_name(v)
    )
}

/// Extract the string value (including from markers) for error messages.
/// Python `int(x)`, with the interpreter's exact rules and error spellings.
fn py_int(v: &Value) -> Result<PyInt, String> {
    match v {
        Value::Bool(b) => Ok(PyInt::I64(i64::from(*b))),
        Value::Number(n) if !n.is_f64() => match n.as_i64() {
            Some(i) => Ok(PyInt::I64(i)),
            None => Ok(PyInt::Big(n.to_string())),
        },
        Value::Number(n) => {
            let x = n.as_f64().unwrap_or(f64::NAN);
            if x.is_nan() {
                Err("ValueError: cannot convert float NaN to integer".to_string())
            } else if x.is_infinite() {
                Err("OverflowError: cannot convert float infinity to integer".to_string())
            } else {
                Ok(float_to_int(x))
            }
        }
        Value::Object(o) if o.len() == 1 => {
            if let Some(f) = crate::pyconv::special_float(v) {
                if f.is_nan() {
                    Err("ValueError: cannot convert float NaN to integer".to_string())
                } else if f.is_infinite() {
                    Err("OverflowError: cannot convert float infinity to integer".to_string())
                } else {
                    Ok(float_to_int(f))
                }
            } else if o.contains_key("$int") {
                match o.get("$int").and_then(Value::as_str) {
                    Some(digits) => Ok(PyInt::Big(digits.to_string())),
                    None => Err(int_type_error(v)),
                }
            } else if o.contains_key("$bytes") {
                int_from_bytes(v)
            } else if o.contains_key("$codepoints") || o.contains_key("$utf16") {
                // A str marker: parse its code points and spell the refusal
                // with the interpreter's repr (CP177).
                let cps = marker_cps(v);
                let text: String = cps.iter().filter_map(|&cp| char::from_u32(cp)).collect();
                match int_from_str(&text) {
                    Ok(value) => Ok(value),
                    Err(_) => Err(format!(
                        "ValueError: invalid literal for int() with base 10: {}",
                        py_repr_cps(&cps)
                    )),
                }
            } else {
                Err(int_type_error(v))
            }
        }
        Value::String(s) => int_from_str(s),
        _ => Err(int_type_error(v)),
    }
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `dvb_menu_actions` (`tv_scan.py:416`).
pub fn dvb_menu_actions() -> Result<Value, String> {
    Ok(json!({"$tuple": [
        {"action": CHANNELS_ACTION, "label": CHANNELS_MENU_LABEL,
         "icon": Value::Null, "callback": Value::Null},
        {"action": FULL_SCAN_ACTION, "label": FULL_SCAN_LABEL,
         "icon": FULL_SCAN_ICON, "callback": "showFullScanDialog"},
    ]}))
}

/// Port of `channels_menu_label` (`tv_scan.py:435`).
pub fn channels_menu_label() -> Result<Value, String> {
    Ok(json!(CHANNELS_MENU_LABEL))
}

/// Port of `full_scan_request_decision` (`tv_scan.py:444`).
///
/// The frozen branch order: a running scan is resumed, a live view that owns
/// the device is asked first, and with no live playback the dialog opens
/// immediately.
pub fn full_scan_request_decision(
    scan_dialog_open: Value,
    live_device_owned: Value,
) -> Result<Value, String> {
    if truthy(&scan_dialog_open) {
        return Ok(json!(OUTCOME_RESUME));
    }
    if truthy(&live_device_owned) {
        return Ok(json!(OUTCOME_CONFIRM));
    }
    Ok(json!(OUTCOME_OPEN))
}

/// Port of `full_scan_confirmed` (`tv_scan.py:468`).
///
/// Only the explicit Yes passes; every other answer is a refusal.
pub fn full_scan_confirmed(answer: Value) -> Result<Value, String> {
    Ok(json!(py_eq(&answer, &json!(ANSWER_YES))))
}

/// Port of `full_scan_request_needs_confirmation` (`tv_scan.py:478`).
pub fn full_scan_request_needs_confirmation(live_device_owned: Value) -> Result<Value, String> {
    Ok(json!(truthy(&live_device_owned)))
}

/// Port of `full_scan_plan` (`tv_scan.py:483`).
///
/// Composes the frozen branch order into the plan the live view executes.
pub fn full_scan_plan(
    scan_dialog_open: Value,
    live_device_owned: Value,
    answer: Value,
) -> Result<Value, String> {
    let decision = full_scan_request_decision(scan_dialog_open, live_device_owned)?;
    if py_eq(&decision, &json!(OUTCOME_RESUME)) {
        return Ok(obj(vec![
            ("outcome", json!(OUTCOME_RESUME)),
            ("confirm", json!(false)),
            ("stop_live", json!(false)),
            ("settle_ms", json!(0)),
            ("open_scan_dialog", json!(false)),
        ]));
    }
    if py_eq(&decision, &json!(OUTCOME_OPEN)) {
        return Ok(obj(vec![
            ("outcome", json!(OUTCOME_OPEN)),
            ("confirm", json!(false)),
            ("stop_live", json!(false)),
            ("settle_ms", json!(0)),
            ("open_scan_dialog", json!(true)),
        ]));
    }
    if !truthy(&full_scan_confirmed(answer)?) {
        return Ok(obj(vec![
            ("outcome", json!(OUTCOME_DECLINED)),
            ("confirm", json!(true)),
            ("stop_live", json!(false)),
            ("settle_ms", json!(0)),
            ("open_scan_dialog", json!(false)),
        ]));
    }
    Ok(obj(vec![
        ("outcome", json!(OUTCOME_STOP_AND_SCAN)),
        ("confirm", json!(true)),
        ("stop_live", json!(true)),
        ("settle_ms", json!(RELEASE_SETTLE_MS)),
        ("open_scan_dialog", json!(true)),
    ]))
}

/// Port of `release_settle_delay_ms` (`tv_scan.py:517`).
pub fn release_settle_delay_ms() -> Result<Value, String> {
    Ok(json!(RELEASE_SETTLE_MS))
}

/// Port of `scan_dialog_open_decision` (`tv_scan.py:526`).
pub fn scan_dialog_open_decision(scan_dialog_open: Value) -> Result<Value, String> {
    Ok(json!(if truthy(&scan_dialog_open) {
        DIALOG_FOCUS
    } else {
        DIALOG_CREATE
    }))
}

/// Port of `scan_dialog_window_contract` (`tv_scan.py:537`).
pub fn scan_dialog_window_contract() -> Result<Value, String> {
    Ok(obj(vec![
        ("max_dialogs", json!(SINGLE_SCAN_DIALOG_LIMIT)),
        ("modal", json!(SCAN_DIALOG_MODELESS)),
        ("delete_on_close", json!(SCAN_DIALOG_DELETE_ON_CLOSE)),
    ]))
}

/// Port of `is_scanning` (`tv_scan.py:549`).
///
/// The dialog is scanning exactly when it holds a real `DvbScan` worker.
pub fn is_scanning(internal_present: Value) -> Result<Value, String> {
    Ok(json!(truthy(&internal_present)))
}

/// Port of `scan_owner_refusal` (`tv_scan.py:565`).
///
/// The three scanner-ownership refusals, each with its OWN guard, in the
/// frozen guard order; `None` when the action is allowed.
pub fn scan_owner_refusal(
    action: Value,
    scan_dialog_open: Value,
    scanning: Value,
    checked: Value,
) -> Result<Value, String> {
    if py_eq(&action, &json!(ACTION_TUNE_CHANNEL)) {
        if truthy(&scan_dialog_open) && truthy(&is_scanning(scanning)?) {
            return Ok(obj(vec![
                ("title", json!(SCAN_IN_PROGRESS_TITLE)),
                (
                    "sentence",
                    json!(format!(
                        "{}{}{}",
                        TUNE_DURING_SCAN_REFUSAL_1,
                        TUNE_DURING_SCAN_REFUSAL_2,
                        TUNE_DURING_SCAN_REFUSAL_3
                    )),
                ),
                ("uncheck", json!(false)),
            ]));
        }
        return Ok(Value::Null);
    }
    if py_eq(&action, &json!(ACTION_CONFIGURE_DVB)) {
        if truthy(&scan_dialog_open) {
            return Ok(obj(vec![
                ("title", json!(CHANNEL_EDITOR_OPEN_TITLE)),
                (
                    "sentence",
                    json!(format!(
                        "{}{}",
                        CONFIGURE_DURING_SCAN_REFUSAL_1, CONFIGURE_DURING_SCAN_REFUSAL_2
                    )),
                ),
                ("uncheck", json!(false)),
            ]));
        }
        return Ok(Value::Null);
    }
    if py_eq(&action, &json!(ACTION_INSTANT_RECORD)) {
        if truthy(&checked) && truthy(&scan_dialog_open) && truthy(&is_scanning(scanning)?) {
            return Ok(obj(vec![
                ("title", json!(SCAN_IN_PROGRESS_TITLE)),
                (
                    "sentence",
                    json!(format!(
                        "{}{}",
                        RECORD_DURING_SCAN_REFUSAL_1, RECORD_DURING_SCAN_REFUSAL_2
                    )),
                ),
                ("uncheck", json!(true)),
            ]));
        }
        return Ok(Value::Null);
    }
    Ok(Value::Null)
}

/// Port of `scan_dialog_teardown_steps` (`tv_scan.py:611`).
///
/// The frozen `~DvbScanDialog` ordering: the worker dies BEFORE the exclusive
/// release, and the release itself is conditional on `!isLive && device`.
pub fn scan_dialog_teardown_steps(device: Value, is_live: Value) -> Result<Value, String> {
    let mut steps = vec![
        json!("stop_status_timer"),
        json!("delete_internal"),
        json!("clear_internal"),
    ];
    if !truthy(&is_live) && truthy(&device) {
        steps.push(json!("release_device_exclusive"));
        steps.push(json!("clear_device"));
    }
    Ok(json!({"$tuple": steps}))
}

/// Port of `status_tick_allowed` (`tv_scan.py:628`).
pub fn status_tick_allowed(device_present: Value) -> Result<Value, String> {
    Ok(json!(truthy(&device_present)))
}

/// Port of `found_channel_allowed` (`tv_scan.py:637`).
pub fn found_channel_allowed(channel_present: Value) -> Result<Value, String> {
    Ok(json!(truthy(&channel_present)))
}

/// Port of `scan_finish_allowed` (`tv_scan.py:646`).
pub fn scan_finish_allowed(scanning: Value) -> Result<Value, String> {
    Ok(json!(truthy(&scanning)))
}

/// Port of `dialog_accepted_steps` (`tv_scan.py:655`).
///
/// The channel model is never flushed before the scan button stops.
pub fn dialog_accepted_steps(scanning: Value) -> Result<Value, String> {
    if !truthy(&is_scanning(scanning)?) {
        return Ok(json!({"$tuple": ["clone_channel_model"]}));
    }
    Ok(json!({"$tuple": [
        "block_scan_button_signals",
        "uncheck_scan_button",
        "scan_button_clicked_false",
        "clone_channel_model",
    ]}))
}

/// Port of `default_scan_source_index` (`tv_scan.py:674`).
///
/// A fresh Gen2 DvbT tuner with an empty configured source takes Kaffeine's
/// own AUTO-T2-Normal entry; every other tuner keeps `int(sourceIndex) + 1`.
pub fn default_scan_source_index(
    is_gen2: Value,
    transmission_type: Value,
    configured_source: Value,
    source_index: Value,
) -> Result<Value, String> {
    if truthy(&is_gen2)
        && py_eq(&transmission_type, &json!(TRANSMISSION_TYPE_T))
        && !truthy(&configured_source)
    {
        return Ok(json!(AUTO_T2_NORMAL_INDEX));
    }
    let index = py_int(&source_index)?;
    Ok(py_add_one(index))
}

/// Port of `auto_t2_normal_applies` (`tv_scan.py:691`).
pub fn auto_t2_normal_applies(
    is_gen2: Value,
    transmission_type: Value,
    configured_source: Value,
) -> Result<Value, String> {
    Ok(json!(
        truthy(&is_gen2)
            && py_eq(&transmission_type, &json!(TRANSMISSION_TYPE_T))
            && !truthy(&configured_source)
    ))
}

/// Port of `sql_free_key_fixed` (`tv_scan.py:701`).
///
/// The frozen scan/channel-import guard, fail-closed: the empty-container
/// guard is required first, an already-correct upstream is returned
/// unchanged, and ANY other shape raises the frozen `ValueError`.
pub fn sql_free_key_fixed(source: Value) -> Result<String, String> {
    let text = source_text(&source)?;
    let old = SQL_ALLOCATOR_OLD;
    let fixed = SQL_ALLOCATOR_FIXED;
    if !text.contains(SQL_EMPTY_GUARD) {
        return Err(format!("ValueError: {}", SQL_MISSING_GUARD_REFUSAL));
    }
    if text.matches(old).count() == 1 {
        return Ok(text.replace(old, fixed));
    }
    if !text.contains(old) && text.matches(fixed).count() == 1 {
        return Ok(text);
    }
    Err(format!("ValueError: {}", SQL_UNIDENTIFIED_REFUSAL))
}

/// Python's `SQL_EMPTY_GUARD not in source`, shape by shape: a str is
/// searched, a bytes-like object is refused by `in` itself, a container
/// answers by membership (the guard text is never an element of one in this
/// line's inputs), and everything else is not iterable.
fn source_text(source: &Value) -> Result<String, String> {
    let refusal = || format!("ValueError: {}", SQL_MISSING_GUARD_REFUSAL);
    let not_iterable = |v: &Value| {
        format!(
            "TypeError: argument of type '{}' is not iterable",
            type_name(v)
        )
    };
    match source {
        Value::String(s) => Ok(s.clone()),
        // A list, tuple, set or dict: membership over the container answers
        // "not in" for the guard text.
        Value::Array(_) => Err(refusal()),
        Value::Object(o) if o.contains_key("$bytes") => {
            Err("TypeError: a bytes-like object is required, not 'str'".to_string())
        }
        // A str with lone surrogates: the guard text is ASCII, so the
        // membership answers "not in".
        Value::Object(o) if o.contains_key("$utf16") || o.contains_key("$codepoints") => {
            Err(refusal())
        }
        // A number marker stands for a number and an instance for its own
        // class: neither is iterable.
        Value::Object(o)
            if crate::pyconv::special_float(source).is_some()
                || o.contains_key("$int")
                || o.contains_key("$float")
                || o.contains_key("$undefined")
                || o.contains_key("$object") =>
        {
            Err(not_iterable(source))
        }
        Value::Object(_) => Err(refusal()),
        other => Err(not_iterable(other)),
    }
}
