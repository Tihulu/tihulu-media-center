//! Channel preference decisions. Native Python values preserve attribute access,
//! exception identity, unbounded integers, and mutations shared by the caller.
use pyo3::{
    exceptions::*,
    prelude::*,
    types::{PyBool, PyDict, PyList, PyString},
};
pub type Value<'p> = Bound<'p, PyAny>;
type Answer<'p> = PyResult<Value<'p>>;
fn boolean(py: Python<'_>, value: bool) -> Value<'_> {
    PyBool::new(py, value).to_owned().into_any()
}
fn blank(py: Python<'_>) -> Value<'_> {
    PyDict::new(py).into_any()
}
fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}
fn one_of(value: &Value, choices: &[&str]) -> PyResult<bool> {
    for choice in choices {
        if value.eq(*choice)? {
            return Ok(true);
        }
    }
    Ok(false)
}
fn get<'p>(obj: &Value<'p>, key: &str, fallback: Value<'p>) -> Answer<'p> {
    obj.call_method1("get", (key, fallback))
}
fn attr_or<'p>(obj: &Value<'p>, key: &str, fallback: &str) -> Answer<'p> {
    match obj.getattr(key) {
        Err(e) if e.is_instance_of::<PyAttributeError>(obj.py()) => {
            Ok(PyString::new(obj.py(), fallback).into_any())
        }
        other => other,
    }
}

