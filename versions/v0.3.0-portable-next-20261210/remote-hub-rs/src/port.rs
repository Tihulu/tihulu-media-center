//! The frozen remote hub's decision gates. Dynamic operations use the
//! interpreter's operand protocols (including their exception messages).
#![forbid(unsafe_code)]
use crate::pyconv;
use pyo3::{
    prelude::*,
    types::{PyBytes, PyDict, PyFloat, PyInt, PyString},
};
use serde_json::{Value, json};
type Answer = Result<Value, String>;
fn object<'p>(py: Python<'p>, v: &Value) -> PyResult<Bound<'p, PyAny>> {
    Ok(pyconv::to_py(py, v)?.into_bound(py))
}
fn encoded(v: &Bound<'_, PyAny>) -> PyResult<Value> {
    pyconv::from_py(v).map_err(crate::error)
}
fn interpret(f: impl FnOnce(Python<'_>) -> PyResult<Value>) -> Answer {
    Python::attach(f).map_err(|e| e.to_string())
}
fn refusal(text: &str) -> pyo3::PyErr {
    pyo3::exceptions::PyValueError::new_err(text.to_owned())
}
fn integer_between(v: &Value, min: i64, max: i64) -> bool {
    v.as_i64().is_some_and(|n| (min..=max).contains(&n))
}
pub fn native_pid_allowed(pid: Value) -> Answer {
    Ok(json!(integer_between(&pid, 1, 999999999)))
}
pub fn welle_port_allowed(port: Value) -> Answer {
    Ok(json!(integer_between(&port, 1024, 65535)))
}
pub fn hub_port_allowed(port: Value) -> Answer {
    welle_port_allowed(port)
}
pub fn bind_allowed(bind: Value, unsafe_lan: Value) -> Answer {
    Ok(json!(
        matches!(bind.as_str(), Some("127.0.0.1" | "::1" | "localhost"))
            || unsafe_lan.as_bool() == Some(true)
    ))
}
const MEDIA: &[&str] = &[
    ".mkv", ".mp4", ".webm", ".mov", ".avi", ".ts", ".mp3", ".flac", ".wav", ".m4a", ".ogg",
    ".opus", ".aac",
];
const IMAGE: &[&str] = &[".png", ".jpg", ".jpeg", ".webp"];
fn real_file(path: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(!path.call_method0("is_symlink")?.is_truthy()?
        && path.call_method0("is_file")?.is_truthy()?)
}
fn suffix<'p>(path: &Bound<'p, PyAny>) -> PyResult<Bound<'p, PyAny>> {
    path.getattr("suffix")?.call_method0("lower")
}
fn known_extension(ext: &Bound<'_, PyAny>, choices: &[&str]) -> bool {
    ext.extract::<String>()
        .is_ok_and(|s| choices.contains(&s.as_str()))
}
fn under_root(path: &Bound<'_, PyAny>, root: &Value) -> PyResult<bool> {
    path.call_method0("resolve")?
        .getattr("parents")?
        .contains(object(path.py(), root)?)
}
pub fn catalog_entry_allowed(path: Value, root: Value, extensions: Value) -> Answer {
    interpret(|py| {
        if path.is_null() || root.is_null() {
            return Ok(json!(false));
        }
        let path = object(py, &path)?;
        if !real_file(&path)? {
            return Ok(json!(false));
        }
        let ext = suffix(&path)?;
        let allowed = if extensions.is_null() {
            known_extension(&ext, MEDIA) || known_extension(&ext, IMAGE)
        } else {
            object(py, &extensions)?.contains(ext)?
        };
        Ok(json!(allowed && under_root(&path, &root)?))
    })
}
pub fn catalog_kind(path: Value) -> Answer {
    interpret(|py| {
        Ok(json!(
            if !path.is_null() && known_extension(&suffix(&object(py, &path)?)?, IMAGE) {
                "image"
            } else {
                "file"
            }
        ))
    })
}
fn sid_valid(s: &str) -> bool {
    let hex = s.strip_prefix("0x").unwrap_or(s);
    (1..=8).contains(&hex.len()) && hex.bytes().all(|b| b.is_ascii_hexdigit())
}
fn stream_valid(s: &str) -> bool {
    s.strip_prefix("/mp3/").is_some_and(|tail| {
        !tail.is_empty() && tail.bytes().all(|b| b.is_ascii_hexdigit() || b == b'x')
    })
}
pub fn dab_sid_allowed(sid: Value) -> Answer {
    Ok(json!(sid.as_str().is_some_and(sid_valid)))
}
pub fn dab_stream_allowed(stream: Value) -> Answer {
    Ok(json!(stream.as_str().is_some_and(stream_valid)))
}
fn service(entry: &Bound<'_, PyAny>) -> PyResult<Value> {
    let Ok(dict) = entry.cast::<PyDict>() else {
        return Ok(Value::Null);
    };
    let Some(sid) = dict
        .get_item("sid")?
        .and_then(|s| s.extract::<String>().ok())
        .filter(|s| sid_valid(s))
    else {
        return Ok(Value::Null);
    };
    let Some(url) = dict
        .get_item("url_mp3")?
        .and_then(|s| s.extract::<String>().ok())
        .filter(|s| stream_valid(s))
    else {
        return Ok(Value::Null);
    };
    let label = dict.get_item("label")?;
    let name = match label.as_ref().and_then(|v| v.cast::<PyDict>().ok()) {
        Some(labels) => labels.get_item("label")?,
        None => label,
    };
    let name = match name {
        Some(name) if name.is_truthy()? => encoded(
            &name
                .str()?
                .get_item(pyo3::types::PySlice::new(entry.py(), 0, 90, 1))?,
        )?,
        _ => json!(sid),
    };
    Ok(json!({"sid":sid,"url":url,"name":name}))
}
pub fn dab_entry(entry: Value) -> Answer {
    interpret(|py| service(&object(py, &entry)?))
}
fn services(entries: &Bound<'_, PyAny>) -> PyResult<Vec<Value>> {
    let mut result = Vec::new();
    if entries.is_truthy()? {
        for entry in entries.try_iter()? {
            let item = service(&entry?)?;
            if !item.is_null() {
                result.push(item);
                if result.len() >= 100 {
                    break;
                }
            }
        }
    }
    Ok(result)
}
pub fn dab_services(entries: Value) -> Answer {
    interpret(|py| Ok(Value::Array(services(&object(py, &entries)?)?)))
}
pub fn sniff_image(data: Value) -> Answer {
    interpret(|py| {
        let data = object(py, &data)?;
        let starts = |magic: &[u8]| {
            data.call_method1("startswith", (PyBytes::new(py, magic),))?
                .is_truthy()
        };
        if starts(b"\x89PNG\r\n\x1a\n")? {
            Ok(json!("image/png"))
        } else if starts(b"\xff\xd8\xff")? {
            Ok(json!("image/jpeg"))
        } else if starts(b"RIFF")? && data.cast::<PyBytes>()?.as_bytes().get(8..12) == Some(b"WEBP")
        {
            Ok(json!("image/webp"))
        } else {
            Err(refusal("Image data failed strict content sniffing"))
        }
    })
}
const IMAGE_CAP: i64 = 8 * 1024 * 1024;
pub fn image_gate(identifier: Value, path: Value, root: Value) -> Answer {
    interpret(|py| {
        let unavailable = || refusal("Approved image unavailable");
        if !object(py, &identifier)?.is_instance_of::<PyString>() || path.is_null() {
            return Err(unavailable());
        }
        let p = object(py, &path)?;
        if !real_file(&p)?
            || !known_extension(&suffix(&p)?, IMAGE)
            || !under_root(&p, &root)?
            || p.call_method0("stat")?.getattr("st_size")?.gt(IMAGE_CAP)?
        {
            return Err(unavailable());
        }
        Ok(path)
    })
}
pub fn slide_size_ok(size: Value) -> Answer {
    interpret(|py| Ok(json!(object(py, &size)?.le(3 * 1024 * 1024)?)))
}
pub fn segment_size_ok(size: Value) -> Answer {
    interpret(|py| Ok(json!(object(py, &size)?.le(IMAGE_CAP)?)))
}
pub fn recent_failures(attempts: Value, now: Value) -> Answer {
    interpret(|py| {
        let now = object(py, &now)?;
        let mut kept = Vec::new();
        for attempt in object(py, &attempts)?.try_iter()? {
            let x = attempt?;
            if now.sub(&x)?.lt(600)? {
                kept.push(encoded(&x)?);
            }
        }
        Ok(Value::Array(kept))
    })
}
pub fn pairing_allowed(attempts: Value, now: Value) -> Answer {
    Ok(json!(
        recent_failures(attempts, now)?
            .as_array()
            .is_some_and(|a| a.len() < 5)
    ))
}
pub fn pin_matches(expected: Value, supplied: Value) -> Answer {
    interpret(|py| {
        let supplied = object(py, &supplied)?;
        if !supplied.is_instance_of::<PyString>() {
            return Ok(json!(false));
        }
        encoded(
            &py.import("hmac")?
                .call_method1("compare_digest", (supplied, object(py, &expected)?))?,
        )
    })
}
fn numeric(n: &Bound<'_, PyAny>) -> bool {
    n.is_instance_of::<PyInt>() || n.is_instance_of::<PyFloat>()
}
pub fn session_live(session: Value, now: Value) -> Answer {
    interpret(|py| {
        let session = object(py, &session)?;
        let Ok(d) = session.cast::<PyDict>() else {
            return Ok(json!(false));
        };
        let Some(n) = d.get_item("expires")? else {
            return Ok(json!(false));
        };
        Ok(json!(numeric(&n) && n.gt(object(py, &now)?)?))
    })
}
pub fn session_expiry(now: Value) -> Answer {
    interpret(|py| encoded(&object(py, &now)?.add(8 * 3600)?))
}
pub fn post_body_allowed(length: Value) -> Answer {
    interpret(|py| {
        let length = object(py, &length)?;
        Ok(json!(
            0_i64.into_pyobject(py)?.lt(&length)? && length.lt(2500)?
        ))
    })
}
pub fn origin_allowed(origin: Value, host: Value) -> Answer {
    interpret(|py| {
        let origin = object(py, &origin)?;
        Ok(json!(
            !origin.is_truthy()?
                || py
                    .import("urllib.parse")?
                    .call_method1("urlsplit", (origin,))?
                    .getattr("netloc")?
                    .eq(object(py, &host)?)?
        ))
    })
}
pub fn payload_object(payload: Value) -> Answer {
    interpret(|py| {
        if object(py, &payload)?.is_instance_of::<PyDict>() {
            Ok(payload)
        } else {
            Err(refusal("Expected object"))
        }
    })
}
pub fn hls_name_allowed(name: Value) -> Answer {
    if name.as_str() == Some("stream.m3u8") {
        return Ok(json!(true));
    }
    interpret(|py| {
        Ok(json!(
            !py.import("re")?
                .call_method1("fullmatch", (r"seg_\d{6}\.ts", object(py, &name)?))?
                .is_none()
        ))
    })
}
pub fn hls_mime(name: Value) -> Answer {
    interpret(|py| {
        Ok(json!(if object(py, &name)?
            .call_method1("endswith", (".m3u8",))?
            .is_truthy()?
        {
            "application/vnd.apple.mpegurl"
        } else {
            "video/mp2t"
        }))
    })
}
pub fn playback_target_allowed(target: Value) -> Answer {
    Ok(json!(matches!(
        target.as_str(),
        Some("phone" | "host" | "both")
    )))
}
pub fn source_kind_allowed(kind: Value) -> Answer {
    Ok(json!(matches!(kind.as_str(), Some("file" | "dab"))))
}
pub fn start_gate(kind: Value, identifier: Value, files: Value, target: Value) -> Answer {
    if playback_target_allowed(target)? != true {
        return Err("ValueError: Playback target must be phone, host, or both".into());
    }
    if source_kind_allowed(kind.clone())? != true {
        return Err("ValueError: Select a real approved media file or verified DAB service".into());
    }
    interpret(|py| {
        let files = object(py, &files)?;
        let dict = files.cast::<PyDict>().ok();
        if kind == "file" {
            let path = match dict {
                Some(d) => d.get_item(object(py, &identifier)?)?,
                None => None,
            };
            let missing = || refusal("File not in explicitly shared media catalog");
            let path = path.ok_or_else(missing)?;
            if path.is_none() || !real_file(&path)? {
                return Err(missing());
            }
            if !known_extension(&suffix(&path)?, MEDIA) {
                return Err(refusal(
                    "Shared pictures use the authenticated image viewer",
                ));
            }
        } else {
            let entries = match dict {
                Some(d) => d.get_item("dab")?,
                None => None,
            };
            let live = match entries {
                Some(entries) => services(&entries)?
                    .iter()
                    .any(|entry| entry["sid"] == identifier),
                None => false,
            };
            if !live {
                return Err(refusal(
                    "DAB service not present in live mux; cannot stream",
                ));
            }
        }
        Ok(json!({"$tuple":[kind,identifier]}))
    })
}
pub fn control_gate(action: Value, channel: Value, value: Value) -> Answer {
    interpret(|py| {
        object(py, &action)?.hash()?;
        let mapped = match action.as_str() {
            Some("PlayPause" | "Pause") => "Pause",
            Some("Play") => "Play",
            Some("Stop") => "Stop",
            Some("Next") => "Next",
            Some("Previous") => "Prev",
            Some("TVChannel") => {
                let channel = object(py, &channel)?;
                if !channel.is_instance_of::<PyString>()
                    || !(1..=90).contains(&channel.call_method0("strip")?.len()?)
                    || !py
                        .import("re")?
                        .call_method1("search", (r"[\x00-\x1f]", channel))?
                        .is_none()
                {
                    return Err(refusal("Enter valid native TV channel name or number"));
                }
                "PlayChannel"
            }
            Some("VolumeSet") => {
                if !integer_between(&value, 0, 100) {
                    return Err(refusal("Native volume must be integer 0–100"));
                }
                "VolumeSet"
            }
            _ => return Err(refusal("Invalid native MPRIS control action")),
        };
        Ok(json!(mapped))
    })
}
pub fn lyric_translations_ok(observed: Value, translations: Value) -> Answer {
    interpret(|py| {
        let observed = object(py, &observed)?;
        let Ok(d) = observed.cast::<PyDict>() else {
            return Ok(json!(false));
        };
        if !d
            .get_item("kind")?
            .map(|v| v.eq("observed_ASR_chunk_match"))
            .transpose()?
            .unwrap_or(false)
        {
            return Ok(json!(false));
        }
        let Some(n) = d.get_item("confidence")? else {
            return Ok(json!(false));
        };
        let t = object(py, &translations)?;
        Ok(json!(
            numeric(&n) && n.ge(0.74)? && t.is_instance_of::<PyDict>() && t.is_truthy()?
        ))
    })
}
pub fn caption_content_kind(observed: Value, translations: Value) -> Answer {
    Ok(json!(
        if lyric_translations_ok(observed, translations)? == true {
            "verified_dab_lyric"
        } else {
            "live_radio_asr"
        }
    ))
}
