"""Compare the app's own per-request costs with what Microsoft Foundry and Azure report.

Four independent sources, from fastest to slowest:
  1. Token usage per category   - Azure Monitor metrics on the Foundry project (minutes)
  2. Foundry estimated cost      - Azure Monitor metric AgentModelEstimatedCost (minutes)
  3. Cost control running total  - Foundry cost control (preview), recorded in Application Insights (real time)
  4. Billed cost                 - Azure Cost Management (8 to 24 hours after usage)
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone

import httpx

from .config import settings
from .foundry_client import ARM_SCOPE, LOGS_SCOPE, get_token
from .ledger import ledger, summarize

ARM = "https://management.azure.com"
TOKEN_METRICS = {
    "AgentModelUncachedInputTokens": "input",
    "AgentModelCacheReadTokens": "cached_input",
    "AgentModelCacheWriteTokens": "cache_write",
    "AgentModelOutputTokens": "output",
}
COST_METRIC = "AgentModelEstimatedCost"
ACCOUNT_METRICS = ["ModelRequests", "InputTokens", "OutputTokens", "cacheReadInputTokens"]


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_ts(value: str) -> datetime:
    """Parse ISO timestamps such as 2026-12-15T03:13:29.1234567Z (Log Analytics uses 7 fractional digits)."""
    value = value.replace("Z", "+00:00")
    m = re.match(r"^(.*T\d{2}:\d{2}:\d{2})(\.\d+)?(.*)$", value)
    if m and m.group(2):
        value = m.group(1) + m.group(2)[:7] + m.group(3)
    return datetime.fromisoformat(value)


def _arm(method: str, url: str, **kwargs) -> dict:
    headers = {"Authorization": f"Bearer {get_token(ARM_SCOPE)}"}
    for attempt in range(4):
        resp = httpx.request(method, url, headers=headers, timeout=180, **kwargs)
        if resp.status_code == 429 and attempt < 3:
            # Cost Management throttles aggressively; honor its retry-after hints.
            retry = next(
                (resp.headers[h] for h in resp.headers if h.lower().endswith("retry-after")),
                "10",
            )
            time.sleep(min(float(retry or 10), 30))
            continue
        resp.raise_for_status()
        return resp.json()
    resp.raise_for_status()
    return resp.json()


def query_metrics(resource_id: str, names: list[str], start: datetime, end: datetime) -> dict[str, dict[str, float]]:
    """Return {metric: {deployment: total}} for the window, split by ModelDeploymentName."""
    hours = (end - start).total_seconds() / 3600
    interval = "PT1M" if hours <= 6 else "PT1H"
    data = _arm(
        "GET",
        f"{ARM}{resource_id}/providers/microsoft.insights/metrics",
        params={
            "api-version": "2023-10-01",
            "metricnames": ",".join(names),
            "timespan": f"{_iso(start)}/{_iso(end)}",
            "interval": interval,
            "aggregation": "Total",
            "$filter": "ModelDeploymentName eq '*'",
        },
    )
    out: dict[str, dict[str, float]] = {}
    for metric in data.get("value", []):
        name = metric["name"]["value"]
        per_dep = out.setdefault(name, {})
        for series in metric.get("timeseries", []):
            dep = next(
                (m["value"] for m in series.get("metadatavalues", []) if m["name"]["value"].lower() == "modeldeploymentname"),
                "",
            )
            per_dep[dep] = per_dep.get(dep, 0.0) + sum(p.get("total") or 0 for p in series.get("data", []))
    return out


def _status(app_value: float, foundry_value: float, tolerance: float, lagging_source: bool = False) -> str:
    if foundry_value == 0 and app_value == 0:
        return "no-data"
    if foundry_value == 0:
        return "pending"
    diff = abs(app_value - foundry_value) / max(foundry_value, 1e-12)
    if diff <= tolerance:
        return "match"
    # Metrics arrive a few minutes after the request; a lower Foundry number usually means "not landed yet".
    if lagging_source and foundry_value < app_value:
        return "pending"
    return "differs"


def token_check(start: datetime, end: datetime, app: dict) -> dict:
    try:
        metrics = query_metrics(settings.project_id, list(TOKEN_METRICS) + [COST_METRIC], start, end)
        account = query_metrics(settings.account_id, ACCOUNT_METRICS, start, end)
    except Exception as err:
        return {"status": "error", "message": str(err)[:400]}
    deployments = {}
    for dep, dep_app in app["by_model"].items():
        tokens_app = {
            "input": dep_app["tokens"]["input"],
            "cached_input": dep_app["tokens"]["cached_input"],
            "cache_write": dep_app["tokens"]["cache_write_30m"] + dep_app["tokens"]["cache_write_12h"],
            "output": dep_app["tokens"]["output"],
        }
        tokens_monitor = {cat: int(metrics.get(m, {}).get(dep, 0)) for m, cat in TOKEN_METRICS.items()}
        deployments[dep] = {
            "app_tokens": tokens_app,
            "monitor_tokens": tokens_monitor,
            "app_requests": dep_app["requests"],
            "monitor_requests": int(account.get("ModelRequests", {}).get(dep, 0)),
            "account_input_tokens": int(account.get("InputTokens", {}).get(dep, 0)),
            "account_output_tokens": int(account.get("OutputTokens", {}).get(dep, 0)),
            "account_cache_read_tokens": int(account.get("cacheReadInputTokens", {}).get(dep, 0)),
            "app_usd": dep_app["usd"],
            "foundry_estimated_usd": float(metrics.get(COST_METRIC, {}).get(dep, 0.0)),
        }
        app_total_tokens = sum(tokens_app.values())
        mon_total_tokens = sum(tokens_monitor.values())
        deployments[dep]["token_status"] = _status(app_total_tokens, mon_total_tokens, 0.001, lagging_source=True)
        deployments[dep]["cost_status"] = _status(dep_app["usd"], deployments[dep]["foundry_estimated_usd"], 0.02, lagging_source=True)
    return {
        "status": "ok",
        "deployments": deployments,
        "app_usd": app["usd"],
        "foundry_estimated_usd": sum(d["foundry_estimated_usd"] for d in deployments.values()),
    }


def cost_control_check(start: datetime, end: datetime, app_records: list[dict]) -> dict:
    """Read the cost control definition and its per-request audit events (Application Insights)."""
    if not settings.cost_control_name:
        return {"status": "disabled"}
    try:
        cc = _arm(
            "GET",
            f"{ARM}{settings.account_id}/costControls/{settings.cost_control_name}",
            params={"api-version": "2026-11-15-preview"},
        )
    except Exception as err:
        return {"status": "error", "message": str(err)[:400]}
    props = cc.get("properties", {})
    result = {
        "status": "ok",
        "name": cc.get("name"),
        "budget_usd": props.get("amount"),
        "time_grain": props.get("timeGrain"),
        "period": props.get("timePeriod"),
        "applies_to": props.get("filter"),
        "events": [],
        "matches": [],
    }
    try:
        events = cost_control_events(start - timedelta(minutes=5), end + timedelta(minutes=5))
    except Exception as err:
        result["events_error"] = str(err)[:400]
        return result
    result["events"] = events
    result["foundry_total_usd"] = sum(e["callCost"] for e in events)
    result["running_total_usd"] = events[-1]["totalConsumed"] if events else None
    result["matches"] = match_requests(app_records, events)
    matched_ids = {id(m["event"]) for m in result["matches"] if m["event"]}
    result["unmatched_events"] = [e for e in events if id(e) not in matched_ids]
    matched = [m for m in result["matches"] if m["event"]]
    result["matched_app_usd"] = sum(m["app_usd"] for m in matched)
    result["matched_foundry_usd"] = sum(m["event"]["callCost"] for m in matched)
    return result


def cost_control_events(start: datetime, end: datetime) -> list[dict]:
    """Per-request audit events that the cost control writes to Application Insights (callCost, tokens, running total)."""
    if not settings.log_analytics_workspace_id:
        return []
    query = f"""
