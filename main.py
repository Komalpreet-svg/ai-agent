from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime
import json
from pathlib import Path
import re
import sys
from config import Config
from src.compliance_checker import run_quality_checks
from src.media_fetcher import fetch_scene_media
from src.metrics import collect_daily_metrics
from src.script_writer import ScriptFormatError, VideoScript, generate_script, write_brief
from src.store import choose_best_posting_hour_and_style, save_video_record
from src.cleanup import clean_old_runs
from src.thumbnail import make_thumbnail, save_first_frame
from src.topic_bank import (
    TYPE_INFO,
    TopicIdea,
    choose_short_type,
    mark_used,
    next_idea,
    normalize_type,
    types_to_try,
)
from src.trend_finder import StoryCandidate, collect_and_rank_stories, gather_sources, is_independent
from src.upload_details import write_upload_details
from src.video_builder import assemble_video
from src.voiceover import build_voiceover_and_captions, find_own_take_recording
from src.youtube_uploader import upload_to_youtube

STORY_FILE = "story.json"
MIN_NEWS_RELEVANCE = 6      # Step 3b: 0-10 "changes something for students or professionals"
MAX_DAILY_TRIES = 2         # Step 13: types tried before skipping the day (each try costs AI calls)


class SkipType(RuntimeError):
    """This Short type can't be made today (no strong story, no idea left, tip didn't work...)."""


@dataclass
class Prepared:
    story: StoryCandidate
    script: VideoScript
    run_dir: Path
    title_style: str
    posting_hour: int
    source_urls: list[str]
    tip_test: object = None


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return cleaned[:40] or "video"


def _pick_story_with_article(candidates: list[StoryCandidate]) -> StoryCandidate:
    """AI news only when it's big: 2+ outlets incl. an independent one, and it matters to the viewer.
    Never a video built on a lone blog/social post or on a company's own announcement alone."""
    top = candidates[:15]
    strong = [
        c for c in top
        if c.outlet_count >= 2 and c.has_independent_source and (c.relevance < 0 or c.relevance >= MIN_NEWS_RELEVANCE)
    ]
    for story in strong:
        sources = gather_sources(story)
        independent = [u for u, _ in sources if is_independent(u)]
        if not independent:
            continue
        story.source_texts = sources
        story.article_text = "\n\n".join(text for _, text in sources)
        story.short_type = "news"
        return story
    raise SkipType("No AI story was big enough today (2+ outlets, an independent source, and it matters to viewers).")


