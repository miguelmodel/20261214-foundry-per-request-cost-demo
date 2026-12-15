"""Runs one request against a Foundry deployment and yields events for the UI.

Event sequence:
  start    -> request metadata and the estimated input tokens
  estimate -> running cost estimate while text streams (input treated as uncached; visible output only)
  delta    -> answer text
  final    -> exact cost from the response's `usage` object, with a line per token category
  error    -> the request failed (failed requests aren't billed)
"""

from __future__ import annotations

import queue
import threading
import time
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from typing import Iterator

from . import caldova
from .config import settings
from .cost import PriceTable, usage_from_response
from .foundry_client import openai_client
from .ledger import ledger

REASONING_EFFORTS = ["low", "medium", "high"]
CACHE_TTLS = ["30m", "12h"]


@lru_cache(maxsize=1)
def price_table() -> PriceTable:
    return PriceTable.load()


@lru_cache(maxsize=1)
def _encoder():
    try:
        import tiktoken

        return tiktoken.get_encoding("o200k_base")
    except Exception:  # offline or unavailable: fall back to ~4 characters per token
        return None


def estimate_tokens(text: str) -> int:
    enc = _encoder()
    return len(enc.encode(text)) if enc else max(1, len(text) // 4)


def run_request(
    deployment: str, prompt_text: str, prompt_id: str, prompt_title: str, effort: str, cache_ttl: str = "30m"
) -> Iterator[dict]:
    """Relay events from a worker thread.

    The worker always reads the Foundry stream to the end and logs the cost, even if the caller stops
    listening (for example, the browser tab closes mid-stream). Foundry still bills a request whose client
    went away, so the cost must be recorded on the server, not in the browser.
    """
    events: queue.Queue = queue.Queue()

    def worker() -> None:
        try:
            for event in _run(deployment, prompt_text, prompt_id, prompt_title, effort, cache_ttl):
                events.put(event)
        finally:
            events.put(None)

    threading.Thread(target=worker, daemon=True).start()
    while (event := events.get()) is not None:
        yield event


def _run(
    deployment: str, prompt_text: str, prompt_id: str, prompt_title: str, effort: str, cache_ttl: str
) -> Iterator[dict]:
    info = settings.deployments.get(deployment)
    if not info:
        yield {"type": "error", "message": f"Unknown deployment '{deployment}'"}
        return
    if effort not in REASONING_EFFORTS:
        effort = "medium"
    if cache_ttl not in CACHE_TTLS:
        cache_ttl = "30m"
    model = info["model"]
    prices = price_table()
    instructions = caldova.instructions()
    est_input = estimate_tokens(instructions) + estimate_tokens(prompt_text)
    request_id = str(uuid.uuid4())
    started = datetime.now(timezone.utc)
    t0 = time.perf_counter()

    yield {
        "type": "start",
        "request_id": request_id,
        "deployment": deployment,
        "model": model,
        "reasoning_effort": effort,
        "cache_ttl": cache_ttl,
        "prompt_id": prompt_id,
        "estimated_input_tokens": est_input,
        "estimated_usd": prices.estimate(model, est_input, 0),
        "prices": prices.models[model],
    }

    text_parts: list[str] = []
    est_output = 0
    final_response = None
    status = "completed"
    try:
        # The Caldova data is a stable prefix that ends with an explicit cache breakpoint. In explicit mode only
        # that prefix is cached: the first call writes it, later calls (any prompt) read it at the cached rate.
        stream = openai_client().responses.create(
            model=deployment,
            input=[
                {
                    "type": "message",
                    "role": "developer",
                    "content": [
                        {"type": "input_text", "text": instructions, "prompt_cache_breakpoint": {"mode": "explicit"}}
                    ],
                },
                {"type": "message", "role": "user", "content": [{"type": "input_text", "text": prompt_text}]},
            ],
            reasoning={"effort": effort},
            max_output_tokens=settings.max_output_tokens,
            stream=True,
            extra_body={"prompt_cache_options": {"mode": "explicit", "ttl": cache_ttl}},
        )
        first_token_ms = None
        for event in stream:
            etype = getattr(event, "type", "")
            if etype == "response.output_text.delta":
                if first_token_ms is None:
                    first_token_ms = int((time.perf_counter() - t0) * 1000)
                text_parts.append(event.delta)
                est_output += estimate_tokens(event.delta)
                yield {"type": "delta", "text": event.delta}
                yield {
                    "type": "estimate",
                    "estimated_input_tokens": est_input,
                    "estimated_output_tokens": est_output,
                    "estimated_usd": prices.estimate(model, est_input, est_output),
                }
            elif etype in ("response.completed", "response.incomplete"):
                final_response = event.response
                status = "completed" if etype == "response.completed" else "incomplete"
            elif etype in ("response.failed", "error"):
                message = getattr(getattr(event, "response", None), "error", None) or getattr(event, "message", "")
                raise RuntimeError(str(message) or etype)
    except Exception as err:  # failed requests aren't billed; record them with no cost
        record = {
            "id": request_id,
            "started_at": started.isoformat(),
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "deployment": deployment,
            "model": model,
            "prompt_id": prompt_id,
            "prompt_title": prompt_title,
            "reasoning_effort": effort,
            "cache_ttl": cache_ttl,
            "status": "failed",
            "error": str(err)[:500],
            "cost": None,
        }
        ledger.append(record)
        yield {"type": "error", "message": str(err), "record": record}
        return

    latency_ms = int((time.perf_counter() - t0) * 1000)
    raw_usage = final_response.usage.model_dump() if final_response and final_response.usage else {}
    usage = usage_from_response(raw_usage, requested_cache_ttl=cache_ttl)
    breakdown = prices.cost(model, usage)
    record = {
        "id": request_id,
        "started_at": started.isoformat(),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "deployment": deployment,
        "model": model,
        "prompt_id": prompt_id,
        "prompt_title": prompt_title,
        "reasoning_effort": effort,
        "cache_ttl": cache_ttl,
        "status": status,
        "response_id": getattr(final_response, "id", None),
        "latency_ms": latency_ms,
        "first_token_ms": first_token_ms,
        "estimated_input_tokens": est_input,
        "estimated_output_tokens": est_output,
        "usage_raw": raw_usage,
        "cost": breakdown.to_dict(),
        "total_usd": breakdown.total_usd,
        "price_version": prices.version,
    }
    ledger.append(record)
    yield {"type": "final", "record": record, "text_chars": sum(len(t) for t in text_parts)}
