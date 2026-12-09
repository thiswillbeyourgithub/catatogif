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
  with its GIFs and a nested ``<details>`` block quoting the original scale
  text.
- ``site/about.html``: purpose, sources, method and accuracy notes. Both
  pages share the same skeleton (``SHELL_TEMPLATE``: head, CSS, top bar with
  the language selector, the theme button and back to top, footer).

The page is bilingual (English/French): every piece of text (and every
subtitled GIF, as an ``<img>`` per language) is emitted once per language, wrapped in an element with
``class="l-en" lang="en"`` or ``class="l-fr" lang="fr"``, and one CSS rule
hides the language that does not match ``<html data-lang="...">``. A small
inline script sets ``data-lang`` (saved choice in localStorage, else the
browser language) and the selector in the top bar changes it. Without JavaScript the
page simply stays in English.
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
# URMC YouTube playlist of the training videos, linked from the warning at
# the top of the page as the reference to check against.
PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLDIWX3558_y9P1hTkbqnofVMGlnW1JjyI"
# Author website, it has one home page per language.
AUTHOR_URL = "https://olicorne.org/{lang}"
# Source code of this site (scripts, segments.json, page template), linked
# from the footer and the about page so visitors can check how it is made.
REPO_URL = "https://github.com/thiswillbeyourgithub/catatogif"
# Analytics software of the online site (loaded by site-config.js, see
# scripts/site_config.py), named in the footer so visitors know about it.
UMAMI_URL = "https://github.com/umami-software/umami"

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
        "generated": "Open source page generated with Claude Code: <a href=\"{repo}\">source code on GitHub</a> (AGPL v3).",
        "analytics": "Cookieless audience measurement by a self-hosted <a href=\"{umami}\">umami</a> instance.",
    },
    "fr": {
        "title": "CatatoGIF : échelle de catatonie de Bush-Francis",
        "h1": "L'échelle de catatonie de Bush-Francis en GIF",
        "warning": "<strong>Aide-mémoire uniquement.</strong> Cette page s'adresse aux personnes qui connaissent déjà la BFCRS et ont regardé les vidéos de formation en entier. Elle n'est ni certifiée ni relue par des pairs. En cas de doute, reportez-vous à la <a href=\"{playlist}\">playlist YouTube</a> originale ou au <a href=\"{scale}\">PDF de l'échelle</a>.",
        "intro": "De courtes boucles pour chacun des 23 items de la BFCRS, extraites des <a href=\"{playlist}\">vidéos de formation de l'Université de Rochester</a>. Cliquez sur un item pour l'ouvrir. Sous-titres : examinateur en jaune, patient en blanc. Sous chaque GIF : la cotation illustrée et un résumé du carton explicatif de la vidéo.",
        "docs": "Échelle complète (en anglais) : <a href=\"{scale}\">BFCRS (PDF)</a>, <a href=\"{manual}\">manuel de formation (PDF)</a>.",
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
        "credits": "Vidéos, cartons et échelle : département de psychiatrie de l'URMC (<a href=\"{urmc_page}\">ressources de formation BFCRS</a>, <a href=\"{scale_pdf}\">PDF de l'échelle</a>), vidéos de Josh Wortzel et Mark Oldham. Les vidéos originales, en anglais, ont le son et tout le contexte. Traductions françaises non officielles. Page non officielle et non commerciale, sans lien avec l'URMC ni approuvée par elle.",
        "generated": "Page open source générée avec Claude Code : <a href=\"{repo}\">code source sur GitHub</a> (AGPL v3).",
        "analytics": "Mesure d'audience sans cookie par une instance auto-hébergée d'<a href=\"{umami}\">umami</a>.",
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
<p>A script found the demonstrations between the explanation cards of each video, and Claude Sonnet picked the most telling few seconds (up to 12) of each from contact sheets and transcripts. The dialogue was transcribed with faster-whisper, cleaned up and translated with Claude Code (narrator voice-over removed, speakers identified), then burned into the GIFs with ffmpeg and gifski. Scripts and site were written with Claude Code.</p>
<h2>Accuracy</h2>
<p>The English item texts are verbatim quotes of the URMC scale PDF: every build checks them against the PDF text, punctuation included. The captions under the GIFs summarize the video cards and the subtitles transcribe the dialogue; neither is covered by that check. The French texts are unofficial translations made with Claude Code.</p>
<h2>Disclaimer</h2>
<p>For teaching only. Not medical advice, and no substitute for the full scale, the training manual or a clinical examination.</p>
<h2>Copyright</h2>
<p>This is an unofficial, non-commercial page, not affiliated with or endorsed by URMC. The copyright of the videos, cards, scale and manual stays with their owners. The GIFs are short, low resolution, silent excerpts that each link to the full original video. If you hold rights on any of this material and want it changed or removed, contact the author through <a href="{author}">olicorne.org</a> and it will be taken down promptly.</p>
<h2>Source code</h2>
<p>The site is open source: the scripts that cut the GIFs and build the pages, the hand-picked clips with their captions and subtitles, and the quote check are on <a href="{repo}">GitHub</a>, under the GNU AGPL v3. That license covers the code only, not the URMC material. Corrections and suggestions are welcome as issues.</p>
<h2>Author</h2>
<p>Made by <a href="{author}">Olivier Cornelis</a>.</p>""",
    "fr": """<h1>À propos</h1>
<p>Un aide-mémoire visuel des 23 items de l'échelle de catatonie de Bush-Francis (BFCRS), extrait des vidéos de formation (patients standardisés) du département de psychiatrie de l'University of Rochester Medical Center (URMC). Chaque GIF renvoie à son moment dans la vidéo originale, avec le son et tout le contexte.</p>
<h2>Sources</h2>
<p>Les vidéos, les cartons et le texte de l'échelle appartiennent à l'URMC (<a href="{urmc_page}">ressources de formation BFCRS</a>). Voir aussi l'<a href="{scale}">échelle</a> et le <a href="{manual}">manuel de formation</a> (PDF en anglais, sur le site de l'URMC).</p>
<h2>Références</h2>
<p>Merci de citer les travaux originaux plutôt que cette page :</p>
{references}
<h2>Méthode</h2>
<p>Un script a repéré les démonstrations entre les cartons explicatifs de chaque vidéo, puis Claude Sonnet a choisi les quelques secondes (12 au plus) les plus parlantes de chacune à partir de planches de vignettes et des transcriptions. Les dialogues ont été transcrits avec faster-whisper, nettoyés et traduits avec Claude Code (voix off du narrateur retirée, interlocuteurs identifiés), puis incrustés dans les GIF avec ffmpeg et gifski. Les scripts et le site ont été écrits avec Claude Code.</p>
<h2>Fiabilité</h2>
<p>Les textes anglais des items sont des citations exactes du PDF de l'échelle de l'URMC : chaque génération du site les compare au texte du PDF, ponctuation comprise. Les légendes sous les GIF résument les cartons des vidéos et les sous-titres transcrivent les dialogues ; ni les unes ni les autres ne sont couverts par cette vérification. Les textes français sont des traductions non officielles faites avec Claude Code.</p>
<h2>Avertissement</h2>
<p>À visée pédagogique uniquement. Pas un avis médical, et ne remplace ni l'échelle complète, ni le manuel de formation, ni un examen clinique.</p>
<h2>Droits d'auteur</h2>
<p>Cette page est non officielle et non commerciale, sans lien avec l'URMC ni approuvée par elle. Les droits d'auteur des vidéos, des cartons, de l'échelle et du manuel restent à leurs propriétaires. Les GIF sont de courts extraits muets en basse résolution, chacun renvoyant à la vidéo originale complète. Si vous détenez des droits sur ce contenu et souhaitez une modification ou un retrait, contactez l'auteur via <a href="{author}">olicorne.org</a> et il sera retiré rapidement.</p>
<h2>Code source</h2>
<p>Le site est open source : les scripts qui découpent les GIF et génèrent les pages, les extraits choisis à la main avec leurs légendes et sous-titres, et la vérification des citations sont sur <a href="{repo}">GitHub</a>, sous licence GNU AGPL v3. Cette licence couvre uniquement le code, pas le matériel de l'URMC. Les corrections et suggestions sont bienvenues sous forme d'issues.</p>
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
    """Bilingual interface string ``UI[lang][key]``, formatted with ``fields``."""
    return bi(texts={lang: UI[lang][key].format(**fields) for lang in LANGS}, tag=tag, cls=cls)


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
    # (loading="lazy" images in closed <details> are not rendered). The scale
    # text keeps its own nested ``details.text`` inside.
    return f"""<section id="item{number}">
<details class="item">
<summary><h2><span class="num">{number}.</span> {name}</h2></summary>
<details class="text">
<summary>{ui("item_text")}</summary>
{chr(10).join(quotes)}
</details>
<div class="gifs">
{chr(10).join(figures)}
</div>
</details>
</section>"""


