# /// script
# requires-python = ">=3.10"
# dependencies = ["click", "loguru", "faster-whisper"]
# ///
"""Transcribe the speech around every clip of ``segments.json`` with word timings.

The YouTube auto captions downloaded with the videos are only timed per
caption line (about 2 s), are lowercase without punctuation and drop words
(e.g. "of water for me" instead of "Could you drink a glass of water for
me?"). The subtitles burned into the GIFs need sentence text and
sub-second timing, so this script runs faster-whisper on the audio of each
clip (plus a few seconds of margin, so a sentence started before the clip is
still recognised whole) and writes, per clip, the words with their absolute
times in the video::

    work_ignore_backups/transcripts.json
    [{"item": 10, "clip": 0, "start": 5.25, "end": 11.5,
      "words": [[4.96, 5.30, " So"], [5.30, 5.52, " how"], ...]}, ...]

This file is only an aid for writing the ``subtitles`` of each clip in
``segments.json`` by hand (narrator voice-overs removed, speakers checked,
French translation added): the burned subtitles come from
``segments.json``, never directly from the transcription.

The whisper model is downloaded into ``work_ignore_backups/hf`` (not backed
up, gitignored).
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import click
from loguru import logger

# Reuse the video lookup of the site builder (sibling script).
sys.path.insert(0, str(Path(__file__).parent))
from build_site import VIDEOS_DIR, find_video  # noqa: E402

# Seconds of audio kept before and after each clip.
MARGIN = 4.0


@click.command()
@click.option("--segments", "segments_path", type=click.Path(exists=True, dir_okay=False, path_type=Path), default=Path("segments.json"), show_default=True)
@click.option("--data-dir", type=click.Path(exists=True, file_okay=False, path_type=Path), default=VIDEOS_DIR, show_default=True)
@click.option("--out", "out_path", type=click.Path(dir_okay=False, path_type=Path), default=Path("work_ignore_backups/transcripts.json"), show_default=True)
@click.option("--model", "model_name", default="medium.en", show_default=True, help="faster-whisper model name.")
@click.option("--device", default="auto", show_default=True, help="cuda, cpu or auto.")
def main(segments_path: Path, data_dir: Path, out_path: Path, model_name: str, device: str) -> None:
    """Write word-timed transcripts of the audio around each clip of SEGMENTS."""
    os.environ.setdefault("HF_HOME", str(Path("work_ignore_backups/hf").resolve()))
    # Imported after HF_HOME is set, since huggingface_hub reads it at import.
    from faster_whisper import WhisperModel

    model = WhisperModel(model_name, device=device, compute_type="auto")
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for seg in json.loads(segments_path.read_text()):
            video = find_video(data_dir=data_dir, video_id=seg["video_id"])
            for index, clip in enumerate(seg["clips"]):
                offset = max(0.0, clip["start"] - MARGIN)
                wav = Path(tmp) / "clip.wav"
                # 16 kHz mono is what whisper expects.
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-y", "-ss", f"{offset}", "-t", f"{clip['end'] + MARGIN - offset}",
                     "-i", str(video), "-ac", "1", "-ar", "16000", str(wav)],
                    check=True,
                )
                segments, _ = model.transcribe(str(wav), language="en", word_timestamps=True, vad_filter=False)
                words = [
                    [round(offset + w.start, 2), round(offset + w.end, 2), w.word]
                    for s in segments for w in (s.words or [])
                ]
                logger.info(f"item {seg['item']} clip {index}: {''.join(w[2] for w in words)}")
                out.append({"item": seg["item"], "clip": index, "start": clip["start"], "end": clip["end"], "words": words})
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    logger.info(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
