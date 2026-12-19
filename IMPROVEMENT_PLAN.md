# Improvement Plan: Better Storytelling & Better Editing

## Channel Definition (decided 2026-12-12)

| | Decision |
|---|---|
| **Channel name** | **Smarter With AI** (new channel, separate from the music channel) |
| **Channel idea** | **"Get smarter about AI, and smarter with AI."** |
| **Topic** | **AI only**, not general tech. Mostly evergreen content (useful for months), news only when it's big. |
| **Viewer** | Students, working professionals, anyone curious about AI. Written for a **smart beginner**: no jargon, every technical word explained, one everyday analogy per video. |
| **Format** | **Daily YouTube Shorts** (9:16). Skip a day rather than post a weak one. |
| **Voice** | Your own voice, cloned with an AI voice tool. edge-tts stays as the fallback. |
| **Value we add** | The clearest explanation, tips that are **actually tested**, and our own take. Not speed: we don't race big news channels. |

### Short types (weekly mix, adjusted later from retention data)

| Type | What it is | Example | Per week |
|---|---|---|---|
| ① **Use AI Smarter** | One practical skill for one specific situation. The agent **tests the tip on a real AI** and shows the real prompt + real answer as on-screen cards. | "Make AI quiz you before an exam, not just summarize your notes" | ~3 |
| ② **AI Is Changing…** | Real impact on jobs, studying, health, daily life, based on reliable sources | "What AI is actually changing in a doctor's day" | ~2 |
| ③ **How AI Works** | Simple evergreen explainer with an analogy | "Why AI confidently makes things up" | ~1 |
| ④ **AI News Explained** | Only when news is big: what happened, what it means for you | "What the new model actually means for you" | ~1 (or swap for another type) |

Rules for type ①: one situation per Short (no "10 tips" lists), no brand logos or product screenshots (our own designed cards only), and never claim a result we didn't see in the test.

---

## How we work

**One step at a time.** For each step:

1. Claude makes the change for that step only.
2. We run the "Verify" checks together.
3. You check the result (read the script / watch the video) and score it.
4. Only when you say "OK" do we mark the step ✅ and move to the next one.

If a step makes things worse, we undo it before moving on.

Status: ⬜ not started · 🔄 in progress · ✅ done · ⏸ skipped

---

## Script Scorecard (used to compare before/after)

Score each script 1–5 on every line. We record the scores in the Progress Log at the bottom.

| # | Question | 1 = bad | 5 = great |
|---|---|---|---|
| 1 | **Hook**: would I stop scrolling? | generic statement | surprising fact or sharp question |
| 2 | **Clear**: would a student with no AI background understand it? | jargon, confusing | plain words, good analogy |
| 3 | **Story**: is there a reason to care? | list of facts | clear tension: what changed, what it means for me |
| 4 | **Promise kept**: does the payoff answer the promise? | promise forgotten | promise clearly paid off |
| 5 | **Own take**: is our opinion spoken in the video? | missing | clear, original insight |
| 6 | **Ending**: does the loop line flow back into the hook? | repeats hook / call-to-action | flows naturally |

## Video Scorecard

| # | Question | 1 = bad | 5 = great |
|---|---|---|---|
| 1 | **Visuals** match what is being said | gradients / random | relevant footage or data card |
| 2 | **Movement**: does the picture feel alive? | static | real motion, cuts on the beat |
| 3 | **Captions** easy to follow on mute | plain text | highlighted active word |
| 4 | **Sound**: voice natural, music + effects fit | robotic / flat | your voice, polished mix |
| 5 | **Overall**: would I watch to the end? | no | yes |

---

## Work order (decided 2026-12-12)

**Sources → script → test the scripts until they're good → only then video.**
No videos are rendered during Parts A and B (scripts only, `--dry-run`). Video work starts after the **Script Gate**.

## Step 0: Setup & Baseline Script ✅

**Goal:** get the missing pieces in place and record a "before" **script** score, so we can prove each step helps.

