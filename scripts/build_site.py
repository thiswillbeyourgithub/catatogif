# /// script
# requires-python = ">=3.10"
# dependencies = ["click", "loguru"]
# ///
"""Build the static BFCRS GIF page: cut the GIFs and write ``site/index.html``.

Inputs:

- ``segments.json`` (repo root, hand-curated): for each BFCRS item, the clips
  to cut from its URMC training video (``start``/``end`` in seconds, the score
  shown on the explanation card, a short summary of the card as ``caption``,
  a visual ``note`` used as image alt text, and the optional timed
  ``subtitles`` burned into the GIF, written from the transcripts of
  ``scripts/transcribe.py``).
- ``site/bfcrs_items.json``: the item definitions and score anchors extracted
  verbatim from the URMC scale PDF by ``scripts/extract_bfcrs_items.py``.
- ``site/bfcrs_items_fr.json``: same schema, hand-written (unofficial) French
  translation. Each clip of ``segments.json`` likewise has ``caption_fr`` and
  ``note_fr`` next to its English ``caption`` and ``note``.
- ``data/videos_ignore_backups/*[<video_id>].mp4``: the videos downloaded by
  ``data/download.sh`` (see VIDEOS_DIR).

Outputs, all inside ``site/`` so the folder can be served as is
(``python -m http.server -d site``):

- ``site/gifs/item<NN>_<start>-<end>.[<lang>-]<hash>.gif``: one GIF per
  clip, or one per language when it has subtitles. Every GIF carries a
  small watermark crediting URMC and naming the site (``WATERMARKS``). The
  clip bounds and a hash of the burned overlay (watermark plus subtitles)
  are part of the name so that editing ``segments.json`` or the watermark
  naturally produces a new file, an existing GIF with the same name is
  reused (cutting all of them takes minutes), and GIFs no longer referenced
  are deleted.
- ``site/index.html``: one collapsible section per item (closed by default)
  with its GIFs, under an admonition box quoting the original scale text.
- ``site/about.html``: purpose, sources, method and accuracy notes. Both
  pages share the same skeleton (``SHELL_TEMPLATE``: head, CSS, top bar with
  the language selector, the theme button and back to top, footer, and the
  "What's new" dialog rendered from ``docs/changelog/``, see
  ``scripts/changelog.py``).
- ``site/app-version.js``: the version of the ``VERSION`` file, which the
  pages also carry as ``<html data-version>``. The build refuses a version
  without its ``docs/changelog/<version>/changelog.md``.

The page is bilingual (English/French): every piece of text (and every
subtitled GIF, as an ``<img>`` per language) is emitted once per language, wrapped in an element with
``class="l-en" lang="en"`` or ``class="l-fr" lang="fr"``, and one CSS rule
hides the language that does not match ``<html data-lang="...">``.
``site/js/boot.js`` sets ``data-lang`` before the first paint and the selector
in the top bar changes it. Without JavaScript the page simply stays in English.

Not generated, edited by hand: ``site/style.css`` and the scripts of
``site/js/``, loaded by both pages.
"""
import hashlib
import html
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import click
from loguru import logger

# Make the sibling checker importable when run as ``uv run scripts/build_site.py``.
sys.path.insert(0, str(Path(__file__).parent))
from changelog import load_changelog  # noqa: E402
from verify_quotes import DEFAULT_PDF, verify  # noqa: E402

# GIF encoding settings. 480 px wide at 10 fps keeps the patient's facial
# expression readable. Encoding is done by gifski (pngquant-based, with
# temporal "lossy" compression) because on a 12 s test clip it gave 1.6 MB at
# quality 60 versus 4.9 MB for ffmpeg palettegen/paletteuse at the same size
# and fps, with no visible difference at this scale. ffmpeg is still used to
# decode, cut and resize, and pipes raw frames to gifski as yuv4mpeg.
GIF_WIDTH = 480
GIF_FPS = 10
GIFSKI_QUALITY = 60

