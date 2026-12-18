//! The Rust port of `tv_teletext.py`.
//!
//! Every function is a faithful port of the frozen offline decision surface:
//! identical guard order, identical thresholds, identical sentences. The Python
//! semantics that matter here (truthiness, `and`/`or` short-circuit order,
//! `type(x) is int`, the chained comparisons, `dict.get`/subscript refusals,
//! `len()`, iteration, slicing and the interpreter's error spellings) are
//! reproduced in the helpers below.
//!
//! The halves the standard library owns are delegated to the interpreter's own
//! modules through PyO3, so they are byte-exact by construction:
//! `unicodedata.normalize` + `casefold` + the `re` engine's `[^\W_]` word class
//! for the frozen tokenizer, `difflib.SequenceMatcher(...).ratio()` for the
//! frozen similarity, the interpreter's own `str()` for the frozen page and
//! stream values and its own base-0 `int(str(value), 0)` for the frozen stream
//! selection.

#![forbid(unsafe_code)]

use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::PyDict;
use serde_json::{Value, json};
use std::collections::HashSet;

// ---------------------------------------------------------------------------
// Frozen constants (tv_teletext.py)
// ---------------------------------------------------------------------------

/// The frozen decision outcomes, quoted verbatim.
const VERDICT_MATCHING: &str = "matching";
const VERDICT_CONFLICTING: &str = "conflicting";
const VERDICT_UNKNOWN: &str = "unknown";

/// The frozen tokenizer bound: at most 120 tokens are compared.
const MAX_SPEECH_TOKENS: usize = 120;

/// The frozen similarity / lexical evidence thresholds.
const SIMILARITY_MATCH_MIN: f64 = 0.55;
const LEXICAL_MATCH_MIN: f64 = 0.65;
const COMMON_MATCH_MIN: f64 = 0.40;
const LEXICAL_CONFLICT_MAX: f64 = 0.12;
const SIMILARITY_CONFLICT_MAX: f64 = 0.38;

/// The frozen content-word rules.
const MIN_TEXT_TOKENS: usize = 5;
const CONTENT_WORD_MIN_LENGTH: usize = 4;
const CONFLICT_CONTENT_WORDS: usize = 3;

/// The frozen teletext page window shared by both frozen anchors.
const TELETEXT_PAGE_MIN: i64 = 100;
const TELETEXT_PAGE_MAX: i64 = 899;

/// The frozen libzvbi selector for broadcaster-marked caption pages.
const TELETEXT_SUBTITLE_SELECTOR: &str = "subtitle";

/// High-frequency connector words cannot prove audio-to-subtitle identity
/// (teletext_match.py, 7821769…), quoted verbatim as a frozen set.
const CONNECTOR_WORDS: &str =
    "\nder die das den dem des ein eine einer eines einem und oder aber über auf
ist sind war waren wird werden nicht mit von aus für im in am an zum zur
dass weil wie was wer wo wenn wir ihr sie er es ich du mir dir ja nein
the and with from that this have were will about there for you are they
bir ve ile için ama gibi olan daha çok bu şu biz siz onlar ben sen var yok
";

/// The frozen ISO 639-1 vocabulary (language_codes.py, 7821769…). Invalid
/// placeholders such as 'zz' are rejected rather than being mistaken for a
/// language whose model is unavailable.
const ISO_639_1: &str = "\naa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs
ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff
fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id
ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku
kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my
na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu
rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv
sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo
wa wo xh yi yo za zh zu
";