# Skeleton shared by every page of the site (index.html, about.html): head
# with the language script and the CSS, top bar, footer. Only ``{content}``
# and the titles differ between pages. Filled with ``str.format``, hence the
# doubled braces in the script and CSS.
SHELL_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<script>
// Language switch. This runs in <head>, before the body is parsed, so that
// data-lang is already set when the page is first painted (no flash of the
// other language). The CSS rule on .l-en/.l-fr does the actual hiding.
const TITLES = {titles_json};
function setLang(lang) {{
  const root = document.documentElement;
  root.dataset.lang = lang;
  root.lang = lang;
  document.title = TITLES[lang];
  // alt attributes cannot be hidden by CSS, so they are swapped here.
  for (const img of document.querySelectorAll("img[data-alt-" + lang + "]")) {{
    img.alt = img.getAttribute("data-alt-" + lang);
  }}
  // Keep the top bar selector in sync (it does not exist yet on the first
  // call from <head>, the DOMContentLoaded call below covers that).
  const select = document.getElementById("lang-select");
  if (select) select.value = lang;
  // localStorage throws in some private browsing modes: the choice is then
  // simply not remembered.
  try {{ localStorage.setItem("lang", lang); }} catch (err) {{}}
}}
let savedLang = null;
try {{ savedLang = localStorage.getItem("lang"); }} catch (err) {{}}
const initialLang = savedLang || ((navigator.language || "").toLowerCase().startsWith("fr") ? "fr" : "en");
setLang(initialLang);
// The images and the selector do not exist yet at this point: sync them once parsed.
document.addEventListener("DOMContentLoaded", () => setLang(document.documentElement.dataset.lang));

