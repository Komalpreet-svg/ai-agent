from __future__ import annotations

from dataclasses import dataclass
import re
from config import Config
from src.script_writer import VideoScript
from src.store import get_recent_videos

# Real advice-giving only. Reporting ("Microsoft will invest in...") and disclaimers are fine.
ADVICE_PATTERNS = [
    r"\b(you should (buy|sell|invest|short)|buy (this|the) (stock|coin|token)|invest (now|today))\b",
    r"\b(guaranteed (profit|returns?)|get rich|100% cure|miracle cure)\b",
    r"\b(fuck|shit|bitch|asshole|cunt)\b",
]

WEAK_HOOK_PATTERNS = [
    r"^(hey guys|hi guys|what's up|welcome back|hello everyone|in this video|today we)\b",
]

# Endings that break the Shorts loop or waste the last seconds.
WEAK_ENDING_PATTERNS = [
    r"\b(subscribe|like and|stay informed|stay tuned|follow for|let me know|comment below|see you)\b",
]

# Campaign-style wording: the channel analyses, it doesn't campaign.
ADVOCACY_PATTERNS = [
    r"\b(protect|defend|fight for|stand up for|boycott|we must|don't let|sign the|call your)\b",
]

MAGNITUDES = {"thousand", "million", "billion", "trillion", "percent"}


@dataclass
class QualityResult:
    passed: bool
    issues: list[str]
    warnings: list[str]

    def format_report(self) -> str:
        status = "PASS" if self.passed else "FAIL"
        lines = [f"Quality & Monetization Check: {status}"]
        if self.issues:
            lines.append("Blocking Issues:")
            lines.extend(f"- {i}" for i in self.issues)
        if self.warnings:
            lines.append("Warnings:")
            lines.extend(f"- {w}" for w in self.warnings)
        return "\n".join(lines)


