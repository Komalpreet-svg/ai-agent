from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
import edge_tts
from config import Config
from src.script_writer import Scene


@dataclass
class SceneAudio:
    audio_path: Path
    duration_sec: float
    word_timings: list[tuple[float, float, str]]  # (start_s, end_s, word)


def _format_srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


async def _synthesize_scene(text: str, out_path: Path) -> SceneAudio:
    communicate = edge_tts.Communicate(
        text=text,
        voice=Config.TTS_VOICE,
        rate=Config.TTS_RATE,
        boundary="WordBoundary",
    )
    word_timings: list[tuple[float, float, str]] = []
    max_end = 0.0

    with open(out_path, "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_s = chunk["offset"] / 10_000_000.0
                dur_s = chunk["duration"] / 10_000_000.0
                end_s = start_s + dur_s
                max_end = max(max_end, end_s)
                word_timings.append((start_s, end_s, chunk["text"]))

    # Add a tiny 0.25s breathing room at the end of each scene
    duration_sec = max(max_end + 0.25, 1.5)
    return SceneAudio(audio_path=out_path, duration_sec=duration_sec, word_timings=word_timings)


async def _generate_all_scenes(scenes: list[Scene], work_dir: Path) -> list[SceneAudio]:
    results: list[SceneAudio] = []
    for idx, scene in enumerate(scenes):
        out_path = work_dir / f"scene_{idx:02d}.mp3"
        sa = await _synthesize_scene(scene.narration, out_path)
        results.append(sa)
    return results


def build_voiceover_and_captions(
    scenes: list[Scene], work_dir: Path
) -> tuple[list[SceneAudio], Path]:
    """Generate per-scene edge-tts audio and a combined Shorts-style SRT subtitle file."""
    work_dir.mkdir(parents=True, exist_ok=True)
    scene_audios = asyncio.run(_generate_all_scenes(scenes, work_dir))

    srt_path = work_dir / "captions.srt"
    srt_lines: list[str] = []
    caption_idx = 1
    offset = 0.0

    for sa in scene_audios:
        # Group words into chunks of 2: big, fast captions that are readable on mute
        words = sa.word_timings
        for i in range(0, len(words), 2):
            chunk = words[i : i + 2]
            if not chunk:
                continue
            start = offset + chunk[0][0]
            end = offset + chunk[-1][1]
            text = " ".join(w[2] for w in chunk).upper()
            srt_lines.append(
                f"{caption_idx}\n"
                f"{_format_srt_time(start)} --> {_format_srt_time(end)}\n"
                f"{text}\n"
            )
            caption_idx += 1
        offset += sa.duration_sec

    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
    return scene_audios, srt_path
