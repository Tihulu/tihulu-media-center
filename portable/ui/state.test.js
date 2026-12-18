/**
 * State Module Tests — TIHULU Portable UI
 * Run with: node --test state.test.js
 */

import { test, describe, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import {
  getState,
  subscribe,
  setExternalMediaSource,
  setMode,
  setPlaybackState,
  setAnalysisState,
  loadMedia,
  unloadMedia,
  updateMediaTime,
  setMediaPaused,
  setMediaStopped,
  setMediaEnded,
  setMediaError,
  setCaptionEnabled,
  setCaptionTrack,
  setCaptionTracks,
  updatePendingCaptionAppearance,
  applyCaptionAppearance,
  resetCaptionAppearance,
  toggleCaptionOptions,
  setCaptionOptionsOpen,
  setReducedMotion,
  resetState,
  formatTime,
  parseTime,
  clampTime,
  getSeekPercentage,
  getTimeFromPercentage,
  PlaybackState,
  AnalysisState,
  MediaMode,
  CaptionBacking,
  CaptionPosition
} from './state.js';

// Mock File for testing
class MockFile {
  constructor(name, type = 'video/mp4', size = 1000) {
    this.name = name;
    this.type = type;
    this.size = size;
  }
}

// Mock URL.createObjectURL/revokeObjectURL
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

describe('State Module', () => {
  beforeEach(() => {
    resetState();
    mockBlobUrls.clear();
  });

  afterEach(() => {
    resetState();
    mockBlobUrls.clear();
  });

  describe('Mode Changes', () => {
    test('should set mode to media', () => {
      setMode(MediaMode.MEDIA);
      assert.strictEqual(getState().mode, MediaMode.MEDIA);
    });

    test('should throw for TV mode (not implemented)', () => {
      assert.throws(() => setMode(MediaMode.TV), /not implemented/);
    });

    test('should throw for Radio mode (not implemented)', () => {
      assert.throws(() => setMode(MediaMode.RADIO), /not implemented/);
    });

    test('should throw for invalid mode', () => {
      assert.throws(() => setMode('invalid'), /Invalid mode/);
    });
  });

  describe('Playback State', () => {
    test('should set playback state', () => {
      setPlaybackState(PlaybackState.PLAYING);
      assert.strictEqual(getState().playback, PlaybackState.PLAYING);
    });

    test('should throw for invalid playback state', () => {
      assert.throws(() => setPlaybackState('invalid'), /Invalid playback state/);
    });
  });

  describe('Analysis State', () => {
    test('should set analysis state', () => {
      setAnalysisState(AnalysisState.ANALYZING);
      assert.strictEqual(getState().analysis, AnalysisState.ANALYZING);
    });

    test('should throw for invalid analysis state', () => {
      assert.throws(() => setAnalysisState('invalid'), /Invalid analysis state/);
    });
  });

  describe('Media Loading', () => {
    test('should load supported video file', () => {
      const file = new MockFile('test.mp4', 'video/mp4');
      loadMedia(file);
      const state = getState();
      assert.strictEqual(state.playback, PlaybackState.PLAYING);
      assert.strictEqual(state.media.src, 'test.mp4');
      assert.ok(state.media.blobUrl.startsWith('blob:mock/'));
    });

    test('should load supported audio file', () => {
      const file = new MockFile('test.mp3', 'audio/mpeg');
      loadMedia(file);
      assert.strictEqual(getState().playback, PlaybackState.PLAYING);
    });

    test('should reject unsupported file type', () => {
      const file = new MockFile('test.xyz', 'application/xyz');
      assert.throws(() => loadMedia(file), /Unsupported media format/);
    });

    test('should reject non-File object', () => {
      assert.throws(() => loadMedia({ name: 'test.mp4' }), /Expected File object/);
    });

    test('should revoke old blob URL on new load', () => {
      const file1 = new MockFile('test1.mp4');
      loadMedia(file1);
      const url1 = getState().media.blobUrl;

      const file2 = new MockFile('test2.mp4');
      loadMedia(file2);
      const url2 = getState().media.blobUrl;

      assert.notStrictEqual(url1, url2);
      assert.ok(!mockBlobUrls.has(url1));
      assert.ok(mockBlobUrls.has(url2));
    });
  });

  describe('Media Unloading', () => {
    test('should accept an external media source URL', () => {
    const url = 'http://127.0.0.1:18764/media/opaque-token';
    setExternalMediaSource(url);
    const state = getState();
    assert.strictEqual(state.media.blobUrl, url);
    assert.strictEqual(state.playback, PlaybackState.PLAYING);
    assert.strictEqual(state.media.currentTime, 0);
  });

  test('should reject invalid external media sources', () => {
    assert.throws(() => setExternalMediaSource(''), /Expected media URL/);
    assert.throws(() => setExternalMediaSource(null), /Expected media URL/);
  });

  test('should unload media and revoke blob URL', () => {
      const file = new MockFile('test.mp4');
      loadMedia(file);
      const url = getState().media.blobUrl;

      unloadMedia();

      const state = getState();
      assert.strictEqual(state.playback, PlaybackState.EMPTY);
      assert.strictEqual(state.media.blobUrl, null);
      assert.ok(!mockBlobUrls.has(url));
    });
  });

  describe('Media Time', () => {
    beforeEach(() => {
      loadMedia(new MockFile('test.mp4'));
    });

    test('should update current time and duration', () => {
      updateMediaTime(30, 120);
      const state = getState();
      assert.strictEqual(state.media.currentTime, 30);
      assert.strictEqual(state.media.duration, 120);
    });

    test('should clamp current time to duration', () => {
      updateMediaTime(150, 120);
      assert.strictEqual(getState().media.currentTime, 120);
    });

    test('should not allow negative time', () => {
      updateMediaTime(-10, 120);
      assert.strictEqual(getState().media.currentTime, 0);
    });

    test('should handle NaN duration', () => {
      updateMediaTime(30, NaN);
      assert.strictEqual(getState().media.duration, 0);
    });
  });

  describe('Play/Pause/End', () => {
    beforeEach(() => {
      loadMedia(new MockFile('test.mp4'));
    });

    test('should set paused state', () => {
      setMediaPaused(true);
      assert.strictEqual(getState().media.paused, true);
      assert.strictEqual(getState().playback, PlaybackState.PAUSED);
    });

    test('should set playing state', () => {
      setMediaPaused(false);
      assert.strictEqual(getState().media.paused, false);
      assert.strictEqual(getState().playback, PlaybackState.PLAYING);
    });

    test('should set ended state', () => {
      setMediaEnded(true);
      assert.strictEqual(getState().media.ended, true);
      assert.strictEqual(getState().playback, PlaybackState.STOPPED);
    });

    test('should set stopped state on a user Stop', () => {
      // Legacy Kaffeine MediaWidget::stop() semantics: the media STAYS LOADED,
      // the element is paused and rewound, and the state reports a clean stop.
      updateMediaTime(42, 120);
      setMediaStopped();
      const state = getState();
      assert.strictEqual(state.playback, PlaybackState.STOPPED);
      assert.strictEqual(state.media.paused, true);
      assert.strictEqual(state.media.currentTime, 0);
      assert.strictEqual(state.media.ended, false);
      // The media is still loaded: the source and blob URL survive the Stop.
      assert.strictEqual(state.media.blobUrl, 'blob:mock/test.mp4');
      assert.ok(mockBlobUrls.has(state.media.blobUrl));
      assert.strictEqual(state.media.duration, 120);
    });
  });

  describe('Media Error', () => {
    test('should set error state', () => {
      setMediaError('Test error');
      const state = getState();
      assert.strictEqual(state.playback, PlaybackState.ERROR);
      assert.strictEqual(state.media.error, 'Test error');
    });
  });

  describe('Caption Controls', () => {
    test('should toggle caption enabled', () => {
      setCaptionEnabled(true);
      assert.strictEqual(getState().captions.enabled, true);
      setCaptionEnabled(false);
      assert.strictEqual(getState().captions.enabled, false);
    });

    test('should set caption track', () => {
      setCaptionTracks([
        { id: 'track1', label: 'English' },
        { id: 'track2', label: 'Spanish' }
      ]);
      setCaptionTrack('track2');
      assert.strictEqual(getState().captions.activeTrack.id, 'track2');
    });

    test('should handle invalid track id', () => {
      setCaptionTracks([{ id: 'track1' }]);
      setCaptionTrack('nonexistent');
      assert.strictEqual(getState().captions.activeTrack, null);
    });
  });

  describe('Caption Appearance — Pending vs Applied', () => {
    test('should update pending appearance without affecting applied', () => {
      const initialAppearance = getState().captions.appearance;
      updatePendingCaptionAppearance({ size: 150 });
      assert.strictEqual(getState().pendingCaptionAppearance.size, 150);
      assert.strictEqual(getState().captions.appearance.size, initialAppearance.size);
    });

    test('should apply pending appearance', () => {
      updatePendingCaptionAppearance({ size: 150, color: '#ff0000' });
      applyCaptionAppearance();
      const appearance = getState().captions.appearance;
      assert.strictEqual(appearance.size, 150);
      assert.strictEqual(appearance.color, '#ff0000');
    });

    test('should reset pending to current applied', () => {
      updatePendingCaptionAppearance({ size: 150 });
      resetCaptionAppearance();
      assert.strictEqual(getState().pendingCaptionAppearance.size, getState().captions.appearance.size);
    });

    test('should keep applied appearance on unload', () => {
      updatePendingCaptionAppearance({ size: 150 });
      applyCaptionAppearance();
      loadMedia(new MockFile('test.mp4'));
      unloadMedia();
      assert.strictEqual(getState().captions.appearance.size, 150);
    });
  });

  describe('Caption Options Panel', () => {
    test('should toggle caption options', () => {
      assert.strictEqual(getState().ui.captionOptionsOpen, false);
      toggleCaptionOptions();
      assert.strictEqual(getState().ui.captionOptionsOpen, true);
      toggleCaptionOptions();
      assert.strictEqual(getState().ui.captionOptionsOpen, false);
    });

    test('should set caption options open state', () => {
      setCaptionOptionsOpen(true);
      assert.strictEqual(getState().ui.captionOptionsOpen, true);
      setCaptionOptionsOpen(false);
      assert.strictEqual(getState().ui.captionOptionsOpen, false);
    });
  });

  describe('Reduced Motion', () => {
    test('should set reduced motion preference', () => {
      setReducedMotion(true);
      assert.strictEqual(getState().ui.reducedMotion, true);
      setReducedMotion(false);
      assert.strictEqual(getState().ui.reducedMotion, false);
    });
  });

  describe('Time Formatting', () => {
    test('should format seconds to M:SS', () => {
      assert.strictEqual(formatTime(0), '0:00');
      assert.strictEqual(formatTime(30), '0:30');
      assert.strictEqual(formatTime(90), '1:30');
      assert.strictEqual(formatTime(3661), '1:01:01');
    });

    test('should handle invalid input', () => {
      assert.strictEqual(formatTime(-1), '0:00');
      assert.strictEqual(formatTime(NaN), '0:00');
      assert.strictEqual(formatTime(Infinity), '0:00');
    });

    test('should parse time strings', () => {
      assert.strictEqual(parseTime('0:00'), 0);
      assert.strictEqual(parseTime('1:30'), 90);
      assert.strictEqual(parseTime('1:01:01'), 3661);
    });

    test('should handle invalid time strings', () => {
      assert.strictEqual(parseTime('invalid'), 0);
      assert.strictEqual(parseTime('1:2:3:4'), 0);
    });
  });

  describe('Time Clamping', () => {
    test('should clamp value to range', () => {
      assert.strictEqual(clampTime(50, 0, 100), 50);
      assert.strictEqual(clampTime(-10, 0, 100), 0);
      assert.strictEqual(clampTime(150, 0, 100), 100);
    });
  });

  describe('Seek Percentage', () => {
    test('should calculate percentage', () => {
      assert.strictEqual(getSeekPercentage(30, 120), 25);
      assert.strictEqual(getSeekPercentage(0, 120), 0);
      assert.strictEqual(getSeekPercentage(120, 120), 100);
    });

    test('should handle zero duration', () => {
      assert.strictEqual(getSeekPercentage(30, 0), 0);
      assert.strictEqual(getSeekPercentage(30, -1), 0);
    });
  });

  describe('Time From Percentage', () => {
    test('should calculate time from percentage', () => {
      assert.strictEqual(getTimeFromPercentage(25, 120), 30);
      assert.strictEqual(getTimeFromPercentage(0, 120), 0);
      assert.strictEqual(getTimeFromPercentage(100, 120), 120);
    });

    test('should handle zero duration', () => {
      assert.strictEqual(getTimeFromPercentage(50, 0), 0);
      assert.strictEqual(getTimeFromPercentage(50, -1), 0);
    });
  });

  describe('Subscription', () => {
    test('should notify subscribers on state change', () => {
      let callCount = 0;
      const unsubscribe = subscribe(() => { callCount++; });
      setPlaybackState(PlaybackState.PLAYING);
      assert.strictEqual(callCount, 1);
      unsubscribe();
      setPlaybackState(PlaybackState.PAUSED);
      assert.strictEqual(callCount, 1);
    });

    test('should return unsubscribe function', () => {
      const unsubscribe = subscribe(() => {});
      assert.strictEqual(typeof unsubscribe, 'function');
    });
  });

  describe('Constants', () => {
    test('should export all required constants', () => {
      assert.ok(PlaybackState.STOPPED);
      assert.ok(PlaybackState.PLAYING);
      assert.ok(PlaybackState.PAUSED);
      assert.ok(PlaybackState.ERROR);
      assert.ok(PlaybackState.EMPTY);

      assert.ok(AnalysisState.IDLE);
      assert.ok(AnalysisState.ANALYZING);
      assert.ok(AnalysisState.HOLD);
      assert.ok(AnalysisState.UNSUPPORTED);

      assert.ok(MediaMode.MEDIA);
      assert.ok(MediaMode.TV);
      assert.ok(MediaMode.RADIO);

      assert.ok(CaptionBacking.NONE);
      assert.ok(CaptionBacking.SHADOW);
      assert.ok(CaptionBacking.BOX);

      assert.ok(CaptionPosition.BOTTOM);
      assert.ok(CaptionPosition.TOP);
      assert.ok(CaptionPosition.CENTER);
    });
  });

  describe('Default Caption Appearance', () => {
    test('should have correct defaults', () => {
      const appearance = getState().captions.appearance;
      assert.strictEqual(appearance.size, 100);
      assert.strictEqual(appearance.color, '#ffffff');
      assert.strictEqual(appearance.backing, CaptionBacking.NONE);
      assert.strictEqual(appearance.position, CaptionPosition.BOTTOM);
    });
  });

  describe('State Isolation', () => {
    test('should return deep clone from getState', () => {
      const state1 = getState();
      const state2 = getState();
      assert.notStrictEqual(state1, state2);
      assert.deepStrictEqual(state1, state2);
    });

    test('should not allow external mutation', () => {
      const state = getState();
      state.playback = 'hacked';
      assert.strictEqual(getState().playback, PlaybackState.EMPTY);
    });
  });
});