**You do:**
- [x] Pexels key added to `.env` (tested: works)
- [x] ElevenLabs key added to `.env` (tested: works, free plan, for Step 8)
- [x] Music in `assets/music/` (4 tracks, loudness-levelled, credits in `credits.txt`)

**Claude does:**
- [x] `git init` + push to GitHub (`.env`, data and media excluded)
- [x] Add a `--replay <run folder>` option to `main.py` so we can re-run the **same story** after every change. News changes daily, so without this we can't compare fairly. The story and its source texts are saved to `story.json` in each run folder. (Also: the story and last draft are now saved even when the quality checks fail.)
- [x] Make the baseline **script** (`--dry-run`, no video). Baseline story: `output/20261212_162202_gpt-6-3-astra` (replay it with `--replay output/20261212_162202_gpt-6-3-astra`)

**Finding:** the same story gives a different script each run, so from now on we compare **2 scripts per test**, not 1.

**Verify:**
- `story.json` exists in the run folder, and `--replay` re-uses it without fetching news again.
- You score the baseline script with the Script Scorecard → write the scores in the Progress Log.

---

## Part A: Finding the right stories

### Step 1: Update channel rules 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** RULES.md §0 already holds the channel definition; the script writer now also gets the Short type's own guide and an example script.
**Goal:** the AI knows the new channel definition (AI only, smart-beginner level, the 4 Short types and their rules).
**Files:** `RULES.md` (the script prompt reads it automatically)
**Verify:** you read the new `RULES.md` and agree it describes the channel. Replay → script is aimed at beginners.

### Step 2: Short types + topic bank 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** `data/topic_bank.md` (30 starter ideas), `src/topic_bank.py` (weekly mix, never the same type twice in a row), `src/source_finder.py` (reliable sources via Google search, 2+ independent sources required; `--ideas` adds ideas from Reddit and Google/YouTube suggestions under "suggested", ideas only). `main.py --type smarter|changing|how|news`.
**Goal:** the agent can make all 4 Short types, not only news.
**Changes:**
- A topic bank `data/topic_bank.md` with ideas for types ①②③ (Claude drafts 30 starter ideas; you edit or add anytime)
- `--type smarter|changing|how|news`, plus a weekly mix chosen automatically (see the Short types table)
- Facts for types ②③ come from reliable sources (official docs, research/lab blogs, major outlets), with the same fact-checking rules as news
- **Idea sources ≠ fact sources.** Ideas come from what real people ask about AI: Reddit questions, Google Trends, YouTube search suggestions and, later, comments on our own videos. These are used for **ideas only, never as facts**.
**Files:** new `src/topic_bank.py`, `main.py`, `src/script_writer.py`
**Verify:** you review the 30 starter ideas: would you watch these? Then generate one script of type ② or ③. Clear? Correct?

### Step 3: "Use AI Smarter" with a real test 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** `src/tip_tester.py`: designs the test prompt, runs it fresh on the AI, a separate check judges it and copies a word-for-word excerpt. Saved as `tip_test.json`; if the tip doesn't work, no Short is made from it. Claims cite `tip_test.json`; the prompt card shows the real prompt and excerpt.
**Goal:** type ① tips are proven, not just claimed.
**Changes:**
- The agent runs the tip's prompt on a real AI and saves the real answer (`tip_test.json`)
- The script may only describe results that appear in that test
- The real prompt and a short excerpt of the answer are passed to the video as on-screen cards (built in Step 10)
**Files:** new `src/tip_tester.py`, `src/script_writer.py`
**Verify:** read `tip_test.json` and the script. Does the tip really work? Does the script match the real answer?

