"""Step 2: the four Short types, the topic bank and the weekly mix.

The topic bank (data/topic_bank.md) is a plain Markdown file you can edit any time:

    ## smarter
    - [ ] Make AI quiz you before an exam, not just summarize your notes
    - [ ] Another idea | https://source-one https://source-two      <- optional sources after a "|"
    - [x] 2026-12-19 An idea we already used

Ideas come from what real people ask (Reddit, search suggestions, our comments). They are IDEAS ONLY:
facts always come from reliable sources (src/source_finder.py) or, for type ①, from a real test.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import json
from pathlib import Path
import re

from config import BASE_DIR, Config

TOPIC_BANK = BASE_DIR / "data" / "topic_bank.md"

SHORT_TYPES = ("smarter", "changing", "how", "news")

# What the script writer is told about each type (RULES.md section 0).
TYPE_INFO = {
    "smarter": {
        "label": "① Use AI Smarter",
        "guide": "One practical skill for ONE specific situation (never a list of tips). We tested the tip on a "
                 "real AI: describe ONLY what the test shows (TIP TEST below). Show the real prompt, then what "
                 "the AI actually did, then why it helps.",
    },
    "changing": {
        "label": "② AI Is Changing…",
        "guide": "Real impact of AI on jobs, studying, health or daily life, from reliable sources. Give a real "
                 "number, say what it changes for the viewer, and say the catch or limit in one line.",
    },
    "how": {
        "label": "③ How AI Works",
        "guide": "A simple, evergreen explainer built around ONE everyday analogy. No jargon: explain every "
                 "technical word in plain words. The viewer should be able to explain it to a friend afterwards.",
    },
    "news": {
        "label": "④ AI News Explained",
        "guide": "Big AI news only: what happened (in plain words), what it means for the viewer, and our take. "
                 "Not speed: the clearest explanation.",
    },
}

# Target Shorts per week (IMPROVEMENT_PLAN.md, "Short types"); adjust later from retention data (Step 14).
WEEKLY_MIX = {"smarter": 3, "changing": 2, "how": 1, "news": 1}

TYPE_ALIASES = {"1": "smarter", "2": "changing", "3": "how", "4": "news", "use": "smarter", "explainer": "how"}

_LINE = re.compile(r"^- \[(?P<done>[ xX])\]\s*(?:(?P<date>\d{4}-\d{2}-\d{2})\s+)?(?P<text>.+)$")


def normalize_type(value: str) -> str:
    value = (value or "").strip().lower()
    value = TYPE_ALIASES.get(value, value)
    if value not in SHORT_TYPES:
        raise ValueError(f"Unknown Short type '{value}'. Use one of: {', '.join(SHORT_TYPES)}")
    return value


@dataclass
class TopicIdea:
    short_type: str
    text: str
    urls: list[str] = field(default_factory=list)
    used: bool = False
    used_on: str = ""
    line_no: int = -1


def load_ideas(path: Path = TOPIC_BANK) -> list[TopicIdea]:
    if not path.exists():
        return []
    ideas: list[TopicIdea] = []
    section = ""
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        heading = re.match(r"^##\s+(\w+)", line.strip())
        if heading:
            section = heading.group(1).lower()
            continue
        m = _LINE.match(line.strip())
        if not m or section not in SHORT_TYPES:
            continue  # the "suggested" section and notes are for you to review, never used automatically
        text, _, url_part = re.sub(r"<!--.*?-->", "", m.group("text")).partition("|")
        ideas.append(TopicIdea(
            short_type=section,
            text=text.strip(),
            urls=re.findall(r"https?://\S+", url_part),
            used=m.group("done") != " ",
            used_on=m.group("date") or "",
            line_no=n,
        ))
    return ideas


def next_idea(short_type: str, skip: set[str] | None = None) -> TopicIdea | None:
    """The first unused idea of this type (top of the list = highest priority)."""
    skip = skip or set()
    for idea in load_ideas():
        if idea.short_type == short_type and not idea.used and idea.text not in skip:
            return idea
    return None


def mark_used(idea: TopicIdea, path: Path = TOPIC_BANK) -> None:
    """Tick the idea off with today's date, so it isn't used twice."""
    if not path.exists() or idea.line_no < 0:
        return
    lines = path.read_text(encoding="utf-8").splitlines()
    if idea.line_no < len(lines) and lines[idea.line_no].lstrip().startswith("- [ ]"):
        today = datetime.now().strftime("%Y-%m-%d")
        lines[idea.line_no] = lines[idea.line_no].replace("- [ ]", f"- [x] {today}", 1)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def add_suggestions(suggestions: list[tuple[str, str]], path: Path = TOPIC_BANK) -> int:
    """Append (type, idea) pairs under '## suggested' for you to review and move into a type section."""
    existing = {i.text.lower() for i in load_ideas(path)}
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    new = [(t, idea) for t, idea in suggestions if idea.lower() not in existing and idea not in text]
    if not new:
        return 0
    if "## suggested" not in text:
        text = text.rstrip() + "\n\n## suggested (ideas only: review, then move the good ones into a section above)\n"
    stamp = datetime.now().strftime("%Y-%m-%d")
    text = text.rstrip() + "\n" + "\n".join(f"- [ ] ({t}, {stamp}) {idea}" for t, idea in new) + "\n"
    path.write_text(text, encoding="utf-8")
    return len(new)


def add_viral_ideas(ideas: list[tuple[str, str]], path: Path = TOPIC_BANK) -> int:
    """Ideas inspired by viral patterns go to the TOP of their type's section, so the next Short uses them.
    They are ideas only: facts still come from reliable sources or a real tip test."""
    if not path.exists():
        return 0
    existing = {i.text.lower() for i in load_ideas(path)}
    lines = path.read_text(encoding="utf-8").splitlines()
    added = 0
    for short_type, idea in ideas:
        if idea.lower() in existing:
            continue
        for n, line in enumerate(lines):
            if re.match(rf"^##\s+{short_type}\b", line.strip()):
                lines.insert(n + 1, f"- [ ] {idea}   <!-- viral pattern {datetime.now():%Y-%m-%d} -->")
                existing.add(idea.lower())
                added += 1
                break
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return added


def recent_types(days: int = 7) -> list[str]:
    """Short types of finished runs in the last `days` days, newest first (read from story.json)."""
    from src.cleanup import RUN_FOLDER, is_finished

    out_dir = Path(Config.OUTPUT_DIR)
    if not out_dir.exists():
        return []
    since = datetime.now() - timedelta(days=days)
    types: list[str] = []
    for run in sorted((d for d in out_dir.iterdir() if d.is_dir() and RUN_FOLDER.match(d.name)), reverse=True):
        try:
            when = datetime.strptime(run.name[:15], "%Y%m%d_%H%M%S")
        except ValueError:
            continue
        if when < since or not is_finished(run):
            continue
        try:
            data = json.loads((run / "story.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        types.append(data.get("short_type", "news"))
    return types


def choose_short_type(exclude: set[str] | None = None) -> str:
    """Weekly mix: the type furthest behind its weekly target, never the same type twice in a row."""
    exclude = exclude or set()
    recent = recent_types()
    last = recent[0] if recent else None
    options = [t for t in SHORT_TYPES if t not in exclude and t != last] or [t for t in SHORT_TYPES if t not in exclude]
    if not options:
        raise RuntimeError("No Short type left to try today.")

    def behind(t: str) -> float:
        return WEEKLY_MIX[t] - recent.count(t) + WEEKLY_MIX[t] / 100  # tie-break: the bigger target wins

    return max(options, key=behind)


def types_to_try(first: str) -> list[str]:
    """The order the daily routine tries types in: the chosen one, then the rest by weekly target."""
    rest = sorted((t for t in SHORT_TYPES if t != first), key=lambda t: -WEEKLY_MIX[t])
    return [first, *rest]
