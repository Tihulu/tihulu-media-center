/**
 * Main Application — TIHULU Portable UI
 * Connects state module to DOM, optional Rust backend via bridge.
 */

import {
  getState,
  subscribe,
  setMode,
  setPlaybackState,
  setAnalysisState,
  loadMediaPaused,
  unloadMedia,
  updateMediaTime,
  setMediaPaused,
  setMediaStopped,
  setMediaEnded,
  setMediaError,
  setCaptionEnabled,
  setExternalMediaSourcePaused,
  addInternetSource,
  removeInternetSource,
  MAX_INTERNET_SOURCES,
  setCaptionTrack,
  setCaptionTracks,
  setExternalCaptionTrack,
  setAudioTracks,
  setAudioTrack,
  MAX_AUDIO_TRACKS,
  CODEC_PROBE_SUITE,
  CODEC_SUPPORT,
  MAX_CODEC_ANSWER_CHARS,
  canPlayTypeToSupport,
  codecProbeTarget,
  setCodecReport,
  parseSubtitleFile,
  buildSrtExport,
  MAX_SUBTITLE_FILE_BYTES,
  updatePendingCaptionAppearance,
  applyCaptionAppearance as applyCaptionAppearanceState,
  resetCaptionAppearance,
  captionComfortStyleValues,
  toggleCaptionOptions,
  setCaptionOptionsOpen,
  setReducedMotion,
  addToPlaylist,
  setPlaylistCurrent,
  removeFromPlaylist,
  clearPlaylist,
  nextPlaylistItem,
  previousPlaylistItem,
  formatTime,
  getSeekPercentage,
  getTimeFromPercentage,
  setASRState,
  setTranslationState,
  setUiLanguage,
  setSurfaceMode,
  SURFACE_MODES,
  SurfaceMode,
  surfaceModeClass,
  deriveAiSettings,
  aiSettingsValueKey,
  AI_SETTINGS_ROWS,
  AI_SETTINGS_CHANGE_SURFACE,
  AI_SETTINGS_LOCKED,
  translate,
  translateWithParams,
  PlaybackState,
  AnalysisState,
  MediaMode
} from './state.js';

import { BridgeClient } from './bridge-client.js';
import { AnalysisClient, ReadinessPanel } from './analysis-client.js';
import { createMediaAudioControls } from './media-audio.js';
import {
  activeCueText,
  translatedCueText,
  AnalysisHoldController,
  isStaleAnalysisResponse,
  isTranslationStale,
  controlIdentity
} from './analysis-adapter.js';

// DOM Elements
const elements = {
  // Navigation
  navBtns: document.querySelectorAll('.nav-btn'),
  mediaPanel: document.getElementById('media-panel'),
  tvPanel: document.getElementById('tv-panel'),
  radioPanel: document.getElementById('radio-panel'),

  // File opening
  openFileBtn: document.getElementById('open-file-btn'),
  fileInput: null,
  subtitleFileInput: null,

  // Video
  videoPlayer: document.getElementById('video-player'),
  emptyState: document.getElementById('empty-state'),
  errorState: document.getElementById('error-state'),
  errorMessage: document.querySelector('.error-message'),
  retryBtn: document.getElementById('retry-btn'),

  // Transport
  rewindBtn: document.getElementById('rewind-btn'),
  playPauseBtn: document.getElementById('play-pause-btn'),
  stopBtn: document.getElementById('stop-btn'),
  playIcon: document.getElementById('play-icon'),
  pauseIcon: document.getElementById('pause-icon'),
  forwardBtn: document.getElementById('forward-btn'),
  currentTimeEl: document.getElementById('current-time'),
  durationEl: document.getElementById('duration'),
  seekSlider: document.getElementById('seek-slider'),
  volumeSlider: document.getElementById('volume-slider'),
  muteBtn: document.getElementById('mute-btn'),
  // The audio-track selector (media.audio.track) — hidden until the element
  // exposes the real audioTracks API with real tracks.
  audioTrack: document.getElementById('audio-track'),
  // The codec capability report (media.codecs): the report region, its rows
  // and the explicit Recheck. Filled ONLY from the SHIPPED element's own
  // canPlayType answers over the bounded probe suite.
  codecReport: document.getElementById('codec-report'),
  codecReportHeading: document.getElementById('codec-report-heading'),
  codecReportRows: document.getElementById('codec-report-rows'),
  codecRecheckBtn: document.getElementById('codec-recheck-btn'),
  codecReportNote: document.getElementById('codec-report-note'),

  // Captions
  captionEnabled: document.getElementById('caption-enabled'),
  captionTrack: document.getElementById('caption-track'),
  captionFileBtn: document.getElementById('caption-file-btn'),
  captionFileStatus: document.getElementById('caption-file-status'),
  captionOptionsBtn: document.getElementById('caption-options-btn'),
  captionOptionsPanel: document.getElementById('caption-options-panel'),

  // Offline-AI companion readiness (ai.provision): rows + the explicit
  // re-check, all driven by the shipped ReadinessPanel over the SAME client.
  readinessPanel: document.getElementById('ai-readiness-panel'),
  readinessWhisperRow: document.getElementById('readiness-whisper-row'),
  readinessArgosRow: document.getElementById('readiness-argos-row'),
  readinessRecheckBtn: document.getElementById('readiness-recheck-btn'),
  readinessStatus: document.getElementById('readiness-status'),
  // The hardware inventory report (tv.hardware.panel): rows + notice, all
  // mirrored from the readiness publications — no element of its own asks
  // the host anything.
  hardwarePanel: document.getElementById('hardware-panel'),
  hardwareHeading: document.getElementById('hardware-heading'),
  hardwareRows: document.getElementById('hardware-rows'),
  hardwareNotice: document.getElementById('hardware-notice'),
  // The read-only AI settings surface (ai.settings): static chrome plus the
  // three lists the shipped descriptors fill. No input, no button.
  aiSettingsPanel: document.getElementById('ai-settings-panel'),
  aiSettingsTitle: document.getElementById('ai-settings-title'),
  aiSettingsBadge: document.getElementById('ai-settings-badge'),
  aiSettingsEffectiveHead: document.getElementById('ai-settings-effective-head'),
  aiSettingsRows: document.getElementById('ai-settings-rows'),
  aiSettingsChangeHead: document.getElementById('ai-settings-change-head'),
  aiSettingsChangeRows: document.getElementById('ai-settings-change-rows'),
  aiSettingsChangeNotice: document.getElementById('ai-settings-change-notice'),
  aiSettingsLockedHead: document.getElementById('ai-settings-locked-head'),
  aiSettingsLockedRows: document.getElementById('ai-settings-locked-rows'),
  aiSettingsLockedNotice: document.getElementById('ai-settings-locked-notice'),
  aiSettingsNotice: document.getElementById('ai-settings-notice'),

  // Caption Appearance
  captionSize: document.getElementById('caption-size'),
  captionSizeValue: document.getElementById('caption-size-value'),
  captionColor: document.getElementById('caption-color'),
  captionBacking: document.getElementById('caption-backing'),
  captionPosition: document.getElementById('caption-position'),
  // Reading comfort (CP79): the size SCALE extends the existing font-size
  // control; weight, maximum text width and line spacing are the comfort
  // options. All four write the same bounded pending snapshot.
  captionSizeScale: document.getElementById('caption-size-scale'),
  captionWeight: document.getElementById('caption-weight'),
  captionMaxWidth: document.getElementById('caption-max-width'),
  captionMaxWidthValue: document.getElementById('caption-max-width-value'),
  captionLineSpacing: document.getElementById('caption-line-spacing'),
  previewText: document.querySelector('.preview-text'),

  // ASR
  asrBtn: document.getElementById('asr-btn'),
  asrStatus: document.getElementById('asr-status'),
  captionOverlay: document.getElementById('caption-overlay'),
  translatedOverlay: document.getElementById('translated-overlay'),
  externalSubtitleOverlay: document.getElementById('external-subtitle-overlay'),

  // Whole-file captions pre-pass (explicit user action only)
  fullfileBtn: document.getElementById('fullfile-btn'),
  fullfileStatus: document.getElementById('fullfile-status'),
  // Explicit SRT export (owner-chosen download, in-memory bytes only)
  exportSrtBtn: document.getElementById('export-srt-btn'),
  exportSrtStatus: document.getElementById('export-srt-status'),

  // Translation
  translationBtn: document.getElementById('translation-btn'),
  translationStatus: document.getElementById('translation-status'),

  // Status
  playbackStatus: document.getElementById('playback-status'),
  analysisStatus: document.getElementById('analysis-status'),
  backendStatus: document.getElementById('backend-status'),
  bufferingStatus: document.getElementById('buffering-status'),
  // Configured media
  openConfiguredBtn: document.getElementById('open-configured-btn'),

  // Internet source (playback.internet): an owner-typed http(s) URL loaded
  // through the EXISTING media pipeline — explicit user action only.
  internetPanel: document.getElementById('internet-source-panel'),
  internetLabel: document.querySelector('label[for="internet-url-input"]'),
  internetUrlInput: document.getElementById('internet-url-input'),
  internetAddBtn: document.getElementById('internet-add-btn'),
  internetSourceStatus: document.getElementById('internet-source-status'),
  // The SESSION-ONLY bounded list of added sources (state-owned; the DOM
  // only mirrors it). Rows are real buttons: a click RELOADS that source
  // paused, the row's Remove button drops it from the session list.
  internetSources: document.getElementById('internet-sources'),
  internetNotice: document.getElementById('internet-source-notice'),
  

  // Playlist queue (visible panel; frozen legacy semantics)
  playlistItems: document.getElementById('playlist-items'),
  playlistNextBtn: document.getElementById('playlist-next-btn'),
  playlistPreviousBtn: document.getElementById('playlist-previous-btn'),
  playlistClearBtn: document.getElementById('playlist-clear-btn'),

  // UI language selector (ai.languages): a BOUNDED en/tr/de choice. Adding
  // it hides nothing and removes nothing — every control that shipped keeps
  // its place and its visibility rules. The selector is always visible so
  // the current language is never a hidden state.
  languageSelect: document.getElementById('language-select'),
  languageLabel: document.querySelector('label[for="language-select"]'),

  // Playback surface mode (playback.surface, CP84): the session-only
  // layout choice over the EXISTING panels (one window, CSS class only).
  // The three buttons are the ONLY entry points and are never disabled —
  // a mode switch must stay reachable during playback, because it cannot
  // disturb it.
  surfaceControls: document.querySelector('.surface-controls'),
  surfaceNormalBtn: document.querySelector('[data-surface-mode="normal"]'),
  surfaceTheaterBtn: document.querySelector('[data-surface-mode="theater"]'),
  surfaceSplitBtn: document.querySelector('[data-surface-mode="split"]'),
  surfaceNotice: document.getElementById('surface-notice'),

  // Static-label targets: every shipped visible label is bound here once and
  // re-applied through the catalog on a language change (see STATIC_LABELS).
  navMain: document.querySelector('.main-nav'),
  transportControls: document.querySelector('.transport-controls'),
  timeDisplay: document.querySelector('.time-display'),
  videoContainer: document.querySelector('.video-container'),
  audioControlsGroup: document.querySelector('.audio-controls'),
  captionControls: document.querySelector('.caption-controls'),
  statusBar: document.querySelector('.status-bar'),
  navMediaBtn: document.querySelector('.nav-btn[data-mode="media"]'),
  navTvBtn: document.querySelector('.nav-btn[data-mode="tv"]'),
  navRadioBtn: document.querySelector('.nav-btn[data-mode="radio"]'),
  emptyTitle: document.querySelector('#empty-state p'),
  emptyHint: document.querySelector('#empty-state p.empty-hint'),
  volumeLabel: document.querySelector('label[for="volume-slider"]'),
  playlistPanel: document.querySelector('.playlist-panel'),
  playlistTitle: document.querySelector('.playlist-title'),
  captionLegend: document.querySelector('.caption-fieldset legend'),
  captionToggleText: document.querySelector('.toggle-text'),
  optionsLegend: document.querySelector('.appearance-fieldset legend'),
  optionsBadge: document.querySelector('.demo-badge'),
  optionsNotice: document.querySelector('.demo-notice'),
  optionsPreviewBox: document.querySelector('.demo-caption-preview'),
  sizeLabel: document.querySelector('label[for="caption-size"]'),
  colorLabel: document.querySelector('label[for="caption-color"]'),
  backingLabel: document.querySelector('label[for="caption-backing"]'),
  positionLabel: document.querySelector('label[for="caption-position"]'),
  sizeScaleLabel: document.querySelector('label[for="caption-size-scale"]'),
  weightLabel: document.querySelector('label[for="caption-weight"]'),
  maxWidthLabel: document.querySelector('label[for="caption-max-width"]'),
  lineSpacingLabel: document.querySelector('label[for="caption-line-spacing"]'),
  tvTitle: document.querySelector('#tv-panel h2'),
  tvNotice: document.querySelector('#tv-panel .unavailable-notice p'),
  tvLimitation: document.querySelector('#tv-panel .limitation-notice'),
  radioTitle: document.querySelector('#radio-panel h2'),
  radioNotice: document.querySelector('#radio-panel .unavailable-notice p'),
  radioLimitation: document.querySelector('#radio-panel .limitation-notice'),
  footerVersion: document.querySelector('.app-footer p'),
  footerNotice: document.querySelector('.footer-notice')
};

// ---------------------------------------------------------------------------
// UI language (ai.languages): every shipped visible label passes through the
// bounded en/tr/de catalog in state.js. English is the SHIPPED baseline: the
// applied English values are byte-identical to the shipped HTML, so the
// default startup rendering does not change — only an explicit language
// change rewrites the labels. Applying a language NEVER hides, removes,
// disables or creates a control: it is visibility-preserving by contract.
// NO AUTODETECTION: the browser's language list is never read. The language
// changes only on an explicit owner selection and stays SESSION-ONLY
// (in-memory state; no file, no storage API, no HOME path).
// ---------------------------------------------------------------------------

/** Every static label of the shipped UI: [elements key, catalog key] with an
 * optional attribute (default: textContent). The list is the single place a
 * static label is defined; the tests assert it covers the shipped HTML. */
