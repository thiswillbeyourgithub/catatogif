#!/bin/sh
# Derive the PNG icons from site/icons/icon.svg (needs rsvg-convert, from librsvg).
# Run it after editing icon.svg and commit the PNGs: the build does not touch them.
# The maskable and apple-touch versions get a square background (rx 0), since
# Android and iOS cut their own shape out of it; the drawing already sits in the
# central 80% safe zone.
set -eu
cd "$(dirname "$0")/../site/icons"
square=$(mktemp --suffix=.svg)
trap 'rm -f "$square"' EXIT
sed 's/rx="112"/rx="0"/' icon.svg > "$square"
rsvg-convert -w 192 -h 192 icon.svg -o icon-192.png
rsvg-convert -w 512 -h 512 icon.svg -o icon-512.png
rsvg-convert -w 192 -h 192 "$square" -o maskable-192.png
rsvg-convert -w 512 -h 512 "$square" -o maskable-512.png
rsvg-convert -w 180 -h 180 "$square" -o apple-touch-icon.png
echo "icons written in site/icons/"
