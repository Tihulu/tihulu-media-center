//! The Rust port of `channel_handoff.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical bounds, identical strings. The Python
//! semantics that matter here (the pathlib name/is-absolute parsing, the
//! interpreter's `re.fullmatch` TypeError spellings, the frozen bytes
//! pattern, and arbitrary-precision `int()` of the captured groups) are
//! reproduced in the helpers below. The `ChannelHandoff` class stays in
//! Python: it is state, not a decision.

#![forbid(unsafe_code)]

use std::sync::OnceLock;

use regex::Regex;
use serde_json::{Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from channel_handoff.py)
// ---------------------------------------------------------------------------

/// The frozen private socket-name contract (tv_tune_state.py, 7821769…,
/// line 14): the Kaffeine-owned private DVB datagram endpoint, whose
/// capture group decides the sibling marker file name. The frozen
/// `fullmatch` of `tihulu-dvb-([0-9]{1,10})\.sock\Z` is spelled `\A…\z`
/// here: Python's `\Z` is the regex crate's `\z` (end of text), and the
/// two anchors together mean exactly what `fullmatch` means.
const SOCKET_PATTERN: &str = r"\Atihulu-dvb-([0-9]{1,10})\.sock\z";

/// The frozen private marker payload contract (tv_tune_state.py,
/// 7821769…, line 13): "owner_epoch service_id transport_stream_id", one
/// optional trailing newline, nothing else — the frozen BYTES pattern
/// `([0-9]{1,19}) ([0-9]{1,5}) ([0-9]{1,5})\n?\Z` under the same anchors.
const TUNE_PATTERN: &str = r"\A([0-9]{1,19}) ([0-9]{1,5}) ([0-9]{1,5})\n?\z";

/// The sibling marker file name the matching socket decides
/// (tv_tune_state.py, 7821769…, line 21), spelled around the captured PID
/// the way the frozen f-string spells it.
const MARKER_PREFIX: &str = "tihulu-tv-tune-";
const MARKER_SUFFIX: &str = ".txt";

/// The frozen bounds applied to the parsed marker (tv_tune_state.py,
/// 7821769…, lines 43-44), unchanged: the tune generation is at least 1,
/// and the service and multiplex ids fit 16 bits.
const EPOCH_MIN: u128 = 1;
const SERVICE_MAX: u128 = 65535;
const MULTIPLEX_MAX: u128 = 65535;

// ---------------------------------------------------------------------------
// Python semantics helpers
// ---------------------------------------------------------------------------

/// The recorder's encoding of the bytes JSON cannot hold, read back into
/// the bytes it stands for. A byte value that is not a number decodes the
/// way the bridge decodes the marker back to Python: dropped.
fn bytes_of(v: &Value) -> Option<Vec<u8>> {
    let items = match v {
        Value::Object(o) if o.len() == 1 => o.get("$bytes")?.as_array()?,
        _ => return None,
    };
    Some(
        items
            .iter()
            .filter_map(|item| item.as_u64().map(|byte| byte as u8))
            .collect(),
    )
}

/// The UTF-16 code units a `$utf16` marker stands for: every unit must be
/// a 16-bit value, or the marker stays the plain dict the bridge decodes
/// it to.
fn utf16_units(o: &serde_json::Map<String, Value>) -> Option<Vec<u16>> {
    let units = o.get("$utf16")?.as_array()?;
    let mut out = Vec::with_capacity(units.len());
    for unit in units {
        out.push(u16::try_from(unit.as_u64()?).ok()?);
    }
    Some(out)
}

/// The code points a `$codepoints` marker stands for: every point must be
/// a character value, or the marker stays the plain dict the bridge
/// decodes it to.
fn codepoint_units(o: &serde_json::Map<String, Value>) -> Option<Vec<u32>> {
    let points = o.get("$codepoints")?.as_array()?;
    let mut out = Vec::with_capacity(points.len());
    for point in points {
        let value = u32::try_from(point.as_u64()?).ok()?;
        if value > 0x10FFFF {
            return None;
        }
        out.push(value);
    }
    Some(out)
}

/// The str a `$utf16` marker stands for, decoded the way the bridge
/// decodes it (UTF-16 with surrogatepass). A lone surrogate stands for no
/// character; U+FFFD stands in for it, and no frozen pattern matches
/// either spelling, so the match outcome is the interpreter's.
fn utf16_text(units: &[u16]) -> String {
    let mut text = String::new();
    let mut index = 0;
    while index < units.len() {
        let unit = units[index];
        if let Some(low) = units.get(index + 1).copied()
            && (0xD800..0xDC00).contains(&unit)
            && (0xDC00..0xE000).contains(&low)
        {
            let combined = 0x10000 + ((u32::from(unit) - 0xD800) << 10) + (u32::from(low) - 0xDC00);
            text.push(char::from_u32(combined).unwrap_or('\u{FFFD}'));
            index += 2;
        } else {
            text.push(char::from_u32(u32::from(unit)).unwrap_or('\u{FFFD}'));
            index += 1;
        }
    }
    text
}

