# /// script
# requires-python = ">=3.10"
# dependencies = ["click", "loguru", "numpy"]
# ///
"""Find the "demonstration" segments in the URMC per-item BFCRS videos.

Every per-item video of the University of Rochester BFCRS series (title like
``"Rigidity | Bush-Francis Catatonia Rating Scale"``) has the same structure::

    [title card "Examples of X"] [footage] [text card + narration] [footage] [text card] ... [credits]

The text cards are near-white slides, while the footage is a hospital room.
So a frame is classified as *footage* when less than ``WHITE_FRACTION_MAX`` of
its pixels are near-white (luma > 200) and it is not a black frame. On the
calibration video (Ambitendency) cards have 0.6-1.0 white pixels and footage
0.1-0.25, so 0.4 is a comfortable threshold.

For each run of footage frames, the narration said over the *following* text
card (taken from the YouTube auto captions, deduplicated) is attached: it is
the explanation of the demo and usually contains the score ("we would score
this as a 3 for present").

Outputs, for every item video:

- an entry in ``--out`` (JSON) with the item number, video id, segments
  (``start``, ``end`` in seconds) and their narration,
- contact sheets (1 frame per second, timestamp burned in, 8x6 tiles per
  sheet) in ``--sheets-dir``, used to review and refine the segments.
"""
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import click
import numpy as np
from loguru import logger

# Make the sibling helper importable when run as ``uv run scripts/detect_segments.py``.
sys.path.insert(0, str(Path(__file__).parent))
from build_site import VIDEOS_DIR  # noqa: E402
from srt_compact import parse_srt  # noqa: E402

ANALYSIS_FPS = 4
ANALYSIS_W, ANALYSIS_H = 160, 90
WHITE_LUMA = 200
WHITE_FRACTION_MAX = 0.4
BLACK_LUMA_MAX = 30
# Footage runs shorter than this are fade artefacts, not demos.
MIN_SEGMENT_S = 1.5
# Gaps shorter than this between two footage runs are bridged (a hard cut
# between two shots can produce one odd frame).
MAX_GAP_S = 0.75
# Removed from both ends of a segment so that the cross-fade with the
# neighbouring white card does not end up in the GIF.
EDGE_TRIM_S = 0.25

SHEET_COLS, SHEET_ROWS = 8, 6
TITLE_SUFFIX = "Bush-Francis Catatonia Rating Scale"


def normalise(name: str) -> str:
    """Lowercase and keep only letters, so "Immobility / Stupor" == "Immobility/Stupor"."""
    return re.sub(r"[^a-z]", "", name.lower())


def footage_mask(video: Path) -> np.ndarray:
    """Classify each analysed frame of ``video`` as footage (True) or card/black (False).

    Parameters
    ----------
    video : Path
        Video file.

    Returns
    -------
    np.ndarray
        Boolean array of shape ``(n_frames,)`` sampled at ``ANALYSIS_FPS``.
    """
    raw = subprocess.run(
        [
            "ffmpeg", "-v", "error", "-i", str(video),
            "-vf", f"fps={ANALYSIS_FPS},scale={ANALYSIS_W}:{ANALYSIS_H}",
            "-f", "rawvideo", "-pix_fmt", "gray", "-",
        ],
        capture_output=True,
        check=True,
    ).stdout
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, ANALYSIS_H, ANALYSIS_W)
    white_fraction = (frames > WHITE_LUMA).mean(axis=(1, 2))
    mean_luma = frames.mean(axis=(1, 2))
    return (white_fraction < WHITE_FRACTION_MAX) & (mean_luma > BLACK_LUMA_MAX)


def mask_to_segments(mask: np.ndarray) -> list[tuple[float, float]]:
    """Turn a per-frame footage mask into ``(start, end)`` segments in seconds.

    Parameters
    ----------
    mask : np.ndarray
        Output of ``footage_mask``.

    Returns
    -------
    list[tuple[float, float]]
        Segments after gap bridging, minimum length filtering and edge trimming.
    """
    runs: list[list[float]] = []
    start = None
    for i, is_footage in enumerate(list(mask) + [False]):
        if is_footage and start is None:
            start = i
        elif not is_footage and start is not None:
            runs.append([start / ANALYSIS_FPS, i / ANALYSIS_FPS])
            start = None
    merged: list[list[float]] = []
    for run in runs:
        if merged and run[0] - merged[-1][1] <= MAX_GAP_S:
            merged[-1][1] = run[1]
        else:
            merged.append(run)
    return [
        (round(a + EDGE_TRIM_S, 2), round(b - EDGE_TRIM_S, 2))
        for a, b in merged
        if b - a >= MIN_SEGMENT_S
    ]


