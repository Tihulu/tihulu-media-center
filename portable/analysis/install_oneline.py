#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline installer decision contracts (candidate for the frozen
``install.oneline`` row: the one-line installer that builds and patches a
pinned Kaffeine alongside the system Kaffeine).

**THE ANCHOR IS REAL: the frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` carries the installer
implementation itself** — a 283-line bash installer, not documentation:

* ``source/installed-package/kaffeine_next/install.sh`` (blob
  ``7eb12290feae60bc3f588cf831153f71c21e3771``, 283 lines, re-resolved with
  ``git rev-parse <ref>:<path>``) — its line 3 is the contract itself:
  ``Install TIHULU's Kaffeine-based TV application alongside system
  Kaffeine.`` The registry candidate reason ``source archive only; no
  installer`` is falsified by this blob, exactly as the CP125 lesson demands:
  locate the blobs, never trust a search pattern.

Its pure decision halves are ported here decision for decision, guard order
for guard order and sentence for sentence:

* the platform guards (line 5: ``[[ "$(uname -s)" != Linux || ! -f
  /etc/os-release ]]``) and the os-release distro gate (lines 8-12: the
  sourcing of ``/etc/os-release`` and the ``case " $ID $ID_LIKE "`` match
  against the four frozen family markers);
* the root/user refusal (lines 13-16) and the argument gate with its usage
  exit (lines 21-28);
* the dependency decision (lines 32-40, the frozen APT package list under
  ``--no-install-recommends``) and the optional analogue add-on (lines
  41-44);
* the coexistence decisions — the legacy Kaffeine migration guard and its
  no-clobber copy (lines 52-63), the ``kaffeinerc`` copy guard (lines
  65-68), the preserved-system-Kaffeine banner (lines 29-30) and the
  separate data/prefix/log directories (lines 46-51);
* the version and tag gates — the pinned ``TIHULU_SOURCE_BRANCH`` override
  (lines 106-108), the pinned upstream SHA with its refusal (lines
  115-120), the SQL iterator-fix gate (lines 133-136) and the pinned sidecar
  reinstall (lines 198-201);
* the target-directory and permissions decisions — the frozen path layout,
  the ``mkdir`` targets, the two helper scripts installed with mode 755
  (lines 140-146), the ``test -x`` executable check (line 164), the symlink
  names (lines 168, 244) and the icon paths (lines 169-171, 178, 188-190);
* the custom-logo decisions (lines 179-196): the readable-regular-file
  refusal, the PNG-signature/4 MiB gate and the kept-legacy-PNG notice;
* the launcher heredoc decisions (lines 203-243): the XWayland ``xcb``
  platform, the NVIDIA-aware VLC profile, the four per-session overrides,
  the opt-in ``--lastchannel`` autoplay and the cleaned environment;
* the AI baseline decision (lines 259-270) with its failure notice, and the
  DAB opt-in that invokes the separate welle installer (lines 280-282).

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported half is an exact
  transcription of the frozen installer: identical guard order, identical
  comparisons, identical sentences, identical exit codes. The exit-decision
  mapping is the frozen one — every gate exits 1 except the unknown-argument
  gate, which exits 2.
* **Nothing is invented.** The APT list is the frozen list, the SHA and the
  branch are the frozen pins, the PNG magic and the 4 MiB bound are the
  frozen bytes, and the desktop entry and launcher bodies are the frozen
  heredocs, dollar placeholders included.
* **The process halves stay in the frozen installer.** ``bash``, ``sudo``,
  ``apt-get``, ``dpkg``, ``cmake``, ``git``, ``mkdir``, ``cp``, ``ln``,
  ``chmod``, ``mktemp`` and the ``python3`` logo probe are IO and are NEVER
  executed here: no shell, no package manager, no filesystem, no network, no
  install and no HOME read. The ported halves are comparisons and sentences
  only.
* **Synthetic input only.** An os-release payload is a plain mapping, a
  version/SHA is a plain string, an EUID is a plain integer, an environment
  is a plain mapping, a refusal is a plain sentence and an exit decision is
  a plain integer: no ``os.uname``, no ``/etc/os-release`` read, no
  subprocess, no socket, no clock and no HOME access.
* **Standard library only** (``from __future__ import annotations``) — and
  no import of the protected snapshot at runtime: the frozen blobs are a
  TEST reference, never a runtime dependency.

Deliberate exclusions and boundaries:

* ``install.sh``'s sibling ``install_welle.sh`` (blob
  ``44c79231154dfd649db8324e0ccf9e74ef3e0300``, 64 lines) is the welle.io
  DAB+ BACKEND installer — its own header (line 3-4) says it is ``to be
  controlled by the native Radio tab in TIHULU Kaffeine``. It belongs to the
  radio/welle row (``radio.dab``, whose ported bridge in
  ``portable/analysis/dab_radio.py`` is a read-only client of an
  already-running welle-cli), NOT to this one-line TV-installer row. Only
  the decisions ``install.sh`` itself makes ABOUT it are ported here: the
  copy onto disk with mode 755 (lines 140-143) and the ``--with-dab``
  invocation gate (lines 280-282). Its own Linux/non-root guard, its
  ``apt-get`` presence gate, its pinned ``REVISION`` and its loopback patch
  stay in the radio row;
* the sibling rows' own anchors are NOT ported. ``install.preservation``
  names ``kaffeine_next/README.md`` line 32 (``system Kaffeine executable
  and personal channel database are preserved``) — a DOC_ONLY anchor whose
  REAL implementation lives inside this row's own blob (lines 29-30,
  52-68), so the coexistence decisions are ported here and the row itself
  is not re-implemented. ``install.rollback`` names a ``versions/`` table
  and ``README.md``; that table does not exist at the frozen ref (the root
  tree carries only ``README.md``, ``READY_FOR_REVIEW.txt``,
  ``SECURITY-REVIEW.txt``, ``manifest.json`` and ``source/``), so the only
  tag/rollback-related decisions available are the pinned branch, the
  pinned upstream SHA, the forced sidecar reinstall and the worktree
  cleanup of THIS file — ported here, with the row itself left unresolved;
* ``patch_upstream.py``, ``dvb_diagnostics.sh``, ``packaging/build-deb.sh``,
  the frozen README's shared-QSettings advice and the
  ``qt_link_diagnostics`` process are other surfaces or process halves and
  are not re-implemented here.
"""
from __future__ import annotations

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"

# ---------------------------------------------------------------------------
# Frozen reference: the anchors themselves
# ---------------------------------------------------------------------------

FROZEN_INSTALL_PATH = "source/installed-package/kaffeine_next/install.sh"
FROZEN_INSTALL_BLOB = "7eb12290feae60bc3f588cf831153f71c21e3771"
FROZEN_INSTALL_LINES = 283

# The sibling installer, REPORTED and NOT ported (radio/welle row).
FROZEN_WELLE_PATH = "source/installed-package/kaffeine_next/install_welle.sh"
FROZEN_WELLE_BLOB = "44c79231154dfd649db8324e0ccf9e74ef3e0300"
FROZEN_WELLE_LINES = 64

# The frozen header sentence (line 3), quoted verbatim with its marker.
INSTALL_HEADER = ("Install TIHULU's Kaffeine-based TV application alongside "
                  "system Kaffeine.")

# The frozen strict-mode line (line 4). It is quoted, never applied: this
# port cannot fail open because it executes nothing.
FROZEN_STRICT_MODE = "set -Eeuo pipefail"

# ---------------------------------------------------------------------------
# Frozen exit decisions (plain integers, the frozen exit mapping)
# ---------------------------------------------------------------------------

# Every frozen gate in install.sh exits 1 — the platform, the distro, the
# root, the upstream-revision, the SQL-fix, the two logo, the configure and
# the build gates (lines 6, 11, 15, 119, 134, 182, 186, 152, 160) — except
# the unknown-argument gate, which exits 2 (line 26).
EXIT_PROCEED = 0
EXIT_REFUSED = 1
EXIT_USAGE = 2


def _refusal(exit_code, sentence):
    """A frozen refusal decision: the sentence and its frozen exit code."""
    return {"proceed": False, "exit": exit_code, "sentence": sentence}


def _proceed():
    """A frozen pass-through decision: nothing to refuse, exit 0."""
    return {"proceed": True, "exit": EXIT_PROCEED, "sentence": None}


# ---------------------------------------------------------------------------
# Frozen sentences and refusals (each quoted verbatim with its line anchor)
# ---------------------------------------------------------------------------

# The frozen platform guard sentence (line 6).
PLATFORM_REFUSAL = "Native Kaffeine DVB requires Linux."

# The frozen distro gate sentence (line 11).
DISTRO_REFUSAL = "Requires Debian/Ubuntu/Pop!_OS/Raspberry Pi OS with APT."

# The frozen root refusal (line 14).
ROOT_REFUSAL = ("Run as your desktop user. Only APT system dependencies "
                "use sudo.")

# The frozen usage sentence of the argument gate (line 26), the only exit-2
# decision in the file.
USAGE_REFUSAL = "Usage: bash install.sh [--no-ai] [--with-dab] [--with-analog]"

# The frozen banners (lines 29-30), the coexistence announcement.
BUILD_BANNER = "Building a separate GPL-compatible Kaffeine v2.0.19 fork."
PRESERVATION_BANNER = ("This preserves system Kaffeine, channel lists, "
                       "other SDR programs and AI models.")

# The frozen optional analogue sentence (line 42).
ANALOG_SENTENCE = ("Installing optional local RTL-SDR analogue tools and "
                   "ALSA PCM output.")

# The frozen legacy migration sentence (line 62).
MIGRATION_SENTENCE = ("Imported existing Kaffeine channel database/config "
                      "as independent TIHULU copies.")

# The frozen Conda/Qt detection sentence (line 78).
CONDA_SENTENCE = ("Conda/custom Qt environment detected; build will use "
                  "only system Qt5.")

# The frozen upstream-revision refusal (line 118). The frozen line
# interpolates two shell variables, so the port keeps the frozen holes.
UPSTREAM_REVISION_REFUSAL = ("Unexpected upstream revision: %s (expected "
                             "%s)")

# The frozen SQL iterator-fix refusal and its verification sentence (lines
# 135 and 138).
SQL_FIX_REFUSAL = "FATAL: DVB scan channel-import SQL iterator fix missing."
SQL_FIX_VERIFIED_SENTENCE = ("Verified Kaffeine DVB channel-import SQL "
                             "iterator fix (no past-end iterator).")

# The frozen CMake gate refusals (lines 153 and 159). The frozen lines
# interpolate ``$LOGDIR``, so the port keeps the frozen hole.
CONFIGURE_FAILURE_REFUSAL = "CMake configuration failed; see %s"
BUILD_FAILURE_REFUSAL = "Kaffeine build failed; see %s"

# The frozen build-failure companion sentence (line 160): the launcher is
# deliberately withheld until the build succeeds.
LAUNCHER_WITHHELD_SENTENCE = ("The launcher is deliberately not installed "
                              "until the build succeeds.")

# The frozen Qt link-diagnostics sentences (lines 82, 88, 92-94), read-only
# diagnostics quoted verbatim with their ``%s`` holes preserved.
QT_DIAGNOSTICS_TITLE = "=== Qt5 link diagnostics (read-only) ==="
QT_DIAGNOSTICS_LIB_SENTENCE = "Checking %s against distro Qt5Gui:"
QT_DIAGNOSTICS_UNRESOLVED_SENTENCE = ("If symbols remain unresolved, system "
                                      "Qt5Gui and Qt5WaylandClient")
QT_DIAGNOSTICS_VERSION_SENTENCE = ("may come from incompatible "
                                   "repositories or installed versions.")
QT_DIAGNOSTICS_POLICY_SENTENCE = ("Check apt-cache policy libqt5gui5 "
                                 "libqt5waylandclient5.")

# The frozen custom-logo refusals (lines 181 and 185).
LOGO_REGULAR_REFUSAL = "Custom logo must be a readable regular PNG file."
LOGO_PNG_REFUSAL = "Custom logo failed PNG signature / 4 MiB safety check."

# The frozen kept-legacy-portrait notice (lines 194-195).
LEGACY_ICON_KEPT_SENTENCE = ("Kept legacy user portrait PNG unchanged; "
                             "player SVG is now the default icon.")
LEGACY_ICON_HINT = ("To use the portrait again: "
                    "TIHULU_USE_LEGACY_LOGO=1 tihulu-media-center")

# The frozen AI baseline failure notice (lines 267-268), two echoes of one
# sentence pair.
AI_BASELINE_FAILURE_FIRST = ("Some baseline AI models failed or were "
                             "skipped; TV and existing")
AI_BASELINE_FAILURE_SECOND = ("Whisper/translation models are preserved. "
                              "See AI Model Market.")

# The frozen DAB opt-in sentence (line 281).
DAB_SENTENCE = ("User explicitly selected --with-dab: building pinned "
                "localhost-only welle-cli.")

# The frozen closing sentences (lines 271-279). The ``$HOME`` and
# ``$APPROOT`` holes are the frozen shell holes; the port never reads HOME.
FINAL_MESSAGE_OPEN = "Open TIHULU Media Center (separate app, icon and " \
                     "channel database):"
FINAL_MESSAGE_LAUNCHER = "  $HOME/.local/bin/tihulu-media-center"
FINAL_MESSAGE_AI = "Use TV -> TIHULU AI for Model Market and live subtitles."
FINAL_MESSAGE_FRONTEND = "Only one DVB frontend owner at a time. Inspect " \
                         "with:"
FINAL_MESSAGE_DIAGNOSE = "  $HOME/.local/bin/tihulu-media-center " \
                         "--diagnose-tuner"
FINAL_MESSAGE_SOURCE = "Set DVB-T2 Source in Configure Television before " \
                       "the first channel scan."
FINAL_MESSAGE_SDR = "FM/MW/LW requires a suitable SDR; optional tools: " \
                    "bash install.sh --with-analog"
FINAL_MESSAGE_DAB = "DAB+ Radio is a native tab. Optional welle.io " \
                    "backend (separate SDR):"
FINAL_MESSAGE_WELLE = "  bash $APPROOT/install_welle.sh"

# ---------------------------------------------------------------------------
# Frozen platform guards (quoting the conditionals, executing nothing)
# ---------------------------------------------------------------------------

LINUX_KERNEL_NAME = "Linux"
OS_RELEASE_PATH = "/etc/os-release"

# The frozen distro gate (lines 9-12): the case subject is the string
# " $ID $ID_LIKE " and the four frozen family markers in their frozen order.
DEBIAN_FAMILY_MARKERS = ("debian", "ubuntu", "pop", "raspbian")


def platform_guard(kernel_name, os_release_present):
    """The frozen platform guard, verbatim (install.sh lines 5-7).

    The frozen conditional is ``[[ "$(uname -s)" != Linux || ! -f
    /etc/os-release ]]``; this port takes the kernel name and the
    os-release presence as plain synthetic input and never runs ``uname``
    or touches the filesystem.
    """
    if kernel_name != LINUX_KERNEL_NAME or not os_release_present:
        return _refusal(EXIT_REFUSED, PLATFORM_REFUSAL)
    return _proceed()


def os_release_family_string(os_release):
    """The frozen ``case`` subject, verbatim (line 9).

    ``case " $ID $ID_LIKE "`` builds the space-padded string ``" " + ID +
    " " + ID_LIKE + " "``. A sourced os-release file defines both names; the
    port reads a plain mapping and treats a missing key as the frozen
    empty expansion.
    """
    return " %s %s " % (os_release.get("ID") or "",
                        os_release.get("ID_LIKE") or "")


def distro_guard(os_release):
    """The frozen distro gate decision, verbatim (lines 9-12).

    The frozen ``case`` accepts a family marker only when the padded
    subject CONTAINS it; anything else is the frozen refusal with exit 1.
    """
    subject = os_release_family_string(os_release)
    for marker in DEBIAN_FAMILY_MARKERS:
        if marker in subject:
            return _proceed()
    return _refusal(EXIT_REFUSED, DISTRO_REFUSAL)


def root_guard(euid):
    """The frozen root/user refusal, verbatim (lines 13-16).

    ``(( EUID == 0 ))`` rejects root before any install decision; the APT
    system dependencies still use sudo, which is why the frozen sentence
    says so.
    """
    if euid == 0:
        return _refusal(EXIT_REFUSED, ROOT_REFUSAL)
    return _proceed()


# ---------------------------------------------------------------------------
# Frozen argument gates (mode flags and the usage exit)
# ---------------------------------------------------------------------------

# The frozen flag spellings and the frozen mode default (lines 18-25).
MODE_DEFAULT = "default"
NO_AI_FLAG = "--no-ai"
MODE_NO_AI = "--no-ai"
WITH_DAB_FLAG = "--with-dab"
WITH_ANALOG_FLAG = "--with-analog"
WITH_DAB_OFF = 0
WITH_ANALOG_OFF = 0
WITH_DAB_ON = 1
WITH_ANALOG_ON = 1


def argument_decisions(argv):
    """The frozen argument loop decision, verbatim (lines 21-28).

    The frozen ``for argument in "$@"`` accepts exactly the three frozen
    flags in any order; any other argument produces the frozen usage
    sentence with the frozen exit 2. The result is the frozen variable
    triple: the mode (``default`` unless ``--no-ai`` appeared) and the two
    optional-feature flags as plain integers.
    """
    mode = MODE_DEFAULT
    with_dab = WITH_DAB_OFF
    with_analog = WITH_ANALOG_OFF
    for argument in argv:
        if argument == NO_AI_FLAG:
            mode = MODE_NO_AI
        elif argument == WITH_DAB_FLAG:
            with_dab = WITH_DAB_ON
        elif argument == WITH_ANALOG_FLAG:
            with_analog = WITH_ANALOG_ON
        else:
            return _refusal(EXIT_USAGE, USAGE_REFUSAL)
    return {"proceed": True, "exit": EXIT_PROCEED, "sentence": None,
            "mode": mode, "with_dab": with_dab, "with_analog": with_analog}


def analog_decision(with_analog):
    """The frozen optional analogue add-on decision (lines 41-44).

    The frozen ``(( WITH_ANALOG == 1 ))`` is the only trigger for the
    RTL-SDR tools; the sentence is frozen.
    """
    if with_analog == WITH_ANALOG_ON:
        return {"proceed": True, "exit": EXIT_PROCEED,
                "sentence": ANALOG_SENTENCE}
    return {"proceed": False, "exit": EXIT_PROCEED, "sentence": None}


# ---------------------------------------------------------------------------
# Frozen dependency decisions (the frozen APT list, never installed here)
# ---------------------------------------------------------------------------

# The frozen install flags (lines 32 and 43): ``-y --no-install-recommends``.
APT_INSTALL_FLAGS = ("-y", "--no-install-recommends")

# The frozen dependency list of the native DVB build (lines 33-40), quoted
# package for package in the frozen order.
SYSTEM_DEPENDENCIES = (
    "git", "ca-certificates", "cmake", "g++", "make", "pkg-config",
    "extra-cmake-modules", "qtbase5-dev", "libqt5x11extras5-dev",
    "libkf5coreaddons-dev", "libkf5dbusaddons-dev", "libkf5i18n-dev",
    "libkf5kio-dev", "libkf5solid-dev", "libkf5widgetsaddons-dev",
    "libkf5windowsystem-dev", "libkf5xmlgui-dev", "libvlc-dev",
    "libx11-dev", "libxss-dev", "libdvbv5-dev", "libudev-dev",
    "libqt5sql5-sqlite", "vlc", "python3", "python3-venv", "python3-pip",
    "python3-pyqt5", "ffmpeg", "dvb-tools", "psmisc",
)

# The frozen optional analogue packages (line 43).
ANALOG_DEPENDENCIES = ("rtl-sdr", "alsa-utils")


def dependency_install_decision(with_analog):
    """The frozen dependency decision, verbatim (lines 32-44).

    The system list is always installed; the analogue pair is appended only
    for ``--with-analog``. No package manager is called: the plan is the
    frozen list of plain strings.
    """
    packages = list(SYSTEM_DEPENDENCIES)
    if with_analog == WITH_ANALOG_ON:
        packages += list(ANALOG_DEPENDENCIES)
    return {"proceed": True, "exit": EXIT_PROCEED, "sentence": None,
            "flags": list(APT_INSTALL_FLAGS), "packages": packages}


# ---------------------------------------------------------------------------
# Frozen target directories and permissions (pure path composition)
# ---------------------------------------------------------------------------

# The frozen directory names (lines 46-50, 54-55, 169-171, 188-189).
APPROOT_DIR_NAME = "tihulu-kaffeine"
SOURCE_DIR_NAME = "upstream-v2.0.19"
BUILD_DIR_NAME = "build-system-qt5"
LOGDIR_NAME = "logs"
LEGACY_DATA_DIR_NAME = "kaffeine"
TIHULU_DATA_DIR_NAME = "tihulu-media-center"
LOCAL_BIN_DIR_NAME = ".local/bin"
APPLICATIONS_DIR_NAME = ".local/share/applications"
ICONS_DIR_NAME = ".local/share/icons/hicolor/scalable/apps"
PNG_ICONS_DIR_NAME = ".local/share/icons/hicolor/64x64/apps"

# The frozen helper filenames and the frozen byte-identical filenames.
HELPER_WELLE_INSTALLER = "install_welle.sh"
HELPER_DIAGNOSTICS_SCRIPT = "dvb_diagnostics.sh"
LAUNCHER_FILE_NAME = "tihulu-kaffeine"
STANDALONE_LINK_NAME = "tihulu-media-center"
KAFFEINE_BINARY_NAME = "kaffeine"
DESKTOP_ENTRY_NAME = "tihulu-kaffeine.desktop"
SVG_ICON_NAME = "tihulu-media-center.svg"
PNG_ICON_NAME = "tihulu-media-center.png"
CONFIG_DIR_NAME = ".config"
KAFFEINERC_NAME = "kaffeinerc"
TIHULU_RC_NAME = "tihulu-media-centerrc"

# The frozen permissions, as plain integers (lines 143, 146, 243, 755 and
# 644 are the frozen modes; only the 755s belong to this row's decisions).
HELPER_INSTALL_MODE = 0o755
LAUNCHER_INSTALL_MODE = 0o755

# The frozen ``mkdir -p`` targets (line 51), in the frozen order.
MKDIR_TARGET_NAMES = (APPROOT_DIR_NAME, LOGDIR_NAME, LOCAL_BIN_DIR_NAME,
                      APPLICATIONS_DIR_NAME)

# The frozen decoy check (line 164): ``test -x "$PREFIX/bin/kaffeine"``.
LAUNCHER_BINARY_SUBPATH = "bin/kaffeine"

# The frozen Qt link-diagnostics data (lines 83-86, 90): the four package
# names, the linker cache, the library and the frozen 30-line symbol cap.
QT_DIAGNOSTIC_PACKAGES = ("libqt5core5a", "libqt5gui5",
                          "libqt5waylandclient5", "qtbase5-dev")
QT_DIAGNOSTIC_LIBRARY = "libQt5WaylandClient.so.5"
QT_DIAGNOSTIC_LDCONFIG = "/sbin/ldconfig -p"
QT_DIAGNOSTIC_SYMBOL_PATTERN = "undefined symbol|not found"
QT_DIAGNOSTIC_SYMBOL_LINES = 30
QT_DIAGNOSTIC_SYSTEM_LDD = "/usr/bin/ldd -r"


def target_directories(home):
    """The frozen path layout, verbatim (lines 46-50, 54-55).

    The frozen script expands ``$HOME``; this port takes the home as a
    plain caller-supplied string and composes the same plain paths. No
    directory is created and HOME is never read.
    """
    approot = "%s/.local/share/%s" % (home, APPROOT_DIR_NAME)
    return {
        "APPROOT": approot,
        "SOURCE": "%s/%s" % (approot, SOURCE_DIR_NAME),
        "PREFIX": "%s/.local/opt/%s" % (home, APPROOT_DIR_NAME),
        "BUILD": "%s/%s" % (approot, BUILD_DIR_NAME),
        "LOGDIR": "%s/%s" % (approot, LOGDIR_NAME),
        "LEGACY_DATA": "%s/.local/share/%s" % (home, LEGACY_DATA_DIR_NAME),
        "TIHULU_DATA": "%s/.local/share/%s" % (home, TIHULU_DATA_DIR_NAME),
        "CONFIG_DIR": "%s/%s" % (home, CONFIG_DIR_NAME),
    }


def helper_install_plan(home):
    """The frozen helper install decision, verbatim (lines 140-146).

    Both frozen helpers are copied into ``$APPROOT`` and made mode 755:
    the welle.io backend installer (kept on disk instead of running an
    untrusted internet pipe) and the read-only diagnostics script.
    """
    approot = "%s/.local/share/%s" % (home, APPROOT_DIR_NAME)
    return {
        "welle_installer": {"path": "%s/%s" % (approot,
                                               HELPER_WELLE_INSTALLER),
                            "mode": HELPER_INSTALL_MODE},
        "dvb_diagnostics": {"path": "%s/%s" % (approot,
                                              HELPER_DIAGNOSTICS_SCRIPT),
                           "mode": HELPER_INSTALL_MODE},
    }


def launcher_install_plan(home):
    """The frozen launcher install decision, verbatim (lines 203, 243-244).

    The launcher file is written with mode 755 and a convenience symlink
    ``tihulu-media-center`` points at it, in the frozen order.
    """
    local_bin = "%s/%s" % (home, LOCAL_BIN_DIR_NAME)
    return {
        "launcher": {"path": "%s/%s" % (local_bin, LAUNCHER_FILE_NAME),
                     "mode": LAUNCHER_INSTALL_MODE},
        "symlink": {"path": "%s/%s" % (local_bin, STANDALONE_LINK_NAME),
                    "target": LAUNCHER_FILE_NAME},
    }


def launcher_executable_decision(executable_present):
    """The frozen executable check, verbatim (line 164).

    ``test -x "$PREFIX/bin/kaffeine"`` runs under ``set -e``, so the frozen
    decision is: no executable means no install. The IO half stays in the
    frozen installer; only the boolean is ported.
    """
    if not executable_present:
        return _refusal(EXIT_REFUSED, None)
    return _proceed()


# ---------------------------------------------------------------------------
# Frozen coexistence decisions (system Kaffeine presence and protection)
# ---------------------------------------------------------------------------

# The frozen migration name patterns (lines 59-60): the copy is limited to
# settings/channel definitions, never recordings or unknown links, and the
# frozen copy is ``cp -n`` — never overwriting an existing TIHULU file.
MIGRATION_NAME_PATTERNS = ("config.dvb", "*.db", "*.sqlite")
MIGRATION_COPY_NO_CLOBBER = True


def legacy_migration_decision(legacy_dir_present, tihulu_data_present,
                              legacy_is_symlink):
    """The frozen legacy migration guard, verbatim (lines 56-63).

    The frozen ``[[ -d "$LEGACY_DATA" && ! -e "$TIHULU_DATA" && ! -L
    "$LEGACY_DATA" ]]`` migrates only when the legacy directory exists,
    the TIHULU directory does not yet exist and the legacy entry is not a
    symlink — so an unknown link is never followed and an existing TIHULU
    tree is never touched. ONCE, as the frozen comment says.
    """
    if legacy_dir_present and not tihulu_data_present and not legacy_is_symlink:
        return {"proceed": True, "exit": EXIT_PROCEED,
                "sentence": MIGRATION_SENTENCE,
                "patterns": list(MIGRATION_NAME_PATTERNS),
                "no_clobber": MIGRATION_COPY_NO_CLOBBER}
    return {"proceed": False, "exit": EXIT_PROCEED, "sentence": None}


def config_copy_decision(kaffeinerc_is_file, tihulu_rc_exists):
    """The frozen kaffeinerc copy guard, verbatim (lines 65-68).

    The frozen copy happens only when the user's Kaffeine config file
    exists and the TIHULU config does NOT exist yet — ``cp -n`` again, so a
    previous TIHULU configuration is never overwritten.
    """
    if kaffeinerc_is_file and not tihulu_rc_exists:
        return {"proceed": True, "exit": EXIT_PROCEED, "sentence": None,
                "no_clobber": MIGRATION_COPY_NO_CLOBBER}
    return {"proceed": False, "exit": EXIT_PROCEED, "sentence": None}


# ---------------------------------------------------------------------------
# Frozen build-environment decision (Conda/Qt path detection)
# ---------------------------------------------------------------------------

# The frozen clean environment (lines 74-75): ``env -i`` with only HOME,
# USER, the system PATH and ``LANG=C.UTF-8``.
SYSTEM_BUILD_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
SYSTEM_BUILD_LANG = "C.UTF-8"

# The frozen detection markers (lines 76-77), in the frozen order.
CONDA_ENV_MARKERS = ("CONDA_PREFIX", "LD_LIBRARY_PATH", "CMAKE_PREFIX_PATH",
                     "QT_PLUGIN_PATH")


def system_build_env(home, user):
    """The frozen clean build environment, verbatim (lines 74-75)."""
    return {"HOME": home, "USER": user, "PATH": SYSTEM_BUILD_PATH,
            "LANG": SYSTEM_BUILD_LANG}


def conda_environment_decision(environment):
    """The frozen Conda/custom-Qt detection, verbatim (lines 76-79).

    Any non-empty marker in the environment produces the frozen sentence;
    the decision changes nothing but the announcement — the build always
    uses the frozen clean environment.
    """
    for marker in CONDA_ENV_MARKERS:
        if environment.get(marker):
            return {"proceed": True, "exit": EXIT_PROCEED,
                    "sentence": CONDA_SENTENCE}
    return {"proceed": False, "exit": EXIT_PROCEED, "sentence": None}


# ---------------------------------------------------------------------------
# Frozen version, tag and pin gates (the rollback surfaces of this file)
# ---------------------------------------------------------------------------

# The frozen Kaffeine version marker (lines 29, 47, 112).
KAFFEINE_VERSION = "v2.0.19"

# The frozen source-branch pin and its override name (lines 106-108): the
# matching feature branch by default, overridable only when installing a
# release from another compatible branch.
TIHULU_SOURCE_BRANCH_ENV = "TIHULU_SOURCE_BRANCH"
TIHULU_SOURCE_BRANCH = "fix/tihulu-media-radio-dvb-2026-11-08"

# The frozen upstream Kaffeine SHA pin (line 115).
UPSTREAM_SHA = "e7ea15b86dafed3b20b151cbcb080578ab8e2d5c"

# The frozen SQL iterator-fix markers (lines 133-134): the past-end form
# must be ABSENT and the fixed form must be PRESENT.
SQL_FIX_PENDING_MARKER = "std::prev(container.constEnd(), -1)"
SQL_FIX_FIXED_MARKER = "std::prev(container.constEnd())"

# The frozen sidecar pin (lines 198-201): the pinned preview version is
# always force-reinstalled so the previously visible legacy player is
# hidden.
SIDECAR_DEB_NAME = "tihulu-tv-center_0.1.0~dev1_all.deb"
SIDECAR_VERSION = "0.1.0~dev1"
SIDECAR_REINSTALL_FLAGS = ("-y", "--reinstall")

# The frozen worktree-cleanup guard (lines 98-101).
WORKTREE_REMOVE_FORCE = True


def source_branch_decision(environment):
    """The frozen branch-tag decision, verbatim (lines 106-108).

    ``TIHULU_SOURCE_BRANCH="${TIHULU_SOURCE_BRANCH:-fix/tihulu-media-radio-
    dvb-2026-11-08}"`` — the pinned feature branch by default, the
    environment override only when the caller (a release install from
    another compatible branch) sets it. The port reads a plain mapping and
    never expands a real environment.
    """
    return environment.get(TIHULU_SOURCE_BRANCH_ENV) or TIHULU_SOURCE_BRANCH


def source_repo_decision(source_git_present):
    """The frozen upstream clone decision, verbatim (lines 111-114).

    The KDE Kaffeine clone at the pinned version happens only when
    ``$SOURCE/.git`` does not already exist.
    """
    return not source_git_present


def upstream_revision_decision(current_sha, expected_sha=UPSTREAM_SHA):
    """The frozen upstream revision gate, verbatim (lines 115-120).

    Any revision other than the pin is refused with the frozen sentence
    and exit 1; the SHA is compared as a plain string.
    """
    if current_sha != expected_sha:
        return _refusal(EXIT_REFUSED,
                        UPSTREAM_REVISION_REFUSAL % (current_sha,
                                                     expected_sha))
    return _proceed()


def sql_iterator_fix_decision(sql_header_text):
    """The frozen SQL iterator-fix gate, verbatim (lines 129-137).

    The frozen ``grep -Fq`` pair is ported as a fixed-string search over
    caller-supplied text: the past-end form must be absent AND the fixed
    form must be present, else the frozen FATAL sentence with exit 1. The
    verification sentence is what the installer prints on success.
    """
    if (SQL_FIX_PENDING_MARKER in sql_header_text
            or SQL_FIX_FIXED_MARKER not in sql_header_text):
        return _refusal(EXIT_REFUSED, SQL_FIX_REFUSAL)
    return {"proceed": True, "exit": EXIT_PROCEED,
            "sentence": SQL_FIX_VERIFIED_SENTENCE}


def sidecar_reinstall_decision():
    """The frozen sidecar reinstall decision, verbatim (lines 198-201).

    The AI sidecar is ALWAYS force-reinstalled at the pinned preview
    version — never a conditional upgrade — so the previously visible
    legacy player is hidden. The plan is the frozen package name and the
    frozen flags.
    """
    return {"proceed": True, "exit": EXIT_PROCEED, "sentence": None,
            "package": SIDECAR_DEB_NAME, "version": SIDECAR_VERSION,
            "flags": list(SIDECAR_REINSTALL_FLAGS)}


def worktree_cleanup_decision(buildsrc, buildsrc_git_present,
                              source_git_present):
    """The frozen worktree-cleanup decision, verbatim (lines 98-101).

    The temporary detached worktree is removed only when it was created
    (non-empty ``$BUILDSRC``), its own ``.git`` exists and ``$SOURCE/.git``
    is still a directory — the rollback-adjacent cleanup of this file.
    """
    if buildsrc and buildsrc_git_present and source_git_present:
        return {"proceed": True, "exit": EXIT_PROCEED, "sentence": None,
                "force": WORKTREE_REMOVE_FORCE}
    return {"proceed": False, "exit": EXIT_PROCEED, "sentence": None}


# ---------------------------------------------------------------------------
# Frozen build failure decisions (CMake gates, launcher withheld)
# ---------------------------------------------------------------------------

CONFIGURE_LOG_NAME = "configure.log"
BUILD_LOG_NAME = "build.log"


def configure_failure_decision(logdir):
    """The frozen configure gate, verbatim (lines 149-155).

    The frozen ``if ! ... cmake --fresh ...`` runs the read-only Qt link
    diagnostics and refuses with the frozen sentence naming the frozen log
    file; exit 1.
    """
    log_path = "%s/%s" % (logdir, CONFIGURE_LOG_NAME)
    return _refusal(EXIT_REFUSED, CONFIGURE_FAILURE_REFUSAL % (log_path,))


def build_failure_decision(logdir):
    """The frozen build gate, verbatim (lines 156-162).

    The frozen two-sentence refusal names the frozen build log and states
    that the launcher is deliberately not installed; exit 1.
    """
    log_path = "%s/%s" % (logdir, BUILD_LOG_NAME)
    return {"proceed": False, "exit": EXIT_REFUSED,
            "sentence": BUILD_FAILURE_REFUSAL % (log_path,),
            "companion": LAUNCHER_WITHHELD_SENTENCE}


# ---------------------------------------------------------------------------
# Frozen custom-logo and icon decisions
# ---------------------------------------------------------------------------

# The frozen logo environment names (lines 173-176, 195).
TIHULU_CUSTOM_LOGO_ENV = "TIHULU_CUSTOM_LOGO"
TIHULU_USE_LEGACY_LOGO_ENV = "TIHULU_USE_LEGACY_LOGO"
TIHULU_USE_LEGACY_LOGO_ON = "1"

# The frozen PNG safety gate (line 184): the 8-byte signature and the
# 4 MiB bound, quoted from the frozen ``python3 -c`` probe.
PNG_SIGNATURE = bytes((137, 80, 78, 71, 13, 10, 26, 10))
MAX_LOGO_BYTES = 4194304


def logo_regular_file_decision(is_file, is_symlink):
    """The frozen custom-logo file guard, verbatim (lines 180-183).

    An explicitly provided ``TIHULU_CUSTOM_LOGO`` must be a readable
    regular file and must NOT be a symlink; otherwise the frozen refusal
    with exit 1.
    """
    if not is_file or is_symlink:
        return _refusal(EXIT_REFUSED, LOGO_REGULAR_REFUSAL)
    return _proceed()


def logo_png_decision(byte_length, prefix_bytes):
    """The frozen PNG gate, verbatim (line 184).

    The frozen probe exits 0 only when ``len(b) < 4194304`` AND the content
    starts with the frozen signature; the port takes the length and the
    leading bytes as plain synthetic input and never reads the file.
    """
    if byte_length < MAX_LOGO_BYTES and prefix_bytes[:len(PNG_SIGNATURE)] \
            == PNG_SIGNATURE:
        return _proceed()
    return _refusal(EXIT_REFUSED, LOGO_PNG_REFUSAL)


def legacy_icon_decision(legacy_png_present, custom_logo):
    """The frozen kept-portrait notice decision, verbatim (lines 192-196).

    The user's earlier portrait PNG is kept unchanged (never reused
    implicitly) whenever it exists and no explicit custom logo was given;
    the frozen two sentences announce that the SVG is now the default and
    how to restore the portrait.
    """
    if legacy_png_present and not custom_logo:
        return {"proceed": True, "exit": EXIT_PROCEED,
                "sentence": LEGACY_ICON_KEPT_SENTENCE,
                "hint": LEGACY_ICON_HINT}
    return {"proceed": False, "exit": EXIT_PROCEED, "sentence": None}


def icon_target_decision(home, custom_logo):
    """The frozen icon target decision, verbatim (lines 178, 188-190).

    The player SVG is the default desktop icon; an accepted custom logo
    replaces it with the 64x64 PNG. The paths are plain compositions; no
    file is copied.
    """
    icons = "%s/%s" % (home, ICONS_DIR_NAME)
    default_icon = "%s/%s" % (icons, SVG_ICON_NAME)
    if not custom_logo:
        return {"proceed": True, "exit": EXIT_PROCEED, "sentence": None,
                "desktop_icon": default_icon}
    return {"proceed": True, "exit": EXIT_PROCEED, "sentence": None,
            "desktop_icon": "%s/%s" % ("%s/%s" % (home,
                                                 PNG_ICONS_DIR_NAME),
                                       PNG_ICON_NAME)}


# ---------------------------------------------------------------------------
# Frozen launcher decisions (the heredoc's pure decision halves)
# ---------------------------------------------------------------------------

# The frozen launcher decision names (lines 204-241).
WAYLAND_DISPLAY_ENV = "WAYLAND_DISPLAY"
QT_QPA_PLATFORM_ENV = "QT_QPA_PLATFORM"
XCB_PLATFORM = "xcb"
TIHULU_VLC_PROFILE_ENV = "TIHULU_VLC_PROFILE"
VLC_PROFILE_SOFTWARE = "software"
VLC_PROFILE_AUTO = "auto"
VLC_PROFILE_SOFTWARE_NO_AUDIO = "software-no-audio"
NVIDIA_VERSION_PATH = "/proc/driver/nvidia/version"
LAUNCHER_ARGUMENT_CASES = ("--diagnose-tuner", "--software-video",
                          "--auto-video", "--diagnose-no-audio")
TIHULU_AUTOPLAY_ENV = "TIHULU_AUTOPLAY_LAST_CHANNEL"
AUTOPLAY_ON = "1"
AUTOPLAY_ARGUMENT = "--lastchannel"
LAUNCHER_CLEANED_VARS = ("LD_LIBRARY_PATH", "LD_PRELOAD", "QT_PLUGIN_PATH",
                         "QT_QPA_PLATFORM_PLUGIN_PATH", "QML2_IMPORT_PATH",
                         "QML_IMPORT_PATH")
LAUNCHER_EXECUTABLE = "$HOME/.local/opt/tihulu-kaffeine/bin/" \
                      "tihulu-media-center"


def launcher_platform_decision(wayland_display):
    """The frozen XWayland decision, verbatim (lines 205-206).

    ``if [ -n "${WAYLAND_DISPLAY:-}" ]; then export QT_QPA_PLATFORM=xcb;
    fi`` — the xcb platform is exported only under Wayland, to avoid the
    frozen embedded-surface path.
    """
    if wayland_display:
        return {"proceed": True, "exit": EXIT_PROCEED,
                "platform": XCB_PLATFORM}
    return {"proceed": False, "exit": EXIT_PROCEED, "platform": None}


def vlc_profile_decision(explicit_profile, wayland_display,
                         nvidia_version_readable):
    """The frozen VLC profile decision, verbatim (lines 210-216).

    An explicitly set profile is never overridden; otherwise the known
    NVIDIA + Wayland combination gets ``software`` and every other system
    gets ``auto`` — never forcing the CPU-intensive profile on Pi 5 or on
    systems without NVIDIA, exactly as the frozen comment demands.
    """
    if explicit_profile:
        return {"proceed": True, "exit": EXIT_PROCEED,
                "profile": explicit_profile}
    if wayland_display and nvidia_version_readable:
        return {"proceed": True, "exit": EXIT_PROCEED,
                "profile": VLC_PROFILE_SOFTWARE}
    return {"proceed": True, "exit": EXIT_PROCEED,
            "profile": VLC_PROFILE_AUTO}


def launcher_argument_decisions(argv):
    """The frozen per-session override case, verbatim (lines 218-223).

    The frozen ``case`` matches ``"${1:-}"`` ONLY — the first argument —
    so a frozen case flag in any later position falls through unchanged
    (there is no ``*)`` branch). The matching case consumes its argument
    (the frozen ``shift``): ``--diagnose-tuner`` hands the remaining
    arguments to the read-only diagnostics script, ``--software-video``
    forces the software profile, ``--auto-video`` forces auto and
    ``--diagnose-no-audio`` selects the no-audio isolation profile.
    """
    first = argv[0] if argv else None
    if first == "--diagnose-tuner":
        return {"proceed": True, "exit": EXIT_PROCEED,
                "diagnose_tuner": True, "sentence": None,
                "profile": None,
                "arguments": list(argv[1:])}
    if first == "--software-video":
        return {"proceed": True, "exit": EXIT_PROCEED,
                "diagnose_tuner": False, "sentence": None,
                "profile": VLC_PROFILE_SOFTWARE,
                "arguments": list(argv[1:])}
    if first == "--auto-video":
        return {"proceed": True, "exit": EXIT_PROCEED,
                "diagnose_tuner": False, "sentence": None,
                "profile": VLC_PROFILE_AUTO,
                "arguments": list(argv[1:])}
    if first == "--diagnose-no-audio":
        return {"proceed": True, "exit": EXIT_PROCEED,
                "diagnose_tuner": False, "sentence": None,
                "profile": VLC_PROFILE_SOFTWARE_NO_AUDIO,
                "arguments": list(argv[1:])}
    return {"proceed": False, "exit": EXIT_PROCEED, "sentence": None,
            "diagnose_tuner": False, "profile": None,
            "arguments": list(argv)}


def autoplay_decision(argument_count, autoplay_env_value):
    """The frozen autoplay opt-in, verbatim (lines 228-230).

    ``if [ "$#" -eq 0 ] && [ "${TIHULU_AUTOPLAY_LAST_CHANNEL:-0}" = 1 ]``
    appends the frozen ``--lastchannel`` argument — the explicit opt-in
    that restores the former behaviour; the default stays the fast,
    on-demand first paint.
    """
    if argument_count == 0 and autoplay_env_value == AUTOPLAY_ON:
        return {"proceed": True, "exit": EXIT_PROCEED, "sentence": None,
                "arguments": [AUTOPLAY_ARGUMENT]}
    return {"proceed": False, "exit": EXIT_PROCEED, "sentence": None,
            "arguments": []}


# ---------------------------------------------------------------------------
# Frozen desktop entry (the unquoted heredoc, dollar holes preserved)
# ---------------------------------------------------------------------------

# The frozen desktop entry body (lines 246-256). The frozen heredoc is
# UNQUOTED, so ``$HOME`` and ``$DESKTOP_ICON`` expand when the entry is
# written; the port keeps the frozen holes as text.
DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=TIHULU Media Center
GenericName=TV · DAB+ Radio · Local Video/Audio · AI Subtitles
Comment=Standalone native TV and radio player with offline AI, based on KDE Kaffeine
Exec=$HOME/.local/bin/tihulu-media-center
TryExec=$HOME/.local/bin/tihulu-media-center
Icon=$DESKTOP_ICON
StartupWMClass=tihulu-media-center
Terminal=false
Categories=AudioVideo;Video;TV;Audio;Player;"""

# The frozen launcher body (lines 204-241), the QUOTED heredoc: no hole is
# ever expanded by the installer itself.
LAUNCHER_SCRIPT = """#!/bin/sh
# XWayland avoids the broken NVIDIA / COSMIC embedded surface path.
if [ -n "${WAYLAND_DISPLAY:-}" ]; then export QT_QPA_PLATFORM=xcb; fi
# Native DVB playback uses Kaffeine/libVLC. On the known NVIDIA + Wayland
# combination, safely use software HEVC decoding first; never force this
# CPU-intensive profile on Pi 5 or systems without NVIDIA.
if [ -z "${TIHULU_VLC_PROFILE:-}" ]; then
  if [ -n "${WAYLAND_DISPLAY:-}" ] && [ -r /proc/driver/nvidia/version ]; then
    TIHULU_VLC_PROFILE=software
  else
    TIHULU_VLC_PROFILE=auto
  fi
fi
# Explicit per-session overrides for isolating decoder vs AAC audio faults.
case "${1:-}" in
  --diagnose-tuner) shift; exec /bin/bash "$HOME/.local/share/tihulu-kaffeine/dvb_diagnostics.sh" "$@" ;;
  --software-video) TIHULU_VLC_PROFILE=software; shift ;;
  --auto-video) TIHULU_VLC_PROFILE=auto; shift ;;
  --diagnose-no-audio) TIHULU_VLC_PROFILE=software-no-audio; shift ;;
esac
export TIHULU_VLC_PROFILE
# Fast, on-demand first paint: don't open or tune DVB automatically just
# because the user opened Media Center. Explicitly set the opt-in below
# to restore the former --lastchannel autoplay behavior.
if [ "$#" -eq 0 ] && [ "${TIHULU_AUTOPLAY_LAST_CHANNEL:-0}" = 1 ]; then
  set -- --lastchannel
fi
# KDE Kaffeine already uses KDBusService::Unique and activates the
# existing window on a second launch. Do NOT add an inherited shell flock:
# helper processes may keep its FD alive after the player exits, causing a
# false "already running" error and preventing KDBusService from focusing
# the actual window. Device ownership is handled separately by the receiver.
# Never probe, claim, or require DVB/RTL-SDR hardware at application launch.
# Offline media, web TV, settings and diagnostics must open without antennas.
# Avoid mixing native system libVLC/Qt5 with the user's Conda installation.
exec env -u LD_LIBRARY_PATH -u LD_PRELOAD -u QT_PLUGIN_PATH \\
  -u QT_QPA_PLATFORM_PLUGIN_PATH -u QML2_IMPORT_PATH -u QML_IMPORT_PATH \\
  "$HOME/.local/opt/tihulu-kaffeine/bin/tihulu-media-center" "$@"
"""

# ---------------------------------------------------------------------------
# Frozen AI baseline and DAB decisions
# ---------------------------------------------------------------------------

# The frozen AI baseline banner (lines 260-263), quoted verbatim.
AI_BANNER_LINES = (
    "Installing baseline offline models for the device: Whisper Tiny,",
    "Argos DE/EN/TR/FR and, where hardware permits, starter sound labels,",
    "speaker embeddings and Qwen 0.6B lyrics alignment weights.",
    "Heavy upgrades stay in AI Market; no AI service starts in background.",
)


def ai_baseline_decision(mode):
    """The frozen AI baseline decision, verbatim (lines 259-270).

    The baseline models are installed only when the mode is NOT
    ``--no-ai`` — the explicit opt out for users who only want Kaffeine's
    DVB reception. A failed baseline preserves the TV and the existing
    models, with the frozen two-line notice.
    """
    if mode != MODE_NO_AI:
        return {"proceed": True, "exit": EXIT_PROCEED,
                "banner": list(AI_BANNER_LINES)}
    return {"proceed": False, "exit": EXIT_PROCEED, "banner": None}


def dab_decision(with_dab):
    """The frozen DAB opt-in decision, verbatim (lines 280-282).

    The welle.io backend installer runs only when the user explicitly
    selected ``--with-dab``; the sentence is frozen. The installer itself
    belongs to the radio/welle row and is invoked, never ported, here.
    """
    if with_dab == WITH_DAB_ON:
        return {"proceed": True, "exit": EXIT_PROCEED,
                "sentence": DAB_SENTENCE,
                "script": HELPER_WELLE_INSTALLER}
    return {"proceed": False, "exit": EXIT_PROCEED, "sentence": None}


# ---------------------------------------------------------------------------
# Frozen closing decisions
# ---------------------------------------------------------------------------

def final_message_lines(home, approot):
    """The frozen closing sentences, verbatim (lines 271-279).

    The frozen echoes expand ``$HOME`` and ``$APPROOT``; this port
    performs the same two substitutions on the frozen literals with the
    caller-supplied values and never reads HOME.
    """
    substitutions = {"$HOME": home, "$APPROOT": approot}
    frozen = (FINAL_MESSAGE_OPEN, FINAL_MESSAGE_LAUNCHER,
              FINAL_MESSAGE_AI, FINAL_MESSAGE_FRONTEND,
              FINAL_MESSAGE_DIAGNOSE, FINAL_MESSAGE_SOURCE,
              FINAL_MESSAGE_SDR, FINAL_MESSAGE_DAB, FINAL_MESSAGE_WELLE)
    lines = []
    for line in frozen:
        for hole, value in substitutions.items():
            if hole in line:
                line = line.replace(hole, value)
        lines.append(line)
    return lines