/// The str a `$codepoints` marker stands for. A lone surrogate again
/// stands in as U+FFFD, which no frozen pattern matches either.
fn codepoints_text(points: &[u32]) -> String {
    points
        .iter()
        .map(|point| char::from_u32(*point).unwrap_or('\u{FFFD}'))
        .collect()
}

/// Whether the value stands for a Python str: a JSON string, or the
/// recorder's `$utf16`/`$codepoints` spelling of a str that holds lone
/// surrogates. A `$path` is a pathlib.Path, which is not a str.
fn is_str_like(v: &Value) -> bool {
    match v {
        Value::String(_) => true,
        Value::Object(o) if o.len() == 1 => {
            utf16_units(o).is_some() || codepoint_units(o).is_some()
        }
        _ => false,
    }
}

/// The text of a `$path` marker: its path, or a lossy decoding of a name
/// that is not UTF-8.
fn path_marker_text(inner: &Value) -> Option<String> {
    match inner {
        Value::String(text) => Some(text.clone()),
        Value::Object(o) if o.len() == 1 => {
            let raw = bytes_of(inner)?;
            Some(String::from_utf8_lossy(&raw).into_owned())
        }
        _ => None,
    }
}

/// The path text `Path()` would hold for a str or str-returning
/// `os.PathLike` argument, or None for anything else (the caller refuses
/// those with the interpreter's TypeError).
fn as_path(v: &Value) -> Option<String> {
    match v {
        Value::String(text) => Some(text.clone()),
        Value::Object(o) if o.len() == 1 => {
            if let Some(inner) = o.get("$path") {
                return path_marker_text(inner);
            }
            if let Some(units) = utf16_units(o) {
                return Some(utf16_text(&units));
            }
            if let Some(points) = codepoint_units(o) {
                return Some(codepoints_text(&points));
            }
            None
        }
        _ => None,
    }
}

/// The Python type name an argument carries, for the interpreter's
/// TypeError spellings. The recorder's markers name the Python types they
/// encode; a pathlib.Path is spelled by its own class name.
fn py_type_name(v: &Value) -> &'static str {
    match v {
        Value::Null => "NoneType",
        Value::Bool(_) => "bool",
        Value::Number(n) if n.is_f64() => "float",
        Value::Number(_) => "int",
        Value::String(_) => "str",
        Value::Array(_) => "list",
        Value::Object(o) => {
            if o.len() == 1 {
                if o.contains_key("$bytes") {
                    return "bytes";
                }
                if o.contains_key("$tuple") {
                    return "tuple";
                }
                if o.contains_key("$int") {
                    return "int";
                }
                if o.contains_key("$num") || o.contains_key("$float") {
                    return "float";
                }
                if o.contains_key("$set") {
                    return "set";
                }
                if o.contains_key("$path") {
                    return "PosixPath";
                }
                if utf16_units(o).is_some() || codepoint_units(o).is_some() {
                    return "str";
                }
            }
            "dict"
        }
    }
}

/// The pathlib name of a POSIX path: empty parts and standalone dots are
/// dropped, and the name is the last component left. `..` is kept,
/// exactly like `PurePosixPath` keeps it.
fn pure_posix_name(path: &str) -> &str {
    let mut name = "";
    for part in path.split('/') {
        if !part.is_empty() && part != "." {
            name = part;
        }
    }
    name
}

/// The frozen socket-name pattern, compiled once.
fn socket_re() -> &'static Regex {
    static SOCKET_RE: OnceLock<Regex> = OnceLock::new();
    SOCKET_RE.get_or_init(|| {
        // INFALLIBLE: the pattern is the frozen constant above, whose
        // syntax is fixed and ASCII-only; it compiles, once, on first use.
        Regex::new(SOCKET_PATTERN).expect("the frozen socket-name pattern compiles")
    })
}

/// The frozen marker payload pattern, compiled once for bytes.
fn tune_re() -> &'static regex::bytes::Regex {
    static TUNE_RE: OnceLock<regex::bytes::Regex> = OnceLock::new();
    TUNE_RE.get_or_init(|| {
        // INFALLIBLE: the pattern is the frozen constant above, whose
        // syntax is fixed and ASCII-only; it compiles, once, on first use.
        regex::bytes::Regex::new(TUNE_PATTERN).expect("the frozen marker payload pattern compiles")
    })
}