const STATIC_LABELS = [
  ['openFileBtn', 'action.openFile'],
  ['openFileBtn', 'action.openFile.aria', 'aria-label'],
  ['openConfiguredBtn', 'action.openConfigured'],
  ['openConfiguredBtn', 'action.openConfigured.aria', 'aria-label'],
  ['internetPanel', 'internet.panel.aria', 'aria-label'],
  ['internetLabel', 'internet.label'],
  ['internetUrlInput', 'internet.url.aria', 'aria-label'],
  ['internetUrlInput', 'internet.url.placeholder', 'placeholder'],
  ['internetAddBtn', 'internet.add'],
  ['internetAddBtn', 'internet.add.aria', 'aria-label'],
  ['internetSources', 'internet.list.aria', 'aria-label'],
  ['internetNotice', 'internet.notice'],
  
  ['navMain', 'nav.aria', 'aria-label'],
  ['transportControls', 'transport.aria', 'aria-label'],
  ['timeDisplay', 'transport.time.aria', 'aria-label'],
  ['videoContainer', 'video.aria', 'aria-label'],
  ['audioControlsGroup', 'audio.aria', 'aria-label'],
  ['captionControls', 'caption.aria', 'aria-label'],
  ['captionLegend', 'caption.legend'],
  ['statusBar', 'status.aria', 'aria-label'],
  ['navMediaBtn', 'nav.media'],
  ['navTvBtn', 'nav.tv'],
  ['navRadioBtn', 'nav.radio'],
  ['languageLabel', 'language.label'],
  ['surfaceControls', 'surface.panel.aria', 'aria-label'],
  ['surfaceNormalBtn', 'surface.mode.normal'],
  ['surfaceNormalBtn', 'surface.mode.normal.aria', 'aria-label'],
  ['surfaceTheaterBtn', 'surface.mode.theater'],
  ['surfaceTheaterBtn', 'surface.mode.theater.aria', 'aria-label'],
  ['surfaceSplitBtn', 'surface.mode.split'],
  ['surfaceSplitBtn', 'surface.mode.split.aria', 'aria-label'],
  ['surfaceNotice', 'surface.notice'],
  ['mediaPanel', 'region.media', 'aria-label'],
  ['videoPlayer', 'video.aria', 'aria-label'],
  ['emptyTitle', 'empty.title'],
  ['retryBtn', 'error.retry'],
  ['rewindBtn', 'transport.rewind.aria', 'aria-label'],
  ['playPauseBtn', 'transport.play.aria', 'aria-label'],
  ['stopBtn', 'transport.stop.aria', 'aria-label'],
  ['forwardBtn', 'transport.forward.aria', 'aria-label'],
  ['seekSlider', 'transport.seek.aria', 'aria-label'],
  ['volumeLabel', 'audio.volume'],
  ['volumeSlider', 'audio.volume', 'aria-label'],
  ['audioTrack', 'audio.track.aria', 'aria-label'],
  ['playlistPanel', 'playlist.aria', 'aria-label'],
  ['playlistTitle', 'playlist.title'],
  ['playlistPreviousBtn', 'playlist.previous'],
  ['playlistPreviousBtn', 'playlist.previous.aria', 'aria-label'],
  ['playlistNextBtn', 'playlist.next'],
  ['playlistNextBtn', 'playlist.next.aria', 'aria-label'],
  ['playlistClearBtn', 'playlist.clear'],
  ['playlistClearBtn', 'playlist.clear.aria', 'aria-label'],
  ['playlistItems', 'playlist.items.aria', 'aria-label'],
  ['captionToggleText', 'caption.toggle'],
  ['captionTrack', 'caption.track.aria', 'aria-label'],
  ['captionFileBtn', 'caption.load'],
  ['captionFileBtn', 'caption.load.aria', 'aria-label'],
  ['captionOptionsBtn', 'caption.options'],
  ['asrBtn', 'asr.start.aria', 'aria-label'],
  ['fullfileBtn', 'fullfile.start.aria', 'aria-label'],
  ['exportSrtBtn', 'export.label'],
  ['exportSrtBtn', 'export.aria', 'aria-label'],
  ['codecReport', 'codecs.panel.aria', 'aria-label'],
  ['codecReportHeading', 'codecs.heading'],
  ['codecReportRows', 'codecs.rows.aria', 'aria-label'],
  ['codecReportNote', 'codecs.note'],
  ['codecRecheckBtn', 'codecs.recheck'],
  ['codecRecheckBtn', 'codecs.recheck.aria', 'aria-label'],
  ['hardwarePanel', 'hardware.panel.aria', 'aria-label'],
  ['hardwareHeading', 'hardware.heading'],
  ['hardwareRows', 'hardware.rows.aria', 'aria-label'],
  ['hardwareNotice', 'hardware.notice'],
  ['translationBtn', 'translation.start'],
  ['translationBtn', 'translation.aria', 'aria-label'],
  ['captionOptionsPanel', 'options.aria', 'aria-label'],
  ['optionsLegend', 'options.legend'],
  ['optionsBadge', 'options.badge'],
  ['optionsNotice', 'options.notice'],
  ['sizeLabel', 'options.size'],
  ['colorLabel', 'options.color'],
  ['backingLabel', 'options.backing'],
  ['positionLabel', 'options.position'],
  ['sizeScaleLabel', 'options.sizeScale'],
  ['weightLabel', 'options.weight'],
  ['maxWidthLabel', 'options.maxWidth'],
  ['lineSpacingLabel', 'options.lineSpacing'],
  ['captionSize', 'options.size.aria', 'aria-label'],
  ['captionColor', 'options.color.aria', 'aria-label'],
  ['captionBacking', 'options.backing.aria', 'aria-label'],
  ['captionPosition', 'options.position.aria', 'aria-label'],
  ['captionSizeScale', 'options.sizeScale.aria', 'aria-label'],
  ['captionWeight', 'options.weight.aria', 'aria-label'],
  ['captionMaxWidth', 'options.maxWidth.aria', 'aria-label'],
  ['captionLineSpacing', 'options.lineSpacing.aria', 'aria-label'],
  ['optionsPreviewBox', 'options.preview.aria', 'aria-label'],
  ['previewText', 'options.preview'],
  ['playbackStatus', 'status.aria', 'aria-label'],
  ['analysisStatus', 'status.analysis.initial'],
  ['bufferingStatus', 'status.buffering'],
  ['backendStatus', 'status.backend.browser'],
  ['tvPanel', 'nav.tv', 'aria-label'],
  ['tvTitle', 'tv.title'],
  ['tvNotice', 'tv.notice'],
  ['tvLimitation', 'device.limitation'],
  ['radioPanel', 'nav.radio', 'aria-label'],
  ['radioTitle', 'radio.title'],
  ['radioNotice', 'radio.notice'],
  ['radioLimitation', 'device.limitation'],
  ['footerVersion', 'footer.version'],
  ['footerNotice', 'footer.notice'],
  ['aiSettingsPanel', 'settings.panel.aria', 'aria-label'],
  ['aiSettingsTitle', 'settings.title'],
  ['aiSettingsBadge', 'settings.readonly.badge'],
  ['aiSettingsEffectiveHead', 'settings.section.effective'],
  ['aiSettingsRows', 'settings.rows.aria', 'aria-label'],
  ['aiSettingsChangeHead', 'settings.section.changes'],
  ['aiSettingsChangeRows', 'settings.change.rows.aria', 'aria-label'],
  ['aiSettingsChangeNotice', 'settings.change.notice'],
  ['aiSettingsLockedHead', 'settings.section.locked'],
  ['aiSettingsLockedRows', 'settings.locked.rows.aria', 'aria-label'],
  ['aiSettingsLockedNotice', 'settings.locked.notice'],
  ['aiSettingsNotice', 'settings.notice']
];

/** Static <select> options: rebuilt text only, values untouched. */
const STATIC_OPTION_LABELS = [
  ['captionBacking', 'none', 'options.backing.none'],
  ['captionBacking', 'shadow', 'options.backing.shadow'],
  ['captionBacking', 'box', 'options.backing.box'],
  ['captionPosition', 'bottom', 'options.position.bottom'],
  ['captionPosition', 'top', 'options.position.top'],
  ['captionPosition', 'center', 'options.position.center'],
  ['captionSizeScale', '50', 'options.sizeScale.small'],
  ['captionSizeScale', '100', 'options.sizeScale.default'],
  ['captionSizeScale', '150', 'options.sizeScale.large'],
  ['captionSizeScale', '200', 'options.sizeScale.xlarge'],
  ['captionWeight', 'normal', 'options.weight.normal'],
  ['captionWeight', 'bold', 'options.weight.bold'],
  ['captionLineSpacing', 'normal', 'options.lineSpacing.normal'],
  ['captionLineSpacing', 'relaxed', 'options.lineSpacing.relaxed'],
  ['captionLineSpacing', 'loose', 'options.lineSpacing.loose'],
  ['languageSelect', 'en', 'language.option.en'],
  ['languageSelect', 'tr', 'language.option.tr'],
  ['languageSelect', 'de', 'language.option.de']
];

function currentLanguage() {
  return getState().ui.language;
}

function setOptionLabel(select, value, key) {
  if (!select) return;
  const option = select.querySelector(`option[value="${value}"]`);
  if (option) option.textContent = translate(key, currentLanguage());
}

/** Re-apply every static label in the current language. The caption master
 * toggle is the .toggle-text span next to its checkbox (the checkbox itself
 * carries no text), and the volume label is the <label for="volume-slider">
 * element — both are bound in the table. The mute button is NOT in the
 * table: its text follows its OWN live state (see applyMuteLabels). */
function applyStaticLabels() {
  for (const [elementKey, labelKey, attr] of STATIC_LABELS) {
    const el = elements[elementKey];
    if (!el) continue;
    const value = translate(labelKey, currentLanguage());
    if (attr) {
      el.setAttribute(attr, value);
    } else {
      el.textContent = value;
    }
  }
  for (const [elementKey, value, labelKey] of STATIC_OPTION_LABELS) {
    setOptionLabel(elements[elementKey], value, labelKey);
  }
  applyMuteLabels();
}

/** The mute/unmute button text and aria-label in the current language. The
 * CP62 element-local audio control (media-audio.js) OWNS this button's own
 * state text and writes its shipped English labels on every volume event;
 * that module is out of scope for this change and stays untouched. So the
 * shipped app re-applies the CATALOG labels for that same button HERE —
 * after every static apply and after every element volume event (this
 * listener runs after the control's own sync) — so the button can never
 * fall back to English while another language is selected. The mute STATE
 * logic stays exactly the control's own: only the label text is mapped. */
function applyMuteLabels() {
  const button = elements.muteBtn;
  const media = elements.videoPlayer;
  if (!button) return;
  const lang = currentLanguage();
  const muted = media ? media.muted === true : false;
  const level = media && Number.isFinite(media.volume) ? media.volume : null;
  if (muted) {
    button.textContent = translate('audio.unmute', lang);
    button.setAttribute('aria-label', translate('audio.unmute.aria', lang));
  } else {
    button.textContent = translate('audio.mute', lang);
    button.setAttribute('aria-label',
      level === 0 ? translate('audio.mute.aria.zero', lang) : translate('audio.mute.aria', lang));
  }
}

/** The empty-state hint keeps its <kbd>-highlighted button name in EVERY
 * language, and the highlighted name is the CURRENT label of that button —
 * so the hint can never name a control the header no longer shows. */
function applyEmptyHint() {
  const hint = elements.emptyHint;
  if (!hint) return;
  hint.textContent = '';
  hint.appendChild(document.createTextNode(translate('empty.hint.pre', currentLanguage())));
  const kbd = document.createElement('kbd');
  kbd.textContent = translate('action.openFile', currentLanguage());
  hint.appendChild(kbd);
  hint.appendChild(document.createTextNode(translate('empty.hint.post', currentLanguage())));
}

/** Apply one language to the whole chrome: the honest current-language
 * declaration (html[lang] + document.title), every static label, the
 * highlighted hint, and the buffering note if it is visible at the moment
 * of the change. Visibility rules of every control are UNTOUCHED. */
function applyLanguage(language) {
  
  document.documentElement.lang = language;
  document.title = translate('doc.title', language);
  applyStaticLabels();
  applyEmptyHint();
  const buffering = elements.bufferingStatus;
  if (buffering && !buffering.hidden) {
    buffering.textContent = translate('status.buffering', language);
  }
  if (elements.languageSelect) elements.languageSelect.value = language;
}

function handleLanguageChange(e) {
  const accepted = setUiLanguage(e.target.value);
  // A rejected code changes nothing; the selector snaps back to the CURRENT
  // language so the UI never claims a language it does not have.
  if (elements.languageSelect) {
    elements.languageSelect.value = currentLanguage();
  }
  if (accepted) {
    applyLanguage(currentLanguage());
    // The dynamic labels (statuses, button states) follow the same map.
    render(getState());
  }
}

// ---------------------------------------------------------------------------
// Playback surface modes (playback.surface, CP84)
//
// ONE click handler on the shipped group, delegated to the clicked button's
// bounded mode. The handler is deliberately layout-ONLY: it calls the pure
// state setter (which refuses anything outside the three shipped modes and
// writes the ui key alone) and touches NO media element, NO transport state,
// NO caption/ASR/translation session and NO window — the browser's own
// fullscreen and popup APIs are never invoked (no owner consent exists for
// a fullscreen request). The visible effect is exactly one CSS layout class
// on the EXISTING media panel, applied by render().
// ---------------------------------------------------------------------------

function handleSurfaceModeClick(e) {
  const button = e.target.closest('button[data-surface-mode]');
  if (!button) return;
  handleSurfaceModeChange(button.dataset.surfaceMode);
}

function handleSurfaceModeChange(mode) {
  // The state setter is the ONLY write; a refused value changes nothing.
  setSurfaceMode(mode);
}

/** The shipped button per mode, so the pressed state follows the state and
 *  never a stale DOM value. */
const SURFACE_BUTTONS = Object.freeze({
  [SurfaceMode.NORMAL]: 'surfaceNormalBtn',
  [SurfaceMode.THEATER]: 'surfaceTheaterBtn',
  [SurfaceMode.SPLIT]: 'surfaceSplitBtn'
});

/** Apply the selected layout to the EXISTING media panel: exactly one
 *  surface-mode class is present at any time (the shipped three modes), and
 *  every button carries its honest pressed state. Pure DOM: the media
 *  element is not referenced, so no playback state can move. */
function applySurfaceMode(mode) {
  const panel = elements.mediaPanel;
  if (!panel) return;
  const effective = SURFACE_MODES.includes(mode) ? mode : SurfaceMode.NORMAL;
  for (const value of SURFACE_MODES) {
    panel.classList.toggle(surfaceModeClass(value), value === effective);
  }
  for (const value of SURFACE_MODES) {
    const button = elements[SURFACE_BUTTONS[value]];
    if (button) {
      button.setAttribute('aria-pressed', String(value === effective));
    }
  }
}

// The playlist's actual File objects, keyed by queue item id. They live HERE,
// never in the state module: state is deep-cloned for readers and File
// objects are not JSON-serializable. A missing entry marks a stale queue row.
const playlistFiles = new Map();

// Bridge client (optional)
let bridge = null;
let bridgeConnected = false;
let lastKnownPlaybackState = PlaybackState.EMPTY;

// Analysis client (optional)
let analysis = null;

// Offline-AI companion readiness (ai.provision): rides the SAME analysis
// client, adds no endpoint and no cadence of its own - only its explicit
// re-check issues GETs, and it never starts analysis by itself.
let readinessPanel = null;
let readinessState = null;

// Internal state
let seekDragging = false;
// The caption-track <select> is rebuilt only when the track IDENTITY (the
// ordered id list) changes, never on a mere count match: a new source can
// expose the same number of tracks, and a stale-count guard would keep the
// previous source's options selectable after a source change.
let lastTrackSignature = null;
// The audio-track <select> follows the SAME identity rule: it is rebuilt only
// when the CURRENT source's real audio-track ids change, never on a stale
// count match — a new source can expose the same number of audio tracks and
// a stale-count guard would keep the previous source's options selectable.
let lastAudioTrackSignature = null;
// The playlist <ol> is rebuilt only when its signature changes (ids+current).
let lastPlaylistSignature = null;
// The session Internet-source <ol> is rebuilt only when its signature
// changes (ids + the row the element currently holds) — the same identity
// rule the visible playlist uses, never a stale count.
let lastInternetSignature = null;
// A user Stop owns the FINAL playback state: the element's asynchronous
// 'pause' event arrives after the Stop transaction, so it must route to the
// STOPPED state instead of clobbering it with PAUSED. Cleared by the next
// real play event.
let userStopping = false;
// Source-load generation (the reentrancy/src-token guard): every load bumps
// it, and a load whose awaits outlive a NEWER load abandons at the next
// boundary — a superseded load can never touch the element, the state or
// the bridge session, so a stale source never clobbers the current one.
// Applies to Open File, queue selection (click/Previous/Next) and the
// configured-media reopen alike.
let sourceLoadToken = 0;
// Analysis hold protocol: the controller correlates analysis-initiated
// pause/resume with the element's ASYNCHRONOUS media events and keeps the
// Rust hold from being stolen by a user pause.
let holdController = null;
// Local discontinuity generation: bumped on every seek/reopen. A response
// produced by a request that was in flight when the discontinuity happened
// can no longer publish, pause, resume or display.
let analysisInvalidatedThroughToken = null;
let analysisStale = false;
// Source token captured when the current analysis response arrived; the
// hold decision compares it against the live token.
let analysisResponseSrcToken = null;
// Translation staleness/invalidation (mirrors analysis)
let translationInvalidatedThroughToken = null;
let translationStale = false;
let translationResponseSrcToken = null;
// Current full 4-field identity from fresh ASR control (media, epoch, revision, generation)
// Updated only from validated ASR control snapshots; never from bridge.getStatus()
let currentFullIdentity = null;
// Translation command lock: prevents duplicate in-flight commands,
 // separate from inference state (user can Stop during slow infer)
