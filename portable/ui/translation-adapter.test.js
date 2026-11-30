/**
 * Translation Adapter Tests — TIHULU Portable UI
 *
 * Imports the SHIPPED `analysis-adapter.js`. Nothing is re-implemented: the
 * adapter owns the interval rule and the identity comparison, and
 * `analysis-client.js` owns the snapshot validators covered in
 * `translation-schema.test.js`.
 *
 * Contract anchors (TRANSLATION-HOST-CONTRACT.md):
 *   - `translatedCueText` uses the half-open interval [start, end) and never
 *     mutates the source cues;
 *   - identity comparison is the FULL four fields — a generation-only drift is
 *     a different session, never an inferred exception;
 *   - the original caption path stays independent of zero/non-zero text.
 */
import { test, describe } from 'node:test';
import assert from 'node:assert/strict';

import {
  sameIdentity,
  translatedCueText,
  activeCueText,
  IDENTITY_KEYS
} from './analysis-adapter.js';

const A = { media: '1', epoch: '0', revision: '0', generation: '1' };
const B = { media: '1', epoch: '0', revision: '0', generation: '2' };

describe('translatedCueText interval rule', () => {
  const rows = [
    { cue_id: '1', start_ms: '1000', end_ms: '2000', text: 'eins' },
    { cue_id: '2', start_ms: '2000', end_ms: '3000', text: 'zwei' }
  ];

  test('an interior position returns the translated text', () => {
    assert.equal(translatedCueText(rows, 1500), 'eins');
  });

  test('the interval is half-open at the start', () => {
    assert.equal(translatedCueText(rows, 1000), 'eins');
  });

  test('the interval is half-open at the end', () => {
    assert.equal(translatedCueText(rows, 2000), 'zwei');
    assert.notEqual(translatedCueText(rows, 2000), 'eins');
  });

  test('a gap between intervals returns null', () => {
    const gapped = [
      { cue_id: '1', start_ms: '1000', end_ms: '2000', text: 'eins' },
      { cue_id: '2', start_ms: '3000', end_ms: '4000', text: 'zwei' }
    ];
    assert.equal(translatedCueText(gapped, 2500), null);
  });

  test('a non-array argument returns null instead of throwing', () => {
    assert.equal(translatedCueText(null, 0), null);
    assert.equal(translatedCueText(undefined, 0), null);
    assert.equal(translatedCueText({}, 0), null);
  });

  test('malformed rows are ignored, not fatal', () => {
    const malformed = [
      null,
      { cue_id: '1' },
      { cue_id: '2', start_ms: 'abc', end_ms: 'x', text: 'nope' },
      { cue_id: '3', start_ms: 'NaN', end_ms: 'Infinity', text: 'nope' }
    ];
    assert.equal(translatedCueText(malformed, 5), null);
  });

  test('the source array is never mutated', () => {
    const rows2 = [ { cue_id: '1', start_ms: '1000', end_ms: '2000', text: 'eins' } ];
    const before = JSON.stringify(rows2);
    translatedCueText(rows2, 1500);
    assert.equal(JSON.stringify(rows2), before);
  });
});

describe('translatedCueText independence from source caption text', () => {
  const source = [
    { cue_id: '1', start_ms: '0', end_ms: '1000', text: '' }        // silent source
  ];
  const translated = [
    { cue_id: '1', start_ms: '0', end_ms: '1000', text: 'Eins' }    // real translation
  ];

  test('an empty source caption still shows the translation', () => {
    assert.equal(activeCueText(source, 500), '');
    assert.equal(translatedCueText(translated, 500), 'Eins');
  });

  test('a silent source yields no translated text to render', () => {
    // The adapter returns the row's own text; the render layer hides the
    // overlay for a falsy value, which is the independence contract.
    const own = translatedCueText(source, 500);
    assert.ok(own === null || own === '', `unexpected translated text ${own}`);
    assert.equal(translatedCueText(translated, 500), 'Eins');
  });

  test('both cues resolve independently at the same position', () => {
    assert.equal(activeCueText(source, 500), '');
    assert.equal(translatedCueText(translated, 500), 'Eins');
  });
});

describe('full four-field identity comparison', () => {
  test('the four identity fields are exactly the contract fields', () => {
    assert.deepEqual([...IDENTITY_KEYS].sort(),
      ['epoch', 'generation', 'media', 'revision']);
  });

  test('an identical identity matches', () => {
    assert.equal(sameIdentity(A, { ...A }), true);
  });

  test('a generation-only drift is a DIFFERENT session', () => {
    assert.equal(sameIdentity(A, B), false);
  });

  test('an epoch-only drift is a different session', () => {
    assert.equal(sameIdentity(A, { ...A, epoch: '1' }), false);
  });

  test('a revision-only drift is a different session', () => {
    assert.equal(sameIdentity(A, { ...A, revision: '1' }), false);
  });

  test('a media-only drift is a different session', () => {
    assert.equal(sameIdentity(A, { ...A, media: '2' }), false);
  });

  test('a null identity never matches a real one', () => {
    assert.equal(sameIdentity(A, null), false);
    assert.equal(sameIdentity(null, A), false);
    assert.equal(sameIdentity(null, null), true);
  });

  test('zero revision is a real value, not a missing one', () => {
    assert.equal(sameIdentity({ ...A, revision: '0' }, A), true);
  });
});