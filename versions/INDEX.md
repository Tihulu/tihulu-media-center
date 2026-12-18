# TIHULU Media Center — published versions

Every version below is installable with its own one-line installer. The latest
version is also shown in the repository README. Older versions remain available
for rollback.

| Version | Tag | Status | One-line install |
|---|---|---|---|
| v0.3.0-portable-next-20261210 | — (not tagged) | Portable-next Rust pilot checkpoints (byte-identical ports; **not installable, release HOLD**) | — |
| v1.1-round3 | `v1.1-round3` | Latest installable | `curl -fsSL https://raw.githubusercontent.com/Tihulu/tihulu-media-center/v1.1-round3/versions/v1.1-round3/install.sh \| bash` |
| v0.2.4-playback-20261128 | `v0.2.4-playback-20261128` | Playback seek + buffer checkpoint (prerelease) | `curl -fsSL https://raw.githubusercontent.com/Tihulu/tihulu-media-center/v0.2.4-playback-20261128/versions/v0.2.4-playback-20261128/install.sh \| bash` |
| v1.0-stable-baseline | `v1.0-stable-baseline` | Rollback reference (owner-quoted) | `curl -fsSL https://raw.githubusercontent.com/Tihulu/tihulu-media-center/v1.0-stable-baseline/versions/v1.0-stable-baseline/install.sh \| bash` |

## Notes

- `v0.3.0-portable-next-20261210` is a verified-work checkpoint line, not an
  installable release: it holds the portable-next Rust pilots (byte-identical
  ports of the frozen decision halves) and their gate evidence, and it is
  deliberately untagged with no installer because releases stay HOLD.
- No version downloads AI models; AI stays optional via the in-app market and
  reuses models already installed on the machine.
- Each version pins its own tag, so installing an older version does not change
  what a newer version installs.
- Kaffeine remains KDE Kaffeine (GPL-2.0-or-later); attribution is kept in the
  repository NOTICE/LICENSES files.
