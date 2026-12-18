/**
 * UI Language Catalog Tests (ai.languages) — TIHULU Portable UI
 * Browser-less: node:test + node:assert only. No DOM, no network, no clock.
 * Run with: node --test language-catalog.test.js
 *
 * Exercises the SHIPPED catalog in state.js (imported, never a copy) and
 * asserts the shipped app.js / index.html wiring by source contract, the
 * same way the sibling modules do.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  UiLanguage,
  UI_LANGUAGE_CODES,
  translate,
  translateWithParams,
  setUiLanguage,
  getState,
  setAudioTracks,
  setMode,
  resetState,
  PlaybackState,
  AnalysisState
} from './state.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const stateSource = readFileSync(join(__dirname, 'state.js'), 'utf-8');
const appSource = readFileSync(join(__dirname, 'app.js'), 'utf-8');
const htmlSource = readFileSync(join(__dirname, 'index.html'), 'utf-8');

// The shipped key set comes from the SHIPPED module: every key the tests
// enumerate is read through translate()'s own map, so a key that vanished
// from the catalog fails here instead of silently passing.
const catalogKeys = (() => {
  const keys = new Set();
  for (const code of UI_LANGUAGE_CODES) {
    // A probe entry proves the language map exists; the real key list is
    // recovered from the English map through a shipped lookup.
    assert.equal(typeof translate('doc.title', code), 'string');
  }
  // Recover the key list from the shipped source (single object literal per
  // language, keys are quoted identifiers).
  const block = /const LANGUAGE_STRINGS = \{[\s\S]*?\n  en: \{([\s\S]*?)\n  \},/.exec(stateSource);
  assert.ok(block, 'state.js must ship the LANGUAGE_STRINGS en map');
  for (const m of block[1].matchAll(/'([^']+)':/g)) keys.add(m[1]);
  return keys;
})();

/** Keys whose value is INTENTIONALLY identical in all three languages:
 * self-names (a language's own endonym), compact technical tokens, the
 * abbreviation TV, and the three status echoes of an UNMAPPED host status
 * code (the raw token is shown, never a fabricated label). Everything else
 * must be a real translation. */
const SAME_IN_ALL_LANGUAGES = new Set([
  'language.option.en',
  'language.option.tr',
  'language.option.de',
  'nav.tv',
  'status.asr.short.unavailable',
  'status.asr.short.enabled',
  'status.asr.short.available',
  'status.asr.short.checking',
  'status.asr.other'
]);

/** Keys where the German word is genuinely the same as the English one
 * ("Radio", "Position"): Turkish still carries a real translation, so the
 * no-fake rule is checked against Turkish for these. */
const COGNATE_IN_DE = new Set(['nav.radio', 'options.position',
  // The German word for Hardware IS Hardware (a true cognate); Turkish
  // carries the real translation (Donanim), so the rule checks Turkish.
  'hardware.heading']);

/** index.html text that is a live VALUE, not a label: the seek clock, its
 * separator and the caption-size percentage output. Documented, never
 * translated, never fabricated. */
const DYNAMIC_VALUE_EXCEPTIONS = new Set(['0:00', '/', '100%']);

/** The composed empty-state hint is asserted by its own composition test
 * (three catalog parts around the highlighted button name), so it is not a
 * single catalog value. */
const COMPOSED_HINT = 'Select Open File to choose a local media file';

function decodeEntities(text) {
  return text
    .replace(/&mdash;/g, '—')
    .replace(/&ndash;/g, '–')
    .replace(/&hellip;/g, '…')
    .replace(/&/g, '&')
    .replace(/</g, '<')
    .replace(/>/g, '>')
    .replace(/"/g, '"');
}

/** Every visible label shipped in index.html: aria-label/title attributes,
 * the document title and every element's text (comments stripped). The
 * empty-state hint is reduced to its ONE composed sentence. */
function visibleHtmlLabels(html) {
  const stripped = html
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/<script[\s\S]*?<\/script>/g, '')
    .replace(/<style[\s\S]*?<\/style>/g, '')
    .replace(
      /<p class="empty-hint">([\s\S]*?)<\/p>/,
      (_, inner) => `\n${decodeEntities(inner.replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ').trim()}\n`
    );
  const labels = new Set();
  for (const m of stripped.matchAll(/(?:aria-label|title)="([^"]*)"/g)) {
    labels.add(decodeEntities(m[1]));
  }
  const title = /<title>([^<]*)<\/title>/.exec(stripped);
  if (title) labels.add(decodeEntities(title[1]));
  const text = stripped.replace(/<[^>]+>/g, '\n');
  for (const line of text.split('\n')) {
    const value = decodeEntities(line).trim();
    if (value) labels.add(value);
  }
  return labels;
}