/// Common TV-language ISO-639-2 aliases map to the ISO-639-1 code used by
/// Argos. Other valid 3-letter language codes are kept unchanged.
const LANGUAGE_ALIASES: [(&str, &str); 41] = [
    ("deu", "de"),
    ("ger", "de"),
    ("eng", "en"),
    ("tur", "tr"),
    ("fra", "fr"),
    ("fre", "fr"),
    ("spa", "es"),
    ("ita", "it"),
    ("nld", "nl"),
    ("dut", "nl"),
    ("pol", "pl"),
    ("por", "pt"),
    ("rus", "ru"),
    ("ukr", "uk"),
    ("ara", "ar"),
    ("zho", "zh"),
    ("chi", "zh"),
    ("jpn", "ja"),
    ("kor", "ko"),
    ("hin", "hi"),
    ("swe", "sv"),
    ("nor", "no"),
    ("dan", "da"),
    ("fin", "fi"),
    ("ell", "el"),
    ("gre", "el"),
    ("ces", "cs"),
    ("cze", "cs"),
    ("ron", "ro"),
    ("rum", "ro"),
    ("hun", "hu"),
    ("slk", "sk"),
    ("slo", "sk"),
    ("bul", "bg"),
    ("hrv", "hr"),
    ("srp", "sr"),
    ("cat", "ca"),
    ("heb", "he"),
    ("ind", "id"),
    ("vie", "vi"),
    ("tha", "th"),
];

/// The two frozen non-language sentinels a spoken language may not be.
const NON_LANGUAGE_CODES: [&str; 2] = ["auto", "und"];

/// The frozen validator refusals, quoted verbatim.
const CHOOSE_CODE_REFUSAL: &str = "Choose an ISO language code such as es, pl, ar or ja";
const ISO_SHAPE_REFUSAL: &str = concat!(
    "Language must be a 2/3-letter ISO code; NLLB also ",
    "accepts eng_Latn"
);

// ---------------------------------------------------------------------------
// The interpreter-owned halves
// ---------------------------------------------------------------------------

/// A globals dict with the modules the frozen lines call, made once per
/// interpreter. The PyO3 module runs inside the interpreter, so `re`,
/// `unicodedata` and `difflib` come back byte-exact.
fn py_globals<'py>(py: Python<'py>) -> Result<Bound<'py, PyDict>, String> {
    static GLOBALS: PyOnceLock<Py<PyDict>> = PyOnceLock::new();
    if let Some(bound) = GLOBALS.get(py) {
        return Ok(bound.bind(py).clone());
    }
    let dict = PyDict::new(py);
    for name in ["re", "unicodedata", "difflib", "builtins"] {
        dict.set_item(name, py.import(name).map_err(|e| e.to_string())?)
            .map_err(|e| e.to_string())?;
    }
    let _ = GLOBALS.set(py, dict.clone().unbind());
    Ok(dict)
}

/// One interpreter evaluation of `code`, with the locals it names bound.
fn py_eval<'py>(
    py: Python<'py>,
    code: &str,
    locals: &Bound<'py, PyDict>,
) -> Result<Bound<'py, PyAny>, String> {
    let globals = py_globals(py)?;
    let compiled = std::ffi::CString::new(code).unwrap_or_default();
    py.eval(compiled.as_c_str(), Some(&globals), Some(locals))
        .map_err(|e| e.to_string())
}

/// The Python value a recorded argument stands for, built by the bridge's own
/// converter, so `str()`, the frozen tokenizer and the frozen base-0 parse see
/// exactly the value the original was handed.
fn to_python(value: &Value) -> Result<Py<PyAny>, String> {
    Python::attach(|py| crate::pyconv::to_py(py, value).map_err(|e| e.to_string()))
}

/// The frozen `_tokens` bound, verbatim: NFKC-normalized, case-folded word
/// characters only, capped at the frozen `MAX_SPEECH_TOKENS`. Delegated to the
/// interpreter's own `unicodedata`, `casefold` and `re`, so the normalization
/// (Unicode 15.1), the case folding and the `[^\W_]` word class are byte-exact.
fn speech_tokens_code() -> String {
    format!(
        concat!(
            r#"re.findall("[^\W_]+", "#,
            r#"unicodedata.normalize("NFKC", str(v or "")).casefold(), "#,
            r#"flags=re.UNICODE)[:{}]"#
        ),
        MAX_SPEECH_TOKENS
    )
}

