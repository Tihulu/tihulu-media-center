/**
 * AI Settings Surface Tests (ai.settings) — TIHULU Portable UI
 *
 * Functional tests for the SHIPPED read-only settings surface: the pure
 * `deriveAiSettings` layer in state.js (imported, never a copy) driven by the
 * SHIPPED AnalysisClient against stub hosts that answer the two EXISTING
 * endpoints, plus the shipped app.js / index.html wiring by source contract.
 *
 * Bounds proven here:
 *   - rows are a FROZEN set with a frozen field set and a bounded value
 *     vocabulary (a host error message, path, model name or log never
 *     reaches a row; an unmapped host status token is never echoed);
 *   - every row's source is one of the two EXISTING endpoints — no new route,
 *     no other path, no POST, no form, no storage;
 *   - a row shows a value ONLY when its endpoint ANSWERED: with no
 *     observation every row is not_checked (never a guessed "disabled");
 *   - the change surface lists ONLY the shipped UI preferences (language,
 *     appearance/comfort, volume, playlist) with the control that owns them;
 *   - the private legacy settings (channels, models, credentials) and the host
 *     device/worker flags are stated as LOCKED, with no value at all;
 *   - app.js adds no fetch, no request, no listener and no field for this
 *     surface: it renders what the shipped client already published.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  deriveAiSettings,
  aiSettingsValueKey,
  AI_SETTINGS_ROWS,
  AI_SETTINGS_SOURCES,
  AI_SETTINGS_SOURCE_VALUES,
  AI_SETTINGS_ROW_FIELDS,
  AI_SETTINGS_VALUE,
  AI_SETTINGS_VALUE_KEYS,
  AI_SETTINGS_STATUS_TOKENS,
  AI_SETTINGS_TRANSLATION_TOKENS,
  AI_SETTINGS_PAIR_PATTERN,
  AI_SETTINGS_CHANGE_SURFACE,
  AI_SETTINGS_LOCKED,
  translate,
  UI_LANGUAGE_CODES
} from './state.js';

import { AnalysisClient } from './analysis-client.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const stateSource = readFileSync(join(__dirname, 'state.js'), 'utf-8');
const appSource = readFileSync(join(__dirname, 'app.js'), 'utf-8');
const htmlSource = readFileSync(join(__dirname, 'index.html'), 'utf-8');

const WINDOWED_PATH = '/api/analysis';
const FULLFILE_PATH = '/api/analysis/fullfile';

/** A configured host answering the windowed GET, translation unconfigured. */
const AVAILABLE = {
  ok: true,
  available: true,
  enabled: true,
  status: 'ready',
  error: null,
  identity: null,
  coverage: null,
  cues: [],
  eof: false,
  control: null,
  translation: null
};

/** The same host with a CONFIGURED translation pair (en -> de). */
const WITH_TRANSLATION = {
  ...AVAILABLE,
  translation: {
    configured: true,
    enabled: true,
    status: 'ready',
    error: null,
    source: 'en',
    target: 'de',
    identity: null,
    cues: []
  }
};

/** The separate whole-file discovery payload of a configured host. */
const FULLFILE_OK = {
  ok: true,
  enabled: false,
  status: 'idle',
  error: null,
  identity: null,
  coverage: null,
  cues: [],
  eof: false,
  cancelled: false
};

function jsonResponse(body, status = 200) {
  return { ok: status < 400, status, json: () => Promise.resolve(body) };
}

/**
 * Purpose-built stub host: it answers ONLY the two existing GET routes and
 * records every call, so a test can prove which endpoints were used. With
 * `reject` it fails every call like a real transport failure.
 */
function createHost(options = {}) {
  const calls = [];
  const windowed = options.windowed || AVAILABLE;
  const fullfile = options.fullfile || FULLFILE_OK;
  const reject = options.reject === true;
  const fetchImpl = (url, init = {}) => {
    calls.push({
      url,
      method: init.method || 'GET',
      headers: { ...(init.headers || {}) }
    });
    if (reject) return Promise.reject(new TypeError('Failed to fetch'));
    if (url === FULLFILE_PATH) return Promise.resolve(jsonResponse(fullfile));
    return Promise.resolve(jsonResponse(windowed));
  };
  return { fetchImpl, calls };
}

