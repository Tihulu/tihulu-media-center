# Isolated Playback checkpoint installer (proposed in PR #28)

`install-playback-checkpoint.sh` is an opt-in alternative to the historical
`install.sh` in release `v0.2.4-playback-20261128`. The published tag, binary,
release assets and historical installer are not changed by this proposal.

The alternative pins both the release URL and accepted archive SHA-256, requires
HTTPS, bounds network waits, validates archive members before extraction, and
uses a private staging directory. It refuses an existing destination, symlinked
destination components, archive links/devices and traversal paths. Failed work
is cleaned only from the staging directory created by that invocation.

It does **not** start the application, download models, access tuners, install
system dependencies, change desktop entries/current symlinks, or replace a
working version. Host Qt5/KF5/VLC/Python/FFmpeg dependencies are still required.

## Explicit usage

Review the script first. `--help` is read-only. Running without `--help` installs
files and therefore requires the owner's separate installation approval:

```sh
bash installer/install-playback-checkpoint.sh --help
bash installer/install-playback-checkpoint.sh --destination "/a/new/version/directory"
```

Without `--destination`, the script chooses a new, full-version directory:
`$HOME/.local/share/tihulu-media-center/versions/v0.2.4-playback-20261128`.
An existing directory is always an error, including an empty one. Launching is
a separate explicit action using the installed `AppRun`.

## Regression scope

`tests/test_playback_checkpoint_installer.py` uses a temporary HOME, stubbed
networking and disposable directories. Success uses the already published,
hash-pinned archive but never runs its program. Tests cover repeat installation,
bad checksums, network failure, existing/symlinked destinations, hostile archive
paths/links/duplicates and a destination created after preflight.

No real installation or model/hardware acceptance is implied by these tests.
