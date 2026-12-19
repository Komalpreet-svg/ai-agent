from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from config import BASE_DIR, Config
from src.llm import ask_json, ask_llm, extract_json
from src.trend_finder import StoryCandidate

PROMPTS_DIR = BASE_DIR / "prompts"
RETENTION_NOTES = BASE_DIR / "data" / "retention_notes.md"


@dataclass
class Scene:
    narration: str
    visual_query: str
    on_screen_text: str
    beat: str = ""  # hook | context | example | twist | take | payoff | takeaway | loop ...
    # Step 10: our own designed visual for this scene instead of stock footage, e.g.
    # {"kind": "number", "value": "29%", "label": "more cancers found"}, {"kind": "diagram", "steps": [...]},
    # {"kind": "prompt", "prompt": "...", "answer": "..."} (type ①, filled from tip_test.json)
    card: dict | None = None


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
    short_type: str = "news"  # Step 2: smarter | changing | how | news

    @property
    def take_scene_index(self) -> int:
        """The scene where our own take is spoken (beat "take"), or -1. Step 8: you may record this line."""
        for i, s in enumerate(self.scenes):
            if s.beat in {"take", "own_take", "our take"}:
                return i
        return -1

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


def _load_example(short_type: str) -> str:
    """Step 6: one example script we like per Short type (prompts/examples/<type>.md)."""
    path = PROMPTS_DIR / "examples" / f"{short_type}.md"
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""


def _load_retention_notes() -> str:
    """Step 14: where real viewers dropped off in our published Shorts (written by --collect-metrics)."""
    return RETENTION_NOTES.read_text(encoding="utf-8").strip() if RETENTION_NOTES.exists() else ""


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


def _build_system_prompt(video_format: str, title_style: str, short_type: str = "news") -> str:
    from src.topic_bank import TYPE_INFO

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
        lo, hi = Config.short_word_range()
        length_rule = (
            f"Keep total narration between {lo} and {hi} words, divided into "
            "5 to 8 scenes. Each scene is ONE or two short sentences, max 18 words. Cut every filler word."
        )
        structure_rule = """NO FIXED FORMULA. Choose the shape that fits THIS story, and make it different
   from our recent Shorts (listed below). Possible shapes, not a checklist:
   question -> surprising answer -> why it matters; surprising example -> what's really going on;
   myth -> what's true; a tiny story with a twist; before -> after; "we tested it" -> result.
   Only these are fixed:
   - scene 1 (beat "hook") must grab attention in the first second: the viewer's own question, a surprising
     fact or a concrete scene, max 14 words. No intro, no greeting, no "In this video".
   - one everyday picture or comparison that makes the idea click.
   - our own take is SPOKEN in exactly one scene, tagged beat "take" (the creator may record that line in
     their own voice, so it must make sense on its own, max 18 words).
   - after the hook, every scene adds something new; no step-by-step lecturing.
   - the last line is a complete, satisfying sentence: a takeaway, a twist, a question for the viewer, or a
     line that flows back into the hook. Never end with "subscribe", "follow for more" or any call to action.
   Tag each scene's "beat" with what it does (hook, context, example, twist, payoff, takeaway, loop...)."""

    channel_rules = _load_channel_rules()
    rules_block = f"\nCHANNEL RULES (MUST FOLLOW):\n{channel_rules}\n" if channel_rules else ""
    info = TYPE_INFO.get(short_type)
    if info:
        rules_block += f"\nSHORT TYPE FOR THIS VIDEO: {info['label']}. {info['guide']}\n"
    example = _load_example(short_type)
    if example:
        rules_block += (
            "\nAN EXAMPLE SCRIPT WE LIKE FOR THIS TYPE (learn the clarity, tone and pacing; NEVER copy its "
            "facts, numbers, analogy, opening or ending):\n" + example + "\n"
        )
    from src.viral_research import load_viral_insights

    viral = load_viral_insights()
    if viral:
        rules_block += (
            "\nWHAT IS GOING VIRAL IN AI SHORTS NOW (use the patterns for your hook, title and pacing; never copy "
            "a title, and never trade honesty or fact-grounding for reach):\n" + viral + "\n"
        )
    retention = _load_retention_notes()
    if retention:
        rules_block += "\nWHERE REAL VIEWERS DROPPED OFF IN OUR SHORTS (fix this in your script):\n" + retention + "\n"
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
6b. PLAIN LANGUAGE (smart beginner): explain every technical word in the same sentence, or replace it with
   plain words. Use the STORY BRIEF's everyday analogy if it fits. At least one scene says what this changes
   for a student, a worker or daily life. The script answers the brief's question, and the answer is clear.