### Step 3b: AI-only news + AI-focused sources 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** AI-keyword filter, AI sections of The Verge, TechCrunch, Ars Technica, MIT Tech Review, The Guardian, BBC Tech, plus lab blogs (counted as the company's claim, never as independent). One AI call rates each headline 0-10 for "changes something for students/professionals"; news needs 6+, 2+ outlets and an independent source, otherwise another type. Check with `python main.py --list-stories`.
**Goal:** when type ④ runs, it picks only important AI stories.
**Changes:**
- Drop non-AI tech stories; score "does this change something for students or professionals?"
- Add AI-focused sources (candidates to test: AI sections of major outlets, AI lab blogs)
- Keep the existing rules: 2+ independent outlets, never a lone blog/social post. If no story is strong enough, use another type that day.
**Files:** `src/trend_finder.py`, `config.py`, `main.py`
**Verify:** run story collection only → print the top 10. Are they all AI and worth a video?

---

## Part B: Storytelling (script)

### Step 4: Stronger AI model 🟡 (switched; waiting for your scores)
**Goal:** the current default `gemini-3.5-flash-lite` is fast but weak at storytelling.
**Options:** `LLM_PROVIDER=claude` + `ANTHROPIC_API_KEY` (paid, best writing), or a stronger, non-"lite" Gemini model via `GEMINI_MODEL`.
**Files:** `.env`, maybe `config.py`
**Verify:** replay the baseline story → compare scorecard. Note the cost per script (it matters at one video per day).
**Result (2026-12-13, water story):** flash-lite failed the checks on the first try 2/2 and wrote fact lists; `gemini-3.8-flash` passed 5/5 on the first try and wrote scripts with tension. Switched to `gemini-3.8-flash` (free) with automatic retry and fallback to flash-lite (it returned 503 "high demand" 2 of 5 times). OpenAI key added but has no credits.
**Also added:** `LESSONS.md`, real results from each published Short, read by the script writer before every script.

### Step 5: Angle finder ("story brief") 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** `write_brief()` in `src/script_writer.py` → `brief.json` (surprise, what changed, why the viewer cares, the one question + answer, analogy, catch, our take, jargon to explain); the script is written on it.
**Goal:** before writing, the AI decides *why this matters to a student or professional*.
**Change:** a new first AI call returns a short brief: the surprise, what changed, what it means for the viewer, the one question the Short answers, an everyday analogy, and our take.
**Files:** `src/script_writer.py`; the brief is saved as `brief.json` in the run folder.
**Verify:** read `brief.json`. Is the angle interesting? Is the analogy correct? Is it based only on the sources?

### Step 6: Explainer story prompt 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** plain-language rules, our take spoken in one scene tagged "take" (checked), one example per type in `prompts/examples/` (#6 and #5 are your real Shorts; the smarter and news examples are written by Claude, please replace them with your own once you have them). The fixed hook→promise→payoff→loop shape was NOT added, because of the 2026-12-15 "no fixed formula" decision. Length test: `SHORT_LENGTH=standard` (60-95 words) or `longer` (90-130) in `.env`.
**Goal:** the script explains a story built on the brief, not a list of facts.
**Changes:**
- Story shape: hook → what happened (simple words) → why it matters to you → our take → loop line
- Plain-language rules: define every technical word, use the analogy, no jargon
- The `own_take` must be **spoken** in the payoff scene
- The promise must be a question that the payoff answers
- One example script we like per Short type (4 total), stored in `prompts/examples/`
- **Test the length:** current 60–95 words (~25–35 s) vs 90–130 words (~35–50 s)
**Files:** `src/script_writer.py`, `src/compliance_checker.py` (length limits), new `prompts/` folder
**Verify:** replay → script scorecard lines 2–5 should go up. All fact checks still pass.

### Step 7: AI editor (review + rewrite) 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** `src/script_editor.py`: scores the 6 scorecard lines + fact problems; any line below 4 → one rewrite; the rewrite is kept only if it passes every check. `script_draft.json` + `editor_report.txt` (scores before/after and the changed lines). Turn off with `SCRIPT_EDITOR=0`. Scorecard line 6 now means "complete, satisfying ending" (not "loop"), per the no-formula decision.
**Goal:** a second AI pass judges the script like a YouTube editor and fixes weak scenes.
**Change:** the editor scores the draft on the Script Scorecard; any line below 4 → rewrite with notes (max 1 rewrite). The editor's notes are saved to `editor_report.txt`.
**Files:** new `src/script_editor.py`, `main.py`
**Verify:** compare draft vs edited script side by side. Are the edits actually better? Still fact-correct?

