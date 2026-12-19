"""Step 7: AI editor. A second AI pass judges the script like a YouTube Shorts editor and fixes weak scenes.

The editor scores the draft on the Script Scorecard (IMPROVEMENT_PLAN.md). If any line scores below 4, it
rewrites the script once using its own notes. The rewrite is kept only if it still passes every quality and
fact check; otherwise the original draft stays. Notes go to editor_report.txt, the draft to script_draft.json.
"""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
from typing import Callable

from src.llm import ask_json
from src.script_writer import VideoScript, _source_block, attach_tip_cards, parse_script
from src.trend_finder import StoryCandidate

SCORECARD = {
    "hook": "Hook: would a viewer stop scrolling? (1 generic statement, 5 surprising fact or sharp question)",
    "clear": "Clear: would a student with no AI background understand it? (1 jargon, 5 plain words + good analogy)",
    "story": "Story: is there a reason to care? (1 list of facts, 5 clear tension: what changed, what it means for me)",
    "promise": "Promise kept: does the video answer the question it raises? (1 forgotten, 5 clearly answered)",
    "take": "Own take: is our opinion spoken, original and useful? (1 missing, 5 clear, original insight)",
    "ending": "Ending: is the last line complete and satisfying, without a call to action and without "
              "repeating the hook word for word? (1 weak, 5 memorable)",
}
PASS_SCORE = 4

_REVIEW_PROMPT = """You are a demanding YouTube Shorts editor for "Smarter With AI" (AI explained for smart beginners).
Score the draft script 1-5 on each scorecard line, with a short, concrete note for anything below 5
(name the scene number and say exactly what to change).

SCORECARD:
{scorecard}

Also check the facts: every fact and number must be in the SOURCES (or the TIP TEST). List any that are not.

Reply ONLY JSON:
{{"scores": {{"hook": 4, "clear": 3, "story": 4, "promise": 5, "take": 3, "ending": 4}},
  "notes": {{"clear": "Scene 3 says 'inference' without explaining it.", ...}},
  "fact_problems": ["..."]}}"""

_REWRITE_PROMPT = """You are rewriting a YouTube Short script for "Smarter With AI" using the editor's notes.
Fix ONLY what the notes ask for; keep everything that already works. Keep every rule of the original task:
same JSON format and fields, facts ONLY from the SOURCES (or TIP TEST), every number exactly as in the sources
and listed in "claims", on-screen text uses only words/numbers from its scene, one scene tagged beat "take",
the same length limits, and keep any "card" fields valid.

Return ONLY the complete corrected script as JSON, in exactly the same format as the draft."""


def _script_json(script: VideoScript) -> str:
    data = asdict(script)
    for key in ("topic", "title_style", "short_type"):
        data.pop(key, None)
    return json.dumps(data, indent=1, ensure_ascii=False)


def review(script: VideoScript, story: StoryCandidate, tip_test=None) -> dict:
    _, sources = _source_block(story)
    extra = f"\n\nTIP TEST:\n{tip_test.as_source_text()[:3000]}" if tip_test is not None else ""
    return ask_json(
        _REVIEW_PROMPT.format(scorecard="\n".join(f"- {k}: {v}" for k, v in SCORECARD.items())),
        f"DRAFT SCRIPT:\n{_script_json(script)}\n\nSOURCES:\n{sources}{extra}",
    )


def _format_report(label: str, result: dict) -> str:
    scores = result.get("scores", {})
    notes = result.get("notes", {})
    lines = [f"{label}:"]
    for key in SCORECARD:
        score = scores.get(key, "?")
        note = notes.get(key, "")
        lines.append(f"  {key:<8} {score}/5  {note}".rstrip())
    for problem in result.get("fact_problems", []) or []:
        lines.append(f"  FACT PROBLEM: {problem}")
    return "\n".join(lines)


def _weak_lines(result: dict) -> list[str]:
    scores = result.get("scores", {})
    weak = []
    for key in SCORECARD:
        try:
            if float(scores.get(key, 5)) < PASS_SCORE:
                weak.append(key)
        except (TypeError, ValueError):
            continue
    return weak


def edit_script(
    script: VideoScript,
    story: StoryCandidate,
    run_dir: Path,
    check: Callable[[VideoScript], object],
    tip_test=None,
) -> VideoScript:
    """Review the draft; rewrite once if a scorecard line is below 4. Returns the script to use."""
    report: list[str] = []
    try:
        first = review(script, story, tip_test)
    except Exception as exc:
        (run_dir / "editor_report.txt").write_text(f"Editor skipped: {exc}\n", encoding="utf-8")
        print(f"   Editor skipped: {exc}")
        return script
    report.append(_format_report("DRAFT", first))
    weak = _weak_lines(first)
    if not weak and not first.get("fact_problems"):
        report.append("\nNo line below 4 and no fact problems: draft kept as is.")
        (run_dir / "editor_report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
        print("   Editor: draft is strong (no line below 4).")
        return script

    (run_dir / "script_draft.json").write_text(json.dumps(asdict(script), indent=2, ensure_ascii=False), encoding="utf-8")
    notes = first.get("notes", {})
    fix_list = [f"- {k}: {notes.get(k, 'improve this')}" for k in weak]
    fix_list += [f"- FACT: {p}" for p in first.get("fact_problems", []) or []]
    _, sources = _source_block(story)
    extra = f"\n\nTIP TEST:\n{tip_test.as_source_text()[:3000]}" if tip_test is not None else ""
    try:
        data = ask_json(
            _REWRITE_PROMPT,
            "EDITOR NOTES TO FIX:\n" + "\n".join(fix_list)
            + f"\n\nDRAFT SCRIPT:\n{_script_json(script)}\n\nSOURCES:\n{sources}{extra}",
        )
        edited = parse_script(data, story, script.title_style)
        attach_tip_cards(edited, tip_test)
    except Exception as exc:
        report.append(f"\nRewrite failed ({exc}); draft kept.")
        (run_dir / "editor_report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
        return script

    quality = check(edited)
    if not quality.passed:
        report.append("\nRewrite FAILED the quality/fact checks, so the draft is kept:\n" + quality.format_report())
        (run_dir / "editor_report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
        print("   Editor: rewrite failed the checks; keeping the draft.")
        return script

    try:
        report.append("\n" + _format_report("AFTER REWRITE", review(edited, story, tip_test)))
    except Exception as exc:
        report.append(f"\n(Second review skipped: {exc})")
    report.append("\nDraft vs edited narration:")
    for i in range(max(len(script.scenes), len(edited.scenes))):
        before = script.scenes[i].narration if i < len(script.scenes) else ""
        after = edited.scenes[i].narration if i < len(edited.scenes) else ""
        marker = "  " if before == after else "* "
        report.append(f"{marker}{i + 1}. {before}\n     -> {after}" if before != after else f"{marker}{i + 1}. {after}")
    (run_dir / "editor_report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"   Editor: rewrote weak lines ({', '.join(weak)}); edited script passes the checks.")
    return edited
