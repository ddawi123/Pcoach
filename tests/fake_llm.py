"""A scripted stand-in for the Gemini model, so the whole pipeline can be tested with no API key.

The script is a list of steps. Each step is either a reply, or a function that receives the
conversation so far and returns a reply (used when the reply must quote a tool result).
"""
import json


def calls(*pairs):
    """A model turn that asks for tools: calls(("pot_odds", {"pot": 29, "bet": 22}), ...)"""
    parts = [{"functionCall": {"name": name, "args": args}} for name, args in pairs]
    return {"content": {"role": "model", "parts": parts}, "text": "",
            "calls": [{"name": name, "args": args} for name, args in pairs],
            "usage": {"total_tokens": 10}, "seconds": 0.0}


def says(payload):
    """A model turn that answers in text. A dict is sent as JSON."""
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return {"content": {"role": "model", "parts": [{"text": text}]}, "text": text, "calls": [],
            "usage": {"total_tokens": 10}, "seconds": 0.0}


def tool_results(contents) -> dict:
    """Every tool result in the conversation so far: {tool name: latest result}."""
    found = {}
    for message in contents:
        for part in message.get("parts", []):
            if "functionResponse" in part:
                found[part["functionResponse"]["name"]] = part["functionResponse"]["response"]["result"]
    return found


class ScriptedLLM:
    def __init__(self, steps):
        self.steps = list(steps)
        self.seen = []  # (system, contents) of every call, for assertions

    def generate(self, system, contents, tools=None, json_mode=False, temperature=0.2):
        self.seen.append({"system": system, "contents": [dict(c) for c in contents], "tools": tools})
        if not self.steps:
            raise AssertionError("The scripted model ran out of replies.")
        step = self.steps.pop(0)
        return step(contents) if callable(step) else step
