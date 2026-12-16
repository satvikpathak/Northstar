#!/usr/bin/env bash
# Copy the Next.js build's static files into edge/dist-assets for Workers Static Assets.
# Usage: scripts/collect-assets.sh <frontend dir that contains .next/ after `npm run build`>
#
# Version skew: after a deploy, a browser holding an old page may ask for a chunk the new build no longer has. That
# file is not in dist-assets, so the request falls through to the Worker, which forwards it to the web service; the
# old page then reloads on its next navigation. Deploy the Worker (new assets) and the web service from the same commit.
set -euo pipefail
src="${1:?usage: collect-assets.sh <frontend-dir>}"
here="$(cd "$(dirname "$0")/.." && pwd)"
out="$here/dist-assets"
[ -d "$src/.next/static" ] || { echo "no $src/.next/static: run npm run build in the frontend first" >&2; exit 1; }
rm -rf "$out"
mkdir -p "$out/_next"
cp -R "$src/.next/static" "$out/_next/static"
if [ -d "$src/public" ]; then cp -R "$src/public/." "$out/"; fi
cp "$here/static/_headers" "$out/_headers"
echo "collected $(find "$out" -type f | wc -l) files into $out"