// Day / night theme: sets data-theme on <html>, which the CSS reads. Same
// logic as theme.js in the author's psymap site. It also runs in <head> so
// the first paint already has the right colours. A saved choice wins,
// otherwise the system preference, followed live (automatic night mode)
// until the visitor clicks the button.
const THEME_KEY = "catatogif.theme";
function storedTheme() {{
  try {{
    const v = localStorage.getItem(THEME_KEY);
    return v === "light" || v === "dark" ? v : null;
  }} catch (err) {{ return null; }}
}}
const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");
function applyTheme(theme) {{ document.documentElement.dataset.theme = theme; }}
applyTheme(storedTheme() || (darkQuery.matches ? "dark" : "light"));
darkQuery.addEventListener("change", () => {{ if (!storedTheme()) applyTheme(darkQuery.matches ? "dark" : "light"); }});
function toggleTheme() {{
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  try {{ localStorage.setItem(THEME_KEY, next); }} catch (err) {{}}
  applyTheme(next);
}}
</script>
<style>
/* Atkinson Hyperlegible Next (Braille Institute, SIL OFL 1.1, see
   vendor/atkinson-hyperlegible-next/OFL.txt), the font of the author's psymap
   site, vendored so the site makes no third-party request. Variable woff2
   subsets (weights 200-800); a glyph outside both ranges falls back to the
   system font. The files live in site/vendor/ and are committed as is: the
   build does not touch them. */