/** Keys the shipped source reads through direct translate() calls. */
function callKeys(source) {
  const keys = new Set();
  for (const m of source.matchAll(/\btranslate(?:WithParams)?\(\s*'([^']+)'/g)) keys.add(m[1]);
  return keys;
}

/** Keys the shipped source reads through the static label tables: every
 * dotted key of a STATIC_LABELS / STATIC_OPTION_LABELS row (the generic
 * applyStaticLabels() loop feeds those keys to translate()). Element names
 * and attribute names carry no dot and are not keys. */
function tableKeys(source) {
  const keys = new Set();
  for (const row of source.matchAll(/\n\s*\[[^\]\n]*\]/g)) {
    for (const m of row[0].matchAll(/'([^']+)'/g)) {
      if (m[1].includes('.')) keys.add(m[1]);
    }
  }
  return keys;
}

/** Every static key the shipped app.js reads through the catalog. */
function staticCallKeys(source) {
  return new Set([...callKeys(source), ...tableKeys(source)]);
}

describe('bounded catalog shape (ai.languages)', () => {
  test('the catalog is bounded to exactly en/tr/de, frozen', () => {
    assert.deepEqual([...UI_LANGUAGE_CODES], ['en', 'tr', 'de']);
    assert.ok(Object.isFrozen(UI_LANGUAGE_CODES));
    assert.equal(UiLanguage.EN, 'en');
    assert.equal(UiLanguage.TR, 'tr');
    assert.equal(UiLanguage.DE, 'de');
  });

  test('the shipped key list is non-trivial and stable', () => {
    assert.ok(catalogKeys.size >= 140, `expected a full shipped string map, got ${catalogKeys.size}`);
    assert.ok(catalogKeys.has('action.openFile'));
    assert.ok(catalogKeys.has('status.translation.analyzing'));
  });

  test('every language ships the SAME key set', () => {
    for (const code of UI_LANGUAGE_CODES) {
      for (const key of catalogKeys) {
        const value = translate(key, code);
        assert.equal(typeof value, 'string', `${code}:${key} must be a string`);
        assert.ok(value.trim().length > 0, `${code}:${key} must not be empty`);
        // A key that is missing in a language degrades to English; that must
        // never happen for a SHIPPED key (the English baseline differs from
        // every translated value except the stated entries).
        const mayMatchEnglish = SAME_IN_ALL_LANGUAGES.has(key)
          || (code === 'de' && COGNATE_IN_DE.has(key));
        assert.ok(
          code === 'en' || mayMatchEnglish || value !== translate(key, 'en'),
          `${code}:${key} must be translated, not the English fallback`
        );
      }
    }
  });

  test('no fake translation: tr/de differ from en except the stated entries', () => {
    for (const key of catalogKeys) {
      const en = translate(key, 'en');
      const tr = translate(key, 'tr');
      const de = translate(key, 'de');
      if (SAME_IN_ALL_LANGUAGES.has(key)) {
        // Stated identical: a self-name, a compact token or a raw-status echo.
        assert.equal(tr, en, `${key} is a stated identical entry`);
        assert.equal(de, en, `${key} is a stated identical entry`);
        continue;
      }
      // Turkish is checked for EVERY other key: no untranslated copy is ever
      // allowed there. German may only coincide where the German word IS the
      // English one (stated cognates).
      assert.notEqual(tr, en, `tr:${key} must be a real translation`);
      if (COGNATE_IN_DE.has(key)) {
        assert.equal(de, en, `${key} is a stated German cognate`);
      } else {
        assert.notEqual(de, en, `de:${key} must be a real translation`);
      }
    }
  });
});

