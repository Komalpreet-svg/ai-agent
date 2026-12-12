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
