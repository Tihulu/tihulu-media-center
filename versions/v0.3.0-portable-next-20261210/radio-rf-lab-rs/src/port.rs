//! Offline survey decisions. Keep operands as live interpreter values: this preserves
//! special floats, shallow copies, shared preset dictionaries and Python comparisons.
#![forbid(unsafe_code)]
use crate::pyconv::ToPy;
use pyo3::{
    IntoPyObjectExt,
    exceptions::{PyTypeError, PyValueError},
    prelude::*,
    types::{PyDict, PyList, PySet, PyString, PyTuple},
};
use serde_json::json;
use std::collections::BTreeMap;
type Obj<'a> = Bound<'a, PyAny>;
type Out<'a> = PyResult<Obj<'a>>;
const MAX_SURVEY_BYTES: usize = 256_000;
const UNSUPPORTED_BAND_REFUSAL: &str = "Unsupported spectrum band; use a fixed preset";
const CSV_TOO_LARGE_REFUSAL: &str = "Spectrum CSV exceeds the capture limit";
const NO_MEASUREMENTS_NOTE: &str = "No usable measurements for selected RF band";
const CANDIDATES_NOTE: &str = concat!(
    "Candidate RF energy only; no broadcast service, RDS, DAB, ", // recorded-literal: the original's own module constant (radio_rf_lab.py:247), frozen verbatim
    "NAVTEX or APRS decode is verified."
);
const PLATFORM_REFUSAL: &str = "RF spectrum survey requires Linux";
const NOT_ONE_RTL_REFUSAL: &str = "Exactly one RTL2832U USB candidate required";
const RDS_ACTIVE_REFUSAL: &str = "An FM RDS capture is already using the receiver";
const CONFLICT_REFUSAL_PREFIX: &str = "Receiver may be in use by: ";
const CONFLICT_REFUSAL_SUFFIX: &str = ". Scan blocked to protect ongoing reception.";
const RTL_POWER_MISSING_REFUSAL: &str = "rtl_power is missing (normally included with rtl-sdr)";
const AVAILABLE_REASON_PREFIX: &str = "Manual single-shot ";
const AVAILABLE_REASON_SUFFIX: &str =
    " energy survey available; transmissions cannot be identified by power";
