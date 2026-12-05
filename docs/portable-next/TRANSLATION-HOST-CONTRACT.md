# Translation Host Integration Contract

**Status**: Host/UI implementation under acceptance testing, not accepted.
Anchored to `analysis.py`, `translation_controller.py`, `server.py`,
`analysis-adapter.js` and `app.js`.

---

## Architecture
Translation = independent controller thread owned by `AnalysisController`, sharing only fresh Rust state reads. **No new HTTP endpoints** — state in `/api/analysis` snapshot. Translation never sends Rust hold/ACK/pause/resume intents.

---

## CLI (server.py)
All four are required if any is supplied (no defaults/auto-discovery):
```
--translation-python --translation-package-dir --translation-source --translation-target
```
Fails before bind if any missing/invalid.

---

## Snapshot Schema (/api/analysis)
```json
{
  "translation": {
    "configured": true, "enabled": true, "status": "idle|analyzing|ready|error",
    "error": null, "source": "en", "target": "de",
    "identity": {...}, "cues": [{"cue_id":"100","start_ms":"1000","end_ms":"2000","text":"..."}]
  }
}
```
`translation` is null if unconfigured; the new root key is optional for compatibility with earlier hosts. For a configured object all listed keys are mandatory, source/target are non-null, identity may be null. Cue IDs/times and identity fields are canonical decimal strings. ≤64 cues, ≤400 UTF-8 bytes per text. Status is exactly idle/analyzing/ready/error.

---

## ASR → Translation Fanout
In `_publish_and_settle` after a valid current-identity ASR publication:
```python
if self._translation_enabled:
    self._translation_ctrl.submit_cues(
        identity=dict(self._identity), cues=list(self._cues),
         source=explicit_source, target=explicit_target)
```
- Every newly published ASR cue batch is eligible, including prefetched future
  cues. There is no additional ACK requirement: most adjacent windows do not
  issue an ACK. Never fan out an unvalidated or stale ASR result.
- `cue_id` = host-assigned bounded counter per identity (overflow → `queue_full` fail-closed)
- Max 1 in-flight + 1 pending batch (coalesced, capped 64)
- Deduplicate source cues by interval/text within the current identity.
  Keep the cue-ID map bounded to the retained 64-source-cue horizon and purge
  expired entries. Do not silently discard unexpired work: overflow raises
  queue_full, disables translation and clears translated output only.

---

## Translation Controller
Separate class with own `Supervisor`, bounded queue:
- `_pending_batch` merged (cap 64), `_inflight` flag
- Before submit: fresh 4-field identity from Rust
- Before publish: identity matches live Rust (all four fields, no generation
  exception inferred by the translation controller)
- Seek/reopen/source change → clear pending/inflight, reset `cue_id_map`
- Translation Stop/error → cancel translator, clear translation cues only.
  ASR Stop/error/source close also invalidates translation; it must not keep
  translating discarded source cues.
- EOF → cues clock-valid; back-seek → fresh job

---

## UI Integration
**State**: `translation: {configured,enabled,status,error,source,target,cues[]}`
**Adapter**: `translatedCueText(translations, positionMs)` — half-open interval
**Render**: Optional translated overlay (separate), pair label + on/off **only when configured**, no model paths/auto-select. Appearance styling applies live to both without processing Apply or model restart. `activeCueText` remains unchanged. Do not introduce new Rust retiming behavior.

---

## Existing Analysis HTTP Endpoint Commands
```
translation_start (0)  # Enable translation controller, no playback hold
translation_stop  (0)  # Cancel translator, clear cues
```
POST `/api/analysis` retains its existing client/origin/body checks and gains
only these two command names. Neither is a bridge intent or accessible through
`/api/command`. Translation Start requires enabled ASR with configured media.
ASR Start must not silently enable translation; ASR Stop disables both.

---

## Acceptance (Fake + Real)
| Case | Expectation |
|------|-------------|
| ASR ready → translation cues | Translated overlay within 2 windows |
| Seek during inflight | Both cleared, `cue_id_map` reset |
| `queue_full` | Status set, batch dropped explicitly |
| Translation error | Only translation cues cleared, ASR continues |
| Stop | Translator cancelled, translation cues cleared |
| EOF + back-seek | New identity, fresh job |
| CLI all valid (configuration test) | Configured but disabled until explicit Start |
| Missing CLI arg (configuration test) | Host exits before bind |
| Fixture worker crash | `translation.error`, ASR unaffected |
| Real ASR + existing Argos + browser | Original and translated captions at the actual media clock |
| Real forward/backward seek and EOF seek | No obsolete translated text; current identity only |
| Real manual pause and Stop | No translation-caused playback change; owned worker cleaned up |

---

## Error Invariants
- Translation error **never re-enables ASR**
- Terminal `translation.error` → enabled=false, translated cues empty; only
  explicit user Start may retry. No background auto-restart.
- ASR `stop` → both disabled, cues cleared

---

## Ownership/Validation Anchors
| Component | Anchor |
|-----------|--------|
| CLI config | `server.py:main` before bind |
| Worker cmd | `translation/supervisor.py:build_worker_command` |
| Package load | `backend.py:ArgosBackend.load` explicit dir |
| Identity gate | `AnalysisController._cycle` fresh Rust read submit+publish |
| Cue ID map | `TranslationController` bounded counter/identity, overflow=fail-closed |
| UI render | `app.js:render` `translatedCueText` + `activeCueText` independent |

---

## Risks
1. Argos v1.11.0 `ChunkType.NONE` **not implemented** — worker must bypass `PackageTranslation` ctor, call `apply_packaged_translation` directly with inline no-SBD sentencizer
2. Standalone real offline acceptance passed (CP31), but host/UI acceptance has not
3. `cue_id_map` must remain within the bounded source-cue horizon
4. Translation consumes only validated ASR cues; it never decodes or independently prefetches audio
5. No translation ACK — UI handles late arrival

---

**END OF CONTRACT** — Separate host/UI implementation tasks required.
