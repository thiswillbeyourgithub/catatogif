# /// script
# requires-python = ">=3.10"
# dependencies = ["click", "loguru"]
# ///
"""Extract the 23 Bush-Francis Catatonia Rating Scale items from the URMC PDF.

The source is the one-page scale published by the University of Rochester
(``BFCRS-with-Manual-links.pdf``, downloaded from
https://www.urmc.rochester.edu/MediaLibraries/URMCMedia/psychiatry/about/docs/BFCRS-with-Manual-links.pdf).

The page has two text columns. ``pdftotext -layout`` keeps them side by side,
so each output line is split at a fixed character column (``COLUMN_SPLIT``):
everything left of it is column 1 (items 1-11), everything right of it is
column 2 (header fields, then items 12-23). Each column is then parsed on its own
with a small state machine:

- ``"12. Negativism (video)"`` starts a new item (the "(video)" suffix is a
  hyperlink label in the PDF and is dropped),
- lines before the first ``"0="`` line are the item definition,
- ``"N= ..."`` lines are the score anchors; a line that does not start with
  ``"N="`` after the anchors started is the wrapped continuation of the
  previous anchor (e.g. "decreased blinking" in item 4).

The text is kept verbatim (only whitespace is normalised) because the web
page quotes it as the original wording of the scale.

Output: a JSON list of ``{"number", "name", "definition", "scores"}`` where
``scores`` is a list of ``{"score", "text"}``.
"""
import json
import re
import subprocess
from pathlib import Path

import click
from loguru import logger

# Character column where the right-hand text column starts in the
# ``pdftotext -layout`` output of this specific PDF. Checked by
# ``split_columns`` which refuses to cut through a word.
COLUMN_SPLIT = 95

ITEM_RE = re.compile(r"^(\d+)\.\s+(.+?)\s*\(video\)\s*$")
SCORE_RE = re.compile(r"^(\d)\s*=\s*(.*)$")


def split_columns(text: str) -> tuple[list[str], list[str]]:
    """Return the lines of the left column and those of the right column.

    Parameters
    ----------
    text : str
        Output of ``pdftotext -layout`` for the scale page.

    Returns
    -------
    tuple[list[str], list[str]]
        Stripped, non-empty lines of the left and of the right column. They are
        returned separately so that each column is parsed on its own: otherwise
        the header fields at the top of the right column ("Patient:",
        "Date:"...) would be glued to the last item of the left column.
    """
    left: list[str] = []
    right: list[str] = []
    for line in text.splitlines():
        # If the character just before the split is not a space, the split
        # would cut a word in half: this means the layout changed and
        # COLUMN_SPLIT must be re-tuned, so fail loudly instead of
        # producing a silently corrupted quote.
        if len(line) > COLUMN_SPLIT and line[COLUMN_SPLIT - 1] != " ":
            raise ValueError(f"Column split would cut through text: {line!r}")
        if line[:COLUMN_SPLIT].strip():
            left.append(line[:COLUMN_SPLIT].strip())
        if line[COLUMN_SPLIT:].strip():
            right.append(line[COLUMN_SPLIT:].strip())
    return left, right


def parse_items(lines: list[str]) -> list[dict]:
    """Parse BFCRS items out of the column-ordered lines.

    Parameters
    ----------
    lines : list[str]
        Lines of one column as returned by ``split_columns``.

    Returns
    -------
    list[dict]
        Items sorted by number.
    """
    items: list[dict] = []
    current: dict | None = None
    for line in lines:
        m_item = ITEM_RE.match(line)
        if m_item:
            current = {
                "number": int(m_item.group(1)),
                "name": m_item.group(2).strip(),
                "definition": "",
                "scores": [],
            }
            items.append(current)
            continue
        if current is None:
            # Title, instructions and header fields ("Patient:", "Date:"...)
            # before the first item of a column are not part of any item.
            continue
        m_score = SCORE_RE.match(line)
        if m_score:
            current["scores"].append(
                {"score": int(m_score.group(1)), "text": m_score.group(2).strip()}
            )
        elif current["scores"]:
            current["scores"][-1]["text"] += " " + line
        else:
            current["definition"] = (current["definition"] + " " + line).strip()
    return items


@click.command()
@click.option(
    "--pdf",
    "pdf_path",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=Path("ref/BFCRS-with-Manual-links.pdf"),
    show_default=True,
    help="URMC one-page BFCRS PDF.",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(dir_okay=False, path_type=Path),
    default=Path("site/bfcrs_items.json"),
    show_default=True,
)
def main(pdf_path: Path, out_path: Path) -> None:
    """Write the BFCRS items of PDF_PATH as JSON to OUT_PATH."""
    text = subprocess.run(
        ["pdftotext", "-layout", str(pdf_path), "-"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    left, right = split_columns(text=text)
    items = parse_items(lines=left) + parse_items(lines=right)
    numbers = [it["number"] for it in items]
    if numbers != list(range(1, 24)):
        raise ValueError(f"Expected items 1..23, got {numbers}")
    for it in items:
        if not it["definition"] or not it["scores"]:
            raise ValueError(f"Incomplete item: {it}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n")
    logger.info(f"Wrote {len(items)} items to {out_path}")


if __name__ == "__main__":
    main()
