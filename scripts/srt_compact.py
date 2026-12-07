# /// script
# requires-python = ">=3.10"
# ///
"""Print a YouTube auto-caption SRT file in a compact, deduplicated form.

YouTube "rolling" auto captions repeat every line in two consecutive cues
(once as the new line, once as the previous line while the next one types in).
This script keeps, for each distinct text line, only the first time it appears,
and prints it as ``[start_seconds] text`` so a human or an LLM can quickly find
at which timestamp something is said in a video.

Usage: ``python -I scripts/srt_compact.py path/to/file.srt``
"""
import re
import sys


def parse_srt(path: str) -> list[tuple[float, str]]:
    """Return a list of ``(start_seconds, line)`` with consecutive duplicates removed.

    Parameters
    ----------
    path : str
        Path to the ``.srt`` file.

    Returns
    -------
    list[tuple[float, str]]
        One entry per distinct caption line, in order of first appearance.
    """
    blocks = open(path, encoding="utf-8").read().strip().split("\n\n")
    seen: set[str] = set()
    out: list[tuple[float, str]] = []
    for block in blocks:
        lines = block.strip().split("\n")
        if len(lines) < 2:
            continue
        m = re.match(r"(\d+):(\d+):(\d+),(\d+)", lines[1])
        if not m:
            continue
        h, mi, s, ms = (int(x) for x in m.groups())
        start = h * 3600 + mi * 60 + s + ms / 1000
        for text in lines[2:]:
            text = text.strip()
            # A set (not just "previous line") is used because rolling captions
            # can re-show a line two cues later.
            if text and text not in seen:
                seen.add(text)
                out.append((start, text))
    return out


if __name__ == "__main__":
    for start, text in parse_srt(path=sys.argv[1]):
        print(f"[{start:6.1f}] {text}")