/// The frozen `_tokens` of one recorded value.
fn tokens_of(value: &Value) -> Result<Vec<String>, String> {
    let code = speech_tokens_code();
    let object = to_python(value)?;
    Python::attach(|py| {
        let locals = PyDict::new(py);
        locals
            .set_item("v", object.bind(py))
            .map_err(|e| e.to_string())?;
        py_eval(py, &code, &locals)?
            .extract::<Vec<String>>()
            .map_err(|e| e.to_string())
    })
}

/// The frozen `SequenceMatcher(None, a, b, autojunk=False).ratio()`, delegated
/// to the interpreter's own `difflib`, so the b2j sweep, the no-junk extension
/// loops and `2.0 * matches / length` are byte-exact by construction.
const PY_SEQUENCE_RATIO: &str = r#"difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()"#;

/// The frozen similarity of the two token lists.
fn sequence_ratio(left: &[String], right: &[String]) -> Result<f64, String> {
    Python::attach(|py| {
        let locals = PyDict::new(py);
        locals.set_item("a", left).map_err(|e| e.to_string())?;
        locals.set_item("b", right).map_err(|e| e.to_string())?;
        py_eval(py, PY_SEQUENCE_RATIO, &locals)?
            .extract::<f64>()
            .map_err(|e| e.to_string())
    })
}

/// The frozen `value.strip()`, delegated so the Unicode whitespace of `strip`
/// is the interpreter's own.
const PY_STRIP: &str = "s.strip()";

fn py_strip(text: &str) -> Option<String> {
    Python::attach(|py| {
        let locals = PyDict::new(py);
        locals.set_item("s", text).ok()?;
        py_eval(py, PY_STRIP, &locals)
            .ok()?
            .extract::<String>()
            .ok()
    })
}

/// The frozen `value.strip().lower().replace("-", "_")`, delegated so the
/// Unicode whitespace of `strip` and the Unicode case mapping of `lower` are
/// the interpreter's own. `Ok(None)` when the text holds a lone surrogate a
/// Rust `String` cannot hold, which the frozen `[a-z]{2,3}` fullmatch refuses
/// anyway.
#[allow(dead_code)]
const PY_CODE_SHAPE: &str = r#"s.strip().lower().replace("-", "_")"#;

#[allow(dead_code)]
fn code_shape(text: &str) -> Result<Option<String>, String> {
    Python::attach(|py| {
        let locals = PyDict::new(py);
        locals.set_item("s", text).map_err(|e| e.to_string())?;
        match py_eval(py, PY_CODE_SHAPE, &locals)?.extract::<String>() {
            Ok(value) => Ok(Some(value)),
            // A text holding a lone surrogate a Rust `String` cannot hold: the
            // frozen `[a-z]{2,3}` fullmatch refuses it anyway.
            Err(_) => Ok(None),
        }
    })
}

/// The frozen `int(str(value), 0)` against the selected PID: the interpreter's
/// own `str()` and its own base-0 parser, so the accepted spellings and the
/// refusals are exactly what the frozen call sees. `None` when the frozen
/// `except (TypeError, ValueError)` catches it, which is the frozen `continue`.
const PY_PID_DIFFERS: &str = r#"int(str(v), 0) != p"#;

fn pid_differs(value: &Value, pid: &Value) -> Option<bool> {
    let object = to_python(value).ok()?;
    let wanted = to_python(pid).ok()?;
    Python::attach(|py| {
        let locals = PyDict::new(py);
        locals.set_item("v", object.bind(py)).ok()?;
        locals.set_item("p", wanted.bind(py)).ok()?;
        py_eval(py, PY_PID_DIFFERS, &locals)
            .ok()?
            .extract::<bool>()
            .ok()
    })
}

// ---------------------------------------------------------------------------
// Python value semantics
// ---------------------------------------------------------------------------

