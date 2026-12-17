from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import time
import requests
from google import genai
from config import BASE_DIR, Config
from src.trend_finder import StoryCandidate


@dataclass
class Scene:
    narration: str
    visual_query: str
    on_screen_text: str
    beat: str = ""  # hook | promise | context | payoff | loop | takeaway


@dataclass
class ClaimSource:
    claim: str
    source_url: str


@dataclass
class VideoScript:
    topic: str
    title: str
    title_style: str
    description: str
    tags: list[str]
    own_take: str
    claims: list[ClaimSource]
    scenes: list[Scene]
    title_options: list[str] = field(default_factory=list)  # 2 alternative titles for the upload sheet
    pinned_comment: str = ""  # a question that invites comments, pinned after publishing

    @property
    def full_narration(self) -> str:
        return " ".join(s.narration.strip() for s in self.scenes if s.narration.strip())


def _load_channel_rules() -> str:
    rules_file = BASE_DIR / "RULES.md"
    if rules_file.exists():
        return rules_file.read_text(encoding="utf-8").strip()
    return ""


def _load_lessons() -> str:
    """Real results of published Shorts and what we learned (LESSONS.md, filled in by hand)."""
    lessons_file = BASE_DIR / "LESSONS.md"
    if lessons_file.exists():
        return lessons_file.read_text(encoding="utf-8").strip()
    return ""


