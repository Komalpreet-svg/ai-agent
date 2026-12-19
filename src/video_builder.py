from __future__ import annotations

from pathlib import Path
import random
import shutil
import subprocess
import json
import textwrap
from PIL import Image, ImageDraw, ImageFont
from config import BASE_DIR, Config
from src.voiceover import SceneAudio

# A new shot (different photo or camera move) at least this often, per the retention guide (every 2-4 s).
MAX_SHOT_SECONDS = 2.8

MUSIC_DIR = BASE_DIR / "assets" / "music"
MUSIC_EXTS = {".mp3", ".m4a", ".wav", ".aac", ".ogg"}

# Step 12: quick transition between scenes (seconds) and the transitions we rotate through.
TRANSITION_SECONDS = 0.25
TRANSITION_TYPES = ["smoothleft", "zoomin", "smoothup", "slideleft", "circleopen", "smoothright"]

# The yellow headline is shown only on the hook, for this many seconds; after that, captions only.
HOOK_HEADLINE_SECONDS = 2.2

FONT_CANDIDATES = [
    ("/System/Library/Fonts/Avenir Next.ttc", 8),          # macOS brand font, Heavy face
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",   # macOS
    "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Impact.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  # Linux
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
]


def _ffmpeg_binary() -> str:
    """Prefer a system FFmpeg; otherwise use the one bundled with the imageio-ffmpeg pip package."""
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError(
            "FFmpeg not found. Run `pip install -r requirements.txt` (bundles FFmpeg) or `brew install ffmpeg`."
        ) from exc


def _run_ffmpeg(args: list[str]) -> None:
    cmd = [_ffmpeg_binary(), "-y", "-hide_banner", "-loglevel", "error", *args]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\n{result.stderr}")


def _load_font(size: int) -> ImageFont.ImageFont:
    for entry in FONT_CANDIDATES:
        path, index = entry if isinstance(entry, tuple) else (entry, 0)
        if Path(path).exists():
            return ImageFont.truetype(path, size, index=index)
    return ImageFont.load_default(size=size)