/// The one-key markers the recorder's encoding uses for the values JSON cannot
/// hold directly; each stands for the Python value it encodes.
const MARKER_KEYS: [&str; 12] = [
    "$num",
    "$int",
    "$bytes",
    "$tuple",
    "$set",
    "$dict",
    "$path",
    "$object",
    "$cycle",
    "$utf16",
    "$codepoints",
    "$undefined",
];

/// The marker this value is, when it is one.
fn marker_key(v: &Value) -> Option<&'static str> {
    let o = match v {
        Value::Object(o) if o.len() == 1 => o,
        _ => return None,
    };
    let key = o.keys().next()?.as_str();
    MARKER_KEYS.iter().find(|m| **m == key).copied()
}

/// The single array a one-key marker carries, when it carries one.
fn marker_items(v: &Value) -> Option<&Vec<Value>> {
    match marker_key(v)? {
        "$tuple" | "$set" | "$dict" | "$bytes" | "$utf16" | "$codepoints" => {
            v.as_object()?.values().next()?.as_array()
        }
        _ => None,
    }
}

/// The bytes the recorder's `$bytes` marker carries.
fn marker_bytes(v: &Value) -> Option<Vec<u8>> {
    let items = marker_items(v)?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        out.push(item.as_u64().map(|n| n as u8)?);
    }
    Some(out)
}

/// Python `isinstance(x, dict)`: a plain mapping, or the recorder's `$dict`
/// marker (a mapping whose keys are not all strings).
fn is_dict(v: &Value) -> bool {
    match v {
        Value::Object(_) => marker_key(v).is_none_or(|m| m == "$dict"),
        _ => false,
    }
}

/// The entry of a mapping, through a plain object or the `$dict` marker.
fn dict_get<'a>(v: &'a Value, key: &str) -> Option<&'a Value> {
    let o = v.as_object()?;
    if marker_key(v) == Some("$dict") {
        for pair in o.values().next()?.as_array()? {
            if let Some([k, value]) = pair.as_array().map(Vec::as_slice)
                && k.as_str() == Some(key)
            {
                return Some(value);
            }
        }
        return None;
    }
    o.get(key)
}

/// The mapping's (key, value) pairs in insertion order, through a plain object
/// or the `$dict` marker.
fn dict_items(v: &Value) -> Vec<(Value, Value)> {
    let Some(o) = v.as_object() else {
        return Vec::new();
    };
    if marker_key(v) == Some("$dict") {
        return o
            .values()
            .next()
            .and_then(Value::as_array)
            .map(|pairs| {
                pairs
                    .iter()
                    .filter_map(|pair| {
                        if let [k, value] = pair.as_array().map(Vec::as_slice)? {
                            Some((k.clone(), value.clone()))
                        } else {
                            None
                        }
                    })
                    .collect()
            })
            .unwrap_or_default();
    }
    o.iter()
        .map(|(k, value)| (json!(k.clone()), value.clone()))
        .collect()
}

/// Python's `str.isspace()`: the Unicode whitespace set and the four control
/// characters the interpreter counts as space as well.
fn py_is_space(c: char) -> bool {
    c.is_whitespace() || matches!(c, '\u{1c}' | '\u{1d}' | '\u{1e}' | '\u{1f}')
}

/// Python's `str.split()` with no argument: runs of whitespace, ignoring the
/// leading and the trailing run.
fn py_split_ws(text: &str) -> Vec<&str> {
    let mut out = Vec::new();
    let mut start = None;
    for (index, c) in text.char_indices() {
        if py_is_space(c) {
            if let Some(begin) = start.take() {
                out.push(&text[begin..index]);
            }
        } else if start.is_none() {
            start = Some(index);
        }
    }
    if let Some(begin) = start {
        out.push(&text[begin..]);
    }
    out
}

/// Membership in a frozen whitespace-separated word table.
fn in_word_table(table: &str, word: &str) -> bool {
    py_split_ws(table).contains(&word)
}

