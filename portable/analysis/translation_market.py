#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline translation-model-market contracts (candidate for
``translation.market``: the owner-confirmed install/remove of the optional
higher-capacity NLLB translator model).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's translation model market. It reproduces the observable behaviour of
the frozen anchor, decision for decision, string for string, bound for bound
and guard for guard, on caller-supplied SYNTHETIC input only:

* ``tv_center/translation_market.py`` (frozen ref ``7821769…``, blob
  ``3476f1bb43941bf27182cd91aba5a7b0dcbed5ee``, registry row
  ``translation.market``, anchor line 59, ``class TranslationModelMarket``) —
  the market surface itself:
  * the entry/language-pair validation it delegates to its companion
    ``tv_center/language_codes.py`` (same ref, blob
    ``d58cea32272eda7a63d6b991aa63b437db5ea736``): ``language_code`` with the
    frozen ISO 639-1 vocabulary, the frozen alias table, the frozen
    ``nllb=True`` full-token escape hatch and the frozen ``ValueError``
    strings, ported verbatim as ``language_code`` / ``translation_language``;
  * ``nllb_code`` (the frozen familiar-code convenience table, whose complete
    NLLB tokens such as ``srp_Cyrl`` pass through and whose 2-letter codes
    without an NLLB entry are refused with the frozen empty-string rule) and
    ``nllb_token_id`` (the fused code/token decision against a
    caller-supplied tokenizer capability: the frozen dict path
    ``lang_code_to_id`` and the frozen ``convert_tokens_to_ids`` path with the
    same unk/None/negative refusal), ported verbatim;
  * ``status`` (the frozen installed AND of three caller-supplied file-state
    booleans, plus every frozen capability statement: model name, license,
    disk and RAM statements, runtime description), ported as
    ``installed_state`` and ``model_status``;
  * ``install``'s guard chain and refusal strings, composed in the frozen
    source order by ``install_refusal`` and ported individually as
    ``install_root_refusal``, ``install_storage_refusal``,
    ``install_nested_refusal``, ``install_symlink_refusal``,
    ``dependency_refusal``, ``download_refusal``,
    ``install_files_refusal``, ``install_selftest_refusal`` and
    ``install_success``, together with the bounded-tail builders
    (``bounded_prefix`` / ``bounded_suffix``) that keep every frozen truncation
    bound (500, 600, 360, 300 and 3000 bytes);
  * ``selftest``'s pure classification of a run (the two pre-flight
    refusals, the signal branch, the last-known-exception scan over the
    frozen prefix list, the exit-code fallback and the result-shape decision),
    ported as ``selftest_preflight_refusal``,
    ``selftest_failure_reason``, ``selftest_failure``, ``selftest_outcome``
    and ``selftest_exception_reason``;
  * ``_download``'s verification order — the ordered required-file probe and
    its message, the size floor, the canonical shared-embedding alias
    selection, its missing-alias refusal and the shape floor — ported as
    ``download_missing_file``, ``missing_model_file_refusal``,
    ``checkpoint_size_refusal``, ``shared_embedding_key``,
    ``missing_shared_embedding_refusal``,
    ``shared_embedding_shape_refusal`` and ``ready_marker_text``;
  * ``remove``'s ownership/marker guards and its result statement, ported as
    ``remove_refusal`` and ``remove_success``.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported decision is an exact
  transcription of the frozen anchor: identical tables, identical guard order,
  identical refusal message strings, identical truncation bounds and identical
  result shapes. The offline suite proves it by running the frozen blobs and
  this module on the SAME synthetic input and comparing outputs exactly, and
  by executing the frozen guard expressions, the frozen self-test
  classification block and the frozen self-test result expression from the
  blob's own source text.