/// The value `int()` reads from a captured digit run: exact for any run
/// the frozen `{1,19}` bound allows, saturating at the u128 ceiling for a
/// longer run no anchored match can produce.
fn digits_value(digits: &[u8]) -> u128 {
    digits.iter().fold(0u128, |value, digit| {
        value
            .saturating_mul(10)
            .saturating_add(u128::from(digit.wrapping_sub(b'0')))
    })
}

/// The recorded spelling of an `int()` result: a JSON number when it fits
/// i64, otherwise the recorder's `$int` marker, which converts back to the
/// same arbitrary-precision Python int.
fn int_json(value: u128) -> Value {
    match i64::try_from(value) {
        Ok(fits) => json!(fits),
        Err(_) => json!({"$int": value.to_string()}),
    }
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `owner_marker_filename` (`channel_handoff.py:109`).
///
/// The socket must be an ABSOLUTE path whose final name matches
/// `tihulu-dvb-<PID>.sock` exactly; only then the sibling marker
/// `tihulu-tv-tune-<PID>.txt` is the one owned file this surface may
/// consider. Anything else — a relative path, a foreign name, an over-long
/// PID — is ignored, never guessed.
pub fn owner_marker_filename(socket_path: Value) -> Result<Value, String> {
    // pathlib first: `Path()` refuses anything that is not a str or a
    // str-returning os.PathLike, naming the type it got.
    let Some(path) = as_path(&socket_path) else {
        return Err(format!(
            "TypeError: argument should be a str or an os.PathLike object where __fspath__ returns a str, not '{}'",
            py_type_name(&socket_path)
        ));
    };
    // The frozen guard order: the socket-name fullmatch FIRST, then the
    // absolute-path requirement (`if not match or not path.is_absolute()`).
    let name = pure_posix_name(&path);
    let Some(pid) = socket_re().captures(name).and_then(|found| found.get(1)) else {
        return Ok(Value::Null);
    };
    if !path.starts_with('/') {
        return Ok(Value::Null);
    }
    Ok(Value::String(format!(
        "{MARKER_PREFIX}{}{MARKER_SUFFIX}",
        pid.as_str()
    )))
}

/// Port of `parse_tune_marker` (`channel_handoff.py:127`).
///
/// The marker must be exactly the three integers separated by single
/// spaces, with at most one trailing newline and nothing more; the frozen
/// bounds are then applied unchanged: the tune generation must be at least
/// 1, the service and multiplex ids must fit 16 bits, and a zero service
/// id is valid ONLY together with a zero multiplex id — the Idle/Stop
/// marker the owner writes when TV stops, which is a real observation this
/// surface carries onward, not an error.
pub fn parse_tune_marker(raw: Value) -> Result<Value, String> {
    // The frozen payload pattern is a BYTES pattern: a str gets the
    // interpreter's bytes-pattern refusal, and anything that is neither
    // string- nor bytes-like the expected-type refusal naming its type.
    let payload = match bytes_of(&raw) {
        Some(bytes) => bytes,
        None if is_str_like(&raw) => {
            return Err(
                "TypeError: cannot use a bytes pattern on a string-like object".to_string(),
            );
        }
        None => {
            return Err(format!(
                "TypeError: expected string or bytes-like object, got '{}'",
                py_type_name(&raw)
            ));
        }
    };
    let Some(found) = tune_re().captures(&payload) else {
        return Ok(Value::Null);
    };
    // The anchored pattern always fills the three groups; the frozen line
    // reads them as `epoch, service, multiplex = (int(v) for v in
    // found.groups())`.
    let (Some(epoch), Some(service), Some(multiplex)) = (found.get(1), found.get(2), found.get(3))
    else {
        return Ok(Value::Null);
    };
    let epoch = digits_value(epoch.as_bytes());
    let service = digits_value(service.as_bytes());
    let multiplex = digits_value(multiplex.as_bytes());
    // The frozen bounds, in the frozen order: `epoch < 1 or service >
    // 65535 or multiplex > 65535 or (service == 0 and multiplex != 0)`.
    if epoch < EPOCH_MIN
        || service > SERVICE_MAX
        || multiplex > MULTIPLEX_MAX
        || (service == 0 && multiplex != 0)
    {
        return Ok(Value::Null);
    }
    Ok(json!({"$tuple": [int_json(epoch), int_json(service), int_json(multiplex)]}))
}