/// The character count a Python `len()` of a `str` answers.
fn char_len(text: &str) -> usize {
    text.chars().count()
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
/// Python's whitespace, by code point.
fn py_is_space_cp(cp: u32) -> bool {
    matches!(
        cp,
        0x09 | 0x0a | 0x0b | 0x0c | 0x0d | 0x20 | 0x1c | 0x1d | 0x1e | 0x1f | 0x85
    )
}

/// The code points of a str value, surrogates included (CP177).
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
        Value::Object(o) => match marker_key(v) {
            Some("$int") => "int".to_string(),
            Some("$bytes") => "bytes".to_string(),
            Some("$tuple") => "tuple".to_string(),
            Some("$set") => "set".to_string(),
            Some("$path") => "PosixPath".to_string(),
            Some("$utf16") | Some("$codepoints") => "str".to_string(),
            Some("$undefined") => "NoneType".to_string(),
            Some("$object") => o
                .get("$object")
                .and_then(Value::as_str)
                .unwrap_or("object")
                .to_string(),
            _ => "dict".to_string(),
        },
    }
}

/// The integer a Python int-compatible value carries: a JSON int, a bool (which
/// is an int) and a Python int too large for JSON, which crosses as the
/// recorder's `$int` marker. A value beyond i128 saturates, which only ever
/// answers a comparison the same way.
fn int_of(v: &Value) -> Option<i128> {
    match v {
        Value::Bool(b) => Some(i128::from(*b)),
        Value::Number(n) if !n.is_f64() => n
            .as_i64()
            .map(i128::from)
            .or_else(|| n.as_u64().map(|u| u as i128)),
        Value::Object(o) if o.len() == 1 => {
            let text = o.get("$int")?.as_str()?;
            Some(match text.parse::<i128>() {
                Ok(value) => value,
                Err(_) => {
                    if text.starts_with('-') {
                        i128::MIN
                    } else {
                        i128::MAX
                    }
                }
            })
        }
        _ => None,
    }
}

/// Python `type(x) is int` for the value gates: a bool is a bool, not an int.
fn is_int(v: &Value) -> bool {
    match v {
        Value::Number(n) => !n.is_f64(),
        Value::Object(o) => o.len() == 1 && o.get("$int").is_some(),
        _ => false,
    }
}

