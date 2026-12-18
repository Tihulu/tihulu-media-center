//! Frozen model-market decisions. Python values retain their comparison, iteration,
//! formatting and attribute protocols at the native boundary.
use pyo3::{
    exceptions::{PyAttributeError, PyTypeError, PyValueError},
    prelude::*,
    types::{PyBool, PyDict, PyInt, PyList, PySlice, PyString},
};
pub type Value<'p> = Bound<'p, PyAny>;
type Answer<'p> = PyResult<Value<'p>>;
const UPSTREAM_BASE: &str = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/";
const UPSTREAM_HOST_PREFIX: &str = "https://huggingface.co/";
const REMOTE_BACKEND: &str = "whisper.cpp CPU/CUDA depending on installed engine";
const REMOTE_SOURCE: &str = "Official upstream Hugging Face GGML model";
const ARGOS_PAIR_SEPARATOR: &str = " -> ";
const UNKNOWN_MODEL_REFUSAL: &str = "Unknown curated/verified model";
const UNKNOWN_ENTRY_REFUSAL: &str = "Unknown model catalog entry";
const INVALID_LOCAL_SIZE_REFUSAL: &str = "Invalid Whisper model size";
const SIZE_LIMIT_REFUSAL: &str = "Model exceeds size limit";
const SHA_MISMATCH_REFUSAL: &str = "SHA-256 mismatch: refusing unverified model";
const ALREADY_INSTALLED_REFUSAL: &str = "This model is already installed";
const INSECURE_REDIRECT_REFUSAL: &str = "Insecure model download redirect";
const DOWNLOAD_SIZE_REFUSAL: &str = "Download exceeds size limit";
const SYMLINK_REFUSAL: &str = "Refusing to follow model symlink";
const INVALID_ARGOS_PAIR_REFUSAL: &str = "Invalid Argos language pair";
const ARGOS_UNAVAILABLE_REFUSAL: &str = concat!(
    "Requested translation package is unavailable ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "from official Argos index"
);
const ARGOS_ONE_PACKAGE_REFUSAL: &str = concat!(
    "Expected exactly one installed Argos package ", // recorded-literal: the frozen module spells this sentence as adjacent literal pieces
    "for this language pair"
);
const ARGOS_HOME_REFUSAL: &str = concat!(
    "Refusing to uninstall Argos package outside the ",
    "user's home directory"
);
const REMOTE_LISTING_REFUSAL: &str = "Unexpected model listing";
const REMOTE_HOST_REFUSAL: &str = "Model index was redirected to untrusted host";
const REMOTE_LENGTH_REFUSAL: &str = "Model index unexpectedly large";
const REMOTE_SIZE_REFUSAL: &str = "Model index too large";
const ALLOWED_MODELS: &[&str] = &[
    "base",
    "small",
    "medium",
    "large-v3",
    "large-v3-q5_0",
    "large-v3-turbo",
    "large-v3-turbo-q5_0",
];
const ARGOS_LANGUAGES: &[&str] = &["de", "en", "tr"];
fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}
fn refusal<'p>(py: Python<'p>, failed: bool, msg: &str) -> Value<'p> {
    if failed {
        PyString::new(py, msg).into_any()
    } else {
        none(py)
    }
}
fn boolean(py: Python<'_>, v: bool) -> Value<'_> {
    PyBool::new(py, v).to_owned().into_any()
}
fn member(value: &Value, choices: &[&str]) -> PyResult<bool> {
    for choice in choices {
        if value.eq(*choice)? {
            return Ok(true);
        }
    }
    Ok(false)
}
fn lexical_path<'p>(v: &Value<'p>) -> Answer<'p> {
    v.py()
        .import("pathlib")?
        .getattr("PurePosixPath")?
        .call1((v,))
}
fn matches(value: &Value, pattern: &str) -> PyResult<bool> {
    Ok(!value
        .py()
        .import("re")?
        .call_method1("fullmatch", (pattern, value))?
        .is_none())
}
const SHA256_PATTERN: &str = r"[a-f0-9]{64}";
fn get<'p>(mapping: &Value<'p>, key: &str) -> Answer<'p> {
    mapping.call_method1("get", (key,))
}
pub fn model_filename(key: Value) -> Answer {
    let py = key.py();
    let field = py.import("builtins")?.call_method1("format", (key,))?;
    PyString::new(py, "ggml-").add(field)?.add(".bin")
}
pub fn entry_refusal<'p>(key: Value<'p>, catalog: Value<'p>) -> Answer<'p> {
    Ok(refusal(
        key.py(),
        !catalog.contains(&key)?,
        UNKNOWN_MODEL_REFUSAL,
    ))
}
pub fn model_file_path<'p>(root: Value<'p>, filename: Value<'p>) -> Answer<'p> {
    Ok(lexical_path(&root)?.div(filename)?.str()?.into_any())
}
pub fn manifest_accepted<'p>(
    is_file: Value<'p>,
    is_symlink: Value<'p>,
    size_bytes: Value<'p>,
) -> Answer<'p> {
    if is_file.is_truthy()? && !is_symlink.is_truthy()? {
        size_bytes.rich_compare(80_000, pyo3::basic::CompareOp::Le)
    } else {
        Ok(boolean(is_file.py(), false))
    }
}
fn verified(key: &Value, desc: &Value) -> PyResult<bool> {
    if !member(key, ALLOWED_MODELS)? || !desc.is_instance_of::<PyDict>() {
        return Ok(false);
    }
    let filename = model_filename(key.clone())?;
    if !get(desc, "filename")?.eq(&filename)?
        || !get(desc, "url")?.eq(PyString::new(key.py(), UPSTREAM_BASE).add(&filename)?)?
    {
        return Ok(false);
    }
    let sha = get(desc, "sha256")?;
    if !sha.is_instance_of::<PyString>() || !matches(&sha, SHA256_PATTERN)? {
        return Ok(false);
    }
    let size = get(desc, "max_bytes")?;
    Ok(size.is_exact_instance_of::<PyInt>() && size.gt(1_000_000)? && size.le(4_200_000_000u64)?)
}
pub fn verified_manifest_entry<'p>(key: Value<'p>, desc: Value<'p>) -> Answer<'p> {
    Ok(boolean(key.py(), verified(&key, &desc)?))
}
pub fn verified_manifest_catalog(saved: Value) -> Answer {
    let out = PyDict::new(saved.py());
    if saved.is_instance_of::<PyDict>() {
        for pair in saved.call_method0("items")?.try_iter()? {
            let (k, v) = pair?.extract::<(Value, Value)>()?;
            if verified(&k, &v)? {
                out.set_item(k, v)?
            }
        }
    }
    Ok(out.into_any())
}
pub fn refresh_metadata(catalog: Value) -> Answer {
    let out = PyDict::new(catalog.py());
    for pair in catalog.call_method0("items")?.try_iter()? {
        let (k, v) = pair?.extract::<(Value, Value)>()?;
        k.hash()?;
        if !member(&k, &["tiny", "small"])? {
            out.set_item(k, v)?
        }
    }
    Ok(out.into_any())
}
pub fn refresh_outcome(results: Value) -> Answer {
    if results.is_truthy()? {
        results.py().get_type::<PyList>().call1((results,))
    } else {
        Ok(PyList::empty(results.py()).into_any())
    }
}
pub fn add_local_guard_chain<'p>(
    key: Value<'p>,
    catalog: Value<'p>,
    source_is_dir: Value<'p>,
    source_size: Value<'p>,
) -> Answer<'p> {
    let first = entry_refusal(key.clone(), catalog.clone())?;
    if !first.is_none() {
        return Ok(first);
    }
    Ok(refusal(
        key.py(),
        source_is_dir.is_truthy()?
            || source_size.gt(catalog.get_item(&key)?.get_item("max_bytes")?)?,
        INVALID_LOCAL_SIZE_REFUSAL,
    ))
}
pub fn copy_size_refusal<'p>(total: Value<'p>, max_bytes: Value<'p>) -> Answer<'p> {
    Ok(refusal(
        total.py(),
        total.gt(max_bytes)?,
        SIZE_LIMIT_REFUSAL,
    ))
}
pub fn digest_refusal<'p>(digest: Value<'p>, expected_sha: Value<'p>) -> Answer<'p> {
    Ok(refusal(
        digest.py(),
        digest.ne(expected_sha)?,
        SHA_MISMATCH_REFUSAL,
    ))
}
pub fn download_entry_refusal<'p>(key: Value<'p>, catalog: Value<'p>) -> Answer<'p> {
    Ok(refusal(
        key.py(),
        !catalog.contains(&key)?,
        UNKNOWN_ENTRY_REFUSAL,
    ))
}
pub fn download_installed_refusal(already_installed: Value) -> Answer {
    Ok(refusal(
        already_installed.py(),
        already_installed.is_truthy()?,
        ALREADY_INSTALLED_REFUSAL,
    ))
}
pub fn download_guard_chain<'p>(
    key: Value<'p>,
    catalog: Value<'p>,
    already_installed: Value<'p>,
) -> Answer<'p> {
    let first = download_entry_refusal(key, catalog)?;
    if first.is_none() {
        download_installed_refusal(already_installed)
    } else {
        Ok(first)
    }
}
pub fn download_redirect_refusal(final_url: Value) -> Answer {
    Ok(refusal(
        final_url.py(),
        final_url
            .call_method1("split", ("/",))?
            .get_item(0)?
            .ne("https:")?,
        INSECURE_REDIRECT_REFUSAL,
    ))
}
pub fn expected_download_length<'p>(raw_length: Value<'p>, max_bytes: Value<'p>) -> Answer<'p> {
    let py = raw_length.py();
    match py.get_type::<PyInt>().call1((raw_length,)) {
        Ok(length) if length.gt(0)? && length.le(max_bytes)? => Ok(length),
        Ok(_) => Ok(none(py)),
        Err(e) if e.is_instance_of::<PyTypeError>(py) || e.is_instance_of::<PyValueError>(py) => {
            Ok(none(py))
        }
        Err(e) => Err(e),
    }
}
pub fn download_size_refusal<'p>(total: Value<'p>, max_bytes: Value<'p>) -> Answer<'p> {
    Ok(refusal(
        total.py(),
        total.gt(max_bytes)?,
        DOWNLOAD_SIZE_REFUSAL,
    ))
}
pub fn remove_symlink_refusal(key_is_symlink: Value) -> Answer {
    Ok(refusal(
        key_is_symlink.py(),
        key_is_symlink.is_truthy()?,
        SYMLINK_REFUSAL,
    ))
}
pub fn remove_guard_chain<'p>(
    key: Value<'p>,
    catalog: Value<'p>,
    key_is_symlink: Value<'p>,
) -> Answer<'p> {
    let first = entry_refusal(key, catalog)?;
    if first.is_none() {
        remove_symlink_refusal(key_is_symlink)
    } else {
        Ok(first)
    }
}
pub fn capability_report<'p>(
    devices: Value<'p>,
    speech: Value<'p>,
    argos_pairs: Value<'p>,
    models: Value<'p>,
) -> Answer<'p> {
    let report = PyDict::new(devices.py());
    for (k, v) in [
        ("devices", devices),
        ("speech", speech),
        ("argos_pairs", argos_pairs),
        ("models", models),
    ] {
        report.set_item(k, v)?
    }
    Ok(report.into_any())
}
pub fn parse_remote_catalog<'p>(entries: Value<'p>, search: Value<'p>) -> Answer<'p> {
    let py = entries.py();
    if !entries.is_instance_of::<PyList>() || entries.len()? > 600 {
        return Err(PyValueError::new_err(REMOTE_LISTING_REFUSAL));
    }
    let query = if search.is_truthy()? {
        search
            .str()?
            .call_method0("lower")?
            .call_method0("strip")?
            .get_item(PySlice::new(py, 0, 70, 1))?
    } else {
        PyString::new(py, "").into_any()
    };
    let catalog = PyDict::new(py);
    for row in entries.try_iter()? {
        let row = row?;
        if !row.is_instance_of::<PyDict>() {
            continue;
        }
        let path = get(&row, "path")?;
        if !path.is_instance_of::<PyString>() || !matches(&path, r"ggml-[a-z0-9_.-]{3,45}\.bin")? {
            continue;
        }
        let name = path
            .call_method1("removeprefix", ("ggml-",))?
            .call_method1("removesuffix", (".bin",))?;
        if !member(&name, ALLOWED_MODELS)? || (query.is_truthy()? && !name.contains(&query)?) {
            continue;
        }
        let lfs = get(&row, "lfs")?;
        let sha = if lfs.is_instance_of::<PyDict>() {
            lfs.call_method1("get", ("oid", ""))?
        } else {
            PyString::new(py, "").into_any()
        };
        let sha = if sha.call_method1("startswith", ("sha256:",))?.is_truthy()? {
            sha.get_item(PySlice::new(py, 7, isize::MAX, 1))?
        } else {
            sha
        };
        if !matches(&sha, SHA256_PATTERN)? {
            continue;
        }
        let size = get(&row, "size")?;
        if !size.is_exact_instance_of::<PyInt>()
            || size.lt(1_000_000)?
            || size.gt(4_100_000_000u64)?
        {
            continue;
        }
        let size = size.extract::<u64>()?;
        let result = PyDict::new(py);
        let title = name
            .call_method1("replace", ("-", " "))?
            .call_method0("title")?;
        result.set_item(
            "name",
            PyString::new(py, "Whisper ")
                .add(title)?
                .add(" multilingual")?,
        )?;
        result.set_item("size_mb", size.div_ceil(1_000_000))?;
        result.set_item("backend", REMOTE_BACKEND)?;
        result.set_item("url", PyString::new(py, UPSTREAM_BASE).add(&path)?)?;
        result.set_item("sha256", sha)?;
        result.set_item("filename", path)?;
        result.set_item("max_bytes", (size + 1024).max(size * 101 / 100))?;
        result.set_item(
            "quality",
            if name.call_method1("startswith", ("large",))?.is_truthy()? || name.eq("medium")? {
                "high"
            } else {
                "balanced"
            },
        )?;
        result.set_item("source", REMOTE_SOURCE)?;
        catalog.set_item(name, result)?
    }
    Ok(catalog.into_any())
}
pub fn remote_index_host_refusal(url: Value) -> Answer {
    Ok(refusal(
        url.py(),
        !url.call_method1("startswith", (UPSTREAM_HOST_PREFIX,))?
            .is_truthy()?,
        REMOTE_HOST_REFUSAL,
    ))
}
pub fn remote_index_length_refusal(content_length: Value) -> Answer {
    let py = content_length.py();
    Ok(refusal(
        py,
        py.get_type::<PyInt>()
            .call1((content_length,))?
            .gt(2_000_000)?,
        REMOTE_LENGTH_REFUSAL,
    ))
}
pub fn remote_index_size_refusal(payload_length: Value) -> Answer {
    Ok(refusal(
        payload_length.py(),
        payload_length.gt(2_000_000)?,
        REMOTE_SIZE_REFUSAL,
    ))
}
pub fn argos_pair_refusal<'p>(source: Value<'p>, target: Value<'p>) -> Answer<'p> {
    Ok(refusal(
        source.py(),
        !member(&source, ARGOS_LANGUAGES)?
            || !member(&target, ARGOS_LANGUAGES)?
            || source.eq(target)?,
        INVALID_ARGOS_PAIR_REFUSAL,
    ))
}
pub fn argos_lookup_refusal(found: Value) -> Answer {
    Ok(refusal(
        found.py(),
        found.is_none(),
        ARGOS_UNAVAILABLE_REFUSAL,
    ))
}
pub fn argos_pair_label<'p>(source: Value<'p>, target: Value<'p>) -> Answer<'p> {
    source.add(ARGOS_PAIR_SEPARATOR)?.add(target)
}
fn attr_or<'p>(obj: &Value<'p>, name: &str, fallback: &str) -> Answer<'p> {
    match obj.getattr(name) {
        Err(e) if e.is_instance_of::<PyAttributeError>(obj.py()) => {
            Ok(PyString::new(obj.py(), fallback).into_any())
        }
        other => other,
    }
}
fn argos_entries(packages: Value, available: bool) -> Answer {
    let py = packages.py();
    let out = PyList::empty(py);
    for package in packages.try_iter()? {
        let p = package?;
        if !member(&p.getattr("from_code")?, ARGOS_LANGUAGES)?
            || !member(&p.getattr("to_code")?, ARGOS_LANGUAGES)?
        {
            continue;
        }
        if available
            && (!p.getattr("from_code")?.ne(p.getattr("to_code")?)?
                || !attr_or(&p, "type", "translate")?.eq("translate")?)
        {
            continue;
        }
        let row = PyDict::new(py);
        row.set_item("source", p.getattr("from_code")?)?;
        row.set_item("target", p.getattr("to_code")?)?;
        if available {
            row.set_item("version", attr_or(&p, "package_version", "")?)?
        }
        row.set_item("name", p.str()?)?;
        if !available {
            row.set_item("path", p.getattr("package_path")?.str()?)?
        }
        out.append(row)?
    }
    Ok(out.into_any())
}
pub fn argos_available_entries(packages: Value) -> Answer {
    argos_entries(packages, true)
}
pub fn argos_installed_entries(packages: Value) -> Answer {
    argos_entries(packages, false)
}
pub fn argos_single_package_refusal(installed_count: Value) -> Answer {
    Ok(refusal(
        installed_count.py(),
        installed_count.ne(1)?,
        ARGOS_ONE_PACKAGE_REFUSAL,
    ))
}
pub fn argos_home_refusal<'p>(location: Value<'p>, home: Value<'p>) -> Answer<'p> {
    Ok(refusal(
        location.py(),
        !lexical_path(&location)?
            .call_method1("is_relative_to", (lexical_path(&home)?,))?
            .is_truthy()?,
        ARGOS_HOME_REFUSAL,
    ))
}
pub fn argos_remove_guard_chain<'p>(
    installed_count: Value<'p>,
    location: Value<'p>,
    home: Value<'p>,
) -> Answer<'p> {
    let first = argos_single_package_refusal(installed_count)?;
    if first.is_none() {
        argos_home_refusal(location, home)
    } else {
        Ok(first)
    }
}