* **Synthetic input only.** No model, no download, no pip, no venv, no
  subprocess, no network, no HOME, no settings, no ``~`` expansion and no owner
  data is read, written, started or required: the language is a plain string,
  the tokenizer capability is a plain caller-supplied mapping-or-callable
  stand-in, the uid is a plain int, every path fact is a caller-supplied
  boolean or a test-owned temporary label, the self-test result is a plain
  caller-supplied mapping and the traceback bytes are plain synthetic bytes.
* **The IO halves stay in the live market.** The frozen ``install``'s runtime
  provisioning, ``pip`` call and ``tv_center.translation_market --download``
  child process, ``_download``'s ``snapshot_download``/``safe_open`` file
  access, ``status``'s and ``remove``'s ``is_file``/``is_symlink``/``rmtree``
  file-system calls and ``selftest``'s child process are file-system,
  subprocess and network state this offline surface deliberately does NOT
  decide and never performs; they are quoted and parity-tested through the
  frozen code instead of being silently re-implemented.
* **Nothing is invented.** The model id, pinned revision, license, model name,
  approximate disk and recommended RAM statements, the runtime description,
  the ready-marker text and every refusal and success string are the frozen
  constants; no extra language, no second size floor, no fallback to Argos
  and no "repair" of meta tensors is added here (that inference-side path is
  quoted only and stays outside this market surface).
* **Standard library only**, no imports outside it, and no import of the
  protected snapshot at runtime: the frozen blobs are a TEST reference, never
  a runtime dependency.

This is an offline contract surface. It is NOT the live model market, NOT an
installed translator and NOT a translation-quality claim: real install/remove
cycles, the actual weights, GPU/CPU inference latency and the accuracy of the
resulting translations remain separate owner-authorized acceptance gates.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Frozen capability statements (translation_market.py, 7821769…, module level)
# ---------------------------------------------------------------------------

MODEL_ID = "facebook/nllb-200-distilled-600M"
MODEL_REVISION = "a3e77be725cf30383f1faeb8d2f0b0ea98ac554e"
LICENSE = "CC-BY-NC-4.0 (non-commercial use)"

# The frozen status() key order and every statement it reports.
MODEL_NAME = "NLLB-200 distilled 600M"
APPROX_DISK_GB = 2.5
MINIMUM_RAM_GB_RECOMMENDED = 6
RUNTIME_DESCRIPTION = "local Transformers PyTorch (CPU or detected CUDA)"

# The frozen install()/remove() storage layout, named by the anchor.
MODEL_DIRECTORY = "nllb-600m"
READY_MARKER_NAME = ".tihulu-nllb-ready"
# The two model files status() ANDs with the ready marker.
STATUS_FILES = ("model.safetensors", "config.json")
# The frozen install() interpreter packages, in the frozen order.
DOWNLOAD_PACKAGES = ("transformers>=4.44,<5", "torch>=2.7", "sentencepiece",
                     "huggingface_hub>=0.28,<1", "safetensors")

# ---------------------------------------------------------------------------
# Frozen _download() verification constants
# ---------------------------------------------------------------------------

# The frozen required-file probe order.
DOWNLOAD_FILE_ORDER = ("model.safetensors", "config.json",
                       "tokenizer_config.json")
CHECKPOINT_MIN_BYTES = 200_000_000
# The frozen canonical shared-embedding aliases, in the frozen order.
SHARED_EMBEDDING_ALIASES = ("model.shared.weight",
                            "model.encoder.embed_tokens.weight",
                            "model.decoder.embed_tokens.weight",
                            "lm_head.weight", "shared.weight")
SHARED_EMBEDDING_MIN_ROWS = 100_000
SHARED_EMBEDDING_MIN_COLUMNS = 500

# The frozen selftest() exception prefixes, in the frozen order.
SELFTEST_EXCEPTION_PREFIXES = ("RuntimeError:", "OSError:", "ValueError:",
                               "ImportError:", "ModuleNotFoundError:",
                               "NotImplementedError:", "TypeError:",
                               "KeyError:", "AssertionError:", "CUDA")

