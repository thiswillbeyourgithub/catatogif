# CLAUDE.md

Guidance for Claude Code (and humans) working in this repository. A map, not a manual: how the parts fit is in [ARCHITECTURE.md](ARCHITECTURE.md), what the site is in [README.md](README.md). Keep this file short: one line per rule, current behaviour only.

## Map

- `scripts/build_site.py`: generates `site/index.html`, `site/about.html`, `site/gifs/`, `site/app-version.js`. All page text (UI strings in `UI`, about page in `ABOUT`) lives here, in both languages.
- `segments.json`: the clips, captions and subtitles, curated by hand.
- `site/style.css`, `site/js/*.js`: hand-written, served as is (no bundler, no npm).
- `scripts/app_config.py`: `app-config.js` (analytics) and the HTTP headers (CSP, cache), shared by the Caddy snippet and `scripts/dev_server.py`.
- `site/icons/icon.svg`: the icon source; `scripts/make_icons.sh` derives the PNGs (commit them).
- `VERSION` + `docs/changelog/<version>/changelog.md`: release notes, shown in the "What's new" dialog.
- `tests/`: pytest + `node --test`, all run by `uv run tests/run.py`.

## Rules

- Every visible text exists in English and French: `bi()` / `ui()` in build_site.py, `SENTENCES` in `error-banner.js`, captions and `LABELS` in `tour-steps.js`.
- No inline script, style or `on*` attribute in the pages, and no `style="..."` set from JS through markup: the CSP forbids them (`tests/test_pages.py`).
- A user-visible change gets a bullet (with its `fr:` line) in the release notes of the current `VERSION`; a release bumps `VERSION` and adds `docs/changelog/<new>/changelog.md`, or the build fails.
- After editing `build_site.py`, the CSS or `site/js/`, rebuild (`uv run scripts/build_site.py`, about a second when the GIFs exist) and commit the regenerated pages with the change.
- A tour step's selector starts with an element id (`tests/tour.test.mjs` checks it against `index.html`); run `uv run scripts/tour_walk.py` after touching the tour or the markup it points at.
- Changing GIF settings (fps, width, quality) does not rename existing GIFs, which are cached as immutable: delete `site/gifs/` and rebuild.
- `error-banner.js`, `update-check.js`, `tour.js`, `changelog.py`, `check_js.py` and `.githooks/refuse_branch.sh` are per-site copies of the author's other sites (justelesdocs, neurarium): a fix here may belong there too.
- `.env` and `deploy.sh` are gitignored and hold the deploy settings: never commit them.

## Commands

```sh
uv run scripts/build_site.py      # pages + GIFs
uv run scripts/dev_server.py      # http://127.0.0.1:8000 with the production headers
uv run tests/run.py               # all tests
python scripts/check_js.py        # unbound names in site/js
uv run scripts/tour_walk.py       # the tour in a browser (Playwright)
sh scripts/make_icons.sh          # PNG icons from site/icons/icon.svg
```
