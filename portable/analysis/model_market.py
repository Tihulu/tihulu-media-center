#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline model-market contracts (candidate for ``ai.model.market``: the
owner-triggered, local-first, replaceable Whisper + Argos model library).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's model market. It reproduces the observable behaviour of the frozen
anchor, decision for decision, string for string, bound for bound and guard
for guard, on caller-supplied SYNTHETIC input only:

* ``tv_center/model_market.py`` (frozen ref ``7821769…``, blob
  ``1b190c3bf94face53dc222305cc860f4970d3b8d``, registry row
  ``ai.model.market``, anchor line 37, ``class ModelLibrary``) — the market
  surface itself. The registry row carries the label DOC_ONLY, but the anchor
  is a real implementation, so its pure decision contracts are ported here:
  * the curated ``CATALOG`` and the ``ggml-{key}.bin`` filename rule, ported
    verbatim;
  * the app-managed manifest guard chain (regular file, not a symlink, size
    cap) and the verified-entry predicate that decides which saved entries
    may join the catalog (frozen ``ALLOWED`` membership, filename and
    upstream-URL equality, 64-hex SHA-256, an ``int``-typed size bound with
    the frozen strict range), ported as ``manifest_accepted``,
    ``verified_manifest_entry`` and ``verified_manifest_catalog``;
  * ``refresh_online``'s pure halves — the metadata filter that keeps only
    non-curated entries and the empty-result decision — ported as
    ``refresh_metadata`` and ``refresh_outcome``;
  * the ``_path`` entry guard (the frozen ``ModelError`` message), the
    catalog-row status statements of ``installed()`` and the pure
    root/filename join, ported as ``entry_refusal``, ``installed_models``
    and ``model_file_path``;
  * ``add_local``'s guard order (entry guard first, then the directory/size
    refusal) and ``_copy_verified``'s verification order (the streaming size
    cap, then the SHA-256 mismatch refusal), ported as
    ``add_local_guard_chain``, ``copy_size_refusal`` and
    ``digest_refusal``;
  * ``download``'s pre-network guards (the catalog-entry refusal and the
    already-installed refusal) and its pure post-fetch decisions (the HTTPS
    redirect-scheme refusal, the Content-Length plausibility rule and the
    streaming size cap), ported as ``download_guard_chain``,
    ``download_redirect_refusal``, ``expected_download_length`` and
    ``download_size_refusal``;
  * ``remove``'s guard order (entry guard, then the symlink refusal),
    ported as ``remove_guard_chain``;
  * ``capability``'s result shape, ported as ``capability_report``;
  * the Argos decisions: the language-pair validation, the unavailable-index
    refusal, the ``source -> target`` result label, the available-package
    filter, the installed-package filter, the exactly-one-installed guard and
    the home-directory boundary guard, ported as ``argos_pair_refusal``,
    ``argos_lookup_refusal``, ``argos_pair_label``,
    ``argos_available_entries``, ``argos_installed_entries``,
    ``argos_single_package_refusal`` and ``argos_home_refusal``.
* the frozen companion ``tv_center/online_models.py`` (same ref, blob
  ``0cbce3cf3f2243b49c3b02e898141a875785a852``), referenced by the anchor for
  ``ALLOWED``/``BASE`` and by ``refresh_online`` for the catalog search:
  * ``parse_remote_catalog`` — the frozen remote-listing validator (the entry
    count bound, the path shape, the allow-list, the LFS SHA-256 rule, the
    size range and every derived field) — ported verbatim, because it is a
    pure decision over a caller-supplied listing;
  * ``search_official_models``'s pure decisions (the trusted-host refusal and
    the two index-size refusals), ported as ``remote_index_host_refusal``,
    ``remote_index_length_refusal`` and ``remote_index_size_refusal``.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported decision is an exact
  transcription of the frozen anchor: identical catalog rows, identical guard
  order, identical refusal message strings, identical bounds and identical
  result shapes. The offline suite proves it by running the frozen blobs and
  this module on the SAME synthetic input and comparing outputs exactly, and
  by quoting every frozen string, guard order and bound from the blob's own
  source text.
