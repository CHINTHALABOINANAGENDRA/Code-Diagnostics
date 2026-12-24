"""Sends code to a FREE AI model (Ollama locally, or Groq's free tier) and parses a JSON review."""
import json
import os
import re

import requests

TIMEOUT = 120
SEVERITIES = {"error", "warning", "info"}

PROMPT = """You are a senior code reviewer. Review the {language} code below.
Find real bugs, security problems, bad practices and readability issues. Do not invent issues.
Line numbers start at 1 and refer to the code exactly as given.

Reply with ONLY a JSON object, no markdown, in this shape:
{{"summary": "2-3 sentence overall assessment",
  "score": <integer 0-100 for code quality>,
  "issues": [{{"line": <int>, "severity": "error|warning|info",
               "category": "bug|security|performance|style|design",
               "message": "what is wrong", "suggestion": "how to fix it"}}]}}

Code:
```{language}
{code}
```"""


class AIUnavailable(Exception):
    pass


def provider_info():
    p = os.getenv("AI_PROVIDER", "ollama").lower()
    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile") if p == "groq" \
        else os.getenv("OLLAMA_MODEL", "qwen2.5-coder:3b")
    return {"provider": p, "model": model}


def _numbered(code):
    return code  # keep original; the model counts lines from 1


def _call_ollama(prompt):
    url = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
    model = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:3b")
    try:
        r = requests.post(f"{url}/api/chat", timeout=TIMEOUT, json={
            "model": model, "stream": False, "format": "json",
            "options": {"temperature": 0.1},
            "messages": [{"role": "user", "content": prompt}]})
    except requests.ConnectionError:
        raise AIUnavailable("Ollama is not running. Start it and run: ollama pull " + model)
    if r.status_code == 404:
        raise AIUnavailable(f"Model '{model}' is not installed. Run: ollama pull {model}")
    r.raise_for_status()
    return r.json()["message"]["content"]


def _call_groq(prompt):
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise AIUnavailable("GROQ_API_KEY is missing. Get a free key at console.groq.com.")
    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    r = requests.post("https://api.groq.com/openai/v1/chat/completions", timeout=TIMEOUT,
                      headers={"Authorization": f"Bearer {key}"},
                      json={"model": model, "temperature": 0.1,
                            "response_format": {"type": "json_object"},
                            "messages": [{"role": "user", "content": prompt}]})
    if r.status_code in (401, 403):
        raise AIUnavailable("Groq rejected the API key.")
    if r.status_code == 429:
        raise AIUnavailable("Groq free-tier rate limit reached. Try again in a minute.")
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def _parse(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise AIUnavailable("The AI model returned an unreadable answer. Try again.")
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            raise AIUnavailable("The AI model returned an unreadable answer. Try again.")


def review(code, language):
    prompt = PROMPT.format(language=language, code=_numbered(code))
    provider = os.getenv("AI_PROVIDER", "ollama").lower()
    raw = _call_groq(prompt) if provider == "groq" else _call_ollama(prompt)
    data = _parse(raw)
    n_lines = max(1, len(code.splitlines()))
    issues = []
    for it in data.get("issues", []):
        try:
            line = min(max(int(it.get("line", 1)), 1), n_lines)
        except (TypeError, ValueError):
            line = 1
        sev = str(it.get("severity", "info")).lower()
        issues.append({"line": line, "severity": sev if sev in SEVERITIES else "info",
                       "category": str(it.get("category", "review")),
                       "message": str(it.get("message", "")).strip(),
                       "suggestion": str(it.get("suggestion", "")).strip(), "source": "ai"})
    try:
        score = max(0, min(100, int(data.get("score"))))
    except (TypeError, ValueError):
        score = None
    return {"summary": str(data.get("summary", "")).strip(), "score": score,
            "issues": [i for i in issues if i["message"]]}
