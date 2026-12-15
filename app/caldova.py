"""Caldova (fictional) supply-chain data and the shared instructions sent with every request.

The instructions and data are identical on every call and come first in the prompt, so they form a
stable prefix of more than 1,024 tokens. That lets Foundry cache it: the first call writes the cache,
later calls read it, and the demo shows every category of the cost formula.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data" / "caldova"
PROMPTS_PATH = Path(__file__).parent / "prompts.json"

SECTIONS = [
    ("Company context", "context.md"),
    ("Suppliers", "suppliers.csv"),
    ("SKUs and inventory by DC", "skus.csv"),
    ("Open purchase orders", "purchase_orders.csv"),
    ("Inbound shipments", "shipments.csv"),
    ("Weekly demand forecast by product family (units, network-wide)", "demand_forecast.csv"),
]

PREAMBLE = """You are Caldova's supply chain copilot. Caldova is a fictional company and all data below is made up for a demo.
Rules:
- Answer only from the data below. If something is not in the data, say so.
- Today is 2026-12-14.
- Be concise. Use markdown tables when comparing items. Cite IDs (SUP, SKU, PO, SHP).
- Show the key numbers behind each conclusion."""


@lru_cache(maxsize=1)
def instructions() -> str:
    parts = [PREAMBLE, "", "# Caldova data"]
    for title, filename in SECTIONS:
        parts += ["", f"## {title}", (DATA_DIR / filename).read_text(encoding="utf-8").strip()]
    return "\n".join(parts)


@lru_cache(maxsize=1)
def prompts() -> list[dict]:
    return json.loads(PROMPTS_PATH.read_text(encoding="utf-8"))


def prompt_by_id(prompt_id: str) -> dict | None:
    return next((p for p in prompts() if p["id"] == prompt_id), None)
