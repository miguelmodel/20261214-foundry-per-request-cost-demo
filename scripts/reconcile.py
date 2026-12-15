"""Reconcile the app's request ledger with Foundry and Azure, from the command line.

Prints the same comparison as the app's "Foundry check" tab:
  - per request: app estimate vs. the Foundry cost control's callCost (Application Insights)
  - per deployment: tokens and Foundry's estimated cost (Azure Monitor metrics)
  - per day: billed cost (Azure Cost Management, 8 to 24 hours after usage)

Usage:  python -m scripts.reconcile [--since 2026-12-15T03:00:00Z] [--json runs/reconcile.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.foundry_check import foundry_check  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", help="UTC start of the window (default: first logged request)")
    parser.add_argument("--json", help="Also write the full result to this file")
    args = parser.parse_args()
    since = datetime.fromisoformat(args.since.replace("Z", "+00:00")) if args.since else None
    d = foundry_check(since)

    print(f"Window {d['window']['start']} -> {d['window']['end']}  ({d['app']['billed_requests']} billed requests in the app ledger)")
    print(f"App estimate (sum of requests): ${d['app']['usd']:.8f}\n")

    cc = d["cost_control"]
    if cc.get("status") == "ok":
        print(f"[1] Per request: app vs Foundry cost control '{cc['name']}' (callCost)")
        for m in cc["matches"]:
            e = m["event"]
            foundry = f"${e['callCost']:.8f}" if e else "pending"
            print(f"    {m['completed_at'][11:19]} {m['deployment']:<14} in {m['input_tokens']:>6} cached {m['cached_tokens']:>6} out {m['output_tokens']:>6}"
                  f"  app ${m['app_usd']:.8f}  foundry {foundry:<12} {m['status']}")
        print(f"    matched: app ${cc.get('matched_app_usd', 0):.8f} vs foundry ${cc.get('matched_foundry_usd', 0):.8f};"
              f" running total ${cc.get('running_total_usd') or 0:.8f}\n")

    mon = d["monitor"]
    if mon.get("status") == "ok":
        print("[2] Azure Monitor (tokens and Foundry estimated cost) per deployment")
        for dep, x in mon["deployments"].items():
            print(f"    {dep}: requests app {x['app_requests']} / monitor {x['monitor_requests']}; tokens app {x['app_tokens']} / monitor {x['monitor_tokens']} [{x['token_status']}]")
            print(f"    {dep}: cost app ${x['app_usd']:.8f} / foundry estimated ${x['foundry_estimated_usd']:.8f} [{x['cost_status']}]")
        print()
    else:
        print(f"[2] Azure Monitor: {mon.get('message', mon.get('status'))}\n")

    b = d["billed"]
    print("[3] Billed cost (Azure Cost Management) per day")
    if b.get("status") == "error":
        print(f"    error: {b['message']}")
    for day in b.get("days", []):
        print(f"    {day['date']}: app ${day['app']:.6f}  billed ${day['billed']:.6f} {day.get('currency', '')} [{day['status']}]")
        for m in day.get("meters", []):
            print(f"        {m['meter']}: qty {m['quantity']}  cost {m['cost']}")
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(d, indent=2, default=str), encoding="utf-8")
        print(f"\nWrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
