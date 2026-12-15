"""Build app/pricing/prices.json from the public Azure Retail Prices API.

The API is unauthenticated. It returns one meter per (model, context tier, token category,
processing tier, deployment type). This script keeps only Global + Standard meters for the
models in MODELS, maps each meter to a token category and fails loudly if a category is missing.

Usage:
    python scripts/refresh_prices.py [--region northcentralus]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://prices.azure.com/api/retail/prices"
PRICING_PAGE = "https://azure.microsoft.com/pricing/details/azure-openai/"
OUT = Path(__file__).resolve().parents[1] / "app" / "pricing" / "prices.json"

# Model -> regex that matches its meter names (meter names are not consistent:
# "6.1-sol ShortCo Inp Std Gl", "61 terra ShortCo Inp Std Gl", "61terra ShCo Cd Wr 12hr Gl").
MODELS = {
    "gpt-6.1-sol": re.compile(r"\b6\.?1[\s-]*sol\b"),
    "gpt-6.1-terra": re.compile(r"\b6\.?1[\s-]*terra\b"),
}
CATEGORIES = ["input", "cached_input", "cache_write_30m", "cache_write_12h", "output"]
LONG_CONTEXT_THRESHOLD = 272_000  # verify per model; the pricing page lists both tiers but not the cutoff


def fetch_all(filter_expr: str) -> list[dict]:
    url = f"{API}?{urllib.parse.urlencode({'$filter': filter_expr})}"
    items: list[dict] = []
    while url:
        for attempt in range(6):
            try:
                with urllib.request.urlopen(url, timeout=60) as resp:
                    page = json.load(resp)
                break
            except urllib.error.HTTPError as err:
                if err.code == 429 and attempt < 5:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise
        items.extend(page.get("Items", []))
        url = page.get("NextPageLink")
    return items


def classify(meter: str) -> tuple[str, str, str, str] | None:
    """Return (context, category, tier, deployment) for a meter name, or None if not recognized."""
    m = meter.lower().replace("1m tokens", "").strip()
    words = set(m.split())
    context = "short" if words & {"shortco", "shco"} else "long" if words & {"longco", "loco"} else None
    deployment = "global" if "gl" in words else "datazone" if "dz" in words else None
    if words & {"flex", "fl"}:
        tier = "flex"
    elif words & {"pp", "prio", "priority"}:
        tier = "priority"
    elif words & {"batch", "btch", "bt"}:
        tier = "batch"
    else:
        tier = "standard"
    if "cd" in words and "wr" in words:
        category = "cache_write_12h" if "12hr" in words else "cache_write_30m"
    elif "cd" in words and "inp" in words:
        category = "cached_input"
    elif "inp" in words:
        category = "input"
    elif "opt" in words:
        category = "output"
    else:
        category = None
    if not (context and deployment and category):
        return None
    return context, category, tier, deployment


def build(region: str) -> dict:
    items = fetch_all(
        f"serviceName eq 'Foundry Models' and armRegionName eq '{region}' and productName eq 'Azure OpenAI GPT6'"
    )
    models: dict[str, dict] = {}
    for model, pattern in MODELS.items():
        table = {"short": {}, "long": {}, "meters": {"short": {}, "long": {}}}
        for it in items:
            meter = it["meterName"]
            if not pattern.search(meter.lower()) or it.get("type") not in (None, "Consumption"):
                continue
            parsed = classify(meter)
            if not parsed:
                continue
            context, category, tier, deployment = parsed
            if tier != "standard" or deployment != "global":
                continue
            previous = table[context].get(category)
            if previous is not None and previous != it["retailPrice"]:
                raise SystemExit(
                    f"Ambiguous {model} {context}.{category}: '{table['meters'][context][category]}' "
                    f"({previous}) vs '{meter}' ({it['retailPrice']})"
                )
            table[context][category] = it["retailPrice"]
            table["meters"][context][category] = meter
        missing = [f"{ctx}.{c}" for ctx in ("short", "long") for c in CATEGORIES if c not in table[ctx]]
        if missing:
            raise SystemExit(f"Missing Global Standard prices for {model}: {', '.join(missing)}")
        models[model] = table
    now = datetime.now(timezone.utc)
    return {
        "source": f"Azure Retail Prices API ({API})",
        "pricing_page": PRICING_PAGE,
        "region": region,
        "deployment_type": "Global",
        "processing_tier": "Standard",
        "currency": "USD",
        "unit": "per 1M tokens",
        "retrieved_at": now.isoformat(timespec="seconds"),
        "version": now.strftime("%Y-%m-%d"),
        "long_context_threshold_tokens": LONG_CONTEXT_THRESHOLD,
        "models": models,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", default="northcentralus")
    args = parser.parse_args()
    data = build(args.region)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    for model, t in data["models"].items():
        print(model, "short:", t["short"], "long:", t["long"])
    print(f"Wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
