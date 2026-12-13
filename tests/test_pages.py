"""Invariants of the generated pages (site/*.html, committed).

The Content-Security-Policy of the site forbids inline code, so a page with an inline
<script>, an inline <style> or an on* handler attribute would break silently in
production while working under `python -m http.server`. And every local file a page
points to must be in site/, since site/ is what deploy.sh sends.

Written by Claude Code (Opus 5.5).
"""
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parent.parent / "site"
PAGES = sorted(SITE.glob("*.html"))
# Served next to site/ by deploy.sh (generated from .env), never present in the repo.
GENERATED = {"app-config.js"}


class Collect(HTMLParser):
    """Gather inline code and local references of one page."""

    def __init__(self):
        super().__init__()
        self.handlers, self.inline, self.refs = [], [], []
        self._open = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.handlers += [f"<{tag} {k}>" for k in a if k.startswith("on")]
        if "style" in a:
            self.inline.append(f"<{tag} style>")
        if tag == "style" or (tag == "script" and "src" not in a):
            self._open = tag
        for key in ("src", "href"):
            value = a.get(key)
            if value and not re.match(r"^(https?:|mailto:|#|data:)", value):
                self.refs.append(value)

    def handle_data(self, data):
        if self._open and data.strip():
            self.inline.append(f"<{self._open}> with content")

    def handle_endtag(self, tag):
        self._open = None


def parse(page):
    c = Collect()
    c.feed(page.read_text())
    return c


def test_pages_exist():
    assert {p.name for p in PAGES} >= {"index.html", "about.html"}


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_no_inline_code(page):
    c = parse(page)
    assert c.handlers == []
    assert c.inline == []


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_local_references_exist(page):
    missing = []
    for ref in parse(page).refs:
        path = ref.split("#")[0].split("?")[0]
        if path and path not in GENERATED and not (SITE / path).is_file():
            missing.append(ref)
    assert missing == []


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_optional_marks_have_a_value(page):
    # js/error-banner.js skips an element whose dataset.optional is truthy: a bare
    # `data-optional` is "" (falsy), and the missing app-config.js of a local server
    # then showed a red banner.
    text = page.read_text()
    assert "data-optional" in text
    assert re.findall(r'data-optional(?!="1")', text) == []


def test_manifest_icons_exist():
    """Every icon of manifest.webmanifest is in site/, with the size it claims."""
    import json
    import struct

    manifest = json.loads((SITE / "manifest.webmanifest").read_text())
    for icon in manifest["icons"]:
        path = SITE / icon["src"]
        assert path.is_file(), icon["src"]
        if icon["type"] == "image/png":
            width, height = struct.unpack(">II", path.read_bytes()[16:24])
            assert f"{width}x{height}" == icon["sizes"], icon["src"]
