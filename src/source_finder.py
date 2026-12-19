"""Step 2: facts for types ② and ③ come from reliable sources; ideas come from what real people ask.

find_sources(): finds reliable pages for a topic (URLs from the topic bank first, then a Google search through
Gemini's search tool), downloads their text and keeps only independent sources, with the same rule as news:
at least 2 independent sources, never a lone blog or social post.

suggest_ideas(): reads real questions (Reddit, YouTube and Google search suggestions) and turns them into topic
ideas under "## suggested" in data/topic_bank.md. These are IDEAS ONLY, never facts.
"""
from __future__ import annotations

import requests

from config import Config
from src.trend_finder import (
    StoryCandidate,
    fetch_article_text,
    host_of,
    is_company_host,
    is_independent,
    is_opinion_host,
)

# Preferred: official docs, research and lab/university pages, major outlets. Others are allowed if they are
# not blogs/social posts, but these rank first.
RELIABLE_HOSTS = (
    "nature.com", "science.org", "thelancet.com", "nejm.org", "arxiv.org", "nih.gov", "who.int", "nasa.gov",
    "noaa.gov", "europa.eu", "oecd.org", "stanford.edu", "mit.edu", "harvard.edu", "ox.ac.uk", "cam.ac.uk",
    "bbc.com", "bbc.co.uk", "reuters.com", "apnews.com", "theguardian.com", "nytimes.com", "washingtonpost.com",
    "ft.com", "economist.com", "wired.com", "technologyreview.com", "arstechnica.com", "theverge.com",
    "scientificamerican.com", "newscientist.com", "livescience.com", "eurekalert.org", "statnews.com",
    "brookings.edu", "pewresearch.org", "ibm.com", "britannica.com", "developers.google.com", "support.google.com",
)


def _is_reliable(url: str) -> bool:
    host = host_of(url)
    return any(host == h or host.endswith("." + h) for h in RELIABLE_HOSTS)


