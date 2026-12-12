# Channel Rules: Monetization, Zero Copyright & Quality

Every script, voiceover, and video produced by this agent MUST follow these rules so the channel remains eligible for the YouTube Partner Program (YPP), copyright-free, and high quality.

## 0. Channel Niche & Content Pillars (Tech & AI Learning)
- **Target Audience**: Curious learners, builders, and professionals who want to understand tech & AI clearly.
- **3 Core Pillars**:
  1. **Tech Market & Industry**: What is actually happening in the tech market and why it matters.
  2. **How AI Changes the World**: Real-world impact, future of work, and major breakthroughs.
  3. **New AI Tools & Workflows**: Practical tools and techniques people can actually use in their work.
- **Practical Takeaway**: Every script should teach the viewer at least one clear, useful insight they can remember or apply.

---

## 1. YouTube Monetization & Originality (No Reused Content)
- **Transformative Value Required**: Never read or copy an article word-for-word. Summarize the core facts in your own words and explain *why* they matter.
- **Mandatory "Own Take"**: Every video must include an original opinion, technical insight, or forward-looking analysis (`own_take`) that adds human/editorial value.
- **No Repetitious Templates**: Vary hooks, pacing, and takeaways. Never repeat topics or phrasing from your last 20 videos.
- **AI & Synthetic Media Disclosure**: Always upload with `containsSyntheticMedia = True` to comply with YouTube's altered/synthetic content policy.

---

## 2. Zero Copyright Policy (100% Safe Visuals & Audio)
- **Visuals**: Only use **Pexels** royalty-free photos (via `PEXELS_API_KEY`) or **locally generated gradient backgrounds**. Never download or embed copyrighted news images, movie/TV clips, or watermarked stock media.
- **Audio**: Only use `edge-tts` neural voiceover. Background music must be either the soft pad the agent generates itself, or royalty-free tracks you place in `assets/music/` (e.g. from the YouTube Audio Library with no attribution required). Never copyrighted music or third-party audio clips. Music stays quiet under the voice.
- **Source Attribution**: Credit the original reporting outlet(s) in the video description and list all source URLs in `claims`.

---

## 3. Fact-Grounding & Truthfulness
- **Article-Only Facts**: Use **only** facts, numbers, and events present in the extracted article text. Never invent statistics, quotes, or details.
- **Exact Numbers Everywhere**: Every number and unit (million vs billion, %) in the narration must appear in a source, and on-screen text may only show numbers that scene's narration says.
- **Multiple, Independent Sources**: Prefer stories covered by 2+ outlets. Never build a video on a lone blog, Substack, or social post. Attribute allegations and opinions to whoever made them, and stay neutral: analyse, don't campaign.
- **Claim Verification**: Every factual claim must be listed with its source URL and reviewed during the `y/N` human approval step before uploading.

---

## 4. Advertiser-Friendly & Community Guidelines
- **Clean Language**: Zero profanity, slurs, hate speech, or graphic violence.
- **No Advice-Style Wording**: Never give financial, investment, medical, or legal advice (no "you should buy", "guaranteed profit", "miracle cure", etc.).
- **Honest Metadata**: Titles (under 65 characters) and descriptions must accurately match the video content. Use 3–5 relevant hashtags max—no keyword stuffing or misleading clickbait.

---

## 5. Production Quality Standards (Retention)
- **Hook in 1–3 seconds**: Scene 1 is the most surprising fact or a sharp question (max 14 words), and its headline is on the very first frame. Never "Hey guys", "Welcome back", or a slow intro.
- **Promise early, payoff late**: Within the first 2 scenes, tell viewers what they'll find out; deliver it in the last 2 scenes.
- **Story shape**: hook → promise → fast facts in story order → payoff → (Shorts) loop line / (long) takeaway.
- **Fast pacing**: One short sentence per Shorts scene. The picture or camera move changes at least every ~2.8 seconds, and the on-screen headline changes every scene.
- **Captions**: Big, bold, 2 words at a time, burned in (many viewers watch muted).
- **Clear audio**: Voice first; music ducked well under it.
- **Shorts (`9:16`, `1080x1920`)**: 60–95 words (15–40 seconds), 5–8 scenes, subject centred. The last line leads straight back into the hook so the Short loops. No "subscribe" / "stay informed" endings.
- **Long-form (`16:9`, `1920x1080`)**: 350–550 words (~2.5–4 minutes), 8–12 scenes, ends on one clear takeaway. Title must match exactly what the video delivers.
- **Quality Gate**: Every script must pass `run_quality_checks()` (max 1 retry on failure, otherwise stop before rendering).
- **Improve from data**: Check YouTube Studio → Analytics → Audience retention, and fix the part where viewers drop off in the next video.
