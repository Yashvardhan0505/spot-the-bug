"""Asks AI models for code, through each provider's free API.

A model is named "provider:model", e.g. "groq:openai/gpt-oss-20b". Keys
come from the environment or from .env (never committed): GEMINI_API_KEY
for Google AI Studio, GROQ_API_KEY for Groq. They go in request headers,
never in URLs. "ollama" models run on this computer and need no key.

    python -m pipeline.models      # list the models your keys can use
"""

import http.client
import json
import os
import re
import textwrap
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USER_AGENT = "spot-the-bug-pipeline"
MAX_WAIT = 120  # seconds; a rate limit that asks for longer is a daily limit


def load_env(path=ROOT / ".env"):
    """Reads KEY=value lines from .env into os.environ (real variables win)."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.strip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


class Provider:
    key_name = ""
    interval = 0.0  # seconds between requests, to stay under the free rate limit

    def __init__(self):
        self.key = os.environ.get(self.key_name, "")
        if not self.key:
            raise RuntimeError(f"{self.key_name} is not set; put it in .env (see .env.example)")
        self.next_time = 0.0

    def ask(self, model, prompt, temperature):
        """Returns the model's reply as text. Waits out rate limits and retries
        server errors; raises RuntimeError if it still fails."""
        url, headers, body = self.request(model, prompt, temperature)
        for attempt in range(6):
            time.sleep(max(0.0, self.next_time - time.monotonic()))
            self.next_time = time.monotonic() + self.interval
            try:
                return self.reply(_post(url, headers, body))
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 504):
                    raise RuntimeError(f"{e.code} from {type(self).__name__}: {e.read()[:300]!r}") from None
                wait = float(e.headers.get("Retry-After") or 0) or min(60, 5 * 2**attempt)
                if wait > MAX_WAIT:  # a daily limit: waiting would stall every other model too
                    raise RuntimeError(f"limit reached, free again in {wait / 60:.0f} min") from None
                time.sleep(wait)
            # network trouble (dropped connection, timeout, cut-off reply): wait and retry
            except (OSError, http.client.HTTPException, ValueError):
                time.sleep(min(60, 5 * 2**attempt))
        raise RuntimeError(f"{type(self).__name__} kept failing (rate limit or outage); try again later")


class Gemini(Provider):
    key_name = "GEMINI_API_KEY"
    interval = 6.5  # the free tier allows about 10 requests a minute
    base = "https://generativelanguage.googleapis.com/v1beta"
    thinking = None  # e.g. "low": the gate's fixer otherwise thinks for minutes per answer

    def request(self, model, prompt, temperature):
        config = {"temperature": temperature}
        if self.thinking:
            config["thinkingConfig"] = {"thinkingLevel": self.thinking}
        return (f"{self.base}/models/{model}:generateContent", {"x-goog-api-key": self.key},
                {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": config})

    @staticmethod
    def reply(data):
        # A blocked prompt has no candidates; "thought" parts are the model thinking aloud, not its answer.
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))

    def models(self):
        data = _get(f"{self.base}/models?pageSize=1000", {"x-goog-api-key": self.key})
        return sorted(m["name"].removeprefix("models/") for m in data.get("models", [])
                      if "generateContent" in m.get("supportedGenerationMethods", []))


class Groq(Provider):
    key_name = "GROQ_API_KEY"
    interval = 2.5  # the free tier allows about 30 requests a minute
    base = "https://api.groq.com/openai/v1"

    def request(self, model, prompt, temperature):
        return (f"{self.base}/chat/completions", {"Authorization": f"Bearer {self.key}"},
                {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": temperature})

    @staticmethod
    def reply(data):
        return data["choices"][0]["message"]["content"] or ""

    def models(self):
        data = _get(f"{self.base}/models", {"Authorization": f"Bearer {self.key}"})
        return sorted(m["id"] for m in data.get("data", []))


class Ollama(Groq):
    """Models on this computer (https://ollama.com): no key, no daily limit. Same API shape as Groq's."""
    interval = 0.0
    base = "http://localhost:11434/v1"

    def __init__(self):
        self.key = "unused"
        self.next_time = 0.0


PROVIDERS = {"gemini": Gemini, "groq": Groq, "ollama": Ollama}


def _post(url, headers, body):
    request = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={
        **headers, "Content-Type": "application/json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=300) as response:  # thinking models can take minutes
        return json.load(response)


def _get(url, headers):
    request = urllib.request.Request(url, headers={**headers, "User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


FENCE = re.compile(r"```[ \t]*([A-Za-z]*)[^\n]*\n(.*?)```", re.DOTALL)


def extract_code(reply, language):
    """The code in a reply: the first fenced block in this language (or with
    no language), else None. A reply with no code block counts as no answer."""
    names = {"python": {"python", "py", ""}, "javascript": {"javascript", "js", "node", ""}}[language]
    for tag, body in FENCE.findall(reply):
        if tag.lower() in names:
            return textwrap.dedent(body).rstrip().splitlines()  # some models indent the block inside a list
    return None


if __name__ == "__main__":
    load_env()
    for name, cls in PROVIDERS.items():
        try:
            print(f"{name}:", ", ".join(cls().models()))
        except (RuntimeError, OSError) as e:  # no key, or Ollama isn't running
            print(f"{name}: {e}")