# The frozen selftest()/install() truncation bounds.
DEPENDENCY_TAIL_BYTES = 500
DOWNLOAD_TAIL_BYTES = 600
# Two different frozen bounds, deliberately NOT merged: the failed self-test
# reason is bounded at 600 bytes, while the install() refusal that quotes a
# self-test reason is bounded at 360.
SELFTEST_FAILURE_REASON_BYTES = 600
SELFTEST_REASON_BYTES = 360
SELFTEST_TRACEBACK_BYTES = 3000
SELFTEST_EXCEPTION_BYTES = 300

# Familiar ISO codes are a convenience. Advanced users can enter any installed
# NLLB tokenizer language token, such as srp_Cyrl or zho_Hant. Frozen table,
# verbatim.
LANG = {
    "de": "deu_Latn", "en": "eng_Latn", "tr": "tur_Latn",
    "fr": "fra_Latn", "es": "spa_Latn", "it": "ita_Latn",
    "nl": "nld_Latn", "pl": "pol_Latn", "pt": "por_Latn",
    "ru": "rus_Cyrl", "uk": "ukr_Cyrl", "ar": "arb_Arab",
    "ja": "jpn_Jpan", "ko": "kor_Hang", "zh": "zho_Hans",
    "hi": "hin_Deva", "sv": "swe_Latn", "da": "dan_Latn",
    "fi": "fin_Latn", "el": "ell_Grek", "cs": "ces_Latn",
    "ro": "ron_Latn", "hu": "hun_Latn", "sk": "slk_Latn",
    "bg": "bul_Cyrl", "hr": "hrv_Latn", "sr": "srp_Cyrl",
    "ca": "cat_Latn", "he": "heb_Hebr", "id": "ind_Latn",
    "vi": "vie_Latn", "th": "tha_Thai",
}

# The frozen ISO 639-1 vocabulary (language_codes.py, 7821769…). Invalid
# placeholders such as 'zz' are rejected rather than being mistaken for a
# language whose model is unavailable.
ISO_639_1 = frozenset("""
aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs
ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff
fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id
ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku
kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my
na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu
rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv
sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo
wa wo xh yi yo za zh zu
""".split())

# Common TV-language ISO-639-2 aliases map to the ISO-639-1 code used by
# Argos. Other valid 3-letter language codes are kept unchanged.
LANGUAGE_ALIASES = {
    "deu": "de", "ger": "de", "eng": "en", "tur": "tr",
    "fra": "fr", "fre": "fr", "spa": "es", "ita": "it",
    "nld": "nl", "dut": "nl", "pol": "pl", "por": "pt",
    "rus": "ru", "ukr": "uk", "ara": "ar", "zho": "zh",
    "chi": "zh", "jpn": "ja", "kor": "ko", "hin": "hi",
    "swe": "sv", "nor": "no", "dan": "da", "fin": "fi",
    "ell": "el", "gre": "el", "ces": "cs", "cze": "cs",
    "ron": "ro", "rum": "ro", "hun": "hu", "slk": "sk",
    "slo": "sk", "bul": "bg", "hrv": "hr", "srp": "sr",
    "cat": "ca", "heb": "he", "ind": "id", "vie": "vi",
    "tha": "th",
}

# The frozen language_code() shapes: a complete NLLB language/script tag, and
# a bare ISO 2/3-letter code.
_NLLB_TOKEN = re.compile(r"[a-z]{3}_[A-Z][a-z]{3}")
_ISO_CODE = re.compile(r"[a-z]{2,3}")

# The frozen selftest() result strings.
SELFTEST_NOT_INSTALLED_REASON = "Install NLLB model first"
SELFTEST_NO_RUNTIME_REASON = "Managed translator Python missing"
SELFTEST_INVALID_RESULT_REASON = "NLLB self-test returned invalid result"

