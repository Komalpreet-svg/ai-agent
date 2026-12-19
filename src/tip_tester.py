"""Step 3: "Use AI Smarter" tips are proven, not just claimed.

1. The AI designs a test for the tip: the exact prompt a viewer would type, including a small, made-up sample
   input (e.g. 5 lines of biology notes), and what a good answer must do.
2. That prompt is run on a real AI, fresh, with no other instructions. The real answer is saved.
3. A separate AI call checks the answer: did the tip work? What did the answer actually do? It also picks a
   short excerpt that is copied word for word from the answer.
4. Everything goes to tip_test.json in the run folder. The script may only describe what is in that file,
   and the prompt card in the video (Step 10) shows exactly that prompt and excerpt.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
from pathlib import Path
import re

from src.llm import ask_json, ask_llm, model_name

TIP_TEST_FILE = "tip_test.json"
TIP_TEST_URL = "tip_test.json"   # how claims cite the test (an allowed source, like a URL)


@dataclass
class TipTest:
    tip: str
    situation: str
    prompt: str
    success_criteria: list[str]
    model: str
    answer: str = ""
    works: bool = False
    observed: list[str] = field(default_factory=list)
    excerpt: str = ""
    verdict_note: str = ""
    tested_at: str = ""

    def as_source_text(self) -> str:
        """The test, written like a source the script writer and fact checker can use."""
        observed = "\n".join(f"- {o}" for o in self.observed)
        return (
            f"OUR OWN TEST of the tip on {self.tested_at[:10]} using {self.model}.\n"
            f"Situation: {self.situation}\n"
            f"Exact prompt we typed:\n{self.prompt}\n\n"
            f"What the AI actually did (checked):\n{observed}\n\n"
            f"Short excerpt of the real answer: \"{self.excerpt}\"\n\n"
            f"Full real answer:\n{self.answer}"
        )


_DESIGN_PROMPT = """You design a quick, honest test of a practical AI tip for a YouTube Short.
The viewer is a smart beginner (student or professional). The tip is for ONE specific situation.

Write the EXACT prompt a viewer would type into a chatbot to use this tip. If the tip needs some input
(notes, an essay, an email), include a SHORT made-up sample inside the prompt (max 80 words, generic,
no real people, no copyrighted text). The whole prompt must fit on a phone screen: max 90 words.
Also list 2-4 things a good answer must do for the tip to count as working.

Reply ONLY JSON: {"situation": "one line", "prompt": "...", "success_criteria": ["...", "..."]}"""

_JUDGE_PROMPT = """You check whether an AI tip really worked, strictly and honestly.
Read the prompt, the success criteria and the AI's REAL answer. Do not assume anything not in the answer.

Reply ONLY JSON:
{"works": true/false,
 "observed": ["3-5 plain statements of what the answer actually did, each checkable in the answer"],
 "excerpt": "a 10-35 word excerpt COPIED WORD FOR WORD from the answer that best shows the tip working",
 "note": "one line: why it works or what went wrong"}"""


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*_`#>]", "", text)).strip()


def _verbatim_excerpt(answer: str, proposed: str) -> str:
    """Keep the judge's excerpt only if it really is in the answer; otherwise take the answer's first words."""
    clean_answer = _normalize(answer)
    clean = _normalize(proposed).strip("\"' ")
    if clean and clean in clean_answer:
        return clean
    words = clean_answer.split()
    return " ".join(words[:30]) + ("..." if len(words) > 30 else "")


def run_tip_test(tip: str, run_dir: Path) -> TipTest:
    design = ask_json(_DESIGN_PROMPT, f"TIP: {tip}")
    test = TipTest(
        tip=tip,
        situation=str(design.get("situation", "")).strip(),
        prompt=str(design.get("prompt", "")).strip(),
        success_criteria=[str(c) for c in design.get("success_criteria", [])],
        model=model_name(),
        tested_at=datetime.now().isoformat(timespec="seconds"),
    )
    if not test.prompt:
        raise RuntimeError("The tip test has no prompt; the AI could not design a test for this tip.")

    # The real run: the prompt exactly as a viewer would type it, nothing else.
    test.answer = ask_llm("", test.prompt).strip()

    verdict = ask_json(
        _JUDGE_PROMPT,
        f"TIP: {tip}\n\nPROMPT TYPED:\n{test.prompt}\n\nSUCCESS CRITERIA:\n"
        + "\n".join(f"- {c}" for c in test.success_criteria)
        + f"\n\nREAL ANSWER:\n{test.answer}",
    )
    test.works = bool(verdict.get("works"))
    test.observed = [str(o) for o in verdict.get("observed", [])]
    test.excerpt = _verbatim_excerpt(test.answer, str(verdict.get("excerpt", "")))
    test.verdict_note = str(verdict.get("note", ""))

    (run_dir / TIP_TEST_FILE).write_text(json.dumps(asdict(test), indent=2, ensure_ascii=False), encoding="utf-8")
    return test


def load_tip_test(run_dir: Path) -> TipTest | None:
    path = run_dir / TIP_TEST_FILE
    if not path.exists():
        return None
    return TipTest(**json.loads(path.read_text(encoding="utf-8")))
