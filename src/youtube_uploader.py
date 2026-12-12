from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from config import BASE_DIR
from src.script_writer import VideoScript
from src.upload_details import build_description, build_tags

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
TOKEN_FILE = BASE_DIR / "data" / "youtube_token.json"


def get_youtube_service():
    """Authenticate and return a YouTube Data API v3 service client."""
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            secrets_file = BASE_DIR / "client_secrets.json"
            if not secrets_file.exists():
                raise FileNotFoundError(
                    f"Missing {secrets_file}. Download OAuth 2.0 Client ID JSON from Google Cloud Console."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(secrets_file), SCOPES)
            creds = flow.run_local_server(port=0)

        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def _next_publish_at_iso(posting_hour: int) -> str:
    """Compute the next local-hour timestamp in UTC RFC3339 format for YouTube scheduling."""
    now_local = datetime.now().astimezone()
    target = now_local.replace(hour=posting_hour, minute=0, second=0, microsecond=0)
    if target <= now_local + timedelta(minutes=15):
        target += timedelta(days=1)
    return target.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def upload_to_youtube(
    video_path: Path,
    script: VideoScript,
    posting_hour: int,
    schedule_publish: bool = True,
    privacy_status: str = "private",
    allowed_urls: list[str] | None = None,
) -> tuple[str, str]:
    """Upload video with AI-voice disclosure (containsSyntheticMedia=True) and optional schedule."""
    youtube = get_youtube_service()

    status_body: dict = {
        "privacyStatus": "private" if schedule_publish else privacy_status,
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": True,
    }
    if schedule_publish:
        status_body["publishAt"] = _next_publish_at_iso(posting_hour)

    body = {
        "snippet": {
            "title": script.title[:100],
            # Same text as upload_details.txt: summary, sources, channel line, AI disclosure, hashtags
            "description": build_description(script, allowed_urls),
            "tags": build_tags(script),
            "categoryId": "28",  # Science & Technology
        },
        "status": status_body,
    }

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response["id"]
    return video_id, f"https://youtube.com/watch?v={video_id}"
