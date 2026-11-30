# Translation Worker — Portable Next

Standalone offline text translation worker using Argos Translate.

## Protocol

JSONL over stdin/stdout (one JSON object per line, ≤65536 UTF-8 bytes per line).

### Request

```json
{
  "request_id": "decimal u32 string",
  "identity": {"media": "u64 str", "epoch": "u64 str", "revision": "u64 str", "generation": "u64 str"},
  "cues": [{"cue_id": "u64 str", "start_ms": "i64 str", "end_ms": "i64 str", "text": "string ≤400B UTF-8"}],
  "source": "en",
  "target": "de"
}
```

### Response (success)

```json
{
  "ok": true,
  "request_id": "...",
  "identity": {...},
  "translations": [{"cue_id": "...", "text": "translated ≤400B UTF-8"}],
  "error": null
}
```

### Response (error)

```json
{"ok": false, "request_id": "...", "identity": {...}, "error": "short_code"}
```

## Adopted schema decisions

- **`cue_id` lives inside each cue** (host-assigned, stable per identity).
  There is **no parallel `cue_ids` array**; duplicate `cue_id`s are rejected.
  The response echoes `cue_id` for correlation.
- **Identity uses the canonical ASR contract**: four u64 decimal strings,
  1..20 digits, ≤2⁶⁴-1, **zero allowed** (real Rust epoch/revision/generation
  start at 0) — identical semantics to `session/supervisor.py`.
- **`source`/`target` must match the configured backend pair** exactly; a
  distinct-but-wrong pair (including a swapped direction) is `bad_language`.
- **Strict JSON**: duplicate keys rejected at every nesting level, and
  NaN/Infinity constants never parse.
- **No silent truncation**: a translation that is not a string, has invalid
  Unicode or exceeds 400 UTF-8 bytes fails the whole request as
  `translate_failed` — a fake partial success is never returned.
- **Line caps count UTF-8 bytes** on the wire (multibyte-safe), and the
  response is re-checked before it is written.

## Launch modes

The script works **both** ways, because the supervisor spawns it directly:

- `python <abs>/portable/translation/worker.py --package-dir ...` — the
  bootstrap detects `__package__` is None/empty (a script launch), inserts the
  absolute `portable/` parent into `sys.path` and imports
  `translation.backend`.
- `from translation.worker import main` — unchanged relative import.

The branch is an explicit launch-mode check, **not** a `try/except
ImportError` fallback, so a genuinely missing dependency is never hidden.
Actual subprocess launches (help, dependency-free rejections, and a real
JSONL round-trip against a temporary fake package on `PYTHONPATH`) are
covered in `test_worker.py:ScriptLaunchTests`.

## Safety properties (backend isolation)

- Environment isolation happens **before** any `argostranslate` import and
  forces every unsafe inherited knob: `ARGOS_MODEL_PROVIDER=OPENNMT`,
  `ARGOS_CHUNK_TYPE=NONE`, `ARGOS_DEVICE_TYPE=cpu`, `ARGOS_COMPUTE_TYPE=int8`,
  single threads, `ARGOS_DEBUG=0`; inherited dev/network/API-key variables are
  removed. The owned temp root prefers `/tmp/opencode` when it exists.
- An **already-imported `argostranslate` (or any `argostranslate.*`
  submodule)** — which would bypass isolation — fails closed as
  `backend_unavailable`. There is no marker, flag, attribute or factory that
  can bypass this check; tests inject the dependency as a genuine temporary
  python package imported normally after isolation, and the fail-closed rule
  is proven against preloaded and forged-marker modules alike.
- The package is validated **before** the upstream `Package` constructor:
  metadata ≤64 KiB, required `from_code`/`to_code` matching the configured
  pair, a real `model/` directory, a contained `sentencepiece.model` or
  `bpe.model`, and containment inside the explicit package directory (an
  external symlink for model or tokenizer is rejected).
- Dependency stdout/stderr is silenced at the **file-descriptor level**
  around load and translate only; the JSONL protocol stream stays clean
  (a Python `print` and an `os.write` from the dependency both fail to leak).

## Selected Argos API (verified against v1.11, tag 63b84ec)

`PackageTranslation` is **never used**: upstream v1.11 does not implement
`ChunkType.NONE` (its constructor raises `NotImplementedError`) and has no
`NoSentenceBoundaryDetection` class, so the "chunk NONE" strategy that works on
upstream master would crash on the tested release. The worker therefore calls
the **public** packaged-translation function directly:

