# Translation Worker Contract — DRAFT (INTEGRATION UNDER ACCEPTANCE)

**Status**: Standalone worker, parent supervisor and host/UI integration are implemented. Real local Argos, Rust/native-ASR browser seek/EOF cases and targeted integration repairs are recorded in `CHECKPOINTS.md` and the corresponding `evidence/translation-integration-*.json` files. Final leak-sensitive local gate passed 17 stages in 56.19 seconds; Linux/Windows/Apple Silicon integration CI passed at `e21e810` (CP36). Native packaging and broader runtime/device acceptance remain **HOLD**. Earlier failed probes remain preserved.

---

## 1. Verified Argos Upstream API (Public Source)

`argostranslate.translate.PackageTranslation(from_lang: Language, to_lang: Language, pkg: Package)` — **3-arg constructor**, not `PackageTranslation(pkg)`.

`argostranslate.package.get_installed_packages(path: Path)` loads **only** the explicit directory — no default dirs, no cache, no network scan.

`Package(path: Path)` reads `metadata.json`, `model/`, `sentencepiece.model`/`bpe.model`, optional `minisbd/` from that directory only.

`settings.device` / `compute_type` / `inter_threads` / `intra_threads` are module-level knobs; worker must set explicitly before instantiation.

**No `get_installed_languages()`**, **no auto model discovery**, **no fallback chains**.

---

## 2. Worker Protocol (Standalone Process, Mirrors ASR Worker)

### Request (one JSON line, **≤65536 BYTES** — byte cap on the wire)

```json
{
  "request_id": "decimal u32 string",
  "identity": {"media":"u64 str","epoch":"u64 str","revision":"u64 str","generation":"u64 str"},
  "cues": [
    {"cue_id":"u64 str","start_ms":"i64 str","end_ms":"i64 str","text":"string ≤400 bytes UTF-8"}
  ],
  "source": "en",
  "target": "de"
}
```

**Bounds (strict, exact key sets, unknown fields rejected):**
- `cues` count 1..64; `cue_id` values unique (duplicates rejected)
- Each `text` ≤ 400 bytes UTF-8, a real `str` (a lone surrogate is rejected)
- `source`/`target`: ISO 639 code, 2-3 lowercase letters, **must equal the
  worker's configured pair** (`--source`/`--target`), never merely distinct
- `identity` 4 fields, canonical u64 decimal strings (length 1..20, value
  ≤2⁶⁴-1, **zero allowed** — real Rust epoch/revision/generation start at 0);
  identical semantics to `session/supervisor.py`
- `request_id`: decimal u32 string (length 1..10, value ≤2³²-1)
- **No parallel `cue_ids` array** — the host-assigned `cue_id` rides inside
  each cue (see §4)
- Strict JSON: duplicate keys rejected at EVERY nesting level; NaN/Infinity
  constants never parse

### Response (one JSON line, **≤65536 bytes**, re-checked before write)

Success:
```json
{
  "ok": true,
  "request_id": "...",
  "identity": {...},
  "translations": [{"cue_id":"u64 str","text":"translated ≤400 bytes UTF-8"}],
  "error": null
}
```

Error:
```json
{"ok":false,"request_id":"...","identity":{...},"error":"short_code"}
```

**Error codes (exhaustive):** `bad_json`, `bad_request`, `bad_identity`, `bad_cues`, `bad_language`, `package_not_found`, `model_error`, `translate_failed`, `worker_timeout`, `worker_cancelled`, `worker_protocol`, `worker_oversized`, `worker_closed`, `backend_unavailable`, `bad_package_dir`.

**Atomic failure rule:** a malformed translation result (wrong count, non-string, invalid Unicode, over the byte bound) fails the WHOLE request as `translate_failed`. No silent truncation, no partial publication, no IndexError/TypeError escaping the failure domain.

**Process isolation rules (implemented in `backend.py`):**
- Environment isolation happens before any `argostranslate` import and forces
  `ARGOS_MODEL_PROVIDER=OPENNMT`, `ARGOS_CHUNK_TYPE=NONE`, `ARGOS_DEVICE_TYPE=cpu`,
  `ARGOS_COMPUTE_TYPE=int8`, single threads, `ARGOS_DEBUG=0`; inherited
  `ARGOS_DEV_MODE`/`ARGOS_PACKAGE_INDEX`/API keys/`SNAP` are removed. No fallback.
- ANY already-imported `argostranslate` or `argostranslate.*` module fails closed
  (`backend_unavailable`) — a preloaded module bypasses the isolated
  environment. No marker, flag, attribute or factory can bypass this check;
  tests use a genuine temporary fake python package imported normally after
  isolation. Isolation setup itself runs inside a protected block: a partial
  environment or temp tree never survives a failure. A shutdown backend is
  terminal (reload refused). `quiet_fds` fails closed if a descriptor cannot
  be silenced (the dependency does not run) and always restores saved fds.
- Package validated before the upstream `Package` constructor: metadata ≤64 KiB,
  required `from_code`/`to_code` matching the configured pair, real `model/`
  directory, contained tokenizer file, containment inside the explicit package
  directory (external symlinks rejected).
- Dependency stdout/stderr silenced at the file-descriptor level around load and
  translate only; protocol stdout stays clean.