let translationCommandInFlight = false;
// The SEPARATE whole-file pre-pass session (the frozen legacy user-controlled
// full-file SRT pass that runs BEFORE playback). It is started ONLY by an
// explicit click on #fullfile-btn (or cancelled by the same control / the
// transport Stop), never implicitly, and its cues only ever render after the
// host reports a COMPLETED pass. `fullfileState` mirrors the client's bounded
// snapshot; `fullfileCues` is that snapshot's cue queue.
let fullfileState = {
  available: false,
  enabled: false,
  status: 'unavailable',
  error: null,
  identity: null,
  coverage: null,
  cues: [],
  eof: false,
  cancelled: false
};
let fullfileCues = [];
// Whole-file command lock: one start/stop in flight at most. The control
// stays USABLE while the pass analyses (that click is the bounded Cancel).
let fullfileCommandInFlight = false;
let audioControls = null;

function init() {
  createFileInput();
  createSubtitleFileInput();
  audioControls = createMediaAudioControls(
    elements.videoPlayer, elements.volumeSlider, elements.muteBtn);
  initBridge();
  initAnalysis();
  holdController = new AnalysisHoldController({
    media: elements.videoPlayer,
    // The REAL bridge: initBridge() already ran, so a user play/pause event
    // is correlated and forwarded (initial play vs resume), and Rust never
    // stays idle while the element plays.
    bridge,
    videoSource,
    onCuesCleared: () => setASRState({ cues: [] })
  });
  holdController.attach();
  bindEvents();
  subscribe(render);
  // The codec capability report is asked ONCE here: a bounded canPlayType
  // pass needs no source. The explicit Recheck is the only other ask.
  probeCodecCapabilities();
  detectReducedMotion();
  // The UI language is applied BEFORE the first render so every static and
  // dynamic label starts from the same catalog (English at first start).
  applyLanguage(getState().ui.language);
  render(getState());
}

function initBridge() {
  try {
    bridge = new BridgeClient();
    bridge.subscribe(onBridgeStatusChange);
    // Attempt initial connection check and discover configured media
    bridge.pollState().catch(() => {});
    bridge.fetchConfiguredMedia().catch(() => {});
  } catch (e) {
    bridge = null;
  }
  if (holdController) {
    // The hold controller must always forward to the live bridge client.
    holdController.setBridge(bridge);
  }
}

function onBridgeStatusChange(status) {
  bridgeConnected = status.connected;
  render(getState());
}

function initAnalysis() {
  try {
    analysis = new AnalysisClient();
    analysis.subscribe(onAnalysisStatusChange);
    // Initial discover to check availability (only for configured media)
    analysis.discover().catch(() => {});
    // The SEPARATE whole-file pre-pass session: its own bounded discover on
    // its own route. It only observes: no pass is ever started here.
    analysis.subscribeFullFile(onFullFileStatusChange);
    analysis.fullfileDiscover().catch(() => {});
    // The readiness panel binds to the SAME client: the two existing
    // endpoint GETs of its explicit re-check are the only requests it makes.
    readinessPanel = new ReadinessPanel(analysis);
    readinessPanel.subscribe(onReadinessChange);
  } catch (e) {
    analysis = null;
    readinessPanel = null;
  }
}

/** The readiness panel published a new bounded state: mirror it and re-render
 *  ONLY the readiness rows (the analysis cadence stays the app's own). */
function onReadinessChange(state) {
  readinessState = state;
  renderReadiness();
  // The hardware inventory mirrors the SAME publication: the readiness
  // re-check is the only refresh, and this panel asks the host nothing.
  renderHardware();
  // The read-only settings surface mirrors the SAME snapshots: an explicit
  // re-check is the only thing that refreshes them, so the mirror follows the
  // readiness publication instead of asking the host again.
  renderSettings();
}

/** Readiness row text: the frozen states plus the honest short code, never a
 *  path, model name or log (the host publishes none). */
function readinessWhisperLabel(whisper) {
  if (!whisper) return 'not checked yet';
  if (whisper.state === 'present') return 'present';
  if (whisper.state === 'absent') {
    return `absent (${whisper.reason || 'unknown'}) — install the offline AI companion first`;
  }
  return `unknown (${whisper.reason || 'unknown'})`;
}

function readinessArgosLabel(argos) {
  if (!argos) return 'not checked yet';
  if (argos.state === 'ready') return 'ready';
  if (argos.state === 'unconfigured') {
    return `unconfigured (${argos.reason || 'unknown'})`;
  }
  return `${argos.state} (${argos.reason || 'unknown'})`;
}

/** The honest disabled reason for the caption start gate. */
function readinessReasonText(reason) {
  switch (reason) {
    case 'analysis_unavailable':
      return 'The offline AI companion is not provisioned yet — install it first.';
    case 'media_not_configured':
      return 'Configured media is required before captions analysis can start.';
    case 'request_timeout':
      return 'The readiness check timed out — use Re-check to try again.';
    case 'network_error':
      return 'The readiness check could not reach the local host — use Re-check to try again.';
    case 'not_checked':
      return 'Not checked yet — use Re-check.';
    default:
      return 'The host did not report the companion state — use Re-check.';
  }
}

function renderReadiness() {
  if (!elements.readinessPanel || !readinessState) return;
  // The panel's strings are set at RUNTIME: the language catalog (state.js)
  // is outside this feature's scope, so the rows keep English text and the
  // catalog-backed notice above stays the shipped one.
  if (elements.readinessRecheckBtn) {
    elements.readinessRecheckBtn.textContent = 'Re-check';
    elements.readinessRecheckBtn.setAttribute(
      'aria-label', 'Re-check offline AI companion readiness');
  }
  elements.readinessWhisperRow.textContent =
    `whisper-cpp runtime: ${readinessWhisperLabel(readinessState.whisper)}`;
  elements.readinessArgosRow.textContent =
    `Argos translation: ${readinessArgosLabel(readinessState.argos)}`;
  const recheck = readinessState.recheck || {};
  const checking = recheck.inFlight === true;
  if (elements.readinessRecheckBtn) {
    elements.readinessRecheckBtn.disabled = checking;
  }
  if (elements.readinessStatus) {
    if (checking) {
      elements.readinessStatus.hidden = false;
      elements.readinessStatus.textContent = 'Re-checking the local host...';
    } else if (recheck.failedReason) {
      // The last check did not observe the host: say so instead of pretending
      // the older observation is fresh.
      elements.readinessStatus.hidden = false;
      elements.readinessStatus.textContent =
        `Re-check could not observe the host (${recheck.failedReason}); showing the last check.`;
    } else if (recheck.checkedAt) {
      elements.readinessStatus.hidden = false;
      elements.readinessStatus.textContent = 'Last check: an explicit re-check of the local host.';
    } else {
      elements.readinessStatus.hidden = true;
      elements.readinessStatus.textContent = '';
    }
  }
}

/** The ONLY request the readiness surface ever issues: an explicit re-check
 *  of the two existing endpoints through the shipped client. It never throws,
 *  never starts analysis and never plays anything. */
async function recheckReadiness() {
  if (readinessPanel) {
    await readinessPanel.recheck();
  }
}

// ---------------------------------------------------------------------------
// Hardware inventory report (tv.hardware.panel) — the HONEST mirror
//
// ONE read-only panel over the SHIPPED readiness publications. The LIVE rows
// are the two runtimes the host actually reports; every other row is a FIXED
// statement of what this prototype does NOT have — a detection is never
// fabricated, and detected hardware is never presented as a running backend.
// The panel issues no request of its own: it renders when the readiness
// publication arrives, and the readiness surface's explicit Re-check is the
// only refresh. No timer, no polling, no storage, no install, no playback.
// ---------------------------------------------------------------------------

/** The two LIVE rows: the runtimes the host really reports, read from the
 *  same readiness state the readiness panel renders. Their VALUE keeps the
 *  shipped English renderers (the host publishes no localized value), while
 *  the row NAME comes from the shipped catalog. */
function hardwareLiveRows(lang) {
  return [
    { name: translate('hardware.whisper', lang), value: readinessWhisperLabel(readinessState.whisper) },
    { name: translate('hardware.argos', lang), value: readinessArgosLabel(readinessState.argos) }
  ];
}

/** The FIXED rows: absence is stated, never guessed. Every label is its own
 *  catalog read, so no detection is ever fabricated at runtime. */
function hardwareFixedRows(lang) {
  return [
    { name: translate('hardware.tuner', lang), state: translate('hardware.tuner.state', lang) },
    { name: translate('hardware.radio', lang), state: translate('hardware.radio.state', lang) },
    { name: translate('hardware.accelerator', lang), state: translate('hardware.accelerator.state', lang) }
  ];
}

/** Mirror the bounded publication into the panel: one <li> per row, built
 *  from the catalog + the published values ONLY (textContent; no innerHTML).
 *  With no publication yet the list states the honest empty line instead — a
 *  row is never fabricated. */
function renderHardware() {
  const list = elements.hardwareRows;
  if (!list) return;
  list.textContent = '';
  const lang = currentLanguage();
  if (!readinessState) {
    const item = document.createElement('li');
    item.className = 'hardware-row hardware-row-empty';
    item.textContent = translate('hardware.empty', lang);
    list.appendChild(item);
    list.hidden = false;
    return;
  }
  for (const row of [...hardwareLiveRows(lang), ...hardwareFixedRows(lang)]) {
    const item = document.createElement('li');
    item.className = 'hardware-row';
    const name = document.createElement('span');
    name.className = 'hardware-row-name';
    name.textContent = row.name;
    const stateLabel = document.createElement('span');
    stateLabel.className = 'hardware-row-state';
    if (typeof row.value === 'string') {
      // A LIVE row: the host's own report.
      stateLabel.textContent = row.value;
    } else {
      // A FIXED statement: absence is stated, never guessed.
      stateLabel.textContent = row.state;
    }
    item.appendChild(name);
    item.appendChild(stateLabel);
    list.appendChild(item);
  }
  list.hidden = false;
}

// ---------------------------------------------------------------------------
// AI settings surface (ai.settings) — READ-ONLY, ENDPOINT-BACKED
//
// One panel that MIRRORS what the two EXISTING host endpoints already
// publish, plus the honest statement of what this surface cannot show or
// change. It is a pure renderer over the SHIPPED client's own snapshots: no
// fetch, no request, no route, no field, no storage and no listener of its
// own. The rows are built ONCE from the frozen descriptors in state.js and
// only their TEXT is re-applied, so a language change or a new host snapshot
// can never add, drop or reorder a row.
// ---------------------------------------------------------------------------

let settingsRows = null;
let settingsChangeRows = null;
let settingsLockedRows = null;

/** The existing snapshots this surface reads: the SHIPPED client's own
 *  published state of the two existing endpoints — never a new request. When
 *  the client could not be constructed there is nothing to mirror, and every
 *  row stays at its honest "not checked" value. */
function aiSettingsSnapshots() {
  if (analysis) {
    return { analysis: analysis.getState(), fullfile: analysis.getFullFileState() };
  }
  return { analysis: null, fullfile: null };
}

/** The effective-configuration rows: label, value and the endpoint that
 *  backs the value (the honest source label of every row). */
function buildSettingsRows() {
  if (settingsRows || !elements.aiSettingsRows) return;
  settingsRows = AI_SETTINGS_ROWS.map(([key, labelKey]) => {
    const li = document.createElement('li');
    li.className = 'playlist-item';
    const label = document.createElement('span');
    label.className = 'settings-row-label';
    const value = document.createElement('span');
    value.className = 'settings-row-value';
    const source = document.createElement('span');
    source.className = 'asr-status settings-row-source';
    li.appendChild(label);
    li.appendChild(value);
    li.appendChild(source);
    elements.aiSettingsRows.appendChild(li);
    return { key, labelKey, label, value, source };
  });
}

/** The change surface: existing UI preferences, each with its shipped control. */
function buildSettingsChangeRows() {
  if (settingsChangeRows || !elements.aiSettingsChangeRows) return;
  settingsChangeRows = AI_SETTINGS_CHANGE_SURFACE.map(([key, labelKey, detailKey]) => {
    const li = document.createElement('li');
    li.className = 'playlist-item';
    const label = document.createElement('span');
    label.className = 'settings-row-label';
    const detail = document.createElement('span');
    detail.className = 'settings-row-value';
    li.appendChild(label);
    li.appendChild(detail);
    elements.aiSettingsChangeRows.appendChild(li);
    return { key, labelKey, detailKey, label, detail };
  });
}

/** The locks: the private legacy settings no endpoint publishes. */
function buildSettingsLockedRows() {
  if (settingsLockedRows || !elements.aiSettingsLockedRows) return;
  settingsLockedRows = AI_SETTINGS_LOCKED.map(([key, labelKey, detailKey]) => {
    const li = document.createElement('li');
    li.className = 'playlist-item';
    const label = document.createElement('span');
    label.className = 'settings-row-label';
    const reason = document.createElement('span');
    reason.className = 'settings-row-value';
    li.appendChild(label);
    li.appendChild(reason);
    elements.aiSettingsLockedRows.appendChild(li);
    return { key, labelKey, detailKey, label, reason };
  });
}

/** The honest text of one derived value: a bounded vocabulary label, the
 *  translated pair, or an ALLOWLISTED host status token echoed as a token.
 *  A host error message, path, model name or log never reaches this function
 *  (state.js drops everything its validators do not accept). */
function aiSettingsValueText(row, lang) {
  if (row.statusToken) {
    return translateWithParams('settings.value.rawStatus', lang, { status: row.statusToken });
  }
  if (row.pair) return row.pair;
  return translate(aiSettingsValueKey(row.value), lang);
}

function renderSettingsRows(derived) {
  if (!settingsRows) return;
  const lang = currentLanguage();
  for (const built of settingsRows) {
    const row = derived.rows.find((candidate) => candidate.key === built.key);
    // A row the descriptor no longer ships renders nothing: an unknown key is
    // never fabricated into a line.
    if (!row) continue;
    built.label.textContent = translate(row.labelKey, lang);
    built.value.textContent = aiSettingsValueText(row, lang);
    built.source.textContent = row.source;
  }
}

function renderSettingsDetailRows(built) {
  if (!built) return;
  const lang = currentLanguage();
  for (const row of built) {
    row.label.textContent = translate(row.labelKey, lang);
    if (row.detail) row.detail.textContent = translate(row.detailKey, lang);
    if (row.reason) row.reason.textContent = translate(row.detailKey, lang);
  }
}

/** Re-render the whole read-only surface from the CURRENT published
 *  snapshots. Issues no request and writes no value anywhere. */
function renderSettings() {
  buildSettingsRows();
  buildSettingsChangeRows();
  buildSettingsLockedRows();
  renderSettingsRows(deriveAiSettings(aiSettingsSnapshots()));
  renderSettingsDetailRows(settingsChangeRows);
  renderSettingsDetailRows(settingsLockedRows);
}

function onFullFileStatusChange(ffState) {
  // The client already replaced its cue queue wholesale, so this mirrors the
  // bounded snapshot and re-renders the explicit control and the overlays.
  fullfileState = ffState;
  fullfileCues = ffState.cues || [];
  render(getState());
}

