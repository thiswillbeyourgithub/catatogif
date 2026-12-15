# Architecture

How CatatoGIF is built, served and checked. The README says what the site is; this file says how its parts fit together. Written with Claude Code.

## Overview

A static site with no JavaScript build step and no package manager. One Python script generates the two HTML pages and the GIFs; the stylesheet and the scripts in `site/` are hand-written and served as is.

```
data/videos_ignore_backups/  (data/download.sh, gitignored)
ref/*.pdf                    (scale PDF, gitignored)
segments.json                (hand-curated clips, captions, subtitles)
site/bfcrs_items*.json       (scale items, EN verbatim from the PDF, FR translated)
VERSION + docs/changelog/    (release notes)
        |
        v
scripts/build_site.py ──> site/index.html, site/about.html, site/gifs/*.gif, site/app-version.js
        |
        v
deploy.sh (gitignored) ──> rsync site/ + app-config.js to the VPS, served by the shared caddy
```

## Build

`uv run scripts/build_site.py`:

1. Reads `VERSION` and the release notes (`scripts/changelog.py`), and stops when the newest release is not `VERSION`: a version bump without notes fails before minutes of GIF cutting.
2. For each item of `site/bfcrs_items.json` and `site/bfcrs_items_fr.json` (zipped, same order), cuts each clip of `segments.json` with ffmpeg + gifski, subtitles burned in from a generated ASS file. A clip with speech gets one GIF per language, a silent one is shared. GIF names hold a hash of what is burned in (`gif_name`), so a changed GIF gets a new name; GIFs no longer listed are deleted. A GIF that already exists is not cut again, so changing the GIF settings (fps, width, quality) alone does not rename nor rebuild them: delete `site/gifs/` to apply such a change.
3. Writes the two pages from `SHELL_TEMPLATE` (head, top bar, footer, "What's new" dialog) and their content. Every text exists in both languages as sibling `.l-en` / `.l-fr` elements (`bi()`, `ui()`); CSS shows the one matching `<html data-lang>`.
4. Writes `site/app-version.js` (`window.__APP_VERSION__`) and checks the English quotes verbatim against the PDF (`scripts/verify_quotes.py`).

The icons are not built: `site/icons/icon.svg` (drawn with Claude Code) is the source, and `scripts/make_icons.sh` derives the PNGs listed in `site/manifest.webmanifest` (192/512, maskable 192/512 with a square background, apple-touch 180). Run it after editing the SVG and commit the PNGs.

The pages hold no inline script, style nor `on*` attribute (`tests/test_pages.py`), so the CSP can forbid them all.

## In the browser

Loaded in this order by both pages:

| file | kind | role |
| ---- | ---- | ---- |
| `js/boot.js` | classic, blocking | language (`?lang=`, stored choice, browser languages) and theme (stored, else system) before first paint; `window.__boot` |
| `js/error-banner.js` | classic, blocking | red dismissible banners for uncaught errors, rejected promises, failed scripts and GIFs; `data-optional` elements are ignored |
| `style.css` | | the only stylesheet: palette tokens, layout, dialog, banners, tour |
| `app-config.js` | deferred, optional | `window.__APP_CONFIG__` (analytics), generated at deploy time, absent locally |
| `js/app.js` | module | top bar controls, items (show all, hash links), analytics start, "What's new", tour |
| `js/update-check.js` | deferred | reloads a tab kept open onto a newer deploy (compares `app-version.js` with `<html data-version>`) |

Modules imported by `app.js`: `metrics.js` (umami tag and `trackEvent`), `whats-new.js` (the dialog, shown once after an update), `tour.js` + `tour-steps.js` (the guided tour).

Stored in `localStorage` (through `__boot.load` / `__boot.save`): the language, the theme, `catatogif.changelogSeen` (last version whose notes were seen) and `catatogif.tourSeen`. In `sessionStorage`: `catatogif.update_tried` (stops a reload loop).

### Guided tour

Eight steps over the index page. Each step first shows its element (scrolled to the centre, pulsing, an arrow), then acts (unfolds an item or its text). It starts on its own on a first visit without an item in the URL and not over the "What's new" dialog; `?tour=1` (the footer link, on both pages) replays it. Under reduced motion the pauses, pulse and bounce are skipped. `body.touring` holds off the update reload.

## Serving

The VPS's shared caddy serves `site/`. Its headers come from `scripts/app_config.py caddy` (pasted into the VPS Caddyfile, which is not in this repository): a strict CSP (`'self'` plus the analytics origin), the usual security headers, GIFs cached as immutable and everything else revalidated (`no-cache`). `scripts/dev_server.py` serves `site/` with the same headers from the same functions, so a CSP violation shows up locally.

Analytics settings live in `.env` (see `env.example`), never in the repository.

## Versioning

`VERSION` holds the version; `docs/changelog/<version>/changelog.md` its notes, one bullet per change with an indented `fr:` line and an optional commit hash:

```md
# 1.0.0 (2026-12-12)

## Added
- A short guided tour on the first visit.
  fr: Une courte visite guidée à la première visite.
```

Categories: Added, Improved, Fixed, Data, Docs. The build refuses notes without a French line or with an unknown category.

## Checks

- `uv run tests/run.py`: pytest (build script, pages, changelog, app config) then `node --test` on `tests/*.test.mjs` (boot, update check, "What's new", tour steps against `index.html`, the night theme keeping the day violet). No setup: uv installs pytest, node's built-in runner needs nothing.
- `python scripts/check_js.py`: names used where nothing binds them in `site/js/`, the runtime crash `node --check` cannot see.
- `.githooks/pre-push` (enable with `git config core.hooksPath .githooks`): only `main` to `main`, `node --check` on every script, `check_js.py`, the test suite.
- `uv run scripts/tour_walk.py`: walks the tour with Playwright on the dev server (English desktop, French phone with reduced motion). Not in the pre-push hook (it needs a browser).
