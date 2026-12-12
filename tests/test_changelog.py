"""Tests of the release notes: scripts/changelog.py parsing and the "What's new" dialog
rendered by scripts/build_site.py.

Written by Claude Code (Opus 5.5).
"""
from pathlib import Path

import pytest

from build_site import DOCS_DIR, VERSION_FILE, render_whats_new
from changelog import load_changelog, parse_changelog

ROOT = Path(__file__).resolve().parent.parent

NOTES = """# 1.1.0 (2026-12-20)

## Added
- New <thing> (abc1234)
  fr: Nouvelle <chose> (abc1234)
- Second
  fr: Deuxième

## Fixed
- A fix
  fr: Une correction
"""


def test_parse_strips_commits_from_both_languages():
    release = parse_changelog(NOTES, "test")
    first = release["entries"][0]
    assert release["version"] == "1.1.0" and release["date"] == "2026-12-20"
    assert first["text"] == {"en": "New <thing>", "fr": "Nouvelle <chose>"}
    assert first["commits"] == ["abc1234"]


@pytest.mark.parametrize(
    "text, message",
    [
        ("# 1.0.0 (2026-12-12)\n\n## Added\n- No French\n", "no 'fr:' line"),
        ("# 1.0.0 (2026-12-12)\n\n## Misc\n- x\n  fr: x\n", "unknown category"),
        ("## Added\n- x\n  fr: x\n", "no '# <version>"),
    ],
)
def test_parse_refuses_incomplete_notes(text, message):
    with pytest.raises(ValueError, match=message):
        parse_changelog(text, "test")


def test_dialog_groups_by_category_escapes_and_links_commits():
    dialog = render_whats_new(releases=[parse_changelog(NOTES, "test")])
    # One heading per category and language (an <h4 class="l-en"> and an l-fr), in
    # the authored order.
    assert dialog.count("<ul>") == 2 and dialog.count("<h4 ") == 4
    assert dialog.index(">New<") < dialog.index(">Fixed<")
    assert "New &lt;thing&gt;" in dialog and "<thing>" not in dialog
    assert '/commit/abc1234">abc1234</a>' in dialog
    assert '<article class="release" data-version="1.1.0">' in dialog


def test_version_has_release_notes():
    # The build refuses otherwise; checked here too so a bump fails before pushing.
    version = (ROOT / VERSION_FILE).read_text().strip()
    assert load_changelog(ROOT / DOCS_DIR)[0]["version"] == version