1. `argostranslate.package.Package(explicit_dir)`
2. `ctranslate2.Translator(model_path=str(pkg.package_path / "model"),
   device="cpu", compute_type="int8", inter_threads=1, intra_threads=1)` —
   built **once** per worker
3. a **local** no-sentence-boundary sentencizer
   (`split_sentences(text) -> [text]`; no SBD model, no chunk package)
4. `argostranslate.translate.apply_packaged_translation(pkg, text, translator,
   sentencizer, num_hypotheses=1)` (public signature verified at v1.11:
   `(pkg, input_text, translator, sentencizer, num_hypotheses=4)`)
5. the result must be **exactly one** hypothesis whose `value` is a string of
   at most 400 UTF-8 bytes — otherwise `translate_failed`, never a truncation

`target_prefix` and the package tokenizer are handled by the upstream
function. `ARGOS_CHUNK_TYPE=NONE` is still forced before the import so the
`argostranslate.sbd` import cannot take the SPACY download path. This is the
selected path on every tested version, **not a fallback**: no default
installed-language scan, no model download, no switch of model/deps/provider.
- Every failure path restores the environment and removes **only** the owned
  temp tree, idempotently.

## Bounds

| Limit | Value |
|-------|-------|
| Max line size | 65536 bytes UTF-8 |
| Max cues per request | 64 |
| Max cue text | 400 bytes UTF-8 |
| Position range | 0..21600000 ms (6h) |
| request_id | u32 decimal string (1..4294967295) |
| identity fields | u64 decimal strings (1..18446744073709551615) |
| cue_id | u64 decimal strings |
| source/target | ISO 639-1, 2-3 lowercase letters, distinct |

## Error Codes

- `bad_json` — Invalid JSON or UTF-8
- `bad_request` — Unknown keys, wrong structure
- `bad_identity` — Missing/invalid identity fields
- `bad_cues` — Invalid cues array, count, timing, text size, cue_ids mismatch
- `bad_language` — Invalid or same source/target
- `package_not_found` — Package directory invalid
- `model_error` — Model/tokenizer missing or language mismatch
- `translate_failed` — Translation runtime error
- `worker_timeout` — Not implemented (parent deadline)
- `worker_cancelled` — Not implemented
- `worker_protocol` — Protocol violation
- `worker_oversized` — Line >65536 bytes
- `worker_closed` — Unexpected EOF
- `backend_unavailable` — Argos import failed

## CLI

```bash
tihulu-translation-worker \
  --package-dir /explicit/argos/package/dir \
  --source en \
  --target de
```

## Environment Isolation

Worker isolates Argos Translate by setting before **any** import:

- `HOME`, `XDG_DATA_HOME`, `XDG_CONFIG_HOME`, `XDG_CACHE_HOME` → private temp dir
- `ARGOS_PACKAGES_DIR` → `--package-dir`
- `ARGOS_CHUNK_TYPE=NONE`, `ARGOS_DEVICE_TYPE=cpu`
- `ARGOS_INTER_THREADS=1`, `ARGOS_INTRA_THREADS=1`

No default dirs, no cache, no network, no auto-discovery.

## Backend Loading

1. `Package(path)` loads metadata.json, model/, tokenizer from explicit dir only
2. Validates `from_code`/`to_code` match CLI `--source`/`--target`
3. `PackageTranslation(Language(src), Language(tgt), pkg)` — **3-arg constructor**
4. Loaded once per worker process; reused for all requests

## Testing

```bash
python -m translation.test_worker
python -m translation.test_backend
```

Tests use fake `argostranslate` module — no Argos installation required.

## Integration

Host (`analysis.py`) fans out ASR cues + host-assigned `cue_ids` + identity to translation worker after ASR hold released. Translation worker echoes `identity` + `request_id` + `cue_id` array. Host validates fresh 4-field identity before publishing. Translation never touches Rust hold/ACK.

## Files

- `worker.py` — Main CLI + JSONL protocol
- `backend.py` — ArgosBackend with environment isolation
- `__init__.py` — Exports
- `test_worker.py` — Protocol tests (fake modules)
- `test_backend.py` — Backend validation tests


## Parent supervisor (`supervisor.py`)

A **separate, bounded parent** that owns exactly one owned
`portable/translation/worker.py` child. It is deliberately *not* the ASR
session supervisor: translation is text work over cues ASR already produced, so
it shares no audio schema, no ACK, no hold and no retiming.