# Burned-in subtitles, rendered by libass (ffmpeg ``subtitles`` filter) on
# the frames already scaled to GIF_WIDTH, so sizes below are GIF pixels: a
# 480x270 GIF shown 360 px wide on a phone turns the 18 px font into about
# 13.5 px. The examiner speaks in yellow and the patient in white, so that
# echolalia or verbigeration can be followed without sound. ASS colours are
# &HAABBGGRR (alpha, blue, green, red).
# The subtitle canvas is the GIF frame size: all URMC videos are 16:9, so
# 480 px wide frames are 270 px high (checked after each cut in ``main``).
SUBTITLE_CANVAS = (GIF_WIDTH, GIF_WIDTH * 9 // 16)
SUBTITLE_FONT = "DejaVu Sans"
SUBTITLE_SIZE = 18
SUBTITLE_COLOURS = {"patient": "&H00FFFFFF", "examiner": "&H0066E6FF"}
# Watermark burned in the top corners of every GIF, so that a GIF shared on
# its own still credits the owner of the footage and points to the page.
# Keys are ASS numpad alignments: 7 is top left, 9 is top right. It is drawn
# small and 25 % transparent (alpha 0x40) to stay out of the way of the
# patient, who is filmed in the middle of the frame.
WATERMARKS = {7: "© URMC Psychiatry", 9: "catatogif.olicorne.org"}
WATERMARK_SIZE = 12
WATERMARK_COLOUR = "&H40FFFFFF"
ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{styles}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

# Folder of the videos downloaded by data/download.sh (keep both in sync).
# Its name contains "ignore_backups" so that restic and syncthing skip the
# ~500 MB of videos, which can be downloaded again. Imported by
# detect_segments.py and transcribe.py so the path is defined only here.
VIDEOS_DIR = Path("data/videos_ignore_backups")

URMC_PAGE = "https://www.urmc.rochester.edu/psychiatry/divisions/collaborative-care-and-wellness/bush-francis-catatonia-rating-scale"
SCALE_PDF = "https://www.urmc.rochester.edu/MediaLibraries/URMCMedia/psychiatry/about/docs/BFCRS-with-Manual-links.pdf"
# The PDFs are linked on the URMC site rather than copied into site/, so the
# repository and the page do not redistribute URMC documents. The quote check
# reads a local download of the scale (see DEFAULT_PDF in verify_quotes.py).
MANUAL_PDF = "https://www.urmc.rochester.edu/MediaLibraries/URMCMedia/psychiatry/documents/BFCRS-Training-Manual-22-02-24.pdf"
# French translation of the scale by the catatonia.fr team (CHU de Lille:
# Drs Amad, Fovet, Magnat, Pr Thomas), linked from their page
# https://www.catatonia.fr/outils-daide-au-diagnostic. The URMC publishes no
# French PDF, so the French page links this translation as its scale PDF.
# Linked on their Google Drive rather than copied, like the URMC PDFs above.
SCALE_PDF_FR = "https://drive.google.com/file/d/1WaAdJjttsaejIQxBJQ6Gi_b7DDpeW6Sq/view"
# Scale PDF per page language. ui() resolves a dict field to the value of the
# language being formatted, so {scale} and {scale_pdf} fill from this dict.
SCALE_PDFS = {"en": SCALE_PDF, "fr": SCALE_PDF_FR}
# URMC YouTube playlist of the training videos, linked from the warning at
# the top of the page as the reference to check against.
PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLDIWX3558_y9P1hTkbqnofVMGlnW1JjyI"
# Author website, it has one home page per language.
AUTHOR_URL = "https://olicorne.org/{lang}"
# Source code of this site (scripts, segments.json, page template), linked
# from the footer and the about page so visitors can check how it is made.
REPO_URL = "https://github.com/thiswillbeyourgithub/catatogif"
# Analytics software of the online site (loaded by site/js/metrics.js when
# scripts/app_config.py configures it), named in the footer so visitors know about it.
UMAMI_URL = "https://github.com/umami-software/umami"
# The site version (major.minor.patch), bumped by hand with each release, and the
# release notes, one docs/changelog/<version>/changelog.md per version.
VERSION_FILE = Path("VERSION")
DOCS_DIR = Path("docs")

# Page languages, the first one is the default (shown without JavaScript).
LANGS = ("en", "fr")

# Interface strings. Values are HTML (already escaped where needed) and may
# contain ``str.format`` fields filled by ``ui()``. Every key must exist in
# every language: a missing translation raises a KeyError at build time
# instead of silently showing an empty element.
UI = {
    "en": {
        "title": "CatatoGIF: Bush-Francis Catatonia Rating Scale",
        "h1": "Bush-Francis Catatonia Rating Scale in GIFs",
        "warning": "<strong>Quick reference only.</strong> This cheat sheet is for people who already know the BFCRS and have watched the training videos in full. It is not certified or peer reviewed. When in doubt, refer to the original <a href=\"{playlist}\">YouTube playlist</a> or the <a href=\"{scale}\">scale PDF</a>.",
        "intro": "Short loops for each of the 23 BFCRS items, cut from the <a href=\"{playlist}\">University of Rochester training videos</a>. Click an item to open it. Subtitles: examiner in yellow, patient in white. Under each GIF: the score it illustrates and a summary of the explanation card of the video.",
        "docs": "Full scale: <a href=\"{scale}\">BFCRS (PDF)</a>, <a href=\"{manual}\">training manual (PDF)</a>.",
        "item_text": "BFCRS item text",
        "show_all": "Show all items",
        "hide_all": "Hide all items",
        "score": "Score {n}",
        "source": "source",
        "no_video": "No video: scored from vital signs.",
        "by": "by Olivier Cornelis",
        "about": "About",
        "about_title": "About: CatatoGIF",
        "top": "Back to top",
        "theme": "Day / night theme",
        "credits": "Videos, cards and scale: URMC Department of Psychiatry (<a href=\"{urmc_page}\">BFCRS training resources</a>, <a href=\"{scale_pdf}\">scale PDF</a>), videos by Josh Wortzel and Mark Oldham. The original videos have sound and full context. Unofficial, non-commercial page, not affiliated with or endorsed by URMC.",
        "generated": "Open source page generated with Claude Code and Mistral Vibe: <a href=\"{repo}\">source code on GitHub</a> (AGPL v3), <a href=\"{repo}/issues\">report a bug</a>.",
        "analytics": "Cookieless audience measurement by a self-hosted <a href=\"{umami}\">umami</a> instance.",
        "version": "Version {version}: what's new",
        "whats_new": "What's new",
        "tour": "Guided tour",
        "whats_new_since": "What changed since your last visit.",
        "close": "Close",
        "cat_added": "New",
        "cat_improved": "Improved",
        "cat_fixed": "Fixed",
        "cat_data": "Content",
        "cat_docs": "Documentation",
    },
    "fr": {
        "title": "CatatoGIF : échelle de catatonie de Bush-Francis",
        "h1": "L'échelle de catatonie de Bush-Francis en GIF",
        "warning": "<strong>Aide-mémoire uniquement.</strong> Cette page s'adresse aux personnes qui connaissent déjà la BFCRS et ont regardé les vidéos de formation en entier. Elle n'est ni certifiée ni relue par des pairs. En cas de doute, reportez-vous à la <a href=\"{playlist}\">playlist YouTube</a> originale ou au <a href=\"{scale}\">PDF de l'échelle en français</a>.",
        "intro": "De courtes boucles pour chacun des 23 items de la BFCRS, extraites des <a href=\"{playlist}\">vidéos de formation de l'Université de Rochester</a>. Cliquez sur un item pour l'ouvrir. Sous-titres : examinateur en jaune, patient en blanc. Sous chaque GIF : la cotation illustrée et un résumé du carton explicatif de la vidéo.",
        "docs": "Échelle complète : <a href=\"{scale}\">BFCRS en français (PDF)</a>, <a href=\"{manual}\">manuel de formation (PDF, en anglais)</a>.",
        "item_text": "Texte de l'item (traduction non officielle)",
        "show_all": "Afficher tous les items",
        "hide_all": "Masquer tous les items",
        "score": "Cotation {n}",
        "source": "source",
        "no_video": "Pas de vidéo : se cote sur les constantes vitales.",
        "by": "par Olivier Cornelis",
        "about": "À propos",
        "about_title": "À propos : CatatoGIF",
        "top": "Retour en haut",
        "theme": "Thème jour / nuit",
        "credits": "Vidéos, cartons et échelle originale : département de psychiatrie de l'URMC (<a href=\"{urmc_page}\">ressources de formation BFCRS</a>), vidéos de Josh Wortzel et Mark Oldham. <a href=\"{scale_pdf}\">Échelle en français</a> : traduction de l'équipe de catatonia.fr (CHU de Lille, Drs Amad, Fovet, Magnat et Pr Thomas). Les vidéos originales, en anglais, ont le son et tout le contexte. Traductions françaises non officielles. Page non officielle et non commerciale, sans lien avec l'URMC ni approuvée par elle.",
        "generated": "Page open source générée avec Claude Code et Mistral Vibe : <a href=\"{repo}\">code source sur GitHub</a> (AGPL v3), <a href=\"{repo}/issues\">signaler un bug</a>.",
        "analytics": "Mesure d'audience sans cookie par une instance auto-hébergée d'<a href=\"{umami}\">umami</a>.",
        "version": "Version {version} : nouveautés",
        "whats_new": "Nouveautés",
        "tour": "Visite guidée",
        "whats_new_since": "Ce qui a changé depuis votre dernière visite.",
        "close": "Fermer",
        "cat_added": "Nouveau",
        "cat_improved": "Améliorations",
        "cat_fixed": "Corrections",
        "cat_data": "Contenu",
        "cat_docs": "Documentation",
    },
}

# Publications to cite, listed on the about page in both languages
# (references are not translated). ``{manual}`` is filled with MANUAL_PDF.
REFERENCES = """<ul>
<li>Bush G, Fink M, Petrides G, Dowling F, Francis A. Catatonia. I. Rating scale and standardized examination. <i>Acta Psychiatrica Scandinavica</i>. 1996;93(2):129-136.</li>
<li>Wortzel JR, Maeng DD, Francis A, Oldham MA. Evaluating the effectiveness of an educational module for the Bush-Francis Catatonia Rating Scale. <i>Academic Psychiatry</i>. 2022;46(2):185-193.</li>
<li>Wortzel JR, Maeng DD, Francis A, Oldham MA. Prevalent gaps in understanding the features of catatonia among psychiatrists, psychiatry trainees, and medical students. <i>The Journal of Clinical Psychiatry</i>. 2021;82(5):21m14025.</li>
<li>Oldham MA, Francis A. <a href="{manual}">BFCRS Training Manual and Coding Guide</a>. URMC Department of Psychiatry, 2020, revised February 2022.</li>
</ul>"""

# Body of about.html per language (HTML, ``str.format`` fields filled in
# ``main``). Kept apart from UI because it is a whole page, not a label.
ABOUT = {
    "en": """<h1>About</h1>
<p>A quick visual reference for the 23 items of the Bush-Francis Catatonia Rating Scale (BFCRS), cut from the standardized patient training videos of the University of Rochester Medical Center (URMC), Department of Psychiatry. Each GIF links to its moment in the original video, which has sound and full context.</p>
<h2>Sources</h2>
<p>Videos, cards and scale text belong to URMC (<a href="{urmc_page}">BFCRS training resources</a>). See also the <a href="{scale}">scale</a> and the <a href="{manual}">training manual</a> (PDF, on the URMC site).</p>
<h2>References</h2>
<p>Please cite the original work rather than this page:</p>
{references}
<h2>Method</h2>
<p>A script found the demonstrations between the explanation cards of each video, and Claude Sonnet picked the most telling few seconds (up to 12) of each from contact sheets and transcripts. The dialogue was transcribed with faster-whisper, cleaned up and translated with Claude Code (narrator voice-over removed, speakers identified), then burned into the GIFs with ffmpeg and gifski. Scripts and site were written with Claude Code and Mistral Vibe.</p>
<h2>Accuracy</h2>
<p>The English item texts are verbatim quotes of the URMC scale PDF: every build checks them against the PDF text, punctuation included. The captions under the GIFs summarize the video cards and the subtitles transcribe the dialogue; neither is covered by that check. The French texts are unofficial translations made with Claude Code.</p>
<h2>Disclaimer</h2>
<p>For teaching only. Not medical advice, and no substitute for the full scale, the training manual or a clinical examination.</p>
<h2>Copyright</h2>
<p>This is an unofficial, non-commercial page, not affiliated with or endorsed by URMC. The copyright of the videos, cards, scale and manual stays with their owners. The GIFs are short, low resolution, silent excerpts that each link to the full original video. If you hold rights on any of this material and want it changed or removed, contact the author through <a href="{author}">olicorne.org</a> and it will be taken down promptly.</p>
<h2>Source code</h2>
<p>The site is open source: the scripts that cut the GIFs and build the pages, the hand-picked clips with their captions and subtitles, and the quote check are on <a href="{repo}">GitHub</a>, under the GNU AGPL v3. That license covers the code only, not the URMC material. Corrections and suggestions are welcome as <a href="{repo}/issues">issues</a>.</p>
<h2>Author</h2>
<p>Made by <a href="{author}">Olivier Cornelis</a>.</p>""",
    "fr": """<h1>À propos</h1>
<p>Un aide-mémoire visuel des 23 items de l'échelle de catatonie de Bush-Francis (BFCRS), extrait des vidéos de formation (patients standardisés) du département de psychiatrie de l'University of Rochester Medical Center (URMC). Chaque GIF renvoie à son moment dans la vidéo originale, avec le son et tout le contexte.</p>
<h2>Sources</h2>
<p>Les vidéos, les cartons et le texte de l'échelle appartiennent à l'URMC (<a href="{urmc_page}">ressources de formation BFCRS</a>). Voir aussi l'<a href="{scale}">échelle en français</a> (traduction de l'équipe de catatonia.fr, CHU de Lille) et le <a href="{manual}">manuel de formation</a> (PDF en anglais, sur le site de l'URMC).</p>
<h2>Références</h2>
<p>Merci de citer les travaux originaux plutôt que cette page :</p>
{references}
<h2>Méthode</h2>
<p>Un script a repéré les démonstrations entre les cartons explicatifs de chaque vidéo, puis Claude Sonnet a choisi les quelques secondes (12 au plus) les plus parlantes de chacune à partir de planches de vignettes et des transcriptions. Les dialogues ont été transcrits avec faster-whisper, nettoyés et traduits avec Claude Code (voix off du narrateur retirée, interlocuteurs identifiés), puis incrustés dans les GIF avec ffmpeg et gifski. Les scripts et le site ont été écrits avec Claude Code et Mistral Vibe.</p>
<h2>Fiabilité</h2>
<p>Les textes anglais des items sont des citations exactes du PDF de l'échelle de l'URMC : chaque génération du site les compare au texte du PDF, ponctuation comprise. Les légendes sous les GIF résument les cartons des vidéos et les sous-titres transcrivent les dialogues ; ni les unes ni les autres ne sont couverts par cette vérification. Les textes français sont des traductions non officielles faites avec Claude Code.</p>
<h2>Avertissement</h2>
<p>À visée pédagogique uniquement. Pas un avis médical, et ne remplace ni l'échelle complète, ni le manuel de formation, ni un examen clinique.</p>
<h2>Droits d'auteur</h2>
<p>Cette page est non officielle et non commerciale, sans lien avec l'URMC ni approuvée par elle. Les droits d'auteur des vidéos, des cartons, de l'échelle et du manuel restent à leurs propriétaires. Les GIF sont de courts extraits muets en basse résolution, chacun renvoyant à la vidéo originale complète. Si vous détenez des droits sur ce contenu et souhaitez une modification ou un retrait, contactez l'auteur via <a href="{author}">olicorne.org</a> et il sera retiré rapidement.</p>
<h2>Code source</h2>
<p>Le site est open source : les scripts qui découpent les GIF et génèrent les pages, les extraits choisis à la main avec leurs légendes et sous-titres, et la vérification des citations sont sur <a href="{repo}">GitHub</a>, sous licence GNU AGPL v3. Cette licence couvre uniquement le code, pas le matériel de l'URMC. Les corrections et suggestions sont bienvenues sous forme d'<a href="{repo}/issues">issues</a>.</p>
<h2>Auteur</h2>
<p>Réalisé par <a href="{author}">Olivier Cornelis</a>.</p>""",
}


def bi(texts: dict[str, str], tag: str = "span", cls: str = "", attrs: dict[str, str] | None = None) -> str:
    """Emit one ``tag`` element per language, the CSS showing only the active one.

    Parameters
    ----------
    texts : dict[str, str]
        HTML content per language code, already escaped.
    tag : str
        Wrapping element, ``span`` for inline text, ``p`` or ``div`` for blocks,
        ``a`` for a link whose target depends on the language (with ``attrs``).
    cls : str
        Extra CSS classes added to every element, e.g. ``"none"``.
    attrs : dict[str, str] | None
        Extra raw attributes per language code, e.g.
        ``{"en": 'href="https://olicorne.org/en"', "fr": 'href="https://olicorne.org/fr"'}``.

    Returns
    -------
    str
        For example ``bi({"en": "Mutism", "fr": "Mutisme"})`` gives
        ``<span class="l-en" lang="en">Mutism</span><span class="l-fr" lang="fr">Mutisme</span>``.
    """
    out = []
    for lang in LANGS:
        classes = f"l-{lang} {cls}".strip()
        extra = f" {attrs[lang]}" if attrs else ""
        out.append(f'<{tag} class="{classes}" lang="{lang}"{extra}>{texts[lang]}</{tag}>')
    return "".join(out)


def ui(key: str, tag: str = "span", cls: str = "", **fields: object) -> str:
    """Bilingual interface string ``UI[lang][key]``, formatted with ``fields``.

    A field value may be a dict keyed by language code: each language is then
    formatted with its own value, for URLs that differ per language (e.g.
    ``scale=SCALE_PDFS`` links the French scale PDF on the French page only).
    """
    return bi(
        texts={
            lang: UI[lang][key].format(**{name: value[lang] if isinstance(value, dict) else value for name, value in fields.items()})
            for lang in LANGS
        },
        tag=tag,
        cls=cls,
    )


def find_video(data_dir: Path, video_id: str) -> Path:
    """Return the downloaded mp4 whose name ends with ``[video_id].mp4``.

    ``Path.glob`` is not used because ``[`` and ``]`` are glob metacharacters
    and video ids can contain ``-``, which would make a pattern ambiguous.
    """
    matches = [p for p in data_dir.iterdir() if p.name.endswith(f"[{video_id}].mp4")]
    if len(matches) != 1:
        raise FileNotFoundError(f"Expected one video for {video_id} in {data_dir}, found {matches}")
    return matches[0]


def gif_name(item: int, start: float, end: float, ass: str, lang: str | None = None) -> str:
    """Deterministic GIF file name for a clip.

    The name ends with a hash of the overlay burned into the GIF (see
    ``overlay_ass``): editing a subtitle line, its timing, the subtitle style
    or the watermark changes the name, so the GIF is re-cut. Without
    subtitles one GIF serves every language (``lang`` None), e.g.
    ``item05_40.75-49.50.9b1e04aa.gif``; with subtitles there is one GIF per
    language, e.g. ``item10_05.25-11.50.fr-3fa2c1d0.gif``.
    """
    digest = hashlib.sha1(ass.encode()).hexdigest()[:8]
    prefix = f"{lang}-" if lang else ""
    return f"item{item:02d}_{start:.2f}-{end:.2f}.{prefix}{digest}.gif"


def overlay_ass(clip: dict, lang: str) -> str:
    """Build the ASS file burned into the GIF of ``clip`` in ``lang``: watermark and subtitles.

    Parameters
    ----------
    clip : dict
        Clip of ``segments.json``. Its optional ``subtitles`` list holds the
        cleaned dialogue with absolute times in the video, e.g.
        ``{"start": 5.3, "end": 7.1, "who": "examiner", "en": "So how are
        you today?", "fr": "Alors, comment allez-vous aujourd'hui ?"}``.
    lang : str
        Language of the text to burn.

    Returns
    -------
    str
        The ASS file content with times relative to the clip start (the
        decoder seeks to the clip start, so frame times begin at 0). When
        nobody speaks in the clip it only holds the watermark and is the same
        for every language.
    """
    cues = clip.get("subtitles") or []
    styles = [
        f"Style: {who},{SUBTITLE_FONT},{SUBTITLE_SIZE},{colour},{colour},&H00000000,&H80000000,"
        f"1,0,0,0,100,100,0,0,1,1.6,0,2,8,8,6,1"
        for who, colour in SUBTITLE_COLOURS.items()
    ]
    # Same font, thinner semi-transparent outline, 5 px from the edges.
    styles.append(
        f"Style: watermark,{SUBTITLE_FONT},{WATERMARK_SIZE},{WATERMARK_COLOUR},{WATERMARK_COLOUR},&H80000000,&H00000000,"
        f"0,0,0,0,100,100,0,0,1,1,0,7,5,5,5,1"
    )
    lines = [ASS_HEADER.format(width=SUBTITLE_CANVAS[0], height=SUBTITLE_CANVAS[1], styles="\n".join(styles))]
    duration = clip["end"] - clip["start"]

    def stamp(seconds: float) -> str:
        """ASS time ``H:MM:SS.cc`` of a time relative to the clip, clamped to the clip."""
        seconds = min(max(seconds, 0.0), duration)
        return f"{int(seconds // 3600)}:{int(seconds % 3600 // 60):02d}:{seconds % 60:05.2f}"

    for cue in cues:
        text = cue[lang]
        # Braces and backslashes are ASS override syntax: refuse them rather
        # than silently rendering something else.
        if any(c in text for c in "{}\\"):
            raise ValueError(f"Subtitle text must not contain braces or backslashes: {text!r}")
        if cue["who"] not in SUBTITLE_COLOURS:
            raise ValueError(f"Unknown speaker {cue['who']!r} in {cue}")
        lines.append(
            f"Dialogue: 0,{stamp(cue['start'] - clip['start'])},{stamp(cue['end'] - clip['start'])},{cue['who']},,0,0,0,,{text}"
        )
    # The watermark lasts the whole clip; {\anN} overrides the alignment of
    # the style to put each text in its corner.
    for alignment, text in WATERMARKS.items():
        lines.append(f"Dialogue: 1,{stamp(0)},{stamp(duration)},watermark,,0,0,0,,{{\\an{alignment}}}{text}")
    return "\n".join(lines) + "\n"


def gif_size(path: Path) -> tuple[int, int]:
    """Return ``(width, height)`` of a GIF, read from its header.

    The logical screen size is stored as two little-endian uint16 right after
    the 6-byte ``GIF89a`` signature, e.g. ``(480, 270)`` for a 16:9 source.
    """
    header = path.read_bytes()[:10]
    return int.from_bytes(header[6:8], "little"), int.from_bytes(header[8:10], "little")


def cut_gif(video: Path, start: float, end: float, out: Path, ass: str) -> None:
    """Encode ``video[start:end]`` as a looping GIF at ``out``.

    Parameters
    ----------
    video : Path
        Source video.
    start, end : float
        Clip bounds in seconds.
    out : Path
        Output GIF path. Written to a temporary name first so that an
        interrupted run never leaves a truncated GIF that would be reused.
    ass : str
        Watermark and subtitles to burn in (see ``overlay_ass``).
    """
    tmp = out.with_suffix(".tmp.gif")
    filters = f"fps={GIF_FPS},scale={GIF_WIDTH}:-2:flags=lanczos"
    workdir = tempfile.TemporaryDirectory()
    # The subtitles filter takes a file name; a fixed name in a fresh
    # temporary directory has no character needing filtergraph escaping.
    ass_path = Path(workdir.name) / "overlay.ass"
    ass_path.write_text(ass)
    filters += f",subtitles=filename={ass_path}"
    decoder = subprocess.Popen(
        [
            "ffmpeg", "-v", "error",
            # -ss before -i seeks fast; since the stream is re-encoded the cut
            # is still frame accurate.
            "-ss", f"{start}", "-t", f"{end - start}", "-i", str(video),
            "-vf", filters,
            "-f", "yuv4mpegpipe", "-",
        ],
        stdout=subprocess.PIPE,
    )
    subprocess.run(
        [
            "gifski", "--quiet", "--output", str(tmp), "--fps", str(GIF_FPS),
            "--quality", str(GIFSKI_QUALITY), "--lossy-quality", str(GIFSKI_QUALITY), "-",
        ],
        stdin=decoder.stdout,
        check=True,
    )
    decoder.stdout.close()
    if decoder.wait() != 0:
        raise RuntimeError(f"ffmpeg failed while decoding {video}")
    workdir.cleanup()
    tmp.rename(out)


def render_item(item: dict[str, dict], clips: list[dict], video_id: str | None) -> str:
    """Return the HTML ``<section>`` of one BFCRS item.

    Parameters
    ----------
    item : dict[str, dict]
        The item in every language: ``{"en": <entry of bfcrs_items.json>,
        "fr": <entry of bfcrs_items_fr.json>}``.
    clips : list[dict]
        Clips of ``segments.json`` for this item, each with added ``gifs``
        (GIF path relative to ``site/`` per language, the same path for every
        language when the clip has no subtitles), ``width`` and ``height``
        keys.
    video_id : str | None
        YouTube id of the source video, used to link each GIF to the exact
        moment in the original (which has sound and the full context).
    """
    e = html.escape
    number = item["en"]["number"]
    # One blockquote per language. Only the English one is a verbatim quote of
    # the PDF, so only it carries the ``cite`` attribute.
    quotes = []
    for lang in LANGS:
        scores = "\n".join(
            f"<li><b>{s['score']}</b> = {e(s['text'])}</li>" for s in item[lang]["scores"]
        )
        cite = f' cite="{SCALE_PDF}"' if lang == "en" else ""
        quotes.append(
            f"""<blockquote class="l-{lang}" lang="{lang}"{cite}>
<p>{e(item[lang]['definition'])}</p>
<ul class="anchors">
{scores}
</ul>
</blockquote>"""
        )
    figures = []
    for clip in clips:
        score = "" if clip.get("score") is None else f'<span class="score">{ui("score", n=clip["score"])}</span> '
        source = f"https://youtu.be/{video_id}?t={int(clip['start'])}"
        caption = bi(texts={"en": e(clip["caption"]), "fr": e(clip["caption_fr"])})
        notes = {"en": clip["note"], "fr": clip["note_fr"]}
        size = f'loading="lazy" width="{clip["width"]}" height="{clip["height"]}"'
        if len(set(clip["gifs"].values())) == 1:
            # One GIF for all languages. ``alt`` cannot be switched by CSS: it
            # holds English and the inline script copies data-alt-<lang> into
            # it when the language changes.
            alts = " ".join(f'data-alt-{lang}="{e(notes[lang])}"' for lang in LANGS)
            image = f'<img src="{e(clip["gifs"][LANGS[0]])}" {size} alt="{e(notes[LANGS[0]])}" {alts}>'
        else:
            # Subtitled GIFs: one <img> per language, hidden by the same CSS
            # rule as the texts. A lazy image that is not displayed is not
            # downloaded, so only the active language costs bandwidth.
            image = "".join(
                f'<img class="l-{lang}" lang="{lang}" src="{e(clip["gifs"][lang])}" {size} alt="{e(notes[lang])}">'
                for lang in LANGS
            )
        figures.append(
            f"""<figure>
  {image}
  <figcaption>{score}{caption} <a class="src" href="{e(source)}">{ui("source")}</a></figcaption>
</figure>"""
        )
    if not figures:
        figures.append(ui("no_video", tag="p", cls="none"))
    name = bi(texts={lang: e(item[lang]["name"]) for lang in LANGS})
    # The whole item (scale text and GIFs) folds under its name: the outer
    # ``details.item`` is closed by default, so the page opens as a short list
    # of item names, and the GIFs of a closed item are not even downloaded
    # (loading="lazy" images in closed <details> are not rendered). Once the
    # item is open, its scale text shows right away in an admonition box
    # (``div.text``) above the GIFs.
    return f"""<section id="item{number}">
<details class="item">
<summary><h2><span class="num">{number}.</span> {name}</h2></summary>
<div class="text">
{ui("item_text", tag="p", cls="text-title")}
{chr(10).join(quotes)}
</div>
<div class="gifs">
{chr(10).join(figures)}
</div>
</details>
</section>"""


# Skeleton shared by every page of the site (index.html, about.html): head,
# top bar, footer. Only ``{content}`` and the titles differ between pages. The
# CSS (site/style.css) and the scripts (site/js/) are hand-written files, not
# generated: the HTML holds no inline script, style or on* handler, so the CSP
# can forbid them. Filled with ``str.format``.
SHELL_TEMPLATE = """<!DOCTYPE html>
<html lang="en" data-version="{version}" {titles}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<!-- Updated by js/app.js to the --bg of the active theme. -->
<meta name="theme-color" content="#ffffff">
<!-- Classic and blocking on purpose: sets data-lang and data-theme before the
     first paint (see the header of js/boot.js). -->
<script src="js/boot.js"></script>
<!-- Classic and blocking too, so that it is listening before anything else loads:
     red banners for errors and failed loads (see js/error-banner.js). -->
<script src="js/error-banner.js"></script>
<link rel="stylesheet" href="style.css">
<link rel="icon" type="image/svg+xml" href="icons/icon.svg">
<link rel="apple-touch-icon" href="icons/apple-touch-icon.png">
<link rel="manifest" href="manifest.webmanifest">
<!-- window.__APP_CONFIG__ (optional analytics), generated by scripts/app_config.py
     at deploy time (absent when serving site/ locally: harmless 404). Deferred
     scripts run in order, so js/metrics.js finds it. -->
<script defer src="app-config.js" data-optional="1"></script>
<script type="module" src="js/app.js"></script>
<!-- Reloads a tab the browser kept onto the latest deploy (compares app-version.js). -->
<script defer src="js/update-check.js"></script>
</head>
<body>
<div id="topbar">
<div class="brand"><a class="home" href="index.html">CatatoGIF</a>{byline}</div>
<nav>
{about}
<!-- autocomplete=off stops Firefox from restoring a stale selection on reload.
     Short labels keep the bar on one line on a 360 px phone. -->
<select id="lang-select" aria-label="Language / Langue" autocomplete="off">
<option value="en">EN</option>
<option value="fr">FR</option>
</select>
<button class="icon-btn" id="theme-btn" type="button"><span class="sr-only">{theme}</span>
<svg class="theme-sun" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>
<svg class="theme-moon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1111.2 3a7 7 0 009.8 9.8z"/></svg>
</button>
<button class="icon-btn" id="totop" type="button"><span class="sr-only">{top}</span>
<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M5 12l7-7 7 7"/></svg>
</button>
</nav>
</div>
<main>
{content}
<footer>
{credits}
{generated}
{analytics}
<!-- The tour runs on index.html (js/tour.js), so the link leads there from every page. -->
<p><a id="tour-link" href="index.html?tour=1">{tour}</a> · <button class="link-btn" id="whats-new-open" type="button">{version_label}</button></p>
</footer>
</main>
{whats_new}
</body>
</html>
"""


# "What's new" dialog, filled by render_whats_new(). js/whats-new.js opens it on
# the first visit after an update (showing only the unseen releases, with the
# "since your last visit" line) and from the version button of the footer.
WHATS_NEW_TEMPLATE = """<dialog id="whats-new" aria-labelledby="whats-new-title">
<div class="dialog-head">
<h2 id="whats-new-title">{title}</h2>
<button class="icon-btn" id="whats-new-close" type="button"><span class="sr-only">{close}</span>
<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>
</button>
</div>
{since}
{releases}
</dialog>"""


def render_whats_new(releases: list[dict]) -> str:
    """The "What's new" ``<dialog>``: one ``<article data-version>`` per release.

    Parameters
    ----------
    releases : list[dict]
        ``load_changelog()`` output, newest first: ``{"version", "date",
        "entries": [{"category", "text": {"en", "fr"}, "commits"}]}``.

    Returns
    -------
    str
        The dialog HTML. Bullets keep their authored order, a category heading
        is written each time the category changes.
    """
    articles = []
    for release in releases:
        parts = [f'<article class="release" data-version="{release["version"]}">', f'<h3>{release["version"]} <time datetime="{release["date"]}">{release["date"]}</time></h3>']
        category = None
        for entry in release["entries"]:
            if entry["category"] != category:
                if category is not None:
                    parts.append("</ul>")
                category = entry["category"]
                parts.append(ui(f"cat_{category}", tag="h4"))
                parts.append("<ul>")
            text = bi(texts={lang: html.escape(entry["text"][lang]) for lang in LANGS})
            commits = "".join(
                f' <a class="commit" href="{REPO_URL}/commit/{sha}">{sha}</a>' for sha in entry["commits"]
            )
            parts.append(f"<li>{text}{commits}</li>")
        parts.append("</ul>")
        parts.append("</article>")
        articles.append("\n".join(parts))
    return WHATS_NEW_TEMPLATE.format(
        title=ui("whats_new"),
        close=ui("close"),
        since=ui("whats_new_since", tag="p", cls="since-note"),
        releases="\n".join(articles),
    )


def render_page(titles: dict[str, str], content: str, version: str, whats_new: str) -> str:
    """Wrap ``content`` in the shared site skeleton.

    Parameters
    ----------
    titles : dict[str, str]
        ``<title>`` per language code, written as ``data-title-<lang>``
        attributes of ``<html>`` and swapped by ``js/boot.js``.
    content : str
        HTML placed inside ``<main>``, before the footer.
    version : str
        The site version, as ``<html data-version>`` and in the footer.
    whats_new : str
        The "What's new" dialog (``render_whats_new()``), after ``<main>``.

    Returns
    -------
    str
        The complete HTML document.
    """
    byline = bi(
        texts={lang: UI[lang]["by"] for lang in LANGS},
        tag="a",
        cls="byline",
        attrs={lang: f'href="{AUTHOR_URL.format(lang=lang)}"' for lang in LANGS},
    )
    return SHELL_TEMPLATE.format(
        title=html.escape(titles[LANGS[0]]),
        titles=" ".join(f'data-title-{lang}="{html.escape(titles[lang])}"' for lang in LANGS),
        byline=byline,
        top=ui("top"),
        theme=ui("theme"),
        about=bi(texts={lang: UI[lang]["about"] for lang in LANGS}, tag="a", attrs={lang: 'href="about.html"' for lang in LANGS}),
        content=content,
        credits=ui("credits", tag="p", urmc_page=URMC_PAGE, scale_pdf=SCALE_PDFS),
        generated=ui("generated", tag="p", repo=REPO_URL),
        analytics=ui("analytics", tag="p", umami=UMAMI_URL),
        version=version,
        version_label=ui("version", version=version),
        tour=ui("tour"),
        whats_new=whats_new,
    )


# Content of index.html inside the shared skeleton.
INDEX_TEMPLATE = """<header>
<h1>{h1}</h1>
{warning}
{intro}
{docs}
<p><button id="toggle-all" type="button" aria-expanded="false"><span class="when-closed">{show_all}</span><span class="when-open">{hide_all}</span></button></p>
</header>
<nav id="toc"><ol>
{toc}
</ol></nav>
{sections}"""


@click.command()
@click.option("--segments", "segments_path", type=click.Path(exists=True, dir_okay=False, path_type=Path), default=Path("segments.json"), show_default=True)
@click.option("--items", "items_path", type=click.Path(exists=True, dir_okay=False, path_type=Path), default=Path("site/bfcrs_items.json"), show_default=True, help="English item texts, verbatim from the scale PDF.")
@click.option("--items-fr", "items_fr_path", type=click.Path(exists=True, dir_okay=False, path_type=Path), default=Path("site/bfcrs_items_fr.json"), show_default=True, help="French translation of --items, same schema.")
@click.option("--data-dir", type=click.Path(exists=True, file_okay=False, path_type=Path), default=VIDEOS_DIR, show_default=True)
@click.option("--site-dir", type=click.Path(file_okay=False, path_type=Path), default=Path("site"), show_default=True)
@click.option("--pdf", "pdf_path", type=click.Path(exists=True, dir_okay=False, path_type=Path), default=DEFAULT_PDF, show_default=True, help="Local download of the URMC scale PDF, for the quote check.")
def main(segments_path: Path, items_path: Path, items_fr_path: Path, data_dir: Path, site_dir: Path, pdf_path: Path) -> None:
    """Cut the GIFs listed in SEGMENTS and write SITE_DIR/index.html."""
    # Checked first: a version bump without its release notes should fail fast,
    # before minutes of GIF cutting.
    version = VERSION_FILE.read_text().strip()
    releases = load_changelog(DOCS_DIR)
    newest = releases[0]["version"] if releases else None
    if newest != version:
        raise click.ClickException(f"{VERSION_FILE} says {version} but the newest release notes are for {newest}: write {DOCS_DIR}/changelog/{version}/changelog.md (or fix VERSION)")
    whats_new = render_whats_new(releases=releases)
    items = {"en": json.loads(items_path.read_text()), "fr": json.loads(items_fr_path.read_text())}
    # The two files are zipped item by item below, so they must list the same
    # items in the same order.
    numbers = {lang: [it["number"] for it in items[lang]] for lang in LANGS}
    if numbers["en"] != numbers["fr"]:
        raise ValueError(f"{items_path} and {items_fr_path} list different items: {numbers}")
    segments = {s["item"]: s for s in json.loads(segments_path.read_text())}
    gif_dir = site_dir / "gifs"
    gif_dir.mkdir(parents=True, exist_ok=True)

    wanted: set[str] = set()
    sections, toc = [], []
    for item_en, item_fr in zip(items["en"], items["fr"]):
        item = {"en": item_en, "fr": item_fr}
        number = item_en["number"]
        seg = segments.get(number, {"clips": [], "video_id": None})
        clips = []
        for clip in seg["clips"]:
            # One GIF per language when subtitles are burned in, else the
            # same file for every language: {"en": "item01_...gif", "fr": same}.
            gifs = {}
            for lang in LANGS:
                ass = overlay_ass(clip=clip, lang=lang)
                # Clips without speech get the same overlay in every
                # language, hence the same name: cut once, shared.
                name_lang = lang if clip.get("subtitles") else None
                name = gif_name(item=number, start=clip["start"], end=clip["end"], ass=ass, lang=name_lang)
                gifs[lang] = f"gifs/{name}"
                wanted.add(name)
                out = gif_dir / name
                if not out.exists():
                    logger.info(f"Cutting {name}")
                    cut_gif(video=find_video(data_dir=data_dir, video_id=seg["video_id"]), start=clip["start"], end=clip["end"], out=out, ass=ass)
                # width/height on <img> let the browser reserve the space
                # before the lazy GIF arrives, so opening an item or following
                # a table of contents link does not make the page jump while
                # images load.
                width, height = gif_size(path=out)
                if (width, height) != SUBTITLE_CANVAS:
                    logger.warning(f"{name} is {width}x{height}, the overlay was laid out for {SUBTITLE_CANVAS}")
            clips.append({**clip, "gifs": gifs, "width": width, "height": height})
        sections.append(render_item(item=item, clips=clips, video_id=seg["video_id"]))
        names = bi(texts={lang: html.escape(item[lang]["name"]) for lang in LANGS})
        toc.append(f'<li><a href="#item{number}">{names}</a></li>')

    # GIFs from a previous version of segments.json would otherwise pile up.
    for stale in gif_dir.glob("*.gif"):
        if stale.name not in wanted:
            logger.info(f"Removing stale {stale.name}")
            stale.unlink()

    content = INDEX_TEMPLATE.format(
        h1=ui("h1"),
        warning=ui("warning", tag="p", cls="warning", playlist=PLAYLIST_URL, scale=SCALE_PDFS),
        intro=ui("intro", tag="p", playlist=PLAYLIST_URL),
        docs=ui("docs", tag="p", scale=SCALE_PDFS, manual=MANUAL_PDF),
        show_all=ui("show_all"),
        hide_all=ui("hide_all"),
        toc="\n".join(toc),
        sections="\n".join(sections),
    )
    page = render_page(titles={lang: UI[lang]["title"] for lang in LANGS}, content=content, version=version, whats_new=whats_new)
    (site_dir / "index.html").write_text(page)
    about = bi(
        texts={
            lang: ABOUT[lang].format(
                urmc_page=URMC_PAGE, scale=SCALE_PDFS[lang], manual=MANUAL_PDF, references=REFERENCES.format(manual=MANUAL_PDF), author=AUTHOR_URL.format(lang=lang), repo=REPO_URL
            )
            for lang in LANGS
        },
        tag="div",
        cls="prose",
    )
    (site_dir / "about.html").write_text(render_page(titles={lang: UI[lang]["about_title"] for lang in LANGS}, content=about, version=version, whats_new=whats_new))
    # Fetched past every cache by js/update-check.js to notice a newer deploy.
    (site_dir / "app-version.js").write_text(f'// Generated by scripts/build_site.py from {VERSION_FILE}.\nwindow.__APP_VERSION__ = "{version}";\n')
    # The page claims the English item texts are verbatim quotes of the scale:
    # check it against the PDF on every build (see scripts/verify_quotes.py).
    errors = verify(page_path=site_dir / "index.html", pdf_path=pdf_path)
    if errors:
        raise click.ClickException("Quoted scale text differs from the PDF:\n" + "\n".join(errors))
    logger.info("Quoted scale text checked verbatim against the PDF")
    total_mb = sum(p.stat().st_size for p in gif_dir.glob("*.gif")) / 1e6
    logger.info(f"Wrote {site_dir / 'index.html'} with {len(wanted)} GIFs ({total_mb:.1f} MB)")


if __name__ == "__main__":
    main()
