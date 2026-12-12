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


def host_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def is_opinion_host(url: str) -> bool:
    host = host_of(url)
    return any(host == h or host.endswith("." + h) for h in OPINION_HOSTS)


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

    @property
    def outlet_count(self) -> int:
        return max(len(set(self.outlets)), 1)

    @property
    def has_independent_source(self) -> bool:
        return any(not is_opinion_host(u) for u in self.related_urls)

    @property
    def score(self) -> int:
        # Coverage by several independent outlets matters more than raw upvotes,
        # so one viral blog post can't outrank a story many newsrooms confirmed.
        score = min(self.upvotes, 600) + 250 * (self.outlet_count - 1)
        if not self.has_independent_source:
            score //= 4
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


def collect_and_rank_stories() -> list[StoryCandidate]:
    """Collect from Hacker News + tech RSS, cluster by coverage, and rank."""
    raw = fetch_hacker_news() + fetch_tech_rss()
    ranked = _cluster_and_rank(raw)
    return ranked
