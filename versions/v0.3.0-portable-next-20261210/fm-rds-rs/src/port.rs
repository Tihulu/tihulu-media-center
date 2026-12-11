//! Offline receive decisions. Live Python operands retain numeric types, identity,
//! Unicode indexing and injected callables at the extension boundary.
#![forbid(unsafe_code)]
mod pinned;
use pyo3::{
    IntoPyObjectExt,
    exceptions::PyValueError,
    prelude::*,
    types::{PyBool, PyDict, PyFloat, PyInt, PyList, PySet, PySlice, PyString},
};
type Obj<'p> = Bound<'p, PyAny>;
type Out<'p> = PyResult<Obj<'p>>;
const TEXT: &str = "FM RadioText";
const LABEL: &str = "RDS station label";
const RECEIVER: &str = "redsea JSON via local ";
const RECEIVER_DEVICE: &str = "rtl_fm receiver";
const LOGO: &str = "redsea RDS2 RFT image via local RTL-SDR; ";
const LOGO_TRUST: &str = "source not authenticated";
const READY_CHECKS: &str = "Executable and USB checks passed; device ownership and RF ";
const READY_LIMIT: &str = "reception unverified";
const CONTENTION_PREFIX: &str = "SDR reserved/possibly in use by ";
const CONTENTION_ACTION: &str = ". Stop it manually or use a separate receiver.";

