"""Viral research: what AI Shorts are getting far more views than usual right now (like YouTube Studio's
Research tab, "Shorts getting more views than usual"), and what we can learn from them.

Studio's Research tab has no public API, so this approximates it with the YouTube Data API:
1. Search recent AI Shorts for several beginner-style queries (last 30 days, most viewed).
2. Outlier score = views / the channel's subscribers (a 100x video from a small channel is a real signal).
3. One AI call studies the top outliers: which topics, hook/title patterns, lengths and formats work.
4. Saves data/viral_insights.md (read by the script writer) and adds new topic ideas to data/topic_bank.md.

We learn PATTERNS only. Never copy another creator's title, script, footage or thumbnail.
Quota: each search costs 100 of the 10,000 free daily API units; a full run uses about 600.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import re

from config import BASE_DIR

VIRAL_INSIGHTS = BASE_DIR / "data" / "viral_insights.md"
VIRAL_DATA = BASE_DIR / "data" / "viral_shorts.json"

SEARCH_QUERIES = (
    "AI explained", "how to use AI", "ChatGPT tips", "AI tools for students",
    "artificial intelligence news", "AI shorts",
)
MAX_SHORT_SECONDS = 180      # YouTube Shorts can be up to 3 minutes
MIN_VIEWS = 20_000


def _seconds(iso: str) -> int:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    h, mi, s = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mi * 60 + s


def find_outlier_shorts(days: int = 30, per_query: int = 25, top: int = 25) -> list[dict]:
    from src.youtube_uploader import get_youtube_service

    yt = get_youtube_service()
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids: list[str] = []
    for q in SEARCH_QUERIES:
        try:
            resp = yt.search().list(
                part="id", q=q, type="video", videoDuration="short", order="viewCount",
                publishedAfter=since, maxResults=per_query, relevanceLanguage="en",
            ).execute()
            ids += [i["id"]["videoId"] for i in resp.get("items", []) if i.get("id", {}).get("videoId")]
        except Exception as exc:
            print(f"   [Viral] search '{q}' skipped: {exc}")
    ids = list(dict.fromkeys(ids))

    videos = []
    for i in range(0, len(ids), 50):
        resp = yt.videos().list(part="snippet,statistics,contentDetails", id=",".join(ids[i : i + 50])).execute()
        videos += resp.get("items", [])
    channel_ids = list({v["snippet"]["channelId"] for v in videos})
    subs: dict[str, int] = {}
    for i in range(0, len(channel_ids), 50):
        resp = yt.channels().list(part="statistics", id=",".join(channel_ids[i : i + 50])).execute()
        for c in resp.get("items", []):
            subs[c["id"]] = int(c["statistics"].get("subscriberCount", 0) or 0)

    rows = []
    for v in videos:
        seconds = _seconds(v["contentDetails"].get("duration", ""))
        views = int(v["statistics"].get("viewCount", 0) or 0)
        if not 0 < seconds <= MAX_SHORT_SECONDS or views < MIN_VIEWS:
            continue
        s = subs.get(v["snippet"]["channelId"], 0)
        rows.append({
            "title": v["snippet"]["title"],
            "channel": v["snippet"]["channelTitle"],
            "subscribers": s,
            "views": views,
            "likes": int(v["statistics"].get("likeCount", 0) or 0),
            "comments": int(v["statistics"].get("commentCount", 0) or 0),
            "seconds": seconds,
            "published": v["snippet"]["publishedAt"][:10],
            "outlier": round(views / max(s, 1000), 1),
            "url": f"https://youtube.com/shorts/{v['id']}",
        })
    rows.sort(key=lambda r: r["outlier"], reverse=True)
    return rows[:top]


_ANALYSIS_PROMPT = """You study viral YouTube Shorts about AI for "Smarter With AI" (AI explained for students,
professionals and curious beginners; 4 types: smarter = one practical AI skill for one situation, changing =
real impact of AI on jobs/study/health/daily life, how = how some AI works with an analogy, news = big AI news).

Below are AI Shorts from the last 30 days that got far more views than their channel size ("outlier" = views
per subscriber). Find the PATTERNS that made them spread. Learn patterns only: never copy a title or idea
word for word, and ignore clickbait, fear-mongering or misleading framing (our channel must stay honest).

Reply ONLY JSON:
{"patterns": {
   "topics": ["3-6 topic themes that are spreading now"],
   "hooks_and_titles": ["3-6 title/hook patterns, described generally, e.g. 'a yes/no question about the viewer's own phone'"],
   "length": "what lengths the outliers have and what that suggests for us",
   "formats": ["2-4 formats that work, e.g. 'one tested prompt shown on screen'"],
   "avoid": ["2-4 things that look viral but break our honesty rules"]},
 "ideas": [{"type": "smarter|changing|how", "idea": "an original Short idea for OUR channel inspired by a pattern"}]}
Give 6-10 ideas."""


def analyze_and_save(rows: list[dict]) -> dict:
    from src.llm import ask_json
    from src.topic_bank import add_viral_ideas

    VIRAL_DATA.parent.mkdir(parents=True, exist_ok=True)
    VIRAL_DATA.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    listing = "\n".join(
        f"- {r['outlier']}x | {r['views']:,} views | {r['seconds']} s | {r['title']} ({r['channel']}, {r['subscribers']:,} subs)"
        for r in rows
    )
    result = ask_json(_ANALYSIS_PROMPT, f"OUTLIER AI SHORTS:\n{listing}")
    p = result.get("patterns", {})
    today = datetime.now().strftime("%Y-%m-%d")
    lines = [
        f"What is spreading in AI Shorts right now ({today}, {len(rows)} outliers from the last 30 days).",
        "Use these PATTERNS for topic choice, hook, title and length. Never copy another creator's title or script,",
        "and never trade honesty for reach.",
        "", "Topics spreading now:", *[f"- {t}" for t in p.get("topics", [])],
        "", "Hook and title patterns that work:", *[f"- {t}" for t in p.get("hooks_and_titles", [])],
        "", f"Length: {p.get('length', '')}",
        "", "Formats that work:", *[f"- {t}" for t in p.get("formats", [])],
        "", "Looks viral but breaks our rules (don't):", *[f"- {t}" for t in p.get("avoid", [])],
        "", "Top outliers (for reference only):",
        *[f"- {r['outlier']}x, {r['views']:,} views, {r['seconds']} s: \"{r['title']}\"" for r in rows[:10]],
    ]
    VIRAL_INSIGHTS.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ideas = [(str(i.get("type", "")).lower(), str(i.get("idea", "")).strip()) for i in result.get("ideas", [])]
    added = add_viral_ideas([(t, idea) for t, idea in ideas if t in {"smarter", "changing", "how"} and idea])
    print(f"   [Viral] Saved {VIRAL_INSIGHTS.name}; added {added} new idea(s) to the topic bank.")
    return result


def research_viral(force: bool = False, max_age_days: int = 7) -> bool:
    """Refresh the viral research if it is older than `max_age_days` (or force). Returns True if refreshed."""
    if not force and VIRAL_INSIGHTS.exists():
        age = datetime.now().timestamp() - VIRAL_INSIGHTS.stat().st_mtime
        if age < max_age_days * 86400:
            return False
    print("   [Viral] Studying AI Shorts that get more views than usual...")
    rows = find_outlier_shorts()
    if not rows:
        print("   [Viral] No outlier Shorts found.")
        return False
    analyze_and_save(rows)
    return True


def load_viral_insights() -> str:
    return VIRAL_INSIGHTS.read_text(encoding="utf-8").strip() if VIRAL_INSIGHTS.exists() else ""
