"""A thin wrapper around the Gemini API (free tier, key from Google AI Studio).

Only this file talks to the model. Everything else works with the small
`generate()` interface, which is what makes the rest of the system testable
with a scripted fake model.
"""
import json
import time

import requests

from . import config

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class LLMError(RuntimeError):
    pass


def user_text(text: str) -> dict:
    return {"role": "user", "parts": [{"text": text}]}


def tool_results(results: list) -> dict:
    """results: [(name, result_dict), ...] -> one message carrying every tool result."""
    return {"role": "user",
            "parts": [{"functionResponse": {"name": name, "response": {"result": result}}}
                      for name, result in results]}


class GeminiLLM:
    def __init__(self, api_key: str | None = None, model: str | None = None, timeout: int = 90):
        self.api_key = api_key or config.gemini_api_key()
        self.model = model or config.gemini_model()
        self.timeout = timeout
        self.on_wait = None  # optional function(seconds, status) called before waiting on a rate limit
        if not self.api_key or self.api_key.startswith("paste-"):
            raise LLMError("No Gemini API key found. Copy .env.example to .env and paste your key "
                           "from https://aistudio.google.com/apikey")

    def generate(self, system: str, contents: list, tools: list | None = None,
                 json_mode: bool = False, temperature: float = 0.2) -> dict:
        """One model call.

        Returns {'content': the raw model message (append it to contents unchanged),
                 'text': str, 'calls': [{'name', 'args'}], 'usage': {...}, 'seconds': float}
        """
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": {"temperature": temperature},
        }
        if tools:
            body["tools"] = [{"functionDeclarations": tools}]
        elif json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"

        url = API_URL.format(model=self.model)
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        started = time.time()
        last_error = ""
        for attempt in range(6):
            try:
                response = requests.post(url, headers=headers, data=json.dumps(body), timeout=self.timeout)
            except requests.RequestException as exc:
                last_error = f"network error: {type(exc).__name__}"
                time.sleep(2 * (attempt + 1))
                continue
            if response.status_code == 200:
                return self._read(response.json(), time.time() - started)
            message = self._error_message(response)
            last_error = f"HTTP {response.status_code}: {message}"
            quota = self._quota(response) if response.status_code == 429 else None
            if quota and quota["daily"]:
                raise LLMError(f"The free daily limit for {self.model} is used up ({quota['text']}). Try again "
                               "tomorrow, or set GEMINI_MODEL in .env to another model that "
                               "'python -m pcoach.cli --check-key' shows as working.")
            if response.status_code == 404:
                raise LLMError(f"Gemini does not know the model '{self.model}'. Run "
                               "'python -m pcoach.cli --check-key' to list the models your key can use, "
                               "then set GEMINI_MODEL in .env.")
            if response.status_code in (429, 500, 503):
                # Free tier per-minute limit or a busy server: wait and try again.
                wait = min(60, 15 * (attempt + 1))
                if quota and quota["retry_seconds"]:
                    wait = min(90, quota["retry_seconds"] + 2)
                if self.on_wait:
                    self.on_wait(wait, response.status_code)
                time.sleep(wait)
                continue
            break
        raise LLMError(f"Gemini call failed ({last_error})")

    def try_model(self, name: str) -> str:
        """One tiny call to a model, with no retries. Returns a short status line."""
        body = {"contents": [user_text("Reply with the single word OK.")]}
        try:
            response = requests.post(API_URL.format(model=name), data=json.dumps(body), timeout=30,
                                     headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"})
        except requests.RequestException as exc:
            return f"network error ({type(exc).__name__})"
        if response.status_code == 200:
            return "works"
        if response.status_code == 429:
            return f"exists, but over its limit now ({self._quota(response)['text'][:110]})"
        return f"not usable (HTTP {response.status_code}: {self._error_message(response)[:80]})"

    def list_models(self) -> list:
        """Names of the models this key can call with generateContent."""
        response = requests.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
                                headers={"x-goog-api-key": self.api_key}, timeout=self.timeout)
        if response.status_code != 200:
            raise LLMError(f"Could not list models (HTTP {response.status_code}: {self._error_message(response)})")
        return sorted(m["name"].replace("models/", "") for m in response.json().get("models", [])
                      if "generateContent" in m.get("supportedGenerationMethods", []))

    @staticmethod
    def _quota(response) -> dict:
        """Read a 429 reply: which limit was hit (per minute or per day) and how long Gemini says to wait."""
        info = {"daily": False, "retry_seconds": 0, "text": ""}
        try:
            details = response.json().get("error", {}).get("details", [])
        except ValueError:
            return info
        limits = []
        for d in details:
            for v in d.get("violations", []):
                quota_id = str(v.get("quotaId", ""))
                limits.append(f"{quota_id} limit {v.get('quotaValue', '?')}")
                if "PerDay" in quota_id:
                    info["daily"] = True
            if "retryDelay" in d:
                try:
                    info["retry_seconds"] = int(float(str(d["retryDelay"]).rstrip("s")))
                except ValueError:
                    pass
        info["text"] = "; ".join(limits) or "no details given"
        return info

    @staticmethod
    def _error_message(response) -> str:
        try:
            return str(response.json().get("error", {}).get("message", ""))[:300]
        except ValueError:
            return response.text[:300]

    @staticmethod
    def _read(data: dict, seconds: float) -> dict:
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMError(f"Gemini returned no answer (prompt feedback: {data.get('promptFeedback')})")
        content = candidates[0].get("content") or {"role": "model", "parts": []}
        content.setdefault("role", "model")
        parts = content.get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        calls = [{"name": p["functionCall"]["name"], "args": p["functionCall"].get("args") or {}}
                 for p in parts if "functionCall" in p]
        usage = data.get("usageMetadata") or {}
        return {"content": content, "text": text, "calls": calls,
                "finish_reason": candidates[0].get("finishReason"),
                "usage": {"prompt_tokens": usage.get("promptTokenCount", 0),
                          "output_tokens": usage.get("candidatesTokenCount", 0),
                          "total_tokens": usage.get("totalTokenCount", 0)},
                "seconds": round(seconds, 2)}


def extract_json(text: str) -> dict:
    """Pull the first JSON object out of a model reply (it may be wrapped in ``` fences or prose)."""
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object in the reply")
    depth, in_string, escape = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("the JSON object in the reply is not closed")