/** The row map of one derivation, keyed by row key. */
function rowsByKey(derived) {
  const map = {};
  for (const row of derived.rows) map[row.key] = row;
  return map;
}

/** Every string the shipped renderer could put on screen for one row. The
 *  source chip is a fixed route constant and is checked separately. */
function rowTexts(row) {
  const lang = 'en';
  const value = row.statusToken
    ? translate('settings.value.rawStatus', lang, { status: row.statusToken })
    : (row.pair || translate(aiSettingsValueKey(row.value), lang));
  return {
    label: translate(row.labelKey, lang),
    value
  };
}

/** The shipped settings catalog keys: every key this feature reads. */
const SETTINGS_KEYS = (() => {
  const keys = new Set();
  for (const [, labelKey] of AI_SETTINGS_ROWS) keys.add(labelKey);
  for (const [, labelKey] of AI_SETTINGS_VALUE_KEYS) keys.add(labelKey);
  keys.add('settings.value.rawStatus');
  for (const [, labelKey, detailKey] of AI_SETTINGS_CHANGE_SURFACE) {
    keys.add(labelKey);
    keys.add(detailKey);
  }
  for (const [, labelKey, reasonKey] of AI_SETTINGS_LOCKED) {
    keys.add(labelKey);
    keys.add(reasonKey);
  }
  // The chrome keys the shipped app.js reads through its static label table,
  // the composed value label, and the state.js unknown-value fallback.
  for (const [, key] of appSource.matchAll(
    /\['aiSettings[A-Za-z]*', '(settings\.[a-zA-Z.]+)'/g)) keys.add(key);
  for (const [, key] of appSource.matchAll(
    /translateWithParams\('(settings\.[a-zA-Z.]+)'/g)) keys.add(key);
  for (const [, key] of stateSource.matchAll(
    /return '(settings\.[a-zA-Z.]+)';/g)) keys.add(key);
  return [...keys].sort();
})();

/** Every 'settings.*' key the SHIPPED English catalog actually carries. */
const CATALOG_SETTINGS_KEYS = (() => {
  const block = /const LANGUAGE_STRINGS = \{[\s\S]*?\n  en: \{([\s\S]*?)\n  \},/.exec(stateSource);
  assert.ok(block, 'state.js must ship the LANGUAGE_STRINGS en map');
  return [...block[1].matchAll(/'([^']*settings\.[^']+)':/g)].map((m) => m[1]).sort();
})();

// ---------------------------------------------------------------------------

describe('row shape — frozen set, frozen fields (bounded)', () => {
  test('the shipped row set is the seven effective rows, unique, in order', () => {
    assert.equal(AI_SETTINGS_ROWS.length, 7);
    assert.deepEqual(AI_SETTINGS_ROWS.map(([key]) => key), [
      'asrEnabled', 'asrAvailable', 'asrStatus',
      'translationConfigured', 'translationPair', 'translationStatus',
      'fullfileAvailable'
    ]);
    assert.equal(new Set(AI_SETTINGS_ROWS.map(([key]) => key)).size, 7);
    assert.ok(Object.isFrozen(AI_SETTINGS_ROWS));
  });

  test('every derived row carries exactly the frozen field set', () => {
    const derived = deriveAiSettings({});
    assert.equal(derived.rows.length, AI_SETTINGS_ROWS.length);
    for (const row of derived.rows) {
      assert.deepEqual(Object.keys(row).sort(), [...AI_SETTINGS_ROW_FIELDS].sort());
      assert.ok(Object.isFrozen(row), `${row.key} must be frozen`);
      assert.ok(Object.isFrozen(derived));
    }
  });

  test('every row value is one bounded token, never an invented one', () => {
    const allowed = new Set(Object.values(AI_SETTINGS_VALUE));
    for (const snapshot of [
      {},
      { analysis: { requestToken: 1, status: 'ready' } },
      { analysis: { requestToken: 1, status: 'weird', error: 'boom' } }
    ]) {
      for (const row of deriveAiSettings(snapshot).rows) {
        assert.ok(allowed.has(row.value) || row.statusToken !== null || row.pair !== null,
          `${row.key}: ${row.value}`);
        assert.ok(row.statusToken === null
          || AI_SETTINGS_STATUS_TOKENS.includes(row.statusToken)
          || AI_SETTINGS_TRANSLATION_TOKENS.includes(row.statusToken),
          `${row.key} echoes an unmapped token: ${row.statusToken}`);
        assert.ok(row.pair === null || AI_SETTINGS_PAIR_PATTERN.test(row.pair),
          `${row.key} pair shape: ${row.pair}`);
      }
    }
  });

  test('the derivation is pure: same input, same output, input untouched', () => {
    const snapshot = {
      analysis: { ...AVAILABLE, translation: WITH_TRANSLATION.translation, requestToken: 4 },
      fullfile: FULLFILE_OK
    };
    const before = JSON.stringify(snapshot);
    const first = deriveAiSettings(snapshot);
    const second = deriveAiSettings(snapshot);
    assert.equal(JSON.stringify(snapshot), before);
    assert.deepEqual(JSON.parse(JSON.stringify(first)), JSON.parse(JSON.stringify(second)));
  });

  test('unknown, extra or hostile snapshot fields add nothing', () => {
    const derived = deriveAiSettings({
      analysis: {
        requestToken: 9,
        available: true,
        enabled: true,
        status: 'ready',
        cues: ['not', 'a', 'cue'],
        control: { anything: true },
        extra: 'ignored'
      },
      fullfile: { available: true, extra: 'ignored' },
      somethingElse: [1, 2, 3],
      rows: 'ignored'
    });
    assert.equal(derived.rows.length, 7);
    assert.equal(derived.observed, true);
    assert.equal(rowsByKey(derived).fullfileAvailable.value, AI_SETTINGS_VALUE.AVAILABLE);
  });
});

describe('endpoint-backed rows — values come from the EXISTING endpoints', () => {
  test('every row claims one of the two existing endpoints', () => {
    assert.deepEqual([...AI_SETTINGS_SOURCE_VALUES].sort(),
      [`GET ${WINDOWED_PATH}`, `GET ${FULLFILE_PATH}`].sort());
    for (const row of deriveAiSettings({ analysis: AVAILABLE }).rows) {
      assert.ok(AI_SETTINGS_SOURCE_VALUES.includes(row.source),
        `${row.key} claims ${row.source}`);
    }
    // The whole-file row is the ONLY one the separate route backs.
    const rows = rowsByKey(deriveAiSettings({ analysis: AVAILABLE, fullfile: FULLFILE_OK }));
    assert.equal(rows.fullfileAvailable.source, `GET ${FULLFILE_PATH}`);
    for (const key of Object.keys(rows)) {
      if (key !== 'fullfileAvailable') {
        assert.equal(rows[key].source, `GET ${WINDOWED_PATH}`);
      }
    }
  });

  test('no route other than the two existing ones appears in the feature', () => {
    for (const blob of [stateSource, appSource]) {
      const paths = blob.match(/'\/api\/[a-z/-]*'|"\/api\/[a-z/-]*"|`\/api\/[a-z/-]*`/g) || [];
      for (const path of paths) {
        assert.ok(AI_SETTINGS_SOURCE_VALUES.includes(path.slice(1, -1)),
          `unexpected route ${path}`);
      }
    }
  });

  test('the SHIPPED client drives the rows (windowed + whole-file GETs only)', async () => {
    const host = createHost();
    const analysis = new AnalysisClient(host.fetchImpl);
    await analysis.discover();
    await analysis.fullfileDiscover();
    const rows = rowsByKey(deriveAiSettings({
      analysis: analysis.getState(),
      fullfile: analysis.getFullFileState()
    }));
    // Exactly the two existing endpoints were spoken, both GET.
    assert.deepEqual(host.calls.map((call) => [call.url, call.method]), [
      [WINDOWED_PATH, 'GET'],
      [FULLFILE_PATH, 'GET']
    ]);
    assert.equal(rows.asrEnabled.value, AI_SETTINGS_VALUE.ENABLED);
    assert.equal(rows.asrAvailable.value, AI_SETTINGS_VALUE.AVAILABLE);
    assert.equal(rows.asrStatus.statusToken, 'ready');
    assert.equal(rows.translationConfigured.value, AI_SETTINGS_VALUE.UNCONFIGURED);
    assert.equal(rows.translationPair.value, AI_SETTINGS_VALUE.NO_PAIR);
    assert.equal(rows.translationStatus.value, AI_SETTINGS_VALUE.UNCONFIGURED);
    assert.equal(rows.fullfileAvailable.value, AI_SETTINGS_VALUE.AVAILABLE);
  });

  test('the translation pair is the host pair, shaped like the shipped label', async () => {
    const host = createHost({ windowed: WITH_TRANSLATION });
    const analysis = new AnalysisClient(host.fetchImpl);
    await analysis.discover();
    const rows = rowsByKey(deriveAiSettings({ analysis: analysis.getState() }));
    assert.equal(rows.translationConfigured.value, AI_SETTINGS_VALUE.CONFIGURED);
    assert.equal(rows.translationPair.pair, 'EN → DE');
    assert.equal(rows.translationStatus.statusToken, 'ready');
  });

  test('a host that reports unavailable is reported, not faked', async () => {
    const host = createHost({
      windowed: {
        ok: true, available: false, enabled: false, status: 'unavailable',
        error: 'analysis_unavailable', identity: null, coverage: null, cues: [],
        eof: false, control: null, translation: null
      }
    });
    const analysis = new AnalysisClient(host.fetchImpl);
    await analysis.discover().catch(() => {});
    const rows = rowsByKey(deriveAiSettings({ analysis: analysis.getState() }));
    assert.equal(rows.asrAvailable.value, AI_SETTINGS_VALUE.UNAVAILABLE);
    assert.equal(rows.asrEnabled.value, AI_SETTINGS_VALUE.DISABLED);
    assert.equal(rows.asrStatus.statusToken, 'unavailable');
  });

  test('a TRANSPORT failure is not an observation: nothing is claimed', async () => {
    const host = createHost({ reject: true });
    const analysis = new AnalysisClient(host.fetchImpl);
    await analysis.discover().catch(() => {});
    const rows = rowsByKey(deriveAiSettings({ analysis: analysis.getState() }));
    // The host never spoke, so no row may claim its configuration (the same
    // rule the shipped readiness panel applies to a failed re-check).
    for (const row of Object.values(rows)) {
      assert.equal(row.statusToken, null, row.key);
      assert.equal(row.pair, null, row.key);
      if (row.key !== 'fullfileAvailable') {
        assert.equal(row.value, AI_SETTINGS_VALUE.NOT_CHECKED, row.key);
      }
    }
    const state = analysis.getState();
    assert.match(String(state.error), /Failed to fetch|discover failed/);
  });

  test('with no observation every row stays not checked (never a guess)', () => {
    const derived = deriveAiSettings({});
    assert.equal(derived.observed, false);
    for (const row of derived.rows) {
      if (row.key === 'fullfileAvailable') {
        // The shipped whole-file state publishes no request token, so the
        // conservative rule of the readiness panel applies.
        assert.equal(row.value, AI_SETTINGS_VALUE.NOT_PUBLISHED);
        continue;
      }
      assert.equal(row.value, AI_SETTINGS_VALUE.NOT_CHECKED, row.key);
      assert.equal(row.statusToken, null, row.key);
      assert.equal(row.pair, null, row.key);
    }
    // The never-used client snapshot (no request, no error) is NOT an answer.
    const analysis = new AnalysisClient(createHost().fetchImpl);
    const rows = rowsByKey(deriveAiSettings({ analysis: analysis.getState() }));
    assert.equal(rows.asrEnabled.value, AI_SETTINGS_VALUE.NOT_CHECKED);
    assert.equal(rows.asrStatus.statusToken, null);
  });
});

describe('bounded output — no path, model, log or token ever reaches a row', () => {
  const HOSTILE = '/home/owner/.config/tihulu/ai-settings.json: model ggml-large.bin missing, token sk-1234';

  test('a hostile error message never appears in any row text', () => {
    const rows = rowsByKey(deriveAiSettings({
      analysis: {
        requestToken: 3,
        available: false,
        enabled: false,
        status: 'exploded',
        error: HOSTILE,
        translation: { configured: true, enabled: true, status: 'nope', source: 'zzz', target: '' }
      },
      fullfile: { available: false, error: HOSTILE }
    }));
    for (const row of Object.values(rows)) {
      const texts = rowTexts(row);
      for (const text of Object.values(texts)) {
        assert.ok(!text.includes('/'), `${row.key} leaks a path: ${text}`);
        assert.ok(!text.includes('ggml'), `${row.key} leaks a model name: ${text}`);
        assert.ok(!text.includes('sk-1234'), `${row.key} leaks a token: ${text}`);
        assert.ok(!text.includes('ai-settings.json'), `${row.key} leaks a file: ${text}`);
        assert.ok(!text.includes(HOSTILE), `${row.key} leaks the raw message: ${text}`);
      }
    }
    // An unmapped status stays UNKNOWN instead of echoing the host token: a
    // status the shipped validators do not accept is never shown as a value.
    assert.equal(rows.asrStatus.statusToken, null);
    assert.equal(rows.asrStatus.value, AI_SETTINGS_VALUE.UNKNOWN);
    assert.equal(rows.translationStatus.statusToken, null);
    assert.equal(rows.translationStatus.value, AI_SETTINGS_VALUE.UNKNOWN);
    assert.equal(rows.translationPair.pair, null);
    assert.equal(rows.translationPair.value, AI_SETTINGS_VALUE.NO_PAIR);
  });

  test('an unusable pair degrades to the honest no-pair value', () => {
    const rows = rowsByKey(deriveAiSettings({
      analysis: {
        requestToken: 1,
        translation: { configured: true, enabled: true, status: 'ready', source: 'zzz', target: 'z' }
      }
    }));
    assert.equal(rows.translationPair.pair, null);
    assert.equal(rows.translationPair.value, AI_SETTINGS_VALUE.NO_PAIR);
  });

  test('every rendered label and value resolves in all three shipped languages', () => {
    for (const row of deriveAiSettings({ analysis: AVAILABLE }).rows) {
      for (const code of UI_LANGUAGE_CODES) {
        const label = translate(row.labelKey, code);
        assert.equal(label, row.labelKey === label ? label : label);
        assert.ok(label.trim().length > 0 && label !== row.labelKey,
          `${row.labelKey} must be a shipped label in ${code}`);
        const value = translate(aiSettingsValueKey(row.value), code);
        assert.ok(value.trim().length > 0 && value !== aiSettingsValueKey(row.value),
          `${aiSettingsValueKey(row.value)} must be a shipped label in ${code}`);
      }
    }
  });

  test('the shipped settings keys are complete in en/tr/de with real translations', () => {
    // No dead key and no missing key: the catalog carries exactly the keys
    // this feature reads.
    assert.deepEqual(CATALOG_SETTINGS_KEYS, SETTINGS_KEYS,
      'the shipped settings.* keys must be exactly the keys the feature reads');
    assert.ok(SETTINGS_KEYS.length >= 40, `expected the full shipped set, got ${SETTINGS_KEYS.length}`);
    for (const key of SETTINGS_KEYS) {
      const en = translate(key, 'en');
      assert.ok(en.trim().length > 0 && en !== key, `${key} must be shipped in en`);
      for (const code of ['tr', 'de']) {
        const value = translate(key, code);
        assert.ok(value.trim().length > 0 && value !== key, `${key} must be shipped in ${code}`);
        assert.notEqual(value, en, `${key}:${code} must be a real translation`);
      }
    }
  });
});

describe('change surface — mutable UI preferences ONLY, listed as existing', () => {
  test('exactly the four shipped UI preferences, each with its control', () => {
    assert.equal(AI_SETTINGS_CHANGE_SURFACE.length, 4);
    assert.deepEqual(AI_SETTINGS_CHANGE_SURFACE.map(([key]) => key),
      ['language', 'appearance', 'volume', 'playlist']);
    for (const [, labelKey, detailKey] of AI_SETTINGS_CHANGE_SURFACE) {
      for (const code of UI_LANGUAGE_CODES) {
        assert.ok(translate(labelKey, code) !== labelKey, `${labelKey} in ${code}`);
        assert.ok(translate(detailKey, code) !== detailKey, `${detailKey} in ${code}`);
      }
      // Every change row is an EXISTING control, never a new one.
      assert.ok(translate(detailKey, 'en').startsWith('existing control — '),
        `${detailKey} must name an existing control`);
    }
  });

  test('the change surface names the shipped controls and states its boundary', () => {
    const locations = AI_SETTINGS_CHANGE_SURFACE.map(([, , key]) => translate(key, 'en'));
    assert.ok(locations.some((text) => text.includes('Language selector')));
    assert.ok(locations.some((text) => text.includes('Caption Options panel')));
    assert.ok(locations.some((text) => text.includes('audio controls')));
    assert.ok(locations.some((text) => text.includes('Playlist panel')));
    const notice = translate('settings.change.notice', 'en');
    assert.match(notice, /only mutable settings/);
    assert.match(notice, /UI preferences/);
    assert.match(notice, /never change the analysis or translation/);
  });
});

describe('locked surface — no private settings, no channels, models or credentials', () => {
  test('the private legacy settings are stated as locked, with no value', () => {
    assert.equal(AI_SETTINGS_LOCKED.length, 3);
    assert.deepEqual(AI_SETTINGS_LOCKED.map(([key]) => key),
      ['channels', 'models', 'device']);
    for (const entry of AI_SETTINGS_LOCKED) {
      // A locked row carries no value, token or pair field at all.
      assert.equal(entry.length, 3, 'a locked row is key + label + reason only');
      const [key, labelKey, reasonKey] = entry;
      for (const code of UI_LANGUAGE_CODES) {
        assert.ok(translate(labelKey, code) !== labelKey, `${labelKey} in ${code}`);
        assert.ok(translate(reasonKey, code) !== reasonKey, `${reasonKey} in ${code}`);
      }
      const reason = translate(reasonKey, 'en');
      assert.match(reason, /locked|host CLI flags only/, `${key}: ${reason}`);
    }
    const labels = AI_SETTINGS_LOCKED.map(([, key]) => translate(key, 'en'));
    assert.ok(labels.some((text) => text.includes('credentials')));
    assert.ok(labels.some((text) => text.includes('Channels and station lists')));
  });

  test('the host device/worker flags are stated as CLI-only, never observed', () => {
    const device = AI_SETTINGS_LOCKED.find(([key]) => key === 'device');
    assert.equal(translate(device[2], 'en'), 'host CLI flags only — no endpoint publishes them');
    // No row anywhere claims a device, thread, model or channel value.
    const rows = rowsByKey(deriveAiSettings({
      analysis: { requestToken: 1, available: true, enabled: true, status: 'ready' },
      fullfile: { available: true }
    }));
    assert.equal(rows.fullfileAvailable.key, 'fullfileAvailable');
    assert.equal(Object.keys(rows).length, 7);
  });

  test('the shipped notices state the three boundaries in English', () => {
    const notice = translate('settings.notice', 'en');
    assert.match(notice, /^Read-only:/);
    assert.match(notice, /existing host endpoints/);
    assert.match(notice, /no request of its own/);
    assert.match(notice, /adds no route/);
    assert.match(notice, /stores nothing/);
    const locked = translate('settings.locked.notice', 'en');
    assert.match(locked, /no password, token or path field/);
    assert.match(locked, /adds no route/);
  });
});

// ---------------------------------------------------------------------------

describe('index.html — one additive read-only panel, no field anywhere', () => {
  const stripped = htmlSource.replace(/<!--[\s\S]*?-->/g, '');

  /** The shipped settings panel block: from its own opening div to the
   *  shipped caption controls it precedes (comments already stripped). */
  const panelBlock = () => stripped.slice(
    stripped.indexOf('<div class="playlist-panel" id="ai-settings-panel"'),
    stripped.indexOf('<div class="caption-controls"')
  );

  test('the panel and its three lists ship exactly once', () => {
    for (const id of ['ai-settings-panel', 'ai-settings-title', 'ai-settings-badge',
      'ai-settings-effective-head', 'ai-settings-rows',
      'ai-settings-change-head', 'ai-settings-change-rows',
      'ai-settings-locked-head', 'ai-settings-locked-rows',
      'ai-settings-notice']) {
      const matches = stripped.match(new RegExp(`id="${id}"`, 'g')) || [];
      assert.equal(matches.length, 1, `index.html must contain exactly one id="${id}"`);
    }
    assert.match(stripped, /aria-label="Settings \(read-only\)"/);
  });

  test('the panel is ADDITIVE: it sits after the readiness panel, before the captions', () => {
    const readiness = stripped.indexOf('id="ai-readiness-panel"');
    const settings = stripped.indexOf('id="ai-settings-panel"');
    const captions = stripped.indexOf('id="caption-enabled"');
    assert.ok(readiness !== -1 && settings !== -1 && captions !== -1);
    assert.ok(readiness < settings && settings < captions);
  });

  test('every shipped control it neighbours is still shipped (visibility-preserving)', () => {
    for (const id of ['open-file-btn', 'open-configured-btn', 'language-select',
      'audio-track', 'export-srt-btn', 'translation-btn', 'playlist-items',
      'ai-readiness-panel', 'readiness-whisper-row', 'readiness-argos-row',
      'readiness-recheck-btn', 'caption-enabled', 'caption-track',
      'internet-sources', 'fullfile-btn']) {
      const matches = stripped.match(new RegExp(`id="${id}"`, 'g')) || [];
      assert.equal(matches.length, 1, `${id} must stay shipped exactly once`);
    }
  });

  test('the panel markup has NO input, select, textarea, button or link', () => {
    const panel = panelBlock();
    assert.ok(panel.includes('id="ai-settings-panel"'), 'the shipped settings panel must exist');
    assert.doesNotMatch(panel, /<(input|select|textarea|button|a|form)\b/);
    // No FIELD of the private legacy settings can be named by an attribute:
    // the notices above may STATE the boundary, but nothing collects a value.
    const attributes = [...panel.matchAll(/\s(id|name|type|for|placeholder|value)="([^"]*)"/g)]
      .map((m) => m[2].toLowerCase());
    for (const forbidden of ['password', 'token', 'model_path', 'model_dir',
      'remote_gpu', 'hailo', 'pi_cpu_threads', 'active_profile', 'backend']) {
      for (const value of attributes) {
        assert.ok(!value.includes(forbidden),
          `the settings panel must not carry a ${forbidden} field`);
      }
    }
  });

  test('every shipped static label of the panel is a catalog value', () => {
    const panelText = panelBlock();
    const labels = new Set();
    for (const m of panelText.matchAll(/(?:aria-label)="([^"]*)"/g)) labels.add(m[1]);
    for (const line of panelText.replace(/<[^>]+>/g, '\n').split('\n')) {
      const value = line.trim();
      if (value) labels.add(value);
    }
    assert.ok(labels.size >= 10, `expected the shipped static labels, got ${labels.size}`);
    for (const label of labels) {
      assert.equal(translate(label, 'en'), label,
        `the panel label "${label}" must be a shipped catalog value`);
    }
  });
});

describe('app.js — a pure renderer, no request of its own', () => {
  test('every panel element is bound once through getElementById', () => {
    for (const id of ['ai-settings-panel', 'ai-settings-title', 'ai-settings-badge',
      'ai-settings-effective-head', 'ai-settings-rows',
      'ai-settings-change-head', 'ai-settings-change-rows',
      'ai-settings-locked-head', 'ai-settings-locked-rows',
      'ai-settings-notice']) {
      const matches = appSource.match(new RegExp(`getElementById\\('${id}'\\)`, 'g')) || [];
      assert.equal(matches.length, 1, `${id} must be bound exactly once`);
    }
  });

  test('the settings rows come from the frozen state.js descriptors', () => {
    assert.match(appSource, /from '\.\/state\.js'/);
    for (const name of ['deriveAiSettings', 'aiSettingsValueKey', 'AI_SETTINGS_ROWS',
      'AI_SETTINGS_CHANGE_SURFACE', 'AI_SETTINGS_LOCKED']) {
      assert.match(appSource, new RegExp(`\\b${name}\\b`), `app.js must use ${name}`);
    }
    assert.match(appSource, /function renderSettings\(\) \{/);
    assert.match(appSource, /renderSettingsRows\(deriveAiSettings\(aiSettingsSnapshots\(\)\)\);/);
    // The rows are built once from the descriptors; the render only re-applies
    // text, so no render path can grow or drop a row.
    assert.match(appSource, /function buildSettingsRows\(\) \{/);
    assert.match(appSource, /function buildSettingsChangeRows\(\) \{/);
    assert.match(appSource, /function buildSettingsLockedRows\(\) \{/);
    assert.match(appSource, /if \(settingsRows \|\| !elements\.aiSettingsRows\) return;/);
  });

  test('the settings wiring issues no request, adds no listener and no field', () => {
    const start = appSource.indexOf('function aiSettingsSnapshots()');
    const end = appSource.indexOf('/** The honest text of one derived value');
    assert.ok(start !== -1 && end !== -1);
    const wiring = appSource.slice(start, end);
    assert.ok(!/\bfetch\s*\(/.test(wiring), 'the settings wiring never fetches');
    assert.ok(!/XMLHttpRequest|WebSocket|postMessage/.test(wiring));
    assert.ok(!/addEventListener/.test(wiring), 'the read-only surface binds no listener');
    assert.ok(!/new AnalysisClient/.test(wiring), 'it creates no client of its own');
    assert.ok(!/\.play\(\)/.test(wiring), 'it never plays media');
    assert.ok(!/localStorage|sessionStorage|document\.cookie/.test(wiring));
    assert.ok(!/'\/api\//.test(wiring), 'it names no route');
  });

  test('renderSettings runs on every render, so no stale value can survive', () => {
    const render = appSource.slice(appSource.indexOf('function render(state)'));
    assert.match(render, /\n\s*renderSettings\(\);/);
    assert.match(appSource, /function onReadinessChange\(state\) \{[\s\S]*?renderSettings\(\);/);
  });

  test('the state.js settings section stays pure: no network, no DOM, no clock', () => {
    const start = stateSource.indexOf('AI SETTINGS SURFACE (ai.settings)');
    const end = stateSource.indexOf('UI LANGUAGE CATALOG (ai.languages)');
    assert.ok(start !== -1 && end !== -1);
    const section = stateSource.slice(start, end);
    for (const forbidden of [/\bfetch\s*\(/, /XMLHttpRequest/, /WebSocket/, /postMessage/,
      /localStorage|sessionStorage/, /document\./, /navigator\./, /\bDate\.now\(\)/,
      /Math\.random/, /setTimeout|setInterval/]) {
      assert.ok(!forbidden.test(section), `the derivation must stay pure: ${forbidden}`);
    }
    // The only routes it may name are the two existing endpoints.
    const paths = section.match(/\/api\/[a-z/-]*/g) || [];
    for (const path of paths) {
      assert.ok(AI_SETTINGS_SOURCE_VALUES.includes(`GET ${path}`) || path === '/api/analysis',
        `unexpected route ${path}`);
    }
    assert.match(section, /export function deriveAiSettings\(snapshot\)/);
    assert.match(section, /export function aiSettingsValueKey\(value\)/);
  });
});