> **English** | [Français](README.fr.md)

# CatatoGIF: the Bush-Francis Catatonia Rating Scale in GIFs

**Website: https://catatogif.olicorne.org**

[![CatatoGIF screenshot](docs/screenshot.en.webp)](https://catatogif.olicorne.org)

> [!WARNING]
> Unofficial, non-commercial teaching aid, not affiliated with or endorsed by the University of Rochester Medical Center (URMC). Not certified, not peer reviewed, not medical advice. Refer to the original [YouTube playlist](https://www.youtube.com/playlist?list=PLDIWX3558_y9P1hTkbqnofVMGlnW1JjyI) and the [URMC BFCRS page](https://www.urmc.rochester.edu/psychiatry/divisions/collaborative-care-and-wellness/bush-francis-catatonia-rating-scale).

A bilingual (English/French) static page with short GIF loops of each of the 23 BFCRS items, cut from the URMC standardized patient training videos. Each GIF links back to the exact moment on YouTube, and dialogue is burned in as subtitles. The English scale text is quoted verbatim, and `scripts/verify_quotes.py` checks it against the URMC PDF on every build. French texts are unofficial translations.

Built with Claude Code and Mistral Vibe.

## References

- Bush G, Fink M, Petrides G, Dowling F, Francis A. Catatonia. I. Rating scale and standardized examination. *Acta Psychiatr Scand*. 1996;93(2):129-136.
- Wortzel JR, Maeng DD, Francis A, Oldham MA. Evaluating the effectiveness of an educational module for the Bush-Francis Catatonia Rating Scale. *Acad Psychiatry*. 2022;46(2):185-193.
- Wortzel JR, Maeng DD, Francis A, Oldham MA. Prevalent gaps in understanding the features of catatonia among psychiatrists, psychiatry trainees, and medical students. *J Clin Psychiatry*. 2021;82(5):21m14025.
- Oldham MA, Francis A. [BFCRS Training Manual and Coding Guide](https://www.urmc.rochester.edu/MediaLibraries/URMCMedia/psychiatry/documents/BFCRS-Training-Manual-22-02-24.pdf). URMC, 2020, revised 2022.

## Copyright

The videos, cards, scale and manual belong to the URMC Department of Psychiatry (videos by Josh Wortzel and Mark Oldham). The GIFs are short, silent, low resolution excerpts, watermarked and linked to the originals. The URMC PDFs are not redistributed. Rights holders can open an issue or contact me via [olicorne.org](https://olicorne.org/en) and the content will be removed promptly.

The code is under the GNU AGPL v3 ([LICENSE](LICENSE)), which does not cover the URMC material. The Atkinson Hyperlegible Next font (Braille Institute) in `site/vendor/` is under the SIL Open Font License 1.1 (`OFL.txt` next to it).

## Build

Needs `uv`, `ffmpeg` (with libass), `gifski`, `pdftotext` and `yt-dlp`. Put the [scale PDF](https://www.urmc.rochester.edu/MediaLibraries/URMCMedia/psychiatry/about/docs/BFCRS-with-Manual-links.pdf) in `ref/`.

```sh
data/download.sh                          # URMC videos, into data/videos_ignore_backups/
uv run scripts/extract_bfcrs_items.py     # scale items from the PDF
uv run scripts/build_site.py              # GIFs + pages from segments.json, then quote check
uv run scripts/dev_server.py              # http://127.0.0.1:8000, with the production headers
```

`segments.json` holds the hand-curated clips, captions and subtitles. `scripts/detect_segments.py` and `scripts/transcribe.py` were only used to help write it.

Tests: `uv run tests/run.py` (pytest and node, no setup). `git config core.hooksPath .githooks` runs them, with a JavaScript check, before every push. The version is in `VERSION` and each release has its notes in `docs/changelog/<version>/changelog.md` (English and French), shown on the site in a "What's new" window; the build refuses a version without notes. How the pieces fit: [ARCHITECTURE.md](ARCHITECTURE.md).

Optional [umami](https://umami.is/) analytics: the pages load `app-config.js`, printed by `uv run scripts/app_config.py js` from the `ANALYTICS_*` variables of `.env` (see `env.example`). It is not part of `site/`: served locally, the file is missing and the pages work without analytics. The same script prints the HTTP headers the server must send (`uv run scripts/app_config.py caddy`): a strict Content-Security-Policy that allows only the site itself and the analytics origin, the usual security headers, and the cache policy (GIFs cached forever under their hashed names, the rest revalidated).