def _resolve(url: str) -> str:
    """Gemini's search results are redirect links: follow them to the real page address."""
    if "vertexaisearch" not in url and "grounding-api-redirect" not in url:
        return url
    try:
        resp = requests.get(url, timeout=10, allow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
        return resp.url
    except Exception:
        return ""


def search_source_urls(topic: str, max_urls: int = 8) -> list[str]:
    """Google search through Gemini's search tool. Returns resolved page URLs (best first)."""
    if not Config.GEMINI_API_KEY:  # search runs through Gemini, whatever LLM_PROVIDER writes the script
        return []
    try:
        from google.genai import types

        from src.llm import _call_gemini

        response = _call_gemini(
            "",
            "Find reliable sources (official documentation, peer-reviewed research, university or research-lab "
            "pages, and major news outlets) that explain this topic for a beginner, with real numbers where "
            f"possible. Prefer independent sources over company marketing. Topic: {topic}",
            tools=[types.Tool(google_search=types.GoogleSearch())],
        )
    except Exception as exc:
        print(f"   [Sources] Search failed: {exc}")
        return []
    urls: list[str] = []
    for cand in getattr(response, "candidates", None) or []:
        meta = getattr(cand, "grounding_metadata", None)
        for chunk in getattr(meta, "grounding_chunks", None) or []:
            web = getattr(chunk, "web", None)
            uri = getattr(web, "uri", None)
            if uri:
                real = _resolve(uri)
                if real and real not in urls:
                    urls.append(real)
    urls = [u for u in urls if not is_opinion_host(u)]
    urls.sort(key=lambda u: (not _is_reliable(u), is_company_host(u)))
    return urls[:max_urls]


def find_sources(topic: str, given_urls: list[str] | None = None, max_sources: int = 3) -> list[tuple[str, str]]:
    """(url, text) for up to `max_sources` readable sources; raises if fewer than 2 independent ones."""
    urls = list(given_urls or [])
    if len(urls) < max_sources:
        urls += [u for u in search_source_urls(topic) if u not in urls]
    sources: list[tuple[str, str]] = []
    for url in urls:
        if len(sources) >= max_sources:
            break
        if is_opinion_host(url):
            continue
        text = fetch_article_text(url, max_chars=6000)
        if len(text) >= 300:
            sources.append((url, text))
    independent = [u for u, _ in sources if is_independent(u)]
    if len(independent) < 2:
        found = ", ".join(u for u, _ in sources) or "none"
        raise RuntimeError(
            f"Only {len(independent)} independent readable source(s) for '{topic}' (found: {found}). "
            "Add 2+ source URLs to this idea in data/topic_bank.md, or pick another idea."
        )
    return sources


def story_from_idea(idea_text: str, short_type: str, sources: list[tuple[str, str]]) -> StoryCandidate:
    urls = [u for u, _ in sources]
    return StoryCandidate(
        title=idea_text,
        url=urls[0] if urls else "",
        outlets=[host_of(u) for u in urls],
        related_urls=urls,
        article_text="\n\n".join(t for _, t in sources),
        source_texts=sources,
        short_type=short_type,
    )


# --- Idea sources (ideas only, never facts) ------------------------------------------------------------
IDEA_SUBREDDITS = ("ArtificialInteligence", "ChatGPT", "learnmachinelearning", "GetStudying", "careerguidance")
SEARCH_SEEDS = ("how to use ai to", "can ai", "why does ai", "is ai going to", "how does ai")


def _reddit_questions(limit: int = 40) -> list[str]:
    out: list[str] = []
    for sub in IDEA_SUBREDDITS:
        try:
            resp = requests.get(
                f"https://www.reddit.com/r/{sub}/top.json", params={"t": "week", "limit": limit},
                headers={"User-Agent": "SmarterWithAI-ideas/1.0"}, timeout=10,
            )
            resp.raise_for_status()
            for post in resp.json().get("data", {}).get("children", []):
                title = post.get("data", {}).get("title", "").strip()
                if title.endswith("?") and 15 < len(title) < 160:
                    out.append(title)
        except Exception as exc:
            print(f"   [Ideas] Reddit r/{sub} skipped: {exc}")
    return out


def _search_suggestions() -> list[str]:
    """Google and YouTube autocomplete: what people actually type."""
    out: list[str] = []
    for seed in SEARCH_SEEDS:
        for ds in ("", "yt"):
            try:
                params = {"client": "firefox", "q": seed}
                if ds:
                    params["ds"] = ds
                resp = requests.get("https://suggestqueries.google.com/complete/search", params=params, timeout=8)
                resp.raise_for_status()
                out += [s for s in resp.json()[1] if s != seed]
            except Exception as exc:
                print(f"   [Ideas] Search suggestions for '{seed}' skipped: {exc}")
    return out


def suggest_ideas() -> int:
    """Collect real questions and add up to 15 reviewed-by-you ideas to the topic bank. Returns how many."""
    from src.llm import ask_json
    from src.topic_bank import add_suggestions, load_ideas

    questions = list(dict.fromkeys(_reddit_questions() + _search_suggestions()))
    if not questions:
        print("   [Ideas] No questions collected.")
        return 0
    used = [i.text for i in load_ideas()]
    rows = ask_json(
        "You plan Shorts for 'Smarter With AI' (AI explained for students, professionals and curious beginners). "
        "Below are real questions people asked online. Turn the most common, useful ones into up to 15 Short "
        "ideas. Types: smarter = one practical AI skill for one situation; changing = real impact of AI on jobs, "
        "study, health or daily life; how = how some AI works, with an analogy. Skip anything about cheating, "
        "medical/legal/financial advice, or a single product's drama. Don't repeat existing ideas. "
        'Reply ONLY JSON: [{"type": "how", "idea": "one line"}]',
        "REAL QUESTIONS:\n" + "\n".join(f"- {q}" for q in questions[:150])
        + "\n\nEXISTING IDEAS (don't repeat):\n" + "\n".join(f"- {u}" for u in used),
    )
    pairs = [
        (str(r.get("type", "")).lower(), str(r.get("idea", "")).strip())
        for r in rows if str(r.get("type", "")).lower() in {"smarter", "changing", "how"} and r.get("idea")
    ]
    return add_suggestions(pairs)
