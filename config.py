from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").lower()
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
    GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")

    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
    ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5")

    OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")

    # Voice: "gemini" (official Google TTS, default) or "edge" (free, unofficial; used as fallback)
    TTS_PROVIDER = os.getenv("TTS_PROVIDER", "gemini").lower()
    GEMINI_TTS_MODEL = os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts")
    GEMINI_TTS_VOICE = os.getenv("GEMINI_TTS_VOICE", "Aoede")
    TTS_VOICE = os.getenv("TTS_VOICE", "en-US-AvaMultilingualNeural")  # edge-tts voice
    TTS_RATE = os.getenv("TTS_RATE", "+5%")

    PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "")
    OUTPUT_DIR = BASE_DIR / os.getenv("OUTPUT_DIR", "output")

    TECH_RSS_FEEDS = [
        ("TechCrunch", "https://techcrunch.com/feed/"),
        ("VentureBeat AI", "https://venturebeat.com/category/ai/feed/"),
        ("Hugging Face Blog", "https://huggingface.co/blog/feed.xml"),
        ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
        ("The Verge", "https://www.theverge.com/rss/index.xml"),
        ("MIT Tech Review", "https://www.technologyreview.com/feed/"),
    ]

    VIDEO_FPS = 30
    SHORTS_SIZE = (1080, 1920)   # 9:16
    LONG_SIZE = (1920, 1080)     # 16:9

    @staticmethod
    def get_dimensions(video_format: str) -> tuple[int, int]:
        return Config.LONG_SIZE if video_format == "long" else Config.SHORTS_SIZE