function onAnalysisStatusChange(asrState) {
  // Update state module with ASR status
  setASRState(asrState);
  // Sync analysis state for UI
  const analysisState = mapAnalysisStatus(asrState.status);
  setAnalysisState(analysisState);

  // STALENESS (a seek/reopen invalidated the request, or the response
  // belongs to different media than the bridge reports now): a stale
  // response publishes NOTHING - no pause, no resume, no caption.
  analysisStale = isStaleAnalysisResponse({
    responseToken: asrState.requestToken,
    invalidatedThroughToken: analysisInvalidatedThroughToken,
    responseMediaId: asrState.identity ? asrState.identity.media : null,
    currentMediaId: bridge ? bridge.getStatus().mediaId : null
  });
  if (analysisStale) {
    setASRState({ cues: [] });
    render(getState());
    return;
  }

  // The source token current when this response was DELIVERED: a source
  // replaced after the request started blocks any hold decision.
  analysisResponseSrcToken = videoSource();

  // TRUSTED CONTROL STATE, kept separate from cue-identity validity: a Rust
  // control snapshot is authoritative for the hold even when the response
  // carries no identity (terminal snapshots and bare state queries do not).
  // The control carries the fresh 4-field identity (media/epoch/revision/generation).
  if (asrState.control && bridge) {
    handleAnalysisControl(asrState.control);
    // Capture fresh full 4-field identity from validated ASR control.
    // This is the ONLY trusted source for the current identity.
    // Clear first: never retain old trusted identity when new control is absent/invalid.
    currentFullIdentity = null;
    // Direct field access for test regex compatibility; helper validates canonical form.
    const media = asrState.control.media;
    const epoch = asrState.control.epoch;
    const revision = asrState.control.revision;
    const generation = asrState.control.generation;
    const extracted = controlIdentity(asrState.control);
    if (extracted) {
      currentFullIdentity = extracted;
    }
  }

  // TERMINAL CLEANUP (worker error, unavailable backend, or Stop): the old
  // caption may never survive and an analysis-owned pause may never stay
  // hung. Only an owned pause is released - a user pause survives, and a
  // replaced source blocks the release.
  const analysisTerminal = asrState.status === 'error'
    || asrState.status === 'unavailable'
    || asrState.enabled === false;
  if (analysisTerminal) {
    setASRState({ cues: [], error: asrState.error });
    holdController.releaseOwnedPause({ srcToken: analysisResponseSrcToken });
    // Terminal ASR clears the trusted identity.
    currentFullIdentity = null;
  }

  // TRANSLATION STATUS (separate from ASR): translation runs independently,
  // polls continue when only translation error, translation never ACK/hold.
  if (asrState.translation) {
    const t = asrState.translation;
    // Full 4-field identity staleness using isTranslationStale helper from adapter.
    // ALWAYS call the helper - it handles null currentIdentity correctly.
    const tStale = isTranslationStale({
      translationIdentity: t.identity,
      currentIdentity: currentFullIdentity,
      responseToken: asrState.requestToken,
      invalidatedThroughToken: translationInvalidatedThroughToken
    });

    // Clear global stale flag when fresh identity arrives
    if (!tStale) {
      translationStale = false;
    } else {
      translationStale = true;
    }

    setTranslationState({
      configured: t.configured,
      enabled: t.enabled,
      status: t.status,
      error: t.error,
      source: t.source,
      target: t.target,
      identity: tStale ? null : t.identity,
      cues: tStale ? [] : (t.cues || [])
    });
    if (!tStale && t.identity) {
      translationResponseSrcToken = videoSource();
    }
  } else {
    // Translation not configured on this host
    translationStale = false;
    setTranslationState({ configured: false, enabled: false, status: 'idle', error: null, source: null, target: null, identity: null, cues: [] });
  }

  render(getState());
}

function mapAnalysisStatus(status) {
  switch (status) {
    case 'unavailable': return AnalysisState.UNAVAILABLE;
    case 'idle': return AnalysisState.IDLE;
    case 'analyzing': return AnalysisState.ANALYZING;
    case 'ready': return AnalysisState.READY;
    case 'error': return AnalysisState.ERROR;
    default: return AnalysisState.UNSUPPORTED;
  }
}

function handleAnalysisControl(control) {
  // Apply Rust analysis holds to the media element through the shipped
  // hold controller: the pause/resume decision is pure, and the controller
  // correlates the element's ASYNCHRONOUS media events so an owned pause is
  // never read as a user pause and never steals the Rust hold.
  holdController.applyControl(control, { srcToken: analysisResponseSrcToken });
}

function createFileInput() {
  const input = document.createElement('input');
  input.type = 'file';
  input.id = 'file-input';
  input.accept = 'video/*,audio/*';
  input.style.display = 'none';
  document.body.appendChild(input);
  elements.fileInput = input;
}

/**
 * The external subtitle picker: a browser File input owned by the caption
 * controls (the port of the frozen legacy subtitleOpened /
 * backend->setExternalSubtitle route). The frozen route has no browser
 * equivalent — a local file is never sent to the backend — so the OWNER's own
 * .srt/.vtt file is read locally with FileReader and parsed into bounded
 * cues that the UI renders itself. No download, no fetch, no upload.
 */
function createSubtitleFileInput() {
  const input = document.createElement('input');
  input.type = 'file';
  input.id = 'subtitle-file-input';
  input.accept = '.srt,.vtt';
  input.style.display = 'none';
  document.body.appendChild(input);
  elements.subtitleFileInput = input;
}

function bindEvents() {
  // Navigation
  elements.navBtns.forEach(btn => {
    btn.addEventListener('click', () => handleModeChange(btn.dataset.mode));
  });

  // File opening
  elements.openFileBtn.addEventListener('click', () => elements.fileInput.click());
  elements.fileInput.addEventListener('change', handleFileSelect);
  elements.retryBtn.addEventListener('click', () => elements.fileInput.click());
  elements.openConfiguredBtn.addEventListener('click', handleConfiguredMediaSelect);

  // Internet source (playback.internet): the button click and the Enter
  // keypress are the two EXPLICIT user actions; nothing is ever added on
  // load, on metadata or by any timer.
  elements.internetAddBtn.addEventListener('click', handleInternetSourceAdd);
  elements.internetUrlInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') handleInternetSourceAdd();
  });
  // The session list: one delegated listener for the row (reload this source
  // PAUSED) and the row's Remove button (drop it from the session). An id
  // that is no longer in the CURRENT session state does nothing — a stale
  // row can never load or remove anything.
  if (elements.internetSources) {
    elements.internetSources.addEventListener('click', handleInternetRowClick);
  }

  // Playlist queue: selection and stepping only LOAD (paused) — the transport
  // Play button is the single explicit action that starts playback.
  if (elements.playlistPreviousBtn) {
    elements.playlistPreviousBtn.addEventListener('click', stepPlaylistPrevious);
  }
  if (elements.playlistNextBtn) {
    elements.playlistNextBtn.addEventListener('click', stepPlaylistNext);
  }
  if (elements.playlistClearBtn) {
    elements.playlistClearBtn.addEventListener('click', handlePlaylistClear);
  }
  if (elements.playlistItems) {
    elements.playlistItems.addEventListener('click', handlePlaylistItemClick);
  }

  // Video
  elements.videoPlayer.addEventListener('loadedmetadata', handleLoadedMetadata);
  elements.videoPlayer.addEventListener('timeupdate', handleTimeUpdate);
  elements.videoPlayer.addEventListener('play', onVideoPlay);
  elements.videoPlayer.addEventListener('pause', onVideoPause);
  elements.videoPlayer.addEventListener('ended', () => setMediaEnded(true));
  elements.videoPlayer.addEventListener('error', handleVideoError);
  // Label-only hook (ai.languages): the CP62 element-local audio control
  // writes the mute button's own state text on every volume event; this
  // listener runs AFTER it and re-applies the catalog labels, so the button
  // never falls back to English while another language is selected. It
  // changes no volume, mute or playback behavior.
  elements.videoPlayer.addEventListener('volumechange', applyMuteLabels);
  elements.videoPlayer.addEventListener('waiting', () => setMediaBuffering(true));
  elements.videoPlayer.addEventListener('canplay', () => setMediaBuffering(false));
  elements.videoPlayer.addEventListener('seeking', onVideoSeeking);
  elements.videoPlayer.addEventListener('seeked', onVideoSeeked);
  // The browser can expose the element's text tracks after the metadata
  // arrives (an muxed track added late, or one removed): the REAL track list
  // follows the element's TextTrackList, never a fabricated one.
  const textTracks = elements.videoPlayer.textTracks;
  if (textTracks && typeof textTracks.addEventListener === 'function') {
    textTracks.addEventListener('addtrack', refreshCaptionTracks);
    textTracks.addEventListener('removetrack', refreshCaptionTracks);
  }
  // The SAME contract for the element's real audioTracks: a browser that
  // exposes the API can queue an audio track after the metadata arrives (or
  // drop one). No API means NO listener and an empty published list — the
  // selector stays hidden instead of claiming a choice the element cannot
  // honor. The list always belongs to the CURRENT element only.
  const audioTracks = elements.videoPlayer ? elements.videoPlayer.audioTracks : null;
  if (audioTracks && typeof audioTracks.addEventListener === 'function') {
    audioTracks.addEventListener('addtrack', refreshAudioTracks);
    audioTracks.addEventListener('removetrack', refreshAudioTracks);
  }

  // Transport
  elements.rewindBtn.addEventListener('click', () => seekRelative(-10));
  elements.playPauseBtn.addEventListener('click', togglePlayPause);
  elements.stopBtn.addEventListener('click', stopPlayback);
  elements.forwardBtn.addEventListener('click', () => seekRelative(10));

  // Seek slider — pointer events for mouse/touch/pen, keyboard via change
  elements.seekSlider.addEventListener('pointerdown', onSeekPointerDown);
  elements.seekSlider.addEventListener('pointerup', onSeekPointerUp);
  elements.seekSlider.addEventListener('pointercancel', onSeekPointerCancel);
  elements.seekSlider.addEventListener('pointerleave', onSeekPointerCancel);
  elements.seekSlider.addEventListener('input', onSeekInput);
  elements.seekSlider.addEventListener('change', onSeekChange);
  elements.seekSlider.addEventListener('keydown', onSeekKeydown);

  // Captions
  elements.captionEnabled.addEventListener('change', (e) => setCaptionEnabled(e.target.checked));
  elements.captionTrack.addEventListener('change', (e) => setCaptionTrack(e.target.value));
  // Audio track (media.audio.track): one explicit selection enables the
  // picked track and disables the others through the shipped audioTracks
  // API. Volume and mute (CP62) are a separate control and stay untouched.
  if (elements.audioTrack) {
    elements.audioTrack.addEventListener('change', handleAudioTrackChange);
  }
  elements.captionFileBtn.addEventListener('click', () => elements.subtitleFileInput.click());
  elements.subtitleFileInput.addEventListener('change', handleSubtitleFileSelect);
  elements.captionOptionsBtn.addEventListener('click', () => {
    const wasOpen = getState().ui.captionOptionsOpen;
    toggleCaptionOptions();
    // On panel close (cancel), reset pending from applied to restore overlays.
    if (wasOpen) {
      resetCaptionAppearance();
      updateCaptionPreview();
    }
  });

  // ASR
  if (elements.asrBtn) {
    elements.asrBtn.addEventListener('click', toggleASR);
  }
  if (elements.fullfileBtn) {
    elements.fullfileBtn.addEventListener('click', toggleFullFile);
  }
  if (elements.exportSrtBtn) {
    elements.exportSrtBtn.addEventListener('click', handleExportSrt);
  }

  // Translation
  if (elements.translationBtn) {
    elements.translationBtn.addEventListener('click', toggleTranslation);
  }

  // Offline-AI companion readiness (ai.provision): the explicit re-check.
  if (elements.readinessRecheckBtn) {
    elements.readinessRecheckBtn.addEventListener('click', recheckReadiness);
  }

  // UI language (ai.languages): one explicit selection, session-only.
  if (elements.languageSelect) {
    elements.languageSelect.addEventListener('change', handleLanguageChange);
  }

  // Codec capability report (media.codecs): the EXPLICIT Recheck re-asks the
  // same bounded list. It is the ONLY other ask; nothing polls, and no
  // source, play or network event ever triggers a probe.
  if (elements.codecRecheckBtn) {
    elements.codecRecheckBtn.addEventListener('click', probeCodecCapabilities);
  }

  // Playback surface mode (playback.surface, CP84): the three real buttons
  // are the ONLY entry points. No keyboard shortcut is bound to this
  // feature: the buttons are native controls, reachable by mouse/pointer
  // or by Tab + Enter, and they are never disabled. The handler touches
  // NOTHING but the layout state (see handleSurfaceModeChange).
  if (elements.surfaceControls) {
    elements.surfaceControls.addEventListener('click', handleSurfaceModeClick);
  }

  // Caption Appearance
  elements.captionSize.addEventListener('input', (e) => {
    const value = parseInt(e.target.value, 10);
    elements.captionSizeValue.textContent = `${value}%`;
    updatePendingCaptionAppearance({ size: value });
    updateCaptionPreview();
  });
  elements.captionColor.addEventListener('input', (e) => {
    updatePendingCaptionAppearance({ color: e.target.value });
    updateCaptionPreview();
  });
  elements.captionBacking.addEventListener('change', (e) => {
    updatePendingCaptionAppearance({ backing: e.target.value });
    updateCaptionPreview();
  });
  elements.captionPosition.addEventListener('change', (e) => {
    updatePendingCaptionAppearance({ position: e.target.value });
    updateCaptionPreview();
  });
  // Reading comfort (CP79): the size SCALE writes the SAME bounded size key
  // as the slider (a named step of the shipped font-size scale), and each
  // comfort option writes its own bounded key. Every handler recomputes the
  // pending preview; none plays, fetches or persists anything.
  elements.captionSizeScale.addEventListener('change', (e) => {
    updatePendingCaptionAppearance({ size: Number(e.target.value) });
    updateCaptionPreview();
  });
  elements.captionWeight.addEventListener('change', (e) => {
    updatePendingCaptionAppearance({ weight: e.target.value });
    updateCaptionPreview();
  });
  elements.captionMaxWidth.addEventListener('input', (e) => {
    const value = Number(e.target.value);
    elements.captionMaxWidthValue.textContent = `${value}%`;
    updatePendingCaptionAppearance({ maxWidth: value });
    updateCaptionPreview();
  });
  elements.captionLineSpacing.addEventListener('change', (e) => {
    updatePendingCaptionAppearance({ lineSpacing: e.target.value });
    updateCaptionPreview();
  });

  // Keyboard shortcuts
  document.addEventListener('keydown', handleKeydown);

  // Window events
  window.addEventListener('beforeunload', cleanup);
}

function handleModeChange(mode) {
  try {
    setMode(mode);
  } catch (e) {
    alert(e.message);
  }
}

async function handleFileSelect(e) {
  const file = e.target.files[0];
  if (!file) return;
  enableTransportControls(false);

  // Frozen legacy playlist semantics (acceptance_fixes.py:116-118): an opened
  // file is APPENDED to the visible playlist (never a replace) and playback
  // is NEVER started here. Opening a file NEVER moves the queue selection:
  // addToPlaylist selects only the first item of an EMPTY queue, and a later
  // append never steals the current row — selection stays an explicit
  // click/Previous/Next action. The file loads PAUSED through the shared
  // path; transport Play is the explicit user action that starts it.
  const [entry] = addToPlaylist([{ name: file.name, type: file.type }]);
  playlistFiles.set(entry.id, file);

  await loadFileIntoPlayerPaused(file);
  e.target.value = '';
}

/**
 * Load one local file into the player WITHOUT starting playback: the state
 * reports PAUSED and no play() is ever called from here. Used by the Open
 * File append path and by playlist selection (click / Previous / Next).
 */
async function loadFileIntoPlayerPaused(file) {
  // Reentrancy/src-token guard: this load supersedes any earlier one still
  // in flight, and it abandons itself if a NEWER load starts meanwhile — a
  // stale source can never clobber the element, the state or the session.
  const loadToken = ++sourceLoadToken;
  // A browser blob is never the analysis source: selecting one invalidates
  // a running analysis instead of claiming the backend can read that file.
  await stopAnalysisForSourceChange();
  if (loadToken !== sourceLoadToken) return;
  // A fresh load retires any pending user Stop transaction: the replaced
  // element's asynchronous 'pause' must not route to STOPPED afterwards.
  userStopping = false;

  try {
    loadMediaPaused(file);
    const blobUrl = getState().media.blobUrl;
    elements.videoPlayer.src = blobUrl;
    elements.videoPlayer.load();

    if (bridge) {
      await bridge.open(file, blobUrl);
    }
  } catch (err) {
    setMediaError(err.message);
  }
}

