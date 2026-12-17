"""Choose the hook scene's pictures so the first second of a Short works with the sound off.

Why this exists (LESSONS.md, lessons 3, 7, 11-13): the first frame decides whether people stay.
Short #4's first frame was a dark stock photo of a man screaming at a keyboard: no AI visible,
and 8 of 10 viewers swiped away. Writing the lesson down didn't stop that, so this module enforces it:

1. Brightness: dark photos are dropped (measured, no AI needed).
2. Fit: one Gemini vision call rates every remaining photo. Does it show what the hook is about?
   Is it obviously about AI or tech with the sound off? Is it just a person reacting?
   Is there anything unsafe (cheating, violence, logos, real brands)?
3. The best photos go first. A short report is saved, and a human still looks at first_frame.png.
"""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import json
from pathlib import Path
import re

from PIL import Image, ImageStat

from config import Config

MIN_BRIGHTNESS = 70      # mean luminance 0-255. Short #4's gamer photo: 34 (failed). Short #2's kettle: 62 →
                         # borderline, but it showed the object; 70 keeps moody-but-clear photos ranked lower, not banned
MIN_FIT_SCORE = 6        # 0-10 from the vision check


@dataclass
class PictureVerdict:
    path: Path
    brightness: float
    score: float = -1.0          # vision score 0-10, -1 = not rated
    note: str = ""

    @property
    def bright_enough(self) -> bool:
        return self.brightness >= MIN_BRIGHTNESS


def brightness(path: Path) -> float:
    """Mean luminance of the middle 80% of the picture (what the 9:16 crop mostly shows)."""
    with Image.open(path) as img:
        img = img.convert("L")
        w, h = img.size
        img = img.crop((int(w * 0.1), int(h * 0.1), int(w * 0.9), int(h * 0.9)))
        img.thumbnail((256, 256))
        return float(ImageStat.Stat(img).mean[0])


def _small_jpeg(path: Path) -> bytes:
    with Image.open(path) as img:
        img = img.convert("RGB")
        img.thumbnail((512, 512))
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=80)
        return buf.getvalue()


_VISION_PROMPT = """You are choosing the FIRST FRAME of a YouTube Short about AI for beginners.
Viewers scroll fast with the sound off: in under a second the picture must show what the video is about.

Hook headline on screen: "{headline}"
Hook sentence spoken: "{narration}"

Rate each of the {n} photos (numbered from 0 in the order given) from 0 to 10:
- 8-10: the hook's OBJECT is the main subject and fills much of the frame (e.g. a phone or laptop screen
  with a chat app, hands typing a prompt, glasses of water for a water question), and a viewer would
  guess it is about AI, apps, phones or computers.
- 4-6: related, but the object is small, or the AI/tech angle is not obvious.
- 0-4: the main subject is a person's face or emotion (yelling, shocked, confused, holding their head),
  even if a device is visible: that is a stock reaction, not the object. Also 0-3 for unrelated scenes
  or photos that look like a different kind of video (gaming setups, sports, fitness).
The photo must show the SAME subject as the hook, not a lookalike: a dental or teeth X-ray for a breast-cancer
story, a server room for a phone story, or a robot for a chatbot story is a mismatch and scores 0-3.
Score 0 if it shows cheating, violence, weapons, blood, nudity, readable brand logos or a real company's product branding.

Reply with ONLY JSON: [{{"i": 0, "score": 7, "why": "five words max"}}, ...]"""


def _rate_with_gemini(paths: list[Path], headline: str, narration: str) -> dict[int, tuple[float, str]]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=Config.GEMINI_API_KEY)
    parts: list = [_VISION_PROMPT.format(headline=headline, narration=narration, n=len(paths))]
    for p in paths:
        parts.append(types.Part.from_bytes(data=_small_jpeg(p), mime_type="image/jpeg"))
    last_error: Exception | None = None
    for model in [Config.GEMINI_MODEL, Config.GEMINI_FALLBACK_MODEL]:
        if not model:
            continue
        try:
            text = client.models.generate_content(model=model, contents=parts).text or ""
            match = re.search(r"\[.*\]", text, re.S)
            rows = json.loads(match.group(0)) if match else []
            return {int(r["i"]): (float(r["score"]), str(r.get("why", ""))) for r in rows}
        except Exception as exc:  # busy model or bad JSON: try the backup, then give up
            last_error = exc
    raise RuntimeError(f"vision check failed: {last_error}")


def rank_hook_pictures(
    candidates: list[Path], headline: str, narration: str, keep: int = 3
) -> tuple[list[Path], str]:
    """Return the best `keep` pictures for the hook scene (best first) and a readable report.

    Never returns an empty list if there were candidates: a weak picture is flagged in the
    report instead, so a human can swap it before uploading.
    """
    verdicts = [PictureVerdict(p, brightness(p)) for p in candidates]
    bright = [v for v in verdicts if v.bright_enough]
    for v in verdicts:
        if not v.bright_enough:
            v.note = "too dark"

    to_rate = bright or verdicts  # if everything is dark, still rate them so we pick the least bad
    rated = False
    if Config.GEMINI_API_KEY and to_rate:
        try:
            scores = _rate_with_gemini([v.path for v in to_rate], headline, narration)
            for i, v in enumerate(to_rate):
                if i in scores:
                    v.score, why = scores[i]
                    v.note = (v.note + "; " if v.note else "") + why
            rated = True
        except Exception as exc:
            print(f"   [FirstFrame] {exc}; ranking by brightness only")

    def key(v: PictureVerdict) -> tuple:
        return (v.bright_enough, v.score, v.brightness)

    ordered = sorted(verdicts, key=key, reverse=True)
    best = ordered[0] if ordered else None

    lines = [f"First-frame check for: \"{headline}\""]
    for v in ordered:
        score = f"{v.score:.0f}/10" if v.score >= 0 else "not rated"
        lines.append(f"  {v.path.name}: brightness {v.brightness:.0f}, fit {score}  {v.note}")
    if best is None:
        lines.append("RESULT: no photos found; the hook uses a plain background. Replace it by hand.")
    elif not best.bright_enough:
        lines.append("RESULT: WARNING - every photo is dark. Find a brighter picture before uploading.")
    elif rated and best.score < MIN_FIT_SCORE:
        lines.append("RESULT: WARNING - no photo clearly shows the hook. Find a better picture before uploading.")
    elif not rated:
        lines.append("RESULT: bright enough, but the fit was not checked. Look at first_frame.png yourself.")
    else:
        lines.append(f"RESULT: OK - using {best.path.name}. Still look at first_frame.png before uploading.")
    return [v.path for v in ordered[:keep]], "\n".join(lines)