/// The items a Python `for` loop sees, in order, or the interpreter's own
/// "not iterable" refusal for a value that is not a sequence, a set, a mapping
/// or text.
fn py_iter(v: &Value) -> Result<Vec<Value>, String> {
    let refused = |name: &str| format!("TypeError: '{name}' object is not iterable");
    Ok(match v {
        Value::Array(items) => items.clone(),
        Value::String(text) => text.chars().map(|c| json!(c.to_string())).collect(),
        Value::Object(_) => match marker_key(v) {
            Some("$bytes") => marker_bytes(v)
                .unwrap_or_default()
                .into_iter()
                .map(|b| json!(b))
                .collect(),
            Some("$tuple") | Some("$set") => marker_items(v).cloned().unwrap_or_default(),
            Some("$dict") => dict_items(v).into_iter().map(|(k, _)| k).collect(),
            // A lone-surrogate str iterates its characters, each one a str
            // value (CP177: the marker itself when a surrogate rides along).
            Some("$utf16") | Some("$codepoints") => str_cps(v)
                .into_iter()
                .map(|cp| match char::from_u32(cp) {
                    Some(c) => json!(c.to_string()),
                    None => json!({"$codepoints": [cp]}),
                })
                .collect(),
            Some("$int") => return Err(refused("int")),
            Some("$path") => return Err(refused("PosixPath")),
            Some("$undefined") => return Err(refused("NoneType")),
            Some("$num") | Some("$float") => return Err(refused("float")),
            _ => v
                .as_object()
                .map(|o| o.keys().cloned().map(Value::String).collect())
                .unwrap_or_default(),
        },
        Value::Null => return Err(refused("NoneType")),
        Value::Bool(_) => return Err(refused("bool")),
        Value::Number(_) => return Err(refused(&type_name(v))),
    })
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// The frozen `language_code` validator, transcribed verbatim.
///
/// A non-string is refused, the trimmed value is lower-cased, `-` becomes `_`,
/// only a 2/3-letter ISO shape is accepted, the frozen alias table is applied
/// and a 2-letter result outside the frozen ISO 639-1 vocabulary is refused.
/// Placeholders such as `zz` are rejected rather than treated as a language
/// whose model is unavailable.
pub fn language_code(code: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen `_normalize` (strip, lower-case, `-` to `_`) on the code
    // points, so a lone surrogate survives to refuse the shape (CP177).
    let points = match &code {
        Value::String(text) => text.chars().map(|c| c as u32).collect::<Vec<_>>(),
        v if is_str_value(v) => str_cps(v),
        _ => return Err(format!("ValueError: {CHOOSE_CODE_REFUSAL}")),
    };
    let points: Vec<u32> = points
        .into_iter()
        .skip_while(|cp| py_is_space_cp(*cp))
        .collect::<Vec<_>>();
    let mut end = points.len();
    while end > 0 && py_is_space_cp(points[end - 1]) {
        end -= 1;
    }
    let points: Vec<u32> = points[..end]
        .iter()
        .map(|&cp| {
            if cp == b'-' as u32 {
                b'_' as u32
            } else if (0x41..=0x5a).contains(&cp) {
                cp + 0x20
            } else {
                cp
            }
        })
        .collect();
    // The frozen `_ISO_CODE` (`[a-z]{2,3}`) fullmatch: 2 or 3 ASCII letters,
    // and a surrogate code point is not one.
    if !(2..=3).contains(&points.len()) || !points.iter().all(|cp| (0x61..=0x7a).contains(cp)) {
        return Err(format!("ValueError: {ISO_SHAPE_REFUSAL}"));
    }
    let value: String = points.iter().filter_map(|&cp| char::from_u32(cp)).collect();
    let normalized = LANGUAGE_ALIASES
        .iter()
        .find(|(alias, _)| *alias == value.as_str())
        .map_or(value.clone(), |(_, code)| (*code).to_string());
    if char_len(&normalized) == 2 && !in_word_table(ISO_639_1, &normalized) {
        return Err(format!("ValueError: Unknown ISO language code: {value}"));
    }
    Ok(json!(normalized))
}

/// The frozen `_normalize_spoken_lang` decision, verbatim.
///
/// DVB ISO3 codes, Whisper ISO2 codes and NLLB script tags compare equally, so
/// `deu`, `de` and `deu_Latn` are one language. A non-string, an invalid ISO
/// code and the two non-language sentinels (`auto` is a speech-detection mode,
/// `und` is the DVB "undefined") all answer ``None``: an absent language is
/// never a guessed language.
pub fn spoken_language_code(value: serde_json::Value) -> Result<serde_json::Value, String> {
    // The frozen reads on the code points, so a lone surrogate reaches the
    // language validator instead of being dropped (CP177).
    let text = match &value {
        Value::String(text) => text.clone(),
        v if is_str_value(v) => {
            let mut points = str_cps(v);
            while points.first().is_some_and(|cp| py_is_space_cp(*cp)) {
                points.remove(0);
            }
            while points.last().is_some_and(|cp| py_is_space_cp(*cp)) {
                points.pop();
            }
            if let Some(at) = points.iter().position(|cp| *cp == b'_' as u32)
                && at == 3
            {
                points.truncate(at);
            }
            if points.iter().any(|cp| !(0x20..=0x7e).contains(cp)) {
                return Ok(Value::Null);
            }
            points.iter().filter_map(|&cp| char::from_u32(cp)).collect()
        }
        _ => return Ok(Value::Null),
    };
    // The frozen `value.strip()` before the script-tag strip.
    let trimmed = py_strip(&text).unwrap_or(text);
    // The frozen script-tag strip: only a 3-letter prefix before the first `_`
    // is a language tag, not a whole tag.
    let candidate = match trimmed.split_once('_') {
        Some((head, _)) if char_len(head) == 3 => head.to_string(),
        _ => trimmed,
    };
    let requested = match language_code(json!(candidate)) {
        Ok(normalized) => normalized,
        Err(_) => return Ok(Value::Null),
    };
    let answer = requested.as_str().unwrap_or_default().to_string();
    if NON_LANGUAGE_CODES.contains(&answer.as_str()) {
        return Ok(Value::Null);
    }
    Ok(json!(answer))
}

/// The frozen `_tokens` bound, verbatim, on the recorded value.
pub fn speech_tokens(text: serde_json::Value) -> Result<serde_json::Value, String> {
    let tokens = tokens_of(&text)?;
    Ok(json!(tokens))
}

/// The frozen verdict decision: matching/conflicting/unknown only.
///
/// Not a semantic and not a timestamp guarantee. The language gate comes
/// first: a caption set in a different language than the heard audio stays
/// UNKNOWN rather than being reported as a false mismatch, so translated or
/// unrelated-language subtitles are never confused with a broadcaster error.
/// Then the evidence bounds: fewer than five tokens on either side is UNKNOWN.
/// Only then do the frozen thresholds apply — a strong lexical match, or a
/// combined similarity plus shared-word score, is MATCHING; three or more
/// content words on both sides with almost no overlap is CONFLICTING;
/// everything between stays UNKNOWN.
pub fn compare_text(
    teletext: serde_json::Value,
    spoken: serde_json::Value,
    teletext_language: serde_json::Value,
    spoken_language: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let broadcaster_lang = spoken_language_code(teletext_language)?;
    let audio_lang = spoken_language_code(spoken_language)?;
    // The frozen language gate: an absent language is never a guessed one, and
    // a different one is never a false mismatch.
    let known = |v: &Value| v.as_str().is_some_and(|text| !text.is_empty());
    if !known(&broadcaster_lang)
        || !known(&audio_lang)
        || broadcaster_lang.as_str() != audio_lang.as_str()
    {
        return Ok(json!(VERDICT_UNKNOWN));
    }
    let a = tokens_of(&teletext)?;
    let b = tokens_of(&spoken)?;
    if a.len() < MIN_TEXT_TOKENS || b.len() < MIN_TEXT_TOKENS {
        return Ok(json!(VERDICT_UNKNOWN));
    }
    let set_a: HashSet<&str> = a.iter().map(String::as_str).collect();
    let set_b: HashSet<&str> = b.iter().map(String::as_str).collect();
    let shared = set_a.intersection(&set_b).count();
    let common = shared as f64 / set_a.len().min(set_b.len()).max(1) as f64;
    let similarity = sequence_ratio(&a, &b)?;
    let content_a: HashSet<&str> = a
        .iter()
        .map(String::as_str)
        .filter(|w| char_len(w) >= CONTENT_WORD_MIN_LENGTH && !in_word_table(CONNECTOR_WORDS, w))
        .collect();
    let content_b: HashSet<&str> = b
        .iter()
        .map(String::as_str)
        .filter(|w| char_len(w) >= CONTENT_WORD_MIN_LENGTH && !in_word_table(CONNECTOR_WORDS, w))
        .collect();
    let lexical = content_a.intersection(&content_b).count() as f64
        / content_a.len().min(content_b.len()).max(1) as f64;
    if similarity >= SIMILARITY_MATCH_MIN
        || (lexical >= LEXICAL_MATCH_MIN && common >= COMMON_MATCH_MIN)
    {
        return Ok(json!(VERDICT_MATCHING));
    }
    if content_a.len() >= CONFLICT_CONTENT_WORDS
        && content_b.len() >= CONFLICT_CONTENT_WORDS
        && lexical <= LEXICAL_CONFLICT_MAX
        && similarity < SIMILARITY_CONFLICT_MAX
    {
        return Ok(json!(VERDICT_CONFLICTING));
    }
    Ok(json!(VERDICT_UNKNOWN))
}

/// The frozen CRC-32/MPEG-2 check, verbatim: a section whose CRC does not
/// resolve to zero is silently dropped, so a corrupt or foreign section can
/// never publish a teletext page. This is the only checksum the frozen parser
/// accepts.
pub fn mpeg_crc32(data: serde_json::Value) -> Result<serde_json::Value, String> {
    let mut result: u32 = 0xffff_ffff;
    for byte in py_iter(&data)? {
        let Some(value) = int_of(&byte) else {
            return Err(format!(
                "TypeError: unsupported operand type(s) for <<: '{}' and 'int'",
                type_name(&byte)
            ));
        };
        // `result ^= byte << 24`, then the frozen 8 rounds, each closing with
        // the frozen `& 0xffffffff`: only the low 32 bits survive, exactly as
        // the interpreter's arbitrary-precision ints leave them.
        result ^= (value << 24) as u32;
        for _ in 0..8 {
            let poly = if result & 0x8000_0000 != 0 {
                0x04c1_1db7
            } else {
                0
            };
            result = result.wrapping_shl(1) ^ poly;
        }
    }
    Ok(json!(result))
}

/// The frozen `teletext_from_clip` page gate, verbatim.
///
/// ``'subtitle'`` is FFmpeg/libzvbi's special selector for broadcaster-marked
/// caption pages. Anything else must be a real ``int`` inside the frozen 100–899
/// window — never an arbitrary Teletext page 150 news page read as speech, and
/// never a float, a bool or a string digit that merely looks like a page.
pub fn teletext_page_allowed(page: serde_json::Value) -> Result<serde_json::Value, String> {
    let allowed = if is_str_value(&page) {
        let text = if let Value::String(s) = &page {
            s.clone()
        } else {
            str_codepoints(&page).into_iter().collect()
        };
        text == TELETEXT_SUBTITLE_SELECTOR
    } else if is_int(&page) {
        let value = int_of(&page).unwrap_or_default();
        (TELETEXT_PAGE_MIN as i128..=TELETEXT_PAGE_MAX as i128).contains(&value)
    } else {
        false
    };
    Ok(json!(allowed))
}

/// The frozen `_sub_stream` stream decision, verbatim.
///
/// Only a ``dvb_teletext`` stream of the SAME tuned service is returned, and
/// when the operator selected a PID, only that PID. The frozen last sentence is
/// the contract: never fall back to another language or PID after a user's
/// selection — the answer is ``None`` instead.
pub fn teletext_stream_index(
    streams: serde_json::Value,
    teletext_pid: Option<serde_json::Value>,
) -> Result<serde_json::Value, String> {
    // An absent argument and an explicit `None` are the same decision here: the
    // frozen `is not None` gate is closed for both.
    let pid = teletext_pid.filter(|value| !value.is_null());
    for stream in py_iter(&streams)? {
        let codec = match stream_get(&stream, "codec_name")? {
            Some(entry) => entry.clone(),
            None => Value::Null,
        };
        if codec.as_str() != Some("dvb_teletext") {
            continue;
        }
        if let Some(pid) = &pid {
            let given = stream_get(&stream, "id")?.cloned().unwrap_or(Value::Null);
            // The frozen `except (TypeError, ValueError): continue`.
            if pid_differs(&given, pid).unwrap_or(true) {
                continue;
            }
        }
        return match dict_get(&stream, "index") {
            Some(index) => Ok(index.clone()),
            None => Err("KeyError: 'index'".to_string()),
        };
    }
    // Never fall back to another language/PID after a user's selection.
    Ok(Value::Null)
}

/// The frozen `stream.get(name)`: the mapping entry, or the interpreter's
/// AttributeError for a value that is not a mapping.
fn stream_get<'a>(stream: &'a Value, name: &str) -> Result<Option<&'a Value>, String> {
    if is_dict(stream) {
        Ok(dict_get(stream, name))
    } else {
        Err(format!(
            "AttributeError: '{}' object has no attribute 'get'",
            type_name(stream)
        ))
    }
}
