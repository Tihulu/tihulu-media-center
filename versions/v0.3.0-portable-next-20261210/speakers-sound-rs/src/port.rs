//! Bounded offline speaker and sound decisions from speakers_sound.py.
#![forbid(unsafe_code)]
use crate::pyconv::{ToPy, float, special_float};
use pyo3::{
    prelude::*,
    types::{PyDict, PyFloat, PyInt, PyList, PyString, PyTuple},
};
use serde_json::{Value, json};

type Decision<T> = Result<T, String>;
fn seq(v: &Value) -> Option<&Vec<Value>> {
    v.as_array().or_else(|| v.get("$tuple")?.as_array())
}
fn num(v: &Value) -> Option<f64> {
    v.as_f64()
        .or_else(|| v.as_bool().map(|b| if b { 1.0 } else { 0.0 }))
        .or_else(|| special_float(v))
        .or_else(|| v.get("$int")?.as_str()?.parse().ok())
}
fn bytes(v: &Value) -> Option<&Vec<Value>> {
    v.get("$bytes")?.as_array()
}
pub fn decode_mono_wave(pcm: Value) -> Decision<Value> {
    let Some(raw) = bytes(&pcm) else {
        return Ok(json!([]));
    };
    if raw.len() % 4 != 0 {
        return Ok(json!([]));
    }
    let sample = |a: &Value, b: &Value| {
        i16::from_le_bytes([
            a.as_u64().unwrap_or_default() as u8,
            b.as_u64().unwrap_or_default() as u8,
        ]) as f64
    };
    Ok(Value::Array(
        raw.as_chunks::<4>()
            .0
            .iter()
            .map(|[a, b, c, d]| float((sample(a, b) + sample(c, d)) / 65536.0))
            .collect(),
    ))
}
fn energy(segment: &[Value]) -> Decision<f64> {
    if segment.is_empty() {
        return Ok(0.0);
    }
    let mut total = 0.0;
    for value in segment {
        let Some(x) = num(value) else { return Ok(0.0) };
        if let Some(integer) = value.as_i64() {
            total += i128::from(integer).pow(2) as f64;
            continue;
        }
        if value.get("$int").is_some() {
            // int * int is exact before the float accumulator converts it.
            let square = Python::attach(|py| {
                let int = value.to_py(py)?;
                int.bind(py).mul(int.bind(py))?.extract::<f64>()
            })
            .map_err(|e| e.to_string())?;
            total += square;
            continue;
        }
        if !x.is_finite() {
            return Ok(0.0);
        }
        total += x * x;
    }
    Ok((total / segment.len() as f64).sqrt())
}
pub fn rms(segment: Value) -> Decision<f64> {
    seq(&segment).map_or(Ok(0.0), |s| energy(s))
}
pub fn vad_ok(segment: Value) -> Decision<bool> {
    Ok(rms(segment)? >= 0.016)
}
fn typename(v: &Value) -> &str {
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
        Value::Object(_) if special_float(v).is_some() => "float",
        Value::Object(_) => [
            ("$bytes", "bytes"),
            ("$tuple", "tuple"),
            ("$set", "set"),
            ("$int", "int"),
            ("$utf16", "str"),
            ("$codepoints", "str"),
            ("$path", "PosixPath"),
        ]
        .into_iter()
        .find(|(k, _)| v.get(k).is_some())
        .map_or("dict", |(_, t)| t),
    }
}
pub fn scan_voice_windows(wave: Value, seconds: Value) -> Decision<Value> {
    let Some(samples) = seq(&wave) else {
        return Ok(json!([]));
    };
    let limit = if seconds.is_null() {
        float(samples.len() as f64 / 16000.0)
    } else {
        seconds
    };
    let mut windows = Vec::new();
    for start in (0..samples.len().saturating_sub(25600) + 1).step_by(12800) {
        let end = (start + 25600).min(samples.len());
        let segment = &samples[start..end];
        if segment.len() < 12800 || energy(segment)? < 0.016 {
            continue;
        }
        let time = end as f64 / 16000.0;
        let bound = num(&limit).ok_or_else(|| {
            format!(
                "TypeError: '<' not supported between instances of 'float' and '{}'",
                typename(&limit)
            )
        })?;
        let last = if time < bound {
            float(time)
        } else {
            limit.clone()
        };
        let part = if wave.is_array() {
            json!(segment)
        } else {
            json!({"$tuple":segment})
        };
        windows.push(json!({"$tuple":[float(start as f64/16000.0),last,part]}));
        if windows.len() == 18 {
            break;
        }
    }
    Ok(windows.into())
}