def _word_set(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{4,}", text.lower()))


def number_tokens(text: str) -> set[str]:
    """Numbers (commas removed) and magnitude words like million/billion, singular form."""
    lowered = text.lower()
    tokens = {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", lowered)}
    tokens = {t for t in tokens if t}
    for word in re.findall(r"[a-z]+", lowered):
        singular = word[:-1] if word.endswith("s") else word
        if singular in MAGNITUDES:
            tokens.add(singular)
    if "%" in lowered:
        tokens.add("percent")
    return tokens


def run_quality_checks(
    script: VideoScript,
    video_format: str,
    source_text: str = "",
    source_urls: list[str] | None = None,
) -> QualityResult:
    """Check length, hook, ending, variety, fact grounding, sources, repetition, wording."""
    issues: list[str] = []
    warnings: list[str] = []

    narration = script.full_narration
    word_count = len(narration.split())
    scenes = script.scenes
    is_short = video_format != "long"

    # 1. Length & scene count
    if is_short:
        lo, hi = Config.short_word_range()
        if word_count < lo or word_count > hi:
            issues.append(f"Short narration is {word_count} words (expected {lo}-{hi}).")
        if not 5 <= len(scenes) <= 8:
            issues.append(f"Short has {len(scenes)} scenes (expected 5-8).")
        long_lines = [i + 1 for i, s in enumerate(scenes) if len(s.narration.split()) > 18]
        if long_lines:
            issues.append(f"Scene(s) {long_lines} are over 18 words; keep each Short line punchy.")
        # (with SHORT_LENGTH=longer, 90-130 words still fit 5-8 scenes of up to 18 words)
    else:
        if word_count < 350 or word_count > 550:
            issues.append(f"Long video narration is {word_count} words (expected 350-550).")
        if not 8 <= len(scenes) <= 12:
            issues.append(f"Long video has {len(scenes)} scenes (expected 8-12).")

    # 2. Hook
    first_line = scenes[0].narration.strip() if scenes else ""
    hook_words = len(first_line.split())
    if hook_words < 4:
        issues.append("Opening hook is too short.")
    elif hook_words > (14 if is_short else 16):
        issues.append(f"Opening hook is {hook_words} words; it must land in 1-3 seconds.")
    for pat in WEAK_HOOK_PATTERNS:
        if re.search(pat, first_line, re.IGNORECASE):
            issues.append(f"Weak/generic opening hook detected: '{first_line[:40]}'")

    # 3. Story shape: no fixed formula. Only the hook position and a real ending are required.
    beats = [s.beat for s in scenes]
    if scenes and beats[0] != "hook":
        issues.append("Scene 1 must be the hook.")
    last_line = scenes[-1].narration if scenes else ""
    if last_line and not re.search(r"[.!?]['\"”’)]*\s*$", last_line.strip()):
        issues.append("The last line is unfinished; end on a complete sentence.")
    if not is_short and beats[-1:] != ["takeaway"]:
        warnings.append("Last long-form scene should be a clear 'takeaway'.")
    # First frame (LESSONS 7, 11): the hook picture must show the object, not a person reacting.
    if scenes:
        emotion = re.search(
            r"\b(angry|yell\w*|scream\w*|shout\w*|confused|shocked|surprised|frustrated|stressed|sad|happy|"
            r"crying|reaction|reacting|holding head|facepalm)\b",
            scenes[0].visual_query, re.IGNORECASE)
        if emotion:
            warnings.append(f"Scene 1 picture search '{scenes[0].visual_query}' asks for an emotion "
                            f"('{emotion.group(0)}'); search for the hook's object instead.")
        if len(scenes[0].on_screen_text.split()) < 3:
            warnings.append("Scene 1 headline is very short; check it makes sense with the sound off.")
    # Topic variety (RULES.md section 0): at most 1 Short in 3 names the same product.
    try:
        from src.script_writer import overused_products, recent_titles

        if script.title not in recent_titles():
            hook = f"{script.title} {first_line}".lower()
            for product in overused_products():
                if product.lower() in hook:
                    warnings.append(f"'{product}' is in 2 of our last 3 titles; choose another angle or product "
                                    "(at most 1 Short in 3 names it).")
    except Exception:
        pass
    # Variety: don't open or end the way a recent Short did (inauthentic-content risk).
    try:
        from src.script_writer import recent_openings_and_endings

        def _start(text: str) -> str:
            return " ".join(re.findall(r"[a-z']+", text.lower())[:3])

        recent = [pair for pair in recent_openings_and_endings() if pair[0].strip() != first_line]
        if last_line and _start(last_line) in {_start(end) for _, end in recent}:
            warnings.append(f"Ending starts like a recent Short ('{_start(last_line)}...'); vary it.")
        if first_line and _start(first_line) in {_start(start) for start, _ in recent}:
            warnings.append(f"Hook starts like a recent Short ('{_start(first_line)}...'); vary it.")
    except Exception:  # the variety check must never block a script on its own
        pass
    for pat in WEAK_ENDING_PATTERNS:
        m = re.search(pat, last_line, re.IGNORECASE)
        if m:
            issues.append(f"Ending uses a call-to-action ('{m.group(0)}'); end on content instead.")

    # 4. On-screen text: present, short, and only numbers the scene actually says
    for idx, s in enumerate(scenes, start=1):
        words = len(s.on_screen_text.split())
        if words == 0:
            issues.append(f"Scene {idx} has no on-screen text.")
            continue
        if words > 6:
            issues.append(f"Scene {idx} on-screen text is {words} words (max 5-6).")
        extra = number_tokens(s.on_screen_text) - number_tokens(s.narration)
        if extra:
            issues.append(
                f"Scene {idx} on-screen text '{s.on_screen_text}' shows {sorted(extra)} "
                f"which the narration doesn't say."
            )

    # 4b. Our take is spoken in one scene tagged "take" (Steps 6 and 8)
    if is_short and script.take_scene_index < 0:
        issues.append("No scene has beat \"take\": our own take must be SPOKEN in one scene tagged \"take\".")

    # 4c. Cards (Step 10): numbers exactly as narrated, small diagrams, prompt cards only from a real tip test
    number_cards = 0
    for idx, s in enumerate(scenes, start=1):
        card = s.card or {}
        kind = card.get("kind")
        if not kind:
            continue
        if kind == "number":
            number_cards += 1
            value = str(card.get("value", "")).strip()
            if not value or not number_tokens(value):
                issues.append(f"Scene {idx} number card has no number ('{value}').")
            elif not number_tokens(value) <= number_tokens(s.narration):
                issues.append(f"Scene {idx} number card shows '{value}', which that scene's narration doesn't say.")
            if len(str(card.get("label", "")).split()) > 5:
                issues.append(f"Scene {idx} number card label is too long (max 4-5 words).")
        elif kind == "diagram":
            steps = card.get("steps") or []
            if not 2 <= len(steps) <= 4 or any(len(str(st).split()) > 5 for st in steps):
                issues.append(f"Scene {idx} diagram needs 2-4 steps of max 4 words each.")
        elif kind == "prompt":
            if not card.get("prompt"):
                issues.append(f"Scene {idx} prompt card has no tested prompt (only allowed with a tip test).")
        else:
            issues.append(f"Scene {idx} has an unknown card kind '{kind}'.")
    if number_cards > 2:
        issues.append(f"{number_cards} number cards; use at most 2 per Short.")

    # 5. Fact grounding: every number in the narration must be in the sources and in the claims list
    narration_numbers = number_tokens(narration)
    if source_text:
        missing = narration_numbers - number_tokens(source_text)
        if missing:
            issues.append(f"Numbers/amounts not found in any source: {sorted(missing)}")
    claim_numbers = number_tokens(" ".join(c.claim for c in script.claims))
    unlisted = {n for n in narration_numbers - claim_numbers if n not in MAGNITUDES}
    if unlisted:
        issues.append(f"Numbers used in narration but missing from the claims list: {sorted(unlisted)}")

    # 6. Sources / claims
    if not script.claims:
        issues.append("No factual claims with source links listed.")
    else:
        allowed_local = {u for u in (source_urls or []) if not u.startswith("http")}  # e.g. tip_test.json
        bad_urls = [c.claim for c in script.claims if not c.source_url.startswith("http")
                    and c.source_url not in allowed_local]
        if bad_urls:
            issues.append(f"{len(bad_urls)} claim(s) missing valid http(s) source URLs.")
        if source_urls:
            allowed = {u.rstrip("/") for u in source_urls}
            unknown = [c.source_url for c in script.claims if c.source_url.rstrip("/") not in allowed]
            if unknown:
                issues.append(f"{len(unknown)} claim(s) cite a URL that wasn't one of the provided sources.")

    # 7. Original value ("own take")
    if len(script.own_take.split()) < 15:
        issues.append("Missing or too-short 'own_take' analysis (must be >= 15 words).")

    # 8. Repetition against last 20 videos
    recent = get_recent_videos(20)
    current_words = _word_set(f"{script.topic} {narration}")
    for prev in recent:
        prev_words = _word_set(f"{prev.topic} {prev.narration}")
        if current_words and prev_words:
            overlap = len(current_words & prev_words) / min(len(current_words), len(prev_words))
            if overlap >= 0.55:
                issues.append(
                    f"Too repetitive ({overlap:.0%} overlap) with recent video: '{prev.title}'"
                )
                break

    # 9. Advice / policy wording and campaign-style wording
    combined = f"{script.title} {script.description} {narration} {script.own_take}"
    for pat in ADVICE_PATTERNS:
        m = re.search(pat, combined, re.IGNORECASE)
        if m:
            issues.append(f"Advice-style or policy-risk wording detected: '{m.group(0)}'")
    on_screen = " ".join(s.on_screen_text for s in scenes)
    for pat in ADVOCACY_PATTERNS:
        m = re.search(pat, f"{script.title} {on_screen} {narration} {script.own_take}", re.IGNORECASE)
        if m:
            issues.append(f"Campaign-style wording detected: '{m.group(0)}' (analyse, don't campaign).")

    if len(script.title) > 65:
        warnings.append(f"Title is {len(script.title)} chars (recommend <= 65).")

    return QualityResult(passed=len(issues) == 0, issues=issues, warnings=warnings)
