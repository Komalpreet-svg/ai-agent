from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import random
import sqlite3
from config import BASE_DIR

DB_PATH = BASE_DIR / "data" / "agent.db"


@dataclass
class VideoRecord:
    video_id: str | None
    topic: str
    title: str
    title_style: str
    posting_hour: int
    video_format: str
    narration: str
    views: int
    created_at: str


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            video_id TEXT,
            topic TEXT NOT NULL,
            title TEXT NOT NULL,
            title_style TEXT NOT NULL,
            posting_hour INTEGER NOT NULL,
            video_format TEXT NOT NULL,
            narration TEXT NOT NULL,
            views INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )
    # Step 14: newer columns (added to older databases without losing anything)
    existing = {r["name"] for r in conn.execute("PRAGMA table_info(videos)").fetchall()}
    for column, kind in (("short_type", "TEXT"), ("run_dir", "TEXT"), ("duration_sec", "REAL"), ("word_count", "INTEGER")):
        if column not in existing:
            conn.execute(f"ALTER TABLE videos ADD COLUMN {column} {kind}")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS retention (
            video_id TEXT PRIMARY KEY,
            fetched_at TEXT NOT NULL,
            curve TEXT NOT NULL,          -- JSON [[elapsed_ratio, audience_watch_ratio], ...]
            duration_sec REAL,
            stayed_ratio REAL,            -- share still watching at ~3 s
            end_ratio REAL                -- share still watching at the end
        )
        """
    )
    conn.commit()
    return conn


def get_recent_videos(limit: int = 20) -> list[VideoRecord]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT video_id, topic, title, title_style, posting_hour, video_format, narration, views, created_at "
            "FROM videos ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [VideoRecord(**dict(r)) for r in rows]


def save_video_record(
    video_id: str | None,
    topic: str,
    title: str,
    title_style: str,
    posting_hour: int,
    video_format: str,
    narration: str,
    short_type: str = "",
    run_dir: str = "",
    duration_sec: float | None = None,
) -> int:
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO videos (video_id, topic, title, title_style, posting_hour, video_format, narration, views,
                                created_at, short_type, run_dir, duration_sec, word_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
            """,
            (video_id, topic, title, title_style, posting_hour, video_format, narration, now,
             short_type, run_dir, duration_sec, len(narration.split())),
        )
        conn.commit()
        return int(cur.lastrowid)


def update_video_views(video_id: str, views: int) -> None:
    with _connect() as conn:
        conn.execute("UPDATE videos SET views = ? WHERE video_id = ?", (views, video_id))
        conn.commit()


def get_uploaded_video_ids() -> list[str]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT video_id FROM videos WHERE video_id IS NOT NULL AND video_id != ''"
        ).fetchall()
    return [r["video_id"] for r in rows]


def choose_best_posting_hour_and_style(
    candidate_hours: list[int] | None = None,
    candidate_styles: list[str] | None = None,
    explore_rate: float = 0.2,
) -> tuple[int, str]:
    """Epsilon-greedy learner: picks posting hour & title style with highest avg views."""
    # Local (IST) hours to test. 18-21 IST = India evening + US East Coast morning; 12 IST as a control.
    hours = candidate_hours or [12, 18, 19, 20, 21]
    styles = candidate_styles or ["curiosity_gap", "direct_news", "question", "bold_take"]

    with _connect() as conn:
        hour_rows = conn.execute(
            "SELECT posting_hour, AVG(views) AS avg_views, COUNT(*) AS cnt "
            "FROM videos WHERE video_id IS NOT NULL GROUP BY posting_hour"
        ).fetchall()
        style_rows = conn.execute(
            "SELECT title_style, AVG(views) AS avg_views, COUNT(*) AS cnt "
            "FROM videos WHERE video_id IS NOT NULL GROUP BY title_style"
        ).fetchall()

    if not hour_rows or random.random() < explore_rate:
        chosen_hour = random.choice(hours)
    else:
        best_h = max(hour_rows, key=lambda r: r["avg_views"] or 0)
        chosen_hour = int(best_h["posting_hour"])

    if not style_rows or random.random() < explore_rate:
        chosen_style = random.choice(styles)
    else:
        best_s = max(style_rows, key=lambda r: r["avg_views"] or 0)
        chosen_style = str(best_s["title_style"])

    return chosen_hour, chosen_style


def link_video_to_run(video_id: str, run_dir: str) -> bool:
    """Step 14: you uploaded by hand: remember which run folder a YouTube video id belongs to."""
    with _connect() as conn:
        row = conn.execute("SELECT id FROM videos WHERE run_dir = ? ORDER BY id DESC LIMIT 1", (run_dir,)).fetchone()
        if row:
            conn.execute("UPDATE videos SET video_id = ? WHERE id = ?", (video_id, row["id"]))
            conn.commit()
            return True
    return False


def get_linked_videos() -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT video_id, title, short_type, run_dir, duration_sec, word_count FROM videos "
            "WHERE video_id IS NOT NULL AND video_id != '' ORDER BY id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def save_retention(video_id: str, curve: list, duration_sec: float | None, stayed: float | None, end: float | None) -> None:
    import json

    with _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO retention (video_id, fetched_at, curve, duration_sec, stayed_ratio, end_ratio) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (video_id, datetime.now(timezone.utc).isoformat(), json.dumps(curve), duration_sec, stayed, end),
        )
        conn.commit()