---

## 🚧 Script Gate (before any video work) ⬜
**Goal:** prove the scripts are good before spending effort on video.
**Test:** generate 2 scripts of each Short type (8 total) with the finished script pipeline.
**Pass when:** you score every script **4 or higher on average**, no line below 3, and all fact checks pass.
If a type fails, we go back and fix that part of Part A/B first.

---

## Part C: Voice & video editing

### Step C0: Video baseline ⬜
**Goal:** render one Short from a gate-approved script with the **current** video editor (now with Pexels footage and your music) and score it with the Video Scorecard. This is the "before" for Steps 8–12.

### Step 8: Your voice 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** `TTS_PROVIDER=elevenlabs` + `ELEVENLABS_VOICE_ID` (your clone, with exact word timings for captions; edge-tts fallback for the whole video). Option B hybrid: before the voiceover the agent prints the "own take" line and waits while you save `own_take.m4a` in the run folder; that scene then uses your real recording (silence trimmed, levelled). `OWN_TAKE_RECORDING=off` to skip the pause. Still to do by you: make the voice clone, and the policy checklist below.
**Goal:** narration in your own voice, unique to the channel, and safe under YouTube policy.
**Voice test (2026-12-12):** user liked **Ava** (edge-tts `en-US-AvaMultilingualNeural`) and **Aoede** (Gemini `gemini-3.8-flash-tts`).
- Now: `TTS_PROVIDER=gemini` (Aoede) with automatic fallback to Ava for the **whole** video.
- ⚠️ Gemini free tier = **10 voice requests per day** (one per scene, so ~1 Short/day with no room for retries). Needs billing or a one-request-per-video approach.
- ⚠️ edge-tts is an **unofficial** service: fine for testing, must be replaced (Gemini paid / ElevenLabs paid / own voice) **before monetization**.
- Gemini gives no word timings: caption timing is estimated per word (good enough for 2-word captions; make exact later).

**Decision (2026-12-12): Option B, Hybrid.** How it will work: the script passes the checks → the agent shows you the "own take" line → you record it on your phone and drop the file into the run folder → the agent renders the video with the clone + your real line.

**Options considered:**
- **A. Record yourself** (safest for monetization): the agent writes the script, you read it into your phone (~5 min/day), the agent does everything else. Caption timing comes from free local speech-to-text.
- **B. Hybrid** (recommended start): the cloned voice reads the script, but you record the **"own take" line** yourself, and record a full Short yourself some days.
- **C. Full clone:** the cloned voice reads everything. It's allowed if disclosed and the content is valuable, but it's the most "automated-looking" option.

**Clone tools:** ElevenLabs (best quality, paid plan) or a free open-source clone on your Mac (lower quality, harder setup).
**Changes:** new voice provider in `src/voiceover.py`, chosen in `.env`; edge-tts stays as the fallback. Word timings for captions must still work.
**Verify:** listen. Does it sound like you? Natural pacing? Captions still in sync?

