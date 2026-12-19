from __future__ import annotations

from dataclasses import dataclass, field
import re
from urllib.parse import urlparse
import xml.etree.ElementTree as ET
from bs4 import BeautifulSoup
import requests
from config import Config

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "is", "are", "was", "were", "be", "this",
    "that", "it", "as", "how", "why", "what", "new", "after", "over",
}

# Personal blogs / social posts: fine as extra coverage, but never the only source for a video.
OPINION_HOSTS = (
    "substack.com", "medium.com", "blogspot.com", "wordpress.com", "github.io",
    "x.com", "twitter.com", "reddit.com", "youtube.com", "linkedin.com", "tumblr.com",
)


# AI companies' own blogs: useful as a source, but it is the company's claim, not independent confirmation.
COMPANY_HOSTS = (
    "openai.com", "blog.google", "deepmind.google", "anthropic.com", "ai.meta.com", "about.fb.com",
    "blogs.microsoft.com", "microsoft.com", "nvidia.com", "x.ai", "mistral.ai", "apple.com",
)

# Step 3b: a story must clearly be about AI.
AI_PATTERN = re.compile(
    r"\b(ai|a\.i\.|artificial intelligence|machine learning|deep learning|neural|llms?|chatbots?|chatgpt|"
    r"openai|gemini|claude|anthropic|copilot|deepmind|gpt-?\d*|generative|genai|large language model|"
    r"deepfakes?|grok|llama|mistral|midjourney|agents?|agentic|robots?|robotics|algorithm)\b",
    re.IGNORECASE,
)


def is_ai_story(title: str) -> bool:
    return bool(AI_PATTERN.search(title))


def host_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def is_opinion_host(url: str) -> bool:
    host = host_of(url)
    return any(host == h or host.endswith("." + h) for h in OPINION_HOSTS)


def is_company_host(url: str) -> bool:
    host = host_of(url)
    return any(host == h or host.endswith("." + h) for h in COMPANY_HOSTS)


def is_independent(url: str) -> bool:
    """A newsroom, journal or university: not a personal blog/social post and not the company itself."""
    return not is_opinion_host(url) and not is_company_host(url)


@dataclass
class StoryCandidate:
    title: str
    url: str
    upvotes: int = 0
    outlets: list[str] = field(default_factory=list)
    related_urls: list[str] = field(default_factory=list)
    article_text: str = ""
    # (url, extracted text) for every source the script is allowed to use
    source_texts: list[tuple[str, str]] = field(default_factory=list)
    # Step 2: which kind of Short this story is for: smarter | changing | how | news
    short_type: str = "news"
    # Step 3b: 0-10 "does this change something for students or professionals?" (-1 = not rated)
    relevance: int = -1
    relevance_note: str = ""

    @property
    def outlet_count(self) -> int:
        return max(len(set(self.outlets)), 1)

    @property
    def has_independent_source(self) -> bool:
        return any(is_independent(u) for u in self.related_urls)

    @property
    def score(self) -> int:
        # Coverage by several independent outlets matters more than raw upvotes,
        # so one viral blog post can't outrank a story many newsrooms confirmed.
        score = min(self.upvotes, 600) + 250 * (self.outlet_count - 1)
        if not self.has_independent_source:
            score //= 4
        if self.relevance >= 0:
            # Step 3b: what it changes for a student or professional matters more than buzz.
            score = score * (self.relevance + 1) // 6
        return score