# The frozen install()/remove() refusal and success strings.
ROOT_INSTALL_REFUSAL = "Do not install translation models as root"
UNSAFE_STORAGE_REFUSAL = "Refusing unsafe translator storage path"
UNSAFE_NESTED_REFUSAL = "Unsafe nested translator model path"
UNSAFE_SYMLINK_REFUSAL = "Refusing symlink model directory"
MISSING_FILES_REFUSAL = "NLLB safetensors or tokenizer files missing"
UNVERIFIED_REMOVAL_REFUSAL = "Refusing to remove unverified translator model"
UNSAFE_REMOVAL_REFUSAL = "Translator model storage path unsafe; removal refused"
REMOVE_SUCCESS = "Managed NLLB translator removed; Argos packages preserved"
MISSING_DOWNLOAD_FILE_REFUSAL = "Expected NLLB model file missing: "
SHORT_CHECKPOINT_REFUSAL = ("NLLB checkpoint unexpectedly short; "
                            "refusing ready marker")
MISSING_SHARED_REFUSAL = "NLLB genuine shared embedding checkpoint missing"
INVALID_SHARED_SHAPE_REFUSAL = "NLLB checkpoint shared embedding shape invalid"


# ---------------------------------------------------------------------------
# Frozen language entry validation (language_codes.py, 7821769…)
# ---------------------------------------------------------------------------

def language_code(code, *, nllb=False):
    """The frozen ``language_code``: validate one user-entered language.

    Exact offline port of the frozen companion validator
    (language_codes.py, ``7821769…``): a non-string is refused with the frozen
    "Choose an ISO language code" message; with ``nllb=True`` a complete
    language/script tag (``srp_Cyrl``) is accepted as entered; otherwise the
    trimmed value is lower-cased, ``-`` becomes ``_``, only a 2/3-letter ISO
    shape is accepted, the frozen alias table is applied and a 2-letter result
    outside the frozen ISO 639-1 vocabulary is refused with the frozen
    "Unknown ISO language code" message. Placeholders such as ``zz`` are
    rejected rather than treated as a language whose model is unavailable.
    """
    if not isinstance(code, str):
        raise ValueError("Choose an ISO language code such as es, pl, ar or ja")
    value = code.strip()
    if nllb and _NLLB_TOKEN.fullmatch(value):
        return value
    value = value.lower().replace("-", "_")
    if not _ISO_CODE.fullmatch(value):
        raise ValueError("Language must be a 2/3-letter ISO code; NLLB also accepts eng_Latn")
    normalized = LANGUAGE_ALIASES.get(value, value)
    if len(normalized) == 2 and normalized not in ISO_639_1:
        raise ValueError(f"Unknown ISO language code: {value}")
    return normalized


def translation_language(code):
    """The frozen ``translation_language`` predicate, verbatim."""
    try:
        return bool(language_code(code, nllb=True))
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# Frozen NLLB language capability (translation_market.py, 7821769…)
# ---------------------------------------------------------------------------

def nllb_code(language):
    """The frozen ``nllb_code`` decision, verbatim.

    The familiar-code table is a convenience: a known ISO code maps to its
    NLLB token, a complete NLLB token passes through unchanged, and anything
    else (an ISO code with no NLLB entry) is refused with the frozen empty
    string -- never guessed and never invented.
    """
    requested = language_code(language, nllb=True)
    return LANG.get(requested, requested if "_" in requested else "")


def nllb_token_id(capability, language):
    """The frozen ``nllb_token_id`` decision against a caller capability.

    ``capability`` is a caller-supplied stand-in for the installed tokenizer:
    either a mapping in ``lang_code_to_id`` or an object exposing
    ``convert_tokens_to_ids`` (and optionally ``unk_token_id``). No tokenizer
    is ever loaded and no model is ever touched here; the function decides the
    same code/token pair the frozen one does, with the identical refusals.
    """
    code = nllb_code(language)
    if not code:
        raise ValueError(f"No NLLB mapping for {language}; enter a complete NLLB code")
    available = getattr(capability, "lang_code_to_id", None)
    if isinstance(available, dict):
        if code not in available:
            raise ValueError(f"Chosen NLLB language is unsupported by installed tokenizer: {code}")
        return code, available[code]
    token = capability.convert_tokens_to_ids(code)
    if (token is None or token == getattr(capability, "unk_token_id", None)
            or type(token) is not int or token < 0):
        raise ValueError(f"Chosen NLLB language is unsupported by installed tokenizer: {code}")
    return code, token


