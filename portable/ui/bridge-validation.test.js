/**
 * Bridge Client Validation Tests
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { validatePositionMs, generateMediaId } from './bridge-client.js';

describe('Bridge Client - Validation', () => {
  test('validatePositionMs accepts valid integers', () => {
    assert.strictEqual(validatePositionMs(0), '0');
    assert.strictEqual(validatePositionMs(1000), '1000');
    assert.strictEqual(validatePositionMs(Number.MAX_SAFE_INTEGER), String(Number.MAX_SAFE_INTEGER));
  });

  test('validatePositionMs rejects invalid values', () => {
    assert.throws(() => validatePositionMs(-1), /Invalid position/);
    assert.throws(() => validatePositionMs(1.5), /Invalid position/);
    assert.throws(() => validatePositionMs(NaN), /Invalid position/);
    assert.throws(() => validatePositionMs(Infinity), /Invalid position/);
    assert.throws(() => validatePositionMs('1000'), /Invalid position/);
    assert.throws(() => validatePositionMs(Number.MAX_SAFE_INTEGER + 1), /Invalid position/);
  });

  test('generateMediaId increments as BigInt string', () => {
    const id1 = generateMediaId();
    const id2 = generateMediaId();
    const id3 = generateMediaId();
    assert.strictEqual(id2, String(BigInt(id1) + 1n));
    assert.strictEqual(id3, String(BigInt(id2) + 1n));
  });
});