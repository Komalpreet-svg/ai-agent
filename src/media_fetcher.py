from __future__ import annotations

from pathlib import Path
import random
import requests
from PIL import Image, ImageDraw
from config import Config
from src.script_writer import Scene
from src.first_frame import rank_hook_pictures

GRADIENT_PALETTES = [
    ((15, 23, 42), (30, 58, 138)),    # Deep slate -> royal blue
    ((17, 24, 39), (88, 28, 135)),    # Charcoal -> deep purple
    ((9, 25, 38), (13, 148, 136)),    # Midnight -> teal
    ((24, 24, 27), (153, 27, 27)),    # Zinc -> crimson
]


def _download_file(url: str, dest: Path) -> bool:
    try:
        resp = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
        dest.write_bytes(resp.content)
        return dest.stat().st_size > 10_000
    except Exception:
        return False


def _fetch_pexels_photos(query: str, dest_stem: Path, video_format: str, want: int) -> list[Path]:
    """Download up to `want` different Pexels photos for one scene (so the picture can change every few seconds)."""
    if not Config.PEXELS_API_KEY:
        return []
    orientation = "landscape" if video_format == "long" else "portrait"
    url = "https://api.pexels.com/v1/search"
    headers = {"Authorization": Config.PEXELS_API_KEY}
    params = {"query": query, "orientation": orientation, "per_page": want + 2}
    found: list[Path] = []
    try:
        resp = requests.get(url, headers=headers, params=params, timeout=10)
        resp.raise_for_status()
        for p in resp.json().get("photos", []):
            if len(found) >= want:
                break
            src_url = p.get("src", {}).get("large2x") or p.get("src", {}).get("original")
            dest = dest_stem.with_name(f"{dest_stem.name}_{len(found)}.jpg")
            if src_url and _download_file(src_url, dest):
                found.append(dest)
    except Exception as exc:
        print(f"[MediaFetcher] Pexels photo warning for '{query}': {exc}")
    return found


def _pick_video_file(files: list[dict], video_format: str) -> dict | None:
    """The smallest MP4 that is still sharp enough (>= 1080 px on the long side), not a 4K monster."""
    want_portrait = video_format != "long"
    usable = [
        f for f in files
        if f.get("file_type") == "video/mp4" and f.get("width") and f.get("height")
        and (f["height"] >= f["width"]) == want_portrait
    ]
    if not usable:
        return None
    long_side = lambda f: max(f["width"], f["height"])  # noqa: E731
    sharp = [f for f in usable if 1080 <= long_side(f) <= 2560]
    return min(sharp, key=long_side) if sharp else max(usable, key=long_side)


def _fetch_pexels_videos(query: str, dest_stem: Path, video_format: str, want: int,
                         download: bool = True) -> list[tuple[Path, Path, str]]:
    """Step 9: Pexels VIDEOS (real motion). Returns (preview.jpg, clip.mp4, clip_url) per video.

    With download=False only the preview pictures are saved (used to rank hook candidates first).
    """
    if not Config.PEXELS_API_KEY or not Config.PEXELS_VIDEOS:
        return []
    orientation = "landscape" if video_format == "long" else "portrait"
    headers = {"Authorization": Config.PEXELS_API_KEY}
    params = {"query": query, "orientation": orientation, "per_page": want + 4, "size": "medium"}
    found: list[tuple[Path, Path, str]] = []
    try:
        resp = requests.get("https://api.pexels.com/videos/search", headers=headers, params=params, timeout=10)
        resp.raise_for_status()
        for v in resp.json().get("videos", []):
            if len(found) >= want:
                break
            if (v.get("duration") or 0) < 3:
                continue
            chosen = _pick_video_file(v.get("video_files", []), video_format)
            if not chosen:
                continue
            k = len(found)
            preview = dest_stem.with_name(f"{dest_stem.name}_v{k}.jpg")
            clip = dest_stem.with_name(f"{dest_stem.name}_v{k}.mp4")
            if not v.get("image") or not _download_file(v["image"], preview):
                continue
            if download and not _download_video(chosen["link"], clip):
                continue
            found.append((preview, clip, chosen["link"]))
    except Exception as exc:
        print(f"[MediaFetcher] Pexels video warning for '{query}': {exc}")
    return found