AppEvents
| where TimeGenerated between (datetime({_iso(start)}) .. datetime({_iso(end)}))
| where Name == "costControl.audit"
| where tostring(Properties.costControlId) endswith "/costControls/{settings.cost_control_name}"
| project TimeGenerated, deployment = tostring(Properties.deploymentName), costBasis = tostring(Properties.costBasis),
    callCost = todouble(Measurements.callCost), inputTokens = toint(Measurements.inputTokens),
    outputTokens = toint(Measurements.outputTokens), cachedTokens = toint(Measurements.cachedTokens),
    totalConsumed = todouble(Measurements.totalConsumed), limit = todouble(Measurements.limit)
| order by TimeGenerated asc"""
    resp = httpx.post(
        f"https://api.loganalytics.io/v1/workspaces/{settings.log_analytics_workspace_id}/query",
        headers={"Authorization": f"Bearer {get_token(LOGS_SCOPE)}"},
        json={"query": query},
        timeout=60,
    )
    resp.raise_for_status()
    table = resp.json()["tables"][0]
    cols = [c["name"] for c in table["columns"]]
    return [dict(zip(cols, row)) for row in table["rows"]]


def match_requests(app_records: list[dict], events: list[dict]) -> list[dict]:
    """Pair each app request with the cost-control event for the same deployment and token counts."""
    unused = list(events)
    out = []
    for r in app_records:
        if not r.get("cost"):
            continue
        u = r["cost"]["usage"]
        done = datetime.fromisoformat(r["completed_at"])
        best = None
        for e in unused:
            if e["deployment"] != r["deployment"]:
                continue
            if e["inputTokens"] != u["input_tokens"] or e["outputTokens"] != u["output_tokens"]:
                continue
            gap = abs((_parse_ts(e["TimeGenerated"]) - done).total_seconds())
            if gap <= 600 and (best is None or gap < best[0]):
                best = (gap, e)
        event = best[1] if best else None
        if event:
            unused.remove(event)
        app_usd = r["cost"]["total_units"] / 10**10
        status = _status(app_usd, event["callCost"], 0.0005) if event else "pending"
        note = ""
        if status == "differs" and u.get("cache_write_12h_tokens"):
            note = "12-hour cache write: the cost control (preview) priced it at the input rate, not the 12-hour cache-write list price"
        out.append(
            {
                "completed_at": r["completed_at"],
                "deployment": r["deployment"],
                "prompt_title": r.get("prompt_title"),
                "input_tokens": u["input_tokens"],
                "cached_tokens": u["cached_tokens"],
                "output_tokens": u["output_tokens"],
                "app_usd": app_usd,
                "event": event,
                "status": status,
                "note": note,
            }
        )
    return out


_billed_cache: dict = {"at": 0.0, "data": None}


def billed_rows(first_day, today) -> list[dict]:
    """Cost Management rows (cached for 5 minutes: the data changes a few times a day and the API is throttled)."""
    key = (str(first_day), str(today))
    if _billed_cache["data"] is not None and _billed_cache.get("key") == key and time.time() - _billed_cache["at"] < 300:
        return _billed_cache["data"]
    body = {
        "type": "ActualCost",
        "timeframe": "Custom",
        "timePeriod": {"from": f"{first_day}T00:00:00Z", "to": f"{today}T23:59:59Z"},
        "dataset": {
            "granularity": "Daily",
            "aggregation": {
                "totalCost": {"name": "Cost", "function": "Sum"},
                "quantity": {"name": "UsageQuantity", "function": "Sum"},
            },
            "grouping": [{"type": "Dimension", "name": "Meter"}],
            "filter": {"dimensions": {"name": "ResourceId", "operator": "In", "values": [settings.account_id.lower()]}},
        },
    }
    data = _arm(
        "POST",
        f"{ARM}/subscriptions/{settings.subscription_id}/resourceGroups/{settings.resource_group}/providers/Microsoft.CostManagement/query",
        params={"api-version": "2023-11-01"},
        json=body,
    )
    cols = [c["name"] for c in data.get("properties", {}).get("columns", [])]
    rows = [dict(zip(cols, row)) for row in data.get("properties", {}).get("rows", [])]
    _billed_cache.update(at=time.time(), data=rows, key=key)
    return rows


def billed_check(app_records: list[dict]) -> dict:
    """Billed cost from Azure Cost Management, grouped by day and meter, for the Foundry resource only."""
    if not app_records:
        return {"status": "no-data", "days": []}
    first = min(datetime.fromisoformat(r["completed_at"]) for r in app_records).date()
    today = datetime.now(timezone.utc).date()
    try:
        rows = billed_rows(first, today)
    except Exception as err:
        message = str(err)
        if "429" in message:
            message = "Azure Cost Management is throttling queries right now (HTTP 429). Try again in a few minutes."
        return {"status": "error", "message": message[:400], "days": []}
    by_day: dict[str, dict] = {}
    for r in rows:
        day = str(r.get("UsageDate"))
        day = f"{day[:4]}-{day[4:6]}-{day[6:8]}"
        d = by_day.setdefault(day, {"date": day, "billed": 0.0, "meters": [], "currency": r.get("Currency", "USD")})
        d["billed"] += float(r.get("Cost", 0) or 0)
        d["meters"].append({"meter": r.get("Meter") or r.get("MeterName"), "quantity": r.get("UsageQuantity"), "cost": r.get("Cost")})
    for rec in app_records:
        if not rec.get("cost"):
            continue
        day = rec["completed_at"][:10]
        d = by_day.setdefault(day, {"date": day, "billed": 0.0, "meters": [], "currency": "USD"})
        d["app"] = d.get("app", 0.0) + rec["cost"]["total_units"] / 10**10
    days = sorted(by_day.values(), key=lambda d: d["date"])
    for d in days:
        d.setdefault("app", 0.0)
        d["status"] = _status(d["app"], d["billed"], 0.05, lagging_source=True)
    return {"status": "ok", "days": days}


def foundry_check(since: datetime | None = None) -> dict:
    records = [r for r in ledger.all_records()]
    end = datetime.now(timezone.utc)
    if since is None:
        billed_records = [r for r in records if r.get("cost")]
        since = (
            min(datetime.fromisoformat(r["started_at"]) for r in billed_records) - timedelta(minutes=1)
            if billed_records
            else end - timedelta(hours=1)
        )
    window_records = [r for r in records if datetime.fromisoformat(r["completed_at"]) >= since]
    app = summarize(window_records)
    return {
        "window": {"start": _iso(since), "end": _iso(end)},
        "app": app,
        "monitor": token_check(since.replace(second=0, microsecond=0), end + timedelta(minutes=1), app),
        "cost_control": cost_control_check(since, end, window_records),
        "billed": billed_check(records),
        "links": settings.foundry_portal_links(),
    }