# ---------------------------------------------------------------------------
# Frozen status() statements
# ---------------------------------------------------------------------------

def installed_state(marker_present, weights_present, config_present):
    """The frozen ``status()`` installed decision.

    Exactly the frozen AND of the three caller-supplied file-state booleans:
    the managed ready marker AND ``model.safetensors`` AND ``config.json``.
    Weights alone never report INSTALLED, and a marker without weights never
    does either. Where those booleans come from is a file-system question the
    live market answers; this surface only composes the decision.
    """
    return (bool(marker_present) and bool(weights_present)
            and bool(config_present))


def model_status(installed, path):
    """The frozen ``status()`` report, with a caller-supplied path label.

    Every key, value, unit and ordering is the frozen one; only the
    installed boolean and the path string are caller-supplied, because the
    frozen ones come from ``is_file()`` calls on the owner's disk.
    """
    return {"installed": installed,
            "path": path,
            "name": MODEL_NAME,
            "license": LICENSE,
            "approx_disk_gb": APPROX_DISK_GB,
            "minimum_ram_gb_recommended": MINIMUM_RAM_GB_RECOMMENDED,
            "runtime": RUNTIME_DESCRIPTION}


# ---------------------------------------------------------------------------
# Frozen bounded tails
# ---------------------------------------------------------------------------

def bounded_prefix(text, limit):
    """The frozen ``[:N]`` head truncation, used for refusal bodies."""
    return text[:limit]


def bounded_suffix(text, limit):
    """The frozen ``[-N:]`` tail truncation, used for captured stderr."""
    return text[-limit:]


# ---------------------------------------------------------------------------
# Frozen install() guard chain
# ---------------------------------------------------------------------------

def install_root_refusal(euid):
    """The frozen first install guard: never install as the root user.

    The caller supplies the uid it runs under; this surface never reads the
    real one and never elevates anything.
    """
    if euid == 0:
        return ROOT_INSTALL_REFUSAL
    return None


def install_storage_refusal(root_is_symlink, root_is_filesystem_root):
    """The frozen storage-path guard, verbatim.

    A symlinked storage root, or a root that resolves to the filesystem root,
    is refused. Nothing is created, moved or expanded here.
    """
    if root_is_symlink or root_is_filesystem_root:
        return UNSAFE_STORAGE_REFUSAL
    return None


def install_nested_refusal(model_parent_is_root):
    """The frozen nested-path guard, verbatim.

    The model directory must sit directly inside the resolved storage root;
    anything nested elsewhere is refused instead of being relocated.
    """
    if not model_parent_is_root:
        return UNSAFE_NESTED_REFUSAL
    return None


def install_symlink_refusal(model_is_symlink):
    """The frozen model-directory symlink guard, verbatim."""
    if model_is_symlink:
        return UNSAFE_SYMLINK_REFUSAL
    return None


def install_refusal(*, euid, root_is_symlink, root_is_filesystem_root,
                    model_parent_is_root, model_is_symlink):
    """The frozen ``install()`` guard chain, in its frozen source order.

    Returns the first refusal the frozen market would raise, or ``None`` when
    it would proceed past every guard: the root-uid guard first, then the
    storage-path guard, then the nested-path guard, then the model-directory
    symlink guard. The order is part of the contract -- a symlinked model
    directory whose resolved parent is not the storage root is reported as the
    nested-path refusal, never as the symlink one, exactly like the frozen
    anchor. Every fact is caller-supplied; no uid is read, no path is stat'ed
    and nothing is created, so this surface can only DIVIDE the decision, it
    can never perform it.
    """
    for refusal in (install_root_refusal(euid),
                    install_storage_refusal(root_is_symlink,
                                            root_is_filesystem_root),
                    install_nested_refusal(model_parent_is_root),
                    install_symlink_refusal(model_is_symlink)):
        if refusal is not None:
            return refusal
    return None