fn bounded<'p>(value: &Obj<'p>, limit: isize) -> Out<'p> {
    value.get_item(PySlice::new(value.py(), 0, limit, 1))
}
fn stripped<'p>(v: &Obj<'p>) -> Out<'p> {
    if v.is_instance_of::<PyString>() {
        v.call_method0("strip")
    } else {
        "".into_bound_py_any(v.py())
    }
}
fn field<'p>(value: &Obj<'p>, key: &str) -> Out<'p> {
    if value.is_instance_of::<PyDict>() {
        value.call_method1("get", (key,))
    } else {
        Ok(value.py().None().into_bound(value.py()))
    }
}
pub fn station_label<'p>(py: Python<'p>, ps: &Obj<'p>, hz: &Obj<'p>) -> Out<'p> {
    let label = stripped(ps)?;
    if label.is_truthy()? {
        return bounded(&label, 80);
    }
    let mhz = hz.div(1e6)?;
    PyString::new(py, "FM {:g} MHz").call_method1("format", (mhz,))
}
pub fn event_title<'p>(py: Python<'p>, rich: &Obj<'p>, is_text: &Obj<'p>) -> Out<'p> {
    if rich.is_truthy()? {
        format!("{TEXT}+").into_bound_py_any(py)
    } else if is_text.is_truthy()? {
        TEXT.into_bound_py_any(py)
    } else {
        LABEL.into_bound_py_any(py)
    }
}
fn request(frequency: &Obj<'_>, duration: &Obj<'_>) -> PyResult<i64> {
    if !(frequency.is_exact_instance_of::<PyInt>() || frequency.is_exact_instance_of::<PyFloat>())
        || !frequency.ge(87.5)?
        || !frequency.le(108.0)?
    {
        return Err(PyValueError::new_err(
            "Frequency must be 87.500–108.000 MHz",
        ));
    }
    let hz = (frequency.extract::<f64>()? * 1_000_000.).round_ties_even() as i64;
    if !(87_500_000..=108_000_000).contains(&hz) {
        return Err(PyValueError::new_err(
            "FM broadcast frequency out of bounds",
        ));
    }
    if !duration.is_exact_instance_of::<PyInt>() || !duration.ge(10)? || !duration.le(90)? {
        return Err(PyValueError::new_err(
            "Capture duration must be 10–90 seconds",
        ));
    }
    Ok(hz)
}
pub fn validate_request<'p>(py: Python<'p>, frequency: &Obj<'p>, duration: &Obj<'p>) -> Out<'p> {
    (request(frequency, duration)?, duration).into_bound_py_any(py)
}
pub fn validate_rds2_option<'p>(_: Python<'p>, images: &Obj<'p>) -> Out<'p> {
    if images.is_exact_instance_of::<PyBool>() {
        Ok(images.clone())
    } else {
        Err(PyValueError::new_err("RDS2 image option must be a Boolean"))
    }
}
pub fn availability<'p>(
    py: Python<'p>,
    inventory: &Obj<'p>,
    conflicts: &Obj<'p>,
    lookup: &Obj<'p>,
) -> Out<'p> {
    let inv = inventory.call0()?;
    let result = PyDict::new(py);
    let (ready, reason) = if inv.call_method1("get", ("platform",))?.ne("Linux")? {
        (
            false,
            "This RF backend currently supports Linux only".into(),
        )
    } else if inv.call_method1("get", ("rtl_usb_count",))?.ne(1)? {
        (
            false,
            "Exactly one RTL2832U-compatible USB device is required".into(),
        )
    } else {
        let rows = conflicts.call0()?;
        if rows.is_truthy()? {
            let names = PySet::empty(py)?;
            for row in rows.try_iter()? {
                names.add(row?.get_item("process")?)?
            }
            let sorted = py.import("builtins")?.call_method1("sorted", (names,))?;
            let names = PyString::new(py, ", ").call_method1("join", (sorted,))?;
            result.set_item("ready", false)?;
            let reason = PyString::new(py, CONTENTION_PREFIX)
                .add(names)?
                .add(CONTENTION_ACTION)?;
            result.set_item("reason", reason)?;
            result.set_item("conflicts", rows)?;
            return Ok(result.into_any());
        } else if !lookup.call1(("rtl_fm",))?.is_truthy()? {
            (false, "rtl_fm is missing".into())
        } else if !lookup.call1(("redsea",))?.is_truthy()? {
            (
                false,
                "redsea is missing: install it before starting FM RadioText".into(),
            )
        } else {
            (true, format!("{READY_CHECKS}{READY_LIMIT}"))
        }
    };
    result.set_item("ready", ready)?;
    result.set_item("reason", reason)?;
    Ok(result.into_any())
}
pub fn start_gate<'p>(
    py: Python<'p>,
    frequency: &Obj<'p>,
    duration: &Obj<'p>,
    images: &Obj<'p>,
    inventory: &Obj<'p>,
    conflicts: &Obj<'p>,
    lookup: &Obj<'p>,
    active: &Obj<'p>,
) -> Out<'p> {
    let hz = request(frequency, duration)?;
    validate_rds2_option(py, images)?;
    if active.is_truthy()? {
        return Err(crate::error(
            "fm_rds.CaptureRefusal: An FM RDS capture is already running".into(),
        ));
    }
    let ok = availability(py, inventory, conflicts, lookup)?;
    if !ok.get_item("ready")?.is_truthy()? {
        return Err(crate::error(format!(
            "fm_rds.CaptureRefusal: {}",
            ok.get_item("reason")?
        )));
    }
    (hz, duration, ok).into_bound_py_any(py)
}
pub fn build_commands<'p>(
    py: Python<'p>,
    rtl: &Obj<'p>,
    redsea: &Obj<'p>,
    hz: &Obj<'p>,
    images: &Obj<'p>,
) -> Out<'p> {
    if !hz.is_exact_instance_of::<PyInt>() || !hz.ge(87_500_000)? || !hz.le(108_000_000)? {
        return Err(PyValueError::new_err("Unsupported FM frequency"));
    }
    let receiver = PyList::empty(py);
    receiver.append(rtl)?;
    for arg in [
        "-d", "0", "-M", "fm", "-l", "0", "-A", "std", "-p", "0", "-s", "171k", "-g", "20", "-F",
        "9", "-f",
    ] {
        receiver.append(arg)?
    }
    receiver.append(hz.str()?)?;
    let decoder = PyList::empty(py);
    decoder.append(redsea)?;
    for arg in ["--input", "mpx", "-r", "171k"] {
        decoder.append(arg)?
    }
    if images.is_truthy()? {
        decoder.append("--streams")?
    }
    (receiver, decoder).into_bound_py_any(py)
}
fn stamp<'p>(py: Python<'p>, given: &Obj<'p>) -> Out<'p> {
    if given.is_truthy()? {
        return Ok(given.clone());
    }
    let dt = py.import("datetime")?;
    let time = dt.getattr("datetime")?.call_method1(
        "fromtimestamp",
        (
            pinned::now_secs().floor(),
            dt.getattr("timezone")?.getattr("utc")?,
        ),
    )?;
    time.call_method0("isoformat")
}
fn source_id<'p>(py: Python<'p>, medium: &str, hz: &Obj<'p>, pi: Option<&Obj<'p>>) -> Out<'p> {
    let id = PyString::new(py, "{}:{}").call_method1("format", (medium, hz))?;
    match pi {
        None => Ok(id),
        Some(pi) => PyString::new(py, "{}:{}").call_method1("format", (id, pi)),
    }
}
pub fn decode_rds_group<'p>(
    py: Python<'p>,
    group: &Obj<'p>,
    hz: &Obj<'p>,
    observed_at: &Obj<'p>,
) -> Out<'p> {
    if !group.is_instance_of::<PyDict>() {
        return Ok(py.None().into_bound(py));
    }
    let ps = field(group, "ps")?;
    let rt = field(group, "radiotext")?;
    let station = station_label(py, &ps, hz)?;
    let text = stripped(&rt)?;
    let label = stripped(&ps)?;
    let is_text = text.is_truthy()?;
    let re = py.import("re")?;
    let tags = field(&field(group, "radiotext_plus")?, "tags")?;
    let rich = PyList::empty(py);
    if tags.is_instance_of::<PyList>() {
        for tag in bounded(&tags, 12)?.try_iter()? {
            let tag = tag?;
            let kind = field(&tag, "content-type")?;
            let value = field(&tag, "data")?;
            let artist = kind.eq("item.artist")?;
            if (artist || kind.eq("item.title")?) && value.is_instance_of::<PyString>() {
                let clean = re.call_method1("sub", (r"[\x00-\x1f\x7f]", "", value))?;
                let val = bounded(&stripped(&clean)?, 250)?;
                if val.is_truthy()? {
                    rich.append(
                        PyString::new(py, if artist { "Artist: " } else { "Title: " }).add(val)?,
                    )?
                }
            }
        }
    }
    if !is_text && !label.is_truthy()? && rich.is_empty() {
        return Ok(py.None().into_bound(py));
    }
    let parts = PyList::empty(py);
    let original = bounded(if is_text { &text } else { &label }, 1000)?;
    if original.is_truthy()? {
        parts.append(original)?
    }
    for item in rich.iter() {
        parts.append(item)?
    }
    let programme = stripped(&field(group, "prog_type")?)?;
    if programme.is_truthy()? {
        parts.append(PyString::new(py, "Programme type: ").add(bounded(&programme, 80)?)?)?
    }
    for (key, prefix) in [
        ("tp", "Traffic programme: "),
        ("ta", "Traffic announcement: "),
        ("is_music", "Music flag: "),
    ] {
        let flag = field(group, key)?;
        if flag.is_exact_instance_of::<PyBool>() {
            parts.append(format!(
                "{prefix}{}",
                if flag.is_truthy()? { "yes" } else { "no" }
            ))?
        }
    }
    let body = PyString::new(py, "\n").call_method1("join", (parts,))?;
    let body = re.call_method1("sub", (r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", body))?;
    let pi = field(group, "pi")?;
    let valid_pi = (pi.is_instance_of::<PyString>()
        && !re
            .call_method1("fullmatch", (r"0x[0-9a-fA-F]{4}", &pi))?
            .is_none())
    .then_some(&pi);
    let received = stamp(py, observed_at)?;
    let out = PyDict::new(py);
    out.set_item("source_id", source_id(py, "fm_rds", hz, valid_pi)?)?;
    out.set_item(
        "title",
        event_title(py, rich.as_any(), &is_text.into_bound_py_any(py)?)?,
    )?;
    out.set_item("body", body)?;
    out.set_item("language", "und")?;
    out.set_item("station", station)?;
    out.set_item("received_at", received)?;
    out.set_item("frequency_hz", hz)?;
    out.set_item("medium", "fm_rds")?;
    let mut provenance = format!("{RECEIVER}{RECEIVER_DEVICE}");
    if let Some(pi) = valid_pi {
        provenance.push_str(&format!("; RDS PI {pi}"))
    }
    out.set_item("provenance", provenance)?;
    Ok(out.into_any())
}
pub fn rds2_image_group<'p>(py: Python<'p>, data: &Obj<'p>) -> Out<'p> {
    let item = field(&field(&field(data, "rft")?, "data")?, "file_contents")?;
    if item.is_instance_of::<PyString>() && item.is_truthy()? {
        Ok(item)
    } else {
        Ok(py.None().into_bound(py))
    }
}
pub fn rds2_image_plan<'p>(
    py: Python<'p>,
    group: &Obj<'p>,
    hz: &Obj<'p>,
    observed_at: &Obj<'p>,
) -> Out<'p> {
    let image = rds2_image_group(py, group)?;
    if image.is_none() {
        return Ok(image);
    }
    let pi = field(group, "pi")?;
    let station = station_label(py, &field(group, "ps")?, hz)?;
    let valid = (pi.is_instance_of::<PyString>()
        && pi.call_method1("startswith", ("0x",))?.is_truthy()?
        && pi.len()? == 6)
        .then_some(&pi);
    let result = PyDict::new(py);
    result.set_item("medium", "fm_rds2_logo")?;
    result.set_item("source_id", source_id(py, "fm_rds2", hz, valid)?)?;
    result.set_item("station", station)?;
    result.set_item("frequency_hz", hz)?;
    result.set_item("received_at", stamp(py, observed_at)?)?;
    result.set_item("provenance", format!("{LOGO}{LOGO_TRUST}"))?;
    result.set_item("image_base64", image)?;
    Ok(result.into_any())
}
pub fn record_fingerprint<'p>(py: Python<'p>, event: &Obj<'p>) -> Out<'p> {
    (
        event.get_item("source_id")?,
        event.get_item("title")?,
        event.get_item("body")?,
    )
        .into_bound_py_any(py)
}
pub fn record_admitted<'p>(
    py: Python<'p>,
    fingerprint: &Obj<'p>,
    seen: &Obj<'p>,
    saved: &Obj<'p>,
) -> Out<'p> {
    if seen.contains(fingerprint)? {
        false.into_bound_py_any(py)
    } else {
        saved.rich_compare(100, pyo3::basic::CompareOp::Lt)
    }
}
pub fn json_line_accepted<'p>(py: Python<'p>, raw: &Obj<'p>, images: &Obj<'p>) -> Out<'p> {
    let size = raw.len()?;
    (size <= if images.is_truthy()? { 500_000 } else { 8192 }).into_bound_py_any(py)
}