def _render_headline(text: str, out_png: Path, video_format: str) -> Path:
    """Big centered headline on a transparent frame, upper third. No box: a soft blurred shadow
    keeps it readable on any picture."""
    from PIL import ImageFilter

    w, h = Config.get_dimensions(video_format)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    text = text.strip().upper()
    if text:
        is_long = video_format == "long"
        font = _load_font(84 if is_long else 104)
        measure = ImageDraw.Draw(img)
        lines = textwrap.wrap(text, width=22 if is_long else 14) or [text]
        line_boxes = [measure.textbbox((0, 0), ln, font=font) for ln in lines]
        line_h = max(b[3] - b[1] for b in line_boxes)
        gap = int(line_h * 0.18)
        top = int(h * (0.10 if is_long else 0.15))

        positions, y = [], top
        for ln, box in zip(lines, line_boxes):
            positions.append(((w - (box[2] - box[0])) // 2 - box[0], y - box[1], ln))
            y += line_h + gap

        shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        for x, yy, ln in positions:
            sd.text((x, yy + 6), ln, font=font, fill=(0, 0, 0, 230), stroke_width=10, stroke_fill=(0, 0, 0, 230))
        shadow = shadow.filter(ImageFilter.GaussianBlur(14))
        img.alpha_composite(shadow)

        draw = ImageDraw.Draw(img)
        for x, yy, ln in positions:
            draw.text((x, yy), ln, font=font, fill=(255, 230, 0, 255),
                      stroke_width=3, stroke_fill=(20, 20, 20, 255))
    img.save(out_png)
    return out_png


def _motion(variant: int, frames: int) -> str:
    """Four camera moves, so every cut also changes motion."""
    centre_x, centre_y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    n = max(frames - 1, 1)
    if variant == 0:  # push in
        return f"z='1+0.15*on/{n}':x='{centre_x}':y='{centre_y}'"
    if variant == 1:  # pull out
        return f"z='1.15-0.15*on/{n}':x='{centre_x}':y='{centre_y}'"
    if variant == 2:  # pan left -> right
        return f"z='1.15':x='(iw-iw/zoom)*on/{n}':y='{centre_y}'"
    return f"z='1.15':x='(iw-iw/zoom)*(1-on/{n})':y='{centre_y}'"  # pan right -> left


def _build_shot(
    image: Path, headline_png: Path, frames: int, variant: int, out_clip: Path, video_format: str,
    headline_until: float | None = None,
) -> None:
    """headline_until: show the headline only for the first N seconds of this shot (None = whole shot)."""
    w, h = Config.get_dimensions(video_format)
    fps = Config.VIDEO_FPS
    # Scale up and center-crop to the exact aspect ratio first, so the subject stays centered and nothing stretches.
    pre_w, pre_h = int(w * 1.5), int(h * 1.5)
    enable = f":enable='lt(t,{headline_until:.3f})'" if headline_until is not None else ""
    is_video = image.suffix.lower() in {".mp4", ".mov", ".webm"}
    if is_video:
        # Step 9: real footage already moves; just fill the frame (centre crop) and loop if the clip is short.
        graph = (
            f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps},setsar=1[bg];"
            f"[bg][1:v]overlay=0:0{enable},format=yuv420p[v]"
        )
        source = ["-stream_loop", "-1", "-i", str(image)]
    else:
        graph = (
            f"[0:v]scale={pre_w}:{pre_h}:force_original_aspect_ratio=increase,crop={pre_w}:{pre_h},"
            f"zoompan={_motion(variant, frames)}:d={frames}:s={w}x{h}:fps={fps},setsar=1[bg];"
            f"[bg][1:v]overlay=0:0{enable},format=yuv420p[v]"
        )
        source = ["-i", str(image)]
    _run_ffmpeg([
        *source,
        "-i", str(headline_png),
        "-filter_complex", graph,
        "-map", "[v]",
        "-frames:v", str(frames),
        "-r", str(fps),
        "-an",
        "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
        str(out_clip),
    ])


def _music_track(duration: float, work_dir: Path) -> tuple[Path, bool]:
    """Use a track from assets/music if present (must be royalty-free), else generate a soft synth pad.

    Returns (path, needs_loop).
    """
    if MUSIC_DIR.exists():
        tracks = [p for p in MUSIC_DIR.iterdir() if p.suffix.lower() in MUSIC_EXTS]
        if tracks:
            return random.choice(tracks), True

    out = work_dir / "music_pad.wav"
    # Slow, quiet A-minor pad: generated locally, so there is zero copyright risk.
    expr = (
        "0.18*sin(2*PI*110*t)*(0.7+0.3*sin(2*PI*0.07*t))"
        "+0.12*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*0.11*t))"
        "+0.10*sin(2*PI*261.63*t)*(0.6+0.4*sin(2*PI*0.05*t+1))"
        "+0.08*sin(2*PI*329.63*t)*(0.6+0.4*sin(2*PI*0.09*t+2))"
    )
    _run_ffmpeg([
        "-f", "lavfi",
        "-i", f"aevalsrc={expr}:s=44100:d={duration + 1:.3f}",
        "-af", "lowpass=f=1800,afade=t=in:d=0.4",
        "-ac", "2",
        str(out),
    ])
    return out, False


def _sound_effects(events: list[tuple[float, str]], total: float, work_dir: Path) -> Path | None:
    """Step 12: a track with a soft whoosh on scene cuts and a pop on numbers. Generated locally: no copyright risk."""
    if not events:
        return None
    whoosh, pop = work_dir / "sfx_whoosh.wav", work_dir / "sfx_pop.wav"
    _run_ffmpeg([
        "-f", "lavfi", "-i", "anoisesrc=d=0.42:c=pink:r=44100:a=0.5",
        "-af", "highpass=f=350,lowpass=f=4500,afade=t=in:st=0:d=0.24:curve=exp,afade=t=out:st=0.24:d=0.18",
        "-ac", "1", str(whoosh),
    ])
    _run_ffmpeg([
        "-f", "lavfi", "-i", "sine=f=880:d=0.12:r=44100",
        "-f", "lavfi", "-i", "sine=f=1760:d=0.12:r=44100",
        "-filter_complex", "[0:a][1:a]amix=inputs=2:normalize=0,afade=t=out:st=0.015:d=0.1,volume=0.6",
        "-ac", "1", str(pop),
    ])
    out = work_dir / "sfx.wav"
    kinds = {"whoosh": 0, "pop": 1}
    counts = {k: sum(1 for _, kind in events if kind == k) for k in kinds}
    parts, labels = [], []
    for kind, idx in kinds.items():
        if counts[kind]:
            parts.append(f"[{idx}:a]asplit={counts[kind]}" + "".join(f"[{kind}{n}]" for n in range(counts[kind])))
    used = {k: 0 for k in kinds}
    for n, (at, kind) in enumerate(events):
        ms = max(int(at * 1000), 0)
        parts.append(f"[{kind}{used[kind]}]adelay={ms}[e{n}]")
        used[kind] += 1
        labels.append(f"[e{n}]")
    parts.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0,apad=whole_dur={total:.3f}[out]")
    _run_ffmpeg([
        "-i", str(whoosh), "-i", str(pop),
        "-filter_complex", ";".join(parts), "-map", "[out]", "-t", f"{total:.3f}", "-ac", "1", str(out),
    ])
    return out


def _join_with_transitions(scene_clips: list[Path], scene_seconds: list[float], out: Path) -> None:
    """Step 12: xfade between scenes. Every clip except the last is TRANSITION_SECONDS longer than its scene,
    so each scene still starts exactly when its voice starts."""
    if len(scene_clips) == 1:
        _run_ffmpeg(["-i", str(scene_clips[0]), "-c", "copy", str(out)])
        return
    inputs: list[str] = []
    for clip in scene_clips:
        inputs += ["-i", str(clip)]
    parts = [f"[{i}:v]fps={Config.VIDEO_FPS},settb=AVTB,format=yuv420p[s{i}]" for i in range(len(scene_clips))]
    prev, offset = "s0", 0.0
    for i in range(1, len(scene_clips)):
        offset += scene_seconds[i - 1]
        kind = TRANSITION_TYPES[(i - 1) % len(TRANSITION_TYPES)]
        label = f"x{i}"
        parts.append(f"[{prev}][s{i}]xfade=transition={kind}:duration={TRANSITION_SECONDS}:offset={offset:.3f}[{label}]")
        prev = label
    _run_ffmpeg([
        *inputs, "-filter_complex", ";".join(parts), "-map", f"[{prev}]",
        "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p", "-r", str(Config.VIDEO_FPS), str(out),
    ])


def assemble_video(
    media_paths: list[list[Path]],
    scene_audios: list[SceneAudio],
    srt_path: Path,
    work_dir: Path,
    final_output: Path,
    video_format: str = "short",
    on_screen_texts: list[str] | None = None,
    scene_cards: list[dict | None] | None = None,
) -> Path:
    """Render 9:16 (Short) or 16:9 (Long) video: a new shot every <=2.8 s (Pexels clips, photos or our own
    cards), the hook headline, burned-in captions (karaoke .ass or .srt), quick transitions between scenes,
    voiceover plus quiet background music and soft sound effects. Saves timeline.json next to the video."""
    from src.data_cards import render_card

    fps = Config.VIDEO_FPS
    n_scenes = len(scene_audios)
    on_screen_texts = on_screen_texts or [""] * n_scenes
    scene_cards = scene_cards or [None] * n_scenes
    overlap_frames = round(TRANSITION_SECONDS * fps) if Config.TRANSITIONS and n_scenes > 1 else 0

    scene_clips: list[Path] = []
    scene_lengths: list[float] = []
    padded_audios: list[Path] = []
    timeline: list[dict] = []
    sfx_events: list[tuple[float, str]] = []
    variant = 0
    total_seconds = 0.0
    for idx, (images, sa, headline) in enumerate(zip(media_paths, scene_audios, on_screen_texts)):
        card = scene_cards[idx] if idx < len(scene_cards) else None
        scene_frames = max(round(sa.duration_sec * fps), 1)
        scene_seconds = scene_frames / fps
        scene_start = total_seconds
        total_seconds += scene_seconds
        extra = overlap_frames if idx < n_scenes - 1 else 0
        timeline.append({"scene": idx + 1, "start": round(scene_start, 3), "end": round(total_seconds, 3),
                         "card": (card or {}).get("kind")})
        if idx > 0 and Config.SOUND_EFFECTS:
            sfx_events.append((max(scene_start - 0.15, 0.0), "whoosh"))

        shot_paths: list[Path] = []
        if card and card.get("kind"):
            clip_out = work_dir / f"card_{idx:02d}.mp4"
            render_card(card, (scene_frames + extra) / fps, clip_out, video_format)
            shot_paths.append(clip_out)
            if Config.SOUND_EFFECTS and card.get("kind") in {"number", "prompt"}:
                sfx_events.append((scene_start + 0.05, "pop"))
        else:
            if not images:
                images = [_fallback_picture(work_dir, idx, video_format)]
            # Headline only on the hook scene; every other scene shows captions only.
            headline_png = _render_headline(headline if idx == 0 else "", work_dir / f"headline_{idx:02d}.png", video_format)
            shots = max(1, -(-scene_frames // round(MAX_SHOT_SECONDS * fps)))  # ceil division
            base, rem = divmod(scene_frames, shots)
            shot_start = scene_start
            for k in range(shots):
                frames = base + (1 if k < rem else 0) + (extra if k == shots - 1 else 0)
                clip_out = work_dir / f"clip_{idx:02d}_{k}.mp4"
                image = images[k % len(images)]
                until = HOOK_HEADLINE_SECONDS - shot_start if idx == 0 else None
                if until is not None and until <= 0:
                    until = 0.0  # hook headline already finished: hide it on this shot
                _build_shot(image, headline_png, frames, variant % 4, clip_out, video_format, headline_until=until)
                shot_paths.append(clip_out)
                variant += 1
                shot_start += frames / fps

        scene_clip = work_dir / f"scene_{idx:02d}.mp4"
        if len(shot_paths) == 1:
            scene_clip = shot_paths[0]
        else:
            shot_list = work_dir / f"shots_{idx:02d}.txt"
            shot_list.write_text("\n".join(f"file '{p.resolve()}'" for p in shot_paths), encoding="utf-8")
            _run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(shot_list), "-c", "copy", str(scene_clip)])
        scene_clips.append(scene_clip)
        scene_lengths.append(scene_seconds)

        padded = work_dir / f"padded_{idx:02d}.wav"
        _run_ffmpeg([
            "-i", str(sa.audio_path),
            "-af", f"aresample=44100,apad=whole_dur={scene_seconds:.4f}",
            "-t", f"{scene_seconds:.4f}",
            "-ac", "1",
            str(padded),
        ])
        padded_audios.append(padded)

    raw_video = work_dir / "raw_video.mp4"
    if overlap_frames:
        _join_with_transitions(scene_clips, scene_lengths, raw_video)
    else:
        video_list = work_dir / "video_list.txt"
        video_list.write_text("\n".join(f"file '{p.resolve()}'" for p in scene_clips), encoding="utf-8")
        _run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(video_list), "-c", "copy", str(raw_video)])

    audio_list = work_dir / "audio_list.txt"
    audio_list.write_text("\n".join(f"file '{p.resolve()}'" for p in padded_audios), encoding="utf-8")
    full_audio = work_dir / "full_voiceover.wav"
    _run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(audio_list), "-c", "copy", str(full_audio)])

    music, needs_loop = _music_track(total_seconds, work_dir)
    sfx = _sound_effects(sfx_events, total_seconds, work_dir) if Config.SOUND_EFFECTS else None

    escaped = str(srt_path.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    if srt_path.suffix.lower() == ".ass":
        # Step 11: karaoke captions carry their own styling (src/voiceover.py write_karaoke_ass).
        caption_filter = f"subtitles='{escaped}'"
    else:
        # libass measures SRT styles on a 288px-tall virtual canvas (PlayResY=288), not real pixels.
        # Shorts: ~25% up from the bottom (clear of YouTube's Shorts UI). Long-form: just above the bottom edge.
        margin_v = 20 if video_format == "long" else 70
        font_size = 16 if video_format == "long" else 17
        subtitle_style = (
            f"FontName=Avenir Next,FontSize={font_size},Bold=1,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,BackColour=&H80000000,"
            f"BorderStyle=1,Outline=1.6,Shadow=1.5,Alignment=2,MarginV={margin_v}"
        )
        caption_filter = f"subtitles='{escaped}':force_style='{subtitle_style}'"

    # Voice is cleaned up (high-pass, light compression) and kept loud; music sits ~25 dB under it
    # and ducks further whenever the voice speaks. Sound effects stay well under the voice.
    voice_and_bed = (
        "[1:a]highpass=f=80,acompressor=threshold=-18dB:ratio=3:attack=5:release=120,"
        "asplit=2[voice][key];"
        "[2:a]volume=0.10[bed];"
        "[bed][key]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[ducked];"
    )
    if sfx:
        audio_graph = voice_and_bed + (
            "[3:a]volume=0.30[fx];"
            "[voice][ducked][fx]amix=inputs=3:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]"
        )
    else:
        audio_graph = voice_and_bed + "[voice][ducked]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]"
    music_input = ["-stream_loop", "-1", "-i", str(music)] if needs_loop else ["-i", str(music)]
    sfx_input = ["-i", str(sfx)] if sfx else []

    _run_ffmpeg([
        "-i", str(raw_video),
        "-i", str(full_audio),
        *music_input,
        *sfx_input,
        "-filter_complex",
        f"[0:v]{caption_filter}[v];{audio_graph}",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-t", f"{total_seconds:.3f}",
        str(final_output),
    ])
    # Step 14: scene timings let us map a retention drop (e.g. "at 8 s") to the scene viewers left on.
    (final_output.parent / "timeline.json").write_text(json.dumps(timeline, indent=1), encoding="utf-8")
    return final_output


def _fallback_picture(work_dir: Path, idx: int, video_format: str) -> Path:
    from src.media_fetcher import _create_gradient_image

    return _create_gradient_image(work_dir / f"fallback_{idx:02d}.jpg", video_format, idx)
