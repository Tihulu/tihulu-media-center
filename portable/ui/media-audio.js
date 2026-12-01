/**
 * Element-local audio controls. No processing state, bridge, storage or network.
 * The existing media element is the only source of truth.
 */
export function createMediaAudioControls(media, slider, muteButton) {
  if (!media || !slider || !muteButton) {
    return { setEnabled() {}, destroy() {} };
  }
  let enabled = false;
  let destroyed = false;
  const volume = () => Number.isFinite(media.volume) &&
    media.volume >= 0 && media.volume <= 1 ? media.volume : null;

  function sync() {
    if (destroyed) return;
    const level = volume();
    slider.disabled = !enabled || level === null;
    muteButton.disabled = !enabled || level === null;
    if (level !== null) {
      const percent = String(Math.round(level * 100));
      slider.value = percent;
      slider.setAttribute('aria-valuetext', `${percent}%`);
    }
    const muted = media.muted === true;
    muteButton.setAttribute('aria-pressed', String(muted));
    muteButton.textContent = muted ? 'Unmute' : 'Mute';
    muteButton.setAttribute('aria-label',
      muted ? 'Unmute audio' : level === 0 ? 'Mute audio (volume is zero)' : 'Mute audio');
  }

  function input() {
    if (destroyed || !enabled || volume() === null) return;
    const raw = typeof slider.value === 'string' ? slider.value.trim() : '';
    if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(raw)) {
      sync();
      return;
    }
    const percent = Number(raw);
    if (Number.isFinite(percent)) {
      try {
        media.volume = Math.max(0, Math.min(1, percent / 100));
      } catch {
        // Unsupported platform setters must not leave the UI claiming success.
      }
    }
    sync();
  }

  function toggle() {
    if (destroyed || !enabled || volume() === null) return;
    try {
      media.muted = !media.muted;
    } catch {
      // Re-read the element below; it remains the source of truth.
    }
    sync();
  }

  slider.addEventListener('input', input);
  muteButton.addEventListener('click', toggle);
  media.addEventListener('volumechange', sync);
  sync(); // Read existing defaults; never change volume or mute on initialization.
  return {
    setEnabled(value) {
      if (destroyed) return;
      enabled = value === true;
      sync();
    },
    destroy() {
      if (destroyed) return;
      destroyed = true;
      slider.removeEventListener('input', input);
      muteButton.removeEventListener('click', toggle);
      media.removeEventListener('volumechange', sync);
      slider.disabled = true;
      muteButton.disabled = true;
    }
  };
}
