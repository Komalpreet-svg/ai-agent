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


def _merge_split_tokens(words: list[tuple[float, float, str]]) -> list[tuple[float, float, str]]:
    """The voice engine can split one written word into pieces ("GPT-6.3" -> "GPT-6", ".", "3";
    "2.6%" -> "2", ".", "6%"). Join them back so captions show the word as written."""
    merged: list[tuple[float, float, str]] = []
    for start, end, text in words:
        if merged:
            p_start, _, p_text = merged[-1]
            punctuation_only = all(not ch.isalnum() for ch in text)
            decimal_part = p_text.endswith(".") and text[:1].isdigit() and p_text[-2:-1].isdigit()
            if punctuation_only or decimal_part or text[:1] in ".,%":
                merged[-1] = (p_start, end, p_text + text)
                continue
        merged.append((start, end, text))
    return merged


# --- Gemini TTS (official Google API) ---------------------------------------------------------
GEMINI_PCM_RATE = 24000  # Gemini TTS returns 16-bit mono PCM at 24 kHz


def _estimate_word_timings(text: str, speech_start: float, speech_end: float) -> list[tuple[float, float, str]]:
    """Gemini gives no word timestamps: spread words over the spoken part, weighted by length,
    with a little extra time after punctuation (where speakers pause)."""
    words = text.split()
    if not words:
        return []
    weights = [len(w.strip(".,!?;:\"'")) + 2 + (3 if w[-1] in ".,!?;:" else 0) for w in words]
    total = sum(weights)
    span = max(speech_end - speech_start, 0.1)
    timings, t = [], speech_start
    for w, wt in zip(words, weights):
        dur = span * wt / total
        timings.append((t, t + dur, w))
        t += dur
    return timings


def _speech_bounds(pcm: bytes, rate: int) -> tuple[float, float]:
    """Find where speech starts/ends (skip silent padding at both ends)."""
    import array

    samples = array.array("h", pcm)
    threshold = 500
    window = rate // 100  # 10 ms
    first, last = 0, len(samples)
    for i in range(0, len(samples), window):
        if max(map(abs, samples[i : i + window]), default=0) > threshold:
            first = i
            break
    for i in range(len(samples) - window, 0, -window):
        if max(map(abs, samples[i : i + window]), default=0) > threshold:
            last = i + window
            break
    return first / rate, last / rate


def _synthesize_scene_gemini(text: str, out_path: Path) -> SceneAudio:
    import wave

    from google import genai
    from google.genai import types

    if not Config.GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY is missing in .env")
    client = genai.Client(api_key=Config.GEMINI_API_KEY)
    resp = client.models.generate_content(
        model=Config.GEMINI_TTS_MODEL,
        contents=text,  # text only: style instructions get read aloud by this model
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=Config.GEMINI_TTS_VOICE)
                )
            ),
        ),
    )
    pcm = resp.candidates[0].content.parts[0].inline_data.data
    if not pcm:
        raise RuntimeError("Gemini TTS returned no audio")
    with wave.open(str(out_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(GEMINI_PCM_RATE)
        w.writeframes(pcm)
    start, end = _speech_bounds(pcm, GEMINI_PCM_RATE)
    duration_sec = max(end + 0.25, 1.5)
    return SceneAudio(out_path, duration_sec, _estimate_word_timings(text, start, end))


def _with_rate_limit_retry(fn, *args, tries: int = 5):
    """The free tier allows only a few voice requests per minute: on a 429, wait and try again."""
    import re
    import time

    for attempt in range(1, tries + 1):
        try:
            return fn(*args)
        except Exception as exc:
            msg = str(exc)
            # Daily quota (free tier: 10 voice requests/day): waiting won't help, fail fast to the fallback voice.
            if "429" not in msg or "PerDay" in msg or attempt == tries:
                raise
            m = re.search(r"retry(?:Delay)?\D{0,10}(\d+(?:\.\d+)?)s", msg)
            wait = min(float(m.group(1)) + 2 if m else 20.0 * attempt, 65.0)
            print(f"   Voice rate limit reached; waiting {wait:.0f}s (attempt {attempt}/{tries})...")
            time.sleep(wait)


def _generate_all_scenes_gemini(scenes: list[Scene], work_dir: Path) -> list[SceneAudio]:
    return [
        _with_rate_limit_retry(_synthesize_scene_gemini, scene.narration, work_dir / f"scene_{idx:02d}.wav")
        for idx, scene in enumerate(scenes)
    ]


def build_voiceover_and_captions(
    scenes: list[Scene], work_dir: Path
) -> tuple[list[SceneAudio], Path]:
    """Generate per-scene voice audio (Gemini, or edge-tts fallback) and a Shorts-style SRT file.

    The whole video always uses ONE voice: if Gemini fails on any scene, every scene is redone with edge-tts.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    scene_audios = None
    if Config.TTS_PROVIDER == "gemini":
        try:
            scene_audios = _generate_all_scenes_gemini(scenes, work_dir)
            print(f"   Voice: Gemini '{Config.GEMINI_TTS_VOICE}'")
        except Exception as exc:
            print(f"   Gemini voice failed ({str(exc)[:120]}); using edge-tts '{Config.TTS_VOICE}' for the whole video.")
    if scene_audios is None:
        scene_audios = asyncio.run(_generate_all_scenes(scenes, work_dir))
        print(f"   Voice: edge-tts '{Config.TTS_VOICE}'")

    srt_path = work_dir / "captions.srt"
    srt_lines: list[str] = []
    caption_idx = 1
    offset = 0.0

    for sa in scene_audios:
        # Group words into chunks of 2: big, fast captions that are readable on mute
        words = _merge_split_tokens(sa.word_timings)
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
