from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime
import json
from pathlib import Path
import re
from config import Config
from src.compliance_checker import run_quality_checks
from src.media_fetcher import fetch_scene_media
from src.metrics import collect_daily_metrics
from src.script_writer import ScriptFormatError, VideoScript, generate_script
from src.store import choose_best_posting_hour_and_style, save_video_record
from src.cleanup import clean_old_runs
from src.thumbnail import make_thumbnail, save_first_frame
from src.trend_finder import StoryCandidate, collect_and_rank_stories, gather_sources, is_opinion_host
from src.upload_details import write_upload_details
from src.video_builder import assemble_video
from src.voiceover import build_voiceover_and_captions
from src.youtube_uploader import upload_to_youtube


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return cleaned[:40] or "video"


def _pick_story_with_article(candidates: list[StoryCandidate]) -> StoryCandidate:
    """Prefer stories confirmed by 2+ outlets; never build a video on a lone blog/social post."""
    top = candidates[:15]
    multi = [c for c in top if c.outlet_count >= 2 and c.has_independent_source]
    single = [c for c in top if c.outlet_count < 2 and not is_opinion_host(c.url)]
    for story in multi + single:
        sources = gather_sources(story)
        independent = [u for u, _ in sources if not is_opinion_host(u)]
        if not independent:
            continue
        story.source_texts = sources
        story.article_text = "\n\n".join(text for _, text in sources)
        return story
    raise RuntimeError("No story had readable text from an independent news source.")


STORY_FILE = "story.json"