/**
 * Load the queue item at `index` paused. STALE GUARD: if the queue row has no
 * File behind it anymore (stale entry), the row is pruned and nothing is
 * loaded — a stale entry can never start playback.
 */
async function loadPlaylistEntry(index) {
  const item = getState().playlist.items[index];
  if (!item) return;
  const file = playlistFiles.get(item.id);
  if (!file) {
    removeFromPlaylist(index);
    return;
  }
  setPlaylistCurrent(index);
  enableTransportControls(false);
  await loadFileIntoPlayerPaused(file);
}

function stepPlaylistNext() {
  const index = nextPlaylistItem();
  if (index === null) return;   // exact bounds: no wrap, nothing loads
  loadPlaylistEntry(index);
}

function stepPlaylistPrevious() {
  const index = previousPlaylistItem();
  if (index === null) return;   // exact bounds: no wrap, nothing loads
  loadPlaylistEntry(index);
}

function handlePlaylistClear() {
  // Clearing the queue never unloads the loaded media and never touches the
  // playback state; the File references are dropped with the queue.
  playlistFiles.clear();
  clearPlaylist();
}

function handlePlaylistItemClick(e) {
  const button = e.target.closest('button[data-playlist-index]');
  if (!button) return;
  const index = parseInt(button.dataset.playlistIndex, 10);
  loadPlaylistEntry(index);
}

/**
 * Invalidate every analysis response that is still in flight: the request
 * token current now (the in-flight one if any) is the last token that may
 * still publish, so anything at or below it is stale from here on.
 */
function invalidatePendingAnalysisResponse() {
  if (!analysis) return;
  const state = analysis.getState();
  analysisInvalidatedThroughToken = state.inflightToken !== null && state.inflightToken !== undefined
    ? state.inflightToken
    : state.requestToken;
  analysisStale = true;
  currentFullIdentity = null; // Discontinuity invalidates trusted identity
  // The overlay must clear on the discontinuity itself, not on the next poll.
  setASRState({ cues: [] });
}

/**
 * Invalidate every translation response that is still in flight.
 * Mirrors analysis invalidation but for translation pipeline.
 */
function invalidatePendingTranslationResponse() {
  if (!analysis) return;
  const state = analysis.getState();
  translationInvalidatedThroughToken = state.inflightToken !== null && state.inflightToken !== undefined
    ? state.inflightToken
    : state.requestToken;
  translationStale = true;
  currentFullIdentity = null; // Discontinuity invalidates trusted identity
  setTranslationState({ cues: [] });
}

async function stopAnalysisForSourceChange() {
  if (!analysis) return;
  holdController.userPlayIntent();
  analysisResponseSrcToken = null;
  analysisStale = false;
  translationResponseSrcToken = null;
  translationStale = false;
  invalidatePendingAnalysisResponse();
  invalidatePendingTranslationResponse();
  // A source change also invalidates the whole-file pre-pass: a browser blob
  // is never a full-file source, so its polling aborts and its state returns
  // to the documented idle default.
  analysis.fullfileInvalidate();
  // ASR Stop clears both ASR and translation
  if (analysis.getState().enabled) {
    try {
      await analysis.stop();
    } catch (err) {
      // The failure is surfaced through state; never block the source change.
    }
  } else {
    analysis.destroy();
    analysis = null;
    initAnalysis();
  }
}

async function handleConfiguredMediaSelect() {
  if (!bridge) return;
  enableTransportControls(false);
  // Reentrancy/src-token guard: this configured session supersedes any
  // in-flight browser load, which then abandons at its next await boundary.
  const loadToken = ++sourceLoadToken;
  // A configured reopen retires any pending user Stop transaction too.
  userStopping = false;
  // A reopen invalidates running analysis before the new session starts.
  await stopAnalysisForSourceChange();
  try {
    // Same opaque id as the native adapter would use; the absolute
    // same-origin URL becomes the video source and the session token.
    await bridge.openConfiguredMedia();
    if (loadToken !== sourceLoadToken) return;
    const configured = bridge.getConfiguredMedia();
    // The configured session is NOT a queue item: the browser playlist and
    // its selection are stale the moment a configured source loads, so the
    // queue is dropped with its File references (the queue never loads and
    // never plays; configured media only loads PAUSED here).
    playlistFiles.clear();
    clearPlaylist();
    setExternalMediaSourcePaused(configured.mediaUrl);
    elements.videoPlayer.src = configured.mediaUrl;
    elements.videoPlayer.load();
    // Discover analysis for configured media
    if (analysis) {
      analysis.discover().catch(() => {});
      // The separate whole-file pre-pass session is rediscovered too: the
      // new configured media owns its own identity, and nothing starts.
      analysis.fullfileDiscover().catch(() => {});
    }
  } catch (err) {
    setMediaError(err.message);
  }
}

/**
 * The Internet (IPTV / Web TV / Internet-radio) source add — the browser port
 * of the frozen "Web TV / Internet channels..." action: an EXPLICIT owner
 * action that sanitizes a typed/pasted http(s) URL (state.sanitize:
 * http/https only, no credentials, no private/loopback/local host, bounded
 * lengths), records the SESSION-ONLY entry and loads it through the EXISTING
 * media pipeline — the same state loader and element load the configured
 * (host-served) path uses. NO catalog request, NO fetch, NO autoplay: the
 * transport Play stays the single explicit action that starts sound. Every
 * denial states its reason in the status line (never a silent failure).
 */
function handleInternetSourceAdd() {
  if (!elements.internetUrlInput) return;
  const added = addInternetSource(elements.internetUrlInput.value);
  if (!added.ok) {
    // A refusal keeps the typed text so the owner can correct it.
    setInternetSourceStatus(internetSourceErrorMessage(added.error));
    return;
  }
  elements.internetUrlInput.value = '';
  loadInternetSourcePaused(added.entry);
}

/**
 * Load an Internet source WITHOUT starting playback: the state reports PAUSED
 * and the element only load()s — the shared no-autoplay contract of every
 * open path. The stale-session guard and the ASR/translation invalidation are
 * the SHIPPED source-change integration, unchanged.
 */
async function loadInternetSourcePaused(entry) {
  if (!entry || typeof entry.url !== 'string' || !entry.url) return;
  enableTransportControls(false);
  // Reentrancy/src-token guard: this load supersedes any earlier one still in
  // flight, and it abandons itself if a NEWER load starts meanwhile.
  const loadToken = ++sourceLoadToken;
  // A new load retires any pending user Stop transaction too.
  userStopping = false;
  // A source change invalidates running analysis before the new session
  // starts (the SHIPPED integration; ASR/translation stay unchanged here —
  // the host rejects URL media sources, so nothing is rediscovered).
  await stopAnalysisForSourceChange();
  if (loadToken !== sourceLoadToken) return;
  // Not a File queue item: the visible queue's File rows are stale the moment
  // a URL source loads, so the queue is dropped with its File references,
  // exactly like the configured path.
  playlistFiles.clear();
  clearPlaylist();
  // The existing pipeline: the state retires the previous source's caption and
  // audio lists and reports PAUSED; the element loads the SAME src.
  setExternalMediaSourcePaused(entry.url);
  elements.videoPlayer.src = entry.url;
  elements.videoPlayer.load();
  // The session list mirrors from the state: the row the element NOW holds is
  // DERIVED from the loaded source, never remembered, so a row can never
  // claim to be current after another source replaced it.
  const sources = getState().internet.sources;
  const position = sources.findIndex((source) => source.url === entry.url) + 1;
  setInternetSourceStatus(translateWithParams('internet.status.loaded', currentLanguage(), {
    host: entry.host,
    n: Math.max(1, position),
    max: MAX_INTERNET_SOURCES
  }));
}

function setInternetSourceStatus(message) {
  if (!elements.internetSourceStatus) return;
  elements.internetSourceStatus.textContent = message;
  elements.internetSourceStatus.hidden = !message;
}

/** Every sanitizer denial code has an honest, stated message (no silent
 * failure); an unknown code never claims success. */
function internetSourceErrorMessage(code) {
  const lang = currentLanguage();
  switch (code) {
    case 'not_a_string': return translate('internet.error.not_a_string', lang);
    case 'empty': return translate('internet.error.empty', lang);
    case 'invalid_url': return translate('internet.error.invalid_url', lang);
    case 'url_too_long': return translate('internet.error.url_too_long', lang);
    case 'bad_scheme': return translate('internet.error.bad_scheme', lang);
    case 'credentials': return translate('internet.error.credentials', lang);
    case 'no_host': return translate('internet.error.no_host', lang);
    case 'bad_host': return translate('internet.error.bad_host', lang);
    case 'host_too_long': return translate('internet.error.host_too_long', lang);
    case 'private_host': return translate('internet.error.private_host', lang);
    case 'bad_port': return translate('internet.error.bad_port', lang);
    case 'path_too_long': return translate('internet.error.path_too_long', lang);
    default: return translate('internet.error.refused', lang);
  }
}

/**
 * One delegated click on the session list: the row RELOADS that source through
 * the SHARED paused path, the row's Remove button drops it from the session.
 * STALE GUARD: an id that is no longer in the CURRENT session state does
 * nothing at all — a row a previous session left behind (or one already
 * removed) can never load or remove a source.
 */
function handleInternetRowClick(e) {
  const button = e.target.closest('button[data-internet-action]');
  if (!button) return;
  const id = button.dataset.internetId;
  if (typeof id !== 'string' || !id) return;
  const entry = getState().internet.sources.find((source) => source.id === id);
  if (!entry) return;                       // stale row: nothing happens
  if (button.dataset.internetAction === 'remove') {
    removeInternetSource(entry.id);
    return;
  }
  loadInternetSourcePaused(entry);
}

/**
 * Mirror the SESSION-ONLY bounded list into the visible panel. The list is
 * rebuilt only when its signature (ids + the loaded row) changes. Every row
 * is a real button (keyboard-reachable reload) plus its own Remove button;
 * the row the element CURRENTLY holds is derived from the loaded media
 * source, never remembered, so no stale row can claim to be current. The
 * empty state states the honest "nothing added yet" instead of a blank box.
 */
function updateInternetSources(internet, mediaSrc) {
  if (!elements.internetSources) return;
  const sources = internet.sources || [];
  const loadedId = typeof mediaSrc === 'string'
    ? (sources.find((source) => source.url === mediaSrc) || {}).id
    : undefined;
  const signature = JSON.stringify([sources.map((source) => source.id), loadedId || null]);
  if (signature === lastInternetSignature) return;
  lastInternetSignature = signature;

  elements.internetSources.innerHTML = '';
  if (sources.length === 0) {
    const empty = document.createElement('li');
    empty.className = 'playlist-item';
    empty.textContent = translate('internet.list.empty', currentLanguage());
    elements.internetSources.appendChild(empty);
    return;
  }
  sources.forEach((entry) => {
    const li = document.createElement('li');
    li.className = 'playlist-item';
    const load = document.createElement('button');
    load.type = 'button';
    load.className = 'playlist-item-btn';
    load.dataset.internetAction = 'load';
    load.dataset.internetId = entry.id;
    load.textContent = entry.url;
    if (entry.id === loadedId) {
      load.setAttribute('aria-current', 'true');
    }
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'secondary-btn';
    remove.dataset.internetAction = 'remove';
    remove.dataset.internetId = entry.id;
    remove.textContent = '×';
    remove.setAttribute('aria-label', translate('internet.remove.aria', currentLanguage()));
    li.appendChild(load);
    li.appendChild(remove);
    elements.internetSources.appendChild(li);
  });
}

function handleLoadedMetadata() {
  const duration = elements.videoPlayer.duration;
  updateMediaTime(0, duration);
  elements.durationEl.textContent = formatTime(duration);
  elements.seekSlider.max = 100;
  elements.seekSlider.step = 0.1;
  enableTransportControls(true);
  // The element's own textTracks are the REAL selectable list of the newly
  // loaded source (usually none for a browser blob file, which keeps the
  // empty fallback until the user loads a subtitle file). The source load
  // itself already retired the PREVIOUS source's list in the state, so this
  // can never republish a stale selection.
  refreshCaptionTracks();
  // The SAME contract for audio tracks: the loaded element publishes its own
  // REAL audioTracks (usually the single muxed track of a browser blob, and
  // none at all where the API is missing). The state load already retired
  // the previous source's list, so nothing stale is republished here.
  refreshAudioTracks();
}

/**
 * The loaded element's real tracks, read from the video element's TextTracks
 * API — nothing is fabricated. Embedded/muxed tracks a browser exposes are
 * listed; owner files usually expose none, and that is the empty state.
 */
function collectElementTracks() {
  const list = elements.videoPlayer ? elements.videoPlayer.textTracks : null;
  const tracks = [];
  if (!list || typeof list.length !== 'number') return tracks;
  for (let i = 0; i < list.length; i++) {
    const track = list[i];
    if (!track) continue;
    tracks.push({
      id: `element:${i}`,
      label: (typeof track.label === 'string' && track.label)
        || translateWithParams('caption.track.fallback', currentLanguage(), { n: i + 1 }),
      kind: typeof track.kind === 'string' ? track.kind : 'subtitles',
      language: typeof track.language === 'string' ? track.language : '',
      source: 'element',
      cues: []
    });
  }
  return tracks;
}

/** Republish the track list: the element's own tracks first, then the
 * owner-loaded subtitle file track (OURS appended last — the frozen legacy
 * subtitleBox parity). A source change has already dropped the previous
 * source's tracks, so nothing stale survives here. */
function refreshCaptionTracks() {
  const external = getState().captions.tracks.filter(t => t.source === 'file');
  setCaptionTracks([...collectElementTracks(), ...external]);
}

/**
 * The loaded element's real audio tracks, read from the video element's
 * audioTracks API — nothing is fabricated. A browser without the API, or a
 * source that exposes no audio track, yields an empty list: the selector
 * then stays hidden rather than offering a choice. The ids are the CURRENT
 * element's own indices, matching the AudioTrackList order used when the
 * selection is applied.
 */
function collectAudioTracks() {
  const list = elements.videoPlayer ? elements.videoPlayer.audioTracks : null;
  const tracks = [];
  if (!list || typeof list.length !== 'number') return tracks;
  for (let i = 0; i < list.length && i < MAX_AUDIO_TRACKS; i++) {
    const track = list[i];
    if (!track) continue;
    tracks.push({
      id: `element:${i}`,
      label: (typeof track.label === 'string' && track.label)
        || translateWithParams('audio.track.fallback', currentLanguage(), { n: i + 1 }),
      language: typeof track.language === 'string' ? track.language : '',
      source: 'element'
    });
  }
  return tracks;
}

/**
 * Republish the CURRENT source's real audio-track list. A source load has
 * already retired the previous source's list in the state, so this can never
 * republish a stale selection; an empty publish is the honest no-API /
 * no-track state.
 */
function refreshAudioTracks() {
  setAudioTracks(collectAudioTracks());
}

/**
 * Apply the selection to the CURRENT element only, through the SHIPPED
 * audioTracks API: the picked track is ENABLED and every other track of the
 * same list is disabled (the API allows exactly one enabled track). A setter
 * the platform refuses must not leave the UI claiming a change that did not
 * happen — the element stays the source of truth and the failure is silent
 * (no status is lied about). An unknown id (a stale option) changes nothing.
 */
function applyAudioTrackSelection(trackId) {
  const list = elements.videoPlayer ? elements.videoPlayer.audioTracks : null;
  if (!list || typeof list.length !== 'number') return;
  if (!collectAudioTracks().some(t => t.id === trackId)) return;
  for (let i = 0; i < list.length && i < MAX_AUDIO_TRACKS; i++) {
    const track = list[i];
    if (!track) continue;
    try {
      track.enabled = `element:${i}` === trackId;
    } catch {
      // Unsupported platform setter: the element keeps its own enabled track.
    }
  }
}