def dependency_refusal(detail):
    """The frozen interpreter-provisioning refusal.

    The frozen call installs the pinned packages in an isolated interpreter
    and reports the LAST frozen ``DEPENDENCY_TAIL_BYTES`` bytes of its stderr;
    that call is an install action this surface never performs, so the caller
    supplies the captured detail text and only the frozen truncation and
    message shape are applied here.
    """
    return ("NLLB dependencies failed: "
            + bounded_suffix(detail, DEPENDENCY_TAIL_BYTES))


def download_refusal(detail):
    """The frozen model-download refusal, same shape and bound as above.

    The download itself is a network action this surface never performs.
    """
    return ("NLLB model download failed: "
            + bounded_suffix(detail, DOWNLOAD_TAIL_BYTES))


def install_files_refusal(installed_after_download):
    """The frozen post-download file guard, verbatim.

    The frozen re-check of ``status()["installed"]`` after the child process
    reported success: the weights and tokenizer files must really be there.
    """
    if not installed_after_download:
        return MISSING_FILES_REFUSAL
    return None


def install_selftest_refusal(check):
    """The frozen post-download inference guard, verbatim.

    ``check`` is the caller-supplied self-test result mapping. Weights alone
    previously displayed INSTALLED while the shared embedding was still a meta
    tensor, so the frozen market proves real offline inference before claiming
    success and reports the frozen reason, truncated at the frozen bound. The
    original files are kept and Argos stays available.
    """
    if check.get("ready"):
        return None
    reason = str(check.get("reason") or "unknown failure")
    return ("NLLB weights downloaded, but real offline inference failed: "
            + bounded_prefix(reason, SELFTEST_REASON_BYTES)
            + ". Original files kept; Argos stays available.")


def install_success(check):
    """The frozen install success statement, verbatim.

    The device string is reported by the caller-supplied self-test result;
    this surface never selects a device and never loads a model.
    """
    return ("NLLB real offline inference VERIFIED ("
            + str(check.get("device"))+"). Select NLLB and Save settings.")


# ---------------------------------------------------------------------------
# Frozen selftest() result classification
# ---------------------------------------------------------------------------

def selftest_preflight_refusal(installed, runtime_installed):
    """The frozen self-test pre-flight refusals, in their frozen order.

    The weights must be installed first and the managed translator interpreter
    must exist; both facts are caller-supplied, and the frozen reasons are
    reported unchanged so the caller can state the same thing the live
    self-test states before ever spawning a child process.
    """
    if not installed:
        return SELFTEST_NOT_INSTALLED_REASON
    if not runtime_installed:
        return SELFTEST_NO_RUNTIME_REASON
    return None


def selftest_failure_reason(returncode, stderr):
    """The frozen failed-run reason selection, verbatim.

    The frozen selection reports the terminated-by-signal case when the child
    produced no output at all, otherwise the LAST line bearing one of the
    frozen exception prefixes (a raw traceback tail can otherwise start
    halfway through a caret line and hide the real exception), otherwise the
    last non-empty line, otherwise the exit-code statement.
    """
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    if returncode < 0 and not lines:
        return ("NLLB subprocess terminated by signal "
                + str(-returncode)
                + " (possible memory pressure; check available RAM)")
    if lines:
        return next((line for line in reversed(lines)
                     if line.startswith(SELFTEST_EXCEPTION_PREFIXES)),
                    lines[-1])
    return ("NLLB offline self-test exited with code " + str(returncode))