describe('translate() honest resolution', () => {
  test('returns the exact shipped string per language', () => {
    assert.equal(translate('action.openFile', 'en'), 'Open File');
    assert.equal(translate('action.openFile', 'tr'), 'Dosya Aç');
    assert.equal(translate('action.openFile', 'de'), 'Datei öffnen');
    assert.equal(translate('status.fullfile.cancelled', 'de'), 'Gesamtdatei: Abgebrochen');
  });

  test('an unknown key returns the key itself, never a fabricated label', () => {
    assert.equal(translate('no.such.key', 'tr'), 'no.such.key');
    assert.equal(translate('no.such.key', 'en'), 'no.such.key');
  });

  test('an unknown LANGUAGE degrades to the English shipped label (stated)', () => {
    // Honest English-only: no half-translated string is ever invented.
    assert.equal(translate('caption.legend', 'fr'), 'Captions');
    assert.equal(translate('caption.legend', undefined), 'Captions');
    assert.equal(translate('caption.legend', ''), 'Captions');
  });
});

describe('translateWithParams() substitution', () => {
  test('replaces every known placeholder', () => {
    assert.equal(
      translateWithParams('translation.btn.start', 'de', { pair: 'EN → DE' }),
      'EN → DE übersetzen'
    );
    assert.equal(
      translateWithParams('subtitle.loaded', 'tr', { name: 'a.srt', count: 3 }),
      'a.srt: 3 altyazı cue\'u yüklendi'
    );
    assert.equal(
      translateWithParams('status.translation.error', 'de', { pair: 'EN → DE', error: 'x' }),
      'Übersetzung (EN → DE): Fehler: x'
    );
  });

  test('an unresolved placeholder stays visible, never blanked', () => {
    assert.equal(translateWithParams('translation.btn.start', 'en', {}), 'Start {pair}');
    assert.equal(translateWithParams('translation.btn.start', 'en', null), 'Start {pair}');
  });
});

describe('setUiLanguage() bounded, session-only selection', () => {
  test('the default language is English (the shipped label language)', () => {
    resetState();
    assert.equal(getState().ui.language, 'en');
  });

  test('accepts exactly the three shipped codes', () => {
    resetState();
    assert.equal(setUiLanguage('tr'), true);
    assert.equal(getState().ui.language, 'tr');
    assert.equal(setUiLanguage('de'), true);
    assert.equal(getState().ui.language, 'de');
    assert.equal(setUiLanguage('en'), true);
    assert.equal(getState().ui.language, 'en');
  });

  test('refuses everything else and keeps the current language', () => {
    for (const bad of ['fr', 'EN', 'Tr', 'en ', '', null, undefined, 7, {}, []]) {
      assert.equal(setUiLanguage(bad), false, `must refuse ${JSON.stringify(bad)}`);
      assert.equal(getState().ui.language, 'en');
    }
    setUiLanguage('de');
    for (const bad of ['fr', null, 'german']) {
      assert.equal(setUiLanguage(bad), false);
      assert.equal(getState().ui.language, 'de', 'a refused code changes nothing');
    }
    setUiLanguage('en');
  });

  test('the choice is session-only: no storage API is touched anywhere', () => {
    for (const [name, source] of [['state.js', stateSource], ['app.js', appSource]]) {
      assert.doesNotMatch(source, /localStorage/, `${name} must not use localStorage`);
      assert.doesNotMatch(source, /sessionStorage/, `${name} must not use sessionStorage`);
      assert.doesNotMatch(source, /indexedDB/, `${name} must not use indexedDB`);
      assert.doesNotMatch(source, /document\.cookie/, `${name} must not write cookies`);
    }
  });

  test('the state module stays pure: no file or HOME access', () => {
    assert.doesNotMatch(stateSource, /from 'node:fs'|require\('fs'\)|writeFile|readFileSync/);
  });
});

