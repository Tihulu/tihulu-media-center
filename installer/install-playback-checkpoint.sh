#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Explicit, isolated installation of the preserved Playback checkpoint.
# Does not replace an installation, change current symlinks, or start the app.
set -euo pipefail
umask 077

VERSION=v0.2.4-playback-20261128
SHA256=91f2314f610689918ee14af8a938ed5f564db57bd5043bf229f1d2034cc11591
URL="https://github.com/Tihulu/tihulu-media-center/releases/download/$VERSION/current.AppDir.tar"
destination="${HOME:?HOME is required}/.local/share/tihulu-media-center/versions/$VERSION"

case "${1:-}" in
  --help|-h)
    printf 'Usage: %s [--destination NEW_DIRECTORY]\n' "$0"
    printf 'Verifies the pinned archive and installs only into a new directory.\n'
    exit 0 ;;
  --destination)
    [[ $# == 2 && -n "$2" ]] || { echo "A new destination directory is required." >&2; exit 2; }
    destination="$2" ;;
  "")
    [[ $# == 0 ]] || exit 2 ;;
  *)
    echo "Unknown argument. Use --help." >&2
    exit 2 ;;
esac

for tool in curl python3 sha256sum mktemp mv; do
  command -v "$tool" >/dev/null || { echo "Missing required tool: $tool" >&2; exit 1; }
done

validate_destination() {
  python3 - "$destination" <<'PY'
import os, sys
from pathlib import Path
path = Path(os.path.abspath(os.path.expanduser(sys.argv[1])))
for component in (path, *path.parents):
    if component.is_symlink():
        raise SystemExit("Refusing a symlink in the destination path.")
if path.exists():
    raise SystemExit("Destination already exists; nothing will be overwritten.")
print(path)
PY
}
destination="$(validate_destination)"
parent="$(dirname -- "$destination")"
mkdir -p -- "$parent"
validate_destination >/dev/null
stage="$(mktemp -d "$parent/.playback-staging.XXXXXXXX")"
cleanup() {
  # Only remove this invocation's private staging directory, never destination.
  python3 - "$stage" <<'PY'
import shutil, sys
shutil.rmtree(sys.argv[1], ignore_errors=True)
PY
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

curl --fail --show-error --location --proto '=https' --tlsv1.2 \
  --connect-timeout 10 --max-time 120 --retry 2 --retry-max-time 180 \
  "$URL" --output "$stage/package.tar"
printf '%s  %s\n' "$SHA256" "$stage/package.tar" | sha256sum --check --status

python3 - "$stage" <<'PY'
import os, sys, tarfile
from pathlib import Path, PurePosixPath
stage = Path(sys.argv[1])
with tarfile.open(stage / "package.tar", "r:*") as archive:
    members = archive.getmembers()
    if len(members) > 10000 or sum(m.size for m in members) > 512*1024*1024:
        raise SystemExit("Archive exceeds extraction limits.")
    seen = set()
    for member in members:
        path = PurePosixPath(member.name)
        if (path.is_absolute() or ".." in path.parts or
                not path.parts or path.parts[0] != "AppDir" or
                not (member.isfile() or member.isdir()) or path in seen):
            raise SystemExit("Unsafe archive member; installation cancelled.")
        seen.add(path)
    # All paths/types were validated before any extraction. No links/devices.
    archive.extractall(stage)
app = stage / "AppDir"
if not (app / "AppRun").is_file() or not os.access(app / "AppRun", os.X_OK):
    raise SystemExit("Archive is missing an executable AppRun.")
PY

# GNU mv -T treats destination as an exact path, not a containing directory.
# -n refuses replacement, including a destination created after preflight.
mv -T -n -- "$stage/AppDir" "$destination"
[[ ! -e "$stage/AppDir" ]] || { echo "Destination appeared; existing files preserved." >&2; exit 1; }
printf 'Preserved checkpoint installed into: %s\n' "$destination"
printf 'Not started. Launch explicitly with: "%s/AppRun"\n' "$destination"
