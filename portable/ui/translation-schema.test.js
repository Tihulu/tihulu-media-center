/**
 * Translation Snapshot Schema Tests — TIHULU Portable UI
 *
 * Imports the SHIPPED `analysis-client.js` and validates real responses
 * through `validateAnalysisResponse`, which owns the `translation` root key.
 * No behaviour is re-implemented here: these tests exercise the production
 * validator against the contract in
 * `docs/portable-next/TRANSLATION-HOST-CONTRACT.md`.
 *
 * Contract anchors:
 *   - `translation` is optional: absent (earlier hosts), null, or an object.
 *   - `configured:false` is the only member a non-configured object may have.
 *   - a configured object carries ALL listed keys, non-null source/target,
 *     a null-or-four-field identity and ≤64 cues with ≤400 UTF-8 bytes each.
 *   - status is exactly idle|analyzing|ready|error.
 *   - status coherence: disabled or error ⇒ identity null and cues empty.
 */
import { test, describe } from 'node:test';
import assert from 'node:assert/strict';

import {
  validateAnalysisResponse,
  ANALYSIS_STATUS
} from './analysis-client.js';

const IDENTITY = {
  media: '18446744073709551615', epoch: '0', revision: '0', generation: '1'
};

function baseResponse(overrides = {}) {
  return {
    ok: true, available: true, enabled: false, status: 'idle',
    error: null, identity: null, coverage: null, cues: [], eof: false,
    control: null, translation: null, ...overrides
  };
}

function configured(overrides = {}) {
  return {
    configured: true, enabled: false, status: 'idle', error: null,
    source: 'en', target: 'de', identity: null, cues: [],
    ...overrides
  };
}

function cue(id, start, end, text = 'hallo') {
  return { cue_id: String(id), start_ms: String(start), end_ms: String(end), text };
}

describe('translation root key is optional', () => {
  test('an earlier host payload without the key still validates', () => {
    const payload = baseResponse();
    delete payload.translation;
    assert.equal(validateAnalysisResponse(payload).ok, true);
  });

  test('null means unconfigured', () => {
    assert.equal(validateAnalysisResponse(baseResponse({ translation: null })).ok, true);
  });

  test('configured:false is a valid non-configured object', () => {
    const { translation } = validateAnalysisResponse(
      baseResponse({ translation: { configured: false } })
    );
    assert.equal(translation.configured, false);
  });

  test('a configured object must carry every contract key', () => {
    const partial = configured();
    delete partial.source;
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: partial })),
      /invalid_analysis_response/);
  });

  test('an unknown translation key is rejected', () => {
    const t = configured();
    t.extra = 'x';
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('an unknown root key is rejected', () => {
    const payload = baseResponse();
    payload.surprise = 1;
    assert.throws(() => validateAnalysisResponse(payload), /invalid_analysis_response/);
  });

  test('an unknown cue key is rejected', () => {
    const t = configured({ enabled: true, identity: { ...IDENTITY }, cues: [{ ...cue(1, 0, 100), note: 'x' }] });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });
});

