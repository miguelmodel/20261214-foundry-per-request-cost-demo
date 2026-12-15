"""Smoke test: one request per model through the same code path as the web app.

Every request is logged to runs/ledger.jsonl, so it is included in the Foundry comparison.

Usage:  python -m scripts.smoke_test [--prompt quick-lookup] [--effort low]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import caldova  # noqa: E402
from app.config import settings  # noqa: E402
from app.runner import run_request  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", default="quick-lookup")
    parser.add_argument("--effort", default="low")
    parser.add_argument("--cache-ttl", default="30m", choices=["30m", "12h"])
    parser.add_argument("--deployment", action="append")
    args = parser.parse_args()
    prompt = caldova.prompt_by_id(args.prompt)
    ok = True
    for dep in args.deployment or list(settings.deployments):
        text = []
        for event in run_request(dep, prompt["prompt"], prompt["id"], prompt["title"], args.effort, args.cache_ttl):
            if event["type"] == "delta":
                text.append(event["text"])
            elif event["type"] == "error":
                print(f"[{dep}] ERROR: {event['message']}")
                ok = False
            elif event["type"] == "final":
                rec = event["record"]
                print(f"[{dep}] {''.join(text)[:300]}")
                print(f"[{dep}] usage_raw = {json.dumps(rec['usage_raw'])}")
                for line in rec["cost"]["lines"]:
                    print(f"    {line['label']:<30} {line['tokens']:>7} tok x ${line['price_per_million']:<6}/1M = ${line['usd']:.8f}")
                print(f"    reasoning tokens (inside output): {rec['cost']['reasoning_tokens']}")
                print(f"    TOTAL = ${rec['total_usd']:.8f}   latency {rec['latency_ms']} ms")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
