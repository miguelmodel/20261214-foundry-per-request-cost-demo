"""Request ledger: every model call with its token usage and calculated cost.

Kept in memory for the current session and appended to runs/ledger.jsonl (git-ignored), so the
Foundry check can compare all requests in a period against Azure Monitor, cost controls and billing.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from .config import settings


class Ledger:
    def __init__(self, path: Path):
        self.path = path
        self.session_started = datetime.now(timezone.utc)
        self._lock = threading.Lock()
        self._session: list[dict] = []

    def append(self, record: dict) -> None:
        with self._lock:
            self._session.append(record)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")

    def session(self) -> list[dict]:
        with self._lock:
            return list(self._session)

    def clear_session(self) -> None:
        with self._lock:
            self._session.clear()
            self.session_started = datetime.now(timezone.utc)

    def all_records(self) -> list[dict]:
        if not self.path.exists():
            return []
        with self._lock:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def records_between(self, start: datetime, end: datetime) -> list[dict]:
        out = []
        for r in self.all_records():
            ts = datetime.fromisoformat(r["completed_at"])
            if start <= ts < end:
                out.append(r)
        return out


def summarize(records: list[dict]) -> dict:
    """Totals per model and per token category for a list of ledger records."""
    categories = ["input", "cached_input", "cache_write_30m", "cache_write_12h", "output"]
    total = {
        "requests": 0,
        "billed_requests": 0,
        "usd": 0.0,
        "units": 0,
        "tokens": {c: 0 for c in categories},
        "reasoning_tokens": 0,
        "by_model": {},
    }
    for r in records:
        total["requests"] += 1
        cost = r.get("cost")
        if not cost:
            continue
        total["billed_requests"] += 1
        total["units"] += cost["total_units"]
        model = total["by_model"].setdefault(
            r["deployment"],
            {"requests": 0, "units": 0, "usd": 0.0, "tokens": {c: 0 for c in categories}, "reasoning_tokens": 0},
        )
        model["requests"] += 1
        model["units"] += cost["total_units"]
        for line in cost["lines"]:
            total["tokens"][line["category"]] += line["tokens"]
            model["tokens"][line["category"]] += line["tokens"]
        total["reasoning_tokens"] += cost.get("reasoning_tokens", 0)
        model["reasoning_tokens"] += cost.get("reasoning_tokens", 0)
    total["usd"] = total["units"] / 10**10
    for m in total["by_model"].values():
        m["usd"] = m["units"] / 10**10
        m["avg_usd"] = m["usd"] / m["requests"] if m["requests"] else 0.0
    total["avg_usd"] = total["usd"] / total["billed_requests"] if total["billed_requests"] else 0.0
    return total


ledger = Ledger(settings.ledger_path)
