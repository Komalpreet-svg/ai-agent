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


# --- ElevenLabs (Step 8: your cloned voice) -----------------------------------------------------------
def _alignment_to_words(alignment: dict) -> list[tuple[float, float, str]]:
    """ElevenLabs gives a time per character: join characters into words."""
    chars = alignment.get("characters", [])
    starts = alignment.get("character_start_times_seconds", [])
    ends = alignment.get("character_end_times_seconds", [])
    words: list[tuple[float, float, str]] = []
    cur, cur_start, cur_end = "", 0.0, 0.0
    for ch, st, en in zip(chars, starts, ends):
        if ch.isspace():
            if cur:
                words.append((cur_start, cur_end, cur))
            cur = ""
            continue
        if not cur:
            cur_start = st
        cur += ch
        cur_end = en
    if cur:
        words.append((cur_start, cur_end, cur))
    return words


def _synthesize_scene_elevenlabs(text: str, out_path: Path) -> SceneAudio:
    import base64

    import requests

    if not Config.ELEVENLABS_API_KEY or not Config.ELEVENLABS_VOICE_ID:
        raise ValueError("ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID must be set in .env")
    resp = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{Config.ELEVENLABS_VOICE_ID}/with-timestamps",
        params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": Config.ELEVENLABS_API_KEY, "Content-Type": "application/json"},
        json={"text": text, "model_id": Config.ELEVENLABS_MODEL},
        timeout=60,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"ElevenLabs {resp.status_code}: {resp.text[:200]}")
    data = resp.json()
    out_path.write_bytes(base64.b64decode(data["audio_base64"]))
    words = _alignment_to_words(data.get("alignment") or data.get("normalized_alignment") or {})
    end = words[-1][1] if words else 1.25
    return SceneAudio(out_path, max(end + 0.25, 1.5), words)


def _generate_all_scenes_elevenlabs(scenes: list[Scene], work_dir: Path) -> list[SceneAudio]:
    return [
        _synthesize_scene_elevenlabs(scene.narration, work_dir / f"scene_{idx:02d}.mp3")
        for idx, scene in enumerate(scenes)
    ]


# --- Your own recorded line (Step 8, Option B hybrid) --------------------------------------------------
RECORDING_EXTS = (".m4a", ".mp3", ".wav", ".aac", ".caf", ".ogg", ".mov", ".mp4")


def find_own_take_recording(run_dir: Path) -> Path | None:
    """own_take.m4a (or .mp3/.wav/...) dropped into the run folder."""
    for ext in RECORDING_EXTS:
        path = run_dir / f"own_take{ext}"
        if path.exists() and path.stat().st_size > 1000:
            return path
    return None