6c. CARDS (optional, our own designed visuals where stock footage can't help), set "card" on a scene:
   - {{"kind": "number", "value": "29%", "label": "2-4 words"}}: a key number counting up. The value must be
     said in that same scene's narration, exactly. Max 2 number cards per Short.
   - {{"kind": "diagram", "steps": ["Your question", "AI guesses next word", "Answer"]}}: 2-4 steps of max
     4 words, for how-it-works ideas. Max 1 per Short.
   - {{"kind": "prompt"}}: ONLY for "Use AI Smarter" with a TIP TEST: shows the real tested prompt and the real
     answer excerpt. Use it on the scene where the narration describes the prompt.
   Every other scene: "card": null.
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
      "on_screen_text": "2-5 word headline",
      "card": null
    }}
  ]
}}"""


class ScriptFormatError(ValueError):
    """The AI returned something that could not be parsed into a script."""


_extract_json = extract_json  # kept for older imports


_BRIEF_PROMPT = """You are the story editor of "Smarter With AI" (AI explained for students, working professionals
and curious beginners). BEFORE anyone writes a script, decide the angle. Use ONLY facts in the SOURCES
(and the TIP TEST, if given). If something isn't in them, don't say it.

Reply ONLY JSON:
{
  "surprise": "the one most surprising true fact or result, in plain words",
  "what_changed": "what happened or what is true, in one plain sentence",
  "why_viewer_cares": "what this changes for a student or professional, concretely",
  "question": "the ONE question the Short answers, phrased as the viewer would ask it",
  "answer": "the short, true answer to that question",
  "analogy": "one everyday analogy that is accurate (say where it stops being accurate)",
  "catch": "the limit, caveat or 'but' a fair explainer would mention",
  "our_take": "our original insight: why it matters or what to do with it (analysis, not advice)",
  "jargon_to_explain": ["technical words the script must explain or avoid"]
}"""


def _source_block(story: StoryCandidate) -> tuple[str, str]:
    sources = story.source_texts or [(story.url, story.article_text)]
    source_urls = ", ".join(url for url, _ in sources)
    blocks = "\n\n".join(f"--- SOURCE {i} ({url}) ---\n{text}" for i, (url, text) in enumerate(sources, start=1))
    return source_urls, blocks


def write_brief(story: StoryCandidate) -> dict:
    """Step 5: the angle finder. Saved as brief.json in the run folder."""
    source_urls, blocks = _source_block(story)
    brief = ask_json(_BRIEF_PROMPT, f"TOPIC / HEADLINE: {story.title}\nSOURCE URLS: {source_urls}\n\nSOURCES:\n{blocks}")
    if not isinstance(brief, dict):
        raise ScriptFormatError("The story brief was not a JSON object.")
    return brief


def parse_script(data: dict, story: StoryCandidate, title_style: str) -> VideoScript:
    """Turn the AI's JSON into a VideoScript (used by the writer and the editor)."""
    scenes = []
    for s in data.get("scenes", []):
        if not s.get("narration"):
            continue
        card = s.get("card")
        scenes.append(Scene(
            narration=s["narration"],
            visual_query=s.get("visual_query", "technology"),
            on_screen_text=str(s.get("on_screen_text", "")).strip(),
            beat=str(s.get("beat", "")).strip().lower(),
            card=card if isinstance(card, dict) and card.get("kind") else None,
        ))
    claims = [
        ClaimSource(claim=c.get("claim", "").strip(), source_url=c.get("source_url", story.url).strip())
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
        short_type=story.short_type,
    )


def attach_tip_cards(script: VideoScript, tip_test) -> None:
    """The prompt card always shows the REAL tested prompt and excerpt, never text the writer made up."""
    for scene in script.scenes:
        if scene.card and scene.card.get("kind") == "prompt":
            if tip_test is None:
                scene.card = None
            else:
                scene.card = {"kind": "prompt", "prompt": tip_test.prompt, "answer": tip_test.excerpt}


def generate_script(
    story: StoryCandidate,
    video_format: str = "short",
    title_style: str = "curiosity_gap",
    feedback: str = "",
    brief: dict | None = None,
    tip_test=None,
) -> VideoScript:
    """Generate a fact-grounded script with own_take and source-linked claims."""
    system_prompt = _build_system_prompt(video_format, title_style, story.short_type)
    source_urls, source_blocks = _source_block(story)
    user_prompt = (
        f"HEADLINE / TOPIC (as posted, may be loaded or one-sided): {story.title}\n"
        f"SOURCE URLS: {source_urls}\n"
        f"OUTLETS COVERING: {', '.join(story.outlets)} ({story.outlet_count} outlets, {story.upvotes} HN upvotes)\n\n"
        f"SOURCES:\n{source_blocks}\n"
    )
    if brief:
        user_prompt += "\nSTORY BRIEF (build the script on this angle):\n" + json.dumps(brief, indent=1, ensure_ascii=False) + "\n"
    if tip_test is not None:
        user_prompt += (
            "\nTIP TEST: we ran the tip on a real AI. Describe ONLY results listed here; never claim more. "
            "Cite it in claims with source_url \"tip_test.json\".\n" + tip_test.as_source_text()[:4000] + "\n"
        )
    if feedback:
        user_prompt += f"\nPREVIOUS DRAFT FAILED QUALITY CHECKS. FIX THESE ISSUES:\n{feedback}\n"

    raw = ask_llm(system_prompt, user_prompt, json_mode=True)
    try:
        data = extract_json(raw)
    except json.JSONDecodeError as exc:
        raise ScriptFormatError(f"AI reply was not valid JSON: {exc}") from exc
    script = parse_script(data, story, title_style)
    attach_tip_cards(script, tip_test)
    return script