def _save_story(story: StoryCandidate, title_style: str, run_dir: Path) -> None:
    """Save the exact story + source texts used, so --replay can re-run the same input later."""
    data = asdict(story)
    data["title_style"] = title_style
    (run_dir / STORY_FILE).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _load_story(replay: str) -> tuple[StoryCandidate, str]:
    """Load story.json from a run folder (or a direct path to story.json)."""
    path = Path(replay).expanduser()
    if path.is_dir():
        path = path / STORY_FILE
    if not path.exists():
        raise FileNotFoundError(f"No {STORY_FILE} found at: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    title_style = data.pop("title_style", "curiosity_gap")
    data["source_texts"] = [tuple(pair) for pair in data.get("source_texts", [])]
    story = StoryCandidate(**data)
    if not story.source_texts:
        raise ValueError(f"{path} has no source texts; it can't be replayed.")
    return story, title_style


def _write_script(story: StoryCandidate, video_format: str, title_style: str, feedback: str = "") -> VideoScript:
    try:
        return generate_script(story, video_format=video_format, title_style=title_style, feedback=feedback)
    except ScriptFormatError as exc:
        print(f"   {exc}; asking again...")
        return generate_script(
            story,
            video_format=video_format,
            title_style=title_style,
            feedback=(feedback + "\nYour last reply was not valid JSON. Return ONLY the JSON object.").strip(),
        )


def _prompt_user_approval(script: VideoScript, posting_hour: int) -> bool:
    print("\n" + "=" * 60)
    print(f"TITLE ({script.title_style}): {script.title}")
    print(f"SCHEDULED HOUR: {posting_hour:02d}:00 (local time)")
    print("-" * 60)
    print("NARRATION:")
    print(script.full_narration)
    print("-" * 60)
    print("OWN TAKE:")
    print(script.own_take)
    print("-" * 60)
    print("CLAIMS TO VERIFY:")
    for idx, c in enumerate(script.claims, start=1):
        print(f"  {idx}. {c.claim}\n     Source: {c.source_url}")
    print("=" * 60)

    answer = input("Approve and upload to YouTube? [y/N]: ").strip().lower()
    return answer in {"y", "yes"}


def run_pipeline(
    video_format: str,
    dry_run: bool,
    no_schedule: bool,
    no_upload: bool = False,
    replay: str | None = None,
) -> None:
    posting_hour, title_style = choose_best_posting_hour_and_style()
    # Starting the next Short: free space from older ones (the newest finished Short is kept).
    clean_old_runs()

    if replay:
        story, title_style = _load_story(replay)
        print(f"1. Replaying saved story (no news fetch): '{story.title}'")
    else:
        print("1. Collecting & ranking stories from Hacker News and tech RSS feeds...")
        candidates = collect_and_rank_stories()
        if not candidates:
            raise RuntimeError("No stories collected.")
        story = _pick_story_with_article(candidates)
        print(
            f"   Top story: '{story.title}' "
            f"(score={story.score}, upvotes={story.upvotes}, outlets={story.outlet_count})"
        )
    print(f"   Posting hour: {posting_hour:02d}:00, title style: {title_style}")
    source_urls = [u for u, _ in story.source_texts]
    for u in source_urls:
        print(f"   Source: {u}")

    # Create the run folder now, so the story is saved even if the script fails the checks.
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = Config.OUTPUT_DIR / f"{timestamp}_{_slugify(story.title)}"
    run_dir.mkdir(parents=True, exist_ok=True)
    work_dir = run_dir / "work"
    _save_story(story, title_style, run_dir)

    def check(s: VideoScript):
        return run_quality_checks(
            # Facts may come from any of the sources, so check against all of them.
            s, video_format=video_format,
            source_text="\n\n".join(t for _, t in story.source_texts) or story.article_text,
            source_urls=source_urls,
        )

    print("2. Writing fact-grounded script with AI...")
    script = _write_script(story, video_format, title_style)
    quality = check(script)

    if not quality.passed:
        print("   Quality check failed; retrying once with feedback...")
        print("   " + quality.format_report().replace("\n", "\n   "))
        script = _write_script(story, video_format, title_style, feedback=quality.format_report())
        quality = check(script)

    (run_dir / "script.json").write_text(json.dumps(asdict(script), indent=2, ensure_ascii=False), encoding="utf-8")
    (run_dir / "quality_report.txt").write_text(quality.format_report(), encoding="utf-8")

    if not quality.passed:
        raise RuntimeError(
            f"Quality checks failed twice. Stopping. Last draft saved in: {run_dir}\n{quality.format_report()}"
        )
    print("   Quality checks: PASS")

    details = write_upload_details(
        run_dir, script, posting_hour, video_file=f"final_{video_format}.mp4", allowed_urls=source_urls
    )
    print(f"   Upload sheet (title, description, tags, timing): {details}")

    if dry_run:
        print(f"\n[Dry Run] Saved script and quality report to: {run_dir}")
        return

    print("3. Generating free voiceover & captions (edge-tts)...")
    scene_audios, srt_path = build_voiceover_and_captions(script.scenes, work_dir)

    print(f"4. Fetching Pexels photos / gradient backgrounds ({video_format})...")
    media_paths = fetch_scene_media(script.scenes, work_dir, video_format=video_format)

    final_video = run_dir / f"final_{video_format}.mp4"
    print(f"5. Rendering {'16:9' if video_format == 'long' else '9:16'} video with FFmpeg...")
    assemble_video(
        media_paths,
        scene_audios,
        srt_path,
        work_dir,
        final_video,
        video_format=video_format,
        on_screen_texts=[s.on_screen_text for s in script.scenes],
    )
    print(f"   Video ready at: {final_video}")
    save_first_frame(final_video, run_dir)

    if video_format == "short" and media_paths and script.scenes:
        # One option per picture found for the hook scene; the user picks the clearest.
        hook_text = script.scenes[0].on_screen_text or script.title
        for i, picture in enumerate(media_paths[0][:3], start=1):
            try:
                make_thumbnail(picture, hook_text, run_dir / f"thumbnail_{i}.png")
            except Exception as exc:  # a thumbnail must never stop the video
                print(f"   Thumbnail {i} skipped: {exc}")
        print(f"   Thumbnails: {run_dir}/thumbnail_*.png")

    if no_upload:
        print("[No Upload] Stopping before the approval/upload step.")
        return

    if not _prompt_user_approval(script, posting_hour):
        save_video_record(
            video_id=None,
            topic=script.topic,
            title=script.title,
            title_style=title_style,
            posting_hour=posting_hour,
            video_format=video_format,
            narration=script.full_narration,
        )
        print("Upload cancelled by user. Video kept locally.")
        return

    print("6. Uploading to YouTube with AI-voice disclosure flag...")
    video_id, yt_url = upload_to_youtube(
        final_video,
        script,
        posting_hour=posting_hour,
        schedule_publish=not no_schedule,
        allowed_urls=source_urls,
    )
    save_video_record(
        video_id=video_id,
        topic=script.topic,
        title=script.title,
        title_style=title_style,
        posting_hour=posting_hour,
        video_format=video_format,
        narration=script.full_narration,
    )
    print(f"   Uploaded & scheduled: {yt_url}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fact-Grounded YouTube Automation Agent")
    parser.add_argument(
        "--format",
        dest="video_format",
        default="short",
        choices=["short", "long"],
        help="short = 9:16 (Shorts), long = 16:9 (Long-form)",
    )
    parser.add_argument("--clean", action="store_true", help="Only free space: delete big files of older Shorts")
    parser.add_argument("--dry-run", action="store_true", help="Collect, script, and quality-check only")
    parser.add_argument("--no-upload", action="store_true", help="Render the video, then stop (no approval, no upload)")
    parser.add_argument("--no-schedule", action="store_true", help="Upload as private immediately without publishAt")
    parser.add_argument("--collect-metrics", action="store_true", help="Fetch daily YouTube view counts for learning")
    parser.add_argument(
        "--replay",
        metavar="RUN_FOLDER",
        help="Re-use the story saved in an earlier run folder (output/<run>/story.json) instead of fetching news",
    )
    args = parser.parse_args()

    if args.clean:
        clean_old_runs()
        return
    if args.collect_metrics:
        collect_daily_metrics()
    else:
        run_pipeline(
            video_format=args.video_format,
            dry_run=args.dry_run,
            no_schedule=args.no_schedule,
            no_upload=args.no_upload,
            replay=args.replay,
        )


if __name__ == "__main__":
    main()
