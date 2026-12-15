//! The Rust port of `singing.py`.
//!
//! Every function is a faithful port of the frozen decision surface:
//! identical guard order, identical thresholds, identical strings. The
//! Python semantics that matter here (Python truthiness, the strict
//! `type(x) is bool` check) are reproduced in the helpers below.

#![forbid(unsafe_code)]

use serde_json::{Map, Value, json};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from singing.py)
// ---------------------------------------------------------------------------

/// The frozen dialogue-band conditioning for mixed dialogue + soundtrack
/// (speech_focus.py, 7821769…, line 14), quoted verbatim as the adjacent
/// literal pieces the original spells. It is a CONSTANT, not a tunable.
const DIALOGUE_FILTER: &str = concat!(
    "highpass=f=140,", // recorded-literal: quoted from speech_focus.py as adjacent literal pieces
    "lowpass=f=5200,",
    "equalizer=f=2000:width_type=h:width=1300:g=2.5,",
    "acompressor=threshold=0.10:ratio=2:attack=15:release=125"
);

/// The frozen refusal for a non-boolean preference, quoted verbatim.
const BOOLEAN_REFUSAL: &str = "Speech focus and singing preferences must be booleans";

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
        "Infinity" => Some(f64::INFINITY), // recorded-literal: the recorder's own encoding of a non-finite float, spelled by the bridge library
        "-Infinity" => Some(f64::NEG_INFINITY), // recorded-literal: the recorder's own encoding of a non-finite float, spelled by the bridge library
        "-0" => Some(-0.0),
        _ => None,
    }
}

// ---------------------------------------------------------------------------
// The ported decisions
// ---------------------------------------------------------------------------

/// Port of `ffmpeg_audio_filter` (`singing.py:87`).
///
/// `speech_priority` defaults to `False` in the source.
///
/// `music_transcription` defaults to `False` in the source.
pub fn ffmpeg_audio_filter(
    speech_priority: serde_json::Value,
    music_transcription: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // Both preferences must be real booleans; anything else is refused
    // with the frozen ValueError instead of being truthiness-coerced into
    // a silent behaviour change.
    if !matches!(speech_priority, Value::Bool(_)) || !matches!(music_transcription, Value::Bool(_))
    {
        return Err(format!("ValueError: {}", BOOLEAN_REFUSAL));
    }
    // Singing mode and dialogue mode are different. A caller attempting
    // both gets the existing singing behaviour rather than silent model
    // changes: no -af argument at all.
    if !truthy(&speech_priority) || truthy(&music_transcription) {
        return Ok(json!({"$tuple": []}));
    }
    Ok(json!({"$tuple": ["-af", DIALOGUE_FILTER]}))
}

/// Port of `whisper_vad_settings` (`singing.py:106`).
///
/// `speech_priority` defaults to `False` in the source.
///
/// `music_transcription` defaults to `False` in the source.
pub fn whisper_vad_settings(
    speech_priority: serde_json::Value,
    music_transcription: serde_json::Value,
) -> Result<serde_json::Value, String> {
    // Music transcription disables the VAD filter outright (None, not a
    // relaxed threshold); the frozen function does not re-validate the
    // flags and its truthiness behaviour is part of the preserved
    // contract.
    if truthy(&music_transcription) {
        return Ok(obj(vec![
            ("vad_filter", json!(false)),
            ("vad_parameters", Value::Null),
        ]));
    }
    if truthy(&speech_priority) {
        return Ok(obj(vec![
            ("vad_filter", json!(true)),
            (
                "vad_parameters",
                obj(vec![
                    ("threshold", json!(0.35)),
                    ("min_speech_duration_ms", json!(230)),
                    ("min_silence_duration_ms", json!(450)),
                    ("speech_pad_ms", json!(200)),
                ]),
            ),
        ]));
    }
    Ok(obj(vec![
        ("vad_filter", json!(true)),
        (
            "vad_parameters",
            obj(vec![
                ("threshold", json!(0.52)),
                ("min_speech_duration_ms", json!(350)),
                ("min_silence_duration_ms", json!(450)),
                ("speech_pad_ms", json!(180)),
            ]),
        ),
    ]))
}