* **Synthetic input only.** No model, no download, no pip, no venv, no
  subprocess, no network, no HOME, no ``~`` expansion and no owner data is
  read, written, started or required: the catalog is plain data, every path
  fact is a caller-supplied label, predicate or mapping, every package is a
  plain caller-supplied stand-in object and every byte count is a plain int.
* **The IO halves stay in the live market.** The frozen ``ModelLibrary``'s
  ``mkdir``/``resolve``/``expanduser`` root setup, the manifest read,
  ``_copy_verified``'s staging file and ``os.replace``, ``download``'s and
  ``search_official_models``'s ``urlopen``, ``remove``'s ``unlink``,
  ``capability``'s ``textcenter`` device/transcript detection, the
  ``argostranslate`` imports, index update, package download, install and
  uninstall, and the bridge's subprocess and environment copy are
  file-system, subprocess, network, hardware and install actions this offline
  surface deliberately does NOT decide and never performs; they are quoted
  and parity-tested through the frozen code instead of being silently
  re-implemented.
* **Nothing is invented.** The two curated catalog rows, the upstream
  allow-list and base URL, the manifest bounds, the chunk sizes, the
  Argos vocabulary and every refusal and result string are the frozen
  constants; no third curated model, no wider size bound, no extra Argos
  language and no auto-download is added here. Two deliberately DISTINCT
  frozen refusal strings are preserved rather than merged: the ``_path``
  entry refusal ("Unknown curated/verified model") and the ``download``
  entry refusal ("Unknown model catalog entry"), as are the frozen
  manifest upper bound (4_200_000_000) and the frozen remote-listing limit
  (4_100_000_000).
* **Standard library only**, no imports outside it, and no import of the
  protected snapshot at runtime: the frozen blobs are a TEST reference, never
  a runtime dependency.

