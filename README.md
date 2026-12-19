# Tech YouTube Automation Agent

Fact-grounded, self-learning YouTube automation agent for **Shorts (`9:16`)** and **Long-form (`16:9`)** videos.

## Pipeline Overview
1. **Collect & Rank Stories** ([src/trend_finder.py](src/trend_finder.py)): Pulls from Hacker News and tech RSS feeds, clustering stories to score by upvotes + multi-outlet coverage, then extracts full article text.
2. **Fact-Grounded AI Script** ([src/script_writer.py](src/script_writer.py)): Uses Claude, Gemini, or Ollama with only facts from the article text, requires an `"own_take"` analysis, and lists every factual claim with its source URL.
3. **Quality Checks** ([src/compliance_checker.py](src/compliance_checker.py)): Validates length, hook, original value, source links, repetition against the last 20 videos in SQLite (`data/agent.db`), and advice-style wording. Retries once on failure, then stops.
4. **Voiceover & Video** ([src/voiceover.py](src/voiceover.py), [src/media_fetcher.py](src/media_fetcher.py), [src/video_builder.py](src/video_builder.py)): Synthesizes free `edge-tts` voiceover, fetches Pexels photos (or generates gradient backgrounds), and renders `9:16` or `16:9` `.mp4` with FFmpeg.
5. **Human Approval Gate** ([main.py](main.py)): Prints the full narration and source-linked claims and waits for `y/N` approval before uploading.
6. **Scheduled Upload & AI Disclosure** ([src/youtube_uploader.py](src/youtube_uploader.py)): Learns the best posting hour and title style from past views (`src/store.py`) and uploads with `containsSyntheticMedia=True`.
7. **Daily Metrics Loop** ([src/metrics.py](src/metrics.py)): Run daily to pull view counts from YouTube so future posting hours and title styles improve over time.

## Setup (macOS)
```bash
cd "/Users/komalpreetsingh/ai agent"
python3 -m venv .venv   # Python 3.9+ works; FFmpeg is bundled via the imageio-ffmpeg package
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```
Add your `GEMINI_API_KEY`, or set `LLM_PROVIDER=claude` with `ANTHROPIC_API_KEY`, or `LLM_PROVIDER=ollama`, in `.env`. Optionally add `PEXELS_API_KEY` and `client_secrets.json` for YouTube upload/metrics.
Optional: put royalty-free music files (`.mp3`, `.m4a`, `.wav`) in `assets/music/`; otherwise a soft background pad is generated automatically.

## Usage
```bash
# 9:16 YouTube Short
python main.py --format short

# 16:9 Long-form video
python main.py --format long

# Script + quality check only
python main.py --format short --dry-run

# Render the video but stop before approval/upload (preview it in output/)
python main.py --format short --no-upload

# Daily metrics collection (feeds the learning loop)
python main.py --collect-metrics
```

## Smarter With AI workflow (IMPROVEMENT_PLAN.md steps 1-14)
```bash
# Today's Short: weekly mix of the 4 types, falls back to another type, skips the day if nothing is good (Step 13)
python main.py --daily                  # add --dry-run for the script only, --no-upload to stop before upload

# Fully automatic: make AND post today's Short to "Smarter With AI" with no y/N step (or AUTO_PUBLISH=1 in .env).
# Posts only when every automatic check passes; otherwise leaves NOT_POSTED.txt in the run folder.
python main.py --daily --auto
# Daily at 16:00: cp scripts/com.smarterwithai.daily.plist ~/Library/LaunchAgents/ && launchctl load ~/Library/LaunchAgents/com.smarterwithai.daily.plist

# What's going viral in AI Shorts (like Studio's Research tab): patterns -> data/viral_insights.md, new ideas
# at the top of data/topic_bank.md. --daily refreshes it automatically once a week.
python main.py --viral

# One Short of a chosen type (Step 2): smarter | changing | how | news
python main.py --type how --dry-run

# Top 10 AI stories today, with "does it matter to viewers?" scores (Step 3b)
python main.py --list-stories

# New topic ideas from real questions (Reddit, Google/YouTube suggestions) -> data/topic_bank.md "suggested"
python main.py --ideas

# After uploading by hand: connect the video to its run folder, so retention data can be read (Step 14)
python main.py --link-video "output/<run folder>" <youtube video id>
python main.py --collect-metrics        # views + retention curves -> data/retention_notes.md
```
What each run folder now contains: `story.json`, `brief.json` (the angle, Step 5), `tip_test.json` (type ①,
the real prompt and answer, Step 3), `script_draft.json` + `editor_report.txt` (AI editor, Step 7),
`script.json`, `quality_report.txt`, `upload_details.txt`, and after rendering `final_short.mp4`,
`timeline.json`, `first_frame.png`, thumbnails. To use your own voice for the "own take" line, save
`own_take.m4a` in the run folder when the agent asks (Step 8).
