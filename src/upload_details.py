"""Everything needed to publish a video: title options, description with sources, hashtags, tags,
pinned comment, posting time and the upload checklist.

Used two ways:
- write_upload_details(): saves upload_details.txt in the run folder, ready to copy-paste for a manual upload
- build_description() / build_tags(): used by the API uploader, so both paths publish the same text
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import re

from src.script_writer import VideoScript

CHANNEL_HASHTAG = "#SmarterWithAI"
MAX_HASHTAGS = 5          # channel rule: 3-5 hashtags, never stuffing
MAX_TAGS_CHARS = 450      # YouTube allows 500 characters of tags in total
DEFAULT_TAGS = ["AI", "artificial intelligence", "AI explained", "learn AI", "Smarter With AI"]

CHANNEL_FOOTER = (
    "🧠 Smarter With AI: learn how AI works and how to use it to study, work and think smarter. "
    "New Short every day."
)
AI_DISCLOSURE = "ℹ️ Narration uses an AI voice. Every fact is checked against the sources above."

# A hashtag starts with a letter: "#AI" yes, "#2" (as in "ranked #2") no.
HASHTAG_RE = re.compile(r"(?<!\w)#[A-Za-z]\w*")


def _hashtag(word: str) -> str:
    """'open ai news' -> '#OpenAiNews'; keeps existing capitals ('OpenAI' stays 'OpenAI')."""
    parts = re.findall(r"[A-Za-z0-9]+", word)
    return "#" + "".join(p if any(c.isupper() for c in p) else p.capitalize() for p in parts) if parts else ""


def build_hashtags(script: VideoScript) -> list[str]:
    """Up to 5 hashtags: the script's own, then its tags, always ending with the channel hashtag."""
    # Long search phrases ("why does ChatGPT make things up") are good tags but silly hashtags.
    short_tags = [t for t in script.tags if len(t.split()) <= 2]
    candidates = HASHTAG_RE.findall(script.description) + [_hashtag(t) for t in short_tags]
    seen, out = {CHANNEL_HASHTAG.lower()}, []
    for h in candidates:
        if len(h) > 1 and h.lower() not in seen and h.lower() not in ("#tech", "#news"):  # too generic to help
            seen.add(h.lower())
            out.append(h)
    return out[: MAX_HASHTAGS - 1] + [CHANNEL_HASHTAG]


def unique_sources(script: VideoScript, allowed_urls: list[str] | None = None) -> list[str]:
    urls: list[str] = []
    for c in script.claims:
        u = c.source_url.strip()
        if u.startswith("http") and u not in urls and (not allowed_urls or u.rstrip("/") in {a.rstrip("/") for a in allowed_urls}):
            urls.append(u)
    return urls


def build_description(script: VideoScript, allowed_urls: list[str] | None = None) -> str:
    """Summary (first line shows in search) + sources + channel line + AI disclosure + hashtags."""
    summary = HASHTAG_RE.sub("", script.description).strip()
    summary = re.sub(r"\s{2,}", " ", summary)
    parts = [summary]
    sources = unique_sources(script, allowed_urls)
    if sources:
        parts.append("📚 Sources:\n" + "\n".join(sources))
    if any(c.source_url == "tip_test.json" for c in script.claims):
        parts.append("🧪 We tested this tip ourselves on a real AI before making this video.")
    parts += [CHANNEL_FOOTER, AI_DISCLOSURE, " ".join(build_hashtags(script))]
    return "\n\n".join(parts)


def build_tags(script: VideoScript) -> list[str]:
    """Script tags first, then channel defaults; no duplicates; within YouTube's 500-character limit."""
    out, seen, total = [], set(), 0
    for t in list(script.tags) + DEFAULT_TAGS:
        t = t.strip().lstrip("#")
        if not t or t.lower() in seen:
            continue
        if total + len(t) + 1 > MAX_TAGS_CHARS:
            break
        seen.add(t.lower())
        out.append(t)
        total += len(t) + 1
    return out


def suggest_post_time(posting_hour: int, now: datetime | None = None) -> str:
    """Next occurrence of the learned posting hour, in local time (the Mac's timezone)."""
    now = (now or datetime.now()).astimezone()
    from config import Config

    hour, minute = Config.publish_hour_minute()  # fixed daily slot (PUBLISH_TIME)
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now + timedelta(minutes=15):
        target += timedelta(days=1)
    day = "today" if target.date() == now.date() else "tomorrow"
    return f"{day} at {target:%H:%M} ({target.tzname()})"


def write_upload_details(
    run_dir: Path,
    script: VideoScript,
    posting_hour: int,
    video_file: str,
    allowed_urls: list[str] | None = None,
) -> Path:
    titles = [script.title] + [t for t in script.title_options if t and t != script.title]
    title_lines = "\n".join(
        f"{'★' if i == 0 else ' '} {t}   ({len(t)} chars)" for i, t in enumerate(titles[:3])
    )
    claims = "\n".join(f"  {i}. {c.claim}\n     {c.source_url}" for i, c in enumerate(script.claims, 1))
    pinned = script.pinned_comment or "What would you use this for? Tell me in the comments."

    text = f"""VIDEO FILE
{video_file}

WHEN TO POST
{suggest_post_time(posting_hour)}
Why: 19:00-21:00 IST is evening in India and morning on the US East Coast, the two biggest
English-speaking audiences for AI content. The agent tests different hours and learns from your views.
News Shorts: post the same day if you can; they lose value fast.

TITLE (★ = recommended; pick one, under 60 chars reads fully on phones)
{title_lines}

DESCRIPTION (copy everything between the lines)
----------------------------------------------------------------
{build_description(script, allowed_urls)}
----------------------------------------------------------------

TAGS (copy)
{", ".join(build_tags(script))}

PINNED COMMENT (post it yourself right after publishing, then pin it)
{pinned}

THUMBNAIL
thumbnail_1.png, thumbnail_2.png, thumbnail_3.png (pick the brightest one where the picture is clear)
Upload: Studio -> Content -> Shorts -> the Short -> Thumbnail -> Upload file (needs a verified account).
Feed viewers never see it (the Short plays at once); it shows on your channel page, in search
and in the home-page Shorts shelf.

UPLOAD SETTINGS
- Audience: No, it's not made for kids
- Altered content: Yes (AI voice)
- Category: Science & Technology
- Visibility: Private first -> watch once on your phone -> Public (or schedule for the time above)

BEFORE YOU PUBLISH (2 minutes)
- [ ] Watch it on your phone with sound: the first 2 seconds must grab you
- [ ] Captions readable and not hidden behind YouTube's buttons
- [ ] Every claim below is true and its source link opens:
{claims}

AFTER 24-48 HOURS (YouTube Studio -> the Short -> Analytics)
(rough creator rules of thumb, not official YouTube numbers)
- "Viewed vs swiped away": roughly 70%+ viewed is good; low = the hook needs work
- Average % viewed: 80%+ is strong; over 100% means people rewatch (loop works)
- Reply to every comment in the first hour: early comments help the Short get tested on more viewers
"""
    path = run_dir / "upload_details.txt"
    path.write_text(text, encoding="utf-8")
    return path
