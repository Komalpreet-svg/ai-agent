from __future__ import annotations

from src.store import get_uploaded_video_ids, update_video_views
from src.youtube_uploader import get_youtube_service


def collect_daily_metrics() -> int:
    """Fetch current view counts for all uploaded videos and update the learning DB."""
    video_ids = get_uploaded_video_ids()
    if not video_ids:
        print("[Metrics] No uploaded videos found in database yet.")
        return 0

    youtube = get_youtube_service()
    updated = 0

    # YouTube API allows up to 50 IDs per request
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        resp = youtube.videos().list(part="statistics,snippet", id=",".join(batch)).execute()
        for item in resp.get("items", []):
            vid = item["id"]
            views = int(item.get("statistics", {}).get("viewCount", 0))
            title = item.get("snippet", {}).get("title", "")
            update_video_views(vid, views)
            print(f"[Metrics] {vid} ({title[:40]}): {views} views")
            updated += 1

    print(f"[Metrics] Updated view counts for {updated} video(s).")
    return updated


# --- Step 14: audience retention ------------------------------------------------------------------------
ANALYTICS_SCOPES = ["https://www.googleapis.com/auth/yt-analytics.readonly",
                    "https://www.googleapis.com/auth/youtube.readonly"]


def _analytics_service():
    """YouTube Analytics API with its own token file, so the upload login is never disturbed."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    from config import BASE_DIR

    token_file = BASE_DIR / "data" / "youtube_analytics_token.json"
    creds = Credentials.from_authorized_user_file(str(token_file), ANALYTICS_SCOPES) if token_file.exists() else None
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            from src.youtube_uploader import find_client_secrets

            secrets = find_client_secrets()
            if secrets is None:
                raise FileNotFoundError(f"Missing client_secret.json in {BASE_DIR} (YouTube API OAuth client).")
            creds = InstalledAppFlow.from_client_secrets_file(str(secrets), ANALYTICS_SCOPES).run_local_server(port=0)
        token_file.parent.mkdir(parents=True, exist_ok=True)
        token_file.write_text(creds.to_json(), encoding="utf-8")
    return build("youtubeAnalytics", "v2", credentials=creds), build("youtube", "v3", credentials=creds)


def _iso_duration_seconds(text: str) -> float | None:
    import re

    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", text or "")
    if not m:
        return None
    h, mi, s = (int(x) if x else 0 for x in m.groups())
    return float(h * 3600 + mi * 60 + s)


def _value_at(curve: list[tuple[float, float]], ratio: float) -> float | None:
    if not curve:
        return None
    return min(curve, key=lambda p: abs(p[0] - ratio))[1]


def biggest_drop(curve: list[tuple[float, float]], duration: float, skip_seconds: float = 1.5) -> tuple[float, float]:
    """(second where the most viewers left between two points, size of the drop). The first ~1.5 s (the
    swipe-away) is reported separately, as 'stayed'."""
    best_at, best_drop = 0.0, 0.0
    for (r1, v1), (r2, v2) in zip(curve, curve[1:]):
        if r1 * duration < skip_seconds:
            continue
        if v1 - v2 > best_drop:
            best_drop, best_at = v1 - v2, r2 * duration
    return best_at, best_drop


def _scene_at(run_dir: str, second: float) -> str:
    """Which scene was playing at `second`, from the run folder's timeline.json + script.json."""
    import json
    from pathlib import Path

    try:
        timeline = json.loads((Path(run_dir) / "timeline.json").read_text(encoding="utf-8"))
        script = json.loads((Path(run_dir) / "script.json").read_text(encoding="utf-8"))
        for row in timeline:
            if row["start"] <= second < row["end"] + 0.01:
                scene = script["scenes"][row["scene"] - 1]
                return f"scene {row['scene']} ({scene.get('beat', '')}): \"{scene.get('narration', '')}\""
    except Exception:
        pass
    return ""


def collect_retention(start_date: str = "2026-01-01") -> int:
    """Fetch each linked Short's retention curve, store it, and write data/retention_notes.md, which the
    script writer reads before every script."""
    from datetime import date

    from config import BASE_DIR
    from src.store import get_linked_videos, save_retention

    videos = get_linked_videos()
    if not videos:
        print("[Retention] No videos with a YouTube id yet. After a manual upload run: "
              "python main.py --link-video <run folder> <video id>")
        return 0
    analytics, youtube = _analytics_service()
    durations = {}
    ids = [v["video_id"] for v in videos]
    for i in range(0, len(ids), 50):
        resp = youtube.videos().list(part="contentDetails", id=",".join(ids[i : i + 50])).execute()
        for item in resp.get("items", []):
            durations[item["id"]] = _iso_duration_seconds(item["contentDetails"].get("duration", ""))

    notes, by_type = [], {}
    for v in videos:
        vid = v["video_id"]
        try:
            resp = analytics.reports().query(
                ids="channel==MINE", startDate=start_date, endDate=date.today().isoformat(),
                metrics="audienceWatchRatio", dimensions="elapsedVideoTimeRatio", filters=f"video=={vid}",
            ).execute()
        except Exception as exc:
            print(f"[Retention] {vid}: {exc}")
            continue
        curve = [(float(r[0]), float(r[1])) for r in resp.get("rows", []) or []]
        if not curve:
            print(f"[Retention] {vid}: no retention data yet (needs some views).")
            continue
        duration = durations.get(vid) or v.get("duration_sec") or 30.0
        stayed = _value_at(curve, min(3.0 / duration, 1.0))
        end = curve[-1][1]
        save_retention(vid, curve, duration, stayed, end)
        drop_at, drop = biggest_drop(curve, duration)
        scene = _scene_at(v.get("run_dir") or "", drop_at)
        notes.append(
            f"- \"{v['title']}\" ({v.get('short_type') or '?'}, {duration:.0f} s, {v.get('word_count') or '?'} words): "
            f"{stayed:.0%} still watching at 3 s, {end:.0%} at the end. Biggest drop at {drop_at:.0f} s "
            f"(-{drop:.0%})" + (f", during {scene}" if scene else "") + "."
        )
        by_type.setdefault(v.get("short_type") or "unknown", []).append((stayed or 0, end, duration))
        print(f"[Retention] {vid}: stayed {stayed:.0%} at 3 s, end {end:.0%}, biggest drop at {drop_at:.0f} s")

    if notes:
        summary = []
        for t, rows in sorted(by_type.items()):
            avg_stay = sum(r[0] for r in rows) / len(rows)
            avg_end = sum(r[1] for r in rows) / len(rows)
            avg_len = sum(r[2] for r in rows) / len(rows)
            summary.append(f"- type {t}: {len(rows)} Shorts, avg {avg_stay:.0%} at 3 s, {avg_end:.0%} at the end, avg {avg_len:.0f} s")
        text = (
            "Real retention of our Shorts (newest first). Use it: avoid what made people leave.\n"
            + "\n".join(notes[:10]) + "\n\nBy Short type (which type and length hold viewers better):\n" + "\n".join(summary) + "\n"
        )
        out = BASE_DIR / "data" / "retention_notes.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"[Retention] Notes for the script writer saved to {out}")
    return len(notes)