pub fn profile_key<'p>(country: Value<'p>, medium: Value<'p>, satellite: Value<'p>) -> Answer<'p> {
    if !one_of(&country, &["DE", "TR"])? || !one_of(&medium, &["t", "c", "s"])? {
        return Err(PyValueError::new_err("Invalid channel profile"));
    }
    if medium.eq("s")? {
        satellite.hash()?;
        if !one_of(&satellite, &["S42E0", "S13E0", "S19E2", "S7E0"])? {
            return Err(PyValueError::new_err("Unsupported orbital position"));
        }
        country.add("-s-")?.add(satellite)
    } else {
        country.add("-")?.add(medium)
    }
}
pub fn current_profile_key<'p>(
    country: Value<'p>,
    medium: Value<'p>,
    satellite: Value<'p>,
) -> Answer<'p> {
    let position = if medium.eq("s")? {
        satellite
    } else {
        PyString::new(country.py(), "").into_any()
    };
    profile_key(country, medium, position)
}
pub fn channel_key(channel: Value) -> Answer {
    let fields = (
        channel.getattr("frequency")?,
        channel.getattr("service_id")?,
        attr_or(&channel, "delivery", "")?,
        channel.getattr("name")?.call_method0("casefold")?,
    );
    PyString::new(channel.py(), "%s:%s:%s:%s").call_method1("__mod__", (fields,))
}
pub fn service_type(channel: Value) -> Answer {
    attr_or(&channel, "kind", "tv")
}
pub fn preferences_oversized(size_bytes: Value) -> PyResult<bool> {
    Ok(!size_bytes.is_none() && size_bytes.gt(2_000_000)?)
}
pub fn preferences_version_ok(raw: Value) -> PyResult<bool> {
    Ok(raw.is_instance_of::<PyDict>()
        && raw.call_method1("get", ("version",))?.eq(1)?
        && raw
            .call_method1("get", ("profiles",))?
            .is_instance_of::<PyDict>())
}
pub fn empty_preferences(py: Python) -> Answer {
    let d = PyDict::new(py);
    d.set_item("version", 1)?;
    d.set_item("profiles", blank(py))?;
    Ok(d.into_any())
}
pub fn default_preferences_file() -> &'static str {
    ".config/tihulu-tv-center/channel-preferences.json"
}
pub fn load_preferences<'p>(raw: Value<'p>, size_bytes: Value<'p>) -> Answer<'p> {
    if raw.is_none() {
        return empty_preferences(raw.py());
    }
    if preferences_oversized(size_bytes)? {
        return Err(PyValueError::new_err("Oversized channel preferences"));
    }
    if !preferences_version_ok(raw.clone())? {
        return Err(PyValueError::new_err("Invalid channel preferences version"));
    }
    Ok(raw)
}
pub fn default_included(seen_before: Value) -> PyResult<bool> {
    Ok(!seen_before.is_truthy()?)
}
pub fn default_order(index: Value) -> Answer {
    index.add(10000)
}
pub fn new_after_scan<'p>(
    seen_before: Value<'p>,
    key: Value<'p>,
    entries: Value<'p>,
) -> Answer<'p> {
    if !seen_before.is_truthy()? {
        return Ok(seen_before);
    }
    Ok(boolean(entries.py(), !entries.contains(key)?))
}
pub fn preference_rows<'p>(profile: Value<'p>, channels: Value<'p>, data: Value<'p>) -> Answer<'p> {
    let py = data.py();
    let data = if data.is_truthy()? { data } else { blank(py) };
    let profiles = get(&data, "profiles", blank(py))?;
    let saved = profiles.call_method1("get", (profile, blank(py)))?;
    let entries = get(&saved, "entries", blank(py))?;
    let initialized = get(&saved, "initialized", boolean(py, false))?.is_truthy()?;
    let rows = PyList::empty(py);
    for (index, item) in channels.try_iter()?.enumerate() {
        let channel = item?;
        let key = channel_key(channel.clone())?;
        let stored = entries.call_method1("get", (&key, blank(py)))?;
        let row = PyDict::new(py);
        row.set_item("key", &key)?;
        row.set_item("channel", &channel)?;
        let name = channel.getattr("name")?;
        row.set_item("name", &name)?;
        row.set_item("kind", service_type(channel.clone())?)?;
        row.set_item("encrypted", channel.getattr("encrypted")?)?;
        row.set_item(
            "favorite",
            get(&stored, "favorite", boolean(py, false))?.is_truthy()?,
        )?;
        row.set_item(
            "included",
            get(&stored, "included", boolean(py, !initialized))?.is_truthy()?,
        )?;
        let order = get(
            &stored,
            "order",
            (10000 + index).into_pyobject(py)?.into_any(),
        )?;
        row.set_item(
            "order",
            py.get_type::<pyo3::types::PyInt>().call1((order,))?,
        )?;
        row.set_item("new", initialized && !entries.contains(key)?)?;
        rows.append(row)?;
    }
    // Decorate after constructing all rows, as sorted() evaluates its keys last.
    let decorated = PyList::empty(py);
    for (i, row) in rows.iter().enumerate() {
        decorated.append((
            row.get_item("order")?,
            row.get_item("name")?.call_method0("casefold")?,
            i,
            row,
        ))?;
    }
    decorated.call_method0("sort")?;
    let result = PyList::empty(py);
    for item in decorated.iter() {
        result.append(item.get_item(3)?)?
    }
    Ok(result.into_any())
}
pub fn row_counter_sentence(rows: Value) -> PyResult<String> {
    let count = |key: &str| -> PyResult<usize> {
        let mut n = 0;
        for row in rows.try_iter()? {
            n += usize::from(row?.get_item(key)?.is_truthy()?)
        }
        Ok(n)
    };
    let active = count("included")?;
    let favorites = count("favorite")?;
    Ok(format!(
        "{} found · {active} included · {favorites} favorites",
        rows.len()?
    ))
}
pub fn row_matches_filter<'p>(row: Value<'p>, mode: Value<'p>) -> Answer<'p> {
    let py = row.py();
    if mode.eq("All scanned")? {
        return Ok(boolean(py, true));
    }
    for (label, key) in [
        ("Included", "included"),
        ("Favorites", "favorite"),
        ("New after scan", "new"),
    ] {
        if mode.eq(label)? {
            let v = row.get_item(key)?;
            if v.is_truthy()? {
                return Ok(v);
            }
        }
    }
    for (label, kind) in [("Television", "tv"), ("Radio", "radio")] {
        if mode.eq(label)? && row.get_item("kind")?.eq(kind)? {
            return Ok(boolean(py, true));
        }
    }
    if mode.eq("Encrypted")? {
        row.get_item("encrypted")
    } else {
        Ok(boolean(py, false))
    }
}
pub fn saved_entries(rows: Value) -> Answer {
    let py = rows.py();
    if rows.len()? > 5000 {
        return Err(PyValueError::new_err("Too many scanned channels"));
    }
    let entries = PyDict::new(py);
    for (n, row) in rows.try_iter()?.enumerate() {
        let row = row?;
        let key = row.get_item("key")?;
        if !key.is_instance_of::<PyString>() || key.len()? > 280 || entries.contains(&key)? {
            return Err(PyValueError::new_err("Invalid channel identifier"));
        }
        if !row.get_item("favorite")?.is_exact_instance_of::<PyBool>()
            || !row.get_item("included")?.is_exact_instance_of::<PyBool>()
        {
            return Err(PyValueError::new_err("Invalid channel preferences"));
        }
        let entry = PyDict::new(py);
        entry.set_item("included", row.get_item("included")?)?;
        entry.set_item("favorite", row.get_item("favorite")?)?;
        entry.set_item("order", n)?;
        entries.set_item(key, entry)?;
    }
    Ok(entries.into_any())
}
pub fn saved_profile<'p>(_profile: Value<'p>, rows: Value<'p>) -> Answer<'p> {
    let d = PyDict::new(rows.py());
    d.set_item("initialized", true)?;
    d.set_item("entries", saved_entries(rows)?)?;
    Ok(d.into_any())
}
pub fn save_preferences<'p>(profile: Value<'p>, rows: Value<'p>, data: Value<'p>) -> Answer<'p> {
    let py = data.py();
    let dict = py.get_type::<PyDict>();
    let merged = dict.call1((if data.is_truthy()? {
        data
    } else {
        empty_preferences(py)?
    },))?;
    let profiles = dict.call1((get(&merged, "profiles", blank(py))?,))?;
    profiles.set_item(&profile, saved_profile(profile.clone(), rows)?)?;
    merged.set_item("profiles", profiles)?;
    Ok(merged)
}
pub fn neighbor_index<'p>(pos: Value<'p>, action: Value<'p>, count: Value<'p>) -> Answer<'p> {
    let other = pos.add(if action.eq("up")? { -1 } else { 1 })?;
    if 0_i32.into_pyobject(pos.py())?.le(&other)? && other.lt(count)? {
        Ok(other)
    } else {
        Ok(none(pos.py()))
    }
}
fn toggle<'p>(rows: Value<'p>, key: Value<'p>, action: Value<'p>, editor: bool) -> Answer<'p> {
    if editor && key.is_none() {
        return Ok(rows);
    }
    for (pos, row) in rows.try_iter()?.enumerate() {
        if !row?.get_item("key")?.eq(&key)? {
            continue;
        }
        let field = if action.eq("favorite")? {
            Some("favorite")
        } else if action.eq("included")? {
            Some("included")
        } else {
            None
        };
        if let Some(field) = field {
            let row = rows.get_item(pos)?;
            row.set_item(field, !row.get_item(field)?.is_truthy()?)?;
        } else if one_of(&action, &["up", "down"])? {
            let py = rows.py();
            let other = neighbor_index(
                pos.into_pyobject(py)?.into_any(),
                action,
                rows.len()?.into_pyobject(py)?.into_any(),
            )?;
            if !other.is_none() {
                let next = rows.get_item(&other)?;
                let old = rows.get_item(pos)?;
                rows.set_item(pos, next)?;
                rows.set_item(other, old)?;
            }
        } else if !editor {
            return Err(PyValueError::new_err("Unknown channel action"));
        }
        return Ok(rows);
    }
    if editor {
        Ok(rows)
    } else {
        Err(PyKeyError::new_err("Unknown scanned channel"))
    }
}
pub fn update_rows<'p>(rows: Value<'p>, key: Value<'p>, action: Value<'p>) -> Answer<'p> {
    toggle(rows, key, action, false)
}
pub fn editor_toggle<'p>(rows: Value<'p>, key: Value<'p>, action: Value<'p>) -> Answer<'p> {
    toggle(rows, key, action, true)
}
pub fn channel_update<'p>(
    profile: Value<'p>,
    rows: Value<'p>,
    key: Value<'p>,
    action: Value<'p>,
    data: Value<'p>,
) -> Answer<'p> {
    save_preferences(profile, update_rows(rows, key, action)?, data)
}
pub fn bulk_inclusion<'p>(rows: Value<'p>, action: Value<'p>) -> Answer<'p> {
    for item in rows.try_iter()? {
        let row = item?;
        let included = if action.eq("all")? {
            true
        } else if action.eq("none")? {
            false
        } else if action.eq("fta")? {
            !row.get_item("encrypted")?.is_truthy()?
        } else {
            continue;
        };
        row.set_item("included", included)?;
    }
    Ok(rows)
}
pub fn remote_channel_action_gate<'p>(key: Value<'p>, operation: Value<'p>) -> Answer<'p> {
    if !key.is_instance_of::<PyString>()
        || !one_of(&operation, &["favorite", "included", "up", "down"])?
    {
        return Err(PyValueError::new_err("Invalid channel change"));
    }
    Ok(key)
}
pub fn channel_manager_opens(scanned: Value) -> PyResult<bool> {
    scanned.is_truthy()
}
pub fn editor_save_outcome(error: Value) -> Answer {
    let py = error.py();
    let saved = error.is_none();
    let d = PyDict::new(py);
    d.set_item("saved", saved)?;
    d.set_item("accepted", saved)?;
    if !saved {
        if !(error.is_instance_of::<PyOSError>()
            || error.is_instance_of::<PyValueError>()
            || error.is_instance_of::<PyTypeError>())
        {
            if error.is_instance_of::<PyBaseException>() {
                return Err(PyErr::from_value(error));
            }
            if let Ok(class) = error.cast::<pyo3::types::PyType>()
                && class.is_subclass_of::<PyBaseException>()?
            {
                return Err(PyErr::from_value(class.call0()?));
            }
            return Err(PyTypeError::new_err(
                "exceptions must derive from BaseException",
            ));
        }
        d.set_item("warning", "Channel list not saved")?;
        d.set_item("message", error.str()?)?;
    }
    Ok(d.into_any())
}
pub fn editor_accepted(dialog_result: Value) -> PyResult<bool> {
    dialog_result.eq(1)
}
