"""Unit tests of the pure helpers of scripts/build_site.py (no video, no ffmpeg).

Written by Claude Code (Opus 5.5).
"""
import pytest

import build_site as bs

CLIP = {
    "start": 10.0,
    "end": 15.0,
    "subtitles": [
        {"start": 9.0, "end": 11.5, "who": "examiner", "en": "Hello there", "fr": "Bonjour"},
        {"start": 14.0, "end": 20.0, "who": "patient", "en": "Fine", "fr": "Bien"},
    ],
}


def test_bi_emits_one_element_per_language():
    assert bs.bi({"en": "Mutism", "fr": "Mutisme"}) == (
        '<span class="l-en" lang="en">Mutism</span><span class="l-fr" lang="fr">Mutisme</span>'
    )
    out = bs.bi({"en": "a", "fr": "b"}, tag="a", cls="x", attrs={"en": 'href="/en"', "fr": 'href="/fr"'})
    assert out == '<a class="l-en x" lang="en" href="/en">a</a><a class="l-fr x" lang="fr" href="/fr">b</a>'


def test_ui_has_every_key_in_every_language():
    assert set(bs.UI["en"]) == set(bs.UI["fr"])


def test_gif_name_follows_the_overlay():
    a = bs.gif_name(item=5, start=40.75, end=49.5, ass="x")
    assert a.startswith("item05_40.75-49.50.") and a.endswith(".gif")
    assert bs.gif_name(item=5, start=40.75, end=49.5, ass="x") == a
    # A changed subtitle line changes the name, so the GIF is cut again.
    assert bs.gif_name(item=5, start=40.75, end=49.5, ass="y") != a
    assert ".fr-" in bs.gif_name(item=5, start=40.75, end=49.5, ass="x", lang="fr")


def test_overlay_times_are_relative_and_clamped_to_the_clip():
    ass = bs.overlay_ass(clip=CLIP, lang="fr")
    dialogue = [line for line in ass.splitlines() if line.startswith("Dialogue: 0,")]
    # 9.0 is before the clip start (10.0): clamped to 0; 20.0 is after its end: clamped to 5.
    assert dialogue == [
        "Dialogue: 0,0:00:00.00,0:00:01.50,examiner,,0,0,0,,Bonjour",
        "Dialogue: 0,0:00:04.00,0:00:05.00,patient,,0,0,0,,Bien",
    ]
    assert ass.count("Dialogue: 1,") == len(bs.WATERMARKS)


def test_overlay_without_speech_is_shared_by_every_language():
    clip = {"start": 0.0, "end": 3.0}
    assert bs.overlay_ass(clip=clip, lang="en") == bs.overlay_ass(clip=clip, lang="fr")


@pytest.mark.parametrize("text", ["a {b}", "a \\N b"])
def test_overlay_refuses_ass_override_syntax(text):
    clip = {"start": 0.0, "end": 3.0, "subtitles": [{"start": 0, "end": 1, "who": "patient", "en": text, "fr": text}]}
    with pytest.raises(ValueError, match="braces or backslashes"):
        bs.overlay_ass(clip=clip, lang="en")


def test_overlay_refuses_an_unknown_speaker():
    clip = {"start": 0.0, "end": 3.0, "subtitles": [{"start": 0, "end": 1, "who": "nurse", "en": "a", "fr": "a"}]}
    with pytest.raises(ValueError, match="Unknown speaker"):
        bs.overlay_ass(clip=clip, lang="en")


def test_ui_resolves_a_dict_field_per_language():
    """A dict field gives each language its own value, e.g. the scale PDF URL."""
    out = bs.ui("docs", scale={"en": "EN_SCALE", "fr": "FR_SCALE"}, manual="MANUAL")
    en, fr = out.split('<span class="l-fr"')
    assert 'href="EN_SCALE"' in en and 'href="FR_SCALE"' not in en
    assert 'href="FR_SCALE"' in fr and 'href="EN_SCALE"' not in fr
    assert out.count('href="MANUAL"') == 2


def test_scale_pdf_per_language():
    """The French page links the French translation, the English page the URMC original."""
    assert set(bs.SCALE_PDFS) == set(bs.LANGS)
    assert bs.SCALE_PDFS["en"] == bs.SCALE_PDF
    assert bs.SCALE_PDFS["fr"] == bs.SCALE_PDF_FR
    assert bs.SCALE_PDF_FR != bs.SCALE_PDF
