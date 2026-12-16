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
    """For each scene, return 1-3 images (Pexels photos or gradient backgrounds) to cut between."""
    work_dir.mkdir(parents=True, exist_ok=True)
    media: list[list[Path]] = []

    for idx, scene in enumerate(scenes):
        stem = work_dir / f"media_{idx:02d}"
        if idx == 0 and video_format == "short":
            # The first second decides everything: look at more photos and keep the best (src/first_frame.py).
            candidates = _fetch_pexels_photos(scene.visual_query, stem, video_format, 8)
            chosen, report = rank_hook_pictures(candidates, scene.on_screen_text, scene.narration, keep=per_scene)
            (work_dir / "first_frame_report.txt").write_text(report + "\n", encoding="utf-8")
            print("   " + report.replace("\n", "\n   "))
        else:
            chosen = _fetch_pexels_photos(scene.visual_query, stem, video_format, per_scene)
        if not chosen:
            chosen = [
                _create_gradient_image(
                    stem.with_name(f"{stem.name}_g{k}.jpg"), video_format, idx * 2 + k
                )
                for k in range(2)
            ]
        media.append(chosen)

    return media