Construction takes explicit, validated local inputs only — `python`,
`package_dir`, `source`, `target`. Nothing is scanned, discovered or
defaulted, no `HOME` is read, no network is touched, and **config validation
never imports Argos** (the isolated backend handles that inside the child).

Guarantees:

* one lazily spawned, long-lived child; one outstanding request, otherwise the
  call fails closed with `worker_busy`;
* the wire request is capped at 65536 bytes **before** any write, so a blocked
  or closed pipe can never wedge the caller; the write loop is deadline-bounded
  and flushes under the same bound;
* identity is the canonical four-field u64 decimal contract (zero allowed) and
  the caller's `current_identity_provider` is consulted **before** the request
  and **after** the response, so a superseded session never publishes text;
* every response is validated strictly: exact key set, echoed `request_id`,
  exact identity, exactly one translation per cue in request order with
  matching `cue_id`s, valid UTF-8, text within 400 bytes — atomically;
* `request_id` is a unique decimal u32 string from a counter that fails closed
  at exhaustion;
* startup and inference deadlines are explicit bounded constants; the **first**
  request carries both the spawn and the backend load under their combined
  ceiling, so this supervisor does not report a separate "ready" that the
  worker protocol cannot provide;
* a **startup refusal** from the shipped worker — its four-key error with
  `request_id` and `identity` both `null` and an allowlisted code
  (`bad_package_dir`, `model_error`, `package_not_found`,
  `backend_unavailable`, `bad_language`) — is recognised only before any
  request of that worker has been answered, is propagated as its own code
  (never mislabelled as a stale session), reaps the owned child and publishes
  nothing; after a first valid answer the same null-identifier form fails
  closed as a protocol violation;
* failures (deadline, cancel, stale identity, oversized or malformed response)
  kill and reap **only** the owned child: every pipe closed, the bounded reader
  and stderr-drain threads joined, stderr retained as a bounded 4 KiB ring that
  is never returned;
* errors are short codes only; no path, package name, model name or worker
  output ever reaches the caller.

Translation never ACKs, holds, pauses or retimes anything: timestamps come from
the source cues and are preserved verbatim.

## Supervisor tests

```bash
python -m unittest discover -s portable/translation -p "test_supervisor.py" -v
```

45 tests through the **real stdio protocol** and the real `Supervisor` (no
`patch.object` on it): two requests over one reused worker, a zero identity,
one-outstanding-request, a generation-only drift during a gated in-flight
request (old text rejected, owned worker reaped), duplicate JSON keys, unknown
fields, wrong `request_id`/identity/`cue_id`s/count/reorder, invalid UTF-8 on
the wire, over-bound text, oversized lines, stdout noise, a graceful worker
error, deadline and cancellation with stderr pressure and a blocked stdin
writer, pipe/thread closure and bounded temp usage. A TEST-ONLY
`worker_fixture.py` supplies the deterministic child; the production path has
no stub flag.

**Shipped worker, unpatched.** `ShippedWorkerStartupTests` spawns the GENUINE
`worker.py` command line (no `build_worker_command` patch, no fixture, no model,
no Argos) against an existing empty temporary package directory and asserts the
real startup refusal surfaces through the supervisor. Those tests are genuine
worker-file execution, not the fixture harness.

The identity provider in these tests is a mutable fake clock — a legitimate
parent-side unit harness, **not** a real Rust controller and not real
acceptance.

**What the bounded proofs actually show.** A dedicated writer thread performs
the stdin write and the shared absolute deadline covers write, response and the
first request's spawn, so a never-reading child and an external cancel both
return promptly and reap the child (measured, not raised).

**Saturated pipe, honestly measured.** The largest legal request is 64 cues x
400 B (~30 KiB), while a pipe is often 8192 B (Windows 4 KiB, macOS 16 KiB) but
64 KiB by default on this Linux — so whether a legal request alone saturates the
pipe is *platform-dependent*, not assumed. The test reduces the OWNED pipe to
4096 B with `fcntl.F_SETPIPE_SZ` (test-only) when the platform permits it, and
then the request genuinely exceeds the capacity and the writer blocks. Where
that ioctl is refused, it measures the real capacity and pre-fills the owned
pipe, documenting that the saturation's sole cause is the test's pre-fill
rather than the request; either way FIONREAD proves the pipe is full, the
writer is blocked, and an external cancel then returns bounded with the child
reaped, the pipes closed and no owned thread surviving. No claim is made that a
legal request saturates every platform's default pipe.

**Runtime Argos gate: HOLD.** No model was selected, so no real inference runs
in this suite; the parent is exercised end-to-end against fixtures only.
