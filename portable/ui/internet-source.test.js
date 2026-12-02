/**
 * Internet Source Tests — TIHULU Portable UI (playback.internet)
 *
 * The browser port of the frozen legacy "Web TV / Internet channels..."
 * action (TROUBLESHOOTING_2026-11-08.md:19): an EXPLICIT user action adds an
 * owner-typed http(s) URL, the URL is BOUNDED and SANITIZED in the pure state
 * module (http/https only, no credentials, no private/loopback/local host,
 * bounded host/path length — every denial an honest code), the entry lands in
 * a SESSION-ONLY bounded list, and the load goes through the EXISTING media
 * pipeline (the same paused state loader and <video> element load the
 * configured host-served path uses): NO autoplay, NO fetch, NO catalog
 * request. ASR/translation/volume/Stop invalidation stays the shipped
 * source-change integration.
 *
 * Pure sanitizer and registry contracts run against the SHIPPED state.js
 * module; the DOM wiring is asserted against the shipped app.js/index.html
 * sources (comments stripped), exactly like the subtitle and reading-comfort
 * guards. No behavior is duplicated or monkey-patched here. The agent runs NO
 * network: every URL is a fixture string.
 */

import { test, describe, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import {
  getState,
  resetState,
  sanitizeInternetUrl,
  addInternetSource,
  removeInternetSource,
  clearInternetSources,
  setExternalMediaSourcePaused,
  MAX_INTERNET_SOURCES,
  MAX_INTERNET_URL_CHARS,
  MAX_INTERNET_HOST_CHARS,
  MAX_INTERNET_PATH_CHARS,
  INTERNET_ERROR_LABEL_KEYS,
  InternetUrlError,
  UI_LANGUAGE_CODES,
  translate
} from './state.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const appSource = readFileSync(join(HERE, 'app.js'), 'utf8');
const htmlSource = readFileSync(join(HERE, 'index.html'), 'utf8');
const audioSource = readFileSync(join(HERE, 'media-audio.js'), 'utf8');
const stateSource = readFileSync(join(HERE, 'state.js'), 'utf8');

/** Remove comments so wiring assertions never match prose. */
function stripComments(source) {
  return source.replace(/\/\*[\s\S]*?\*\//g, ' ').replace(/(^|\s)\/\/[^\n]*/g, '$1');
}

/** Every honest denial code, so a new one cannot ship without a message. */
const DENIAL_CODES = [
  'not_a_string', 'empty', 'invalid_url', 'url_too_long', 'bad_scheme',
  'credentials', 'no_host', 'bad_host', 'host_too_long', 'private_host',
  'bad_port', 'path_too_long'
];

// A public fixture host only — the agent never opens a network connection.
const PUBLIC = 'https://example.com';

describe('sanitizeInternetUrl — bounded http(s) sanitizer', () => {
  test('accepts a public https URL and normalizes it (lowercase host, no fragment)', () => {
    const result = sanitizeInternetUrl('HTTPS://Example.COM/Live/Channel.MPD?token=abc#frag');
    assert.equal(result.ok, true);
    assert.equal(result.scheme, 'https');
    assert.equal(result.host, 'example.com');
    assert.equal(result.hostname, 'example.com');
    assert.equal(result.url, 'https://example.com/Live/Channel.MPD?token=abc');
    assert.equal(result.path, '/Live/Channel.MPD');
  });

  test('accepts a public http URL with an explicit port', () => {
    const result = sanitizeInternetUrl('http://cdn.example.com:8080/stream.mp4');
    assert.equal(result.ok, true);
    assert.equal(result.url, 'http://cdn.example.com:8080/stream.mp4');
    assert.equal(result.host, 'cdn.example.com:8080');
  });

  test('drops ONE trailing FQDN root dot, never more than one', () => {
    assert.equal(sanitizeInternetUrl(`${PUBLIC}./a.m3u8`).url, 'https://example.com/a.m3u8');
  });

  test('accepts a PUBLIC IPv4 literal but refuses loopback and private ranges', () => {
    assert.equal(sanitizeInternetUrl('http://93.184.216.34/stream.ts').ok, true);   // public
    for (const host of [
      'http://127.0.0.1/x', 'http://127.8.9.9/x', 'http://10.1.2.3/x',
      'http://192.168.0.5/x', 'http://172.16.4.5/x', 'http://172.31.255.255/x',
      'http://169.254.169.254/latest/meta-data', 'http://100.64.0.1/x',
      'http://0.0.0.0/x', 'http://224.0.0.1/x', 'http://255.255.255.255/x'
    ]) {
      assert.deepEqual(
        sanitizeInternetUrl(host),
        { ok: false, error: InternetUrlError.PRIVATE_HOST },
        `${host} must be refused as a private host`);
    }
  });

  test('refuses loopback/unique-local/multicast IPv6 literals', () => {
    for (const host of [
      'http://[::1]/x', 'http://[::]/x', 'http://[fe80::1]/x',
      'http://[fc00::1]/x', 'http://[fd12:3456::1]/x', 'http://[ff02::1]/x',
      'http://[::ffff:127.0.0.1]/x', 'http://[::ffff:10.0.0.1]/x'
    ]) {
      assert.deepEqual(
        sanitizeInternetUrl(host),
        { ok: false, error: InternetUrlError.PRIVATE_HOST },
        `${host} must be refused as a private host`);
    }
  });

  test('accepts a PUBLIC IPv6 literal', () => {
    const result = sanitizeInternetUrl('http://[2606:2800:220:1:248:1893:25c8:1946]/live.mpd');
    assert.equal(result.ok, true);
    assert.equal(result.url, 'http://[2606:2800:220:1:248:1893:25c8:1946]/live.mpd');
  });

  test('refuses the WHOLE fe80::/10 and fec0::/10 link-local prefixes', () => {
    // fe80::/10 is fe80-febf: the shipped prefix check must classify the whole
    // range, not just the first "fe80:" string.
    for (const host of [
      'http://[fe80::1]/x', 'http://[fe90::1]/x', 'http://[fea0::1]/x',
      'http://[febf::1]/x', 'http://[fec0::1]/x', 'http://[fedf::1]/x',
      'http://[fef0::1]/x'
    ]) {
      assert.deepEqual(
        sanitizeInternetUrl(host),
        { ok: false, error: InternetUrlError.PRIVATE_HOST },
        `${host} is a local-network address`);
    }
  });

  test('refuses the WHOLE ff00::/8 multicast prefix', () => {
    for (const host of ['http://[ff02::1]/x', 'http://[ff0e::1]/x', 'http://[ffff::1]/x']) {
      assert.deepEqual(
        sanitizeInternetUrl(host),
        { ok: false, error: InternetUrlError.PRIVATE_HOST },
        `${host} is a multicast address`);
    }
  });

  test('refuses a private address that arrives EMBEDDED in an IPv6 literal', () => {
    // IPv4-mapped (::ffff:0:0/96), IPv4-compatible (::/96, deprecated) and the
    // well-known NAT64 prefix (64:ff9b::/96) carry an IPv4 verbatim, so a
    // loopback or private IPv4 can never reach the element in disguise.
    for (const host of [
      'http://[::1]/x', 'http://[::2]/x', 'http://[0::1]/x',
      'http://[::127.0.0.1]/x', 'http://[::7f00:1]/x',
      'http://[::10.0.0.1]/x', 'http://[::a00:1]/x',
      'http://[::ffff:127.0.0.1]/x', 'http://[::ffff:10.0.0.1]/x',
      'http://[::ffff:a00:1]/x', 'http://[::ffff:0:0]/x',
      'http://[64:ff9b::10.0.0.1]/x', 'http://[64:ff9b::127.0.0.1]/x',
      'http://[64:ff9b::a00:1]/x'
    ]) {
      assert.deepEqual(
        sanitizeInternetUrl(host),
        { ok: false, error: InternetUrlError.PRIVATE_HOST },
        `${host} embeds a private/loopback IPv4`);
    }
    // A PUBLIC embedded IPv4 stays accepted.
    assert.equal(sanitizeInternetUrl('http://[::ffff:93.184.216.34]/x').ok, true);
    assert.equal(sanitizeInternetUrl('http://[64:ff9b::93.184.216.34]/x').ok, true);
  });

  test('a partially written group is classified by the ADDRESS it denotes', () => {
    // "fd" is the group 0x00fd, NOT 0xfd00: fc00::/7 covers exactly the first
    // 7 bits of the first 16-bit GROUP, so a short group must be expanded
    // before it is masked — otherwise the range test is a guess, not a verdict.
    for (const host of ['http://[fd::1]/x', 'http://[fc::1]/x', 'http://[ff::1]/x', 'http://[fe9::1]/x']) {
      assert.equal(sanitizeInternetUrl(host).ok, true,
        `${host} is NOT inside the private range its digits resemble`);
    }
    for (const host of ['http://[fc00::1]/x', 'http://[fd00::1]/x', 'http://[fdff::]/x']) {
      assert.deepEqual(
        sanitizeInternetUrl(host),
        { ok: false, error: InternetUrlError.PRIVATE_HOST },
        `${host} is inside fc00::/7`);
    }
  });

  test('http/https ONLY: javascript:, data:, file:, blob: and ftp: are refused', () => {
    const cases = [
      'javascript:alert(1)',
      'data:text/html,<script>alert(1)</script>',
      'file:///etc/passwd',
      'blob:https://example.com/abc',
      'ftp://example.com/file.mp4',
      'ws://example.com/socket',
      'gopher://example.com/x'
    ];
    for (const value of cases) {
      assert.deepEqual(
        sanitizeInternetUrl(value),
        { ok: false, error: InternetUrlError.BAD_SCHEME },
        `${value} must be refused before anything else`);
    }
  });

  test('NO credentials in the URL (no userinfo, never "cleaned")', () => {
    for (const value of [
      'https://user:pass@example.com/live.mpd',
      'https://user@example.com/live.mpd',
      'http://token:secret@cdn.example.com:81/stream.mp4'
    ]) {
      assert.deepEqual(
        sanitizeInternetUrl(value),
        { ok: false, error: InternetUrlError.CREDENTIALS },
        `${value} carries credentials and must be refused`);
    }
  });

  test('refuses empty, non-string and control-character input', () => {
    assert.deepEqual(sanitizeInternetUrl('   '), { ok: false, error: InternetUrlError.EMPTY });
    assert.deepEqual(sanitizeInternetUrl(null), { ok: false, error: InternetUrlError.NOT_A_STRING });
    assert.deepEqual(sanitizeInternetUrl(42), { ok: false, error: InternetUrlError.NOT_A_STRING });
    assert.deepEqual(
      sanitizeInternetUrl('https://example.com/a\u0000b'),
      { ok: false, error: InternetUrlError.INVALID_URL });
  });

  test('refuses a string that is not a parseable URL', () => {
    for (const value of ['example.com/live.mpd', 'http://', 'not a url at all']) {
      assert.deepEqual(
        sanitizeInternetUrl(value),
        { ok: false, error: InternetUrlError.INVALID_URL },
        `${value} must be refused`);
    }
  });

  test('bounds the URL length at MAX_INTERNET_URL_CHARS', () => {
    const tooLong = `https://example.com/${'a'.repeat(MAX_INTERNET_URL_CHARS)}`;
    assert.ok(tooLong.length > MAX_INTERNET_URL_CHARS);
    assert.deepEqual(
      sanitizeInternetUrl(tooLong),
      { ok: false, error: InternetUrlError.URL_TOO_LONG });
    // Exactly at the bound is still refused: the host+path check runs after
    // the URL bound and this URL is inside it.
    const atBound = `https://example.com/${'a'.repeat(MAX_INTERNET_URL_CHARS - 20)}`;
    assert.ok(atBound.length <= MAX_INTERNET_URL_CHARS);
    assert.deepEqual(
      sanitizeInternetUrl(atBound),
      { ok: false, error: InternetUrlError.PATH_TOO_LONG });
  });

  test('bounds the host at MAX_INTERNET_HOST_CHARS', () => {
    const label = 'a'.repeat(60);
    const host = Array.from({ length: 5 }, () => label).join('.') + '.com';
    assert.ok(host.length > MAX_INTERNET_HOST_CHARS);
    assert.deepEqual(
      sanitizeInternetUrl(`https://${host}/x`),
      { ok: false, error: InternetUrlError.HOST_TOO_LONG });
  });

  test('bounds the path+query at MAX_INTERNET_PATH_CHARS', () => {
    const path = `/${'b'.repeat(MAX_INTERNET_PATH_CHARS + 10)}`;
    assert.deepEqual(
      sanitizeInternetUrl(`${PUBLIC}${path}`),
      { ok: false, error: InternetUrlError.PATH_TOO_LONG });
    const atBound = `/${'b'.repeat(MAX_INTERNET_PATH_CHARS - 1)}`;
    assert.equal(atBound.length, MAX_INTERNET_PATH_CHARS);
    assert.equal(sanitizeInternetUrl(`${PUBLIC}${atBound}`).ok, true);
  });

  test('refuses hosts that are not usable public names', () => {
    const cases = [
      'http://intranet/x',                       // single label, no TLD
      'http://localhost/x',                      // local name
      'http://media.local/x',                    // mDNS local
      'http://server.lan/x',                     // local network label
      'http://-bad.example.com/x',               // leading hyphen
      'http://bad-.example.com/x',               // trailing hyphen
      'http://example..com/x',                   // empty label
      'http://foo.123/x'                         // all-numeric TLD
    ];
    for (const value of cases) {
      const result = sanitizeInternetUrl(value);
      assert.equal(result.ok, false, `${value} must be refused`);
      assert.ok(
        result.error === InternetUrlError.BAD_HOST
        || result.error === InternetUrlError.PRIVATE_HOST
        || result.error === InternetUrlError.INVALID_URL,
        `${value} refused with a stated code (got ${result.error})`);
    }
  });

  // The WHATWG parser is the authority on port SYNTAX: a non-numeric or
  // greater-than-65535 port is REFUSED by new URL() (a TypeError), so such an
  // input is not a URL at all — invalid_url. Only a port the parser KEEPS can
  // be judged as undialable: port 0 parses, but 0 is never a connectable port,
  // so it — and it alone — is bad_port. (The sanitizer reads the port from the
  // PARSED authority, never from the typed text, so a browser-normalized port
  // such as a padded ":000080" is treated exactly as the element would.)
  test('a port the parser REFUSES is invalid_url; only an undialable one is bad_port', () => {
    for (const value of [
      `${PUBLIC}:65536/x`, `${PUBLIC}:99999/x`, `${PUBLIC}:abc/x`, `${PUBLIC}: 80/x`
    ]) {
      assert.deepEqual(
        sanitizeInternetUrl(value),
        { ok: false, error: InternetUrlError.INVALID_URL },
        `${value} is refused by the URL parser`);
    }
    assert.deepEqual(
      sanitizeInternetUrl(`${PUBLIC}:0/x`),
      { ok: false, error: InternetUrlError.BAD_PORT });
    assert.equal(sanitizeInternetUrl(`${PUBLIC}:65535/x`).ok, true);
    // A padded port the parser normalizes away is exactly what the element loads.
    assert.equal(
      sanitizeInternetUrl('http://cdn.example.com:00000000000000000080/stream.mp4').ok,
      true);
  });

  test('every denial is one of the stated codes (never a silent failure)', () => {
    const known = new Set(Object.values(InternetUrlError));
    assert.equal(known.size, DENIAL_CODES.length);
    const refusals = [
      '', '   ', null, 'javascript:x', 'https://u:p@example.com/',
      'http://127.0.0.1/x', 'http://intranet/x', 'example.com/x',
      `https://example.com/${'c'.repeat(MAX_INTERNET_PATH_CHARS + 1)}`
    ];
    for (const value of refusals) {
      const result = sanitizeInternetUrl(value);
      assert.equal(result.ok, false);
      assert.equal(typeof result.error, 'string');
      assert.ok(known.has(result.error), `${value} must carry a stated code`);
      assert.ok(!result.url, 'a denial never returns a URL');
    }
  });

  test('the sanitizer is pure: no DOM, no network, no element, no storage', () => {
    for (const source of [stateSource]) {
      const handler = source.slice(
        source.indexOf('export function sanitizeInternetUrl'),
        source.indexOf('export function addInternetSource')
      );
      assert.ok(handler.length > 0, 'sanitizeInternetUrl must exist');
      assert.doesNotMatch(handler, /document\.|window\./);
      assert.doesNotMatch(handler, /fetch\(|XMLHttpRequest|WebSocket|navigator\./);
      assert.doesNotMatch(handler, /localStorage|sessionStorage|indexedDB/);
    }
  });
});

describe('addInternetSource — session-only bounded registry', () => {
  beforeEach(() => {
    resetState();
  });

  test('records a bounded entry and NEVER touches media, playback or transport', () => {
    const before = getState();
    const added = addInternetSource('https://example.com/live/42.mpd?x=1');
    assert.equal(added.ok, true);
    assert.equal(added.count, 1);
    assert.equal(added.url, 'https://example.com/live/42.mpd?x=1');
    const entry = added.entry;
    assert.equal(entry.scheme, 'https');
    assert.equal(entry.host, 'example.com');
    assert.equal(entry.path, '/live/42.mpd');
    assert.equal(entry.url.length <= MAX_INTERNET_URL_CHARS, true);
    assert.equal(entry.host.length <= MAX_INTERNET_HOST_CHARS, true);
    const after = getState();
    // The registry is pure state: the media, the playback state and the
    // transport are untouched (the caller loads; NO autoplay ever).
    assert.equal(after.playback, before.playback);
    assert.equal(after.playback, 'empty');
    assert.deepEqual(after.media, before.media);
    assert.deepEqual(after.captions, before.captions);
    assert.deepEqual(after.audio, before.audio);
  });

  test('a re-added URL REPLACES its entry instead of growing a duplicate', () => {
    addInternetSource('https://a.example.com/one.ts');
    addInternetSource('https://b.example.com/two.ts');
    const again = addInternetSource('https://a.example.com/one.ts');
    assert.equal(again.ok, true);
    const sources = getState().internet.sources;
    assert.equal(sources.length, 2);
    assert.equal(sources[sources.length - 1].url, 'https://a.example.com/one.ts');
    assert.notEqual(again.entry.id, 'internet:1');   // a fresh entry id
  });

  test('caps the session list at MAX_INTERNET_SOURCES, dropping the OLDEST', () => {
    for (let i = 0; i < MAX_INTERNET_SOURCES + 3; i++) {
      const result = addInternetSource(`https://host${i}.example.com/s.ts`);
      assert.equal(result.ok, true);
    }
    const sources = getState().internet.sources;
    assert.equal(sources.length, MAX_INTERNET_SOURCES);
    assert.equal(sources[0].host, 'host3.example.com');         // the oldest three are gone
    assert.equal(sources[sources.length - 1].host, `host${MAX_INTERNET_SOURCES + 2}.example.com`);
  });

  test('a denial records NOTHING (no half entry, no silent growth)', () => {
    const refusals = [
      'javascript:alert(1)',
      'https://user:pass@example.com/x',
      'http://127.0.0.1/stream.ts',
      'http://intranet/x',
      '   '
    ];
    for (const value of refusals) {
      const result = addInternetSource(value);
      assert.equal(result.ok, false);
      assert.equal(typeof result.error, 'string');
    }
    assert.deepEqual(getState().internet.sources, []);
  });

  test('the session list is SESSION-ONLY: resetState starts empty', () => {
    addInternetSource('https://example.com/session.ts');
    assert.equal(getState().internet.sources.length, 1);
    resetState();
    assert.deepEqual(getState().internet.sources, []);
    assert.equal(getState().internet.seq, 0);
  });

  test('the session list survives a media source load — and the load stays PAUSED', () => {
    addInternetSource('https://example.com/first.ts');
    addInternetSource('https://example.com/second.ts');
    // The EXISTING pipeline (the shipped paused external-source loader): the
    // state reports PAUSED and the previous source's caption/audio lists are
    // retired — the session Internet list is NOT source state and survives.
    setExternalMediaSourcePaused('https://cdn.example.com/video.mp4');
    const state = getState();
    assert.equal(state.playback, 'paused');
    assert.equal(state.media.src, 'https://cdn.example.com/video.mp4');
    assert.equal(state.media.paused, true);
    assert.equal(state.internet.sources.length, 2);
    assert.deepEqual(state.captions.tracks, []);
    assert.deepEqual(state.audio.tracks, []);
  });

  test('every entry round-trips through the JSON state clone (getState)', () => {
    addInternetSource('https://example.com/a.ts');
    const state = getState();
    assert.deepEqual(state.internet.sources[0], {
      id: 'internet:1',
      scheme: 'https',
      host: 'example.com',
      path: '/a.ts',
      url: 'https://example.com/a.ts'
    });
  });
});

describe('app.js / index.html wiring (shipped sources)', () => {
  const app = stripComments(appSource);

  test('index.html ships the Internet source row exactly once', () => {
    for (const id of [
      'internet-source-panel', 'internet-url-input', 'internet-add-btn', 'internet-source-status'
    ]) {
      const matches = htmlSource.match(new RegExp(`id="${id}"`, 'g')) || [];
      assert.equal(matches.length, 1, `index.html must contain exactly one id="${id}"`);
    }
    assert.match(htmlSource, /<input type="text" id="internet-url-input"/);
    assert.match(htmlSource, /<button id="internet-add-btn" class="secondary-btn"/);
    assert.match(htmlSource, /<span id="internet-source-status" class="asr-status" hidden>/);
    assert.match(htmlSource, /<label for="internet-url-input">/);
  });

  test('app.js binds exactly those elements', () => {
    for (const id of ['internet-source-panel', 'internet-url-input', 'internet-add-btn', 'internet-source-status']) {
      assert.match(appSource, new RegExp(`getElementById\\('${id}'\\)`));
    }
    assert.match(appSource, /internetLabel: document\.querySelector\('label\[for="internet-url-input"\]'\)/);
  });

  test('every new HTML label is a catalog value, re-applied on a language change', () => {
    for (const key of [
      'internet.panel.aria', 'internet.label', 'internet.url.aria',
      'internet.add', 'internet.add.aria'
    ]) {
      assert.match(appSource, new RegExp(`\\['internet[A-Za-z]*', '${key.replace('.', '\\.')}'`));
    }
    // The English HTML is byte-identical to the catalog: applying English at
    // startup must not rewrite a shipped label.
    assert.match(htmlSource, />Internet source \(IPTV \/ Web TV \/ Internet radio\)</);
    assert.match(htmlSource, />Add Internet Source</);
    assert.match(htmlSource, /aria-label="Internet source controls"/);
    assert.match(htmlSource, /aria-label="Internet media URL \(http or https\)"/);
    assert.match(htmlSource, /aria-label="Load the typed Internet source \(http\/https\) through the media player"/);
  });

  test('every denial code has a stated catalog message in ALL THREE languages', () => {
    for (const code of DENIAL_CODES) {
      const key = `internet.error.${code}`;
      assert.match(appSource, new RegExp(`case '${code}': return translate\\('internet\\.error\\.${code}'`));
      for (const language of UI_LANGUAGE_CODES) {
        const value = stateKeys(key, language);
        assert.equal(typeof value, 'string', `${language}:${key} must exist`);
        assert.ok(value.trim().length > 0, `${language}:${key} must not be empty`);
      }
    }
  });

  test('the add path is reachable ONLY from explicit user actions', () => {
    assert.match(appSource,
      /elements\.internetAddBtn\.addEventListener\('click', handleInternetSourceAdd\);/);
    assert.match(appSource,
      /elements\.internetUrlInput\.addEventListener\('keydown', \(e\) => \{[\s\S]*?if \(e\.key === 'Enter'\) handleInternetSourceAdd\(\);/);
    // Nothing adds a source on load, on a media event or from a timer.
    assert.doesNotMatch(appSource, /setInterval\([^)]*\)\s*;?\s*\/\/[^\n]*internet/);
  });

  test('the load uses the EXISTING pipeline (state loader + element src/load)', () => {
    // The WHOLE loader function is inspected: the status call that ends the
    // body carries the bounded position/max values, so slicing before it
    // would hide them.
    const handler = appSource.slice(
      appSource.indexOf('async function loadInternetSourcePaused'),
      appSource.indexOf('\nfunction setInternetSourceStatus')
    );
    assert.ok(handler.length > 0, 'loadInternetSourcePaused must exist');
    assert.match(handler, /setExternalMediaSourcePaused\(entry\.url\);/);
    assert.match(handler, /elements\.videoPlayer\.src = entry\.url;/);
    assert.match(handler, /elements\.videoPlayer\.load\(\);/);
    // The same session-only registry the state owns, bounded by its own cap.
    assert.match(handler, /getState\(\)\.internet\.sources/);
    assert.match(handler, /MAX_INTERNET_SOURCES/);
  });

  test('the Internet path NEVER plays media (no autoplay)', () => {
    // Comments stripped: a prose word must never satisfy or break a code claim.
    const handler = app.slice(
      app.indexOf('function handleInternetSourceAdd'),
      app.indexOf('function setInternetSourceStatus')
    );
    assert.ok(handler.length > 0, 'handleInternetSourceAdd must exist');
    assert.doesNotMatch(handler, /\.play\(\)/);
    assert.doesNotMatch(handler, /autoplay/i);
    // The claim-shaped opposite: exactly ONE play() call site exists in the
    // whole app — the explicit transport toggle.
    assert.equal((appSource.match(/elements\.videoPlayer\.play\(\)/g) || []).length, 1);
  });

  test('the stale-session guard and the SHIPPED ASR invalidation integration', () => {
    const handler = appSource.slice(
      appSource.indexOf('async function loadInternetSourcePaused'),
      appSource.indexOf('function setInternetSourceStatus')
    );
    assert.match(handler, /const loadToken = \+\+sourceLoadToken;/);
    assert.match(handler, /userStopping = false;/);
    assert.match(handler, /await stopAnalysisForSourceChange\(\);/);
    assert.match(handler, /if \(loadToken !== sourceLoadToken\) return;/);
    // Not a File queue item: the queue is dropped like the configured path.
    assert.match(handler, /playlistFiles\.clear\(\);/);
    assert.match(handler, /clearPlaylist\(\);/);
  });

  test('no network surface: no fetch, socket, XHR or postMessage anywhere', () => {
    for (const [name, source] of [['app.js', appSource], ['state.js', stateSource]]) {
      assert.doesNotMatch(source, /fetch\(|XMLHttpRequest|WebSocket|postMessage/,
        `${name} must not open a network surface`);
    }
  });

  test('no catalog request: nothing downloads or resolves a remote playlist', () => {
    // The frozen legacy Web TV action downloads an iptv-org M3U catalog; the
    // browser port NEVER does (no request surface exists), so a source is
    // always an owner-typed URL.
    for (const [name, source] of [['app.js', appSource], ['index.html', htmlSource]]) {
      assert.doesNotMatch(source, /iptv-org|\.m3u\?|catalogUrl|downloadCatalog/,
        `${name} must not reference a remote catalog`);
    }
  });
});

describe('unchanged integration (ASR / translation / volume / Stop)', () => {
  test('the shipped transport Stop, volume and element audio controls are untouched', () => {
    // Volume stays the element-local CP62 module (media-audio.js): no fetch,
    // no network, no playback from it.
    assert.doesNotMatch(audioSource, /fetch\(|XMLHttpRequest|WebSocket|\.play\(/);
    assert.match(audioSource, /export function createMediaAudioControls/);
    // The shipped Stop transaction and the analysis invalidation keep their
    // own functions; the Internet path only CALLS them.
    assert.match(appSource, /function setMediaStopped|setMediaStopped\(/);
    assert.match(appSource, /async function stopAnalysisForSourceChange\(\) \{/);
    assert.match(appSource, /function invalidatePendingAnalysisResponse\(\) \{/);
    assert.match(appSource, /function invalidatePendingTranslationResponse\(\) \{/);
  });

  test('the shipped source-change loaders keep their paused contract', () => {
    for (const name of ['loadMediaPaused', 'setExternalMediaSourcePaused']) {
      assert.match(stateSource, new RegExp(`export function ${name}\\(`));
    }
    // The Internet path adds NO autoplay option of its own: the paused loaders
    // above are the only way an Internet source reaches the element.
    assert.doesNotMatch(appSource, /setExternalMediaSource\(/);
  });
});

/** Read one catalog value through the SHIPPED translate() for a language. */
function stateKeys(key, language) {
  return translate(key, language);
}

describe('session list bookkeeping (removal, clear, derived current row)', () => {
  beforeEach(() => {
    resetState();
  });

  test('removing an entry keeps the others and never touches the media', () => {
    const first = addInternetSource('https://example.com/one.ts').entry;
    addInternetSource('https://example.com/two.ts');
    setExternalMediaSourcePaused('https://example.com/one.ts');
    const before = getState();
    assert.equal(removeInternetSource(first.id), true);
    const after = getState();
    assert.equal(after.internet.sources.length, 1);
    assert.equal(after.internet.sources[0].url, 'https://example.com/two.ts');
    // Removing an entry is NOT a transport action: the media, the playback
    // state and the loaded source are untouched.
    assert.deepEqual(after.media, before.media);
    assert.equal(after.playback, before.playback);
    // An unknown id removes nothing and reports the refusal.
    assert.equal(removeInternetSource('internet:nope'), false);
    assert.equal(removeInternetSource(null), false);
    assert.equal(getState().internet.sources.length, 1);
  });

  test('clearInternetSources empties the list without unloading media', () => {
    addInternetSource('https://example.com/one.ts');
    setExternalMediaSourcePaused('https://example.com/one.ts');
    const before = getState();
    assert.equal(clearInternetSources(), true);
    const after = getState();
    assert.deepEqual(after.internet.sources, []);
    assert.deepEqual(after.media, before.media);        // media stays loaded
    assert.equal(after.media.src, 'https://example.com/one.ts');
    // A second clear is a no-op that reports it.
    assert.equal(clearInternetSources(), false);
  });

  test('the list bound holds after removals (bounded memory, never growth)', () => {
    for (let i = 0; i < MAX_INTERNET_SOURCES + 4; i++) {
      addInternetSource(`https://list${i}.example.com/s.ts`);
    }
    assert.equal(getState().internet.sources.length, MAX_INTERNET_SOURCES);
    removeInternetSource(getState().internet.sources[0].id);
    assert.equal(getState().internet.sources.length, MAX_INTERNET_SOURCES - 1);
    addInternetSource('https://fresh.example.com/s.ts');
    assert.equal(getState().internet.sources.length, MAX_INTERNET_SOURCES);
  });

  test('the loaded row is DERIVED from the loaded source, never remembered', () => {
    // The panel marks the row the element NOW holds. A source that matches no
    // session row (another configured URL) marks NOTHING, so a stale row can
    // never claim to be the current source.
    addInternetSource('https://example.com/one.ts');
    setExternalMediaSourcePaused('https://example.com/one.ts');
    let state = getState();
    assert.ok(state.internet.sources.find((s) => s.url === state.media.src),
      'the loaded source IS the session row');
    setExternalMediaSourcePaused('https://other.example.com/not-in-list.ts');
    state = getState();
    assert.equal(state.internet.sources.some((s) => s.url === state.media.src), false);
  });
});

describe('visible session list wiring (app.js / index.html)', () => {
  const app = stripComments(appSource);

  test('index.html ships the list region once and app.js binds it', () => {
    assert.equal((htmlSource.match(/id="internet-sources"/g) || []).length, 1);
    assert.match(htmlSource, /<ol id="internet-sources" class="playlist-items" aria-label="Session Internet sources">/);
    assert.match(htmlSource, /<p class="limitation-notice" id="internet-source-notice">/);
    assert.match(appSource, /internetSources: document\.getElementById\('internet-sources'\)/);
    assert.match(appSource, /internetNotice: document\.getElementById\('internet-source-notice'\)/);
  });

  test('every new label is a catalog read in all three languages', () => {
    for (const row of [
      "['internetSources', 'internet.list.aria', 'aria-label'],",
      "['internetNotice', 'internet.notice'],",
      "['internetUrlInput', 'internet.url.placeholder', 'placeholder'],"
    ]) {
      assert.ok(appSource.includes(row), `STATIC_LABELS must ship ${row}`);
    }
    for (const key of ['internet.list.aria', 'internet.list.empty',
      'internet.remove.aria', 'internet.notice', 'internet.url.placeholder']) {
      for (const language of UI_LANGUAGE_CODES) {
        const value = stateKeys(key, language);
        assert.equal(typeof value, 'string', `${language}:${key} must exist`);
        assert.ok(value.trim().length > 0, `${language}:${key} must not be empty`);
        if (language !== 'en') {
          assert.notEqual(value, stateKeys(key, 'en'), `${language}:${key} must be translated`);
        }
      }
    }
  });

  test('the list is rendered from the state and rewritten only on a signature change', () => {
    assert.match(appSource, /updateInternetSources\(state\.internet, state\.media\.src\);/);
    const mirror = balanced(appSource, 'function updateInternetSources(internet, mediaSrc) {');
    assert.match(mirror, /JSON\.stringify\(\[sources\.map\(\(source\) => source\.id\), loadedId \|\| null\]\)/);
    assert.match(mirror, /if \(signature === lastInternetSignature\) return;/);
    // The current row is DERIVED from the loaded source, never remembered.
    assert.match(mirror, /sources\.find\(\(source\) => source\.url === mediaSrc\)/);
    assert.match(mirror, /if \(entry\.id === loadedId\) \{\s*\n\s*load\.setAttribute\('aria-current', 'true'\)/);
    // Rows are real buttons, keyboard reachable, with their own Remove.
    assert.match(mirror, /dataset\.internetAction = 'load';/);
    assert.match(mirror, /dataset\.internetAction = 'remove';/);
    assert.match(mirror, /translate\('internet\.remove\.aria', currentLanguage\(\)\)/);
    assert.match(mirror, /translate\('internet\.list\.empty', currentLanguage\(\)\)/);
  });

  test('one delegated row listener reloads through the SHARED paused path', () => {
    assert.equal((appSource.match(/internetSources\.addEventListener/g) || []).length, 1);
    assert.match(appSource, /internetSources\.addEventListener\('click', handleInternetRowClick\)/);
    const click = balanced(appSource, 'function handleInternetRowClick(e) {');
    // STALE GUARD: an id the current session state does not hold does nothing.
    assert.match(click, /getState\(\)\.internet\.sources\.find\(\(source\) => source\.id === id\)/);
    assert.match(click, /if \(!entry\) return;/);
    assert.match(click, /removeInternetSource\(entry\.id\);/);
    assert.match(click, /loadInternetSourcePaused\(entry\);/);
    // The row path reuses the SHIPPED loader: it never starts playback.
    assert.doesNotMatch(click, /\.play\(\)/);
  });

  test('the whole panel never plays media and never opens a network surface', () => {
    const panel = appSource.slice(
      appSource.indexOf('// Internet source (playback.internet)'),
      appSource.indexOf('function handleLoadedMetadata')
    );
    assert.ok(panel.length > 0, 'the shipped Internet panel wiring must exist');
    assert.doesNotMatch(panel, /\.play\(\)/);
    assert.doesNotMatch(panel, /fetch\(|XMLHttpRequest|WebSocket|postMessage|iptv-org|catalogUrl/);
    assert.equal((appSource.match(/elements\.videoPlayer\.play\(\)/g) || []).length, 1);
  });

  test('the element-local audio control stays the single volume/mute owner', () => {
    // media-audio.js (CP62) is NOT extended by this feature: it knows nothing
    // about Internet sources and imports nothing.
    assert.doesNotMatch(audioSource, /internet|https?:\/\//);
    assert.match(audioSource, /export function createMediaAudioControls\(media, slider, muteButton\)/);
    assert.doesNotMatch(audioSource, /^\s*import\s/m);
    assert.equal((appSource.match(/createMediaAudioControls\(/g) || []).length, 1);
    // The Internet path enables the SHIPPED audio control the same way every
    // other source path does — no new volume, mute or quality logic.
    assert.match(appSource, /enableTransportControls\(false\);/);
  });
});

/** Extract a balanced brace block starting at an anchor string. */
function balanced(source, anchor) {
  const index = source.indexOf(anchor);
  assert.notEqual(index, -1, `source must contain ${anchor}`);
  const open = source.indexOf('{', index);
  let depth = 0;
  for (let i = open; i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}') {
      depth -= 1;
      if (depth === 0) return source.slice(open, i + 1);
    }
  }
  assert.fail(`unbalanced block at ${anchor}`);
}

describe('honest error codes (every denial has a stated message)', () => {
  test('every sanitizer code maps to a catalog key, in all three languages', () => {
    assert.equal(Object.keys(INTERNET_ERROR_LABEL_KEYS).length, DENIAL_CODES.length);
    for (const code of DENIAL_CODES) {
      const key = INTERNET_ERROR_LABEL_KEYS[code];
      assert.equal(typeof key, 'string');
      for (const language of UI_LANGUAGE_CODES) {
        const value = stateKeys(key, language);
        assert.ok(value && value.trim().length > 0, `${language}:${key} must not be empty`);
      }
    }
  });

  test('internetSourceErrorLabel states every code and never blanks an unknown one', () => {
    for (const code of DENIAL_CODES) {
      const label = stateKeys(INTERNET_ERROR_LABEL_KEYS[code], 'en');
      assert.equal(label, stateKeys(`internet.error.${code}`, 'en'));
      assert.ok(label.trim().length > 0, `${code} must state a reason`);
      assert.notEqual(label, `internet.error.${code}`, `${code} must not fall back to the key`);
    }
    // An unknown code still states a refusal — it never degrades to silence.
    const unknown = stateKeys(INTERNET_ERROR_LABEL_KEYS['some_future_code']
      || 'internet.error.refused', 'en');
    assert.equal(unknown, stateKeys('internet.error.refused', 'en'));
  });
});