def _download_video(url: str, dest: Path, max_mb: int = 60) -> bool:
    try:
        with requests.get(url, timeout=30, stream=True, headers={"User-Agent": "Mozilla/5.0"}) as resp:
            resp.raise_for_status()
            size = 0
            with open(dest, "wb") as fh:
                for block in resp.iter_content(1 << 16):
                    size += len(block)
                    if size > max_mb * 1_000_000:
                        raise ValueError("clip too large")
                    fh.write(block)
        return dest.stat().st_size > 50_000
    except Exception:
        if dest.exists():
            dest.unlink()
        return False


def thumbnail_picture(path: Path) -> Path:
    """A still picture for a media file: the clip's preview .jpg for videos, the photo itself otherwise."""
    return path.with_suffix(".jpg") if path.suffix.lower() == ".mp4" else path


def _create_gradient_image(dest: Path, video_format: str, idx: int) -> Path:
    w, h = Config.get_dimensions(video_format)
    c1, c2 = GRADIENT_PALETTES[idx % len(GRADIENT_PALETTES)]
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)

    # Alternate vertical and diagonal gradients so consecutive shots look different.
    diagonal = idx % 2 == 1
    for y in range(h):
        ratio = y / max(h - 1, 1)
        if diagonal:
            ratio = 1 - ratio
        r = int(c1[0] + (c2[0] - c1[0]) * ratio)
        g = int(c1[1] + (c2[1] - c1[1]) * ratio)
        b = int(c1[2] + (c2[2] - c1[2]) * ratio)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    img.save(dest, format="JPEG", quality=92)
    return dest


def fetch_scene_media(
    scenes: list[Scene], work_dir: Path, video_format: str = "short", per_scene: int = 3
) -> list[list[Path]]:
    """For each scene, return 1-3 media files to cut between: Pexels video clips (.mp4) first, then Pexels photos,
    then gradient backgrounds. Scenes with a card (Step 10) get no stock media (the card is the visual)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    media: list[list[Path]] = []

    for idx, scene in enumerate(scenes):
        stem = work_dir / f"media_{idx:02d}"
        if scene.card and scene.card.get("kind"):
            media.append([])  # our own card is the picture for this scene
            continue
        if idx == 0 and video_format == "short":
            # The first second decides everything: look at more candidates and keep the best (src/first_frame.py).
            # Video previews and photos are judged together; a chosen video is downloaded only after it wins.
            videos = _fetch_pexels_videos(scene.visual_query, stem, video_format, 4, download=False)
            photos = _fetch_pexels_photos(scene.visual_query, stem, video_format, 6)
            preview_to_video = {prev: (clip, url) for prev, clip, url in videos}
            ranked, report = rank_hook_pictures(
                [p for p, _, _ in videos] + photos, scene.on_screen_text, scene.narration, keep=per_scene
            )
            chosen = []
            for pic in ranked:
                if pic in preview_to_video:
                    clip, url = preview_to_video[pic]
                    if _download_video(url, clip):
                        chosen.append(clip)
                        continue
                    continue  # couldn't download the clip: skip it rather than show its preview still
                chosen.append(pic)
            (work_dir / "first_frame_report.txt").write_text(report + "\n", encoding="utf-8")
            print("   " + report.replace("\n", "\n   "))
        else:
            chosen = [clip for _, clip, _ in _fetch_pexels_videos(scene.visual_query, stem, video_format, 2)]
            if len(chosen) < per_scene:
                chosen += _fetch_pexels_photos(scene.visual_query, stem, video_format, per_scene - len(chosen))
        if not chosen:
            chosen = [
                _create_gradient_image(
                    stem.with_name(f"{stem.name}_g{k}.jpg"), video_format, idx * 2 + k
                )
                for k in range(2)
            ]
        media.append(chosen)

    return media
