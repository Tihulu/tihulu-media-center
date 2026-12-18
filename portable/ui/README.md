# TIHULU Portable — UX Prototype

Dependency-free local media/caption interface prototype for TIHULU Media Center.
Phase 1: honest reusable UX prototype for later Rust desktop shell.
Phase 2: optional same-origin Rust backend bridge (bridge-client.js).

## Files

```
portable/ui/
├── index.html           # Main HTML entry point
├── system-font.css      # System font stack, reduced motion
├── styles.css           # Complete responsive styling
├── state.js             # Pure ES module state management
├── app.js               # DOM binding, event handling
├── bridge-client.js     # Optional Rust backend HTTP bridge
├── state.test.js        # node:test suite for state logic (47 tests)
├── dom-contract.test.js # Offline HTML/CSS/JS contract tests (52 tests)
├── bridge-client.js     # Optional Rust backend HTTP bridge
├── bridge-validation.test.js    # Bridge parsing/identity helpers (3 tests)
├── bridge-queue.test.js         # Bounded queue + coalescing (7 tests)
├── bridge-lifecycle.test.js     # Media lifecycle, stop/open (10 tests)
├── bridge-connection.test.js    # Connection status, pollState (4 tests)
├── bridge-video.test.js         # Video event correlation (3 tests)
├── bridge-late-response.test.js# Late/stale response handling (3 tests)
├── bridge-concurrent.test.js    # Concurrent operations (3 tests)
├── bridge-cleanup.test.js       # In-flight stop, error recovery (5 tests)
├── bridge-adapter.test.js       # Functional adapter vs host-shaped mock (8 tests)
├── bridge-seek.test.js          # Seek/play-resume event regressions (8 tests)
├── bridge-configured.test.js    # Host-configured media discovery/lifecycle (8 tests)
└── README.md            # This file
```

## Quick Start

### Standalone Mode (No Backend)

ES modules require a server for CORS. Use Python's built-in server (no network dependencies):

```bash
cd portable/ui
python3 -m http.server 8080 --bind 127.0.0.1
# Then open http://127.0.0.1:8080
```

Do not use `npx serve` or similar — they may fetch network dependencies. Opening `index.html` directly via file:// will block ES module loads.

### With Rust Backend (Optional)

The host server serves both static assets and the bridge API on the same origin:

```bash
# From repository root
python3 portable/host/server.py --bridge /path/to/rust-bridge-executable
# Prints ephemeral port, e.g. http://127.0.0.1:XXXXX
```

Host serves: `index.html`, `app.js`, `state.js`, `bridge-client.js`, `styles.css`, `system-font.css`
API endpoints: `GET /api/state` (header `X-Tihulu-Client: 1`), `POST /api/command` (same header + `Content-Type: application/json`)

When connected, status bar shows: "Rust core connected; media:browser; ASR:not implemented"

### Run Tests

```bash
cd portable/ui
node --test
# all *.test.js discovered: 160 tests
# (49 state + 53 DOM contract + 58 bridge client/adapter/configured)
```

Syntax check only:

```bash
node --check state.js app.js bridge-client.js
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
- **Analysis status** — "Analysis: unsupported (ASR not implemented)" initially
- **Buffering status** — "Buffering…" during media wait
- **Backend status** — "Backend: browser (native formats only)" or "Rust core connected; media:browser; ASR:not implemented"

### Bridge Client (bridge-client.js)
- Same-origin HTTP, no CORS
- Commands: `open`, `play`, `pause`, `resume`, `position`, `seek`, `appearance`, `stop`, `state`
- Opaque media ID as decimal string (no JS u64 rounding)
- Position coalescing (50ms timer, avoids IPC/frame)
- Bounded command queue, sequential processing
- Video event correlation: `timeupdate`→`position`, `play`/`pause`/`seeked`→commands
- Source token guards against stale events from old media
- Late bridge responses discarded (request_id tracking)
- User pause distinguished from analysis-owned pause
- Cleanup on stop/reopen: revokes blob URL, clears queue/timers
- No ASR commands, no fake analysis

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
| ASR (speech recognition) | NOT IMPLEMENTED | Footer, caption track empty state, analysis status |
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
- **bridge-client.js** — Optional Rust backend bridge, testable with stub fetch
- **styles.css** — Complete responsive layout, CSS custom properties for theming
- **system-font.css** — Font stack, reduced motion, dark mode support

## Testing

```bash
# Run all tests
node --test

# Example output:
# ▶ State Module (47 tests)
# ▶ DOM Contract Tests (52 tests)
# ▶ Bridge client + adapter suites (58 tests)
# ✓ 160 passed, 0 failed, 0 cancelled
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
- Bridge: validation, queue, coalescing, lifecycle, connection, video correlation, cleanup
- DOM contract: HTML structure, CSS rules, JS patterns, cross-file consistency

## Browser Compatibility

- Modern browsers with ES modules support
- File API, Blob URL, HTMLMediaElement
- CSS custom properties, Grid/Flexbox
- `prefers-color-scheme`, `prefers-reduced-motion`

## License

Part of TIHULU Media Center — see root LICENSE/NOTICE.