This is an offline contract surface. It is NOT the live model market, NOT an
installed model and NOT a speech or translation-quality claim: real
add/download/remove cycles, the actual weights, disk-space honesty and the
accuracy of the resulting transcription or translation remain separate
owner-authorized acceptance gates.
"""
from __future__ import annotations

import re
from pathlib import PurePosixPath

# ---------------------------------------------------------------------------
# Frozen curated catalog (model_market.py, 7821769…, module level)
# ---------------------------------------------------------------------------

# The frozen curated catalog, verbatim: only these checked HTTPS upstream
# Whisper files are downloadable in the live market.
CATALOG = {
    "tiny": {
        "name": "Whisper Tiny multilingual", "size_mb": 78, "backend": "whisper.cpp CPU",
        "url": "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.bin",
        "sha256": "be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21",
        "filename": "ggml-tiny.bin", "max_bytes": 90000000,
    },
    "small": {
        "name": "Whisper Small multilingual", "size_mb": 488, "backend": "whisper.cpp CPU",
        "url": "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin",
        "sha256": "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b",
        "filename": "ggml-small.bin", "max_bytes": 550000000,
    },
}

# The frozen app-managed model directory and manifest names, and the frozen
# default root suffix (the HOME half of that default is quoted).
DEFAULT_ROOT_SUFFIX = ".local/share/tihulu-tv-center/models"
MANIFEST_NAME = ".tihulu-verified-market.json"

# The frozen manifest guard bounds and file modes (the reads/writes quoted).
MANIFEST_MAX_BYTES = 80_000
ROOT_DIRECTORY_MODE = 0o700
STAGED_FILE_MODE = 0o600

# The frozen streaming bounds: the copy reads 1 MiB chunks, the download
# reads 256 KiB chunks and reports progress through a caller callback.
COPY_CHUNK_BYTES = 1024 * 1024
DOWNLOAD_CHUNK_BYTES = 256 * 1024

# The frozen network constants (the urlopen calls themselves are quoted).
DOWNLOAD_USER_AGENT = "TIHULU-TV-Center/0.1"
SEARCH_USER_AGENT = "TIHULU-TV-Center/0.2"
DOWNLOAD_TIMEOUT_S = 20

# ---------------------------------------------------------------------------
# Frozen companion constants (online_models.py, 7821769…, module level)
# ---------------------------------------------------------------------------

UPSTREAM_API = "https://huggingface.co/api/models/ggerganov/whisper.cpp/tree/main"
UPSTREAM_BASE = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/"
UPSTREAM_HOST_PREFIX = "https://huggingface.co/"
ALLOWED_MODELS = (
    "base", "small", "medium", "large-v3", "large-v3-q5_0",
    "large-v3-turbo", "large-v3-turbo-q5_0"
)
REMOTE_LIMIT_BYTES = 4_100_000_000
MAX_REMOTE_ENTRIES = 600
QUERY_MAX_CHARS = 70
REMOTE_INDEX_MAX_BYTES = 2_000_000
REMOTE_INDEX_READ_BYTES = 2_000_001

# The frozen derived catalog fields of parse_remote_catalog().
REMOTE_BACKEND = "whisper.cpp CPU/CUDA depending on installed engine"
REMOTE_SOURCE = "Official upstream Hugging Face GGML model"

# The frozen verified-manifest entry bounds: a saved entry must declare a
# size strictly above the floor and at most the frozen manifest ceiling.
# Deliberately NOT the same bound as REMOTE_LIMIT_BYTES above.
MANIFEST_MIN_BYTES = 1_000_000
MANIFEST_MODEL_MAX_BYTES = 4_200_000_000

# The frozen SHA-256 and remote-path shapes.
SHA256_RE = re.compile(r"[a-f0-9]{64}")
REMOTE_PATH_RE = re.compile(r"ggml-[a-z0-9_.-]{3,45}\.bin")

# The frozen capability() result keys, in the frozen order.
CAPABILITY_KEYS = ("devices", "speech", "argos_pairs", "models")

# The frozen Argos vocabulary and result-shaped strings.
ARGOS_LANGUAGES = ("de", "en", "tr")

# ---------------------------------------------------------------------------
# Frozen refusal and result strings (both blobs, 7821769…)
# ---------------------------------------------------------------------------

# The frozen _path() entry guard and the frozen download() entry guard: two
# deliberately distinct messages for two deliberately distinct decisions.
UNKNOWN_MODEL_REFUSAL = "Unknown curated/verified model"
UNKNOWN_ENTRY_REFUSAL = "Unknown model catalog entry"
INVALID_LOCAL_SIZE_REFUSAL = "Invalid Whisper model size"
SIZE_LIMIT_REFUSAL = "Model exceeds size limit"
SHA_MISMATCH_REFUSAL = "SHA-256 mismatch: refusing unverified model"
ALREADY_INSTALLED_REFUSAL = "This model is already installed"
INSECURE_REDIRECT_REFUSAL = "Insecure model download redirect"
DOWNLOAD_SIZE_REFUSAL = "Download exceeds size limit"
SYMLINK_REFUSAL = "Refusing to follow model symlink"

# The frozen Argos refusals and the frozen pair result label.
ARGOS_MISSING_PACKAGE_REFUSAL = "Argos Translate Python package unavailable"
ARGOS_CATALOG_REFUSAL = "Argos catalog not available"
INVALID_ARGOS_PAIR_REFUSAL = "Invalid Argos language pair"
ARGOS_UNAVAILABLE_REFUSAL = ("Requested translation package is unavailable "
                             "from official Argos index")
ARGOS_ONE_PACKAGE_REFUSAL = ("Expected exactly one installed Argos package "
                             "for this language pair")
ARGOS_HOME_REFUSAL = ("Refusing to uninstall Argos package outside the "
                      "user's home directory")
ARGOS_PAIR_SEPARATOR = " -> "

# The frozen companion refusals.
REMOTE_LISTING_REFUSAL = "Unexpected model listing"
REMOTE_HOST_REFUSAL = "Model index was redirected to untrusted host"
REMOTE_LENGTH_REFUSAL = "Model index unexpectedly large"
REMOTE_SIZE_REFUSAL = "Model index too large"


# ---------------------------------------------------------------------------
# Frozen catalog naming and entry validation
# ---------------------------------------------------------------------------

def model_filename(key):
    """The frozen ``ggml-{key}.bin`` filename rule, verbatim."""
    return f"ggml-{key}.bin"


def entry_refusal(key, catalog):
    """The frozen ``_path()`` entry guard, or ``None``.

    Exactly the frozen decision: a key outside the catalog is refused with
    the frozen message; nothing is created, resolved or expanded here. The
    frozen anchor raises ``ModelError`` carrying this message; the exception
    type belongs to the live market, so this surface returns the message.
    """
    if key not in catalog:
        return UNKNOWN_MODEL_REFUSAL
    return None


def model_file_path(root, filename):
    """The frozen ``self.root / filename`` join, on caller-supplied labels.

    The frozen ``self.root`` is a resolved directory this surface never
    touches; the join itself is the only part decided here, and it stays
    purely lexical.
    """
    return str(PurePosixPath(root) / filename)


# ---------------------------------------------------------------------------
# Frozen installed() status statements
# ---------------------------------------------------------------------------

def installed_models(catalog, root, installed):
    """The frozen ``installed()`` report, with caller-supplied file facts.

    Every key, value, unit and ordering is the frozen one. ``root`` is the
    caller-supplied directory label and ``installed`` is the caller-supplied
    predicate answering the frozen ``_path(key).is_file()`` question for one
    key; the filesystem itself is never read here.
    """
    return [
        {"id": key, "name": desc["name"], "size_mb": desc["size_mb"],
         "path": model_file_path(root, desc["filename"]),
         "installed": bool(installed(key))}
        for key, desc in catalog.items()
    ]


# ---------------------------------------------------------------------------
# Frozen manifest guard chain and verified-entry predicate
# ---------------------------------------------------------------------------

def manifest_accepted(is_file, is_symlink, size_bytes):
    """The frozen manifest guard conjunction, verbatim.

    Only a regular file that is not a symlink and is at most the frozen size
    cap is read; a symlinked or oversized manifest is ignored. Every fact is
    caller-supplied; nothing is opened.
    """
    return bool(is_file) and not is_symlink and size_bytes <= MANIFEST_MAX_BYTES


def verified_manifest_entry(key, desc):
    """The frozen verified-entry predicate, verbatim.

    A saved catalog entry may only join the market catalog when its key is on
    the frozen upstream allow-list, its filename and upstream URL are exactly
    the canonical ones for that key, its SHA-256 is 64 lowercase hex digits
    and its size bound is a real ``int`` (a boolean is not an int here, exactly
    like the frozen ``type(...) is int`` test) strictly inside the frozen
    range. Anything else is skipped, not repaired.
    """
    return bool(
        key in ALLOWED_MODELS and isinstance(desc, dict)
        and desc.get("filename") == model_filename(key)
        and desc.get("url") == UPSTREAM_BASE + model_filename(key)
        and isinstance(desc.get("sha256"), str)
        and SHA256_RE.fullmatch(desc["sha256"])
        and type(desc.get("max_bytes")) is int
        and MANIFEST_MIN_BYTES < desc["max_bytes"] <= MANIFEST_MODEL_MAX_BYTES)


def verified_manifest_catalog(saved):
    """The frozen manifest merge, verbatim.

    ``saved`` is the caller-supplied parsed manifest mapping. Only verified
    entries are returned, in the frozen iteration order; a non-mapping
    manifest contributes nothing, exactly like the frozen ``isinstance``
    guard. Malformed JSON is swallowed by the frozen ``except`` clause and
    is a parsing question this surface never sees.
    """
    if not isinstance(saved, dict):
        return {}
    return {key: desc for key, desc in saved.items()
            if verified_manifest_entry(key, desc)}


def refresh_metadata(catalog):
    """The frozen ``refresh_online`` metadata filter, verbatim.

    Only entries that are NOT in the curated catalog are remembered, so a
    re-pinned or newly verified entry stays selectable after a restart
    without network access while the curated rows are never duplicated. The
    frozen manifest write itself is a file action this surface never performs.
    """
    return {key: value for key, value in catalog.items()
            if key not in CATALOG}


def refresh_outcome(results):
    """The frozen ``refresh_online`` result decision, verbatim.

    An empty search result leaves the catalog untouched and returns the
    frozen empty list; otherwise the frozen list of results is returned. The
    network search itself is quoted and never performed here.
    """
    if not results:
        return []
    return list(results)


# ---------------------------------------------------------------------------
# Frozen add_local() / _copy_verified() verification order
# ---------------------------------------------------------------------------

def add_local_guard_chain(key, catalog, source_is_dir, source_size):
    """The frozen ``add_local`` guard order, verbatim.

    The frozen method first resolves the supplied source path (a
    strict-resolve filesystem half quoted here and supplied by the caller as
    its facts), then the ``_path`` entry guard, then the directory/size
    refusal. The caller supplies whether the source is a directory and its
    size; the copy itself stays in the live market.
    """
    refusal = entry_refusal(key, catalog)
    if refusal is not None:
        return refusal
    if source_is_dir or source_size > catalog[key]["max_bytes"]:
        return INVALID_LOCAL_SIZE_REFUSAL
    return None


def copy_size_refusal(total, max_bytes):
    """The frozen ``_copy_verified`` streaming size cap, verbatim.

    The bound is strict, so a file exactly at the cap still passes; the
    staged temporary file and its ``os.replace`` are quoted.
    """
    if total > max_bytes:
        return SIZE_LIMIT_REFUSAL
    return None


def digest_refusal(digest, expected_sha):
    """The frozen ``_copy_verified`` verification order, verbatim.

    The digest is computed by the live market over the staged copy; this
    surface only decides the frozen comparison and reports the frozen
    refusal for an unverified model.
    """
    if digest != expected_sha:
        return SHA_MISMATCH_REFUSAL
    return None


# ---------------------------------------------------------------------------
# Frozen download() guards and post-fetch decisions
# ---------------------------------------------------------------------------

def download_entry_refusal(key, catalog):
    """The frozen ``download`` entry guard, or ``None``.

    Deliberately NOT the ``_path`` guard: the frozen download reports its own
    message for a key that is not a catalog entry.
    """
    if key not in catalog:
        return UNKNOWN_ENTRY_REFUSAL
    return None


def download_installed_refusal(already_installed):
    """The frozen already-installed guard, verbatim.

    The frozen check follows symlinks (``exists()``), unlike ``remove``'s
    symlink refusal; that file-state fact is caller-supplied here.
    """
    if already_installed:
        return ALREADY_INSTALLED_REFUSAL
    return None


def download_guard_chain(key, catalog, already_installed):
    """The frozen ``download`` pre-network guards, in their frozen order.

    The catalog entry is decided first and the already-installed state
    second, before any request is built; the request and the fetch itself
    are quoted and never performed here.
    """
    refusal = download_entry_refusal(key, catalog)
    if refusal is not None:
        return refusal
    return download_installed_refusal(already_installed)


def download_redirect_refusal(final_url):
    """The frozen redirect-scheme guard, verbatim.

    Only a first URL component of ``https:`` is accepted: an HTTP or
    file redirect is refused, because redirects may go anywhere. The caller
    supplies the final URL the frozen response reported.
    """
    if final_url.split("/")[0] != "https:":
        return INSECURE_REDIRECT_REFUSAL
    return None


def expected_download_length(raw_length, max_bytes):
    """The frozen Content-Length plausibility rule, verbatim.

    An absent or unparsable header, and a header outside ``0 < expected <=
    max_bytes``, both yield ``None``: no percentage is displayed unless the
    server supplies a plausible length. ``max_bytes`` is a safety cap, NOT
    the content's true size.
    """
    try:
        expected = int(raw_length)
    except (TypeError, ValueError):
        return None
    if not 0 < expected <= max_bytes:
        return None
    return expected


def download_size_refusal(total, max_bytes):
    """The frozen download streaming size cap, verbatim (strict bound)."""
    if total > max_bytes:
        return DOWNLOAD_SIZE_REFUSAL
    return None


# ---------------------------------------------------------------------------
# Frozen remove() guard chain
# ---------------------------------------------------------------------------

def remove_symlink_refusal(key_is_symlink):
    """The frozen ``remove`` symlink guard, verbatim.

    A symlinked model file is never followed and never removed. The unlink
    itself is a file action this surface never performs.
    """
    if key_is_symlink:
        return SYMLINK_REFUSAL
    return None


def remove_guard_chain(key, catalog, key_is_symlink):
    """The frozen ``remove`` guard order, verbatim.

    The ``_path`` entry guard comes first, then the symlink guard; a model
    whose file is merely absent is removed by doing nothing and the frozen
    path string is still returned.
    """
    refusal = entry_refusal(key, catalog)
    if refusal is not None:
        return refusal
    return remove_symlink_refusal(key_is_symlink)


# ---------------------------------------------------------------------------
# Frozen capability() result shape
# ---------------------------------------------------------------------------

def capability_report(devices, speech, argos_pairs, models):
    """The frozen ``capability`` report shape, verbatim.

    The four frozen keys, in the frozen order, carrying the caller-supplied
    device profile, speech backend, installed Argos pairs and model rows.
    The frozen ``detect_devices`` and ``installed_translation_pairs`` calls
    are hardware and install-state questions this surface never decides.
    """
    return {"devices": devices, "speech": speech,
            "argos_pairs": argos_pairs, "models": models}


# ---------------------------------------------------------------------------
# Frozen remote-listing validation (online_models.py, 7821769…)
# ---------------------------------------------------------------------------

def parse_remote_catalog(entries, search=""):
    """The frozen ``parse_remote_catalog``, verbatim.

    Only canonical GGML weights with official LFS SHA-256 hashes from the
    frozen allow-list are accepted, and only within the frozen entry-count
    and size bounds; every derived field (display name, rounded size,
    backend, URL, safety cap and quality label) is the frozen one. The
    caller supplies the listing; the upstream fetch is quoted and never
    performed here.
    """
    if not isinstance(entries, list) or len(entries) > MAX_REMOTE_ENTRIES:
        raise ValueError(REMOTE_LISTING_REFUSAL)
    query = str(search or "").lower().strip()[:QUERY_MAX_CHARS]
    catalog = {}
    for row in entries:
        if not isinstance(row, dict):
            continue
        path = row.get("path", "")
        if not isinstance(path, str) or not REMOTE_PATH_RE.fullmatch(path):
            continue
        name = path.removeprefix("ggml-").removesuffix(".bin")
        if name not in ALLOWED_MODELS or (query and query not in name):
            continue
        lfs = row.get("lfs", {})
        sha = lfs.get("oid", "") if isinstance(lfs, dict) else ""
        if sha.startswith("sha256:"):
            sha = sha[7:]
        if not SHA256_RE.fullmatch(sha):
            continue
        size = row.get("size")
        if type(size) is not int or not 1_000_000 <= size <= REMOTE_LIMIT_BYTES:
            continue
        catalog[name] = {
            "name": "Whisper " + name.replace("-", " ").title() + " multilingual",
            "size_mb": (size + 999_999) // 1_000_000,
            "backend": REMOTE_BACKEND, "url": UPSTREAM_BASE + path, "sha256": sha,
            "filename": path, "max_bytes": max(size + 1024, size * 101 // 100),
            "quality": ("high" if name.startswith("large") or name=="medium"
                        else "balanced"),
            "source": REMOTE_SOURCE,
        }
    return catalog


def remote_index_host_refusal(url):
    """The frozen trusted-host guard of the index search, verbatim.

    The caller supplies the final URL the frozen response reported; an
    untrusted host is refused. The fetch itself is quoted.
    """
    if not url.startswith(UPSTREAM_HOST_PREFIX):
        return REMOTE_HOST_REFUSAL
    return None


def remote_index_length_refusal(content_length):
    """The frozen Content-Length cap of the index search, verbatim.

    A missing header counts as zero, exactly like the frozen default.
    """
    if int(content_length) > REMOTE_INDEX_MAX_BYTES:
        return REMOTE_LENGTH_REFUSAL
    return None


def remote_index_size_refusal(payload_length):
    """The frozen read-size cap of the index search, verbatim.

    A deliberately distinct second bound with its own message: the header
    check cannot see a truncated or lying server, so the payload is re-checked
    after the bounded read.
    """
    if payload_length > REMOTE_INDEX_MAX_BYTES:
        return REMOTE_SIZE_REFUSAL
    return None


# ---------------------------------------------------------------------------
# Frozen Argos decisions (model_market.py, 7821769…, module level)
# ---------------------------------------------------------------------------

def argos_pair_refusal(source, target):
    """The frozen ``argos_install`` pair validation, verbatim.

    Only the frozen three languages are installable, and a source may never
    equal its target. The package lookup and the download/install itself are
    quoted and never performed here.
    """
    if source not in ARGOS_LANGUAGES or target not in ARGOS_LANGUAGES or source == target:
        return INVALID_ARGOS_PAIR_REFUSAL
    return None


def argos_lookup_refusal(found):
    """The frozen unavailable-package refusal decision, verbatim.

    ``found`` is the caller-supplied package stand-in the frozen lookup
    located (or ``None``); the index search itself is quoted.
    """
    if found is None:
        return ARGOS_UNAVAILABLE_REFUSAL
    return None


def argos_pair_label(source, target):
    """The frozen ``source -> target`` result label, verbatim."""
    return source + ARGOS_PAIR_SEPARATOR + target


def argos_available_entries(packages):
    """The frozen ``argos_available_pairs`` filter, verbatim.

    Only packages between the frozen languages, in BOTH directions, of the
    translate type are listed; every other package is filtered out. The
    caller supplies the package stand-ins; the official index fetch and the
    optional ``update_package_index`` refresh are quoted.
    """
    return [{"source": p.from_code, "target": p.to_code,
             "version": getattr(p, "package_version", ""),
             "name": str(p)}
            for p in packages if p.from_code in ARGOS_LANGUAGES
            and p.to_code in ARGOS_LANGUAGES and p.from_code != p.to_code
            and getattr(p, "type", "translate") == "translate"]


def argos_installed_entries(packages):
    """The frozen ``argos_installed_pairs`` filter, verbatim.

    Deliberately NOT the available-pairs filter: the installed list keeps a
    same-language pair and does not check the package type, and it reports
    the install path instead of the version. The caller supplies the package
    stand-ins; ``get_installed_packages`` is quoted.
    """
    return [{"source": p.from_code, "target": p.to_code,
             "name": str(p), "path": str(p.package_path)}
            for p in packages
            if p.from_code in ARGOS_LANGUAGES and p.to_code in ARGOS_LANGUAGES]


def argos_single_package_refusal(installed_count):
    """The frozen exactly-one-installed guard, verbatim.

    Removing an ambiguous or already-absent pair is refused instead of
    guessing which package to uninstall.
    """
    if installed_count != 1:
        return ARGOS_ONE_PACKAGE_REFUSAL
    return None


def argos_home_refusal(location, home):
    """The frozen home-boundary guard, on caller-supplied labels.

    The frozen guard resolves both paths (a filesystem half quoted here), so
    this lexical form preserves the frozen decision for labels that need no
    resolution: a package inside the user's home may be uninstalled, one
    outside it may not. Nothing is deleted here.
    """
    if not PurePosixPath(location).is_relative_to(PurePosixPath(home)):
        return ARGOS_HOME_REFUSAL
    return None


def argos_remove_guard_chain(installed_count, location, home):
    """The frozen ``argos_remove`` guard order, verbatim.

    The exactly-one-installed guard is decided first and the home-directory
    boundary second, exactly like the frozen anchor; the actual uninstall is
    a package action this surface never performs.
    """
    refusal = argos_single_package_refusal(installed_count)
    if refusal is not None:
        return refusal
    return argos_home_refusal(location, home)