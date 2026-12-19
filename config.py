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

    # Step 8: your cloned voice on ElevenLabs (TTS_PROVIDER=elevenlabs). Falls back to edge-tts for the whole video.
    ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
    ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "")
    ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2")
    # Step 8, Option B (hybrid): "ask" = pause before the voiceover so you can record the "own take" line yourself.
    # Shorts go live at this local time every day (user decision 2026-12-19: 7:45-8:00 PM). The daily job
    # renders earlier (16:00) and the upload is scheduled to publish at this time.
    PUBLISH_TIME = os.getenv("PUBLISH_TIME", "19:45")

    @staticmethod
    def publish_hour_minute() -> tuple[int, int]:
        h, _, m = Config.PUBLISH_TIME.partition(":")
        return int(h), int(m or 0)

    # Fully automatic posting (user decision 2026-12-19): --daily posts without y/N when every automatic check passes.
    AUTO_PUBLISH = os.getenv("AUTO_PUBLISH", "0") == "1"
    OWN_TAKE_RECORDING = os.getenv("OWN_TAKE_RECORDING", "ask").lower()

    PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "")
    PEXELS_VIDEOS = os.getenv("PEXELS_VIDEOS", "1") == "1"          # Step 9: moving clips first, then photos
    SOUND_EFFECTS = os.getenv("SOUND_EFFECTS", "1") == "1"          # Step 12: whoosh on cuts, pop on numbers
    TRANSITIONS = os.getenv("TRANSITIONS", "1") == "1"              # Step 12: quick transitions between scenes
    KARAOKE_CAPTIONS = os.getenv("KARAOKE_CAPTIONS", "1") == "1"    # Step 11: highlighted active word

    # Step 6 length test: "standard" = 60-95 words (~25-35 s), "longer" = 90-130 words (~35-50 s)
    SHORT_LENGTH = os.getenv("SHORT_LENGTH", "standard").lower()
    # Step 7: AI editor reviews every script and rewrites weak ones once (0 = off)
    SCRIPT_EDITOR = os.getenv("SCRIPT_EDITOR", "1") == "1"
    OUTPUT_DIR = BASE_DIR / os.getenv("OUTPUT_DIR", "output")

    # Step 3b: AI-focused sections first. Company/lab blogs count as the company's own claim, never as
    # independent confirmation (see COMPANY_HOSTS in src/trend_finder.py).
    TECH_RSS_FEEDS = [
        ("The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
        ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
        ("Ars Technica AI", "https://arstechnica.com/ai/feed/"),
        ("MIT Tech Review AI", "https://www.technologyreview.com/topic/artificial-intelligence/feed"),
        ("The Guardian AI", "https://www.theguardian.com/technology/artificialintelligenceai/rss"),
        ("BBC Technology", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
        ("Google AI Blog", "https://blog.google/technology/ai/rss/"),
        ("OpenAI News", "https://openai.com/news/rss.xml"),
        ("Google DeepMind", "https://deepmind.google/blog/rss.xml"),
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
    def short_word_range() -> tuple[int, int]:
        return (90, 130) if Config.SHORT_LENGTH == "longer" else (60, 95)

    @staticmethod
    def get_dimensions(video_format: str) -> tuple[int, int]:
        return Config.LONG_SIZE if video_format == "long" else Config.SHORTS_SIZE