const ALREADY_RUNNING_REFUSAL: &str = "A spectrum survey is already running";
const PREFLIGHT_OCCUPIED_REFUSAL: &str = concat!(
    "Receiver was occupied during preflight; scan ", // recorded-literal: the original's own module constant (radio_rf_lab.py:259), frozen verbatim
    "cancelled"
);
const RTL_POWER_GONE_REFUSAL: &str = "rtl_power no longer installed";
const OUTPUT_TOO_LARGE_REFUSAL: &str = "Spectrum output exceeded 256 KB";
const USER_STOP_REFUSAL: &str = "Scan stopped by user";
const NO_SURVEY_NOTE: &str = "No spectrum survey has been run";
const MEASURING_NOTE_PREFIX: &str = "Measuring RF energy in ";
const MEASURING_NOTE_SUFFIX: &str = "; not decoding services";
const SURVEY_STATE_KIND: &str = "spectrum_candidate_not_station";
const SURVEY_VERIFICATION: &str = "unidentified_rf_energy";
fn profiles(py: Python<'_>) -> PyResult<&Bound<'_, PyDict>> {
    static TABLE: pyo3::sync::PyOnceLock<Py<PyDict>> = pyo3::sync::PyOnceLock::new();
    Ok(TABLE
        .get_or_try_init(py, || -> PyResult<_> {
            let table = PyDict::new(py);
            for (name, label, bounds, range, direct) in [
                (
                    "fm",
                    "FM broadcast / RDS",
                    (87500000, 108000000),
                    "87.5M:108M:125k",
                    false,
                ),
                (
                    "dab",
                    "DAB Band III / DLS / Journaline / MOT",
                    (174000000, 240000000),
                    "174M:240M:250k",
                    false,
                ),
                (
                    "aprs",
                    "Amateur VHF / APRS energy (EU candidate region)",
                    (144000000, 146000000),
                    "144M:146M:12k",
                    false,
                ),
                (
                    "drm",
                    "DRM MF/HF energy survey",
                    (1000000, 22000000),
                    "1M:22M:50k",
                    true,
                ),
                (
                    "rtty",
                    "HF RTTY / Radiotelex energy survey",
                    (2000000, 18000000),
                    "2M:18M:25k",
                    true,
                ),
                (
                    "navtex",
                    "NAVTEX LF/MF energy survey (not decoding)",
                    (450000, 560000),
                    "450k:560k:2k",
                    true,
                ),
                (
                    "weatherfax",
                    "HF WeatherFAX energy survey",
                    (2000000, 18000000),
                    "2M:18M:25k",
                    true,
                ),
            ] {
                let row = PyDict::new(py);
                row.set_item("label", label)?;
                row.set_item("bounds", bounds)?;
                row.set_item("range", range)?;
                row.set_item("direct_sampling", direct)?;
                table.set_item(name, row)?;
            }
            Ok(table.unbind())
        })?
        .bind(py))
}
pub fn survey_band<'p>(py: Python<'p>, band: &Obj<'p>) -> Out<'p> {
    if band.is_instance_of::<PyString>()
        && let Some(row) = profiles(py)?.get_item(band)?
    {
        return Ok(row);
    }
    Err(PyValueError::new_err(UNSUPPORTED_BAND_REFUSAL))
}
pub fn survey_bands(py: Python<'_>) -> Out<'_> {
    Ok(PyTuple::new(py, profiles(py)?.keys().iter())?.into_any())
}
pub fn survey_bounds<'p>(py: Python<'p>, band: &Obj<'p>) -> Out<'p> {
    survey_band(py, band)?.get_item("bounds")
}
pub fn survey_range<'p>(py: Python<'p>, band: &Obj<'p>) -> Out<'p> {
    survey_band(py, band)?.get_item("range")
}
pub fn direct_sampling_required<'p>(py: Python<'p>, band: &Obj<'p>) -> Out<'p> {
    survey_band(py, band)?.get_item("direct_sampling")
}
pub fn build_survey_command<'p>(py: Python<'p>, executable: &Obj<'p>, band: &Obj<'p>) -> Out<'p> {
    let row = survey_band(py, band)?;
    let command = PyList::empty(py);
    command.append(executable)?;
    for flag in ["-d", "0", "-f"] {
        command.append(flag)?;
    }
    command.append(row.get_item("range")?)?;
    for flag in ["-i", "2s", "-1"] {
        command.append(flag)?;
    }
    if row.get_item("direct_sampling")?.is_truthy()? {
        command.append("-D")?;
    }
    Ok(command.into_any())
}
pub fn candidate_cap<'p>(py: Python<'p>, limit: &Obj<'p>) -> Out<'p> {
    py.import("builtins")?.getattr("min")?.call1((limit, 24))
}
pub fn peak_is_candidate<'p>(
    _: Python<'p>,
    reading: &Obj<'p>,
    previous: &Obj<'p>,
    following: &Obj<'p>,
    threshold: &Obj<'p>,
) -> Out<'p> {
    use pyo3::basic::CompareOp;
    for operand in [threshold, previous] {
        let cmp = reading.rich_compare(operand, CompareOp::Ge)?;
        if !cmp.is_truthy()? {
            return Ok(cmp);
        }
    }
    reading.rich_compare(following, CompareOp::Gt)
}
fn round_value<'p>(py: Python<'p>, v: f64, places: i32) -> Out<'p> {
    v.into_bound_py_any(py)?
        .call_method1("__round__", (places,))
}
pub fn parse_power_csv<'p>(
    py: Python<'p>,
    payload: &Obj<'p>,
    limit: &Obj<'p>,
    band: &Obj<'p>,
) -> Out<'p> {
    let (min_hz, max_hz): (f64, f64) = survey_bounds(py, band)?.extract()?;
    if payload.call_method1("encode", ("utf-8",))?.len()? > MAX_SURVEY_BYTES {
        return Err(PyValueError::new_err(CSV_TOO_LARGE_REFUSAL));
    }
    let stream = py.import("io")?.getattr("StringIO")?.call1((payload,))?;
    let rows = py.import("csv")?.getattr("reader")?.call1((stream,))?;
    let float = py.import("builtins")?.getattr("float")?;
    let mut sweeps = 0;
    let mut merged = BTreeMap::new();
    for row in rows.try_iter()? {
        let row = row?;
        let n = row.len()?;
        if n < 8 {
            continue;
        }
        let numbers: PyResult<Vec<f64>> = (2..n)
            .filter(|i| *i != 5)
            .map(|i| float.call1((row.get_item(i)?,))?.extract())
            .collect();
        let numbers = match numbers {
            Ok(numbers) => numbers,
            Err(e)
                if e.is_instance_of::<PyTypeError>(py) || e.is_instance_of::<PyValueError>(py) =>
            {
                continue;
            }
            Err(e) => return Err(e),
        };
        let (low, high, step) = (numbers[0], numbers[1], numbers[2]);
        if !(1000.0..=1_000_000.0).contains(&step) || !low.is_finite() || !high.is_finite() {
            continue;
        }
        sweeps += 1;
        for (i, &power) in numbers[3..].iter().take(1000).enumerate() {
            let center = low + (i as f64 + 0.5) * step;
            if (min_hz..=max_hz).contains(&center) && power.is_finite() {
                let reading = merged
                    .entry(center.round_ties_even() as i64)
                    .or_insert(-1e9);
                if power >= *reading {
                    *reading = power;
                }
            }
        }
    }
    let result = PyDict::new(py);
    result.set_item("sweeps", sweeps)?;
    result.set_item("bins_analyzed", merged.len())?;
    let peaks = PyList::empty(py);
    if merged.is_empty() {
        result.set_item("candidates", peaks)?;
        result.set_item("note", NO_MEASUREMENTS_NOTE)?;
        return Ok(result.into_any());
    }
    let readings: Vec<_> = merged.values().copied().collect();
    let median = py.import("statistics")?.getattr("median")?;
    let baseline: f64 = median.call1((&readings,))?.extract()?;
    let differences: Vec<_> = readings.iter().map(|x| (x - baseline).abs()).collect();
    let deviation: f64 = median.call1((differences,))?.extract()?;
    let threshold = baseline + 8.0_f64.max(deviation * 3.0);
    let mut ranked = Vec::new();
    for (i, (&hz, &power)) in merged.iter().enumerate() {
        let prev = if i == 0 { -1e9 } else { readings[i - 1] };
        let next = readings.get(i + 1).copied().unwrap_or(-1e9);
        if power >= threshold && power >= prev && power > next {
            let row = PyDict::new(py);
            row.set_item("frequency_hz", hz)?;
            row.set_item("frequency_mhz", round_value(py, hz as f64 / 1e6, 3)?)?;
            row.set_item("relative_power_db", round_value(py, power, 1)?)?;
            let above = round_value(py, power - baseline, 1)?;
            row.set_item("above_median_db", &above)?;
            row.set_item("verification", SURVEY_VERIFICATION)?;
            ranked.push((above.extract::<f64>()?, row));
        }
    }
    ranked.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal));
    for (_, row) in ranked {
        peaks.append(row)?;
    }
    result.set_item("relative_baseline_db", round_value(py, baseline, 1)?)?;
    result.set_item(
        "threshold_above_median_db",
        round_value(py, threshold - baseline, 1)?,
    )?;
    let slice = py
        .import("builtins")?
        .getattr("slice")?
        .call1((candidate_cap(py, limit)?,))?;
    result.set_item("candidates", peaks.as_any().get_item(slice)?)?;
    result.set_item("note", CANDIDATES_NOTE)?;
    Ok(result.into_any())
}
pub fn conflict_names<'p>(py: Python<'p>, conflicts: &Obj<'p>) -> Out<'p> {
    let names = PySet::empty(py)?;
    for item in conflicts.try_iter()? {
        names.add(item?.get_item("process")?)?;
    }
    let sorted = py.import("builtins")?.getattr("sorted")?.call1((names,))?;
    PyString::new(py, ", ").call_method1("join", (sorted,))
}
fn label_note<'p>(py: Python<'p>, row: &Obj<'p>, prefix: &str, suffix: &str) -> Out<'p> {
    prefix
        .into_bound_py_any(py)?
        .add(row.get_item("label")?)?
        .add(suffix)
}
pub fn survey_available_reason<'p>(py: Python<'p>, band: &Obj<'p>) -> Out<'p> {
    label_note(
        py,
        &survey_band(py, band)?,
        AVAILABLE_REASON_PREFIX,
        AVAILABLE_REASON_SUFFIX,
    )
}
pub fn survey_availability<'p>(
    py: Python<'p>,
    inventory: &Obj<'p>,
    rds: &Obj<'p>,
    conflicts: &Obj<'p>,
    rtl_power: &Obj<'p>,
    band: &Obj<'p>,
) -> Out<'p> {
    let row = survey_band(py, band)?;
    let inv = if inventory.is_none() {
        PyDict::new(py).into_any()
    } else {
        inventory.clone()
    };
    let result = PyDict::new(py);
    result.set_item("ready", false)?;
    let refusal = if inv.call_method1("get", ("platform",))?.ne("Linux")? {
        PLATFORM_REFUSAL
    } else if inv.call_method1("get", ("rtl_usb_count",))?.ne(1)? {
        NOT_ONE_RTL_REFUSAL
    } else if rds_active(rds)? {
        RDS_ACTIVE_REFUSAL
    } else if conflicts.is_truthy()? {
        result.set_item("reason", label_conflicts(py, conflicts)?)?;
        result.set_item("conflicts", conflicts)?;
        return Ok(result.into_any());
    } else if !rtl_power.is_truthy()? {
        RTL_POWER_MISSING_REFUSAL
    } else {
        result.set_item("ready", true)?;
        result.set_item(
            "reason",
            label_note(py, &row, AVAILABLE_REASON_PREFIX, AVAILABLE_REASON_SUFFIX)?,
        )?;
        return Ok(result.into_any());
    };
    result.set_item("reason", refusal)?;
    Ok(result.into_any())
}
fn label_conflicts<'p>(py: Python<'p>, conflicts: &Obj<'p>) -> Out<'p> {
    CONFLICT_REFUSAL_PREFIX
        .into_bound_py_any(py)?
        .add(conflict_names(py, conflicts)?)?
        .add(CONFLICT_REFUSAL_SUFFIX)
}
fn rds_active(rds: &Obj<'_>) -> PyResult<bool> {
    Ok(!rds.is_none() && rds.call_method1("get", ("active",))?.is_truthy()?)
}
pub fn survey_idle_state(py: Python<'_>) -> Out<'_> {
    Ok(json!({"status":"idle","active":false,"session":null,"band":"fm","started_at":null,"ended_at":null,"error":null,"sweeps":0,"bins_analyzed":0,"candidates":[],"note":NO_SURVEY_NOTE}).into_py(py)?.into_bound(py))
}
pub fn survey_running_note<'p>(py: Python<'p>, band: &Obj<'p>) -> Out<'p> {
    label_note(
        py,
        &survey_band(py, band)?,
        MEASURING_NOTE_PREFIX,
        MEASURING_NOTE_SUFFIX,
    )
}
pub fn survey_running_state<'p>(
    py: Python<'p>,
    band: &Obj<'p>,
    session: &Obj<'p>,
    started_at: &Obj<'p>,
) -> Out<'p> {
    let state = survey_idle_state(py)?;
    state.set_item("status", "running")?;
    state.set_item("active", true)?;
    state.set_item("session", session)?;
    state.set_item("band", band)?;
    state.set_item("started_at", started_at)?;
    state.set_item("note", survey_running_note(py, band)?)?;
    Ok(state)
}
pub fn survey_snapshot<'p>(py: Python<'p>, state: &Obj<'p>) -> Out<'p> {
    let snapshot = PyDict::new(py);
    if !state.hasattr("keys")? {
        return Err(PyTypeError::new_err(format!(
            "'{}' object is not a mapping",
            state.get_type().name()?
        )));
    }
    snapshot.call_method1("update", (state,))?;
    let items = py
        .import("builtins")?
        .getattr("list")?
        .call1((state.get_item("candidates")?,))?;
    snapshot.set_item("candidates", items)?;
    snapshot.set_item("kind", SURVEY_STATE_KIND)?;
    Ok(snapshot.into_any())
}
pub fn survey_stop_state<'p>(py: Python<'p>, state: &Obj<'p>) -> Out<'p> {
    let active = state.call_method1("get", ("active",))?.is_truthy()?;
    let out = py.import("builtins")?.getattr("dict")?.call1((state,))?;
    if active {
        out.set_item("status", "stopping")?;
    }
    Ok(out)
}
pub fn survey_finalize_state<'p>(
    py: Python<'p>,
    state: &Obj<'p>,
    status: &Obj<'p>,
    ended_at: &Obj<'p>,
    error: &Obj<'p>,
    data: &Obj<'p>,
) -> Out<'p> {
    let out = py.import("builtins")?.getattr("dict")?.call1((state,))?;
    if data.is_truthy()? {
        out.call_method1("update", (data,))?;
    }
    out.set_item("status", status)?;
    out.set_item("active", false)?;
    out.set_item("ended_at", ended_at)?;
    out.set_item("error", error)?;
    Ok(out)
}
pub fn survey_start_refusal<'p>(
    py: Python<'p>,
    active: &Obj<'p>,
    availability: &Obj<'p>,
) -> Out<'p> {
    if active.is_truthy()? {
        return ALREADY_RUNNING_REFUSAL.into_bound_py_any(py);
    }
    if !availability.get_item("ready")?.is_truthy()? {
        return availability.get_item("reason");
    }
    Ok(py.None().into_bound(py))
}
pub fn survey_preflight_refusal<'p>(py: Python<'p>, conflicts: &Obj<'p>, rds: &Obj<'p>) -> Out<'p> {
    (conflicts.is_truthy()? || rds_active(rds)?)
        .then_some(PREFLIGHT_OCCUPIED_REFUSAL)
        .into_bound_py_any(py)
}
pub fn survey_binary_refusal<'p>(py: Python<'p>, binary: &Obj<'p>) -> Out<'p> {
    (!binary.is_truthy()?)
        .then_some(RTL_POWER_GONE_REFUSAL)
        .into_bound_py_any(py)
}
pub fn survey_read_budget(py: Python<'_>) -> Out<'_> {
    (MAX_SURVEY_BYTES + 1).into_bound_py_any(py)
}
pub fn survey_output_refusal<'p>(py: Python<'p>, byte_length: &Obj<'p>) -> Out<'p> {
    byte_length
        .gt(MAX_SURVEY_BYTES)?
        .then_some(OUTPUT_TOO_LARGE_REFUSAL)
        .into_bound_py_any(py)
}
pub fn survey_stop_reason<'p>(py: Python<'p>, stop_requested: &Obj<'p>) -> Out<'p> {
    stop_requested
        .is_truthy()?
        .then_some(USER_STOP_REFUSAL)
        .into_bound_py_any(py)
}
pub fn survey_deadline_reached<'p>(
    _: Python<'p>,
    elapsed_seconds: &Obj<'p>,
    max_seconds: &Obj<'p>,
) -> Out<'p> {
    elapsed_seconds.rich_compare(max_seconds, pyo3::basic::CompareOp::Ge)
}
