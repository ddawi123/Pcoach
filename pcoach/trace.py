"""The trace: one JSON record per review, listing every step the system took.

This is the observability layer. Each event has a type and a time, so a run can
be reconstructed afterwards: what was parsed, which tools were called with which
arguments, what the checks said, what was rewritten, what memory read and wrote.
"""
import json
import time
import uuid

from . import config


class Trace:
    def __init__(self):
        self.run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self.started = time.time()
        self.events = []
        self.meta = {"run_id": self.run_id, "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                     "math_mode": config.math_mode(), "memory_mode": config.memory_mode()}

    def add(self, kind: str, **data):
        self.events.append({"n": len(self.events) + 1, "t": round(time.time() - self.started, 2),
                            "type": kind, **data})

    def llm(self, purpose: str, reply: dict):
        self.add("model_call", purpose=purpose, seconds=reply.get("seconds"), usage=reply.get("usage"),
                 tool_calls=[c["name"] for c in reply.get("calls", [])], text=reply.get("text", "")[:4000])

    def totals(self) -> dict:
        calls = [e for e in self.events if e["type"] == "model_call"]
        return {"model_calls": len(calls),
                "tool_calls": len([e for e in self.events if e["type"] == "tool_call"]),
                "total_tokens": sum((e.get("usage") or {}).get("total_tokens", 0) for e in calls),
                "model_seconds": round(sum(e.get("seconds") or 0 for e in calls), 2),
                "failed_checks": len([e for e in self.events if e["type"] == "check" and not e.get("passed")]),
                "rewrites": len([e for e in self.events if e["type"] == "rewrite"])}

    def as_dict(self) -> dict:
        return {**self.meta, "totals": self.totals(), "events": self.events}

    def save(self) -> str:
        path = config.trace_dir() / f"{self.run_id}.json"
        path.write_text(json.dumps(self.as_dict(), indent=2, default=str))
        return str(path)
