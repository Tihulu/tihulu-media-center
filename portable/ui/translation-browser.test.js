import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { validateAnalysisResponse } from './analysis-client.js';

function response(text) {
  const identity = { media: '1', epoch: '1', revision: '0', generation: '2' };
  return {
    ok: true, available: true, enabled: true, status: 'ready', error: null,
    identity, coverage: null, cues: [], eof: false, control: null,
    translation: {
      configured: true, enabled: true, status: 'ready', error: null,
      source: 'en', target: 'tr', identity,
      cues: [{ cue_id: '1', start_ms: '0', end_ms: '4000', text }]
    }
  };
}

test('translation validation works without the Node Buffer global', () => {
  const previous = globalThis.Buffer;
  try {
    globalThis.Buffer = undefined;
    assert.equal(validateAnalysisResponse(response('kırmızı')).translation.cues[0].text, 'kırmızı');
    assert.equal(validateAnalysisResponse(response('ş'.repeat(200))).ok, true);
    assert.throws(() => validateAnalysisResponse(response('ş'.repeat(201))));
  } finally {
    globalThis.Buffer = previous;
  }
});

test('null translation cues fail validation rather than property access', () => {
  const payload = response('red');
  payload.translation.cues = [null];
  assert.throws(() => validateAnalysisResponse(payload), /invalid_analysis_response/);
});

// Static composition regression only; visible styling is checked separately
// against the actual configured-media browser session.
test('loaded media enables Appearance without requiring a subtitle track', () => {
  const source = readFileSync(new URL('./app.js', import.meta.url), 'utf8');
  const handler = source.match(/function enableTransportControls\(enabled\) \{([\s\S]*?)\n\}/)?.[1];
  assert.ok(handler);
  assert.match(handler, /captionOptionsBtn\.disabled = !enabled/);
  assert.doesNotMatch(handler, /captionOptionsBtn\.disabled = true/);
});
