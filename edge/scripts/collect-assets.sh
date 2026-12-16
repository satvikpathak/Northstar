#!/usr/bin/env bash
# Copy the web app's static files (the OpenNext build's .open-next/assets: /_next/static/* and public/) into
# edge/dist-assets, so northstar-edge serves them from Workers Static Assets without running any Worker code.
# Usage: scripts/collect-assets.sh <frontend dir, after `npm run cf:build` there>
#
# Version skew: after a deploy, a browser holding an old page may ask for a chunk the new build no longer has. That
# file is not in dist-assets, so the request falls through to the Worker and on to northstar-web. Deploy both Workers
# from the same commit (CI does).
set -euo pipefail
src="${1:?usage: collect-assets.sh <frontend-dir>}"
here="$(cd "$(dirname "$0")/.." && pwd)"
out="$here/dist-assets"
[ -d "$src/.open-next/assets/_next/static" ] || { echo "no $src/.open-next/assets: run npm run cf:build in the frontend first" >&2; exit 1; }
rm -rf "$out"
mkdir -p "$out"
cp -R "$src/.open-next/assets/." "$out/"
cp "$here/static/_headers" "$out/_headers"
echo "collected $(find "$out" -type f | wc -l) files into $out"