def _keywords(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


def fetch_hacker_news(limit: int = 25) -> list[StoryCandidate]:
    """Fetch front-page stories from Hacker News with upvotes."""
    stories: list[StoryCandidate] = []
    url = f"https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage={limit}"
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        for hit in resp.json().get("hits", []):
            title = (hit.get("title") or "").strip()
            story_url = (hit.get("url") or "").strip()
            if not title or not story_url:
                continue
            stories.append(
                StoryCandidate(
                    title=title,
                    url=story_url,
                    upvotes=int(hit.get("points") or 0),
                    outlets=["Hacker News"],
                    related_urls=[story_url],
                )
            )
    except Exception as exc:
        print(f"[Collector] Hacker News warning: {exc}")
    return stories


def fetch_tech_rss(limit_per_feed: int = 10) -> list[StoryCandidate]:
    """Fetch recent stories from configured tech RSS/Atom feeds."""
    stories: list[StoryCandidate] = []
    headers = {"User-Agent": "TechAgent/1.0"}
    for outlet_name, feed_url in Config.TECH_RSS_FEEDS:
        try:
            resp = requests.get(feed_url, headers=headers, timeout=10)
            resp.raise_for_status()
            root = ET.fromstring(resp.content)

            # Support both RSS <item> and Atom <entry>
            items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
            for item in items[:limit_per_feed]:
                title = (
                    item.findtext("title")
                    or item.findtext("{http://www.w3.org/2005/Atom}title")
                    or ""
                ).strip()
                link = (item.findtext("link") or "").strip()
                if not link:
                    atom_link = item.find("{http://www.w3.org/2005/Atom}link")
                    if atom_link is not None:
                        link = (atom_link.attrib.get("href") or "").strip()

                if title and link:
                    stories.append(
                        StoryCandidate(
                            title=title,
                            url=link,
                            upvotes=0,
                            outlets=[outlet_name],
                            related_urls=[link],
                        )
                    )
        except Exception as exc:
            print(f"[Collector] RSS '{outlet_name}' warning: {exc}")
    return stories


def _cluster_and_rank(raw_stories: list[StoryCandidate]) -> list[StoryCandidate]:
    """Cluster stories covering the same event to count outlet coverage."""
    clusters: list[StoryCandidate] = []
    for s in raw_stories:
        s_kw = _keywords(s.title)
        matched = None
        for c in clusters:
            c_kw = _keywords(c.title)
            if not s_kw or not c_kw:
                continue
            overlap = len(s_kw & c_kw) / min(len(s_kw), len(c_kw))
            if overlap >= 0.45:
                matched = c
                break

        if matched:
            matched.upvotes = max(matched.upvotes, s.upvotes)
            for o in s.outlets:
                if o not in matched.outlets:
                    matched.outlets.append(o)
            for u in s.related_urls:
                if u not in matched.related_urls:
                    matched.related_urls.append(u)
        else:
            clusters.append(s)

    return sorted(clusters, key=lambda c: c.score, reverse=True)


def fetch_article_text(url: str, max_chars: int = 8000) -> str:
    """Download and extract clean paragraph text from an article URL."""
    headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}
    try:
        resp = requests.get(url, headers=headers, timeout=12)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        paragraphs = [
            p.get_text(" ", strip=True)
            for p in soup.find_all("p")
            if len(p.get_text(strip=True)) > 40
        ]
        text = "\n\n".join(paragraphs)
        return text[:max_chars]
    except Exception as exc:
        print(f"[Collector] Article fetch warning ({url}): {exc}")
        return ""


def gather_sources(story: StoryCandidate, max_sources: int = 3) -> list[tuple[str, str]]:
    """Fetch article text from up to `max_sources` of the story's URLs (independent outlets first)."""
    ordered = sorted(story.related_urls, key=is_opinion_host)
    sources: list[tuple[str, str]] = []
    for url in ordered:
        if len(sources) >= max_sources:
            break
        text = fetch_article_text(url, max_chars=6000)
        if len(text) >= 300:
            sources.append((url, text))
    return sources


_RELEVANCE_PROMPT = """You pick stories for "Smarter With AI", a YouTube Shorts channel that explains AI to students,
working professionals and curious beginners. We only cover BIG AI news: things that change something real for
a student, a worker or everyday life. Model launches with only benchmark numbers, funding rounds, lawsuits
between companies and executive drama score low unless they clearly change something for ordinary people.

Rate each headline 0-10: "Does this change something for students or professionals, and is it clearly about AI?"
Reply with ONLY JSON: [{"i": 0, "score": 7, "why": "eight words max"}, ...]"""


def rate_relevance(stories: list[StoryCandidate]) -> None:
    """One AI call rates every headline (sets .relevance). On failure, stories keep relevance -1."""
    if not stories:
        return
    from src.llm import ask_json

    listing = "\n".join(f"{i}. {s.title} ({', '.join(s.outlets)})" for i, s in enumerate(stories))
    try:
        rows = ask_json(_RELEVANCE_PROMPT, f"HEADLINES:\n{listing}")
        for row in rows:
            i = int(row.get("i", -1))
            if 0 <= i < len(stories):
                stories[i].relevance = max(0, min(10, int(row.get("score", 0))))
                stories[i].relevance_note = str(row.get("why", ""))
    except Exception as exc:
        print(f"[Collector] Relevance rating skipped: {exc}")


def collect_and_rank_stories(ai_only: bool = True, rate: bool = True) -> list[StoryCandidate]:
    """Collect from Hacker News + AI/tech RSS, keep AI stories only, cluster by coverage, rate and rank."""
    raw = fetch_hacker_news(limit=40) + fetch_tech_rss()
    if ai_only:
        raw = [s for s in raw if is_ai_story(s.title)]
    ranked = _cluster_and_rank(raw)
    if rate:
        rate_relevance(ranked[:20])
        ranked = sorted(ranked, key=lambda c: c.score, reverse=True)
    return ranked
