#!/usr/bin/env bash
# Download the University of Rochester (URMC) Bush-Francis Catatonia Rating Scale
# videos listed in urls.txt, with their English subtitles.
# urls.txt was built by scraping the YouTube embeds of:
#   https://www.urmc.rochester.edu/psychiatry/divisions/collaborative-care-and-wellness/bush-francis-catatonia-rating-scale
#   .../bush-francis-catatonia-rating-scale/bfcrs
#   .../bush-francis-catatonia-rating-scale/educational-modules
# None of the videos have manual subtitles, so the YouTube automatic English
# captions are used ("en-orig" is the raw ASR track, "en" the fallback).
set -euo pipefail
cd "$(dirname "$0")"

YTDLP="${YTDLP:-yt-dlp}"
# Downloads go to a subfolder whose name contains "ignore_backups" so that
# restic and syncthing skip them (~500 MB). Keep in sync with VIDEOS_DIR in
# scripts/build_site.py.
OUT_DIR="videos_ignore_backups"
mkdir -p "$OUT_DIR"

$YTDLP --no-update \
    --batch-file urls.txt \
    --download-archive "$OUT_DIR/archive.txt" \
    --paths "$OUT_DIR" --output "%(title)s [%(id)s].%(ext)s" \
    --format "bv*+ba/b" --merge-output-format mp4 \
    --write-subs --write-auto-subs --sub-langs "en,en-orig,en-US" --convert-subs srt \
    --write-info-json \
    --sleep-requests 1 \
    --ignore-errors
