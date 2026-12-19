"""One place to call the text AI (Gemini, Claude or Ollama), used by every step that writes or judges text.

ask_llm(): plain text reply.  ask_json(): reply parsed as JSON (asks once more if the JSON is broken).
"""
from __future__ import annotations

import json
import re
import time

import requests

from config import Config


class LLMFormatError(ValueError):
    """The AI returned something that could not be parsed as JSON."""


def extract_json(raw_text: str):
    cleaned = raw_text.strip()
    match = re.search(r"```(?:json)?\s*([\[{].*[\]}])\s*```", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(1)
    elif not cleaned.startswith(("{", "[")):
        # Tolerate a sentence before/after the JSON.
        starts = [i for i in (cleaned.find("{"), cleaned.find("[")) if i != -1]
        if starts:
            first = min(starts)
            last = max(cleaned.rfind("}"), cleaned.rfind("]"))
            if last > first:
                cleaned = cleaned[first : last + 1]
    return json.loads(cleaned)


def _call_gemini(system_prompt: str, user_prompt: str, tools: list | None = None):
    """Call the main Gemini model; on "busy" errors retry, then fall back to the backup model.

    Returns the text, or the whole response object when `tools` is given (search grounding).
    """
    from google import genai
    from google.genai import types

    if not Config.GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY is missing in .env")
    client = genai.Client(api_key=Config.GEMINI_API_KEY)
    models = [Config.GEMINI_MODEL]
    if Config.GEMINI_FALLBACK_MODEL and Config.GEMINI_FALLBACK_MODEL != Config.GEMINI_MODEL:
        models.append(Config.GEMINI_FALLBACK_MODEL)
    config = types.GenerateContentConfig(tools=tools) if tools else None
    last_error: Exception | None = None
    for model in models:
        for attempt in range(3):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=f"{system_prompt}\n\n{user_prompt}".strip(),
                    config=config,
                )
                if model != Config.GEMINI_MODEL:
                    print(f"   (used backup model {model})")
                return response if tools else (response.text or "")
            except Exception as exc:  # google.genai raises ServerError / ClientError
                message = str(exc)
                busy = any(code in message for code in ("503", "UNAVAILABLE", "500", "429"))
                if not busy:
                    raise
                last_error = exc
                if "PerDay" in message:
                    break  # daily quota: waiting won't help, try the backup model
                wait = 10 * (attempt + 1)
                print(f"   {model} is busy, retrying in {wait}s...")
                time.sleep(wait)
    raise RuntimeError(f"All Gemini models failed: {last_error}")


def _call_claude(system_prompt: str, user_prompt: str) -> str:
    import anthropic

    if not Config.ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY is missing in .env")
    client = anthropic.Anthropic(api_key=Config.ANTHROPIC_API_KEY)
    kwargs = {"system": system_prompt} if system_prompt else {}
    response = client.beta.messages.create(
        model=Config.ANTHROPIC_MODEL,
        max_tokens=16000,
        messages=[{"role": "user", "content": user_prompt}],
        output_config={"effort": "medium"},
        # If a safety classifier declines, the API retries on a fallback model inside the same call.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        **kwargs,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request; try a different story.")
    return "".join(b.text for b in response.content if b.type == "text")


def _call_ollama(system_prompt: str, user_prompt: str, json_mode: bool) -> str:
    url = f"{Config.OLLAMA_BASE_URL.rstrip('/')}/api/generate"
    payload = {"model": Config.OLLAMA_MODEL, "prompt": f"{system_prompt}\n\n{user_prompt}".strip(), "stream": False}
    if json_mode:
        payload["format"] = "json"
    resp = requests.post(url, json=payload, timeout=180)
    resp.raise_for_status()
    return resp.json().get("response", "")


def model_name() -> str:
    """Which AI answers, for reports (e.g. "gemini-3.8-flash")."""
    return {
        "gemini": Config.GEMINI_MODEL,
        "claude": Config.ANTHROPIC_MODEL,
        "ollama": Config.OLLAMA_MODEL,
    }.get(Config.LLM_PROVIDER, Config.LLM_PROVIDER)


def ask_llm(system_prompt: str, user_prompt: str, json_mode: bool = False) -> str:
    if Config.LLM_PROVIDER == "claude":
        return _call_claude(system_prompt, user_prompt)
    if Config.LLM_PROVIDER == "gemini":
        return _call_gemini(system_prompt, user_prompt)
    if Config.LLM_PROVIDER == "ollama":
        return _call_ollama(system_prompt, user_prompt, json_mode)
    raise ValueError(f"Unsupported LLM_PROVIDER: {Config.LLM_PROVIDER}")


def ask_json(system_prompt: str, user_prompt: str):
    """Ask for JSON; if the reply isn't valid JSON, ask once more."""
    raw = ask_llm(system_prompt, user_prompt, json_mode=True)
    try:
        return extract_json(raw)
    except json.JSONDecodeError:
        raw = ask_llm(system_prompt, user_prompt + "\n\nYour last reply was not valid JSON. Return ONLY the JSON.", True)
        try:
            return extract_json(raw)
        except json.JSONDecodeError as exc:
            raise LLMFormatError(f"AI reply was not valid JSON: {exc}") from exc
