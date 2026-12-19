from __future__ import annotations

import os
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


def find_client_secrets() -> "Path | None":
    """The OAuth client file from Google Cloud: client_secrets.json, client_secret.json, or Google's own
    download name client_secret_<id>.apps.googleusercontent.com.json, in the agent folder."""
    for name in ("client_secrets.json", "client_secret.json"):
        if (BASE_DIR / name).exists():
            return BASE_DIR / name
    found = sorted(BASE_DIR.glob("client_secret*.json"))
    return found[0] if found else None


# Only this channel may receive uploads (user rule, 2026-12-19). Override with YOUTUBE_CHANNEL_TITLE in .env.
REQUIRED_CHANNEL = os.getenv("YOUTUBE_CHANNEL_TITLE", "Smarter With AI")


def check_channel(youtube) -> str:
    """Refuse to continue unless the signed-in channel is the Smarter With AI channel. Returns its id."""
    items = youtube.channels().list(part="snippet", mine=True).execute().get("items", [])
    titles = [c["snippet"]["title"] for c in items]
    for c in items:
        if c["snippet"]["title"].strip().lower() == REQUIRED_CHANNEL.strip().lower():
            return c["id"]
    raise RuntimeError(
        f"Signed in to {titles or 'no channel'}, not '{REQUIRED_CHANNEL}'. Nothing was uploaded. "
        f"Delete {TOKEN_FILE} and run again; at the Google sign-in, choose the '{REQUIRED_CHANNEL}' channel."
    )


def get_youtube_service():
    """Authenticate and return a YouTube Data API v3 service client."""
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            secrets_file = find_client_secrets()
            if secrets_file is None:
                raise FileNotFoundError(
                    f"Missing client_secret.json in {BASE_DIR}. Download the OAuth 2.0 Client ID (Desktop app) "
                    "JSON from Google Cloud Console and save it there."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(secrets_file), SCOPES)
            creds = flow.run_local_server(port=0)

        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def _next_publish_at_iso(posting_hour: int) -> str:
    """Compute the next local-hour timestamp in UTC RFC3339 format for YouTube scheduling."""
    now_local = datetime.now().astimezone()
    from config import Config

    hour, minute = Config.publish_hour_minute()  # fixed daily slot (PUBLISH_TIME), not the learned hour
    target = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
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
    check_channel(youtube)  # never post to any other channel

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