def selftest_failure(returncode, stderr):
    """The frozen failed-run result shape, verbatim."""
    return {"ready": False,
            "reason": bounded_prefix(selftest_failure_reason(returncode,
                                                             stderr),
                                     SELFTEST_FAILURE_REASON_BYTES),
            "exit_code": returncode,
            "traceback_tail": bounded_suffix(stderr,
                                             SELFTEST_TRACEBACK_BYTES)}


def selftest_outcome(payload):
    """The frozen successful-run result-shape decision, verbatim.

    Only a real mapping that reports ``ready`` is accepted; anything else the
    child process printed is reported as the frozen invalid-result refusal, so
    a truncated or mocked answer can never pass as a verified translation.
    """
    if isinstance(payload, dict) and payload.get("ready"):
        return payload
    return {"ready": False, "reason": SELFTEST_INVALID_RESULT_REASON}


def selftest_exception_reason(error):
    """The frozen exception path of the self-test runner, verbatim."""
    return bounded_prefix(str(error), SELFTEST_EXCEPTION_BYTES)


# ---------------------------------------------------------------------------
# Frozen _download() verification order
# ---------------------------------------------------------------------------

def download_missing_file(present_names):
    """The frozen required-file probe, in the frozen order.

    ``present_names`` is the caller-supplied set of file names the model
    directory really holds. The probe order is the frozen one, so the first
    missing file is reported first; the download itself never runs here.
    """
    for name in DOWNLOAD_FILE_ORDER:
        if name not in present_names:
            return name
    return None


def checkpoint_size_refusal(size):
    """The frozen checkpoint size floor, verbatim."""
    if size < CHECKPOINT_MIN_BYTES:
        return SHORT_CHECKPOINT_REFUSAL
    return None


def missing_model_file_refusal(name):
    """The frozen required-file refusal message, verbatim."""
    return MISSING_DOWNLOAD_FILE_REFUSAL + name


def missing_shared_embedding_refusal():
    """The frozen missing-shared-embedding refusal message, verbatim."""
    return MISSING_SHARED_REFUSAL


def shared_embedding_key(keys):
    """The frozen canonical shared-embedding alias selection, verbatim.

    Only the frozen aliases are considered, in the frozen order; a checkpoint
    without any of them has no genuine shared embedding to tie, and nothing is
    invented for it.
    """
    for alias in SHARED_EMBEDDING_ALIASES:
        if alias in keys:
            return alias
    return None


def shared_embedding_shape_refusal(shape):
    """The frozen shared-embedding shape floor, verbatim.

    Two dimensions, at least the frozen row floor and the frozen column floor.
    """
    if len(shape) != 2 or shape[0] < SHARED_EMBEDDING_MIN_ROWS or (
            shape[1] < SHARED_EMBEDDING_MIN_COLUMNS):
        return INVALID_SHARED_SHAPE_REFUSAL
    return None


def ready_marker_text():
    """The frozen ready-marker payload, verbatim.

    The marker is only written after every verification above passed; this
    surface returns the text without writing anything.
    """
    return f"TIHULU managed optional NLLB; revision={MODEL_REVISION}\n"


# ---------------------------------------------------------------------------
# Frozen remove() ownership/marker guards
# ---------------------------------------------------------------------------

def remove_refusal(model_is_symlink, marker_present, model_parent_is_root,
                   root_is_filesystem_root):
    """The frozen removal guard chain, verbatim.

    An unverified model -- no managed marker, or a symlinked model directory
    -- is never removed, and neither is a model that no longer sits directly
    inside a safe storage root. The caller supplies every path fact; this
    surface composes the two frozen guards in their frozen order and the
    removal itself (a real directory deletion) stays in the live market.
    """
    if model_is_symlink or not marker_present:
        return UNVERIFIED_REMOVAL_REFUSAL
    if not model_parent_is_root or root_is_filesystem_root:
        return UNSAFE_REMOVAL_REFUSAL
    return None


def remove_success():
    """The frozen removal result statement, verbatim.

    Argos packages are preserved: removing the optional higher-capacity
    translator never removes the default translation engine.
    """
    return REMOVE_SUCCESS