// The tracker is caller-owned state. Keep its actual assign method, including
// side effects, and use Python arithmetic for its index and timestamp types.
pub fn cluster_windows(
    windows: Bound<'_, PyAny>,
    tracker: Bound<'_, PyAny>,
    channel: Bound<'_, PyAny>,
    max_seconds: Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    let py = windows.py();
    let builtins = py.import("builtins")?;
    let slice = builtins.getattr("slice")?.call1((18,))?;
    let result = PyList::empty(py);
    let zero = 0_i64.into_pyobject(py)?;
    let mut previous: Option<Bound<'_, PyDict>> = None;
    for row in windows.get_item(slice)?.try_iter()? {
        let row = row?;
        let mut iter = row.try_iter().map_err(|_| {
            pyo3::exceptions::PyTypeError::new_err(format!(
                "cannot unpack non-iterable {} object",
                row.get_type()
                    .name()
                    .map(|name| name.to_string())
                    .unwrap_or_default()
            ))
        })?;
        let items = iter.by_ref().take(4).collect::<PyResult<Vec<_>>>()?;
        let [start, end, vector] = items.as_slice() else {
            let msg = if items.len() > 3 {
                "too many values to unpack (expected 3)".into()
            } else {
                format!(
                    "not enough values to unpack (expected 3, got {})",
                    items.len()
                )
            };
            return Err(pyo3::exceptions::PyValueError::new_err(msg));
        };
        let numeric =
            |x: &Bound<'_, PyAny>| x.is_instance_of::<PyInt>() || x.is_instance_of::<PyFloat>();
        if !numeric(start)
            || !numeric(end)
            || !zero.le(start)?
            || !start.lt(end)?
            || !end.le(max_seconds.add(0.01)?)?
        {
            continue;
        }
        let index = tracker.call_method1("assign", (vector, &channel))?;
        if index.is_none() {
            continue;
        }
        let id = PyString::new(py, "SPEAKER_{:02d}").call_method1("format", (index,))?;
        let middle = start.add(end)?.div(2)?;
        let first = builtins.getattr("max")?.call1((0.0, middle.sub(0.4)?))?;
        let last = builtins
            .getattr("min")?
            .call1((&max_seconds, middle.add(0.4)?))?;
        let round = builtins.getattr("round")?;
        if let Some(prev) = &previous
            && prev.as_any().get_item("id")?.eq(&id)?
            && first.sub(prev.as_any().get_item("end")?)?.le(0.15)?
        {
            prev.set_item("end", round.call1((last, 3))?)?;
        } else {
            let turn = PyDict::new(py);
            turn.set_item("start", round.call1((first, 3))?)?;
            turn.set_item("end", round.call1((last, 3))?)?;
            turn.set_item("id", id)?;
            result.append(&turn)?;
            previous = Some(turn);
        }
    }
    Ok(result.into_any().unbind())
}
pub fn speaker_pcm_ok(length: Option<usize>) -> bool {
    length.is_some_and(|n| (32000..=4_000_000).contains(&n) && n % 2 == 0)
}
fn pcm_gate(length: Option<usize>, message: &str) -> Decision<()> {
    if speaker_pcm_ok(length) {
        Ok(())
    } else {
        Err(format!("ValueError: {message}"))
    }
}
pub fn speaker_pcm_gate(length: Option<usize>) -> Decision<()> {
    pcm_gate(length, "Invalid mono PCM broadcast audio")
}
pub fn separation_pcm_gate(length: Option<usize>) -> Decision<()> {
    pcm_gate(length, "Expected bounded s16le mono 32-kHz PCM")
}
pub fn acoustic_pcm_gate(length: Option<usize>) -> Decision<()> {
    pcm_gate(length, "Expected 32kHz mono s16le audio")
}
pub fn speaker_provider(provider: Value) -> Decision<String> {
    match provider.as_str() {
        Some(s @ ("resemblyzer" | "pyannote")) => Ok(s.into()),
        _ => Err("ValueError: Unknown offline speaker provider".into()),
    }
}
const SOURCE: &str = "AST AudioSet";
fn field<'a>(v: &'a Value, k: &str) -> &'a Value {
    if let Some(pairs) = v.get("$dict").and_then(Value::as_array) {
        return pairs
            .iter()
            .find(|pair| pair[0] == k)
            .map_or(&Value::Null, |pair| &pair[1]);
    }
    &v[k]
}
fn folded(text: &str) -> Decision<String> {
    Python::attach(|py| {
        PyString::new(py, text)
            .call_method0("casefold")?
            .extract::<String>()
    })
    .map_err(|e| e.to_string())
}
pub fn classify_event_scores(pairs: Value) -> Decision<Value> {
    let mut outputs: Vec<(&str, Value, f64)> = Vec::new();
    if let Some(rows) = pairs.as_array() {
        for item in rows.iter().take(60) {
            let Some(label) = field(item, "label").as_str() else {
                continue;
            };
            let raw = folded(label)?;
            let confidence = field(item, "confidence");
            let Some(score) = num(confidence) else {
                continue;
            };
            if !(0.8..=1.0).contains(&score) {
                continue;
            }
            let kind = match raw.trim_matches(python_space) {
                "music" | "musical instrument" => "music",
                "humming" | "hum" => "hum",
                "applause" | "clapping" => "applause",
                "laughter" | "laughing" => "laughter",
                "noise" | "white noise" => "noise",
                _ => continue,
            };
            if let Some(entry) = outputs.iter_mut().find(|e| e.0 == kind) {
                if score >= entry.2 {
                    *entry = (kind, confidence.clone(), score)
                }
            } else {
                outputs.push((kind, confidence.clone(), score))
            }
        }
    }
    outputs.sort_by(|a, b| b.2.total_cmp(&a.2));
    Ok(Value::Array(
        outputs
            .into_iter()
            .take(2)
            .map(|(k, v, _)| json!({"type":k,"confidence":v,"source":SOURCE}))
            .collect(),
    ))
}
pub fn voice_prediction(probabilities: Value, age_score: Value) -> Decision<Value> {
    let Some([a, b, c]) = probabilities.as_array().map(Vec::as_slice) else {
        return Ok(Value::Null);
    };
    let (Some(a), Some(b), Some(c)) = (num(a), num(b), num(c)) else {
        return Ok(Value::Null);
    };
    let values = [a, b, c];
    if values
        .iter()
        .any(|&v| !v.is_nan() && !(0.0..=1.0).contains(&v))
    {
        return Ok(Value::Null);
    }
    let mut best = 0;
    for i in 1..3 {
        if values[i] > values[best] {
            best = i
        }
    }
    let mut ranked = values;
    if values.iter().any(|v| v.is_nan()) {
        // NaN breaks total ordering; keep the interpreter's stable sort,
        // including its handling of descending runs for reverse=True.
        ranked = Python::attach(|py| {
            let list = PyList::new(py, values)?;
            let kwargs = PyDict::new(py);
            kwargs.set_item("reverse", true)?;
            list.call_method("sort", (), Some(&kwargs))?;
            list.extract::<[f64; 3]>()
        })
        .map_err(|e| e.to_string())?;
    } else {
        ranked.sort_by(|a, b| b.partial_cmp(a).unwrap_or(std::cmp::Ordering::Equal));
    }
    let score = ranked[0];
    if score < (if best == 0 { 0.95 } else { 0.88 }) || score - ranked[1] < 0.25 {
        return Ok(Value::Null);
    }
    if best == 0
        && !age_score.is_null()
        && !num(&age_score).is_some_and(|n| (0.0..0.18).contains(&n))
    {
        return Ok(Value::Null);
    }
    Ok(
        json!({"voice_type":(["child","female","male"][best]),"voice_type_confidence":float(score),"voice_type_source":"audEERING 6-layer (perceived voice, noncommercial)"}),
    )
}
const KINDS: [&str; 5] = ["music", "hum", "applause", "laughter", "noise"];
fn prefix(events: &Value, language: &Value) -> Decision<String> {
    let Some(rows) = events.as_array() else {
        return Ok(String::new());
    };
    let names = match language
        .as_str()
        .unwrap_or_default()
        .to_lowercase()
        .as_str()
    {
        "de" => ["Musik", "Summen", "Applaus", "Lachen", "Geräusch"],
        "tr" => ["Müzik", "Mırıldanma", "Alkış", "Gülme", "Gürültü"],
        "fr" => [
            "Musique",
            "Fredonnement",
            "Applaudissements",
            "Rires",
            "Bruit",
        ],
        _ => ["Music", "Humming", "Applause", "Laughter", "Noise"],
    };
    let mut tags = Vec::new();
    for row in rows.iter().take(5) {
        let kind = field(row, "type");
        // Match Python's `kind not in VALID_SOUND_EVENTS` where VALID_SOUND_EVENTS is a frozenset:
        // - set (any): returns False, so condition is True → continue (skip row)
        // - dict/list: raises TypeError → propagate error
        // - bytes/tuple: hashable, returns False → continue (skip row)
        // - str: normal lookup
        match typename(kind) {
            "set" => continue, // Python: set in frozenset returns False
            "dict" | "list" => {
                // Python: raises TypeError
                return Err(format!("TypeError: unhashable type: '{}'", typename(kind)));
            }
            _ => {} // bytes, tuple, str, etc. fall through to normal comparison
        }
        let Some(index) = KINDS.iter().position(|k| kind == k) else {
            continue;
        };
        let score = field(row, "confidence");
        if score.is_boolean()
            || !num(score).is_some_and(|s| (0.80..=1.0).contains(&s))
            || field(row, "source") != SOURCE
            || tags.contains(&index)
        {
            continue;
        }
        tags.push(index);
        if tags.len() == 2 {
            break;
        }
    }
    Ok(tags
        .into_iter()
        .map(|i| format!("[{}]", names[i]))
        .collect::<Vec<_>>()
        .join(" "))
}
pub fn sound_prefix(events: Value, language: Value) -> Decision<String> {
    prefix(&events, &language)
}
pub fn decorate_caption(text: Value, events: Value, language: Value) -> Decision<Value> {
    if typename(&text) != "str" {
        return Ok(json!(""));
    }
    let tag = prefix(&events, &language)?;
    if tag.is_empty() {
        return Ok(text);
    }
    if let Some(s) = text.as_str() {
        return Ok(json!(if s.is_empty() {
            tag
        } else {
            format!("{tag}\n{s}")
        }));
    }
    let key = if text.get("$utf16").is_some() {
        "$utf16"
    } else {
        "$codepoints"
    };
    let mut units: Vec<Value> = format!("{tag}\n")
        .chars()
        .map(|c| json!(c as u32))
        .collect();
    units.extend(text[key].as_array().into_iter().flatten().cloned());
    Ok(json!({(key):units}))
}
// A shallow dict copy preserves references to words and translations. Target
// languages are Python mapping keys, including hashable non-string values.
pub fn decorate_result(result: Bound<'_, PyAny>, enabled: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    let py = result.py();
    let result = result
        .cast::<PyDict>()
        .map_err(|_| pyo3::exceptions::PyValueError::new_err("Expected caption result object"))?;
    let output = result.copy()?;
    let get = |key: &str| {
        result
            .get_item(key)
            .map(|v| v.unwrap_or_else(|| py.None().into_bound(py)))
    };
    let events = get("sound_events")?;
    if enabled.is_truthy()? && events.is_truthy()? {
        let events = crate::pyconv::from_py(&events).map_err(crate::error)?;
        let label = |lang: &Bound<'_, PyAny>| -> PyResult<String> {
            let language = if lang.is_truthy()? {
                lang.str()?.to_string()
            } else {
                "en".into()
            };
            prefix(&events, &json!(language)).map_err(crate::error)
        };
        let original = label(&get("source_language")?)?;
        let mut targets = get("target_languages")?;
        if !targets.is_truthy()? {
            let translations = get("translations")?;
            targets = if translations.is_truthy()? {
                translations.call_method0("keys")?
            } else {
                PyTuple::empty(py).into_any()
            }
        }
        let translations = PyDict::new(py);
        for lang in targets.try_iter()? {
            let lang = lang?;
            let tag = label(&lang)?;
            if !tag.is_empty() {
                translations.set_item(lang, tag)?
            }
        }
        if !original.is_empty() || !translations.is_empty() {
            let labels = PyDict::new(py);
            labels.set_item("original", original)?;
            labels.set_item("translations", translations)?;
            output.set_item("sound_event_lines", labels)?;
            let speech = get("original")?;
            output.set_item(
                "sound_event_only",
                !speech.is_truthy()? || !speech.str()?.call_method0("strip")?.is_truthy()?,
            )?;
            output.set_item("sound_labels_source", "AST AudioSet · approximate clip")?
        }
    }
    Ok(output.into_any().unbind())
}
fn python_space(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}
/// Keep the selected word dictionaries themselves, as the frozen slice does.
/// Python string operations preserve lone surrogates and Unicode casefolding.
pub fn accept_two_transcripts(results: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    let py = results.py();
    if !(results.is_instance_of::<PyList>() || results.is_instance_of::<PyTuple>())
        || results.len()? != 2
    {
        return Ok(py.None());
    }
    let builtins = py.import("builtins")?;
    let cleaned = PyList::empty(py);
    let mut bounds = [(0.0_f64, 0.0_f64); 2];
    let mut texts = Vec::new();
    let mut all_single = true;
    for (i, bound) in bounds.iter_mut().enumerate() {
        let item = results.get_item(i)?;
        let Ok(item) = item.cast::<PyDict>() else {
            return Ok(py.None());
        };
        let Some(text) = item.get_item("text")? else {
            return Ok(py.None());
        };
        if !text.is_instance_of::<PyString>() || !text.call_method0("strip")?.is_truthy()? {
            return Ok(py.None());
        }
        let Some(words) = item.get_item("words")? else {
            return Ok(py.None());
        };
        let Ok(words) = words.cast::<PyList>() else {
            return Ok(py.None());
        };
        let kept = PyList::empty(py);
        let mut last_end = 0.0;
        let mut count = 0;
        for word in words.iter() {
            let Ok(word) = word.cast::<PyDict>() else {
                continue;
            };
            if !word
                .get_item("text")?
                .is_some_and(|s| s.is_instance_of::<PyString>())
            {
                continue;
            }
            let (Some(start), Some(end)) = (word.get_item("start")?, word.get_item("end")?) else {
                continue;
            };
            let number =
                |x: &Bound<'_, PyAny>| x.is_instance_of::<PyInt>() || x.is_instance_of::<PyFloat>();
            if !number(&start)
                || !number(&end)
                || !start.ge(0)?
                || !start.le(&end)?
                || !end.le(60)?
            {
                continue;
            }
            last_end = end.extract()?;
            if count == 0 {
                bound.0 = start.extract()?;
            }
            if count < 180 {
                kept.append(word)?;
                bound.1 = last_end;
            }
            count += 1;
        }
        if count == 0
            || (count == 1
                && kept
                    .get_item(0)?
                    .get_item("text")?
                    .call_method0("strip")?
                    .len()?
                    < 3)
            || last_end - bound.0 < 0.18
        {
            return Ok(py.None());
        }
        let Some(language) = item.get_item("language")? else {
            return Ok(py.None());
        };
        if !language.is_instance_of::<PyString>() {
            return Ok(py.None());
        }
        all_single &= count == 1;
        let original = text
            .get_item(builtins.getattr("slice")?.call1((900,))?)?
            .call_method0("strip")?;
        let tokens = original.call_method0("casefold")?.call_method0("split")?;
        texts.push(PyString::new(py, " ").call_method1("join", (tokens,))?);
        let part = PyDict::new(py);
        part.set_item("speaker_index", i + 1)?;
        part.set_item("speaker_label", format!("[Voice {} · provisional]", i + 1))?;
        part.set_item("original", original)?;
        part.set_item("source_language", language)?;
        part.set_item("words", kept)?;
        part.set_item("translations", PyDict::new(py))?;
        part.set_item("first_word_s", bound.0)?;
        cleaned.append(part)?;
    }
    // Use the same standard library matching-block and autojunk rules.
    let ratio: f64 = py
        .import("difflib")?
        .getattr("SequenceMatcher")?
        .call1((py.None(), &texts[0], &texts[1]))?
        .call_method0("ratio")?
        .extract()?;
    let [a, b] = bounds;
    if ratio > 0.68 || all_single || a.1.min(b.1) - a.0.max(b.0) < 0.2 {
        return Ok(py.None());
    }
    if b.0 < a.0 {
        cleaned.reverse()?;
    }
    Ok(cleaned.into_any().unbind())
}