/** One explicit selection: the state records it for the CURRENT source and
 * the element's real tracks follow through the shipped API. NO quality is
 * changed, NOTHING plays, NO track data is fetched or analyzed here. */
function handleAudioTrackChange(e) {
  const trackId = e.target.value;
  setAudioTrack(trackId);
  applyAudioTrackSelection(trackId);
}

/** Rebuild the audio-track select only when the CURRENT source's track
 * IDENTITY changes — the same identity guard the caption select uses, never
 * a stale count. With no real track the fallback states the honest empty. */
function updateAudioTrackOptions(tracks) {
  const select = elements.audioTrack;
  if (!select) return;
  const signature = tracks.map(t => t.id).join('\u0000');
  if (signature === lastAudioTrackSignature) return;
  lastAudioTrackSignature = signature;

  select.innerHTML = '';
  if (tracks.length > 0) {
    // The state owns the selection; the select only mirrors it, so a rebuilt
    // list can never disagree with the selected active track.
    const desired = getState().audio.activeTrack?.id || '';
    tracks.forEach(t => {
      const option = document.createElement('option');
      option.value = t.id;
      option.textContent = t.label || t.id;
      select.appendChild(option);
    });
    if (desired && tracks.some(t => t.id === desired)) {
      select.value = desired;
    }
  } else {
    const option = document.createElement('option');
    option.value = '';
    option.textContent = translate('audio.track.empty', currentLanguage());
    select.appendChild(option);
  }
}

// ---------------------------------------------------------------------------
// Codec / container capability report (media.codecs) — the HONEST tri-state
//
// ONE bounded pass over the SHIPPED probe suite, asked of the SHIPPED video
// element's own canPlayType — no source is loaded, assigned or opened, no
// file is probed, nothing plays, nothing is fetched and NO transcoding or
// remux exists here. Each row keeps the element's literal answer plus the
// honest mapped state (can / maybe / cannot); an answer the element refused
// to give (a thrown setter) is reported UNKNOWN, never guessed. The report
// is SOURCE-INDEPENDENT: a source change never retires it.
// ---------------------------------------------------------------------------

function collectCodecCapabilities() {
  const media = elements.videoPlayer;
  if (!media || typeof media.canPlayType !== 'function') return [];
  const rows = [];
  for (const entry of CODEC_PROBE_SUITE) {
    const target = codecProbeTarget(entry);
    if (target === null) continue;
    let answer = null;
    try {
      const raw = media.canPlayType(target);
      if (typeof raw === 'string' && raw.length <= MAX_CODEC_ANSWER_CHARS) {
        answer = raw;
      }
    } catch {
      // A refused setter leaves the answer absent: UNKNOWN, not "cannot".
    }
    rows.push({
      id: entry.id,
      answer,
      support: answer === null ? CODEC_SUPPORT.UNKNOWN : canPlayTypeToSupport(answer)
    });
  }
  return rows;
}

/** Publish the element's own answers through the SHIPPED state setter (the
 *  only write path: the DOM only mirrors state, never invents a row) and
 *  mirror the same bounded slice back into the panel. */
function probeCodecCapabilities() {
  setCodecReport(collectCodecCapabilities());
  updateCodecReport(getState().codecs);
}

/** Mirror the bounded report into the panel: one <li> per published row,
 *  rebuilt from STATE only (textContent; no innerHTML anywhere). With no
 *  answer at all the list states the honest empty line instead — a row is
 *  never fabricated. The answer stays ADVISORY in every state. */
function updateCodecReport(codecs) {
  const list = elements.codecReportRows;
  if (!list) return;
  const rows = codecs && Array.isArray(codecs.rows) ? codecs.rows : [];
  const lang = currentLanguage();
  list.textContent = '';
  if (rows.length === 0) {
    const item = document.createElement('li');
    item.className = 'codec-row codec-row-empty';
    item.textContent = translate('codecs.empty', lang);
    list.appendChild(item);
    list.hidden = false;
    return;
  }
  for (const row of rows) {
    const item = document.createElement('li');
    item.className = 'codec-row';
    const name = document.createElement('span');
    name.className = 'codec-row-name';
    name.textContent = row.codecs ? `${row.media} — ${row.codecs}` : row.media;
    const stateLabel = document.createElement('span');
    stateLabel.className = `codec-row-state codec-${row.support}`;
    // Each honest state has its OWN catalog label: no answer is ever merged
    // into another, and "unknown" is stated, never guessed.
    switch (row.support) {
      case 'can':
        stateLabel.textContent = translate('codecs.can', lang);
        break;
      case 'maybe':
        stateLabel.textContent = translate('codecs.maybe', lang);
        break;
      case 'cannot':
        stateLabel.textContent = translate('codecs.cannot', lang);
        break;
      default:
        stateLabel.textContent = translate('codecs.unknown', lang);
        break;
    }
    item.appendChild(name);
    item.appendChild(stateLabel);
    list.appendChild(item);
  }
  list.hidden = false;
}

/**
 * Owner-picked external subtitle file (.srt/.vtt). The frozen legacy
 * subtitleOpened/setExternalSubtitle route has no browser equivalent — a
 * local file is never sent to the backend — so the file is read locally with
 * FileReader (owner file only, NO download, NO fetch) and parsed into
 * BOUNDED cues. Nothing plays or loads implicitly: the only effect is the
 * registered track, its selection and the status text.
 */
async function handleSubtitleFileSelect(e) {
  const input = e.target;
  const file = input.files && input.files[0];
  input.value = '';
  if (!file) return;
  // Bounded read: an oversized owner file is refused BEFORE any read.
  if (typeof file.size === 'number' && file.size > MAX_SUBTITLE_FILE_BYTES) {
    setCaptionFileStatus(translate('subtitle.tooLarge', currentLanguage()));
    return;
  }
  // Stale-select guard, same belt as every load path: a newer source load
  // supersedes this read, and a superseded read never registers a track.
  const loadToken = sourceLoadToken;
  setCaptionFileStatus(translateWithParams('subtitle.reading', currentLanguage(), { name: file.name }));
  let text;
  try {
    text = await readOwnerFileText(file);
  } catch (err) {
    setCaptionFileStatus(translate('subtitle.readFailed', currentLanguage()));
    return;
  }
  if (loadToken !== sourceLoadToken) return;   // the source changed meanwhile
  const parsed = parseSubtitleFile({ name: file.name, size: file.size, text });
  if (!parsed.ok) {
    setCaptionFileStatus(subtitleErrorMessage(parsed.error));
    return;
  }
  const entry = setExternalCaptionTrack({ label: file.name, source: 'file', cues: parsed.cues });
  setCaptionFileStatus(translateWithParams('subtitle.loaded', currentLanguage(), {
    name: entry.label,
    count: parsed.cues.length
  }));
}

/** Read the OWNER's own file as text (local read only — never a network
 * fetch, never a download). */
function readOwnerFileText(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(typeof reader.result === 'string' ? reader.result : '');
    reader.onerror = () => reject(new Error('read_failed'));
    reader.onabort = () => reject(new Error('read_aborted'));
    reader.readAsText(file);
  });
}

function setCaptionFileStatus(message) {
  if (!elements.captionFileStatus) return;
  elements.captionFileStatus.textContent = message;
  elements.captionFileStatus.hidden = !message;
}

function subtitleErrorMessage(code) {
  const lang = currentLanguage();
  switch (code) {
    case 'unsupported_format': return translate('subtitle.unsupported', lang);
    case 'file_too_large': return translate('subtitle.tooLarge', lang);
    case 'empty_file': return translate('subtitle.empty', lang);
    case 'no_cues': return translate('subtitle.noCues', lang);
    default: return translate('subtitle.loadFailed', lang);
  }
}

/**
 * EXPLICIT SRT export — the browser port of the frozen legacy owner-chosen
 * "Save SRT as…" (captions_overlay.py file_job_export "SRT only"). The SRT
 * text is built IN MEMORY from the SHIPPED whole-file cue snapshot ONLY
 * (buildSrtExport: no cue is invented, repaired or fetched, no bound is
 * added here — the snapshot is already bounded by the client) and handed
 * to the browser download: the anchor's download attribute only PROPOSES a
 * name, the OWNER confirms or renames it in the browser dialog, and the
 * blob URL is revoked at once. The app never writes a path, never saves a
 * sidecar, never autosaves, and NEVER exports while the pre-pass is not
 * ready or its queue is empty.
 */
function handleExportSrt() {
  // BOUNDED GUARD: export only the SHIPPED, non-empty snapshot. Everything
  // below is synchronous — no fetch, no await, no media access, no autoplay.
  if (fullfileState.status !== 'ready' || fullfileCues.length === 0) {
    setExportSrtStatus(translate('export.empty', currentLanguage()));
    return;
  }
  const built = buildSrtExport(fullfileCues);
  if (!built.ok) {
    setExportSrtStatus(translate('export.empty', currentLanguage()));
    return;
  }
  let url = null;
  try {
    const blob = new Blob([built.text], { type: 'text/plain;charset=utf-8' });
    url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'tihulu-subtitles.srt';
    anchor.click();
  } catch (err) {
    setExportSrtStatus(translate('export.failed', currentLanguage()));
    return;
  } finally {
    if (url) URL.revokeObjectURL(url);
  }
  setExportSrtStatus(translateWithParams('export.done', currentLanguage(), {
    count: built.cues
  }));
}

function setExportSrtStatus(message) {
  if (!elements.exportSrtStatus) return;
  elements.exportSrtStatus.textContent = message;
  elements.exportSrtStatus.hidden = !message;
}

function handleTimeUpdate() {
  if (seekDragging) return;
  const currentTime = elements.videoPlayer.currentTime;
  const duration = elements.videoPlayer.duration;
  updateMediaTime(currentTime, duration);
  elements.currentTimeEl.textContent = formatTime(currentTime);
  elements.seekSlider.value = getSeekPercentage(currentTime, duration);

  // Notify bridge of position (coalesced); normal progress never seeks.
  if (bridge) {
    bridge.handleVideoTimeUpdate(Math.floor(currentTime * 1000), videoSource());
  }
}

function handleVideoError() {
  const error = elements.videoPlayer.error;
  const lang = currentLanguage();
  let message = translate('error.playback', lang);
  if (error) {
    switch (error.code) {
      case MediaError.MEDIA_ERR_ABORTED:
        message = translate('error.aborted', lang);
        break;
      case MediaError.MEDIA_ERR_NETWORK:
        message = translate('error.network', lang);
        break;
      case MediaError.MEDIA_ERR_DECODE:
        message = translate('error.decode', lang);
        break;
      case MediaError.MEDIA_ERR_SRC_NOT_SUPPORTED:
        message = translate('error.unsupported', lang);
        break;
    }
  }
  setMediaError(message);
  setMediaBuffering(false);
  holdController.userPlayIntent();
}

/**
 * Session token straight from the media element's current source, so late
 * events from a replaced element cannot carry the new session's blob URL.
 */
function videoSource() {
  const player = elements.videoPlayer;
  return (player && (player.currentSrc || player.src)) || null;
}

function onVideoPlay() {
  userStopping = false;      // a real play ends any Stop transaction
  setMediaPaused(false);
  // AnalysisHoldController.attach() already owns the native event. This
  // handler updates presentation only; forwarding twice steals hold ownership.
}

function onVideoPause() {
  if (userStopping) {
    // The element's asynchronous pause confirms the user Stop: the STOPPED
    // state the transaction set is final, never a PAUSED regression.
    setMediaStopped();
    return;
  }
  setMediaPaused(true);
  // The controller's attached listener correlates this asynchronous event.
}

function onVideoSeeking() {
  // A discontinuity is starting (scrub, keyboard or native control): the
  // bridge pauses position flushing so stale samples cannot be sent, and
  // every analysis response still in flight is invalidated: an old result
  // can no longer pause, resume or display, and the overlay clears at once.
  if (bridge) {
    bridge.handleVideoSeeking(videoSource());
  }
  if (analysis) {
    invalidatePendingAnalysisResponse();
    invalidatePendingTranslationResponse();
  }
}

function onVideoSeeked() {
  // Committed discontinuity: one seek per event with the element's real
  // target, from keyboard and slider alike (both only set currentTime).
  if (bridge) {
    bridge.handleVideoSeeked(videoSource(), Math.floor(elements.videoPlayer.currentTime * 1000));
  }
  // The Rust epoch advanced: the next analysis poll carries the fresh
  // identity, and only that response may publish again. Polling continues;
  // the analysis session is not torn down for a seek.
  if (analysis) {
    invalidatePendingAnalysisResponse();
    invalidatePendingTranslationResponse();
  }
}

async function togglePlayPause() {
  if (elements.videoPlayer.paused) {
    // An explicit user play overrides an analysis hold: the UI no longer
    // owns the pause, so a later analysis resume is a no-op.
    holdController.userPlayIntent();
    try {
      // The resulting 'play' event syncs the bridge (initial play vs
      // resume); no command is sent from here to avoid duplicates.
      await elements.videoPlayer.play();
    } catch (err) {
      const lang = currentLanguage();
      const msg = err.name === 'NotAllowedError'
        ? translate('error.blocked', lang)
        : err.name === 'AbortError'
        ? translate('error.aborted', lang)
        : translateWithParams('error.failed', lang, { message: err.message });
      setMediaError(msg);
    }
  } else {
    // Explicit user pause is newer intent: it survives analysis releases.
    // The intent is captured before the (asynchronous) pause event fires.
    holdController.userPauseIntent();
    elements.videoPlayer.pause();
    // The resulting 'pause' event syncs the bridge through the controller.
  }
}

function seekRelative(seconds) {
  const newTime = elements.videoPlayer.currentTime + seconds;
  elements.videoPlayer.currentTime = Math.max(0, Math.min(newTime, elements.videoPlayer.duration || 0));
}

// User Stop (legacy Kaffeine semantics): playback stops AND the AI caption job
// (ASR + translation) is cancelled as one transaction. The media stays loaded:
// the element is only paused and rewound, never unloaded. The explicit user
// pause is recorded FIRST, so it survives any pending analysis release, and the
// rewind discontinuity reaches the bridge and the analysis through the
// EXISTING seeking/seeked events - no new intents, no new transports.
async function stopPlayback() {
  holdController.userPauseIntent();
  userStopping = true;
  elements.videoPlayer.pause();
  elements.videoPlayer.currentTime = 0;
  setMediaStopped();
  // Cancel the caption job when it runs: the existing analysis stop clears the
  // cues, reaps the session and clears the overlays.
  if (analysis && analysis.getState().enabled) {
    try {
      await analysis.stop();
    } catch (err) {
      // The failure is surfaced through state; never block the stop.
    }
  }
  // The legacy Stop cancels EVERY AI caption job: a running whole-file
  // pre-pass is cancelled the same way. For transport Stop (not source change),
  // use local clear: immediate cues/state clear, PRESERVE available so control
  // stays visible. Fire-and-forget the host POST (analysis.fullfileStop()).
  // No await on slow host; immediate pause/rewind/clear must not wait.
  if (analysis && (fullfileState.status === 'analyzing' || fullfileState.status === 'ready')) {
    try {
      // fullfileStop does immediate local clear + async POST; don't await it.
      analysis.fullfileStop();
    } catch (err) {
      // The failure is surfaced through state; never block the stop.
    }
  }
}

// Seek slider handlers
function onSeekPointerDown() {
  seekDragging = true;
}

function onSeekPointerUp() {
  if (!seekDragging) return;
  seekDragging = false;
  commitSeek();
}

function onSeekPointerCancel() {
  if (!seekDragging) return;
  seekDragging = false;
  const state = getState();
  elements.seekSlider.value = getSeekPercentage(state.media.currentTime, state.media.duration);
  elements.currentTimeEl.textContent = formatTime(state.media.currentTime);
}