describe('functional label flow through the shipped state module', () => {
  test('the audio-track fallback label follows the current language', () => {
    resetState();
    setAudioTracks([{ id: 'element:0', label: '', language: '' }]);
    assert.equal(getState().audio.tracks[0].label, 'Audio 1');
    setUiLanguage('tr');
    setAudioTracks([{ id: 'element:1', label: '' }]);
    assert.equal(getState().audio.tracks[0].label, 'Ses 2');
    setUiLanguage('de');
    setAudioTracks([{ id: 'element:0', label: '' }]);
    assert.equal(getState().audio.tracks[0].label, 'Ton 1');
    setUiLanguage('en');
  });

  test('the mode errors are read from the catalog too', () => {
    resetState();
    assert.throws(() => setMode('tv'), /Mode tv not implemented in this prototype/);
    assert.throws(() => setMode('nope'), /Invalid mode: nope/);
    setUiLanguage('de');
    assert.throws(() => setMode('tv'), /Modus tv ist in diesem Prototyp nicht implementiert/);
    setUiLanguage('en');
  });

  test('every PlaybackState and RENDERED AnalysisState has a catalog label', () => {
    // AnalysisState.IDLE is never rendered (the status element stays hidden),
    // so the catalog carries no label for it — the shipped HTML/Render never
    // shows it. Every other state is a real label in all three languages.
    const renderedAnalysis = Object.values(AnalysisState).filter((v) => v !== AnalysisState.IDLE);
    for (const code of UI_LANGUAGE_CODES) {
      for (const value of Object.values(PlaybackState)) {
        const label = translate(`playback.${value}`, code);
        assert.ok(!label.startsWith('playback.'), `playback.${value} missing in ${code}`);
        assert.ok(label.trim().length > 0);
      }
      for (const value of renderedAnalysis) {
        const label = translate(`status.analysis.${value}`, code);
        assert.ok(!label.startsWith('status.analysis.'), `status.analysis.${value} missing in ${code}`);
        assert.ok(label.trim().length > 0);
      }
    }
  });
});

describe('index.html coverage — every shipped label passes through the map', () => {
  const labels = visibleHtmlLabels(htmlSource);
  const enValues = new Set([...catalogKeys].map((key) => translate(key, 'en')));

  test('the extractor finds the shipped labels', () => {
    assert.ok(labels.has('Open File'));
    assert.ok(labels.has('No media loaded'));
    assert.ok(labels.has('Buffering…'));
    assert.ok(labels.has('Primary navigation'));
    assert.ok(labels.has('Optional configured-media ASR and offline translation require explicitly configured workers — TV, Radio and native codecs: not implemented in this prototype'));
  });

  test('EVERY visible label is a shipped English catalog value', () => {
    const untranslated = [...labels].filter(
      (label) => !enValues.has(label)
        && !DYNAMIC_VALUE_EXCEPTIONS.has(label)
        && label !== COMPOSED_HINT
    );
    assert.deepEqual(untranslated, [], 'every index.html label must exist in the en catalog');
  });

  test('the empty-state hint is the composed catalog sentence in each language', () => {
    const hint = visibleHtmlLabels(htmlSource);
    const composed = [...hint].find((l) => l.startsWith('Select '));
    assert.equal(composed, COMPOSED_HINT);
    // The real assertion: each language composes its OWN sentence from its
    // OWN parts, and the highlighted name is that language's button label.
    const compose = (code) =>
      translate('empty.hint.pre', code) + translate('action.openFile', code) + translate('empty.hint.post', code);
    assert.equal(compose('en'), composed);
    assert.equal(compose('de'), 'Wählen Sie Datei öffnen, um eine lokale Mediendatei auszuwählen');
    assert.equal(compose('tr'), 'Yerel bir medya dosyası seçmek için Dosya Aç düğmesine tıklayın');
  });

  test('the language selector ships exactly the bounded options with endonyms', () => {
    const matches = htmlSource.match(/id="language-select"/g) || [];
    assert.equal(matches.length, 1, 'exactly one #language-select');
    const block = /<select id="language-select"[\s\S]*?<\/select>/.exec(htmlSource);
    assert.ok(block, 'the language select must exist');
    const options = [...block[0].matchAll(/<option value="([^"]*)">([^<]*)<\/option>/g)]
      .map((m) => ({ value: m[1], label: m[2] }));
    assert.equal(options.length, 3, 'exactly the three shipped languages are offered');
    assert.deepEqual(options.map((o) => o.value), ['en', 'tr', 'de']);
    for (const option of options) {
      assert.equal(option.label, translate(`language.option.${option.value}`, 'en'));
    }
  });
});