def recent_openings_and_endings(limit: int = 10) -> list[tuple[str, str]]:
    """First and last narration lines of our most recent scripts (newest first, one per topic)."""
    out_dir = Path(Config.OUTPUT_DIR)
    seen_topics, pairs = set(), []
    # Runs that were rendered or hand-finished come first: those are the Shorts viewers actually saw.
    from src.cleanup import is_finished as _finished

    files = sorted(out_dir.glob("*/script.json"), reverse=True)
    files.sort(key=lambda f: not _finished(f.parent))
    for script_file in files:
        try:
            data = json.loads(script_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        scenes = [sc.get("narration", "").strip() for sc in data.get("scenes", []) if sc.get("narration")]
        topic = data.get("topic", script_file.parent.name)
        if not scenes or topic in seen_topics:
            continue
        seen_topics.add(topic)
        pairs.append((scenes[0], scenes[-1]))
        if len(pairs) >= limit:
            break
    return pairs


PRODUCT_NAMES = ("ChatGPT", "OpenAI", "Gemini", "Claude", "Copilot", "Meta AI", "Grok", "DeepSeek", "Midjourney")


def recent_titles(limit: int = 3) -> list[str]:
    """Titles of our most recent finished Shorts, newest first (for the topic-variety rule)."""
    from src.cleanup import is_finished

    out_dir = Path(Config.OUTPUT_DIR)
    titles, seen = [], set()
    for f in sorted(out_dir.glob("*/script.json"), reverse=True):
        if not is_finished(f.parent):
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        topic = data.get("topic", f.parent.name)
        if topic in seen:
            continue
        seen.add(topic)
        titles.append(data.get("title", ""))
        if len(titles) >= limit:
            break
    return titles


def overused_products(limit: int = 3) -> list[str]:
    """Products named in 2 or more of the last `limit` titles: don't name them again (RULES.md section 0)."""
    titles = recent_titles(limit)
    return [p for p in PRODUCT_NAMES if sum(p.lower() in t.lower() for t in titles) >= 2]


def _build_system_prompt(video_format: str, title_style: str) -> str:
    if video_format == "long":
        format_label = "long-form 16:9 YouTube video"
        length_rule = (
            "Keep total narration between 350 and 550 words, divided into 8 to 12 scenes "
            "of 1-3 sentences each."
        )
        structure_rule = """Tag every scene with a "beat":
   - scene 1 = "hook": the most surprising fact or a sharp question, max 16 words. No intro, no greeting.
   - scene 1 or 2 = "promise": tell the viewer exactly what they will understand by the end.
   - middle scenes = "context": the facts, in story order (problem -> what happened -> why it matters).
   - one of the last 2 scenes = "payoff": deliver what the promise said.
   - last scene = "takeaway": one clear, practical insight to remember. No "subscribe" / "stay tuned"."""
    else:
        format_label = "YouTube Short (9:16, 15-40 seconds)"
        length_rule = (
            "Keep total narration between 60 and 95 words (15-40 seconds spoken), divided into "
            "5 to 8 scenes. Each scene is ONE short sentence of 6-16 words. Cut every filler word."
        )
        structure_rule = """NO FIXED FORMULA. Choose the shape that fits THIS story, and make it different
   from our recent Shorts (listed below). Possible shapes, not a checklist:
   question -> surprising answer -> why it matters; surprising example -> what's really going on;
   myth -> what's true; a tiny story with a twist; before -> after; "we tested it" -> result.
   Only these are fixed:
   - scene 1 (beat "hook") must grab attention in the first second: the viewer's own question, a surprising
     fact or a concrete scene, max 14 words. No intro, no greeting, no "In this video".
   - one everyday picture or comparison that makes the idea click.
   - our own take is SPOKEN somewhere in the video, not only written in "own_take".
   - after the hook, every scene adds something new; no step-by-step lecturing.
   - the last line is a complete, satisfying sentence: a takeaway, a twist, a question for the viewer, or a
     line that flows back into the hook. Never end with "subscribe", "follow for more" or any call to action.
   Tag each scene's "beat" with what it does (hook, context, example, twist, payoff, takeaway, loop...)."""

    channel_rules = _load_channel_rules()
    rules_block = f"\nCHANNEL RULES (MUST FOLLOW):\n{channel_rules}\n" if channel_rules else ""
    lessons = _load_lessons()
    if lessons:
        rules_block += (
            "\nLESSONS FROM OUR PUBLISHED SHORTS (real viewer data; apply them, "
            "and do not repeat these mistakes):\n" + lessons + "\n"
        )

    recent = recent_openings_and_endings()
    if recent:
        rules_block += (
            "\nOUR RECENT SHORTS (do NOT reuse these openings, endings or their sentence patterns; "
            "e.g. if several end with \"So the next time...\" or \"Which brings us back...\", end differently):\n"
            + "\n".join(f"- opens: \"{a}\" | ends: \"{b}\"" for a, b in recent) + "\n"
        )
    overused = overused_products()
    if overused:
        rules_block += (
            f"\nTOPIC VARIETY: our recent titles already named {', '.join(overused)} too often. Do NOT put "
            f"{', '.join(overused)} in the title, the hook or the on-screen text, unless the whole story is only "
            "about it. AI is much more than one chatbot.\n"
        )

    return f"""You are a tech commentator writing a {format_label}.
{rules_block}
STRICT OUTPUT RULES:
1. FACT GROUNDING: Use ONLY facts present in the provided SOURCES. Do not invent statistics, quotes, or events.
   Every number, amount and unit (million vs billion, % etc.) must be copied exactly as the source states it.
2. NEUTRAL, MULTI-SIDED: Report facts neutrally. If something is one outlet's allegation or opinion,
   attribute it ("according to ..."). Where sources disagree, say so. Do not adopt a source's loaded framing.
3. OWN TAKE REQUIRED: Include a clear, original analysis ("own_take") of why this matters, trade-offs, or
   what happens next. It is analysis, not campaigning: no calls to action like "protect", "fight for", "support", "boycott".
4. CLAIMS WITH SOURCES: List EVERY factual claim (and every number) used in the narration in "claims",
   each with the exact source URL it came from, chosen only from the provided SOURCE URLs.
5. STRUCTURE: {structure_rule}
6. ON-SCREEN TEXT: each scene's "on_screen_text" is a 2-5 word headline that changes every scene. It may only
   use words and numbers that appear in that same scene's narration (never round up or change a number).
   Scene 1's on_screen_text is the visual hook for the very first frame. People scroll with the sound off, so it
   must make sense ON ITS OWN, without the narration: the viewer's question or a plain surprising fact
   (e.g. "Does ChatGPT waste water?"), never a fragment that needs the voice to make sense.
   Scene 1's visual_query names the hook's OBJECT, bright and tech-related (e.g. "smartphone chat app screen",
   "hands typing laptop bright"), never a person's emotion ("angry man", "confused woman", "shocked").
7. LENGTH: {length_rule}
8. TITLE STYLE: Write the title using the '{title_style}' style (under 60 chars, so it reads fully on a phone).
   The title must match what the video delivers. Also give 2 different "title_options" in other styles
   (same honesty rules: no clickbait the video doesn't pay off).
   "pinned_comment": one short, friendly question that invites viewers to share their own opinion or use case
   about this topic (not "like and subscribe").
9. YOUTUBE MONETIZATION: Zero profanity, zero financial/medical/legal advice ("you should buy", "guaranteed"), and honest metadata (3-5 relevant hashtags max).

Return ONLY valid JSON:
{{
  "title": "...",
  "title_options": ["...", "..."],
  "pinned_comment": "...",
  "description": "2-3 sentence summary in plain words; the first sentence says what the viewer learns. Credit the source outlets. Plus 3-4 specific hashtags",
  "tags": ["tech", "ai", "news"],
  "own_take": "Your 2-3 sentence original analysis",
  "claims": [
    {{"claim": "Factual statement from a source", "source_url": "https://..."}}
  ],
  "scenes": [
    {{
      "beat": "hook",
      "narration": "...",
      "visual_query": "2-4 keywords for Pexels photo search",
      "on_screen_text": "2-5 word headline"
    }}
  ]
}}"""


class ScriptFormatError(ValueError):
    """The AI returned something that could not be parsed into a script."""


def _extract_json(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(1)
    elif not cleaned.startswith("{"):
        # Tolerate a sentence before/after the JSON object.
        first, last = cleaned.find("{"), cleaned.rfind("}")
        if first != -1 and last > first:
            cleaned = cleaned[first : last + 1]
    return json.loads(cleaned)


def _call_gemini(system_prompt: str, user_prompt: str) -> str:
    """Call the main Gemini model; on "busy" errors retry, then fall back to the backup model."""
    if not Config.GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY is missing in .env")
    client = genai.Client(api_key=Config.GEMINI_API_KEY)
    models = [Config.GEMINI_MODEL]
    if Config.GEMINI_FALLBACK_MODEL and Config.GEMINI_FALLBACK_MODEL != Config.GEMINI_MODEL:
        models.append(Config.GEMINI_FALLBACK_MODEL)
    last_error: Exception | None = None
    for model in models:
        for attempt in range(3):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=f"{system_prompt}\n\n{user_prompt}",
                )
                if model != Config.GEMINI_MODEL:
                    print(f"   (used backup model {model})")
                return response.text or ""
            except Exception as exc:  # google.genai raises ServerError / ClientError
                message = str(exc)
                busy = any(code in message for code in ("503", "UNAVAILABLE", "500", "429"))
                if not busy:
                    raise
                last_error = exc
                if "PerDay" in message:
                    break  # daily quota: waiting won't help, try the backup model
                wait = 10 * (attempt + 1)
                print(f"   {model} is busy, retrying in {wait}s...")
                time.sleep(wait)
    raise RuntimeError(f"All Gemini models failed: {last_error}")


def _call_claude(system_prompt: str, user_prompt: str) -> str:
    import anthropic

    if not Config.ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY is missing in .env")
    client = anthropic.Anthropic(api_key=Config.ANTHROPIC_API_KEY)
    response = client.beta.messages.create(
        model=Config.ANTHROPIC_MODEL,
        max_tokens=16000,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
        output_config={"effort": "medium"},
        # If a safety classifier declines, the API retries on a fallback model inside the same call.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude declined to write this script; try a different story.")
    return "".join(b.text for b in response.content if b.type == "text")


def _call_ollama(system_prompt: str, user_prompt: str) -> str:
    url = f"{Config.OLLAMA_BASE_URL.rstrip('/')}/api/generate"
    payload = {
        "model": Config.OLLAMA_MODEL,
        "prompt": f"{system_prompt}\n\n{user_prompt}",
        "stream": False,
        "format": "json",
    }
    resp = requests.post(url, json=payload, timeout=120)
    resp.raise_for_status()
    return resp.json().get("response", "")


def generate_script(
    story: StoryCandidate,
    video_format: str = "short",
    title_style: str = "curiosity_gap",
    feedback: str = "",
) -> VideoScript:
    """Generate a fact-grounded script with own_take and source-linked claims."""
    system_prompt = _build_system_prompt(video_format, title_style)
    sources = story.source_texts or [(story.url, story.article_text)]
    source_urls = ", ".join(url for url, _ in sources)
    source_blocks = "\n\n".join(
        f"--- SOURCE {i} ({url}) ---\n{text}" for i, (url, text) in enumerate(sources, start=1)
    )
    user_prompt = (
        f"HEADLINE (as posted, may be loaded or one-sided): {story.title}\n"
        f"SOURCE URLS: {source_urls}\n"
        f"OUTLETS COVERING: {', '.join(story.outlets)} ({story.outlet_count} outlets, {story.upvotes} HN upvotes)\n\n"
        f"SOURCES:\n{source_blocks}\n"
    )
    if feedback:
        user_prompt += f"\nPREVIOUS DRAFT FAILED QUALITY CHECKS. FIX THESE ISSUES:\n{feedback}\n"

    if Config.LLM_PROVIDER == "claude":
        raw = _call_claude(system_prompt, user_prompt)
    elif Config.LLM_PROVIDER == "gemini":
        raw = _call_gemini(system_prompt, user_prompt)
    elif Config.LLM_PROVIDER == "ollama":
        raw = _call_ollama(system_prompt, user_prompt)
    else:
        raise ValueError(f"Unsupported LLM_PROVIDER: {Config.LLM_PROVIDER}")

    try:
        data = _extract_json(raw)
    except json.JSONDecodeError as exc:
        raise ScriptFormatError(f"AI reply was not valid JSON: {exc}") from exc
    scenes = [
        Scene(
            narration=s["narration"],
            visual_query=s.get("visual_query", "technology"),
            on_screen_text=s.get("on_screen_text", "").strip(),
            beat=str(s.get("beat", "")).strip().lower(),
        )
        for s in data.get("scenes", [])
        if s.get("narration")
    ]
    claims = [
        ClaimSource(
            claim=c.get("claim", "").strip(),
            source_url=c.get("source_url", story.url).strip(),
        )
        for c in data.get("claims", [])
        if c.get("claim")
    ]

    return VideoScript(
        topic=story.title,
        title=data.get("title", story.title[:60]),
        title_style=title_style,
        description=data.get("description", story.title),
        tags=data.get("tags", ["tech"]),
        own_take=data.get("own_take", "").strip(),
        claims=claims,
        scenes=scenes,
        title_options=[str(t).strip() for t in data.get("title_options", []) if str(t).strip()][:2],
        pinned_comment=str(data.get("pinned_comment", "")).strip(),
    )