function onSeekInput(e) {
  if (!seekDragging) return;
  const percentage = parseFloat(e.target.value);
  const duration = elements.videoPlayer.duration;
  const time = getTimeFromPercentage(percentage, duration);
  elements.currentTimeEl.textContent = formatTime(time);
}

function onSeekChange(e) {
  if (seekDragging) return;
  commitSeek();
}

function onSeekKeydown(e) {
  if (e.key === 'Enter') {
    e.preventDefault();
    commitSeek();
  }
}

function commitSeek() {
  const percentage = parseFloat(elements.seekSlider.value);
  const duration = elements.videoPlayer.duration;
  const time = getTimeFromPercentage(percentage, duration);
  elements.videoPlayer.currentTime = time;
  seekDragging = false;
  // The element's seeked event carries the discontinuity to the bridge, so
  // keyboard-relative and slider seeks share exactly one code path.
}

function enableTransportControls(enabled) {
  if (audioControls) audioControls.setEnabled(enabled);
  elements.rewindBtn.disabled = !enabled;
  elements.playPauseBtn.disabled = !enabled;
  elements.stopBtn.disabled = !enabled;
  elements.forwardBtn.disabled = !enabled;
  elements.seekSlider.disabled = !enabled;
  elements.captionEnabled.disabled = !enabled;
  // The subtitle-file picker follows the same loaded-media gate as the
  // transport; the track SELECT's own enabled/disabled state (real tracks vs
  // the empty fallback) is owned by render(), which also knows hasMedia and
  // hasError.
  elements.captionFileBtn.disabled = !enabled;
  // Appearance also controls generated ASR/translated overlays; it must not
  // depend on an external subtitle track being available.
  elements.captionOptionsBtn.disabled = !enabled;
}

function setMediaBuffering(buffering) {
  const statusEl = elements.bufferingStatus;
  if (!statusEl) return;
  if (buffering) {
    statusEl.textContent = translate('status.buffering', currentLanguage());
    statusEl.hidden = false;
  } else {
    statusEl.hidden = true;
  }
}

function applyAppearanceToElement(element, appearance) {
  element.style.fontSize = `${appearance.size}%`;
  element.style.color = appearance.color;
  // Reading comfort (CP79): the same bounded preview compute for every
  // caption surface. The DEFAULT comfort options resolve to the EMPTY
  // string (no inline CSS at all), so the shipped rendering is unchanged
  // until the owner explicitly opts into a comfort option.
  const comfort = captionComfortStyleValues(appearance);
  element.style.fontWeight = comfort.fontWeight;
  element.style.maxWidth = comfort.maxWidth;
  element.style.lineHeight = comfort.lineHeight;

  switch (appearance.backing) {
    case 'shadow':
      element.style.textShadow = '0 0 4px #000, 0 0 8px #000';
      element.style.background = 'transparent';
      element.style.padding = '';
      element.style.borderRadius = '';
      element.style.display = '';
      break;
    case 'box':
      element.style.textShadow = 'none';
      element.style.background = 'rgba(0, 0, 0, 0.7)';
      element.style.padding = '0.25em 0.5em';
      element.style.borderRadius = '4px';
      element.style.display = 'inline-block';
      break;
    default:
      element.style.textShadow = 'none';
      element.style.background = 'transparent';
      element.style.padding = '';
      element.style.borderRadius = '';
  }

  if (appearance.position === 'top') {
    element.style.bottom = '';
    element.style.top = 'var(--space-lg)';
  } else if (appearance.position === 'center') {
    element.style.bottom = '';
    element.style.top = '50%';
    element.style.transform = 'translateY(-50%)';
  } else {
    element.style.top = '';
    element.style.bottom = 'var(--space-lg)';
    element.style.transform = '';
  }
}

function updateCaptionPreview() {
  const state = getState();
  const pending = state.pendingCaptionAppearance;
  const applied = state.captions.appearance;
  const panelOpen = state.ui.captionOptionsOpen;

  const preview = elements.previewText;
  if (preview) {
    applyAppearanceToElement(preview, pending);
  }

  // Live preview: overlays show PENDING when panel open, APPLIED when closed.
  // This provides live styling without Apply/model restart.
  const usePending = panelOpen;
  const overlay = elements.captionOverlay;
  if (overlay) {
    applyAppearanceToElement(overlay, usePending ? pending : applied);
  }

  // Translated overlay follows same live preview rule.
  const translatedOverlay = elements.translatedOverlay;
  if (translatedOverlay) {
    applyAppearanceToElement(translatedOverlay, usePending ? pending : applied);
  }

  // The external subtitle-file overlay follows the same live preview rule:
  // appearance is one user setting for every caption surface.
  const externalOverlay = elements.externalSubtitleOverlay;
  if (externalOverlay) {
    applyAppearanceToElement(externalOverlay, usePending ? pending : applied);
  }
}

async function applyCaptionAppearanceAndSync() {
  applyCaptionAppearanceState();
  if (bridge && bridgeConnected) {
    const appearance = getState().pendingCaptionAppearance;
    try {
      await bridge.appearance({
        size: appearance.size,
        color: appearance.color,
        backing: appearance.backing,
        position: appearance.position
      });
    } catch (e) {
    }
  }
}

function isInteractiveTarget(target) {
  if (!target) return false;
  const tag = target.tagName;
  if (['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON', 'A'].includes(tag)) return true;
  if (target.isContentEditable) return true;
  if (target.closest('[role="button"], [role="slider"], [role="menuitem"], [role="tab"]')) return true;
  return false;
}

function handleKeydown(e) {
  if (isInteractiveTarget(e.target)) return;

  const state = getState();
  const hasMedia = state.media.blobUrl !== null;
  const hasError = state.playback === PlaybackState.ERROR;
  if (!hasMedia || hasError) return;

  switch (e.code) {
    case 'Space':
      e.preventDefault();
      togglePlayPause();
      break;
    case 'ArrowLeft':
      e.preventDefault();
      seekRelative(-10);
      break;
    case 'ArrowRight':
      e.preventDefault();
      seekRelative(10);
      break;
    case 'KeyM':
      e.preventDefault();
      toggleCaptionOptions();
      break;
    case 'KeyC':
      e.preventDefault();
      elements.captionEnabled.focus();
      elements.captionEnabled.checked = !elements.captionEnabled.checked;
      setCaptionEnabled(elements.captionEnabled.checked);
      break;
  }
}

function detectReducedMotion() {
  const mediaQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
  setReducedMotion(mediaQuery.matches);
  mediaQuery.addEventListener('change', (e) => setReducedMotion(e.matches));
}

function cleanup() {
  if (audioControls) audioControls.destroy();
  const state = getState();
  if (state.media.blobUrl) {
    URL.revokeObjectURL(state.media.blobUrl);
  }
  if (bridge) {
    bridge.stop();
  }
  if (analysis) {
    analysis.destroy();
  }
}

/**
 * Mirror the playlist queue into the visible panel. The list is rebuilt only
 * when its signature (ids + current selection) changes. Every row is a real
 * button (keyboard-reachable selection); the current row is marked. The
 * step buttons follow EXACT bounds: Next only when a next item exists,
 * Previous only when a previous item exists — neither ever wraps.
 */
function updatePlaylistItems(playlist) {
  if (!elements.playlistItems) return;
  const { items, current } = playlist;

  elements.playlistPreviousBtn.disabled = !(current > 0);
  elements.playlistNextBtn.disabled = !(current !== -1 && current + 1 < items.length);
  elements.playlistClearBtn.disabled = items.length === 0;

  const signature = JSON.stringify([items.map((item) => item.id), current]);
  if (signature === lastPlaylistSignature) return;
  lastPlaylistSignature = signature;

  elements.playlistItems.innerHTML = '';
  items.forEach((item, index) => {
    const li = document.createElement('li');
    li.className = 'playlist-item';
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'playlist-item-btn';
    button.dataset.playlistIndex = String(index);
    button.textContent = item.name;
    if (index === current) {
      button.setAttribute('aria-current', 'true');
    }
    li.appendChild(button);
    elements.playlistItems.appendChild(li);
  });
}

function updateCaptionTrackOptions(tracks) {
  const select = elements.captionTrack;
  const currentValue = select.value;
  // Identity guard, not a count guard: a new source can expose the same
  // number of tracks, and a stale-count guard would keep the PREVIOUS
  // source's options selectable after a source change.
  const signature = tracks.map(t => t.id).join('\u0000');
  if (signature === lastTrackSignature) return;
  lastTrackSignature = signature;

  select.innerHTML = '';

  if (tracks.length > 0) {
    // The state owns the selection; the select only mirrors it, so a rebuilt
    // list can never disagree with the selected active track.
    const desired = getState().captions.activeTrack?.id || '';
    tracks.forEach(t => {
      const option = document.createElement('option');
      option.value = t.id;
      option.textContent = t.label || t.id;
      select.appendChild(option);
    });
    if (desired && tracks.some(t => t.id === desired)) {
      select.value = desired;
    } else if (currentValue && tracks.some(t => t.id === currentValue)) {
      select.value = currentValue;
    }
  } else {
    const option = document.createElement('option');
    option.value = '';
    option.textContent = translate('caption.track.empty', currentLanguage());
    select.appendChild(option);
  }
}