- **Selected Argos API (verified against v1.11, tag 63b84ec — NOT master):**
  `PackageTranslation` is never called (v1.11 does not implement
  `ChunkType.NONE` and has no `NoSentenceBoundaryDetection` class, so that
  path raises `NotImplementedError`). The worker calls the public
  `apply_packaged_translation(pkg, text, translator, sentencizer,
  num_hypotheses=1)` with an explicit CPU `ctranslate2.Translator`
  (`model_path`, `device="cpu"`, `compute_type="int8"`, single threads) built
  once per worker and a LOCAL no-SBD sentencizer
  (`split_sentences -> [text]`). Exactly one hypothesis, a string value
  <= 400 UTF-8 bytes, else `translate_failed`. No fallback: no default
  installed-language scan, no chunk-package detection, no model download, no
  switch of model/deps/provider. `ARGOS_CHUNK_TYPE=NONE` remains forced
  pre-import to avoid the SPACY import path.
- Every failure path restores the environment and removes ONLY the owned temp
  tree, idempotently; the temp root prefers `/tmp/opencode` when it exists.
- Parent deadline/cancel propagation is NOT implemented (no claim of a fully
  bounded runtime); the host owns the hard kill as for ASR.

---

## 3. Process Bounds (Owned Worker, Same as ASR)

- One worker process per translation session (explicit `--package-dir`, `--source`, `--target`)
- `startup_deadline_s` (model load, default 120s), `inference_deadline_s` (per request, default 60s)
- Hard kill on timeout/cancel; stderr drained ≤4096 bytes; no network; no default dirs
- stdin/stdout JSON lines; 65536 byte line cap enforced before parse

---

## 4. Host Integration (Identity & Correlation)

**ASR cues have no `cue_id`**. Host assigns **stable per-identity deterministic ID**:
- `cue_id = hash(identity + start_ms + end_ms + ordinal)` or monotonic bounded counter scoped to identity
- The translation request carries the host-assigned `cue_id` **inside each cue object**
  (no parallel array; duplicates are rejected by the worker)
- The translation response echoes `cue_id` per translation for correlation

**Translation worker CANNOT validate against current Rust state** — it only echoes `identity` and correlates via `request_id` + `cue_id`. **Host supervisor owns fresh full 4-field identity check before publishing** (same gate as ASR in `analysis.py:_publish_and_settle` lines 740-748).

**No ACK, no hold arm/release** — translation never touches Rust hold. ASR `ack` path unchanged.

---

## 5. Pipeline Integration Points

| Layer | Change | Anchor |
|-------|--------|--------|
| Host (`analysis.py`) | After ASR `_publish_and_settle` releases hold, fanout ASR cues + host-assigned `cue_id` + identity to translation worker via new `Supervisor` instance | `analysis.py:738-774` |
| UI (`analysis-adapter.js`) | `activeCueText(cues, positionMs)` **unchanged** (returns original string). New `translatedCueText(translations, cueIds, positionMs)` returns translated string for optional overlay | `analysis-adapter.js:47-58` |
| UI (`app.js`) | Render both overlays independently; appearance `retime` applies to both via existing `CueQueue::retime` | `app.js:842-858` |
| Staleness | Seek/reopen invalidates translation via new `invalidatePendingTranslationResponse()` mirroring ASR invalidation | `app.js:366-375` |

---

## 6. HOLD Items (Require Independent Verification Before Implementation)

1. **Argos import side effects** — `import argostranslate.translate` → imports `ctranslate2`, `sentencepiece`, `stanza` (optional). Must verify lazy-load pattern matches ASR worker (`worker.py:391`).
2. **Package validation** — `Package(path)` raises `FileNotFoundError` if `metadata.json` missing; must map to `package_not_found` without path leakage.
3. **Default settings/network** — `settings.device` defaults to `"auto"` (may probe CUDA); worker must explicitly set `"cpu"` unless `--device cuda` passed. `networking.py` has HTTP calls — must verify none triggered by `PackageTranslation` instantiation.
4. **Language code mapping** — Argos uses `from_code`/`to_code` from package metadata; must validate ISO 639-1 match before instantiation.
5. **Stanza/MiniSBD side effects** — `Packaged_sbd_path` loads models from package dir; verify no default cache fallback.

---

## 7. Minimal New Files (Scope Bound)

- `portable/translation/worker.py` — CLI + protocol + explicit Argos load
- `portable/translation/__init__.py` — `validate_translation_config`, `build_worker_command`
- `portable/host/analysis.py` — ~40 lines: translation supervisor + cue fanout in `_publish_and_settle`
- `portable/ui/analysis-adapter.js` — ~25 lines: `translatedCueText` export

**No Rust changes. No HashMap. No byte budget increase. No multi-lang. No auto-fallback. No cue_id in ASR output.**

---

## 8. Acceptance Requirements (Real vs Fixture)

| Test | Real Path | Fixture Path |
|------|-----------|--------------|
| Argos load | `Package(explicit_dir)` → `PackageTranslation(lang, lang, pkg)` | `translation/worker_fixture.py --scenario translate` |
| Identity gate | Host rejects stale `identity` before publish | Fixture validates exact `identity` echo |
| Bounded queue | Host fans out ≤64 cues, ≤400B each | Fixture emits 65 cues → request rejected |
| Stale rejection | Seek invalidates both pipelines | Test: seek during translation → zero translations published |
| Correlation | Host `cue_id` array round-trips | Fixture echoes `cue_id` order |

---

**END OF DRAFT** — No implementation authorized. All HOLD items require independent verification before any code change.
