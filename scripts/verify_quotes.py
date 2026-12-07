# /// script
# requires-python = ">=3.10"
# dependencies = ["click", "loguru"]
# ///
"""Check that the scale text quoted on the web page is exactly the URMC PDF text.

The page claims to quote each BFCRS item verbatim, so this script verifies the
claim end to end, on what a visitor actually reads: it parses the English
item name, definition and score anchors out of the generated
``site/index.html`` and looks for them in the PDF.

It is deliberately independent of ``scripts/extract_bfcrs_items.py`` (which
produced the quoted text): that script reads ``pdftotext -layout`` and splits
the two columns at a fixed character position, while this one reads plain
``pdftotext`` output, where poppler itself orders the text column by column.
A bug in the column splitting would therefore not be reproduced here.

For each item the page content is rebuilt into the form it has in the PDF,
for example for item 7::

    7. Echopraxia/Echolalia (video)
    Mimicking of examiner's movements/ speech.
    0= Absent
    1= Occasional
    ...

and must be found as one contiguous block in the PDF text, where any run of
whitespace (including the PDF line breaks) matches any run of whitespace, but
every other character, punctuation included, must be identical. Then the line
right after the block must be blank, the end of the text, or the next item
header: otherwise the page dropped the tail of the item (a missing score
anchor, or a wrapped line). Finally the page must contain items 1 to 23 once
each, so no item can be missing or invented.

Exits with status 1 and lists the mismatches if anything differs.
``scripts/build_site.py`` also calls ``verify`` after writing the page.
"""
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

import click
from loguru import logger

ITEM_HEADER_RE = re.compile(r"^\d+\.\s+.+\(video\)\s*$")

# Local download of the URMC scale PDF (ref/ is gitignored: the PDF is not
# redistributed, download it from the SCALE_PDF link of build_site.py).
DEFAULT_PDF = Path("ref/BFCRS-with-Manual-links.pdf")


class QuoteParser(HTMLParser):
    """Collect the English name, definition and anchors of every item section.

    It relies on the page structure written by ``scripts/build_site.py``::

        <section id="item7">
          <h2>... <span class="l-en">Echopraxia/Echolalia</span> ...</h2>
          <blockquote class="l-en"> <p>definition</p> <ul><li><b>0</b> = Absent</li>...</ul> </blockquote>

    and fills ``self.items``: ``{7: {"name": str, "definition": str,
    "scores": [(0, "Absent"), ...]}}``.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: dict[int, dict] = {}
        self.current: int | None = None
        # Stack of the open tags with their classes, to know where we are.
        self.stack: list[tuple[str, str]] = []
        self.text: list[str] = []

    def _inside(self, tag: str, cls: str | None = None) -> bool:
        return any(t == tag and (cls is None or cls in c.split()) for t, c in self.stack)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "section" and (attributes.get("id") or "").startswith("item"):
            self.current = int(attributes["id"].removeprefix("item"))
            if self.current in self.items:
                raise ValueError(f"Item {self.current} appears twice on the page")
            self.items[self.current] = {"name": "", "definition": "", "scores": []}
        self.stack.append((tag, attributes.get("class") or ""))
        if tag in ("span", "p", "li"):
            self.text = []

    def handle_endtag(self, tag: str) -> None:
        if self.current is not None:
            item = self.items[self.current]
            text = "".join(self.text).strip()
            if tag == "span" and self._inside("h2") and self.stack[-1] == ("span", "l-en"):
                item["name"] = text
            elif tag == "p" and self._inside("blockquote", "l-en"):
                item["definition"] = text
            elif tag == "li" and self._inside("blockquote", "l-en"):
                score, _, anchor = text.partition("=")
                item["scores"].append((int(score), anchor.strip()))
        if tag == "section":
            self.current = None
        # Pop up to and including the matching tag (void elements such as
        # <img> have no end tag and are dropped here too).
        while self.stack:
            if self.stack.pop()[0] == tag:
                break

    def handle_data(self, data: str) -> None:
        self.text.append(data)


def expected_block(number: int, item: dict) -> str:
    """Rebuild the PDF form of one item from what the page shows.

    Parameters
    ----------
    number : int
        Item number.
    item : dict
        Entry of ``QuoteParser.items``.

    Returns
    -------
    str
        Lines separated by newlines, e.g. ``"3. Mutism (video)\\nVerbally ...\\n0= Absent\\n..."``.
    """
    lines = [f"{number}. {item['name']} (video)", item["definition"]]
    lines += [f"{score}= {anchor}" for score, anchor in item["scores"]]
    return "\n".join(lines)


def block_regex(block: str) -> re.Pattern:
    """Regex matching ``block`` literally except that whitespace runs match any whitespace run."""
    tokens = block.split()
    return re.compile(r"\s+".join(re.escape(t) for t in tokens))


def check_item(number: int, item: dict, pdf_text: str) -> str | None:
    """Return an error message if ``item`` is not a complete verbatim block of ``pdf_text``."""
    if not item["name"] or not item["definition"] or not item["scores"]:
        return f"item {number}: name, definition or anchors not found on the page: {item}"
    matches = list(block_regex(expected_block(number=number, item=item)).finditer(pdf_text))
    if len(matches) != 1:
        return f"item {number}: page text found {len(matches)} times in the PDF instead of once:\n{expected_block(number=number, item=item)}"
    # The block must end at a line end, and the next line must not belong to
    # the same item (blank, end of text, or the next item header).
    rest = pdf_text[matches[0].end():]
    current_line_tail, _, after = rest.partition("\n")
    next_line = after.split("\n", 1)[0]
    if current_line_tail.strip():
        return f"item {number}: the page cuts a PDF line short, the PDF continues with {current_line_tail!r}"
    if next_line.strip() and not ITEM_HEADER_RE.match(next_line):
        return f"item {number}: the PDF item continues after the quoted text with {next_line!r}"
    return None


def verify(page_path: Path, pdf_path: Path) -> list[str]:
    """Return the list of mismatches between the page quotes and the PDF (empty if all good).

    Parameters
    ----------
    page_path : Path
        Generated ``index.html``.
    pdf_path : Path
        URMC one-page scale PDF.

    Returns
    -------
    list[str]
        Human readable error messages.
    """
    pdf_text = subprocess.run(["pdftotext", str(pdf_path), "-"], capture_output=True, text=True, check=True).stdout
    parser = QuoteParser()
    parser.feed(page_path.read_text())
    errors = []
    if sorted(parser.items) != list(range(1, 24)):
        errors.append(f"the page has items {sorted(parser.items)} instead of 1 to 23")
    for number, item in sorted(parser.items.items()):
        error = check_item(number=number, item=item, pdf_text=pdf_text)
        if error:
            errors.append(error)
    return errors


@click.command()
@click.option("--page", "page_path", type=click.Path(exists=True, dir_okay=False, path_type=Path), default=Path("site/index.html"), show_default=True)
@click.option("--pdf", "pdf_path", type=click.Path(exists=True, dir_okay=False, path_type=Path), default=DEFAULT_PDF, show_default=True)
def main(page_path: Path, pdf_path: Path) -> None:
    """Verify that every BFCRS item quoted in PAGE is verbatim from PDF."""
    errors = verify(page_path=page_path, pdf_path=pdf_path)
    if errors:
        for error in errors:
            logger.error(error)
        sys.exit(1)
    logger.info(f"OK: items 1 to 23 on {page_path} are verbatim from {pdf_path}")


if __name__ == "__main__":
    main()
