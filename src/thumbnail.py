"""Custom thumbnail for a Short (9:16, 1080x1920).

In the swipe feed a Short starts playing at once, so viewers never see the thumbnail there.
It shows on the channel page, in search and in the Shorts shelf on the home page.
The thumbnail uses the hook's picture and question, so it promises exactly what the video's first
second shows.
"""
from __future__ import annotations

import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from src.video_builder import _ffmpeg_binary, _load_font

THUMB_SIZE = (1080, 1920)
YELLOW = (255, 230, 0, 255)
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".m4v"}


def _open_picture(media_path: Path, work_dir: Path) -> Image.Image:
    """Open a photo, or grab a frame 1 s into a video clip."""
    if media_path.suffix.lower() in VIDEO_EXTS:
        frame = work_dir / "thumb_source_frame.png"
        subprocess.run(
            [_ffmpeg_binary(), "-v", "error", "-y", "-ss", "1", "-i", str(media_path), "-frames:v", "1", str(frame)],
            check=True,
        )
        media_path = frame
    return Image.open(media_path).convert("RGB")


def _cover(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Scale and centre-crop so the picture fills the frame without stretching."""
    w, h = size
    scale = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    left, top = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((left, top, left + w, top + h))


def make_thumbnail(media_path: Path, text: str, out_png: Path) -> Path:
    """Bright picture + big yellow question across the middle (the area every Shorts crop keeps)."""
    w, h = THUMB_SIZE
    base = _cover(_open_picture(Path(media_path), out_png.parent), THUMB_SIZE)
    base = ImageEnhance.Color(base).enhance(1.25)
    base = ImageEnhance.Contrast(base).enhance(1.1)
    base = ImageEnhance.Brightness(base).enhance(1.05)
    img = base.convert("RGBA")

    text = text.strip().upper()
    font = _load_font(150)
    measure = ImageDraw.Draw(img)
    lines = textwrap.wrap(text, width=11) or [text]
    while len(lines) > 4:  # very long hooks: wider lines
        lines = textwrap.wrap(text, width=len(max(lines, key=len)) + 2)
    # Shrink until the widest line fits inside 90% of the width (wide letters like M and W).
    size = 150
    while size > 60 and max(measure.textlength(ln, font=font) for ln in lines) > w * 0.90:
        size -= 6
        font = _load_font(size)
    boxes = [measure.textbbox((0, 0), ln, font=font) for ln in lines]
    line_h = max(b[3] - b[1] for b in boxes)
    gap = int(line_h * 0.2)
    block_h = len(lines) * line_h + (len(lines) - 1) * gap
    top = int(h * 0.36) - block_h // 2

    # Dark band behind the text so it reads on any picture.
    band = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(band).rectangle((0, top - 90, w, top + block_h + 90), fill=(0, 0, 0, 120))
    img.alpha_composite(band.filter(ImageFilter.GaussianBlur(60)))

    positions, y = [], top
    for ln, box in zip(lines, boxes):
        positions.append(((w - (box[2] - box[0])) // 2 - box[0], y - box[1], ln))
        y += line_h + gap
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    for x, yy, ln in positions:
        sd.text((x, yy + 8), ln, font=font, fill=(0, 0, 0, 235), stroke_width=14, stroke_fill=(0, 0, 0, 235))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(16)))
    draw = ImageDraw.Draw(img)
    for x, yy, ln in positions:
        draw.text((x, yy), ln, font=font, fill=YELLOW, stroke_width=4, stroke_fill=(20, 20, 20, 255))

    img.convert("RGB").save(out_png, quality=95)
    return out_png


def save_first_frame(video: Path, run_dir: Path) -> Path | None:
    """Save what a scrolling viewer sees first (0.1 s) as first_frame.png, next to the first-frame report.

    LESSONS.md lesson 11: look at this before every upload. Is it bright, does it show the hook's object,
    and can you tell it's about AI with the sound off?
    """
    out = run_dir / "first_frame.png"
    try:
        subprocess.run(
            [_ffmpeg_binary(), "-loglevel", "error", "-y", "-ss", "0.1", "-i", str(video),
             "-frames:v", "1", str(out)],
            check=True,
        )
    except Exception as exc:  # a preview must never stop the pipeline
        print(f"   First-frame preview skipped: {exc}")
        return None
    report = run_dir / "work" / "first_frame_report.txt"
    if report.exists():
        (run_dir / "first_frame_report.txt").write_text(report.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"   LOOK BEFORE UPLOADING: {out}  (bright? shows the hook's object? AI obvious with sound off?)")
    return out
