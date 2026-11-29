#!/usr/bin/env bash
# TIHULU Media Center v0.2.4-playback-20261128 — one-line installer
set -eu
URL="https://raw.githubusercontent.com/Tihulu/tihulu-media-center/v0.2.4-playback-20261128/versions/v0.2.4-playback-20261128/current.AppDir.tar"
DIR="$HOME/.local/share/tihulu-media-center/v0.2.4"
mkdir -p "$DIR"
curl -fsSL "$URL" -o "$DIR/current.AppDir.tar"
cd "$DIR" && tar xf current.AppDir.tar
echo "TIHULU Media Center v0.2.4-playback-20261128 installed to $DIR"
echo "Run: $DIR/AppDir/AppRun"
