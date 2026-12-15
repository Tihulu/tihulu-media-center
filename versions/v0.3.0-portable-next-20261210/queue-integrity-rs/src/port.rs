//! The Rust port of the two frozen queue-integrity decisions.

#![forbid(unsafe_code)]

use pyo3::prelude::*;
use pyo3::types::{PyFloat, PyList, PyString};

// ---------------------------------------------------------------------------
// Frozen constants (quoted verbatim from queue_integrity.py)
// ---------------------------------------------------------------------------

#[allow(dead_code)]
const TS_PACKET_BYTES: usize = 188;
#[allow(dead_code)]
const MIN_CLIP_PACKETS: usize = 300;
#[allow(dead_code)]
const MAX_TS_BYTES: usize = 24 * 1024 * 1024;
#[allow(dead_code)]
const DAMAGED_CRITICAL_GAPS: usize = 3;
#[allow(dead_code)]
const DAMAGED_INVALID_PACKETS: usize = 12;
#[allow(dead_code)]
const SEGMENT_QUALITY_KEYS: [&str; 4] = ["invalid", "duplicates", "gaps", "critical_gaps"];

// Regex patterns (exact from Python)
// Note: Rust regex doesn't support look-ahead, so SPELLED_TESTSEITE is implemented manually
// Python uses re.IGNORECASE, so we add (?i) flag
const TEST_PAGE_ONLY_PATTERN: &str = r"(?i)^\s*(?:testseite|t[\s.\-]+e[\s.\-]+s[\s.\-]+t[\s.\-]+s[\s.\-]+e[\s.\-]+i[\s.\-]+t[\s.\-]+e)\s*[:.\-]?\s*$";

/// Check if the text starts with the spelled-out TESTSEITE pattern.
/// Python regex: ^\s*T[\s.\-]+E[\s.\-]+S[\s.\-]+T[\s.\-]+S[\s.\-]+E[\s.\-]+I[\s.\-]+T[\s.\-]+E(?=\s|[,.!?;:\u2013\u2014]|$)[\s,.:;!\?\-\u2013\u2014]*
fn match_spelled_testseite(text: &str) -> Option<usize> {
    let chars: Vec<char> = text.chars().collect();
    let mut i = 0;
    let len = chars.len();

    // Skip leading whitespace
    while i < len && chars[i].is_whitespace() {
        i += 1;
    }

    // Pattern: T <sep> E <sep> S <sep> T <sep> S <sep> E <sep> I <sep> T <sep> E
    // Where <sep> is one or more of [\s.\-]
    // After final E: look-ahead for boundary (\s|[,.!?;:\u2013\u2014]|$)
    // Then consume trailing [\s,.:;!\?\-\u2013\u2014]*

    let expected_letters = ['T', 'E', 'S', 'T', 'S', 'E', 'I', 'T', 'E'];
    let mut pos = i;

    for (idx, &expected) in expected_letters.iter().enumerate() {
        if pos >= len {
            return None;
        }
        // Case-insensitive match
        if !chars[pos].eq_ignore_ascii_case(&expected) {
            return None;
        }
        pos += 1;

        // If not the last letter, require at least one separator
        if idx < expected_letters.len() - 1 {
            let mut has_sep = false;
            while pos < len {
                let c = chars[pos];
                if c.is_whitespace() || c == '.' || c == '-' {
                    has_sep = true;
                    pos += 1;
                } else {
                    break;
                }
            }
            if !has_sep {
                return None;
            }
        }
    }

    // After final E, check look-ahead boundary
    // Boundary is: whitespace, punctuation [,.!?;:\u2013\u2014], or end of string
    let has_boundary = pos >= len
        || chars[pos].is_whitespace()
        || matches!(
            chars[pos],
            ',' | '.' | '!' | '?' | ';' | ':' | '\u{2013}' | '\u{2014}'
        );

    if !has_boundary {
        return None;
    }

    // Now consume trailing separators: [\s,.:;!\?\-\u2013\u2014]*
    while pos < len {
        let c = chars[pos];
        if c.is_whitespace()
            || matches!(
                c,
                ',' | '.' | ':' | ';' | '!' | '?' | '-' | '\u{2013}' | '\u{2014}'
            )
        {
            pos += 1;
        } else {
            break;
        }
    }

    Some(chars[..pos].iter().map(|c| c.len_utf8()).sum())
}

/// `_number` defaults only on the three numeric conversion errors it catches.
fn number(value: &Bound<'_, PyAny>, default: f64) -> PyResult<f64> {
    use pyo3::exceptions::{PyOverflowError, PyTypeError, PyValueError};
    let py = value.py();
    match py.get_type::<PyFloat>().call1((value,)) {
        Ok(result) => result.extract(),
        Err(e)
            if e.is_instance_of::<PyTypeError>(py)
                || e.is_instance_of::<PyValueError>(py)
                || e.is_instance_of::<PyOverflowError>(py) =>
        {
            Ok(default)
        }
        Err(e) => Err(e),
    }
}

fn attribute<'py>(segment: &Bound<'py, PyAny>, name: &str) -> PyResult<Option<Bound<'py, PyAny>>> {
    match segment.getattr(name) {
        Ok(value) => Ok(Some(value)),
        Err(e) if e.is_instance_of::<pyo3::exceptions::PyAttributeError>(segment.py()) => Ok(None),
        Err(e) => Err(e),
    }
}

