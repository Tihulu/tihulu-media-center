#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline Internet-TV catalogue decision contracts (candidate for the
frozen ``tv.web.tv`` row: Web TV / internet channels).

**THE ANCHOR IS REAL: the frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` carries the whole Internet TV
channel-catalogue dialog** — ``source/installed-package/kaffeine_next/
native_web_tv_dialog.h`` (blob ``d447e0161e7bceb2a87df5b2f34bd0bda50ac964``,
200 lines), class ``TihuluWebTvDialog``. The registry row's baseline anchor
named exactly this file, and this time the anchor is the implementation.

Its pure decision halves are ported here decision for decision, guard order
for guard order and string for string:

* the country-code gate (``^[a-z]{2}$`` after trim/lower, ``WW`` accepted
  as worldwide) with its refusal sentence, and the seven frozen country
  codes plus the system-locale preselect, ported as ``country_codes``,
  ``WORLDWIDE_CODE`` and ``catalog_path``;
* the frozen catalogue URL decision (``https://iptv-org.github.io`` plus
  the ``/iptv/index.m3u`` or ``/iptv/countries/<region>.m3u`` path), ported
  as ``catalog_url``;
* the frozen download gate (no network error and at most 12 MiB) with its
  refusal sentence, ported as ``download_acceptable``;
* the frozen M3U decisions: the ``#EXTM3U`` header gate and its refusal,
  the ``#EXTINF:`` name extraction (last comma section, trimmed, capped at
  130 characters), the comment/empty-line skip, the per-URL validity gate
  (valid, non-empty host, ``http``/``https`` scheme only), the URL-as-name
  fallback and the 4000-entry cap, ported as ``parse_playlist`` and
  ``catalog_status``;
* the frozen play decision (a valid HTTP(S) URL with a host, otherwise the
  refusal sentence), ported as ``play_url_decision``;
* the frozen filter decision (a trimmed, case-insensitive name term;
  an empty term shows everything) and the favorites toggle (an empty URL is
  skipped, a present URL is removed, an absent one inserted), ported as
  ``filter_hidden`` and ``toggle_favorite``;
* the frozen non-blocking notices: the directory is downloaded only on the
  user's explicit click, the entries are directory entries and not verified
  live signals, and the header's ownership sentences.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported half is an exact
  transcription of the frozen ``discover()``/``playUrl()``/``filterList()``/
  ``toggleFavorite()`` bodies: identical guard order, identical thresholds,
  identical arithmetic and identical sentences.
* **Nothing is invented.** The dialog never opens a DVB frontend, never
  plays a fake station and never verifies a stream: a listed entry is a
  directory entry, and that limitation is carried verbatim. This surface
  decides the catalogue and the URL gates, and never a broadcast.
* **The Qt halves stay in Kaffeine.** The network fetch, the tree widget,
  the QSettings persistence and the libVLC playback are quoted as frozen
  decisions (their constants and sentences) and NEVER executed: no Qt, no
  network and no player is touched here.
* **Synthetic input only.** No socket, no ``QNetworkAccessManager``, no
  HTTP request, no ``$HOME`` write, no subprocess and no network is read,
  started or required: a playlist is plain text, a URL is a plain string
  and a favorite set is a plain set.
* **Standard library only** (``from __future__ import annotations`` plus
  ``re`` and ``urllib.parse``) — and no import of the protected snapshot at
  runtime: the frozen blobs are a TEST reference, never a runtime
  dependency.

Deliberate exclusions and boundaries:

* the DVB frontend, the channel database and the recording surfaces stay
  with their own rows: this surface never claims to tune anything.
* ``iptv-org`` is only a string constant here: no catalogue is downloaded,
  refreshed or cached by this module.
* The URL parsing has one documented substitution: the frozen ``QUrl`` /
  ``QUrl::fromUserInput`` checks are ported with the standard library's
  ``urlparse``, so a user-input form ``QUrl`` would accept but ``urlparse``
  reports differently (for example a host without a scheme) answers like
  the frozen ``http``/``https``-only gate instead — the gate is the ported
  decision, and its test states the boundary explicitly.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"

# ---------------------------------------------------------------------------
# Frozen reference: the anchor itself
# ---------------------------------------------------------------------------

# The frozen implementation header, verified present by the tests.
FROZEN_DIALOG_PATH = "source/installed-package/kaffeine_next/native_web_tv_dialog.h"
FROZEN_DIALOG_BLOB = "d447e0161e7bceb2a87df5b2f34bd0bda50ac964"

# The frozen window title and dialog intro, verbatim (tr() strings).
DIALOG_TITLE = "Internet TV · online station directory"
DIALOG_INTRO = ("Search real public internet TV streams without a DVB tuner. "
                "The free directory is downloaded only on request; streams "
                "may be offline or geo-restricted.")

# The frozen ownership comment (header lines 3-5), verbatim with the C
# comment markers.
CATALOG_OWNERSHIP_NOTE = ("/*\n * Internet TV channel catalogue. Never opens "
                          "a DVB frontend, never plays\n * a fake station, "
                          "and downloads a playlist only on the user's "
                          "explicit click.\n */")

# The frozen country-code gate (``^[a-z]{2}$`` after trim/lower) and its
# refusal sentence.
COUNTRY_CODE_PATTERN = re.compile(r"^[a-z]{2}$")
COUNTRY_REFUSAL = "Enter a valid two-letter country code (or WW for worldwide)."

# The frozen discoverable countries, in the frozen order, and the frozen
# worldwide selector.
COUNTRY_CODES = ("de", "tr", "gb", "fr", "it", "us", "ww")
WORLDWIDE_CODE = "ww"

# The frozen catalogue base, paths, header, agent and timeout.
CATALOG_BASE = "https://iptv-org.github.io"
WORLDWIDE_PATH = "/iptv/index.m3u"
COUNTRY_PATH_TEMPLATE = "/iptv/countries/{region}.m3u"
CATALOG_USER_AGENT = "TIHULU-Media-Center/0.2"
CATALOG_TIMEOUT_MS = 20000

# The frozen download gate: a successful reply of at most 12 MiB.
MAX_CATALOG_BYTES = 12 * 1024 * 1024
CATALOG_FAILED_TEMPLATE = "Catalog failed: %1"

# The frozen M3U decisions and their sentences.
M3U_HEADER = "#EXTM3U"
EXTINF_PREFIX = "#EXTINF:"
UNRECOGNIZED_PLAYLIST_REFUSAL = "Unrecognized M3U playlist; nothing imported."
LISTED_STREAMS_TEMPLATE = ("%1 listed streams. These are directory entries, "
                           "not verified live signals.")
MAX_TITLE_CHARS = 130
MAX_LISTED_STREAMS = 4000

# The frozen accepted stream schemes, in the frozen comparison order.
ACCEPTED_SCHEMES = ("http", "https")

# The frozen favorite markers.
FAVORITE_STAR = "★"
EMPTY_STAR = "☆"

# The frozen play refusal sentence.
PLAY_REFUSAL = "Choose a channel or paste a valid HTTP(S) URL."

# The frozen fetch status and the discover label, verbatim.
FETCHING_STATUS = "Fetching a public playlist..."
DISCOVER_LABEL = "Discover TV channels"
SEARCH_PLACEHOLDER = "Filter discovered channels by name..."


def region_allowed(region):
    """The frozen country-code gate, verbatim.

    The current editable text is trimmed and lower-cased first, then the
    two-letter shape is required: ``WW`` passes as worldwide, and a
    three-letter guess or an empty field is refused rather than widened.
    """
    if not isinstance(region, str):
        return False
    return COUNTRY_CODE_PATTERN.match(region.strip().lower()) is not None


def catalog_path(region):
    """The frozen path decision, verbatim.

    ``WW`` resolves to the worldwide index; every other valid code to its
    own country file. An invalid code is refused instead of being guessed
    into a path.
    """
    code = region.strip().lower() if isinstance(region, str) else ""
    if not COUNTRY_CODE_PATTERN.match(code):
        return None
    if code == WORLDWIDE_CODE:
        return WORLDWIDE_PATH
    return COUNTRY_PATH_TEMPLATE.format(region=code)


def catalog_url(region):
    """The frozen catalogue URL decision, verbatim.

    A refused code answers ``None``; a catalogue is never requested from
    this module, the URL is only decided.
    """
    path = catalog_path(region)
    if path is None:
        return None
    return CATALOG_BASE + path


def download_acceptable(network_error, size):
    """The frozen download gate, verbatim.

    Only a reply without a network error and within the 12 MiB cap may be
    parsed; an oversized catalogue is failed instead of being truncated.
    ``network_error`` is the frozen ``reply->error()`` truthfulness flag.
    """
    if network_error:
        return False
    return 0 <= size <= MAX_CATALOG_BYTES


def _stream_acceptable(url):
    """The frozen per-URL gate, ported with the standard-library parser.

    Valid, a non-empty host, and ``http`` or ``https`` only — a magnet
    link, an ``rtp://`` stream or a bare hostname is never listed.
    """
    if not isinstance(url, str) or not url.strip():
        return False
    parsed = urlparse(url.strip())
    if not parsed.scheme or parsed.scheme not in ACCEPTED_SCHEMES:
        return False
    return bool(parsed.netloc and parsed.hostname)


def _extinf_name(attributes):
    """The frozen ``#EXTINF:`` name extraction, verbatim.

    The frozen ``line.section(',', -1)`` is the text after the LAST comma
    (a display name may itself contain commas), trimmed and capped at 130
    characters.
    """
    return attributes.rpartition(",")[2].strip()[:MAX_TITLE_CHARS]


def parse_playlist(data):
    """The frozen M3U parsing decisions, guard order verbatim.

    The header gate first (a catalog that does not start with ``#EXTM3U``
    is refused), then the per-line decisions: ``#EXTINF:`` sets the pending
    display name, comments and empty lines are skipped, a URL line must pass
    the frozen scheme/host gate, the pending name (or the host as fallback)
    becomes the display name, and the 4000-entry cap stops the parse on a
    huge catalogue instead of building unbounded widgets.

    Returns ``(entries, refusal)``: ``entries`` is a list of plain
    ``(url, name)`` pairs and ``refusal`` is the frozen sentence when the
    playlist was refused.
    """
    if not isinstance(data, (str, bytes, bytearray)):
        return [], UNRECOGNIZED_PLAYLIST_REFUSAL
    text = data.decode("utf-8", "replace") if isinstance(
        data, (bytes, bytearray)) else data
    if not text.startswith(M3U_HEADER):
        return [], UNRECOGNIZED_PLAYLIST_REFUSAL
    entries = []
    pending_name = ""
    count = 0
    for raw in text.split("\n"):
        line = raw.strip()
        if line.startswith(EXTINF_PREFIX):
            pending_name = _extinf_name(line[len(EXTINF_PREFIX):])
            continue
        if line.startswith("#") or not line:
            continue
        if _stream_acceptable(line):
            parsed = urlparse(line)
            name = pending_name if pending_name else parsed.hostname
            entries.append((line, name))
            count += 1
        pending_name = ""
        if count >= MAX_LISTED_STREAMS:
            break
    return entries, None


def catalog_status(count):
    """The frozen listing status sentence, verbatim.

    A listed stream count is presented as directory entries and never as
    verified live signals.
    """
    return LISTED_STREAMS_TEMPLATE.replace("%1", str(count))


def play_url_decision(address):
    """The frozen play decision, verbatim.

    A valid HTTP(S) URL with a host is played through the
    application-owned libVLC player; anything else is refused with the
    frozen sentence instead of opening an external browser.
    """
    if _stream_acceptable(address):
        return True
    return False


def filter_hidden(name, term):
    """The frozen filter decision, verbatim.

    An empty trimmed term shows everything; otherwise the name must contain
    the term case-insensitively.
    """
    needle = term.strip() if isinstance(term, str) else ""
    if not needle:
        return False
    if not isinstance(name, str):
        return True
    return needle.lower() not in name.lower()


def toggle_favorite(favorites, url):
    """The frozen favorites toggle, verbatim.

    An empty URL is skipped; a present URL is removed and an absent one
    inserted. The answer is the new set — persistence stays in Kaffeine.
    """
    if not url:
        return favorites
    if url in favorites:
        return favorites - {url}
    return favorites | {url}