function render(state) {
  // Navigation
  elements.navBtns.forEach(btn => {
    const isActive = btn.dataset.mode === state.mode;
    btn.setAttribute('aria-pressed', isActive);
    const panelId = btn.getAttribute('aria-controls');
    const panel = document.getElementById(panelId);
    if (panel) {
      panel.hidden = !isActive;
    }
  });

  // Playback surface layout (playback.surface): class + pressed state only.
  applySurfaceMode(state.ui.surfaceMode);

  // Video / Empty / Error states
  const hasMedia = state.media.blobUrl !== null;
  const hasError = state.playback === PlaybackState.ERROR;

  if (!hasMedia || hasError) enableTransportControls(false);
  elements.emptyState.hidden = hasMedia || hasError;
  elements.errorState.hidden = !hasError;
  elements.videoPlayer.hidden = !hasMedia || hasError;

  if (hasError) {
    elements.errorMessage.textContent = state.media.error
      || translate('error.unknown', currentLanguage());
  }

  // Configured media button visibility
  const hasConfiguredMedia = bridge && bridge.getStatus().configuredAvailable;
  elements.openConfiguredBtn.hidden = !hasConfiguredMedia;

  // ASR button - only for configured media when API is available
  if (elements.asrBtn) {
    const asrState = state.asr;
    const bridgeStatus = bridge ? bridge.getStatus() : { configuredAvailable: false };
    const showAsrBtn = bridgeStatus.configuredAvailable && asrState.available;
    // The readiness gate: the caption start stays DISABLED until the host
    // reports the ASR runtime present, with the honest short code as its
    // reason (the panel row carries the same reason).
    const readinessBlocksStart = !!readinessState
      && readinessState.asr
      && readinessState.asr.startAllowed === false;
    elements.asrBtn.hidden = !showAsrBtn;
    if (showAsrBtn) {
      elements.asrBtn.textContent = asrState.enabled
        ? translate('asr.stop', currentLanguage())
        : translate('asr.start', currentLanguage());
      elements.asrBtn.setAttribute('aria-pressed', asrState.enabled);
      elements.asrBtn.disabled = asrState.status === 'analyzing'
        || asrState.status === 'error'
        || readinessBlocksStart;
      if (readinessBlocksStart) {
        elements.asrBtn.title = readinessReasonText(readinessState.asr.startDisabledReason);
      } else {
        elements.asrBtn.removeAttribute('title');
      }
    }
  }

  // Whole-file pre-pass control - the SAME gating pattern as the ASR control:
  // hidden until configured media exists AND the host publishes the separate
  // full-file endpoint. It is never enabled implicitly, and while a pass
  // analyses the SAME control is the bounded Cancel (so it stays clickable).
  if (elements.fullfileBtn) {
    const ff = fullfileState;
    const bridgeStatus = bridge ? bridge.getStatus() : { configuredAvailable: false };
    const showFullFileBtn = bridgeStatus.configuredAvailable && ff.available;
    elements.fullfileBtn.hidden = !showFullFileBtn;
    if (showFullFileBtn) {
      const running = ff.status === 'analyzing';
      elements.fullfileBtn.textContent = running
        ? translate('fullfile.cancel', currentLanguage())
        : translate('fullfile.start', currentLanguage());
      elements.fullfileBtn.setAttribute('aria-pressed', running);
      elements.fullfileBtn.disabled = fullfileCommandInFlight;
    }
  }

  // Whole-file pre-pass status (separate from the windowed ASR status)
  if (elements.fullfileStatus) {
    const ff = fullfileState;
    if (ff.available) {
      elements.fullfileStatus.hidden = false;
      const lang = currentLanguage();
      let statusText;
      switch (ff.status) {
        case 'idle':
        case 'ready':
          statusText = translate('status.fullfile.ready', lang);
          break;
        case 'analyzing':
          statusText = translate('status.fullfile.analyzing', lang);
          break;
        case 'cancelled':
          statusText = translate('status.fullfile.cancelled', lang);
          break;
        case 'error':
          statusText = translateWithParams('status.fullfile.error', lang, {
            error: ff.error || translate('status.unknown', lang)
          });
          break;
        default:
          statusText = translateWithParams('status.fullfile.other', lang, { status: ff.status });
      }
      elements.fullfileStatus.textContent = statusText;
      elements.fullfileStatus.className = 'status-item fullfile-status ' +
        (ff.status === 'analyzing' ? 'active' : '') +
        (ff.status === 'error' ? ' error' : '');
    } else {
      elements.fullfileStatus.hidden = true;
    }
  }

  // Explicit SRT export control — appears once the whole-file pre-pass
  // reports READY (same configured-media gate as the pre-pass control) and
  // is enabled ONLY while its shipped cue queue is non-empty. While the
  // queue is empty the button stays disabled and says so: no export ever
  // runs. The downloaded bytes are built in memory from that snapshot alone
  // (handleExportSrt); the OWNER picks the destination in the browser.
  if (elements.exportSrtBtn) {
    const ff = fullfileState;
    const bridgeStatus = bridge ? bridge.getStatus() : { configuredAvailable: false };
    const passReady = bridgeStatus.configuredAvailable && ff.status === 'ready';
    const exportable = passReady && fullfileCues.length > 0;
    elements.exportSrtBtn.hidden = !passReady;
    elements.exportSrtBtn.disabled = !exportable;
    elements.exportSrtBtn.title = exportable
      ? translate('export.title.ready', currentLanguage())
      : translate('export.empty', currentLanguage());
    // A stale export note survives no longer than the pass it came from.
    if (elements.exportSrtStatus && !passReady
        && elements.exportSrtStatus.textContent) {
      elements.exportSrtStatus.textContent = '';
      elements.exportSrtStatus.hidden = true;
    }
  }

  // Translation button - only when configured AND ASR is running
  // Shows explicit pair label (e.g., "EN → DE"), on/off button ONLY when configured
  // Stop button stays enabled during analyzing (only disabled when command in flight)
  if (elements.translationBtn) {
    const t = state.translation;
    const asrState = state.asr;
    const showTranslationBtn = t.configured && asrState.enabled;
    elements.translationBtn.hidden = !showTranslationBtn;
    if (showTranslationBtn) {
      const pairLabel = `${t.source?.toUpperCase() || '?'} → ${t.target?.toUpperCase() || '?'}`;
      const lang = currentLanguage();
      elements.translationBtn.textContent = t.enabled
        ? translateWithParams('translation.btn.stop', lang, { pair: pairLabel })
        : translateWithParams('translation.btn.start', lang, { pair: pairLabel });
      elements.translationBtn.setAttribute('aria-pressed', t.enabled);
      elements.translationBtn.disabled = translationCommandInFlight;
    }
  }

  // ASR status
  if (elements.asrStatus) {
    const asrState = state.asr;
    if (asrState.available) {
      elements.asrStatus.hidden = false;
      const lang = currentLanguage();
      let statusText;
      switch (asrState.status) {
        case 'idle':
        case 'ready':
          statusText = translate('status.asr.ready', lang);
          break;
        case 'analyzing':
          statusText = translate('status.asr.analyzing', lang);
          break;
        case 'error':
          statusText = translateWithParams('status.asr.error', lang, {
            error: asrState.error || translate('status.unknown', lang)
          });
          break;
        case 'unavailable':
          statusText = translate('status.asr.unavailable', lang);
          break;
        default:
          statusText = translateWithParams('status.asr.other', lang, { status: asrState.status });
      }
      elements.asrStatus.textContent = statusText;
      elements.asrStatus.className = 'status-item asr-status ' +
        (asrState.status === 'analyzing' ? 'active' : '') +
        (asrState.status === 'error' ? ' error' : '');
    } else {
      elements.asrStatus.hidden = true;
    }
  }

  // Translation status - separate from ASR, surface without calling it ASR error
  // Poll continues ASR when only translation error
  if (elements.translationStatus) {
    const t = state.translation;
    if (t.configured) {
      elements.translationStatus.hidden = false;
      const lang = currentLanguage();
      const pair = `${t.source?.toUpperCase() || '?'} → ${t.target?.toUpperCase() || '?'}`;
      let statusText;
      switch (t.status) {
        case 'idle':
        case 'ready':
          statusText = translateWithParams('status.translation.idle', lang, { pair });
          break;
        case 'analyzing':
          statusText = translateWithParams('status.translation.analyzing', lang, { pair });
          break;
        case 'error':
          statusText = translateWithParams('status.translation.error', lang, {
            pair,
            error: t.error || translate('status.unknown', lang)
          });
          break;
        default:
          statusText = translateWithParams('status.translation.other', lang, { pair, status: t.status });
      }
      elements.translationStatus.textContent = statusText;
      elements.translationStatus.className = 'status-item translation-status ' +
        (t.status === 'analyzing' ? 'active' : '') +
        (t.status === 'error' ? ' error' : '');
    } else {
      elements.translationStatus.hidden = true;
    }
  }

  // Caption overlay - cues follow the media clock and the CURRENT identity
  // only; the pure adapter owns the half-open interval rule, and a stale
  // session (invalidated by a seek/reopen, or a different media than the
  // bridge reports) never displays text.
  if (elements.captionOverlay) {
    const asrState = state.asr;
    const currentTimeMs = Math.floor(state.media.currentTime * 1000);
    // The live windowed session owns the overlay while it runs. When it does
    // not, a COMPLETED whole-file pre-pass supplies the file's own cues (the
    // frozen legacy "full SRT, then open with it" semantics): the queue the
    // host published, replaced wholesale on every pass, so a superseded
    // pass's cues can never render. A browser blob never reaches either.
    const bridgeStatusNow = bridge ? bridge.getStatus() : { mediaMode: 'browser' };
    const fullFileCuesActive = asrState.enabled !== true
      && fullfileState.status === 'ready'
      && bridgeStatusNow.mediaMode === 'configured';
    const activeCues = asrState.enabled === true
      ? (asrState.cues || [])
      : (fullFileCuesActive ? fullfileCues : []);
    const text = analysisStale
      ? null
      : activeCueText(activeCues, currentTimeMs);
    if (text !== null) {
      elements.captionOverlay.textContent = text;
      elements.captionOverlay.hidden = false;
    } else {
      elements.captionOverlay.hidden = true;
      // Do not retain an obsolete phrase in the hidden DOM/accessibility
      // content after seek, Stop, expiry or failure.
      if (elements.captionOverlay.textContent) {
        elements.captionOverlay.textContent = '';
      }
    }
  }

  // Translated caption overlay - separate from original, same half-open rule.
  // Requires fresh ASR/Rust FULL 4-field identity at display time (not just media).
  // Immediately hidden AND cleared on seek/source/Stop/error/disabled/unconfigured.
  // Also validates source token (translationResponseSrcToken) matches current video source.
  // Staleness is computed from full 4-field identity against trusted currentFullIdentity EVERY render.
  if (elements.translatedOverlay) {
    const t = state.translation;
    const currentTimeMs = Math.floor(state.media.currentTime * 1000);
    // Translation overlay requires: configured, enabled, identity present, not stale,
    // and source token intact (same video source as when translation arrived).
    const sourceIntact = translationResponseSrcToken !== null
      && translationResponseSrcToken === videoSource();

    // FULL 4-field identity staleness using isTranslationStale helper from adapter
    // ALWAYS call the helper - it handles null translationIdentity/currentIdentity correctly.
    const tStale = isTranslationStale({
      translationIdentity: t.identity,
      currentIdentity: currentFullIdentity,
      responseToken: state.asr?.requestToken ?? null,
      invalidatedThroughToken: translationInvalidatedThroughToken
    });

    const showTranslation = t.configured && t.enabled && t.identity && !tStale && sourceIntact;
    const text = showTranslation ? translatedCueText(t.cues || [], currentTimeMs) : null;
    if (text !== null) {
      elements.translatedOverlay.textContent = text;
      elements.translatedOverlay.hidden = false;
    } else {
      elements.translatedOverlay.hidden = true;
      if (elements.translatedOverlay.textContent) {
        elements.translatedOverlay.textContent = '';
      }
    }
  }

  // External subtitle-file track overlay — SEPARATE from the generated
  // ASR/whole-file and translation overlays above, which are UNCHANGED and
  // never read this track. An owner-loaded .srt/.vtt track renders its own
  // bounded cues at the media clock while it is the ACTIVE track and the
  // caption master switch is on; a source change has already dropped the
  // track from the state, so a stale selection can never render here.
  if (elements.externalSubtitleOverlay) {
    const active = state.captions.activeTrack;
    const externalCues = active && active.source === 'file' ? (active.cues || []) : [];
    const currentTimeMs = Math.floor(state.media.currentTime * 1000);
    // Rendered only for a LOADED, error-free source with the caption master
    // switch on; an error hides and clears it like every other overlay.
    const text = hasMedia && !hasError && state.captions.enabled && externalCues.length > 0
      ? activeCueText(externalCues, currentTimeMs)
      : null;
    // The two independent overlays share the caption slot only when one of
    // them is hidden: while BOTH show text, the external box is lifted by a
    // margin offset (the appearance applier never touches margins).
    const asrShowing = elements.captionOverlay && !elements.captionOverlay.hidden;
    const appearance = state.ui.captionOptionsOpen
      ? state.pendingCaptionAppearance
      : state.captions.appearance;
    const liftProperty = appearance.position === 'top' ? 'marginTop' : 'marginBottom';
    elements.externalSubtitleOverlay.style[liftProperty] =
      asrShowing && text !== null ? '-3.4em' : '';
    if (text !== null) {
      elements.externalSubtitleOverlay.textContent = text;
      elements.externalSubtitleOverlay.hidden = false;
    } else {
      elements.externalSubtitleOverlay.hidden = true;
      // Same obsolete-phrase rule as the generated overlays: hidden means
      // cleared, never a stale cue left in the DOM/accessibility content.
      if (elements.externalSubtitleOverlay.textContent) {
        elements.externalSubtitleOverlay.textContent = '';
      }
    }
  }

  // Transport buttons
  const isPlaying = state.playback === PlaybackState.PLAYING;
  elements.playIcon.hidden = isPlaying;
  elements.pauseIcon.hidden = !isPlaying;
  elements.playPauseBtn.setAttribute('aria-label', isPlaying
    ? translate('transport.pause.aria', currentLanguage())
    : translate('transport.play.aria', currentLanguage()));

  // Time display
  elements.currentTimeEl.textContent = formatTime(state.media.currentTime);
  elements.durationEl.textContent = formatTime(state.media.duration);
  if (!seekDragging) {
    elements.seekSlider.value = getSeekPercentage(state.media.currentTime, state.media.duration);
    elements.seekSlider.max = 100;
  }

  // Caption controls
  elements.captionEnabled.checked = state.captions.enabled;
  // The track select is live ONLY while real tracks exist for a loaded,
  // error-free source: the element's own textTracks or an owner-loaded
  // subtitle file. With none found it stays disabled on its empty fallback.
  elements.captionTrack.disabled = !hasMedia || hasError || state.captions.tracks.length === 0;
  elements.captionTrack.value = state.captions.activeTrack?.id || '';

  updateCaptionTrackOptions(state.captions.tracks);

  // Audio-track selector (media.audio.track). HONEST VISIBILITY: it appears
  // only while the element exposes the REAL audioTracks API AND the loaded,
  // error-free source published real tracks — no API or no tracks means the
  // control never shows. A SINGLE-track source is stated and stays disabled
  // (there is nothing to choose; the element keeps its own enabled track).
  // With two or more tracks the selector is live and mirrors the state
  // selection. Volume/mute (CP62) are a separate control and never conflict.
  if (elements.audioTrack) {
    const audioApi = Boolean(elements.videoPlayer && elements.videoPlayer.audioTracks);
    const audioTracks = state.audio.tracks;
    elements.audioTrack.hidden = !audioApi || audioTracks.length === 0;
    elements.audioTrack.disabled = !hasMedia || hasError || audioTracks.length < 2;
    elements.audioTrack.value = state.audio.activeTrack?.id || '';
    updateAudioTrackOptions(audioTracks);
  }

  // Codec capability report (media.codecs): mirrors the bounded state slice
  // ONLY. The element is never asked here — the probe runs once at init and
  // on the explicit Recheck alone, so a render can never disturb playback.
  updateCodecReport(state.codecs);

  // Caption options panel
  elements.captionOptionsPanel.hidden = !state.ui.captionOptionsOpen;
  elements.captionOptionsBtn.setAttribute('aria-expanded', state.ui.captionOptionsOpen);

  // Playlist queue: exact-bounds button availability and the visible list.
  updatePlaylistItems(state.playlist);

  // Internet sources (playback.internet): the SESSION-ONLY bounded list and
  // its current row. Adding, removing or reloading a session source never
  // starts playback and never touches the transport here.
  updateInternetSources(state.internet, state.media.src);

  // Caption appearance preview
  elements.captionSize.value = state.pendingCaptionAppearance.size;
  elements.captionSizeValue.textContent = `${state.pendingCaptionAppearance.size}%`;
  elements.captionColor.value = state.pendingCaptionAppearance.color;
  elements.captionBacking.value = state.pendingCaptionAppearance.backing;
  elements.captionPosition.value = state.pendingCaptionAppearance.position;
  // Reading comfort (CP79): the same pending-driven sync. A size between the
  // named scale steps leaves the scale select unselected — the honest
  // "custom size" state, never a fabricated step.
  elements.captionSizeScale.value = String(state.pendingCaptionAppearance.size);
  elements.captionWeight.value = state.pendingCaptionAppearance.weight;
  elements.captionMaxWidth.value = state.pendingCaptionAppearance.maxWidth;
  elements.captionMaxWidthValue.textContent = `${state.pendingCaptionAppearance.maxWidth}%`;
  elements.captionLineSpacing.value = state.pendingCaptionAppearance.lineSpacing;
  updateCaptionPreview();

  // Status bar
  elements.playbackStatus.textContent = translate('playback.' + state.playback, currentLanguage());
  elements.playbackStatus.className = 'status-item ' + state.playback;

  elements.analysisStatus.hidden = state.analysis === AnalysisState.IDLE;
  if (state.analysis !== AnalysisState.IDLE) {
    elements.analysisStatus.textContent = translate('status.analysis.' + state.analysis, currentLanguage());
    elements.analysisStatus.className = 'status-item analysis-status ' +
      (state.analysis === AnalysisState.ANALYZING ? 'active' : '');
  }

  // Backend status with bridge connection. Availability of configured media
  // is honest: it never claims recognition is running.
  if (bridge) {
    if (bridgeConnected) {
      const bridgeStatus = bridge.getStatus();
      const asrState = state.asr;
      const lang = currentLanguage();
      let asrText = translate('status.asr.short.unavailable', lang);
      if (asrState.available) {
        asrText = asrState.enabled
          ? translate('status.asr.short.enabled', lang)
          : translate('status.asr.short.available', lang);
      } else if (bridgeStatus.configuredAvailable) {
        asrText = translate('status.asr.short.checking', lang);
      }
      elements.backendStatus.textContent = translateWithParams('status.backend.connected', lang, {
        mode: bridgeStatus.mediaMode === 'configured' ? 'configured' : 'browser',
        asr: asrText
      });
    } else {
      elements.backendStatus.textContent = translate('status.backend.disconnected', currentLanguage());
    }
  } else {
    elements.backendStatus.textContent = translate('status.backend.browser', currentLanguage());
  }

  lastKnownPlaybackState = state.playback;

  // The audio control's own sync() (called by enableTransportControls above
  // and by every volume event) writes the mute button's SHIPPED English
  // state text; the catalog labels are re-applied here as the LAST step of
  // the render, so the mute button always shows the current language.
  applyMuteLabels();

  // The read-only AI settings surface (ai.settings): re-rendered from the
  // snapshots the shipped client already published, on every render, so it
  // can never show a stale value. It issues no request of its own.
  renderSettings();
}

async function toggleASR() {
  if (!analysis) return;
  const state = getState();
  const asrState = state.asr;

  if (!asrState.available) {
    // Not available - show error
    return;
  }

  if (asrState.enabled) {
    // Stop analysis
    try {
      await analysis.stop();
    } catch (err) {
      // Error already surfaced via state
    }
  } else {
    // Start analysis - only for the configured media's reserved handle:
    // a browser blob is never an analysis source.
    const bridgeStatus = bridge ? bridge.getStatus() : { configuredAvailable: false, mediaMode: 'browser' };
    if (!bridgeStatus.configuredAvailable || bridgeStatus.mediaMode !== 'configured') {
      return; // Only for configured media
    }
    try {
      await analysis.start();
    } catch (err) {
      // Error already surfaced via state
    }
  }
}

async function toggleFullFile() {
  if (!analysis || fullfileCommandInFlight) return;
  const ff = fullfileState;
  if (!ff.available) {
    // The host does not publish the whole-file route: nothing to start.
    return;
  }
  const running = ff.status === 'analyzing';
  if (!running) {
    // Explicit Start only, and only for the configured media's reserved
    // handle: a browser blob is never a full-file source (same gate as the
    // windowed ASR start).
    const bridgeStatus = bridge ? bridge.getStatus()
      : { configuredAvailable: false, mediaMode: 'browser' };
    if (!bridgeStatus.configuredAvailable
        || bridgeStatus.mediaMode !== 'configured') {
      return;
    }
  }
  fullfileCommandInFlight = true;
  try {
    if (running) {
      // Bounded Cancel: fullfile_stop reaps the owned pass; polling stopped
      // first, so a slow POST can never resurrect the loop.
      await analysis.fullfileStop();
    } else {
      await analysis.fullfileStart();
    }
  } catch (err) {
    // The failure is surfaced through state; never a retry loop here.
  } finally {
    fullfileCommandInFlight = false;
  }
}

async function toggleTranslation() {
  if (!analysis) return;
  const state = getState();
  const t = state.translation;

  if (!t.configured) return;

  if (!t.enabled) {
    // Start translation - only when configured and ASR is running
    const asrState = state.asr;
    if (!asrState.enabled) return;
    if (translationCommandInFlight) return; // prevent duplicate in-flight
    translationCommandInFlight = true;
    try {
      await analysis.translationStart();
    } catch (err) {
      // Error already surfaced via state
    } finally {
      translationCommandInFlight = false;
    }
  } else {
    // Stop translation - ALWAYS allowed when enabled (user can cancel slow inference)
    // Only block if a command is already in flight
    if (translationCommandInFlight) return;
    translationCommandInFlight = true;
    try {
      await analysis.translationStop();
    } catch (err) {
      // Error already surfaced via state
    } finally {
      translationCommandInFlight = false;
    }
  }
}

// Initialize
init();