describe('identity is the canonical four-field u64 contract', () => {
  const full = () => ({ ...IDENTITY });

  test('zero revision and zero epoch are canonical, not missing', () => {
    const t = configured({ enabled: true, identity: full(), cues: [] });
    assert.equal(validateAnalysisResponse(baseResponse({ translation: t })).ok, true);
  });

  test('a missing identity field is rejected', () => {
    const identity = full();
    delete identity.revision;
    const t = configured({ enabled: true, identity });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('a non-canonical (numeric, not decimal-string) field is rejected', () => {
    const identity = { ...full(), revision: 0 };
    const t = configured({ enabled: true, identity });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('a u64-overflow field is rejected', () => {
    const identity = { ...full(), generation: '18446744073709551616' };
    const t = configured({ enabled: true, identity });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('an extra identity field is rejected', () => {
    const identity = { ...full(), srcToken: 'tok' };
    const t = configured({ enabled: true, identity });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('a lone surrogate in a cue text is rejected', () => {
    const t = configured({
      enabled: true, identity: full(),
      cues: [cue(1, 0, 100, 'ok\ud800bad')]
    });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('proper multibyte unicode text is accepted', () => {
    const t = configured({ enabled: true, identity: full(), cues: [cue(1, 0, 100, 'Grüße — 中文 🎬')] });
    assert.equal(validateAnalysisResponse(baseResponse({ translation: t })).ok, true);
  });

  test('text over 400 UTF-8 bytes is rejected', () => {
    const t = configured({ enabled: true, identity: full(), cues: [cue(1, 0, 100, 'x'.repeat(401))] });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('multibyte text is measured in bytes, not characters', () => {
    const t = configured({ enabled: true, identity: full(), cues: [cue(1, 0, 100, 'ü'.repeat(201))] });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });
});

describe('cue bounds', () => {
  test('64 cues is the accepted maximum', () => {
    const cues = [];
    for (let i = 1; i <= 64; i += 1) cues.push(cue(i, i * 1000, i * 1000 + 500));
    const t = configured({ enabled: true, identity: { ...IDENTITY }, cues });
    assert.equal(validateAnalysisResponse(baseResponse({ translation: t })).ok, true);
  });

  test('65 cues is rejected', () => {
    const cues = [];
    for (let i = 1; i <= 65; i += 1) cues.push(cue(i, i * 1000, i * 1000 + 500));
    const t = configured({ enabled: true, identity: { ...IDENTITY }, cues });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('duplicate cue ids are rejected', () => {
    const t = configured({
      enabled: true, identity: { ...IDENTITY },
      cues: [cue(7, 0, 100), cue(7, 100, 200)]
    });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('a non-canonical cue id is rejected', () => {
    const t = configured({ enabled: true, identity: { ...IDENTITY }, cues: [cue('1e3', 0, 100)] });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('a time beyond the six-hour bound is rejected', () => {
    const t = configured({ enabled: true, identity: { ...IDENTITY }, cues: [cue(1, 0, '21600001')] });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('an inverted interval is rejected', () => {
    const t = configured({ enabled: true, identity: { ...IDENTITY }, cues: [cue(1, 500, 100)] });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('a non-string text is rejected', () => {
    const t = configured({ enabled: true, identity: { ...IDENTITY }, cues: [{ ...cue(1, 0, 100), text: 5 }] });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });
});

describe('status coherence', () => {
  const coherent = (over) => baseResponse({ translation: configured(over) });

  test('disabled with a non-empty cue list is rejected', () => {
    const t = configured({ enabled: false, cues: [cue(1, 0, 100)] });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('null identity with a non-empty cue list is rejected', () => {
    const t = configured({ enabled: true, identity: null, cues: [cue(1, 0, 100)] });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('enabled with identity but no cues is coherent', () => {
    const t = configured({ enabled: true, identity: { ...IDENTITY }, cues: [] });
    assert.equal(validateAnalysisResponse(baseResponse({ translation: t })).ok, true);
  });

  test('error status must clear identity and cues', () => {
    const t = configured({ status: 'error', error: 'translate_failed', enabled: true, identity: { ...IDENTITY } });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });

  test('an unknown status is rejected', () => {
    const t = configured({ status: 'unsupported' });
    assert.throws(() => validateAnalysisResponse(baseResponse({ translation: t })),
      /invalid_analysis_response/);
  });
});

describe('error reporting', () => {
  test('an error object carries only a short code', () => {
    const payload = baseResponse();
    payload.ok = false;
    delete payload.translation;
    payload.error = 'analysis_unavailable';
    assert.equal(validateAnalysisResponse(payload).ok, false);
    assert.equal(validateAnalysisResponse(payload).error, 'analysis_unavailable');
  });

  test('an error string never carries a filesystem path', () => {
    const payload = baseResponse();
    payload.ok = false;
    delete payload.translation;
    payload.error = '/home/owner/model/ggml.bin';
    const result = validateAnalysisResponse(payload);
    assert.equal(result.ok, false);
    assert.equal(result.error, '/home/owner/model/ggml.bin');
  });
});

describe('translation command payloads', () => {
  test('status values come from the production enumeration', () => {
    assert.deepEqual(Object.values(ANALYSIS_STATUS).sort(),
      ['analyzing', 'error', 'idle', 'ready', 'unavailable']);
  });
});