fn enabled(value: Option<&Bound<'_, PyAny>>) -> PyResult<bool> {
    value.map_or(Ok(false), |v| v.is_truthy())
}

/// Iterate the caller's actual Python objects: `getattr` differs from dict lookup,
/// and accepted entries must keep their identity.
pub fn accepted_whisper_segments<'py>(
    segments: &Bound<'py, PyAny>,
    source_language: Option<&Bound<'py, PyAny>>,
    detected_probability: Option<&Bound<'py, PyAny>>,
    music_mode: Option<&Bound<'py, PyAny>>,
    speech_priority: Option<&Bound<'py, PyAny>>,
) -> PyResult<(Bound<'py, PyList>, Option<&'static str>)> {
    let accepted = PyList::empty(segments.py());
    if source_language.map_or(Ok(true), |v| v.eq("auto"))?
        && let Some(prob) = detected_probability
        && number(prob, 0.)? < 0.50
    {
        return Ok((accepted, Some("uncertain_auto_detect_language")));
    }
    let mut first_reason = None;
    for segment in segments.try_iter()? {
        let segment = segment?;
        let Some(text) = attribute(&segment, "text")? else {
            continue;
        };
        if !text.is_truthy()? {
            continue;
        }
        let text = text.str()?.call_method0("strip")?;
        if !text.is_truthy()? {
            continue;
        }
        let token_count = text.call_method0("split")?.len()?;
        let field =
            |key, default| attribute(&segment, key)?.map_or(Ok(default), |v| number(&v, default));
        let no_speech = field("no_speech_prob", 0.)?;
        let logprob = field("avg_logprob", 0.)?;
        let compression = field("compression_ratio", 0.)?;
        let start = field("start", 0.)?;
        let end = field("end", start)?;
        let duration = (end - start).max(0.);
        let mut reason = None;
        let confident_mixed_dialogue = enabled(speech_priority)?
            && !enabled(music_mode)?
            && token_count >= 4
            && duration >= 1.2
            && no_speech < 0.78
            && logprob >= -0.38
            && compression <= 2.5;

        let silence_limit = if enabled(music_mode)? { 0.87 } else { 0.65 };

        // First condition: probable_silence_or_background_audio
        if (no_speech >= silence_limit && !confident_mixed_dialogue)
            || (!enabled(music_mode)? && no_speech >= 0.43 && logprob < -0.35)
        {
            reason = Some("probable_silence_or_background_audio");
        }
        // Second condition: low_ASR_confidence
        else if logprob < -1.0 {
            reason = Some("low_ASR_confidence");
        }
        // Third condition: repetitive_ASR_hallucination
        else if compression > 2.8 {
            reason = Some("repetitive_ASR_hallucination");
        }
        // Fourth condition: unverified_short_phrase
        else if !enabled(music_mode)?
            && token_count <= 3
            && duration < 1.1
            && (no_speech > 0.18 || logprob < -0.40)
            && !(enabled(speech_priority)?
                && duration >= 0.65
                && no_speech < 0.48
                && logprob >= -0.18)
        {
            reason = Some("unverified_short_phrase");
        }
        // Fifth condition: unverified_short_numeric_phrase
        else if !enabled(music_mode)?
            && token_count <= 3
            && has_two_digits(&text)?
            && (no_speech > 0.12 || logprob < -0.35 || duration < 1.3)
        {
            reason = Some("unverified_short_numeric_phrase");
        }

        if let Some(reason) = reason {
            first_reason.get_or_insert(reason);
        } else {
            accepted.append(segment)?;
        }
    }
    let reason = accepted
        .is_empty()
        .then_some(first_reason.unwrap_or("no_speech_detected"));
    Ok((accepted, reason))
}

fn has_two_digits(text: &Bound<'_, PyAny>) -> PyResult<bool> {
    let mut digits = 0;
    for c in text.try_iter()? {
        if c?.call_method0("isdigit")?.is_truthy()? {
            digits += 1;
            if digits == 2 {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

pub fn strip_test_page_artifact<'py>(
    text: &Bound<'py, PyAny>,
    broadcaster: Option<&Bound<'py, PyAny>>,
) -> PyResult<(Bound<'py, PyAny>, bool)> {
    let Ok(string) = text.cast::<PyString>() else {
        return Ok((text.clone(), false));
    };
    if string.is_empty()? {
        return Ok((text.clone(), false));
    }
    // Lone surrogates cannot be regex letters or whitespace. Use the lossy
    // view for matching, but slice the original string by character count.
    let view = string.to_string_lossy();
    if enabled(broadcaster)?
        && regex::Regex::new(TEST_PAGE_ONLY_PATTERN)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?
            .is_match(&view)
    {
        return Ok((PyString::new(text.py(), "").into_any(), true));
    }
    if let Some(end) = match_spelled_testseite(&view) {
        let start = view[..end].chars().count() as isize;
        let slice = pyo3::types::PySlice::new(text.py(), start, isize::MAX, 1);
        return Ok((text.get_item(slice)?.call_method0("strip")?, true));
    }
    Ok((text.clone(), false))
}
