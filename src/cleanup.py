"""Free disk space from older Shorts when we start the next one.

Big files (the video, the work/ folder with photos, voice and clips, spare thumbnails) are deleted.
Small files the agent learns from are kept: script.json, script_original.json, story.json,
upload_details.txt, quality_report.txt, thumbnail_1.png, first_frame.png.
The newest finished Short is never touched (it may not be posted yet).
"""
from __future__ import annotations

from pathlib import Path
import re
import shutil

from config import Config

RUN_FOLDER = re.compile(r"^\d{8}_\d{6}_")
FINISHED_MARKER = "finished.txt"


def is_finished(folder: Path) -> bool:
    """A run viewers saw (or will see): rendered, hand-finished, or cleaned after finishing."""
    return (
        any(folder.glob("*.mp4"))
        or any(folder.glob("thumbnail*.png"))
        or (folder / "script_original.json").exists()
        or (folder / FINISHED_MARKER).exists()
    )


def _size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def clean_old_runs(out_dir: Path | None = None, keep_newest: int = 1) -> int:
    """Delete the big files of every run except the newest `keep_newest` finished ones. Returns bytes freed."""
    out_dir = Path(out_dir or Config.OUTPUT_DIR)
    runs = sorted((d for d in out_dir.iterdir() if d.is_dir() and RUN_FOLDER.match(d.name)), reverse=True)
    keep = [d for d in runs if is_finished(d)][:keep_newest]

    freed = 0
    for run in runs:
        if run in keep:
            continue
        finished = is_finished(run)
        big = [run / "work", *run.glob("*.mp4"), run / "thumbnail_2.png", run / "thumbnail_3.png"]
        for path in big:
            if not path.exists():
                continue
            freed += _size(path)
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        if finished and not (run / FINISHED_MARKER).exists():
            # Keep remembering this Short as published (the script writer avoids repeating its hook and ending).
            (run / FINISHED_MARKER).write_text("Finished Short; big files removed to save space.\n", encoding="utf-8")
    if keep:
        print(f"   Cleanup: freed {freed / 1_000_000:.0f} MB from older Shorts (kept {keep[0].name} untouched).")
    return freed
