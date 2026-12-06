#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline channel-settings decision contracts (candidate for the frozen
``settings.channels`` row: channel/favorites/ordering preferences, whose
accepted evidence is a real editor round trip).

**THE ANCHOR IS REAL: the frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` carries the whole channel
preferences implementation.** The registry row's baseline anchor names
exactly ``source/installed-package/tv_center/channel_prefs.py`` (blob
``8bb2b3a8730b33ae24d06d9087f6d885e92102df``, 95 lines) and this time the
anchor is the implementation: the pure decision halves of the frozen
``profile_key``, ``channel_key``, ``service_type`` and the frozen
``ChannelPreferences`` (``__init__`` validation, ``rows`` build, ``save_rows``
persistence/merge and ``update`` action decisions) are ported here decision
for decision, guard order for guard order and string for string.

Frozen anchors (all at ref ``7821769eb7aed576dd426ec18ffce3696d93a00d``):

* ``source/installed-package/tv_center/channel_prefs.py`` — blob
  ``8bb2b3a8730b33ae24d06d9087f6d885e92102df``, 95 lines: docstring 1-4,
  ``profile_key`` 12-20, ``channel_key`` 22-24, ``service_type`` 26-27,
  ``ChannelPreferences.__init__`` 30-39 (default path 31, default data 32,
  oversize guard 34-35, version guard 37-38), ``rows`` 41-56,
  ``save_rows`` 58-77 (row-count guard 59-60, key guard 64-65, boolean guard
  66-67, entry shape 68-69, profile shape 70, atomic write 71-77),
  ``update`` 79-95.
* ``source/installed-package/tv_center/channels_ui.py`` — blob
  ``7adfb93aafd1e97165fa98dc2dc4b1778fdcacfb``, 130 lines: docstring 1-4,
  ``edit_channels`` 9, filter modes 27-28, ``match`` 62-70, counter 90-92,
  ``toggle`` 98-113, ``bulk`` 115-120, ``save`` 122-128, accept decision 130.
* ``source/installed-package/tv_center/satellite.py`` — blob
  ``43303bc563fe2d2f7844b8fd6d0380b1ce4ab0f7``: docstring 1-4, the frozen
  ``SATELLITES`` mapping 8-13 that ``profile_key`` checks membership against.
* ``source/installed-package/tv_center/desktop.py`` — blob
  ``e868052f31cd92d0a59ea62c183f43e29ef7bc4e``, 885 lines: the import line
  23, construction 56, ``current_profile`` 383-385, the ``display_channels``
  docstring 387 and its visibility comprehension 393-400, the editor round
  trip 450-453 and the scan-preservation question 527-531.
* ``source/installed-package/tv_center/web_desktop.py`` — blob
  ``0d4a7c893a98a113b1c430821681bf584635614a``, 375 lines: the
  ``channel_update`` entry gate and answer 251-258.
* ``source/installed-package/tv_center/README.md`` — blob
  ``7842729b336caee90d9cc43fd81de34e63c47b67``, 326 lines: the capability
  sentences at 52-55, 220-222 and 313-316, quoted verbatim below.
* ``source/worktrees/tihulu-media-fix-1108/tv_center/channel_prefs.py`` —
  blob ``8bb2b3a8730b33ae24d06d9087f6d885e92102df``: an IDENTICAL copy of
  the anchor (same blob id), with its frozen round-trip test
  ``source/worktrees/tihulu-media-fix-1108/tests/test_tv_satellite_ai.py``
  (blob ``e16ec9376a2a1a2d59f6294abdad2df4bf2ec9b8``, 120 lines: the profile
  key assertion at line 26 and the rescan-preservation test at lines 75-90).

The frozen decision contracts, ported:

* the profile-key validation (country, medium, then the satellite membership
  check, in the frozen guard order) with its two refusal sentences;
* the channel identity key (frequency, service id, optional delivery, the
  casefolded name) and the service-type default;
* the load validation: the 2 MB oversize guard, the exact version-1 /
  profiles-mapping guard, the refusal sentences and the default state —
  version 1 is required, never migrated;
* the row build: the per-profile entry lookup, the ``initialized`` flag, the
  default included (``not seen_before``), the default order (index + 10000),
  the ``new`` flag and the ``(order, casefolded name)`` sort;
* the persistence/merge: the 5000-row guard, the per-key guard (string,
  280 characters, no duplicate), the strict boolean guard, the stored entry
  shape and the ``initialized`` profile shape — the atomic write (tempfile
  prefix ``.channelprefs-``, mode ``0o600``, ``os.replace``) is quoted and
  NEVER executed;
* the action decisions: favorite toggle, included toggle, up/down swap with
  the in-range bound, and their refusals, plus the frozen caller gates (the
  editor's silent toggle no-ops, the bulk inclusion actions, the remote
  ``channel_update`` gate, the editor save outcome and accept decision) and
  the main-list visibility (included first, then search, then the filter)
  that decides which channels stay hidden.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported half is an exact
  transcription of the frozen module: identical guard order, identical
  thresholds, identical arithmetic and identical sentences.
* **Nothing is invented.** The scan data itself is never rewritten: only
  metadata for scanned service IDs is stored, and the only rewrite path is
  an explicit owner save. No scan is ever run, no tuner is touched and no
  channel is auto-added on a rescan (new services stay excluded until
  reviewed).
* **Every file half stays in the frozen desktop.** ``Path.home()``,
  ``is_file``/``stat``, ``read_text``/``json.loads``, ``mkdir``,
  ``NamedTemporaryFile``, ``os.chmod`` and ``os.replace`` are excluded: this
  module reads no HOME data, writes no file and never touches the owner's
  preferences file. The caller supplies an already-parsed mapping and its
  byte size; the persistence answer is a plain mapping.
* **The Qt/C++ halves are quoted, never executed.** The PyQt5 dialog in
  ``channels_ui.py`` and the native window in ``desktop.py`` are quoted as
  frozen constants (titles, button labels, mode names, counter sentence) and
  are never constructed here: no Qt import, no widget and no dialog.
* **Synthetic input only.** A channel is a plain object with
  ``frequency``/``service_id``/``name``/``encrypted`` attributes, a row is a
  plain mapping and a refusal is a plain sentence: no I/O, no subprocess, no
  socket, no device and no network.
* **Standard library only** (``from __future__ import annotations`` and
  nothing else) — and no import of the protected snapshot at runtime: the
  frozen blobs are a TEST reference, never a runtime dependency.

Deliberate exclusions and boundaries:

* the frozen atomic write (lines 71-77 of the anchor) is NOT ported as an
  execution: its constants are quoted and the file half is left to the
  frozen desktop;
* ``core.format_frequency`` (the DVB frequency formatter) is NOT imported:
  the visibility decision takes the formatted text as a callable argument
  instead, so no DVB formatting half leaks in;
* the Kaffeine-side favorites are a DIFFERENT surface and are NOT ported
  here: ``kaffeine_next/native_radio_tab.h`` (frozen ``favorites_`` QSet and
  the ``★ Favorites only`` checkbox) is the radio-library row and
  ``kaffeine_next/native_web_tv_dialog.h`` (frozen ``favorites_`` per URL)
  is the Internet-TV row — both belong to their own rows, not to
  ``settings.channels``;
* the CP122 remote.mobile row and the tv.scan/tv.tune rows are separate
  rows and are not duplicated here; the satellite scan-argument decisions
  live in ``tv_scan.py``, only the ``SATELLITES`` membership constant is
  quoted because ``profile_key`` checks it.
"""
from __future__ import annotations

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"

# ---------------------------------------------------------------------------
# Frozen reference: the anchor and its companions
# ---------------------------------------------------------------------------

FROZEN_CHANNEL_PREFS_PATH = "source/installed-package/tv_center/channel_prefs.py"
FROZEN_CHANNEL_PREFS_BLOB = "8bb2b3a8730b33ae24d06d9087f6d885e92102df"
FROZEN_CHANNELS_UI_PATH = "source/installed-package/tv_center/channels_ui.py"
FROZEN_CHANNELS_UI_BLOB = "7adfb93aafd1e97165fa98dc2dc4b1778fdcacfb"
FROZEN_SATELLITE_PATH = "source/installed-package/tv_center/satellite.py"
FROZEN_SATELLITE_BLOB = "43303bc563fe2d2f7844b8fd6d0380b1ce4ab0f7"
FROZEN_DESKTOP_PATH = "source/installed-package/tv_center/desktop.py"
FROZEN_DESKTOP_BLOB = "e868052f31cd92d0a59ea62c183f43e29ef7bc4e"
FROZEN_WEB_DESKTOP_PATH = "source/installed-package/tv_center/web_desktop.py"
FROZEN_WEB_DESKTOP_BLOB = "0d4a7c893a98a113b1c430821681bf584635614a"
FROZEN_README_PATH = "source/installed-package/tv_center/README.md"
FROZEN_README_BLOB = "7842729b336caee90d9cc43fd81de34e63c47b67"
FROZEN_TWIN_PATH = "source/worktrees/tihulu-media-fix-1108/tv_center/channel_prefs.py"
FROZEN_TEST_PATH = "source/worktrees/tihulu-media-fix-1108/tests/test_tv_satellite_ai.py"
FROZEN_TEST_BLOB = "e16ec9376a2a1a2d59f6294abdad2df4bf2ec9b8"

# The frozen module docstrings, quoted verbatim: what this surface is and is not.
CHANNEL_PREFS_SCOPE_NOTE = ("Per-profile channel manager: favorites, "
                            "inclusion, reordering and scan review.")
SCAN_DATA_SAFETY_NOTE = ("Never overwrite genuine scan data; only metadata "
                         "for scanned service IDs is stored.")
ATOMIC_WRITE_NOTE = ("Safe writes are atomic and confined to a user-owned "
                     "preferences file.")
CHANNELS_UI_SCOPE_NOTE = ("Favorites, explicit inclusion/exclusion and "
                          "ordering are saved separately from the real "
                          "channel scan files. Re-scanning never erases "
                          "those choices.")

# The frozen capability sentences, quoted verbatim with their Markdown
# emphasis and comment markers preserved.
README_WATCH_TV_NOTE = ("- **Watch TV:** search channels by name/frequency and filter by all, favorites,\n"
                        "  television, radio or free-to-air. Favorites and included/excluded choices\n"
                        "  remain in the owner preferences file. Historical imports are explicitly\n"
                        "  unverified until a real scan or tune confirms them.")
README_CHANNEL_MANAGER_NOTE = ("unavailable, never invented. TV/radio services, encrypted status, favorites,\n"
                                "inclusion/exclusion and manual reordering live in **Channel Manager**. On a\n"
                                "rescan, new channels await explicit review and previous selections survive.")
README_MOBILE_CHANNELS_NOTE = ("The same authenticated mobile interface exposes scanned TV/radio channels,\n"
                               "favorites/inclusion/order, starting and cancelling a country/satellite scan,\n"
                               "real signal and scan logs, subtitle mode and Teletext. Native source files\n"
                               "and channel preferences are preserved when scans yield no services.")
SCAN_PRESERVATION_NOTE = ("Existing channels and favorites are preserved "
                          "if no results are found.")
MAIN_LIST_DOCSTRING = "Filter the owner-curated channel list without losing scan data."

# ---------------------------------------------------------------------------
# Frozen limits and constants (quoted, never exceeded, never invented)
# ---------------------------------------------------------------------------

# The frozen profile validation sets (channel_prefs.py line 13).
CHANNEL_PROFILE_COUNTRIES = ("DE", "TR")
CHANNEL_MEDIA = ("t", "c", "s")
SATELLITE_MEDIUM = "s"

# The frozen SATELLITES mapping (satellite.py lines 8-13), quoted verbatim;
# profile_key checks membership against exactly these four positions.
SATELLITES = {
    "S42E0": "Türksat 42.0°E",
    "S13E0": "Hot Bird 13.0°E",
    "S19E2": "Astra 19.2°E",
    "S7E0": "Eutelsat 7.0°E",
}

# The frozen preferences file defaults (channel_prefs.py lines 31-32): the
# path ENDING only — Path.home() is the frozen desktop's decision and is
# never called here.
DEFAULT_PREFERENCES_PATH = ".config/tihulu-tv-center/channel-preferences.json"
PREFERENCES_VERSION = 1
DEFAULT_PREFERENCES_DATA = {"version": PREFERENCES_VERSION, "profiles": {}}

# The frozen bounds: the 2 MB oversize guard (line 34), the 5000-row save
# guard (line 59), the 280-character key guard (line 64), the 10000-based
# default order (line 54) and the profile/entry flags.
MAX_PREFERENCES_BYTES = 2_000_000
MAX_SAVED_CHANNELS = 5000
MAX_CHANNEL_KEY_CHARS = 280
UNORDERED_ORDER_BASE = 10000
INITIALIZED_FLAG = "initialized"
ENTRIES_KEY = "entries"
PROFILES_KEY = "profiles"
ROW_ORDER_KEY = "order"
ROW_INCLUDED_KEY = "included"
ROW_FAVORITE_KEY = "favorite"

# The frozen atomic-write constants (channel_prefs.py lines 73 and 76):
# quoted only — the write itself is never executed here.
ATOMIC_WRITE_PREFIX = ".channelprefs-"
ATOMIC_WRITE_MODE = 0o600

# The frozen editor constants (channels_ui.py): filter modes (lines 27-28),
# the row actions (lines 39-40), the bulk actions (lines 46-47), the save
# refusal title (line 126) and the accept decision (line 130).
EDITOR_FILTER_MODES = ("All scanned", "Included", "Favorites", "New after scan",
                       "Television", "Radio", "Encrypted")
EDITOR_ACTIONS = (("favorite", "★ Favorite"), ("included", "Add / Remove"),
                  ("up", "Move up"), ("down", "Move down"))
EDITOR_ACTIONS_ONLY = ("favorite", "included", "up", "down")
BULK_ACTIONS = (("all", "Add all"), ("none", "Remove all"),
                ("fta", "Add free-to-air"))
EDITOR_WINDOW_TITLE = "Channel Manager · TV / Radio / Favorites"
EDITOR_HEADING = "Scan results · choose which services to keep"
SAVE_BUTTON_LABEL = "Save channel list & favorites"
SAVE_REFUSAL_TITLE = "Channel list not saved"
EDITOR_ACCEPTED_RESULT = 1
EDITOR_SAVE_REFUSAL_ERRORS = (OSError, ValueError, TypeError)

# The frozen main-list filter names (desktop.py lines 396-400) and the
# frozen counter sentence (channels_ui.py line 92).
MAIN_LIST_FILTERS = ("All", "Favorites", "Television", "Radio", "Free-to-air")
COUNTER_SENTENCE = "{found} found · {included} included · {favorites} favorites"

# The frozen remote operations (web_desktop.py line 254) and answer (258).
REMOTE_CHANNEL_OPERATIONS = ("favorite", "included", "up", "down")
REMOTE_SAVED_ANSWER = {"saved": True}

# The frozen editor-open guard sentence (desktop.py line 451).
EDITOR_NO_CHANNELS_SENTENCE = "Scan first or import an existing channel file."

# ---------------------------------------------------------------------------
# Frozen refusal sentences (quoted verbatim, raised only in frozen order)
# ---------------------------------------------------------------------------

INVALID_PROFILE_REFUSAL = "Invalid channel profile"
UNSUPPORTED_POSITION_REFUSAL = "Unsupported orbital position"
OVERSIZED_REFUSAL = "Oversized channel preferences"
INVALID_VERSION_REFUSAL = "Invalid channel preferences version"
TOO_MANY_CHANNELS_REFUSAL = "Too many scanned channels"
INVALID_CHANNEL_KEY_REFUSAL = "Invalid channel identifier"
INVALID_PREFERENCES_REFUSAL = "Invalid channel preferences"
UNKNOWN_CHANNEL_REFUSAL = "Unknown scanned channel"
UNKNOWN_ACTION_REFUSAL = "Unknown channel action"
INVALID_CHANNEL_CHANGE_REFUSAL = "Invalid channel change"


# ---------------------------------------------------------------------------
# Frozen profile-key and channel-identity decisions
# ---------------------------------------------------------------------------

def profile_key(country: str, medium: str, satellite: str = "") -> str:
    """The frozen ``profile_key`` decision (channel_prefs.py 12-20), verbatim.

    The country/medium refusal comes FIRST; the satellite membership refusal
    is only reached for the satellite medium and checks exactly the frozen
    ``SATELLITES`` positions. A terrestrial or cable profile is
    ``country + "-" + medium``; a satellite profile carries the position.
    """
    if country not in CHANNEL_PROFILE_COUNTRIES or medium not in CHANNEL_MEDIA:
        raise ValueError(INVALID_PROFILE_REFUSAL)
    if medium == SATELLITE_MEDIUM:
        if satellite not in SATELLITES:
            raise ValueError(UNSUPPORTED_POSITION_REFUSAL)
        return country + "-s-" + satellite
    return country + "-" + medium


def current_profile_key(country: str, medium: str, satellite: str = "") -> str:
    """The frozen ``current_profile`` decision (desktop.py 383-385), verbatim.

    The desktop only forwards the selected orbital position for the
    satellite medium and always an empty string otherwise.
    """
    return profile_key(country, medium,
                       satellite if medium == SATELLITE_MEDIUM else "")


def channel_key(channel) -> str:
    """The frozen ``channel_key`` decision (channel_prefs.py 22-24), verbatim.

    The identity is frequency, service id, the optional delivery system (an
    empty string when absent) and the casefolded name — case never splits a
    service into two rows.
    """
    return "%s:%s:%s:%s" % (channel.frequency, channel.service_id,
                            getattr(channel, "delivery", ""),
                            channel.name.casefold())


def service_type(channel) -> str:
    """The frozen ``service_type`` decision (channel_prefs.py 26-27), verbatim.

    A scanned service without a ``kind`` is television; radio rows carry the
    scanner's ``kind``.
    """
    return getattr(channel, "kind", "tv")


# ---------------------------------------------------------------------------
# Frozen load-validation decisions (the file half stays in the desktop)
# ---------------------------------------------------------------------------

def preferences_oversized(size_bytes) -> bool:
    """The frozen oversize guard (channel_prefs.py 34-35), verbatim.

    A preferences file larger than 2 MB is refused before it is even read;
    a caller with no measured size (``None``) never trips the guard.
    """
    return size_bytes is not None and size_bytes > MAX_PREFERENCES_BYTES


def preferences_version_ok(raw) -> bool:
    """The frozen version guard (channel_prefs.py 37-38), verbatim.

    Version 1 exactly and a mapping of profiles — there is NO migration
    path: an older or newer file is refused, never silently upgraded.
    """
    if not isinstance(raw, dict):
        return False
    return raw.get("version") == PREFERENCES_VERSION and isinstance(
        raw.get(PROFILES_KEY), dict)


def empty_preferences() -> dict:
    """The frozen default state (channel_prefs.py 32), verbatim."""
    return {"version": PREFERENCES_VERSION, "profiles": {}}


def default_preferences_file() -> str:
    """The frozen default preferences path ENDING (channel_prefs.py 31).

    Only the path ending is returned: the ``Path.home()`` join is the frozen
    desktop's I/O half and is never executed here, so no HOME data is read.
    """
    return DEFAULT_PREFERENCES_PATH


def load_preferences(raw, size_bytes=None) -> dict:
    """The frozen ``__init__`` decision half (channel_prefs.py 30-39), verbatim.

    Guard order, exactly like the frozen constructor: the oversize refusal
    first, then the version refusal; a caller with no file (``raw`` is
    ``None``) gets the default state. The parsed mapping is returned
    unchanged — reading and parsing stay with the frozen desktop.
    """
    if raw is None:
        return empty_preferences()
    if preferences_oversized(size_bytes):
        raise ValueError(OVERSIZED_REFUSAL)
    if not preferences_version_ok(raw):
        raise ValueError(INVALID_VERSION_REFUSAL)
    return raw


# ---------------------------------------------------------------------------
# Frozen row-build decisions (favorites, inclusion, ordering, new review)
# ---------------------------------------------------------------------------

def default_included(seen_before) -> bool:
    """The frozen default inclusion decision (channel_prefs.py 53), verbatim.

    A profile that was never initialized includes everything on first
    review; after initialization a newly scanned service is NOT auto-added.
    """
    return not seen_before


def default_order(index) -> int:
    """The frozen default order decision (channel_prefs.py 54), verbatim.

    Unordered rows sit at scan index + 10000, far above any explicit order.
    """
    return index + UNORDERED_ORDER_BASE


def new_after_scan(seen_before, key, entries) -> bool:
    """The frozen new-service decision (channel_prefs.py 55), verbatim.

    Only a previously initialized profile marks a service as new — and only
    when this exact key has no stored entry yet.
    """
    return seen_before and key not in entries


def preference_rows(profile: str, channels, data: dict) -> list[dict]:
    """The frozen ``rows`` decision (channel_prefs.py 41-56), verbatim.

    The stored entry lookup, the ``initialized`` flag and every row default
    are the frozen ones; the answer keeps the frozen row shape (``key``,
    ``channel``, ``name``, ``kind``, ``encrypted``, ``favorite``,
    ``included``, ``order``, ``new``) and the frozen
    ``(order, casefolded name)`` sort. ``data`` is a plain mapping like the
    frozen ``self.data``; no file is read.
    """
    profiles = (data or {}).get(PROFILES_KEY, {})
    saved = profiles.get(profile, {})
    entries = saved.get(ENTRIES_KEY, {})
    seen_before = bool(saved.get(INITIALIZED_FLAG, False))
    result = []
    for index, channel in enumerate(channels):
        key = channel_key(channel)
        row = entries.get(key, {})
        result.append({"key": key, "channel": channel,
                       "name": channel.name, "kind": service_type(channel),
                       "encrypted": channel.encrypted,
                       "favorite": bool(row.get(ROW_FAVORITE_KEY, False)),
                       "included": bool(row.get(ROW_INCLUDED_KEY,
                                               default_included(seen_before))),
                       "order": int(row.get(ROW_ORDER_KEY,
                                            default_order(index))),
                       "new": new_after_scan(seen_before, key, entries)})
    return sorted(result, key=lambda row: (row[ROW_ORDER_KEY],
                                           row["name"].casefold()))


def row_counter_sentence(rows) -> str:
    """The frozen editor counter (channels_ui.py 90-92), verbatim.

    The frozen label counts every row, the included rows and the favorites
    with exactly this sentence shape.
    """
    active = sum(bool(row[ROW_INCLUDED_KEY]) for row in rows)
    fav = sum(bool(row[ROW_FAVORITE_KEY]) for row in rows)
    return COUNTER_SENTENCE.format(found=len(rows), included=active,
                                   favorites=fav)


def row_matches_filter(row, mode: str) -> bool:
    """The frozen ``match`` filter decision (channels_ui.py 62-70), verbatim.

    The editor's seven modes in the frozen order: everything, the included
    rows, the favorites, the services new after the last scan, television,
    radio and the encrypted services. The mode names are the frozen combo
    box items — an unknown mode matches nothing, but the Qt combo box only
    ever offers these seven.
    """
    return (mode == "All scanned" or
            (mode == "Included" and row[ROW_INCLUDED_KEY]) or
            (mode == "Favorites" and row[ROW_FAVORITE_KEY]) or
            (mode == "New after scan" and row["new"]) or
            (mode == "Television" and row["kind"] == "tv") or
            (mode == "Radio" and row["kind"] == "radio") or
            (mode == "Encrypted" and row["encrypted"]))


# ---------------------------------------------------------------------------
# Frozen persistence/merge decisions (the atomic write is excluded)
# ---------------------------------------------------------------------------

def saved_entries(rows) -> dict:
    """The frozen ``save_rows`` validation loop (channel_prefs.py 59-69).

    Guard order, exactly like the frozen method: the 5000-row refusal first,
    then the per-key refusal (a string, at most 280 characters, no
    duplicate) and then the strict-boolean refusal — ``type(x) is bool``,
    so 1 and 0 are refused too. The stored entry shape keeps inclusion,
    favorite and the compressed order.
    """
    if len(rows) > MAX_SAVED_CHANNELS:
        raise ValueError(TOO_MANY_CHANNELS_REFUSAL)
    entries = {}
    for n, row in enumerate(rows):
        key = row["key"]
        if not isinstance(key, str) or len(key) > MAX_CHANNEL_KEY_CHARS or key in entries:
            raise ValueError(INVALID_CHANNEL_KEY_REFUSAL)
        if type(row["favorite"]) is not bool or type(row["included"]) is not bool:
            raise ValueError(INVALID_PREFERENCES_REFUSAL)
        entries[key] = {ROW_INCLUDED_KEY: row["included"],
                        ROW_FAVORITE_KEY: row["favorite"],
                        ROW_ORDER_KEY: n}
    return entries


def saved_profile(profile: str, rows) -> dict:
    """The frozen stored-profile shape (channel_prefs.py 70), verbatim.

    Saving marks the profile initialized — that flag is what stops the next
    scan from auto-including new services.
    """
    return {INITIALIZED_FLAG: True, ENTRIES_KEY: saved_entries(rows)}


def save_preferences(profile: str, rows, data: dict) -> dict:
    """The frozen ``save_rows`` merge decision (channel_prefs.py 70), pure.

    Returns the merged preferences mapping with this profile replaced —
    the frozen in-place ``self.data`` mutation reproduced functionally. The
    frozen atomic write (lines 71-77: mkdir, the ``.channelprefs-``
    tempfile, mode 0o600 and ``os.replace``) is quoted above and NEVER
    executed: the caller decides whether anything is written.
    """
    merged = dict(data or empty_preferences())
    profiles = dict(merged.get(PROFILES_KEY, {}))
    profiles[profile] = saved_profile(profile, rows)
    merged[PROFILES_KEY] = profiles
    return merged


# ---------------------------------------------------------------------------
# Frozen action decisions (favorite, inclusion, reordering)
# ---------------------------------------------------------------------------

def neighbor_index(pos: int, action: str, count: int):
    """The frozen swap bound (channel_prefs.py 88-91), verbatim.

    ``up`` and ``down`` target the neighbour; an out-of-range target is
    ``None`` and the row simply does not move (no refusal, no clamp).
    """
    other = pos + (-1 if action == "up" else 1)
    return other if 0 <= other < count else None


def update_rows(rows, key: str, action: str) -> list[dict]:
    """The frozen ``update`` decision half (channel_prefs.py 79-93), verbatim.

    Guard order, exactly like the frozen method: the key is located FIRST
    (an unknown key is the frozen ``KeyError``), then the action is applied
    — favorite toggles, included toggles, up/down swap within bounds —
    and any other action is the frozen ``ValueError``. Rows are mutated in
    place exactly like the frozen method; persistence is NOT performed
    here.
    """
    pos = next((i for i, row in enumerate(rows) if row["key"] == key), -1)
    if pos == -1:
        raise KeyError(UNKNOWN_CHANNEL_REFUSAL)
    if action == "favorite":
        rows[pos]["favorite"] = not rows[pos]["favorite"]
    elif action == "included":
        rows[pos]["included"] = not rows[pos]["included"]
    elif action in ("up", "down"):
        other = neighbor_index(pos, action, len(rows))
        if other is not None:
            rows[pos], rows[other] = rows[other], rows[pos]
    else:
        raise ValueError(UNKNOWN_ACTION_REFUSAL)
    return rows


def channel_update(profile: str, rows, key: str, action: str,
                   data: dict) -> dict:
    """The frozen ``update`` decision (channel_prefs.py 79-95), end to end.

    The ordered action is applied first, then the frozen merge decision
    runs (the frozen method calls ``save_rows`` immediately); the answer is
    the merged mapping the frozen method would have written atomically.
    Every change persists in the frozen flow — there is no uncommitted
    draft state.
    """
    update_rows(rows, key, action)
    return save_preferences(profile, rows, data)


def editor_toggle(rows, key, action) -> list[dict]:
    """The frozen editor ``toggle`` decision (channels_ui.py 98-113), verbatim.

    Unlike ``ChannelPreferences.update`` the editor NEVER refuses and NEVER
    persists: a missing selection (``key is None``), a row that vanished,
    or an action with no button are silent no-ops that only repaint. The
    persistence decision belongs to the explicit Save button.
    """
    if key is None:
        return rows
    pos = next((i for i, row in enumerate(rows) if row["key"] == key), -1)
    if pos < 0:
        return rows
    if action == "favorite":
        rows[pos]["favorite"] = not rows[pos]["favorite"]
    elif action == "included":
        rows[pos]["included"] = not rows[pos]["included"]
    elif action in ("up", "down"):
        other = neighbor_index(pos, action, len(rows))
        if other is not None:
            rows[pos], rows[other] = rows[other], rows[pos]
    return rows


def bulk_inclusion(rows, action: str) -> list[dict]:
    """The frozen bulk decision (channels_ui.py 115-119), verbatim.

    ``all`` includes everything, ``none`` excludes everything and ``fta``
    includes exactly the not-encrypted services; any other value changes
    nothing (the three buttons are the only callers).
    """
    for row in rows:
        if action == "all":
            row[ROW_INCLUDED_KEY] = True
        elif action == "none":
            row[ROW_INCLUDED_KEY] = False
        elif action == "fta":
            row[ROW_INCLUDED_KEY] = not row["encrypted"]
    return rows


# ---------------------------------------------------------------------------
# Frozen caller gates: remote entry, visibility and the editor round trip
# ---------------------------------------------------------------------------

def remote_channel_action_gate(key, operation: str) -> str:
    """The frozen ``channel_update`` gate (web_desktop.py 251-255), verbatim.

    The paired-phone API refuses a non-string key or an operation outside
    the frozen four BEFORE the owner preferences are touched, with the
    frozen refusal sentence. On success the frozen answer is
    ``{"saved": True}``.
    """
    if not isinstance(key, str) or operation not in REMOTE_CHANNEL_OPERATIONS:
        raise ValueError(INVALID_CHANNEL_CHANGE_REFUSAL)
    return key


def visible_curated_rows(rows, query: str, frequency_text, filter_name: str = "All"):
    """The frozen main-list visibility decision (desktop.py 393-400), verbatim.

    Which channels stay HIDDEN is decided here, in the frozen order: a row
    must be included first, then match the (already stripped and casefolded)
    query against the name or the formatted frequency, then match the
    filter — ``All``, ``Favorites``, ``Television``, ``Radio`` or
    ``Free-to-air``. ``frequency_text`` is the caller-supplied frequency
    formatter: the frozen ``core.format_frequency`` is quoted, never
    imported.
    """
    query = (query or "").strip().casefold()
    return [row for row in rows if row[ROW_INCLUDED_KEY] and
            (not query or query in row["name"].casefold() or
             query in frequency_text(row["channel"]).casefold()) and
            (filter_name == "All" or
             (filter_name == "Favorites" and row[ROW_FAVORITE_KEY]) or
             (filter_name == "Television" and row["kind"] == "tv") or
             (filter_name == "Radio" and row["kind"] == "radio") or
             (filter_name == "Free-to-air" and not row["encrypted"]))]


def channel_manager_opens(scanned) -> bool:
    """The frozen editor-open guard (desktop.py 450-452), verbatim.

    The Channel Manager opens only with a non-empty scan result; otherwise
    the frozen information sentence stands and nothing is edited.
    """
    return bool(scanned)


def editor_save_outcome(error=None) -> dict:
    """The frozen editor ``save`` decision (channels_ui.py 122-128), verbatim.

    A save that raises one of the frozen three types (OSError, ValueError,
    TypeError) shows the frozen warning with ``str(error)`` and keeps the
    dialog OPEN — nothing is accepted and the owner can retry; a clean save
    accepts. Any other exception type propagates exactly like the frozen
    dialog.
    """
    if error is None:
        return {"saved": True, "accepted": True}
    if not isinstance(error, EDITOR_SAVE_REFUSAL_ERRORS):
        raise error
    return {"saved": False, "accepted": False,
            "warning": SAVE_REFUSAL_TITLE, "message": str(error)}


def editor_accepted(dialog_result) -> bool:
    """The frozen editor accept decision (channels_ui.py 130), verbatim.

    The channel list is refreshed only when the dialog answered with the
    accepted result (1); Cancel leaves the visible list untouched.
    """
    return dialog_result == EDITOR_ACCEPTED_RESULT