def make_contact_sheets(video: Path, duration: float, prefix: Path) -> list[Path]:
    """Write 1-fps timestamped contact sheets of ``video``.

    Parameters
    ----------
    video : Path
        Video file.
    duration : float
        Video duration in seconds, used to know how many sheets are needed.
    prefix : Path
        Output path prefix; sheets are named ``{prefix}_{k}.jpg``.

    Returns
    -------
    list[Path]
        The written sheets.
    """
    per_sheet = SHEET_COLS * SHEET_ROWS
    n_sheets = math.ceil(duration / per_sheet)
    # The tile filter emits one image per ``per_sheet`` input frames, and the
    # %d pattern numbers them, so one ffmpeg call writes all the sheets.
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y", "-i", str(video),
            "-vf",
            "fps=1,scale=320:-1,"
            "drawtext=text='%{eif\\:t\\:d}s':x=5:y=5:fontsize=28:fontcolor=yellow:"
            "box=1:boxcolor=black@0.6,"
            f"tile={SHEET_COLS}x{SHEET_ROWS}",
            "-start_number", "0", f"{prefix}_%d.jpg",
        ],
        check=True,
    )
    return [Path(f"{prefix}_{k}.jpg") for k in range(n_sheets)]


@click.command()
@click.option("--data-dir", type=click.Path(exists=True, file_okay=False, path_type=Path), default=VIDEOS_DIR, show_default=True)
@click.option("--items", "items_path", type=click.Path(exists=True, dir_okay=False, path_type=Path), default=Path("site/bfcrs_items.json"), show_default=True)
@click.option("--out", "out_path", type=click.Path(dir_okay=False, path_type=Path), default=Path("work_ignore_backups/segments_auto.json"), show_default=True)
@click.option("--sheets-dir", type=click.Path(file_okay=False, path_type=Path), default=Path("work_ignore_backups/sheets"), show_default=True)
def main(data_dir: Path, items_path: Path, out_path: Path, sheets_dir: Path) -> None:
    """Detect demo segments in every per-item BFCRS video of DATA_DIR."""
    items = json.loads(items_path.read_text())
    item_by_name = {normalise(it["name"]): it for it in items}
    sheets_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for info_path in sorted(data_dir.glob("*.info.json")):
        info = json.loads(info_path.read_text())
        title = info["title"]
        # Per-item videos are "<Item name> | Bush-Francis ...". The overview
        # videos (hypokinetic, test patients...) have another layout and are
        # skipped here.
        if f"| {TITLE_SUFFIX}" not in title:
            continue
        item = item_by_name.get(normalise(title.split("|")[0]))
        if item is None:
            raise ValueError(f"Cannot map video title to a BFCRS item: {title!r}")
        stem = info_path.name.removesuffix(".info.json")
        video = data_dir / f"{stem}.mp4"
        srt = data_dir / f"{stem}.en-orig.srt"
        captions = parse_srt(path=str(srt))
        segments = mask_to_segments(mask=footage_mask(video=video))
        entries = []
        for k, (start, end) in enumerate(segments):
            next_start = segments[k + 1][0] if k + 1 < len(segments) else info["duration"]
            narration = " ".join(text for t, text in captions if end - 1 <= t < next_start - 0.5)
            entries.append({"start": start, "end": end, "narration": narration})
        sheets = make_contact_sheets(video=video, duration=info["duration"], prefix=sheets_dir / info["id"])
        results.append(
            {
                "item": item["number"],
                "item_name": item["name"],
                "video_id": info["id"],
                "video_file": video.name,
                "duration": info["duration"],
                "sheets": [str(p) for p in sheets],
                "segments": entries,
            }
        )
        logger.info(f"{item['number']:>2} {item['name']}: {[(s['start'], s['end']) for s in entries]}")
    results.sort(key=lambda r: r["item"])
    if len(results) != len(items):
        raise ValueError(f"Found {len(results)} item videos for {len(items)} items")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    logger.info(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
