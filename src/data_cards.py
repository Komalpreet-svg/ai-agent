"""Step 10: our own designed visuals where stock footage can't help (no logos, no product screenshots).

- prompt card (type ①): the REAL tested prompt typing in, then the REAL answer excerpt (from tip_test.json)
- number card: a key number counting up (the quality check makes sure the narration says that number)
- diagram: 2-4 simple steps appearing one by one ("Your question -> AI guesses next word -> Answer")

Each card is rendered to an MP4 clip of exactly the scene's length. Content stays in the upper two thirds,
so the captions and YouTube's buttons never cover it.
"""
from __future__ import annotations

from pathlib import Path
import re
import textwrap

from PIL import Image, ImageDraw

from config import Config

BG_TOP = (11, 18, 38)
BG_BOTTOM = (30, 41, 82)
YELLOW = (255, 230, 0)
WHITE = (255, 255, 255)
INK = (20, 24, 36)
AI_BUBBLE = (49, 62, 110)
MUTED = (170, 182, 214)


def _font(size: int):
    from src.video_builder import _load_font

    return _load_font(size)


def _background(w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        r = y / max(h - 1, 1)
        draw.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * r) for a, b in zip(BG_TOP, BG_BOTTOM)))
    return img


def _ease_out(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def _wrap_to_fit(text: str, max_w: int, max_h: int, sizes=(50, 46, 42, 38, 34, 30, 27, 24)):
    """Largest font size at which the whole text fits the box. Returns (font, lines, line_height)."""
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    for size in sizes:
        font = _font(size)
        avg = max(probe.textlength("abcdefghijklmnopqrstuvwxyz", font=font) / 26, 1)
        lines: list[str] = []
        for para in text.splitlines() or [""]:
            lines += textwrap.wrap(para, width=max(int(max_w / avg), 8)) or [""]
        line_h = int(size * 1.32)
        if len(lines) * line_h <= max_h and all(probe.textlength(ln, font=font) <= max_w for ln in lines):
            return font, lines, line_h
    return font, lines, line_h  # smallest size; may be clipped by the box (very long prompt)


def _bubble(draw, box, fill, radius=36):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def _draw_lines(draw, lines, x, y, font, line_h, fill, max_chars: int | None = None):
    remaining = max_chars
    for ln in lines:
        if remaining is not None:
            if remaining <= 0:
                break
            shown = ln[:remaining]
            remaining -= len(ln) + 1
        else:
            shown = ln
        draw.text((x, y), shown, font=font, fill=fill)
        y += line_h


def _prompt_frame(w, h, prompt, answer, t, seconds) -> Image.Image:
    img = _background(w, h)
    draw = ImageDraw.Draw(img)
    s = w / 1080
    pad = int(70 * s)
    draw.text((pad, int(230 * s)), "WE TESTED IT", font=_font(int(44 * s)), fill=YELLOW)

    type_end = min(1.6, seconds * 0.45)
    answer_start = type_end + 0.25
    answer_end = min(answer_start + 1.2, seconds * 0.9)

    # "You" bubble with the exact prompt
    inner_w = w - 2 * pad - int(80 * s)
    font, lines, line_h = _wrap_to_fit(prompt, inner_w, int(520 * s))
    top = int(320 * s)
    bottom = top + len(lines) * line_h + int(70 * s)
    draw.text((pad + int(10 * s), top - int(4 * s)), "You", font=_font(int(30 * s)), fill=MUTED)
    top += int(44 * s)
    bottom += int(44 * s)
    _bubble(draw, (pad, top, w - pad, bottom), WHITE)
    total = sum(len(ln) + 1 for ln in lines)
    shown = int(total * _ease_out(t / type_end)) if type_end > 0 else total
    _draw_lines(draw, lines, pad + int(40 * s), top + int(35 * s), font, line_h, INK, shown)

    # "AI" bubble with the real answer excerpt
    if t >= answer_start and answer:
        a_font, a_lines, a_h = _wrap_to_fit(answer, inner_w, int(1250 * s) - bottom - int(150 * s),
                                            sizes=(42, 38, 34, 30, 27, 24))
        a_top = bottom + int(90 * s)
        draw.text((pad + int(10 * s), a_top - int(48 * s)), "AI answer (real, shortened)",
                  font=_font(int(30 * s)), fill=MUTED)
        a_bottom = a_top + len(a_lines) * a_h + int(70 * s)
        _bubble(draw, (pad, a_top, w - pad, a_bottom), AI_BUBBLE)
        a_total = sum(len(ln) + 1 for ln in a_lines)
        progress = (t - answer_start) / max(answer_end - answer_start, 0.1)
        _draw_lines(draw, a_lines, pad + int(40 * s), a_top + int(35 * s), a_font, a_h, WHITE,
                    int(a_total * _ease_out(progress)))
    return img


_NUMBER = re.compile(r"^(?P<pre>[^\d]*?)(?P<num>\d[\d,]*(?:\.\d+)?)(?P<post>.*)$")


def _format_like(value: float, template: str) -> str:
    decimals = len(template.split(".")[1]) if "." in template else 0
    text = f"{value:,.{decimals}f}" if "," in template else f"{value:.{decimals}f}"
    return text


def _number_frame(w, h, value, label, t, seconds) -> Image.Image:
    img = _background(w, h)
    draw = ImageDraw.Draw(img)
    m = _NUMBER.match(value.strip())
    if m:
        target = float(m.group("num").replace(",", ""))
        current = target * _ease_out(t / min(0.9, seconds * 0.5))
        shown = f"{m.group('pre')}{_format_like(current, m.group('num'))}{m.group('post')}"
    else:
        shown = value
    size = int(w * (0.24 if len(value) <= 5 else 0.17))
    font = _font(size)
    box = draw.textbbox((0, 0), value, font=font)  # measure the final value, so the number doesn't jump around
    x = (w - (box[2] - box[0])) // 2 - box[0]
    y = int(h * 0.30)
    draw.text((x, y), shown, font=font, fill=YELLOW, stroke_width=4, stroke_fill=INK)
    if label:
        l_font, lines, line_h = _wrap_to_fit(label.upper(), int(w * 0.84), int(h * 0.16), sizes=(72, 64, 56, 48))
        ly = y + (box[3] - box[1]) + int(h * 0.05)
        for ln in lines:
            lw = draw.textlength(ln, font=l_font)
            draw.text(((w - lw) // 2, ly), ln, font=l_font, fill=WHITE)
            ly += line_h
    return img


def _diagram_frame(w, h, steps, t, seconds) -> Image.Image:
    img = _background(w, h)
    draw = ImageDraw.Draw(img)
    n = len(steps)
    step_gap = min(0.45, seconds * 0.6 / max(n, 1))
    top, bottom = int(h * 0.14), int(h * 0.66)
    box_h = int((bottom - top) / (n * 1.55))
    arrow_h = int(box_h * 0.55)
    box_w = int(w * 0.78)
    x0 = (w - box_w) // 2
    y = top + ((bottom - top) - (n * box_h + (n - 1) * arrow_h)) // 2
    for i, step in enumerate(steps):
        appear = _ease_out((t - i * step_gap) / 0.25)
        if appear <= 0:
            break
        shift = int((1 - appear) * 40)
        fill = YELLOW if i == n - 1 else WHITE
        draw.rounded_rectangle((x0, y + shift, x0 + box_w, y + box_h + shift), radius=30, fill=fill)
        font, lines, line_h = _wrap_to_fit(str(step), box_w - 80, box_h - 30, sizes=(70, 62, 54, 46, 40))
        ty = y + shift + (box_h - len(lines) * line_h) // 2
        for ln in lines:
            lw = draw.textlength(ln, font=font)
            draw.text(((w - lw) // 2, ty), ln, font=font, fill=INK)
            ty += line_h
        if i < n - 1 and _ease_out((t - i * step_gap - 0.2) / 0.2) > 0:
            cx, ay = w // 2, y + box_h + 10
            draw.line((cx, ay, cx, ay + arrow_h - 26), fill=MUTED, width=10)
            draw.polygon([(cx - 26, ay + arrow_h - 34), (cx + 26, ay + arrow_h - 34), (cx, ay + arrow_h - 4)], fill=MUTED)
        y += box_h + arrow_h
    return img


def render_card(card: dict, seconds: float, out_clip: Path, video_format: str = "short") -> Path:
    """Render one card as an MP4 of exactly `seconds` (animation first, then the last frame holds)."""
    from src.video_builder import _run_ffmpeg

    w, h = Config.get_dimensions(video_format)
    fps = Config.VIDEO_FPS
    total_frames = max(round(seconds * fps), 1)
    kind = card.get("kind")
    anim_seconds = {"prompt": 3.2, "number": 1.0, "diagram": 2.2}.get(kind, 1.0)
    anim_frames = min(total_frames, int(anim_seconds * fps) + 1)

    frames_dir = out_clip.with_suffix("")
    frames_dir.mkdir(parents=True, exist_ok=True)
    for f in range(anim_frames):
        t = f / fps
        if kind == "prompt":
            img = _prompt_frame(w, h, str(card.get("prompt", "")), str(card.get("answer", "")), t, seconds)
        elif kind == "number":
            img = _number_frame(w, h, str(card.get("value", "")), str(card.get("label", "")), t, seconds)
        elif kind == "diagram":
            img = _diagram_frame(w, h, [str(s) for s in card.get("steps", [])][:4], t, seconds)
        else:
            raise ValueError(f"Unknown card kind: {kind}")
        img.save(frames_dir / f"f_{f:04d}.png")

    hold = (total_frames - anim_frames) / fps
    _run_ffmpeg([
        "-framerate", str(fps), "-i", str(frames_dir / "f_%04d.png"),
        "-vf", f"tpad=stop_mode=clone:stop_duration={hold:.3f},format=yuv420p,setsar=1",
        "-frames:v", str(total_frames), "-r", str(fps), "-an",
        "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
        str(out_clip),
    ])
    return out_clip