**YouTube policy checklist (applies to every option):**
- [ ] Keep the AI disclosure on (`containsSyntheticMedia=True`, already in `src/youtube_uploader.py`). A cloned voice is realistic synthetic content, so it must be disclosed.
- [ ] Clone **only your own voice**. Never anyone else's.
- [ ] Voice samples stay private (your Mac / your voice-tool account only).
- [ ] Channel "About" says: "Narration uses an AI clone of my own voice; I write, test and review every video."
- [ ] Never present the voice as a doctor, lawyer or financial expert, and no medical/legal/financial advice (YouTube's 2026 "AI personas on sensitive topics" rule).
- [ ] Don't look mass-produced: rotate the 4 Short types and vary visuals and structure (repetition check stays on).
- [ ] Really review every video at the `y/N` approval step; don't just press "y".
- [ ] Keep each run folder (script, sources, tip tests) as proof of original work in case of a wrong flag or appeal.
- [ ] Before applying for monetization, read YouTube's current YPP policy page; rules change often.

### Step 9: Better visuals: Pexels video clips + smarter search 🔄 (code built 2026-12-19; waiting for your check and score)
**Built (2026-12-19):** Pexels **videos** first (sharp, not 4K, ≥3 s), then photos, then gradients. For the hook scene, video previews and photos are judged together by the first-frame check, and the chosen video is downloaded only after it wins. `PEXELS_VIDEOS=0` turns it off.
**Goal:** moving footage instead of still photos, and visuals that match the sentence.
**Changes:**
- The AI writes concrete, filmable search terms ("student using laptop in library", not "data stream")
- Use Pexels **Videos** first, then fall back to photos, then gradients
**Files:** `src/script_writer.py` (visual_query rules), `src/media_fetcher.py`, `src/video_builder.py`
**Verify:** watch the video, then score Video Scorecard lines 1 and 2. Check every clip is from Pexels (no copyright risk).
**Done first (after Short #4):** `src/first_frame.py` looks at 8 photos for the hook scene, drops dark ones, and one Gemini vision call scores each for "shows the hook's object, AI obvious, not a person reacting, nothing unsafe". The best go first. Each run saves `first_frame.png` + `first_frame_report.txt`. Tested on Short #4's real photos: gamer photo too dark (34), the other two 2/10 → WARNING. The script prompt and quality check now also flag emotion searches ("frustrated man yelling") and headlines that need the voice to make sense.

### Step 10: Data cards, prompt cards & simple diagrams 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** `src/data_cards.py`: prompt card ("WE TESTED IT": the real prompt types in, then the real answer excerpt), number card (counts up; the check makes sure the same scene says that number, max 2), diagram (2-4 steps appear one by one). The script writer chooses cards per scene; content stays in the top two thirds, clear of captions.
**Goal:** our own designed visuals where stock footage can't help:
- **Prompt cards** for type ①: the real prompt typing in, then the real AI answer (from Step 3), as a clean chat-style card with no brand logos
- **Number cards**: a key number animated (e.g. "2.6%" counting up)
- **Simple diagrams** for type ③ (e.g. "input → model → output")
**Files:** new `src/data_cards.py`, `src/video_builder.py`
**Verify:** prompt cards show exactly the tested prompt and answer; numbers exactly match the narration (quality check stays enforced); diagrams are correct and easy to read on a phone.

### Step 11: Animated captions 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** karaoke `.ass` captions: 2-word groups pop in, the spoken word turns yellow, placed at ~70% height clear of the Shorts buttons. `KARAOKE_CAPTIONS=0` goes back to the old SRT captions.
**Goal:** the spoken word is highlighted in colour and pops in (karaoke style), easy to follow on mute.
**Files:** `src/voiceover.py` (ASS subtitles instead of SRT), `src/video_builder.py`
**Verify:** captions stay in sync with the voice, and the YouTube Shorts buttons don't cover them.

### Step 12: Transitions + sound effects 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** 0.25 s transitions between scenes (slide, zoom, wipe, rotating), timed so each scene still starts with its voice; a soft whoosh on scene cuts and a pop on number/prompt cards, generated locally with FFmpeg, mixed well under the voice. `TRANSITIONS=0` / `SOUND_EFFECTS=0` to turn off.
**Goal:** quick whip/zoom transitions between scenes, a soft whoosh on cuts and a pop on numbers. The sounds are generated locally, so there's no copyright risk.
**Files:** `src/video_builder.py`
**Verify:** feels energetic but not noisy; voice always clearly on top.

---

## Part D: Daily routine & learning

### Step 13: Daily routine 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** `python main.py --daily`: picks today's type from the weekly mix, tries a second type if the first can't pass, otherwise skips the day and saves `output/SKIPPED_<date>.txt` with the reasons. The y/N approval stays.
**Goal:** one simple daily command (or a scheduled job) that makes the day's Short and waits for your approval.
**Changes:** if no story or explainer passes the quality checks, it **skips the day** and tells you why. The `y/N` approval step stays.
✅ Done early (2026-12-12): `src/upload_details.py` saves `upload_details.txt` with every run: 3 title options, description with sources + AI disclosure + max 5 hashtags, tags, pinned comment, suggested post time (18-21 IST tested), upload settings, pre-publish checklist and what to check after 24-48h. The API uploader uses the same description and tags. Ready to copy-paste for **manual upload**. Update 2026-12-19: since 2026-11-02 YouTube no longer locks API uploads from unaudited projects to private, so `--daily --auto` uploads and schedules each Short to go public at PUBLISH_TIME (19:45) on Smarter With AI.
**Verify:** run it 3 days in a row. Did it pick well? How long did your review take?

### Step 14: Audience retention feedback 🔄 (code built 2026-12-19; waiting for your check and score)
**Built:** `--link-video <run folder> <video id>` after a manual upload; `--collect-metrics` now also reads each Short's retention curve (YouTube Analytics API, separate login token so uploads aren't affected), finds the biggest drop and the scene playing then (`timeline.json`), and writes `data/retention_notes.md` with a per-type summary. The script writer reads it before every script. Needs `client_secrets.json` with the YouTube Analytics API enabled.
**Goal:** learn *where* viewers drop off, and feed that into the next script's prompt.
**Needs:** `client_secrets.json` (YouTube API) and about 2 weeks of uploaded Shorts.
**Files:** `src/metrics.py`, `src/store.py`, `src/script_writer.py`
**Verify:** the next script prompt includes a note like "viewers drop at second 8 in news Shorts (context too slow)". Also compare which Short type and length hold viewers better.




## Progress Log

| Date | Step | Script score (H/C/S/P/T/E) | Video score (V/M/C/S/O) | Notes / decision |
|---|---|---|---|---|
| 2026-12-12 | Plan | – | – | Channel defined: AI only, smart-beginner level, daily Shorts, cloned voice |
| 2026-12-12 | Plan | – | – | Mostly evergreen: 4 Short types ("Use AI Smarter" with tested tips is the main one); news only when big |
| 2026-12-12 | Plan | – | – | Voice: Option B (clone + your real "own take" line) |
| 2026-12-12 | 0 Baseline (script A) | 2/1/2/3/1/1 | – | Jargon, broken loop, no 'why care', take not spoken |
| 2026-12-12 | 0 Baseline (script B) | 4/3/2/2/1/2 | – | Good concrete hook (tennis); loop repeats hook; take not spoken. User prefers B |
| 2026-12-13 | Short #1 live (GPT-6.3 Astra, 0:27) | – | – | ~23h: 446 views, 122 engaged, 0.6 h watch time, 0 subs, **stayed 27.7% / swiped 72.3%**, avg view 0:13 (~48%), 3 likes, 0 shares. Views stopped after ~3h. First frame (B&W still tennis photo + "AI WATCHES TENNIS") reads as sports, not AI; topic (a model launch) is low-stakes for a beginner; title started with the model number. Middle scenes ("New AI model", server room) likely lose viewers: check the retention graph when ready. Next: bright, moving first shot; hook = the viewer's own question |
| 2026-12-13 | 4 Model test (water story) | lite 3/4/2/3/2/3, 3/3/2/3/2/3 · 3.8-flash 3/3/4/4/3/2, 4/3/4/4/4/2 (Claude's scores) | – | 3.8-flash clearly better; with LESSONS.md all 3 new scripts opened on the viewer's question. Endings still weak; opinions not always attributed |
| 2026-12-13 | Short #2 made (water, 0:32) | hand-polished from script 6 | – | First frame: pouring water + "DOES CHATGPT WASTE WATER?"; Ava voice; 94 words. Check its numbers on 2026-12-14/15 and add to LESSONS.md |
| 2026-12-14 | Short #2 live (water, 0:33) | – | – | ~23h: **547 engaged views** (was 122), **stayed 50.4%** (was 27.7%), avg view 0:20/0:33 ≈61% (was ~48%), watch 3.4 h (was 0.6), 15 likes, 4 shares, 1 comment, 0 subs, 25% from search; pushed for ~15 h (was ~3 h). New opening worked. Comment: 'water evaporates, do research' → partly fair ('waste' unexplained) → lessons 4–5 in LESSONS.md |
| 2026-12-14 | Short #3 made (why ChatGPT makes things up, 0:34) | 3 AI scripts, hand-polished | – | Evergreen 'How AI Works' + searchable question title. AI drafts called it 'lying' (wrong + loaded word) → fixed to 'guessing'. 4 of 9 stock photos showed exam cheating → replaced (dice for 'lucky guess'). Agent fixes: thumbnail text fits width; long tags no longer become hashtags |
| 2026-12-15 | Short #3 live (why ChatGPT makes things up, 0:34) | – | – | ~23.5h: 924 views (384 engaged), stayed 42.7%, avg view 0:14/0:34 ≈41% (lowest), 0 shares, (between #1 27.7% and #2 50.4%), 2.0 h watch, 9 likes, 0 subs; latest hour 100% search. Hypothesis: 'why' hook + generic stock pose < yes/no question with surprising concrete answer + object on screen → lessons 6–8 |
| 2026-12-15 | No fixed formula | – | – | User decision: no template; each Short gets its own shape under RULES §2 guidelines + one analogy, for YPP. Removed the forced hook→promise→payoff→loop check; agent now sees our recent openings/endings and must not reuse them; RULES §8 Monetization readiness. Fix: fact check now uses all sources |
| 2026-12-15 | Short #4 made (should you be polite to ChatGPT?, 0:34) | AI draft had an invented GPS analogy + over-general advice → rewritten | – | New shape: statement hook (not a question) → study result → catch → older study → own take → surprising Altman ending. First frame: man yelling at computer |
| 2026-12-16 | Short #4 results after ~24h | Worst stay rate yet: 19.9% stayed, 238 engaged views, 3 likes, 0 shares | – | Cause most likely the first frame: dark gamer-rage stock photo, no AI visible, cryptic headline. Broke our own lessons 3 and 7. Lessons 11–13 added; first-frame check should be enforced (Step 9) |
| 2026-12-16 | First-frame check built (Step 9, part 1) | Would have flagged Short #4: dark photo dropped, others 2/10, quality warning on 'frustrated man yelling at laptop' | – | Brightness bar 70 so Short #2's kettle (62) is ranked lower, not banned |
| 2026-12-16 | Short #5 made (can AI detectors tell if you used ChatGPT?, 0:35) | AI draft good on facts; garbled coffee/spiders analogy and 61.22% rewritten | – | ONE change vs #3/#4 on purpose: the opening. First-frame check picked a bright laptop-typing photo (9/10 of 8); headline works with sound off. Same ~34 s length so the opening is what we test. All facts are from 2023 and the script says so |
| 2026-12-17 | Short #5 results + topic-variety rule | 25.9% stayed (up from 19.9%), ~57% viewed, 83 engaged views, 5 likes, 0 shares | – | Stay rate fell while every title said ChatGPT. New rule: at most 1 in 3 Shorts names one product; prefer real problems AI helps with. Agent sees recent titles; quality check warns |
| 2026-12-17 | Short #6 made (AI helps doctors find breast cancer, MASAI trial, 0:35) | Not ChatGPT. Lancet trial, independent sources, the catch spoken. AI draft overclaimed ("AI caught 29%", "burnout") → rewritten | – | First-frame check chose a TEETH x-ray; Pexels mammogram results had nudity (check blocked them). Check now scores lookalike subjects 0-3. First frame: pink ribbon + "With AI: 29% more cancers". 12% interval-cancer drop left out: not statistically significant |
| 2026-12-19 | Steps 1-3b, 5-14 built | – | – | Code for every remaining step built in one go (user asked to implement all). Each step stays 🔄 until you run its Verify check and score it. Not done by the agent: making your voice clone, YouTube policy checklist, scoring. |