describe('app.js wiring — the shipped code reads every label from the catalog', () => {
  test('the selector is bound and its change goes through setUiLanguage', () => {
    assert.match(appSource, /languageSelect: document\.getElementById\('language-select'\)/);
    assert.match(appSource, /elements\.languageSelect\.addEventListener\('change', handleLanguageChange\);/);
    assert.match(appSource, /const accepted = setUiLanguage\(e\.target\.value\);/);
  });

  test('applyLanguage states the honest current language (html[lang] + title)', () => {
    assert.match(appSource, /function applyLanguage\(language\) \{/);
    assert.match(appSource, /document\.documentElement\.lang = language;/);
    assert.match(appSource, /document\.title = translate\('doc\.title', language\);/);
    // A refused code snaps the selector back instead of claiming a language.
    assert.match(appSource, /elements\.languageSelect\.value = currentLanguage\(\);/);
  });

  test('the language is applied before the first render, and re-applied on change', () => {
    assert.match(appSource, /applyLanguage\(getState\(\)\.ui\.language\);\s*\n\s*render\(getState\(\)\);/);
    assert.match(appSource, /if \(accepted\) \{[\s\S]*?applyLanguage\(currentLanguage\(\)\);[\s\S]*?render\(getState\(\)\);/);
  });

  test('every static label target and static option is a catalog read', () => {
    for (const key of callKeys(appSource)) {
      if (key.endsWith('.')) {
        // A dynamically composed key family (e.g. 'playback.' + the state):
        // assert the shipped lookup passes the family prefix plus the value.
        assert.match(appSource, new RegExp(`translate\\('${key.replace('.', '\\.')}' \\+`),
          `app.js must compose ${key}* from the catalog`);
        continue;
      }
      assert.ok(catalogKeys.has(key), `app.js reads ${key} through the catalog; it must exist`);
    }
    for (const key of tableKeys(appSource)) {
      assert.ok(catalogKeys.has(key), `the shipped label tables read ${key}; it must exist`);
    }
    assert.match(appSource, /function applyStaticLabels\(\) \{/);
    assert.match(appSource, /function setOptionLabel\(select, value, key\) \{/);
    assert.match(appSource, /el\.textContent = value;/);
    assert.match(appSource, /el\.setAttribute\(attr, value\);/);
    assert.match(appSource, /option\.textContent = translate\(key, currentLanguage\(\)\);/);
  });

  test('every catalog key is USED by the shipped code (no dead keys)', () => {
    const used = new Set([
      ...staticCallKeys(appSource),
      ...staticCallKeys(stateSource)
    ]);
    // Dynamically composed families (state enum values), asserted functionally
    // in the "functional label flow" suite above.
    const dynamicPrefixes = ['playback.', 'status.analysis.'];
    const unused = [...catalogKeys].filter(
      (key) => !used.has(key) && !dynamicPrefixes.some((prefix) => key.startsWith(prefix))
    );
    assert.deepEqual(unused, [], 'every shipped key must be read by the shipped code');
  });

  test('the dynamic enum lookups are the bounded catalog reads', () => {
    assert.match(appSource, /translate\('playback\.' \+ state\.playback, currentLanguage\(\)\)/);
    assert.match(appSource, /translate\('status\.analysis\.' \+ state\.analysis, currentLanguage\(\)\)/);
  });
});

describe('boundaries — no autodetection, no autoplay, no network', () => {
  test('navigator.language is never read (no autodetection)', () => {
    assert.doesNotMatch(appSource, /navigator\.language/);
    assert.doesNotMatch(appSource, /navigator\.languages/);
    assert.doesNotMatch(stateSource, /navigator\.language/);
    assert.doesNotMatch(stateSource, /navigator\.languages/);
  });

  test('no fetch, socket, postMessage or autoplay is introduced', () => {
    assert.doesNotMatch(appSource, /fetch\(|XMLHttpRequest|WebSocket|postMessage/);
    assert.doesNotMatch(htmlSource, /autoplay/);
  });

  test('the shipped header keeps every control (visibility-preserving)', () => {
    for (const id of [
      'open-file-btn', 'open-configured-btn', 'language-select',
      'audio-track', 'export-srt-btn', 'translation-btn', 'playlist-items'
    ]) {
      assert.match(htmlSource, new RegExp(`id="${id}"`), `${id} must stay in the shipped HTML`);
      assert.match(appSource, new RegExp(`getElementById\\('${id}'\\)`), `${id} must stay bound`);
    }
  });
});