@font-face {{ font-family: "Atkinson Hyperlegible Next"; font-style: normal; font-weight: 200 800; font-display: swap; src: url(vendor/atkinson-hyperlegible-next/latin-normal.woff2) format("woff2"); unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD; }}
@font-face {{ font-family: "Atkinson Hyperlegible Next"; font-style: normal; font-weight: 200 800; font-display: swap; src: url(vendor/atkinson-hyperlegible-next/latin-ext-normal.woff2) format("woff2"); unicode-range: U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+0304, U+0308, U+0329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF; }}
/* Purple theme of olicorne.org (its "notice--purple" box): indigo #4b0082
   on a #ede6f3 tint. Indigo is unreadable on a dark background, so the night
   theme uses a lighter purple of the same hue (contrast about 7:1 on --bg).
   Day tokens in :root, night ones under data-theme="dark", set by the theme
   script in <head> (without JavaScript the page stays in day mode).
   --line is the colour of separators and button borders (fg at 15 %). */
:root {{ color-scheme: light; --fg: #1d1d1f; --bg: #fafafa; --muted: #666; --card: #fff; --accent: #4b0082; --tint: #ede6f3; --line: color-mix(in srgb, var(--fg) 15%, transparent); --bar-h: 3.2rem; }}
:root[data-theme="dark"] {{ color-scheme: dark; --fg: #e8e8e8; --bg: #161618; --muted: #9a9a9a; --card: #222226; --accent: #b794e6; --tint: #2a2036; }}
/* Show only the active language. Without JavaScript data-lang is unset, so English shows. */
:root:not([data-lang="fr"]) .l-fr, :root[data-lang="fr"] .l-en {{ display: none; }}
/* In-page links (table of contents) must not land under the sticky top bar. */
html {{ scroll-padding-top: var(--bar-h); }}
body {{ font-family: "Atkinson Hyperlegible Next", system-ui, sans-serif; color: var(--fg); background: var(--bg); margin: 0; line-height: 1.45; }}
a {{ color: var(--accent); }}
/* Top bar: full width and sticky, with a fixed height so that other sticky
   elements can be placed right below it with top: var(--bar-h). */
/* Same look as the top bar of the author's psymap site, but sticky: here it
   is the only place holding the back-to-top button. */
#topbar {{ position: sticky; top: 0; z-index: 10; height: var(--bar-h); box-sizing: border-box; display: flex; align-items: center; gap: .5rem; padding: 0 .75rem; background: var(--card); border-bottom: 1px solid var(--line); }}
/* Brand name over the author line, stacked so it fits on a phone. min-width
   lets this column shrink (ellipsis) rather than push the buttons off screen. */
.brand {{ display: flex; flex-direction: column; line-height: 1.1; min-width: 0; }}
.brand .home {{ font-weight: 800; font-size: 1.15rem; letter-spacing: .01em; color: var(--accent); text-decoration: none; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.brand .byline {{ font-size: .78rem; margin-top: .1rem; color: var(--muted); white-space: nowrap; }}
#topbar nav {{ margin-left: auto; display: flex; align-items: center; gap: .4rem; flex: none; }}
#topbar nav > a {{ font-size: .9rem; padding: .3rem; white-space: nowrap; }}
/* Square buttons with a thin border; the language selector gets the same
   frame and height so the row looks even. */
#topbar select, .icon-btn {{ height: 2.2rem; border: 1px solid var(--line); border-radius: .5rem; background: none; color: var(--fg); cursor: pointer; }}
#topbar select {{ font: inherit; font-size: .9rem; padding: 0 .3rem; background: var(--card); }}
.icon-btn {{ display: inline-grid; place-items: center; width: 2.2rem; padding: 0; }}
.icon-btn svg {{ width: 1.15rem; height: 1.15rem; }}
/* The theme button shows the theme a click gives: moon by day, sun at night. */
:root:not([data-theme="dark"]) .theme-sun, :root[data-theme="dark"] .theme-moon {{ display: none; }}
/* Pill style of the show-all button. */
#toggle-all {{ font: inherit; font-size: .9rem; color: var(--accent); background: var(--card); border: 1px solid var(--accent); border-radius: 999px; padding: .25rem .6rem; cursor: pointer; }}
/* The "show all" button label follows the state of the <html> all-open class. */
:root.all-open .when-closed, :root:not(.all-open) .when-open {{ display: none; }}
.sr-only {{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }}
main {{ max-width: 1200px; margin: 0 auto; padding: 1rem 1.5rem 4rem; }}
/* Running text (index header, about page, footer) sits in a centered
   column of readable width, while the table of contents and the GIF grids use
   the full width of <main>. Capping only the paragraphs left them stuck to the
   left edge of the 1200 px column on a wide screen. */
header, .prose, footer {{ max-width: 75ch; margin-left: auto; margin-right: auto; }}
header p {{ color: var(--muted); }}
/* Admonition box at the top of the page, styled like the notices of olicorne.org. */
header p.warning {{ color: var(--fg); padding: .6rem 1rem; border-left: 4px solid var(--accent); background: var(--tint); border-radius: 4px; }}
nav ol {{ columns: 3 14rem; padding-left: 1.5rem; }}
section {{ border-top: 1px solid var(--line); }}
nav + section {{ margin-top: 1.5rem; }}
h2 {{ margin: .5rem 0; }}
summary {{ cursor: pointer; }}
/* Item name, summary of the collapsible item. It stays visible right under
   the top bar while scrolling through an open item; sticky is bounded by the
   parent <details>, so the next item name pushes it away. The background
   hides what scrolls under. The default disclosure marker would sit on its
   own line above the <h2>, so it is replaced by a ::before arrow. */
details.item > summary {{ position: sticky; top: var(--bar-h); z-index: 1; display: flex; align-items: baseline; gap: .5rem; list-style: none; padding: .4rem 0; background: var(--bg); }}
details.item > summary::-webkit-details-marker {{ display: none; }}
/* Right-pointing triangle when closed, down-pointing when open. Swapping the
   character is used instead of rotating it, since a rotate() transform
   rendered as a left-pointing arrow once the summary got stuck. */
details.item > summary::before {{ content: "\\25B8"; color: var(--accent); }}
details.item[open] > summary::before {{ content: "\\25BE"; }}
details.item > summary h2 {{ margin: 0; }}
details.item[open] {{ padding-bottom: 1.5rem; }}
.num {{ color: var(--muted); }}
details.text {{ margin: .25rem 0 1rem; }}
details.text > summary {{ color: var(--accent); font-size: .9rem; }}
blockquote {{ margin: .5rem 0; padding: .5rem 1rem; border-left: 3px solid var(--accent); background: var(--tint); }}
.anchors {{ list-style: none; padding-left: 0; margin: .5rem 0 0; }}
.gifs {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 340px), 1fr)); gap: 1rem; }}
figure {{ margin: 0; background: var(--card); border-radius: 6px; overflow: hidden; }}
figure img {{ display: block; width: 100%; height: auto; }}
figcaption {{ padding: .5rem .75rem .75rem; font-size: .85rem; }}
.score {{ font-weight: 600; white-space: nowrap; }}
.src {{ font-size: .75rem; }}
.none {{ color: var(--muted); font-style: italic; }}
footer {{ margin-top: 3rem; color: var(--muted); font-size: .85rem; }}
</style>
<!-- Optional umami analytics loader, generated by scripts/site_config.py
     at deploy time (absent when serving site/ locally: harmless 404). -->
<script defer src="site-config.js"></script>
</head>
<body>
<div id="topbar">
<div class="brand"><a class="home" href="index.html">CatatoGIF</a>{byline}</div>
<nav>
{about}
<!-- autocomplete=off stops Firefox from restoring a stale selection on reload.
     Short labels keep the bar on one line on a 360 px phone. -->
<select id="lang-select" aria-label="Language / Langue" autocomplete="off" onchange="setLang(this.value)">
<option value="en">EN</option>
<option value="fr">FR</option>
</select>
<button class="icon-btn" type="button" onclick="toggleTheme()"><span class="sr-only">{theme}</span>
<svg class="theme-sun" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>
<svg class="theme-moon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1111.2 3a7 7 0 009.8 9.8z"/></svg>
</button>
<button class="icon-btn" id="totop" type="button" onclick="window.scrollTo({{top: 0, behavior: 'smooth'}})"><span class="sr-only">{top}</span>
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
</footer>
</main>
</body>
</html>
"""


def render_page(titles: dict[str, str], content: str) -> str:
    """Wrap ``content`` in the shared site skeleton.

    Parameters
    ----------
    titles : dict[str, str]
        ``<title>`` per language code, swapped by the language script.
    content : str
        HTML placed inside ``<main>``, before the footer.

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
        title=titles[LANGS[0]],
        titles_json=json.dumps(titles, ensure_ascii=False),
        byline=byline,
        top=ui("top"),
        theme=ui("theme"),
        about=bi(texts={lang: UI[lang]["about"] for lang in LANGS}, tag="a", attrs={lang: 'href="about.html"' for lang in LANGS}),
        content=content,
        credits=ui("credits", tag="p", urmc_page=URMC_PAGE, scale_pdf=SCALE_PDF),
        generated=ui("generated", tag="p", repo=REPO_URL),
        analytics=ui("analytics", tag="p", umami=UMAMI_URL),
    )


# Content of index.html inside the shared skeleton.
INDEX_TEMPLATE = """<header>
<h1>{h1}</h1>
{warning}
{intro}
{docs}
<p><button id="toggle-all" type="button" aria-expanded="false" onclick="toggleAll(this)"><span class="when-closed">{show_all}</span><span class="when-open">{hide_all}</span></button></p>
<script>
// Open or close every item at once. The state lives in a class on <html> so
// that CSS can pick the matching button label (the label spans nest the
// per-language spans, so both mechanisms combine).
function toggleAll(button) {{
  const open = document.documentElement.classList.toggle("all-open");
  button.setAttribute("aria-expanded", open);
  for (const details of document.querySelectorAll("details.item")) details.open = open;
}}
// A link to a closed item (table of contents, or a URL ending in #item5)
// would land on a lone item name: open the item first. The click handler
// runs before the browser scrolls, so it scrolls to the opened item; the
// hashchange and load handlers cover back/forward and shared links.
function openItem(hash) {{
  const section = hash && document.getElementById(hash.slice(1));
  const details = section && section.querySelector("details.item");
  if (details) details.open = true;
}}
document.addEventListener("click", (event) => {{
  const link = event.target.closest('a[href^="#"]');
  if (link) openItem(link.getAttribute("href"));
}});
window.addEventListener("hashchange", () => openItem(location.hash));
document.addEventListener("DOMContentLoaded", () => {{
  if (location.hash) {{
    openItem(location.hash);
    document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }}
}});
</script>
</header>
<nav><ol>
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
        warning=ui("warning", tag="p", cls="warning", playlist=PLAYLIST_URL, scale=SCALE_PDF),
        intro=ui("intro", tag="p", playlist=PLAYLIST_URL),
        docs=ui("docs", tag="p", scale=SCALE_PDF, manual=MANUAL_PDF),
        show_all=ui("show_all"),
        hide_all=ui("hide_all"),
        toc="\n".join(toc),
        sections="\n".join(sections),
    )
    page = render_page(titles={lang: UI[lang]["title"] for lang in LANGS}, content=content)
    (site_dir / "index.html").write_text(page)
    about = bi(
        texts={
            lang: ABOUT[lang].format(
                urmc_page=URMC_PAGE, scale=SCALE_PDF, manual=MANUAL_PDF, references=REFERENCES.format(manual=MANUAL_PDF), author=AUTHOR_URL.format(lang=lang), repo=REPO_URL
            )
            for lang in LANGS
        },
        tag="div",
        cls="prose",
    )
    (site_dir / "about.html").write_text(render_page(titles={lang: UI[lang]["about_title"] for lang in LANGS}, content=about))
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
