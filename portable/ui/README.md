# TIHULU Portable — UX Prototype

Dependency-free local media/caption interface prototype for TIHULU Media Center.
Phase 1: honest reusable UX prototype for later Rust desktop shell.

## Files

```
portable/ui/
├── index.html          # Main HTML entry point
├── system-font.css     # System font stack, reduced motion
├── styles.css          # Complete responsive styling
├── state.js            # Pure ES module state management
├── app.js              # DOM binding, event handling
├── state.test.js       # node:test suite for state logic
└── README.md           # This file
```

## Quick Start

### Open in Browser (Local Static Server Required)

ES modules require a server for CORS. Use Python's built-in server (no network dependencies):

```bash
cd portable/ui
python3 -m http.server 8080 --bind 127.0.0.1
# Then open http://127.0.0.1:8080
```

Do not use `npx serve` or similar — they may fetch network dependencies. Opening `index.html` directly via file:// will block ES module loads.

### Run Tests

```bash
cd portable/ui
node --test state.test.js
```

Syntax check only:

```bash
node --check state.js
node --check app.js
```

## Features Implemented

### Navigation
- **Media** — Primary mode, fully functional
- **TV** — Disabled, shows honest "not implemented" notice
- **Radio** — Disabled, shows honest "not implemented" notice

### Media Playback
- Open local file via native file picker (no auto-read)
- Blob URL lifecycle: create on load, revoke on unload/replace
- Browser-supported formats only (MP4, WebM, OGG, MP3, WAV, FLAC, etc.)
- Transport controls: play/pause, seek slider, 10s rewind/forward
- Keyboard: Space (play/pause), ←/→ (seek ±10s)
- Time display: current / duration (MM:SS or HH:MM:SS)

### Captions
- Enable/disable toggle (disabled when no media)
- Track selector (populated when tracks available)
- Caption Options panel (progressive disclosure, `M` key toggles)

### Caption Appearance (DEMO / PREVIEW)
- **Size** — 50–200% slider, live preview
- **Color** — Color picker, live preview
- **Backing** — None / Text shadow / Semi-transparent box
- **Position** — Bottom / Top / Center
- Explicitly labeled **DEMO / PREVIEW** — does not affect processing settings
- "Preview only — does not affect processing settings" notice

### Status Bar
- **Playback status** — Stopped/Playing/Paused/Error/Empty (live)
- **Analysis status** — Idle/Analyzing/Hold/Unsupported (shows when active)
- **Backend status** — "Backend: browser (native formats only)"

### Accessibility
- Semantic HTML5: header, nav, main, section, footer
- ARIA roles, labels, live regions
- Keyboard focus visible (`:focus-visible`)
- `prefers-reduced-motion` respected (animations disabled)
- Good contrast in light/dark modes
- System font stack

### Empty/Error States
- Empty: "No media loaded — Select Open File"
- Error: specific messages (aborted, network, decode, unsupported format)
- Retry button re-opens file picker

## Honest Limitations (Not Implemented)

| Capability | Status | Notice Location |
|------------|--------|-----------------|
| ASR (speech recognition) | NOT IMPLEMENTED | Footer, caption track empty state |
| Translation | NOT IMPLEMENTED | Footer |
| TV (DVB/SDR) | NOT IMPLEMENTED | TV panel, disabled nav button |
| Radio (FM/DAB+) | NOT IMPLEMENTED | Radio panel, disabled nav button |
| Native codecs beyond browser | NOT IMPLEMENTED | Backend status, error messages |
| Cross-platform desktop packaging | NOT IMPLEMENTED | Footer, README |
| Performance claims | NOT CLAIMED | N/A |

**No fake progress, no ASR output, no enabled inert buttons.**

## Architecture

- **state.js** — Pure state, zero DOM dependencies, fully testable in Node.js
- **app.js** — Thin DOM binding layer, subscribes to state changes
- **styles.css** — Complete responsive layout, CSS custom properties for theming
- **system-font.css** — Font stack, reduced motion, dark mode support

## Testing

```bash
# Run all tests
node --test state.test.js

# Example output:
# ▶ State Module
#   ▶ Mode Changes
#     ✓ should set mode to media (1.2ms)
#     ✓ should throw for TV mode (not implemented) (0.8ms)
#     ...
#   ▶ Time Formatting
#     ✓ should format seconds to M:SS (0.5ms)
#     ...
# ✓ 47 tests passed
```

Tests cover:
- Mode changes (valid/invalid)
- Playback/analysis state transitions
- Media load/unload/blob URL cleanup
- Media time bounds/clamping/formatting
- Caption enable/track/appearance independence (pending vs applied)
- Invalid input handling
- Subscription/notification
- Constants verification

## Browser Compatibility

- Modern browsers with ES modules support
- File API, Blob URL, HTMLMediaElement
- CSS custom properties, Grid/Flexbox
- `prefers-color-scheme`, `prefers-reduced-motion`

## License

Part of TIHULU Media Center — see root LICENSE/NOTICE.