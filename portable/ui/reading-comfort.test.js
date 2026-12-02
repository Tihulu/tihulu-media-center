/**
 * Reading Comfort Tests — TIHULU Portable UI (captions.reading.comfort, CP79)
 *
 * The browser port of the frozen legacy comfort reading controls: the
 * existing FONT SIZE control is extended with a bounded size SCALE, and the
 * comfort options (weight, maximum text width, line spacing) are added
 * INSIDE the existing appearance panel — same pending/preview/cancel
 * semantics, same bounded state, same language catalog. The legacy native
 * path keeps comfort as a saved QSettings preference; the browser port has
 * no storage surface, so the option set is frozen and session-only.
 *
 * Browser-less: node:test + node:assert only. The registry contracts run
 * against the SHIPPED state.js module (imported, never a copy); the DOM
 * wiring is asserted against the shipped app.js/index.html sources
 * (comments stripped), exactly like the sibling wiring guards.
 */

import { test, describe, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import {
  getState,
  resetState,
  loadMediaPaused,
  unloadMedia,
  updatePendingCaptionAppearance,
  applyCaptionAppearance,
  resetCaptionAppearance,
  captionComfortStyleValues,
  toggleCaptionOptions,
  setUiLanguage,
  translate,
  CaptionBacking,
  CaptionPosition,
  CaptionWeight,
  CaptionLineSpacing,
  CAPTION_WEIGHTS,
  CAPTION_LINE_SPACINGS,
  CAPTION_LINE_SPACING_VALUES,
  CAPTION_BACKINGS,
  CAPTION_POSITIONS,
  CAPTION_SIZE_SCALE_STEPS,
  CAPTION_MIN_SIZE,
  CAPTION_MAX_SIZE,
  CAPTION_MIN_MAX_WIDTH,
  CAPTION_MAX_MAX_WIDTH
} from './state.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const appSource = readFileSync(join(HERE, 'app.js'), 'utf8');
const htmlSource = readFileSync(join(HERE, 'index.html'), 'utf8');
const stateSource = readFileSync(join(HERE, 'state.js'), 'utf8');

/** Remove comments so wiring assertions never match prose. */
function stripComments(source) {
  return source.replace(/\/\*[\s\S]*?\*\//g, ' ').replace(/(^|\s)\/\/[^\n]*/g, '$1');
}
const app = stripComments(appSource);
const html = htmlSource.replace(/<!--[\s\S]*?-->/g, '');

// Mock File + URL for the state loaders, the pattern state.test.js uses.
class MockFile {
  constructor(name, type = 'video/mp4', size = 1000) {
    this.name = name;
    this.type = type;
    this.size = size;
  }
}

const mockBlobUrls = new Map();
global.URL = {
  createObjectURL: (file) => {
    const url = `blob:mock/${file.name}`;
    mockBlobUrls.set(url, file);
    return url;
  },
  revokeObjectURL: (url) => {
    mockBlobUrls.delete(url);
  }
};

const defaultAppearance = () => ({
  size: 100,
  color: '#ffffff',
  backing: CaptionBacking.NONE,
  position: CaptionPosition.BOTTOM,
  weight: CaptionWeight.NORMAL,
  maxWidth: CAPTION_MAX_MAX_WIDTH,
  lineSpacing: CaptionLineSpacing.NORMAL
});

describe('reading comfort registry — the shipped bounded options', () => {
  beforeEach(() => {
    resetState();
    mockBlobUrls.clear();
  });

  test('the comfort keys ship in BOTH the applied and the pending snapshot', () => {
    const state = getState();
    const shippedKeys = ['weight', 'maxWidth', 'lineSpacing'];
    for (const key of shippedKeys) {
      assert.ok(key in state.captions.appearance, `applied appearance must ship ${key}`);
      assert.ok(key in state.pendingCaptionAppearance, `pending appearance must ship ${key}`);
    }
    // The four CP50 keys keep their place, value and order-adjacent identity.
    assert.equal(state.captions.appearance.size, 100);
    assert.equal(state.captions.appearance.color, '#ffffff');
    assert.equal(state.captions.appearance.backing, CaptionBacking.NONE);
    assert.equal(state.captions.appearance.position, CaptionPosition.BOTTOM);
  });

  test('the defaults keep the shipped rendering unchanged', () => {
    const appearance = getState().captions.appearance;
    assert.equal(appearance.weight, 'normal');
    assert.equal(appearance.maxWidth, 100);
    assert.equal(appearance.lineSpacing, 'normal');
    // The default comfort options resolve to NO inline CSS at all.
    assert.deepEqual(captionComfortStyleValues(appearance), {
      fontWeight: '',
      maxWidth: '',
      lineHeight: ''
    });
  });

  test('the option lists and bounds are frozen and mutually consistent', () => {
    assert.ok(Object.isFrozen(CAPTION_WEIGHTS));
    assert.ok(Object.isFrozen(CAPTION_LINE_SPACINGS));
    assert.ok(Object.isFrozen(CAPTION_SIZE_SCALE_STEPS));
    assert.ok(Object.isFrozen(CAPTION_LINE_SPACING_VALUES));
    assert.deepEqual([...CAPTION_WEIGHTS], ['normal', 'bold']);
    assert.deepEqual([...CAPTION_LINE_SPACINGS], ['normal', 'relaxed', 'loose']);
    // Every named size scale step is a legal position of the shipped slider.
    for (const step of CAPTION_SIZE_SCALE_STEPS) {
      assert.ok(step >= CAPTION_MIN_SIZE && step <= CAPTION_MAX_SIZE, `${step} inside the slider bounds`);
      assert.equal((step - CAPTION_MIN_SIZE) % 10, 0, `${step} on the shipped step grid`);
    }
    assert.ok(CAPTION_MIN_MAX_WIDTH < CAPTION_MAX_MAX_WIDTH);
    // The shipped backing/position lists stay the CP50 values.
    assert.deepEqual([...CAPTION_BACKINGS], ['none', 'shadow', 'box']);
    assert.deepEqual([...CAPTION_POSITIONS], ['bottom', 'top', 'center']);
  });

  test('resetState restores the shipped defaults, session-only', () => {
    updatePendingCaptionAppearance({ weight: 'bold', maxWidth: 60, lineSpacing: 'loose' });
    applyCaptionAppearance();
    resetState();
    assert.deepEqual(getState().captions.appearance, defaultAppearance());
    assert.deepEqual(getState().pendingCaptionAppearance, defaultAppearance());
  });
});

describe('bounds — an invalid value is safe', () => {
  beforeEach(() => {
    resetState();
    mockBlobUrls.clear();
  });

  test('an unknown weight option is dropped, the shipped value stays', () => {
    for (const bad of ['heavy', 'BOLD', '', null, undefined, 7, {}, []]) {
      updatePendingCaptionAppearance({ weight: bad });
      assert.equal(getState().pendingCaptionAppearance.weight, 'normal', `must refuse ${JSON.stringify(bad)}`);
    }
  });

  test('a valid weight option is accepted', () => {
    updatePendingCaptionAppearance({ weight: 'bold' });
    assert.equal(getState().pendingCaptionAppearance.weight, 'bold');
    updatePendingCaptionAppearance({ weight: 'normal' });
    assert.equal(getState().pendingCaptionAppearance.weight, 'normal');
  });

  test('a maximum-width number is clamped into its published bounds', () => {
    updatePendingCaptionAppearance({ maxWidth: 10 });
    assert.equal(getState().pendingCaptionAppearance.maxWidth, CAPTION_MIN_MAX_WIDTH);
    updatePendingCaptionAppearance({ maxWidth: 500 });
    assert.equal(getState().pendingCaptionAppearance.maxWidth, CAPTION_MAX_MAX_WIDTH);
    updatePendingCaptionAppearance({ maxWidth: 72.6 });
    assert.equal(getState().pendingCaptionAppearance.maxWidth, 73);
  });

  test('a non-finite maximum width is dropped, the previous value stays', () => {
    updatePendingCaptionAppearance({ maxWidth: 60 });
    for (const bad of ['60', null, undefined, {}, [], NaN, Infinity]) {
      updatePendingCaptionAppearance({ maxWidth: bad });
      assert.equal(getState().pendingCaptionAppearance.maxWidth, 60, `must refuse ${JSON.stringify(bad)}`);
    }
  });

  test('an unknown line-spacing option is dropped', () => {
    for (const bad of ['wide', 'compact', '', null, 3]) {
      updatePendingCaptionAppearance({ lineSpacing: bad });
      assert.equal(getState().pendingCaptionAppearance.lineSpacing, 'normal', `must refuse ${JSON.stringify(bad)}`);
    }
  });

  test('the shipped FONT SIZE key is bounded too', () => {
    updatePendingCaptionAppearance({ size: 999 });
    assert.equal(getState().pendingCaptionAppearance.size, CAPTION_MAX_SIZE);
    updatePendingCaptionAppearance({ size: -5 });
    assert.equal(getState().pendingCaptionAppearance.size, CAPTION_MIN_SIZE);
    updatePendingCaptionAppearance({ size: 'huge' });
    assert.equal(getState().pendingCaptionAppearance.size, CAPTION_MIN_SIZE);
    updatePendingCaptionAppearance({ size: NaN });
    assert.equal(getState().pendingCaptionAppearance.size, CAPTION_MIN_SIZE);
  });

  test('an unknown key never grows a fabricated comfort option', () => {
    updatePendingCaptionAppearance({ fontSize: 150, 'weight ': 'bold', bold: true });
    const pending = getState().pendingCaptionAppearance;
    assert.deepEqual(Object.keys(pending).sort(), Object.keys(defaultAppearance()).sort());
    assert.equal(pending.weight, 'normal');
  });

  test('the shipped CP50 values still pass through unchanged', () => {
    updatePendingCaptionAppearance({
      size: 150,
      color: '#ff0000',
      backing: CaptionBacking.BOX,
      position: CaptionPosition.TOP
    });
    const pending = getState().pendingCaptionAppearance;
    assert.equal(pending.size, 150);
    assert.equal(pending.color, '#ff0000');
    assert.equal(pending.backing, 'box');
    assert.equal(pending.position, 'top');
    // An outside-frozen-list enum value is dropped instead of stored.
    updatePendingCaptionAppearance({ backing: 'gradient', position: 'middle' });
    assert.equal(getState().pendingCaptionAppearance.backing, 'box');
    assert.equal(getState().pendingCaptionAppearance.position, 'top');
  });

  test('a non-object argument changes nothing and never throws', () => {
    for (const bad of [null, undefined, 42, 'appearance', []]) {
      assert.doesNotThrow(() => updatePendingCaptionAppearance(bad));
      assert.deepEqual(getState().pendingCaptionAppearance, defaultAppearance());
    }
  });

  test('after a batch of invalid writes every snapshot value stays bounded', () => {
    const invalidBatch = [
      { weight: 'heavy' }, { maxWidth: -99 }, { maxWidth: 999 }, { lineSpacing: 'double' },
      { size: 1e6 }, { color: 5 }, { backing: 'blur' }, { nope: true }
    ];
    for (const change of invalidBatch) updatePendingCaptionAppearance(change);
    for (const snapshot of [getState().pendingCaptionAppearance, getState().captions.appearance]) {
      assert.ok(snapshot.size >= CAPTION_MIN_SIZE && snapshot.size <= CAPTION_MAX_SIZE);
      assert.ok(snapshot.maxWidth >= CAPTION_MIN_MAX_WIDTH && snapshot.maxWidth <= CAPTION_MAX_MAX_WIDTH);
      assert.ok(CAPTION_WEIGHTS.includes(snapshot.weight));
      assert.ok(CAPTION_LINE_SPACINGS.includes(snapshot.lineSpacing));
      assert.ok(CAPTION_BACKINGS.includes(snapshot.backing));
      assert.ok(CAPTION_POSITIONS.includes(snapshot.position));
      assert.equal(typeof snapshot.color, 'string');
    }
  });
});

describe('cancel reverts — the panel-close semantics', () => {
  beforeEach(() => {
    resetState();
    mockBlobUrls.clear();
  });

  test('a cancel restores the applied appearance for every key', () => {
    updatePendingCaptionAppearance({
      weight: 'bold',
      maxWidth: 60,
      lineSpacing: 'loose',
      size: 150
    });
    assert.equal(getState().pendingCaptionAppearance.weight, 'bold');
    resetCaptionAppearance();
    assert.deepEqual(getState().pendingCaptionAppearance, getState().captions.appearance);
    assert.deepEqual(getState().pendingCaptionAppearance, defaultAppearance());
  });

  test('a cancel never writes into the applied appearance', () => {
    updatePendingCaptionAppearance({ weight: 'bold', maxWidth: 55 });
    applyCaptionAppearance();
    const applied = getState().captions.appearance;
    updatePendingCaptionAppearance({ weight: 'normal', maxWidth: 80, lineSpacing: 'relaxed' });
    resetCaptionAppearance();
    assert.deepEqual(getState().captions.appearance, applied);
    assert.equal(getState().captions.appearance.weight, 'bold');
    assert.equal(getState().captions.appearance.maxWidth, 55);
    assert.equal(getState().captions.appearance.lineSpacing, 'normal');
  });

  test('an explicit apply moves every comfort key into the applied snapshot', () => {
    updatePendingCaptionAppearance({
      weight: 'bold',
      maxWidth: 45,
      lineSpacing: 'relaxed'
    });
    applyCaptionAppearance();
    const applied = getState().captions.appearance;
    assert.equal(applied.weight, 'bold');
    assert.equal(applied.maxWidth, 45);
    assert.equal(applied.lineSpacing, 'relaxed');
  });

  test('the applied comfort preferences survive a source load and unload', () => {
    updatePendingCaptionAppearance({ weight: 'bold', maxWidth: 40, lineSpacing: 'loose' });
    applyCaptionAppearance();
    loadMediaPaused(new MockFile('movie.mp4'));
    assert.equal(getState().captions.appearance.weight, 'bold');
    assert.equal(getState().captions.appearance.maxWidth, 40);
    unloadMedia();
    assert.equal(getState().captions.appearance.lineSpacing, 'loose');
  });

  test('app.js: closing the panel cancels (reset pending) and recomputes the preview', () => {
    assert.match(app, /const wasOpen = getState\(\)\.ui\.captionOptionsOpen;/);
    assert.match(app, /toggleCaptionOptions\(\);/);
    assert.match(
      app,
      /if \(wasOpen\) \{\s*resetCaptionAppearance\(\);\s*updateCaptionPreview\(\);\s*\}/
    );
  });

  test('app.js: the panel open state still owns which snapshot the overlays show', () => {
    assert.match(app, /const usePending = panelOpen;/);
    assert.match(app, /applyAppearanceToElement\(overlay, usePending \? pending : applied\);/);
  });
});

describe('appearance identity independence', () => {
  beforeEach(() => {
    resetState();
    mockBlobUrls.clear();
  });

  test('applying never aliases: a later pending edit leaves the applied object alone', () => {
    updatePendingCaptionAppearance({ weight: 'bold' });
    applyCaptionAppearance();
    updatePendingCaptionAppearance({ weight: 'normal', maxWidth: 70 });
    const state = getState();
    assert.equal(state.captions.appearance.weight, 'bold');
    assert.equal(state.pendingCaptionAppearance.weight, 'normal');
    assert.notEqual(state.captions.appearance, state.pendingCaptionAppearance);
  });

  test('getState() hands out clones: mutating a snapshot changes nothing', () => {
    updatePendingCaptionAppearance({ maxWidth: 60 });
    const snapshot = getState();
    snapshot.pendingCaptionAppearance.maxWidth = 100;
    snapshot.pendingCaptionAppearance.weight = 'bold';
    snapshot.captions.appearance.lineSpacing = 'loose';
    const fresh = getState();
    assert.equal(fresh.pendingCaptionAppearance.maxWidth, 60);
    assert.equal(fresh.pendingCaptionAppearance.weight, 'normal');
    assert.equal(fresh.captions.appearance.lineSpacing, 'normal');
  });

  test('a reset never shares the object with the applied appearance', () => {
    updatePendingCaptionAppearance({ weight: 'bold' });
    applyCaptionAppearance();
    resetCaptionAppearance();
    const pending = getState().pendingCaptionAppearance;
    const applied = getState().captions.appearance;
    assert.deepEqual(pending, applied);
    // Distinct objects: the next pending update cannot reach the applied one.
    updatePendingCaptionAppearance({ weight: 'normal' });
    assert.equal(getState().captions.appearance.weight, 'bold');
    assert.equal(getState().pendingCaptionAppearance.weight, 'normal');
  });

  test('the comfort keys are independent per snapshot, not one shared setting', () => {
    // Pending bold, applied regular at the same time — the panel pattern holds.
    updatePendingCaptionAppearance({ weight: 'bold' });
    assert.equal(getState().pendingCaptionAppearance.weight, 'bold');
    assert.equal(getState().captions.appearance.weight, 'normal');
    // The caption on/off switch and the comfort options never interact.
    toggleCaptionOptions();
    assert.equal(getState().ui.captionOptionsOpen, true);
    updatePendingCaptionAppearance({ lineSpacing: 'relaxed' });
    assert.equal(getState().captions.appearance.lineSpacing, 'normal');
    toggleCaptionOptions();
  });
});

describe('preview compute — bounded CSS values', () => {
  test('bold weight resolves to 700, regular to no inline CSS', () => {
    assert.equal(captionComfortStyleValues({ weight: 'bold' }).fontWeight, '700');
    assert.equal(captionComfortStyleValues({ weight: 'normal' }).fontWeight, '');
    assert.equal(captionComfortStyleValues({ weight: 'bogus' }).fontWeight, '');
  });

  test('a constraining maximum width resolves to a percentage, 100 to none', () => {
    assert.equal(captionComfortStyleValues({ maxWidth: 40 }).maxWidth, '40%');
    assert.equal(captionComfortStyleValues({ maxWidth: 65 }).maxWidth, '65%');
    assert.equal(captionComfortStyleValues({ maxWidth: 100 }).maxWidth, '');
    // The compute clamps as well: it never emits an unbounded width.
    assert.equal(captionComfortStyleValues({ maxWidth: -3 }).maxWidth, '40%');
    assert.equal(captionComfortStyleValues({ maxWidth: 1e9 }).maxWidth, '');
  });

  test('line spacing maps the three bounded options to line-height values', () => {
    assert.equal(captionComfortStyleValues({ lineSpacing: 'normal' }).lineHeight, '');
    assert.equal(captionComfortStyleValues({ lineSpacing: 'relaxed' }).lineHeight, '1.5');
    assert.equal(captionComfortStyleValues({ lineSpacing: 'loose' }).lineHeight, '2');
    assert.equal(captionComfortStyleValues({ lineSpacing: 'x' }).lineHeight, '');
    // The frozen map agrees with the resolver for every shipped option.
    for (const spacing of CAPTION_LINE_SPACINGS) {
      assert.equal(
        captionComfortStyleValues({ lineSpacing: spacing }).lineHeight,
        CAPTION_LINE_SPACING_VALUES[spacing]
      );
    }
  });

  test('a missing or invalid appearance resolves to the shipped defaults', () => {
    for (const bad of [null, undefined, 5, 'x', []]) {
      assert.deepEqual(captionComfortStyleValues(bad), {
        fontWeight: '',
        maxWidth: '',
        lineHeight: ''
      });
    }
  });
});

describe('shipped wiring — the size scale extends the FONT SIZE control', () => {
  test('index.html ships the comfort controls once, inside the appearance panel', () => {
    for (const id of [
      'caption-size-scale', 'caption-weight', 'caption-max-width', 'caption-max-width-value', 'caption-line-spacing'
    ]) {
      assert.equal((html.match(new RegExp(`id="${id}"`, 'g')) || []).length, 1, `${id} must ship once`);
      assert.match(app, new RegExp(`getElementById\\('${id}'\\)`));
    }
    // The size scale options are bounded steps of the shipped slider scale.
    const scaleBlock = /<select id="caption-size-scale"[\s\S]*?<\/select>/.exec(html);
    assert.ok(scaleBlock, 'the size scale select must exist');
    const options = [...scaleBlock[0].matchAll(/<option value="([^"]*)">([^<]*)<\/option>/g)]
      .map((m) => ({ value: m[1], label: m[2] }));
    assert.deepEqual(options.map((o) => o.value), ['50', '100', '150', '200']);
    assert.ok(options.every((o) => CAPTION_SIZE_SCALE_STEPS.includes(Number(o.value))));
    for (const option of options) {
      assert.equal(option.label, translate(`options.sizeScale.${
        { '50': 'small', '100': 'default', '150': 'large', '200': 'xlarge' }[option.value]
      }`, 'en'));
    }
    // The max-width slider ships the bounded range with its value output.
    assert.match(html, /<input type="range" id="caption-max-width" min="40" max="100" value="100" step="5"/);
    assert.match(html, /<output id="caption-max-width-value" for="caption-max-width">100%<\/output>/);
    // The comfort rows stay inside the EXISTING appearance fieldset pattern.
    const fieldset = /<fieldset class="appearance-fieldset">[\s\S]*?<\/fieldset>/.exec(html);
    assert.ok(fieldset, 'the appearance fieldset must exist');
    assert.ok(fieldset[0].includes('id="caption-size-scale"'));
    assert.ok(fieldset[0].includes('id="caption-weight"'));
    assert.ok(fieldset[0].includes('id="caption-max-width"'));
    assert.ok(fieldset[0].includes('id="caption-line-spacing"'));
  });

  test('the shipped FONT SIZE slider is untouched', () => {
    assert.match(html, /<input type="range" id="caption-size" min="50" max="200" value="100" step="10"/);
    assert.match(app, /elements\.captionSize\.addEventListener\('input'/);
    assert.match(app, /elements\.captionSizeValue\.textContent = `\$\{value\}%`;/);
  });

  test('every comfort control is bound and writes the pending snapshot', () => {
    assert.match(app, /elements\.captionSizeScale\.addEventListener\('change'/);
    assert.match(app, /elements\.captionWeight\.addEventListener\('change'/);
    assert.match(app, /elements\.captionMaxWidth\.addEventListener\('input'/);
    assert.match(app, /elements\.captionLineSpacing\.addEventListener\('change'/);
  });

  test('the size scale writes the SAME bounded size key as the slider', () => {
    assert.match(app, /updatePendingCaptionAppearance\(\{ size: Number\(e\.target\.value\) \}\);/);
    assert.match(app, /updatePendingCaptionAppearance\(\{ weight: e\.target\.value \}\);/);
    assert.match(app, /updatePendingCaptionAppearance\(\{ maxWidth: value \}\);/);
    assert.match(app, /updatePendingCaptionAppearance\(\{ lineSpacing: e\.target\.value \}\);/);
  });

  test('every comfort handler recomputes the pending preview', () => {
    const handlerBlock = app.slice(
      app.indexOf('elements.captionSizeScale.addEventListener'),
      app.indexOf("addEventListener('keydown', handleKeydown)")
    );
    assert.ok(handlerBlock.includes('elements.captionLineSpacing'), 'the block must reach the last comfort handler');
    assert.equal((handlerBlock.match(/updateCaptionPreview\(\)/g) || []).length, 4,
      'each of the four comfort handlers must recompute the preview exactly once');
  });

  test('render() mirrors the pending comfort values back into the controls', () => {
    assert.match(app, /elements\.captionSizeScale\.value = String\(state\.pendingCaptionAppearance\.size\);/);
    assert.match(app, /elements\.captionWeight\.value = state\.pendingCaptionAppearance\.weight;/);
    assert.match(app, /elements\.captionMaxWidth\.value = state\.pendingCaptionAppearance\.maxWidth;/);
    assert.match(app, /elements\.captionMaxWidthValue\.textContent = `\$\{state\.pendingCaptionAppearance\.maxWidth\}%`;/);
    assert.match(app, /elements\.captionLineSpacing\.value = state\.pendingCaptionAppearance\.lineSpacing;/);
  });

  test('the preview compute is shared by every caption surface', () => {
    assert.match(app, /const comfort = captionComfortStyleValues\(appearance\);/);
    assert.match(app, /element\.style\.fontWeight = comfort\.fontWeight;/);
    assert.match(app, /element\.style\.maxWidth = comfort\.maxWidth;/);
    assert.match(app, /element\.style\.lineHeight = comfort\.lineHeight;/);
    for (const surface of ['preview', 'overlay', 'translatedOverlay', 'externalOverlay']) {
      assert.match(app, new RegExp(`applyAppearanceToElement\\(${surface},`), `${surface} uses the same compute`);
    }
  });

  test('every new option label is a static catalog read', () => {
    for (const row of [
      "['captionSizeScale', '50', 'options.sizeScale.small'],",
      "['captionSizeScale', '100', 'options.sizeScale.default'],",
      "['captionSizeScale', '150', 'options.sizeScale.large'],",
      "['captionSizeScale', '200', 'options.sizeScale.xlarge'],",
      "['captionWeight', 'normal', 'options.weight.normal'],",
      "['captionWeight', 'bold', 'options.weight.bold'],",
      "['captionLineSpacing', 'normal', 'options.lineSpacing.normal'],",
      "['captionLineSpacing', 'relaxed', 'options.lineSpacing.relaxed'],",
      "['captionLineSpacing', 'loose', 'options.lineSpacing.loose'],"
    ]) {
      assert.ok(appSource.includes(row), `STATIC_OPTION_LABELS must ship ${row}`);
    }
    for (const row of [
      "['sizeScaleLabel', 'options.sizeScale'],",
      "['weightLabel', 'options.weight'],",
      "['maxWidthLabel', 'options.maxWidth'],",
      "['lineSpacingLabel', 'options.lineSpacing'],",
      "['captionSizeScale', 'options.sizeScale.aria', 'aria-label'],",
      "['captionWeight', 'options.weight.aria', 'aria-label'],",
      "['captionMaxWidth', 'options.maxWidth.aria', 'aria-label'],",
      "['captionLineSpacing', 'options.lineSpacing.aria', 'aria-label'],"
    ]) {
      assert.ok(appSource.includes(row), `STATIC_LABELS must ship ${row}`);
    }
  });
});

describe('integration — language catalog labels and bounds labels', () => {
  test('every new label exists, non-empty, in all three shipped languages', () => {
    const labelKeys = [
      'options.sizeScale', 'options.sizeScale.aria',
      'options.sizeScale.small', 'options.sizeScale.default',
      'options.sizeScale.large', 'options.sizeScale.xlarge',
      'options.weight', 'options.weight.aria', 'options.weight.normal', 'options.weight.bold',
      'options.maxWidth', 'options.maxWidth.aria',
      'options.lineSpacing', 'options.lineSpacing.aria',
      'options.lineSpacing.normal', 'options.lineSpacing.relaxed', 'options.lineSpacing.loose'
    ];
    for (const code of ['en', 'tr', 'de']) {
      for (const key of labelKeys) {
        const value = translate(key, code);
        assert.equal(typeof value, 'string', `${code}:${key} must be a string`);
        assert.ok(value.trim().length > 0, `${code}:${key} must not be empty`);
        // No fake translation: a translated value is never the English one.
        if (code !== 'en') assert.notEqual(value, translate(key, 'en'), `${code}:${key} must be translated`);
      }
    }
  });

  test('the aria labels name the bounds of the comfort options', () => {
    // Bounds labels: the shipped pattern states the unit in the aria label.
    assert.equal(translate('options.sizeScale.aria', 'en'), 'Caption text size scale');
    assert.equal(translate('options.maxWidth.aria', 'en'), 'Caption maximum text width percentage');
    assert.equal(translate('options.lineSpacing.aria', 'en'), 'Caption line spacing');
    assert.match(html, /aria-label="Caption text size scale"/);
    assert.match(html, /aria-label="Caption maximum text width percentage"/);
    assert.match(html, /aria-label="Caption line spacing"/);
  });

  test('applying a language re-reads every comfort label (visibility-preserving)', () => {
    assert.match(app, /function applyStaticLabels\(\) \{/);
    assert.match(app, /function setOptionLabel\(select, value, key\) \{/);
    // The language choice is session-only and is never autodetected.
    setUiLanguage('tr');
    assert.equal(getState().ui.language, 'tr');
    assert.equal(translate('options.weight', 'tr'), 'Kalınlık');
    setUiLanguage('de');
    assert.equal(translate('options.lineSpacing.relaxed', 'de'), 'Entspannt');
    setUiLanguage('fr');               // outside the frozen list: refused
    assert.equal(getState().ui.language, 'de');
    setUiLanguage('en');
    assert.equal(translate('options.weight', 'en'), 'Weight');
  });
});

describe('boundaries — no autoplay, no fetch, no persistence', () => {
  test('the comfort handlers introduce no play(), fetch() or network call', () => {
    const block = appSource.slice(
      appSource.indexOf('elements.captionSizeScale.addEventListener'),
      appSource.indexOf('// Keyboard shortcuts')
    );
    assert.ok(block.includes('elements.captionLineSpacing'), 'the block must reach the last comfort handler');
    assert.doesNotMatch(block, /\.play\(|fetch\(|XMLHttpRequest|WebSocket|postMessage/);
  });

  test('no storage or file API is touched by the comfort feature', () => {
    for (const source of [app, stateSource]) {
      assert.doesNotMatch(source, /localStorage|sessionStorage|indexedDB|document\.cookie/);
    }
    assert.doesNotMatch(stateSource, /from 'node:fs'|readFileSync|writeFile/);
  });

  test('app.js keeps exactly one play() call site (the explicit transport toggle)', () => {
    const playSites = app.match(/videoPlayer\.play\(\)/g) || [];
    assert.equal(playSites.length, 1, 'no autoplay may be introduced');
  });

  test('the shipped appearance panel keeps its DEMO/PREVIEW notice', () => {
    assert.match(html, /DEMO \/ PREVIEW/);
    assert.match(html, /Preview only — does not affect processing settings/);
    assert.match(appSource, /\['optionsNotice', 'options\.notice'\]/);
  });
});