def _save_story(story: StoryCandidate, title_style: str, run_dir: Path) -> None:
    """Save the exact story + source texts used, so --replay can re-run the same input later."""
    data = asdict(story)
    data["title_style"] = title_style
    (run_dir / STORY_FILE).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _load_story(replay: str) -> tuple[StoryCandidate, str, Path]:
    """Load story.json from a run folder (or a direct path to a story .json)."""
    path = Path(replay).expanduser()
    if path.is_dir():
        path = path / STORY_FILE
    if not path.exists():
        raise FileNotFoundError(f"No {STORY_FILE} found at: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    title_style = data.pop("title_style", "curiosity_gap")
    data["source_texts"] = [tuple(pair) for pair in data.get("source_texts", [])]
    known = set(StoryCandidate.__dataclass_fields__)
    story = StoryCandidate(**{k: v for k, v in data.items() if k in known})
    if not story.source_texts:
        raise ValueError(f"{path} has no source texts; it can't be replayed.")
    return story, title_style, path.parent


def _write_script(story: StoryCandidate, video_format: str, title_style: str, feedback: str = "", **extra) -> VideoScript:
    try:
        return generate_script(story, video_format=video_format, title_style=title_style, feedback=feedback, **extra)
    except ScriptFormatError as exc:
        print(f"   {exc}; asking again...")
        return generate_script(
            story,
            video_format=video_format,
            title_style=title_style,
            feedback=(feedback + "\nYour last reply was not valid JSON. Return ONLY the JSON object.").strip(),
            **extra,
        )


def _new_run_dir(title: str) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = Config.OUTPUT_DIR / f"{timestamp}_{_slugify(title)}"
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def _story_for_type(short_type: str) -> tuple[StoryCandidate, TopicIdea | None]:
    """Step 2: news comes from the story collection; the other types from the topic bank."""
    if short_type == "news":
        print("1. Collecting AI stories (Hacker News + AI news feeds), rating what matters to viewers...")
        candidates = collect_and_rank_stories()
        if not candidates:
            raise SkipType("No AI stories collected.")
        story = _pick_story_with_article(candidates)
        print(f"   Top story: '{story.title}' (score={story.score}, outlets={story.outlet_count}, "
              f"relevance={story.relevance}/10 {story.relevance_note})")
        return story, None

    idea = next_idea(short_type)
    if idea is None:
        raise SkipType(f"No unused '{short_type}' idea left in data/topic_bank.md.")
    print(f"1. {TYPE_INFO[short_type]['label']}: '{idea.text}'")
    if short_type == "smarter":
        # The facts are the tip test (run after the run folder exists); extra sources only if the idea lists them.
        sources = []
        if idea.urls:
            from src.trend_finder import fetch_article_text

            sources = [(u, t) for u in idea.urls if len(t := fetch_article_text(u, 6000)) >= 300]
        story = StoryCandidate(title=idea.text, url="", outlets=["our own test"], related_urls=[u for u, _ in sources],
                               source_texts=sources, short_type="smarter")
        return story, idea

    from src.source_finder import find_sources, story_from_idea

    # Try up to 3 ideas: one without 2 good sources shouldn't block the whole type.
    tried: set[str] = set()
    errors: list[str] = []
    while idea is not None and len(tried) < 3:
        print("   Finding reliable sources (ideas are never used as facts)...")
        try:
            sources = find_sources(idea.text, idea.urls)
            return story_from_idea(idea.text, short_type, sources), idea
        except RuntimeError as exc:
            print(f"   {exc}")
            errors.append(str(exc))
            tried.add(idea.text)
            idea = next_idea(short_type, skip=tried)
            if idea is not None and len(tried) < 3:
                print(f"   Next idea: '{idea.text}'")
    raise SkipType(errors[-1] if errors else f"No usable '{short_type}' idea.")


def prepare_script(video_format: str, short_type: str | None, replay: str | None) -> Prepared:
    """Steps 1-7: story -> (tip test) -> brief -> script -> checks -> AI editor. Raises if it isn't good enough."""
    from src.tip_tester import TIP_TEST_URL, load_tip_test, run_tip_test

    posting_hour, title_style = choose_best_posting_hour_and_style()
    idea: TopicIdea | None = None
    tip_test = None

    if replay:
        story, saved_style, replay_dir = _load_story(replay)
        title_style = saved_style or title_style
        if short_type:
            story.short_type = short_type
        print(f"1. Replaying saved story (no fetch): '{story.title}' [{story.short_type}]")
        run_dir = _new_run_dir(story.title)
        tip_test = load_tip_test(replay_dir) if story.short_type == "smarter" else None
        if tip_test is not None:
            (run_dir / "tip_test.json").write_text((replay_dir / "tip_test.json").read_text(encoding="utf-8"), encoding="utf-8")
    else:
        short_type = short_type or choose_short_type()
        story, idea = _story_for_type(short_type)
        run_dir = _new_run_dir(story.title)

    if story.short_type == "smarter" and tip_test is None:
        print("   Testing the tip on a real AI (Step 3)...")
        tip_test = run_tip_test(story.title, run_dir)
        print(f"   Tip test: {'WORKS' if tip_test.works else 'DID NOT WORK'} - {tip_test.verdict_note}")
        if not tip_test.works:
            if idea:
                mark_used(idea)  # don't retry a tip that failed; tip_test.json says why
            raise SkipType(f"The tip didn't work in our test, so we won't claim it. See {run_dir / 'tip_test.json'}")
    if tip_test is not None:
        story.source_texts = [(TIP_TEST_URL, tip_test.as_source_text())] + [
            (u, t) for u, t in story.source_texts if u != TIP_TEST_URL
        ]

    print(f"   Publishes at: {Config.PUBLISH_TIME}, title style: {title_style}, type: {story.short_type}")
    source_urls = [u for u, _ in story.source_texts]
    for u in source_urls:
        print(f"   Source: {u}")
    _save_story(story, title_style, run_dir)

    def check(s: VideoScript):
        return run_quality_checks(
            # Facts may come from any of the sources, so check against all of them.
            s, video_format=video_format,
            source_text="\n\n".join(t for _, t in story.source_texts) or story.article_text,
            source_urls=source_urls,
        )

    print("2. Story brief: finding the angle (Step 5)...")
    brief = None
    try:
        brief = write_brief(story)
        (run_dir / "brief.json").write_text(json.dumps(brief, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"   Question: {brief.get('question', '')}")
    except Exception as exc:  # the brief helps, but the script can still be written without it
        print(f"   Brief skipped: {exc}")

    print("3. Writing fact-grounded script with AI...")
    extra = {"brief": brief, "tip_test": tip_test}
    script = _write_script(story, video_format, title_style, **extra)
    quality = check(script)
    if not quality.passed:
        print("   Quality check failed; retrying once with feedback...")
        print("   " + quality.format_report().replace("\n", "\n   "))
        script = _write_script(story, video_format, title_style, feedback=quality.format_report(), **extra)
        quality = check(script)

    if quality.passed and Config.SCRIPT_EDITOR:
        print("4. AI editor: scoring the script and fixing weak lines (Step 7)...")
        from src.script_editor import edit_script

        script = edit_script(script, story, run_dir, check, tip_test)
        quality = check(script)

    (run_dir / "script.json").write_text(json.dumps(asdict(script), indent=2, ensure_ascii=False), encoding="utf-8")
    (run_dir / "quality_report.txt").write_text(quality.format_report(), encoding="utf-8")
    if not quality.passed:
        raise RuntimeError(
            f"Quality checks failed twice. Stopping. Last draft saved in: {run_dir}\n{quality.format_report()}"
        )
    print("   Quality checks: PASS")
    if idea:
        mark_used(idea)

    details = write_upload_details(
        run_dir, script, posting_hour, video_file=f"final_{video_format}.mp4", allowed_urls=source_urls
    )
    print(f"   Upload sheet (title, description, tags, timing): {details}")
    return Prepared(story, script, run_dir, title_style, posting_hour, source_urls, tip_test)


def _own_take_recording(script: VideoScript, run_dir: Path) -> tuple[int, Path] | None:
    """Step 8, Option B: you record the 'own take' line; the AI voice reads the rest."""
    idx = script.take_scene_index
    if idx < 0:
        return None
    line = script.scenes[idx].narration
    existing = find_own_take_recording(run_dir)
    if existing is None and Config.OWN_TAKE_RECORDING == "ask" and sys.stdin.isatty():
        (run_dir / "own_take_line.txt").write_text(line + "\n", encoding="utf-8")
        print("\n" + "-" * 60)
        print("RECORD YOUR OWN TAKE (your real voice for this line):")
        print(f"   \"{line}\"")
        print(f"Save it as own_take.m4a (or .mp3/.wav) in:\n   {run_dir}")
        input("Press Enter when it's saved (or just Enter to use the AI voice): ")
        existing = find_own_take_recording(run_dir)
    return (idx, existing) if existing else None


def _prompt_user_approval(script: VideoScript, posting_hour: int) -> bool:
    print("\n" + "=" * 60)
    print(f"TITLE ({script.title_style}): {script.title}")
    print(f"PUBLISHES AT: {Config.PUBLISH_TIME} (local time)")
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


def _auto_publish_blockers(run_dir: Path) -> list[str]:
    """Automatic posting only when every automatic check is clean; otherwise the Short waits for you."""
    blockers = []
    report = run_dir / "work" / "first_frame_report.txt"
    if report.exists() and "WARNING" in report.read_text(encoding="utf-8"):
        blockers.append("the first-frame check found no clear, bright hook picture")
    quality = run_dir / "quality_report.txt"
    if quality.exists() and "FAIL" in quality.read_text(encoding="utf-8").splitlines()[0]:
        blockers.append("the quality check failed")
    return blockers


def render_and_publish(p: Prepared, video_format: str, no_schedule: bool, no_upload: bool, auto: bool = False) -> None:
    script, run_dir = p.script, p.run_dir
    work_dir = run_dir / "work"

    own_take = None if auto else _own_take_recording(script, run_dir)
    print("5. Voiceover & captions...")
    scene_audios, caption_path = build_voiceover_and_captions(script.scenes, work_dir, video_format, own_take)

    print(f"6. Fetching Pexels clips / photos, and drawing our own cards ({video_format})...")
    media_paths = fetch_scene_media(script.scenes, work_dir, video_format=video_format)

    final_video = run_dir / f"final_{video_format}.mp4"
    print(f"7. Rendering {'16:9' if video_format == 'long' else '9:16'} video with FFmpeg...")
    assemble_video(
        media_paths,
        scene_audios,
        caption_path,
        work_dir,
        final_video,
        video_format=video_format,
        on_screen_texts=[s.on_screen_text for s in script.scenes],
        scene_cards=[s.card for s in script.scenes],
    )
    print(f"   Video ready at: {final_video}")
    save_first_frame(final_video, run_dir)
    duration = sum(sa.duration_sec for sa in scene_audios)

    if video_format == "short" and media_paths and media_paths[0] and script.scenes:
        # One option per picture found for the hook scene; the user picks the clearest.
        hook_text = script.scenes[0].on_screen_text or script.title
        for i, picture in enumerate(media_paths[0][:3], start=1):
            try:
                make_thumbnail(picture, hook_text, run_dir / f"thumbnail_{i}.png")
            except Exception as exc:  # a thumbnail must never stop the video
                print(f"   Thumbnail {i} skipped: {exc}")
        print(f"   Thumbnails: {run_dir}/thumbnail_*.png")

    record = dict(
        topic=script.topic, title=script.title, title_style=p.title_style, posting_hour=p.posting_hour,
        video_format=video_format, narration=script.full_narration, short_type=script.short_type,
        run_dir=str(run_dir), duration_sec=duration,
    )
    if no_upload:
        save_video_record(video_id=None, **record)
        print("[No Upload] Stopping before the approval/upload step.")
        print(f"   After uploading by hand: python main.py --link-video \"{run_dir}\" <youtube video id>")
        return

    if auto:
        blockers = _auto_publish_blockers(run_dir)
        if blockers:
            save_video_record(video_id=None, **record)
            (run_dir / "NOT_POSTED.txt").write_text(
                "Not posted automatically because " + "; ".join(blockers) + ".\n"
                f"Check it, then post with: python main.py --upload \"{run_dir}\"\n", encoding="utf-8")
            print(f"[Auto] Not posted: {'; '.join(blockers)}. See {run_dir / 'NOT_POSTED.txt'}")
            return
        print("[Auto] All automatic checks passed; posting without approval (AUTO_PUBLISH).")
    elif not _prompt_user_approval(script, p.posting_hour):
        save_video_record(video_id=None, **record)
        print("Upload cancelled by user. Video kept locally.")
        return

    print("8. Uploading to YouTube with AI-voice disclosure flag...")
    video_id, yt_url = upload_to_youtube(
        final_video,
        script,
        posting_hour=p.posting_hour,
        schedule_publish=not no_schedule,
        allowed_urls=p.source_urls,
    )
    save_video_record(video_id=video_id, **record)
    (run_dir / "youtube.txt").write_text(f"{video_id}\n{yt_url}\n", encoding="utf-8")
    print(f"   Uploaded & scheduled: {yt_url}")


def run_pipeline(
    video_format: str,
    dry_run: bool,
    no_schedule: bool,
    no_upload: bool = False,
    replay: str | None = None,
    short_type: str | None = None,
) -> None:
    # Starting the next Short: free space from older ones (the newest finished Short is kept).
    clean_old_runs()
    prepared = prepare_script(video_format, short_type, replay)
    if dry_run:
        print(f"\n[Dry Run] Saved script and quality report to: {prepared.run_dir}")
        return
    render_and_publish(prepared, video_format, no_schedule, no_upload)


def run_daily(video_format: str, dry_run: bool, no_schedule: bool, no_upload: bool, short_type: str | None,
              auto: bool = False) -> None:
    """Step 13: one command for the day's Short. Tries today's type, then another; if nothing passes the
    quality checks it skips the day and says why. With auto=True (AUTO_PUBLISH) it posts without y/N when
    every automatic check is clean."""
    clean_old_runs()
    try:  # what's going viral in AI Shorts (refreshed weekly) shapes today's idea, hook and title
        from src.viral_research import research_viral

        research_viral()
    except Exception as exc:
        print(f"   [Viral] Research skipped: {exc}")
    first = short_type or choose_short_type()
    reasons: list[str] = []
    for attempt, t in enumerate(types_to_try(first)[:MAX_DAILY_TRIES], start=1):
        print(f"\n=== Daily Short, try {attempt}: {TYPE_INFO[t]['label']} ===")
        try:
            prepared = prepare_script(video_format, t, None)
        except Exception as exc:  # no story / no idea / tip failed / checks failed: try the next type
            reasons.append(f"{TYPE_INFO[t]['label']}: {str(exc).splitlines()[0]}")
            print(f"   Not today: {reasons[-1]}")
            continue
        if dry_run:
            print(f"\n[Dry Run] Today's script: {prepared.run_dir}")
            return
        render_and_publish(prepared, video_format, no_schedule, no_upload, auto=auto)
        return

    Config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    note = Config.OUTPUT_DIR / f"SKIPPED_{datetime.now():%Y%m%d}.txt"
    note.write_text("No Short today: nothing passed the quality checks.\n" + "\n".join(f"- {r}" for r in reasons) + "\n",
                    encoding="utf-8")
    print("\nSkipping today (better no Short than a weak one):")
    for r in reasons:
        print(f"  - {r}")
    print(f"Saved: {note}")


def list_stories() -> None:
    """Step 3b check: print today's top 10 AI stories."""
    for i, s in enumerate(collect_and_rank_stories()[:10], start=1):
        rel = f"{s.relevance}/10" if s.relevance >= 0 else "not rated"
        print(f"{i:2}. [{rel}] {s.title}\n     outlets: {', '.join(s.outlets)} | {s.relevance_note}")


def link_video(run_dir: str, video_id: str) -> None:
    """Step 14: you uploaded by hand: connect the YouTube video id to its run folder (for retention data)."""
    from src.store import link_video_to_run

    run = Path(run_dir).expanduser().resolve()
    if link_video_to_run(video_id, str(run)):
        print(f"Linked {video_id} to {run.name}")
        return
    script = json.loads((run / "script.json").read_text(encoding="utf-8"))
    story = json.loads((run / STORY_FILE).read_text(encoding="utf-8")) if (run / STORY_FILE).exists() else {}
    timeline = run / "timeline.json"
    duration = json.loads(timeline.read_text())[-1]["end"] if timeline.exists() else None
    narration = " ".join(s.get("narration", "") for s in script.get("scenes", []))
    save_video_record(
        video_id=video_id, topic=script.get("topic", ""), title=script.get("title", ""),
        title_style=script.get("title_style", ""), posting_hour=-1, video_format="short", narration=narration,
        short_type=script.get("short_type") or story.get("short_type", ""), run_dir=str(run), duration_sec=duration,
    )
    print(f"Recorded {video_id} for {run.name}")


def upload_run(run_dir: str, no_schedule: bool = False) -> None:
    """Upload a Short you already reviewed (rendered with --no-upload or by the daily job)."""
    from src.script_writer import ClaimSource, Scene
    from src.store import link_video_to_run

    run = Path(run_dir).expanduser().resolve()
    videos = sorted(run.glob("final_*.mp4"))
    if not videos:
        raise FileNotFoundError(f"No final_*.mp4 in {run}. Render it first (python main.py --no-upload ...).")
    data = json.loads((run / "script.json").read_text(encoding="utf-8"))
    data["scenes"] = [Scene(**s) for s in data.get("scenes", [])]
    data["claims"] = [ClaimSource(**c) for c in data.get("claims", [])]
    known = set(VideoScript.__dataclass_fields__)
    script = VideoScript(**{k: v for k, v in data.items() if k in known})
    story = json.loads((run / STORY_FILE).read_text(encoding="utf-8")) if (run / STORY_FILE).exists() else {}
    source_urls = [pair[0] for pair in story.get("source_texts", [])]
    posting_hour, _ = choose_best_posting_hour_and_style()
    if not _prompt_user_approval(script, posting_hour):
        print("Not uploaded.")
        return
    print(f"Uploading {videos[-1].name} (AI disclosure on, private until {'now' if no_schedule else 'its publish time'})...")
    video_id, url = upload_to_youtube(videos[-1], script, posting_hour=posting_hour,
                                      schedule_publish=not no_schedule, allowed_urls=source_urls)
    if not link_video_to_run(video_id, str(run)):
        link_video(str(run), video_id)
    (run / "youtube.txt").write_text(f"{video_id}\n{url}\n", encoding="utf-8")
    print(f"Uploaded: {url}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Smarter With AI: fact-grounded YouTube Shorts agent")
    parser.add_argument(
        "--format",
        dest="video_format",
        default="short",
        choices=["short", "long"],
        help="short = 9:16 (Shorts), long = 16:9 (Long-form)",
    )
    parser.add_argument("--type", dest="short_type",
                        help="smarter | changing | how | news (default: the weekly mix picks one)")
    parser.add_argument("--daily", action="store_true",
                        help="Make today's Short: weekly mix, falls back to another type, skips the day if nothing is good")
    parser.add_argument("--clean", action="store_true", help="Only free space: delete big files of older Shorts")
    parser.add_argument("--dry-run", action="store_true", help="Collect, script, and quality-check only")
    parser.add_argument("--no-upload", action="store_true", help="Render the video, then stop (no approval, no upload)")
    parser.add_argument("--no-schedule", action="store_true", help="Upload as private immediately without publishAt")
    parser.add_argument("--collect-metrics", action="store_true",
                        help="Fetch YouTube views and retention curves; writes data/retention_notes.md")
    parser.add_argument("--list-stories", action="store_true", help="Print today's top 10 AI stories and stop")
    parser.add_argument("--ideas", action="store_true",
                        help="Add idea suggestions from real questions (Reddit, search) to data/topic_bank.md")
    parser.add_argument("--auto", action="store_true",
                        help="With --daily: post without the y/N approval when every automatic check passes "
                             "(same as AUTO_PUBLISH=1 in .env)")
    parser.add_argument("--viral", action="store_true",
                        help="Study AI Shorts getting more views than usual now; writes data/viral_insights.md")
    parser.add_argument("--upload", metavar="RUN_FOLDER",
                        help="Upload a Short you already rendered and reviewed (asks y/N, then schedules it)")
    parser.add_argument("--link-video", nargs=2, metavar=("RUN_FOLDER", "VIDEO_ID"),
                        help="After a manual upload: connect the YouTube video id to its run folder")
    parser.add_argument(
        "--replay",
        metavar="RUN_FOLDER",
        help="Re-use the story saved in an earlier run folder (output/<run>/story.json) instead of fetching news",
    )
    args = parser.parse_args()
    short_type = normalize_type(args.short_type) if args.short_type else None

    if args.clean:
        clean_old_runs()
    elif args.collect_metrics:
        collect_daily_metrics()
        try:
            from src.metrics import collect_retention

            collect_retention()
        except Exception as exc:
            print(f"[Retention] Skipped: {exc}")
    elif args.list_stories:
        list_stories()
    elif args.ideas:
        from src.source_finder import suggest_ideas

        print(f"Added {suggest_ideas()} idea(s) under '## suggested' in data/topic_bank.md. Review them there.")
    elif args.viral:
        from src.viral_research import research_viral

        research_viral(force=True)
    elif args.upload:
        upload_run(args.upload, args.no_schedule)
    elif args.link_video:
        link_video(*args.link_video)
    elif args.daily:
        run_daily(args.video_format, args.dry_run, args.no_schedule, args.no_upload, short_type,
                  auto=args.auto or Config.AUTO_PUBLISH)
    else:
        run_pipeline(
            video_format=args.video_format,
            dry_run=args.dry_run,
            no_schedule=args.no_schedule,
            no_upload=args.no_upload,
            replay=args.replay,
            short_type=short_type,
        )


if __name__ == "__main__":
    main()
