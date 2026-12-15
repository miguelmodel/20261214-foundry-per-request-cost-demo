"""Caldova per-request cost demo: FastAPI backend.

Run:  uvicorn app.main:app --port 8000   (from the repository root)
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import caldova
from .config import ROOT, settings
from .foundry_check import foundry_check
from .ledger import ledger, summarize
from .runner import CACHE_TTLS, REASONING_EFFORTS, price_table, run_request

STATIC = Path(__file__).parent / "static"
DOCS = ROOT / "docs"

app = FastAPI(title="Caldova per-request cost demo (Microsoft Foundry, no APIM)")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/docs-assets", StaticFiles(directory=DOCS), name="docs-assets")


class RunRequest(BaseModel):
    deployment: str
    prompt_id: str | None = None
    custom_prompt: str | None = None
    reasoning_effort: str = "medium"
    cache_ttl: str = "30m"


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/how-it-works")
def how_it_works() -> FileResponse:
    return FileResponse(DOCS / "diagram.html")


@app.get("/api/config")
def config() -> dict:
    prices = price_table()
    return {
        "deployments": [
            {"deployment": dep, **info, "prices": prices.models[info["model"]]}
            for dep, info in settings.deployments.items()
        ],
        "prompts": caldova.prompts(),
        "reasoning_efforts": REASONING_EFFORTS,
        "cache_ttls": CACHE_TTLS,
        "price_table": {k: v for k, v in prices.data.items() if k != "models"},
        "foundry": {
            "account": settings.account_name,
            "project": settings.project_name,
            "region": "northcentralus",
            "cost_control": settings.cost_control_name,
        },
        "max_output_tokens": settings.max_output_tokens,
        "shared_context_preview": caldova.instructions()[:1200],
    }


@app.post("/api/run")
def run(req: RunRequest) -> StreamingResponse:
    if req.custom_prompt and req.custom_prompt.strip():
        prompt_text, prompt_id, title = req.custom_prompt.strip()[:4000], "custom", "Custom prompt"
    else:
        p = caldova.prompt_by_id(req.prompt_id or "")
        if not p:
            raise HTTPException(status_code=400, detail="Unknown prompt")
        prompt_text, prompt_id, title = p["prompt"], p["id"], p["title"]

    def events():
        for event in run_request(req.deployment, prompt_text, prompt_id, title, req.reasoning_effort, req.cache_ttl):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.get("/api/session")
def session(scope: str = "session") -> dict:
    records = ledger.all_records() if scope == "all" else ledger.session()
    return {"started_at": ledger.session_started.isoformat(), "scope": scope, "records": records, "summary": summarize(records)}


@app.post("/api/session/reset")
def reset_session() -> dict:
    ledger.clear_session()
    return {"ok": True}


@app.get("/api/foundry-check")
def api_foundry_check(since: str | None = None) -> dict:
    start = datetime.fromisoformat(since.replace("Z", "+00:00")) if since else None
    return foundry_check(start)