def recorded_scene_audio(recording: Path, text: str, out_path: Path) -> SceneAudio:
    """Clean your phone recording (trim silence, mono 24 kHz) and estimate caption timings for its words."""
    import subprocess
    import wave

    from src.video_builder import _ffmpeg_binary

    trim = (
        "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
        "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.1,areverse,"
        "highpass=f=80,loudnorm=I=-16:TP=-1.5"
    )
    result = subprocess.run(
        [_ffmpeg_binary(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(recording),
         "-vn", "-af", trim, "-ac", "1", "-ar", str(GEMINI_PCM_RATE), "-sample_fmt", "s16", str(out_path)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Could not read your recording {recording.name}: {result.stderr[:200]}")
    with wave.open(str(out_path), "rb") as w:
        pcm = w.readframes(w.getnframes())
    start, end = _speech_bounds(pcm, GEMINI_PCM_RATE)
    return SceneAudio(out_path, max(end + 0.25, 1.5), _estimate_word_timings(text, start, end))


# --- Captions ----------------------------------------------------------------------------------------
def _caption_chunks(scene_audios: list[SceneAudio], size: int = 2) -> list[list[tuple[float, float, str]]]:
    """Words in groups of `size`, with times on the whole-video clock."""
    chunks, offset = [], 0.0
    for sa in scene_audios:
        words = [(offset + a, offset + b, w) for a, b, w in _merge_split_tokens(sa.word_timings)]
        chunks += [words[i : i + size] for i in range(0, len(words), size) if words[i : i + size]]
        offset += sa.duration_sec
    return chunks


def write_srt(scene_audios: list[SceneAudio], srt_path: Path) -> Path:
    lines = []
    for n, chunk in enumerate(_caption_chunks(scene_audios), start=1):
        text = " ".join(w[2] for w in chunk).upper()
        lines.append(f"{n}\n{_format_srt_time(chunk[0][0])} --> {_format_srt_time(chunk[-1][1])}\n{text}\n")
    srt_path.write_text("\n".join(lines), encoding="utf-8")
    return srt_path


def _ass_time(seconds: float) -> str:
    cs = int(round(max(seconds, 0) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")")


# Active word colour (ASS colours are &HAABBGGRR): brand yellow (255, 230, 0).
ASS_ACTIVE = "&H0000E6FF&"
ASS_FONT = "Avenir Next"  # same font as before; libass falls back on other systems


def write_karaoke_ass(scene_audios: list[SceneAudio], ass_path: Path, video_format: str = "short") -> Path:
    """Step 11: karaoke captions. Each 2-word group pops in; the word being spoken turns yellow.

    Shorts: centred at ~68% of the height, clear of YouTube's bottom bar and side buttons.
    """
    is_long = video_format == "long"
    w, h = (1920, 1080) if is_long else (1080, 1920)
    font_size = 64 if is_long else 84
    margin_v = 70 if is_long else 560
    margin_lr = 120 if is_long else 150
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{ASS_FONT},{font_size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H90000000,-1,0,0,0,100,100,0,0,1,6,3,2,{margin_lr},{margin_lr},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for chunk in _caption_chunks(scene_audios):
        words = [_ass_escape(wd.upper()) for _, _, wd in chunk]
        chunk_end = chunk[-1][1]
        for i, (start, _, _) in enumerate(chunk):
            end = chunk[i + 1][0] if i + 1 < len(chunk) else chunk_end
            if end - start < 0.02:
                continue
            parts = [f"{{\\c{ASS_ACTIVE}}}{wd}{{\\c&H00FFFFFF&}}" if j == i else wd for j, wd in enumerate(words)]
            pop = "{\\fscx118\\fscy118\\t(0,90,\\fscx100\\fscy100)}" if i == 0 else ""
            events.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Cap,,0,0,0,,{pop}{' '.join(parts)}")
    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return ass_path


PROVIDERS = {
    "elevenlabs": ("ElevenLabs (your voice)", _generate_all_scenes_elevenlabs),
    "gemini": ("Gemini", _generate_all_scenes_gemini),
}


def build_voiceover_and_captions(
    scenes: list[Scene],
    work_dir: Path,
    video_format: str = "short",
    own_take: tuple[int, Path] | None = None,
) -> tuple[list[SceneAudio], Path]:
    """Generate per-scene voice audio and captions. Returns (scene audios, caption file).

    Voice: TTS_PROVIDER (elevenlabs or gemini), with edge-tts as the fallback. The whole video always uses ONE
    synthetic voice: if the chosen voice fails on any scene, every scene is redone with edge-tts.
    own_take = (scene index, your recording): that one scene uses your real voice (Step 8, Option B).
    Captions: karaoke .ass (Step 11) when KARAOKE_CAPTIONS=1, else .srt. The .srt is always written too.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    scene_audios = None
    provider = PROVIDERS.get(Config.TTS_PROVIDER)
    if provider:
        label, generate = provider
        try:
            scene_audios = generate(scenes, work_dir)
            print(f"   Voice: {label}")
        except Exception as exc:
            print(f"   {label} voice failed ({str(exc)[:120]}); using edge-tts '{Config.TTS_VOICE}' for the whole video.")
    if scene_audios is None:
        scene_audios = asyncio.run(_generate_all_scenes(scenes, work_dir))
        print(f"   Voice: edge-tts '{Config.TTS_VOICE}'")

    if own_take is not None:
        idx, recording = own_take
        if 0 <= idx < len(scene_audios):
            try:
                scene_audios[idx] = recorded_scene_audio(recording, scenes[idx].narration, work_dir / f"scene_{idx:02d}_own.wav")
                print(f"   Scene {idx + 1} uses your own recording ({recording.name}).")
            except Exception as exc:
                print(f"   Your recording could not be used ({exc}); scene {idx + 1} keeps the AI voice.")

    srt_path = write_srt(scene_audios, work_dir / "captions.srt")
    if Config.KARAOKE_CAPTIONS:
        return scene_audios, write_karaoke_ass(scene_audios, work_dir / "captions.ass", video_format)
    return scene_audios, srt_path
