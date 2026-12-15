# Per-request cost estimation with Microsoft Foundry only (no APIM)

**Caldova supply chain demo.** A small local web app calls GPT-6.1 Sol and GPT-6.1 Terra in a Microsoft Foundry resource and shows **what each request costs as it runs**, using the token counts Foundry returns in `usage` and public list prices. It then checks the numbers against Foundry's own records (a cost control, Azure Monitor metrics and Azure Cost Management) to show that they add up.

There's no API Management, no gateway and no extra Azure service in the request path: only the app, a price table and the Foundry resource.

![Live demo: the answer streams in the middle while the right panel shows the cost formula with real token counts and list prices](docs/images/app-live-demo.png)

> Caldova is a fictional company. All of its data is made up for this demo.

## Contents

- [What the demo shows](#what-the-demo-shows)
- [How it works](#how-it-works)
- [The cost formula](#the-cost-formula)
- [Implement it in your own app](#implement-it-in-your-own-app)
- [Deploy the demo](#deploy-the-demo)
- [Use the demo](#use-the-demo)
- [Check that it adds up](#check-that-it-adds-up)
- [Repository layout](#repository-layout)
- [Design notes and limitations](#design-notes-and-limitations)
- [Clean up](#clean-up)
- [References](#references)
- [License](#license)

## What the demo shows

| Tab | What you see |
|---|---|
| **Live demo** | Pick a model (Sol or Terra), a reasoning effort, a prompt-cache TTL and one of seven Caldova supply-chain prompts (or type your own). The answer streams in the middle. On the right, the **cost formula fills in live**: an estimate while text streams, then the **exact cost** from Foundry's `usage`, one line per token category (tokens × price per 1M = cost). |
| **Request ledger** | Every request (this session or all logged requests) with tokens per category, cost, cumulative cost, a chart of cost across requests and where the money went by token category. |
| **Foundry check** | The app's numbers next to Foundry's: **per-request cost from a Foundry cost control**, token counts and Foundry's estimated cost from **Azure Monitor**, and **billed cost** from Azure Cost Management. |
| **How it works** | The architecture and the formula, plus the public price table the app uses (with meter names). |

## How it works

![Architecture: the app calls the Foundry project endpoint, gets the answer and usage back, prices the usage with a public price table, and checks the result against Foundry and Azure](docs/images/architecture.png)

1. **Send.** The app calls a deployment through the Foundry **project endpoint** with the Responses API and an Entra ID token (no keys). The Caldova data (about 3.4K tokens) goes first as a fixed prefix that ends with a **prompt-cache breakpoint**.
2. **Stream.** While text streams, the app shows a live estimate. When the response completes, Foundry returns the exact `usage` object.
3. **Price.** The app multiplies the tokens in each category by the list price per 1M tokens for that model (Global Standard deployment, Standard processing). It uses integer math in units of 10⁻¹⁰ USD, so there are no rounding errors.
4. **Log.** Each request and its cost goes into a ledger (`runs/ledger.jsonl`), so totals over many requests add up line by line.
5. **Check.** The **Foundry check** tab compares the ledger with Foundry's cost control, Azure Monitor metrics and Azure Cost Management.

This is what Foundry returns in `usage` for a real request in this demo (Responses API):

```json
{
  "input_tokens": 3400,
  "input_tokens_details": {
    "cached_tokens": 3356,
    "cache_write_tokens": 0,
    "cache_write_tokens_details": { "ttl_30m_tokens": 0, "ttl_12h_tokens": 0 }
  },
  "output_tokens": 349,
  "output_tokens_details": { "reasoning_tokens": 0 },
  "total_tokens": 3749
}
```

There's **no dollar amount** in the response. The app calculates it.

The `usage` object comes back from the **same call that generates the answer**: one `POST` to the deployment through the Foundry project endpoint, `https://<resource>.services.ai.azure.com/api/projects/<project>/openai/v1/responses`. There's no separate usage or billing API. When the response is streamed, `usage` arrives in the last event, `response.completed`. See [Read `usage` from the response](#2-read-usage-from-the-response).

## The cost formula

![The per-request cost formula, its token categories and a worked example](docs/images/cost-formula.png)

```text
cost = ( uncached_input × input_price
       + cached_input   × cached_input_price
       + cache_write    × cache_write_price      (30-minute or 12-hour TTL rate)
       + output         × output_price ) ÷ 1,000,000
```

| Category | Where it comes from in `usage` | Notes |
|---|---|---|
| Uncached input | `input_tokens − cached_tokens − cache_write_tokens` | Billed at the full input rate. |
| Cached input | `input_tokens_details.cached_tokens` | Cache reads. About 95% cheaper than input. |
| Cache write | `input_tokens_details.cache_write_tokens` (split by `cache_write_tokens_details.ttl_30m_tokens` / `ttl_12h_tokens`) | GPT-5.6 and later charge for writing to the cache. |
| Output | `output_tokens` | **Already includes** `output_tokens_details.reasoning_tokens`. Never add reasoning tokens again. |

New to cached input, cache writes and cache TTL? See **[Prompt caching, explained simply](docs/prompt-caching-explained.md)**, with examples from this demo.

**List prices used** (Global Standard, Standard processing, short context, USD per 1M tokens, from the Azure Retail Prices API for North Central US, December 2026):

| Category | gpt-6.1-sol | gpt-6.1-terra |
|---|---:|---:|
| Input | $2.00 | $1.00 |
| Cached input | $0.10 | $0.05 |
| Cache write (30 min) | $2.50 | $1.25 |
| Cache write (12 h) | $5.00 | $2.50 |
| Output | $10.00 | $5.00 |

Long-context rates (above 272K input tokens) are higher and apply to the whole request. They're in `app/pricing/prices.json` too.

### Worked examples from this deployment

**1. First call: the Caldova prefix is written to the cache** (`gpt-6.1-sol`, low effort, "Quick stock lookup")

| Category | Tokens | Price / 1M | Cost |
|---|---:|---:|---:|
| Uncached input (3,396 − 0 − 3,393) | 3 | $2.00 | $0.0000060 |
| Cache write (30 min) | 3,393 | $2.50 | $0.0084825 |
| Output | 71 | $10.00 | $0.0007100 |
| **Total** | | | **$0.0091985** |

**2. The same question a few minutes later: the prefix is read from the cache** (`gpt-6.1-sol`, "Quick stock lookup" again)

| Category | Tokens | Price / 1M | Cost |
|---|---:|---:|---:|
| Uncached input (3,396 − 3,356) | 40 | $2.00 | $0.0000800 |
| Cached input | 3,356 | $0.10 | $0.0003356 |
| Output | 77 | $10.00 | $0.0007700 |
| **Total** | | | **$0.0011856** |

Same question, **87% cheaper**, because the 3,356 prefix tokens were read from the cache instead of written to it.

**3. A reasoning request** (`gpt-6.1-sol`, medium effort, "Late-shipment risk")

| Category | Tokens | Price / 1M | Cost |
|---|---:|---:|---:|
| Uncached input | 3 | $2.00 | $0.0000060 |
| Cache write (30 min) | 3,411 | $2.50 | $0.0085275 |
| Output (of which 2,070 reasoning) | 3,438 | $10.00 | $0.0343800 |
| **Total** | | | **$0.0429135** |

The 2,070 reasoning tokens are part of the 3,438 output tokens. They're billed once, as output.

## Implement it in your own app

You need four small pieces. The code below is simplified from this repo (`app/cost.py`, `app/runner.py`).

### 1. A price table from a public source

The [Azure Retail Prices API](https://learn.microsoft.com/rest/api/cost-management/retail-prices/azure-retail-prices) is public and needs no authentication:

```text
https://prices.azure.com/api/retail/prices?$filter=serviceName eq 'Foundry Models'
  and armRegionName eq 'northcentralus' and productName eq 'Azure OpenAI GPT6'
```

Each meter is one price, for example `6.1-sol ShortCo Inp Std Gl 1M Tokens` = $2.00 (short context, input, Standard, Global). Meter names aren't consistent (`6.1-sol …`, `61 terra …`, `61terra … 12hr …`, `Fl` for Flex), so `scripts/refresh_prices.py` normalizes them, keeps only Global Standard meters, and **fails if any category is missing**. It writes a versioned file:

```json
{
  "version": "2026-12-15",
  "deployment_type": "Global",
  "processing_tier": "Standard",
  "long_context_threshold_tokens": 272000,
  "models": {
    "gpt-6.1-sol": {
      "short": { "input": 2.0, "cached_input": 0.1, "cache_write_30m": 2.5, "cache_write_12h": 5.0, "output": 10.0 },
      "long":  { "input": 4.0, "cached_input": 0.2, "cache_write_30m": 5.0, "cache_write_12h": 10.0, "output": 15.0 }
    }
  }
}
```

Key the table by **model, deployment type, processing tier and context tier**: Global, Data Zone, Priority, Flex and Batch rates all differ.

### 2. Read `usage` from the response

`usage` is part of every response from the model. You get it from the call you already make to get the answer.

The raw REST call looks like this (Entra ID token; `model` is your **deployment name**):

```bash
TOKEN=$(az account get-access-token --resource https://ai.azure.com --query accessToken -o tsv)
curl -s https://<resource>.services.ai.azure.com/api/projects/<project>/openai/v1/responses \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"model": "gpt-6.1-terra", "input": "How many CAL-THX-200 units are on hand?"}'
```

The JSON that comes back contains the answer (`output`) and, next to it, the `usage` object shown in [How it works](#how-it-works).

Non-streaming:

```python
resp = client.responses.create(model="gpt-6.1-sol", input="...")
usage = resp.usage.model_dump()
```

Streaming (Responses API): `usage` arrives on the final `response.completed` event.

```python
for event in client.responses.create(model="gpt-6.1-sol", input="...", stream=True):
    if event.type == "response.output_text.delta":
        print(event.delta, end="")
    elif event.type == "response.completed":
        usage = event.response.usage.model_dump()
```

With Chat Completions streaming, ask for it with `stream_options={"include_usage": True}`; usage comes in the last chunk.

The client in this demo uses the **project endpoint** and Entra ID:

```python
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from openai import OpenAI

client = OpenAI(
    base_url="https://<resource>.services.ai.azure.com/api/projects/<project>/openai/v1",
    api_key=get_bearer_token_provider(DefaultAzureCredential(), "https://ai.azure.com/.default"),
)
```

### 3. Price the usage

```python
from decimal import Decimal

UNITS_PER_USD = 10**10                      # 1 unit = 1e-10 USD, exact for any price with up to 4 decimals

def units_per_token(price_per_million) -> int:
    return int(Decimal(str(price_per_million)) * UNITS_PER_USD / 1_000_000)

def request_cost_usd(prices: dict, usage: dict, requested_ttl: str = "30m") -> Decimal:
    inp = usage["input_tokens"]
    det = usage.get("input_tokens_details") or {}
    cached = det.get("cached_tokens") or 0
    write = det.get("cache_write_tokens") or 0
    ttl = det.get("cache_write_tokens_details") or {}
    write_30m = ttl.get("ttl_30m_tokens", write if requested_ttl == "30m" else 0) or 0
    write_12h = ttl.get("ttl_12h_tokens", write if requested_ttl == "12h" else 0) or 0
    p = prices["long" if inp > 272_000 else "short"]
    units = (max(inp - cached - write, 0) * units_per_token(p["input"])
             + cached * units_per_token(p["cached_input"])
             + write_30m * units_per_token(p["cache_write_30m"])
             + write_12h * units_per_token(p["cache_write_12h"])
             + usage["output_tokens"] * units_per_token(p["output"]))   # reasoning is inside output
    return Decimal(units) / UNITS_PER_USD
```

If a model isn't in the price table, **raise an error**; don't record a cost of zero.

### 4. Log it next to the request, on the server

Attach the cost to your own response, log or telemetry, with the price-table version so you can explain old numbers later:

```json
{ "response_id": "resp_…", "deployment": "gpt-6.1-sol", "usage": { "…": "…" },
  "cost_usd": 0.0091985, "price_version": "2026-12-15" }
```

Record it **on the server, after reading the stream to the end**, not in the browser. Foundry finishes and bills a request even if the user closes the tab mid-response. This demo reads every stream on a background thread, so the cost is logged even when the client disconnects (`app/runner.py`).

### Tip: make the cache work for you

On GPT-5.6 and later, the default (`implicit`) cache mode puts a breakpoint on the **latest message**, so every new question writes the cache again. Mark the end of your stable prefix with an **explicit breakpoint** and use `explicit` mode. The prefix is written once, and later requests read it at the cached rate:

```python
client.responses.create(
    model="gpt-6.1-sol",
    input=[
        {"type": "message", "role": "developer", "content": [
            {"type": "input_text", "text": STABLE_CONTEXT, "prompt_cache_breakpoint": {"mode": "explicit"}}]},
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": question}]},
    ],
    extra_body={"prompt_cache_options": {"mode": "explicit", "ttl": "30m"}},   # or "12h"
)
```

The prefix must be at least 1,024 tokens to be cached. For a step-by-step explanation with diagrams, see [Prompt caching, explained simply](docs/prompt-caching-explained.md).

## Deploy the demo

### Prerequisites

- An Azure subscription with **Global Standard quota** for `gpt-6.1-sol` and `gpt-6.1-terra` in your region (default `northcentralus`). Check with `az cognitiveservices usage list -l northcentralus`.
- Permission to create role assignments (Owner, or User Access Administrator plus Contributor).
- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) with Bicep (`az bicep install`).
- Python 3.11 or later.

### 1. Deploy the Azure resources

```powershell
az login
./scripts/deploy.ps1 -SubscriptionId <your-subscription-id>
# options: -ResourceGroupName rg-caldova-cost-demo-ncus -Location northcentralus
```

or, on macOS or Linux:

```bash
az login
./scripts/deploy.sh <your-subscription-id> [resource-group] [location]
```

The script deploys `infra/main.bicep` and writes the outputs to `.env` (git-ignored). The template creates:

| Resource | Purpose |
|---|---|
| Resource group | `rg-caldova-cost-demo-ncus` by default |
| Foundry resource (`Microsoft.CognitiveServices/accounts`, kind `AIServices`) | Public network access, **local (key) auth disabled** |
| Foundry project `caldova-supply-chain` | The app calls the project endpoint |
| Deployments `gpt-6.1-sol` (2026-09-29) and `gpt-6.1-terra` (2026-10-26) | Global Standard, 50K TPM each (parameters) |
| Log Analytics workspace + Application Insights | Usage data for cost controls |
| Application Insights connection + `costControlConnections` | Links Application Insights to the Foundry resource as cost-control "Usage data" |
| Cost control `caldova-demo-tracking` (preview) | Track-only: a $25 monthly spending budget on both deployments with **no alerts and no blocking** |
| Role assignments for you | Foundry User (call models), Monitoring Reader and Cost Management Reader (Foundry check tab) |

The cost control starts counting **up to 15 minutes after it's created**. Send requests after that if you want every request in its total.

### 2. Run the app

```powershell
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

Open <http://localhost:8000>. The app signs in with your Azure CLI login (`az login`). Requests go to the subscription in `.env`, even if your default az subscription is a different one.

Optional:

- `python -m scripts.smoke_test`: one request per model from the command line.
- `python scripts/refresh_prices.py`: refresh `app/pricing/prices.json` from the Retail Prices API.
- `python -m pytest tests`: unit tests for the cost engine.

## Use the demo

1. On **Live demo**, pick **GPT-6.1 Sol** or **GPT-6.1 Terra**. Each card shows its list prices.
2. Pick a **reasoning effort** (low, medium, high) and a **prompt cache TTL** (30 minutes or 12 hours).
3. Select a Caldova prompt, such as *Late-shipment risk*, or write your own, and select **Run request**.
4. Watch the right panel. While the model thinks and streams, the cost is an **estimate** (amber). Input tokens are counted from the prompt, output tokens from the streamed text, and reasoning tokens show as pending:

   ![While streaming: an amber estimate based on the prompt and the visible text, with reasoning tokens pending](docs/images/app-live-estimate.png)

   When the response completes, it switches to the **exact** cost from Foundry's `usage` (green): each token category with its price and cost, plus the formula with the real numbers. This Terra request read the 3,356-token Caldova prefix from the cache and spent 2,737 of its 3,655 output tokens on reasoning:

   ![Exact cost: uncached input, cached input and output (including reasoning) priced line by line](docs/images/app-live-demo-terra.png)

5. Select **Run all prompts** (on the selected model or both models) to send many requests and watch the session total build up.
6. Open **Request ledger** for every request, totals per category and the cumulative cost chart. Switch between **This session** and **All logged requests**. Failed requests show as *not billed*.
7. Open **Foundry check** and select **Refresh from Azure** to compare the app's numbers with Foundry's.

![Request ledger: every request, its tokens per category and its cost, with totals and a cumulative chart](docs/images/app-ledger.png)

## Check that it adds up

The **Foundry check** tab, and `python -m scripts.reconcile` on the command line, compare the app's ledger with four sources:

| # | Source | What Foundry reports | Delay |
|---|---|---|---|
| ① | **Foundry cost control** (preview), `costControl.audit` events in Application Insights | Foundry's own **cost of each request** (`callCost`), its token counts and a running total | Real time (about a minute to reach Application Insights) |
| ② | **Azure Monitor** project metrics `AgentModelUncachedInputTokens`, `AgentModelCacheReadTokens`, `AgentModelCacheWriteTokens`, `AgentModelOutputTokens` | Tokens per category and deployment | Minutes |
| ③ | **Azure Monitor** metric `AgentModelEstimatedCost` | Foundry's estimated cost per deployment | Minutes |
| ④ | **Azure Cost Management** (query API, filtered to the Foundry resource) | Billed cost by meter and day: the source of record | 8 to 24 hours |

Where to find cost controls in the Foundry portal, how to use them from code, and whether they need Application Insights: see **[Foundry cost controls (preview), explained simply](docs/foundry-cost-controls-explained.md)**.

![Foundry check: each app request next to Foundry's own per-request cost, plus Azure Monitor and Cost Management](docs/images/app-foundry-check.png)

### Results from this deployment

<!-- RESULTS:START -->
Test run on December 15, 2026 (UTC) against this deployment: **26 billed requests** sent by the app (12 to `gpt-6.1-sol`, 14 to `gpt-6.1-terra`, low and medium reasoning effort, 30-minute and 12-hour cache TTL), plus 2 requests that failed with HTTP 400 during development.

| Check | Result |
|---|---|
| ① Per request: app vs. Foundry cost control `callCost` | **25 of 26 requests match exactly** (to 8 decimal places). The one difference is a 12-hour cache write (see finding 2). |
| ① Cost control running total | **$0.381169** = app ledger **$0.369849** + 1 request the app didn't log **$0.016354** (finding 3) − the 12-hour cache-write difference **$0.005034**. It reconciles exactly. |
| ② Tokens, Azure Monitor | `gpt-6.1-sol`, 9 requests at the first refresh: app and Azure Monitor **identical in every category** (uncached 392, cached 23,492, cache write 6,804, output 16,539). `gpt-6.1-terra`: the extra Azure Monitor tokens are exactly the unlogged request (+81 uncached, +3,356 cached, +3,221 output). |
| ③ Foundry estimated cost metric | `gpt-6.1-sol` at the first refresh: **$0.185533 app = $0.185533 Foundry**. Later refreshes lag by exactly the latest request ($0.027336). For `gpt-6.1-terra` the metric reported $0 during the test. |
| Foundry portal | Project **Monitor → Overview**: 25 requests (23 billed + 2 failed) and 111.1K tokens, matching the ledger plus the unlogged request. **Monitor → Cost Control**: `caldova-demo-tracking`, usage this month **$0.28 of $25**, Application Insights connected. |
| ④ Billed cost, Azure Cost Management | Pending: cost appears 8 to 24 hours after usage. Select **Refresh from Azure** on the Foundry check tab, or run `python -m scripts.reconcile`. |

**Findings**

1. **The approach works.** Calculating cost in the app from `usage` and public list prices gives the same number Foundry itself records for each request, in real time, with no gateway.
2. **12-hour cache writes.** The cost control (preview) priced a 12-hour cache write at the ordinary input rate ($1.00 per 1M for Terra) instead of the 12-hour cache-write list price ($2.50 per 1M). The app follows the public price list. Azure Cost Management, the source of record, will show which rate is billed.
3. **Record the cost on the server, not in the browser.** During testing, a browser tab navigated away in the middle of a response. Foundry still finished and billed the request ($0.016354), but the app never logged it. The fix (now in `app/runner.py`) reads every Foundry stream to the end on a background thread and logs the cost even if the client disconnects. The Foundry check tab also lists any request Foundry recorded that the app didn't.
4. **Failed requests cost nothing.** The two requests rejected with HTTP 400 have no cost in the ledger, and the cost control recorded no cost for them either.
<!-- RESULTS:END -->

The cost-control events look like this (Application Insights, table `AppEvents`). You can query them yourself:

```kusto
AppEvents
| where Name == "costControl.audit"
| project TimeGenerated, deployment = tostring(Properties.deploymentName),
          callCost = todouble(Measurements.callCost), inputTokens = toint(Measurements.inputTokens),
          cachedTokens = toint(Measurements.cachedTokens), outputTokens = toint(Measurements.outputTokens),
          totalConsumed = todouble(Measurements.totalConsumed)
| order by TimeGenerated asc
```

### Why numbers can differ

- **Timing.** Metrics take minutes and billed cost takes 8 to 24 hours. A lower Foundry number usually means the latest requests haven't landed yet (the app shows "pending (lag)").
- **Prices.** The app uses **public list prices**. Cost controls use a snapshot of your negotiated prices, and your bill uses your agreement's prices. With an Enterprise Agreement, a Microsoft Customer Agreement or an internal subscription, billed cost can be lower than list.
- **Scope.** The ledger only knows about requests the app sent. Calls from the Foundry playground or other apps add usage that the app can't see.
- **Failed requests** aren't billed. The app logs them with no cost.

## Repository layout

```text
app/
  main.py              FastAPI app: UI, /api/run (streaming), /api/session, /api/foundry-check
  runner.py            Calls Foundry, streams events, prices usage, logs the request
  cost.py              Cost engine (price table, usage parsing, integer math)
  foundry_client.py    OpenAI SDK client for the Foundry project endpoint, Entra ID tokens
  foundry_check.py     Cost control events, Azure Monitor metrics, Cost Management query
  ledger.py            Request ledger (runs/ledger.jsonl, git-ignored)
  caldova.py           Builds the shared Caldova context (cached prefix)
  data/caldova/        Fictional suppliers, SKUs, POs, shipments, forecast, context
  prompts.json         The seven demo prompts
  pricing/prices.json  Public list prices (Global Standard), with meter names and date
  static/              index.html, app.js, styles.css (no build step)
docs/
  diagram.html         The "How it works" page (also served at /how-it-works)
  prompt-caching-explained.md   Cached input, cache writes, TTL and breakpoints, with examples
  foundry-cost-controls-explained.md   Cost controls: where they are, from code, Application Insights
  images/              README images
infra/
  main.bicep           Subscription scope: resource group + module
  resources.bicep      Foundry resource, project, deployments, App Insights, roles
  cost-control.bicep   Links App Insights to the Foundry resource and creates the cost control
  main.bicepparam      Default parameters (no subscription or user IDs)
scripts/
  deploy.ps1 / .sh     Deploy and write .env
  teardown.ps1 / .sh   Delete everything
  refresh_prices.py    Rebuild the price table from the Retail Prices API
  smoke_test.py        One request per model from the command line
  reconcile.py         The Foundry check, from the command line
tests/test_cost.py     Unit tests for the cost engine
```

## Design notes and limitations

- **List prices, not your invoice.** The app estimates cost at public list prices. Use Azure Cost Management as the source of record.
- **Global Standard only.** The price table holds Global Standard, Standard-processing prices. Data Zone, Priority, Flex and Batch need their own rows.
- **Long context.** The pricing page lists short- and long-context rates but not the cutoff. The app uses 272K input tokens (configurable in `prices.json`). Verify it for your model.
- **Provisioned throughput (PTU)** is billed per hour, so a single request has no cost of its own. Allocate PTU cost instead (hourly cost ÷ tokens processed).
- **Tool charges** (for example Code Interpreter sessions or file search) aren't in `usage`. Add them separately if your app uses tools.
- **Streaming.** Responses that fail on Foundry's side aren't billed, and the app logs them with no cost. A client that disconnects is a different case: Foundry still completes and bills the request, which is why the app logs cost on the server.
- **Cost controls are in preview.** Their totals are estimates and aren't reconciled with your bill. In this test, the cost control priced a 12-hour cache write at the ordinary input rate. The account setting that links Application Insights (`costControlConnections`) is only accepted when updating an existing resource (API version `2026-11-15-preview`), so `infra/cost-control.bicep` re-applies the account settings after the resource is created.
- **Azure Monitor metrics** take a few minutes. During this test, `AgentModelEstimatedCost` reported $0 for `gpt-6.1-terra`; the docs note that metrics might not include a newly released model's usage for some time.
- **Azure Cost Management** groups by the `Meter` dimension on Microsoft Customer Agreement billing accounts (`MeterName` on some others) and throttles queries heavily. The app caches the result for 5 minutes and retries on HTTP 429.
- **Azure CLI tenant.** If your default `az` tenant isn't the one that owns the subscription, the app still works: it asks the Azure CLI for tokens with `--subscription`.

## Clean up

```powershell
./scripts/teardown.ps1 -SubscriptionId <your-subscription-id>
```

This deletes the resource group and purges the soft-deleted Foundry resource so you can reuse its name.

## References

- [Cost and FinOps in Microsoft Foundry](https://learn.microsoft.com/azure/foundry/concepts/manage-costs)
- [Cost controls overview (preview)](https://learn.microsoft.com/azure/foundry/concepts/cost-controls) and [Create and manage cost controls](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls)
- [View project, agent and model costs](https://learn.microsoft.com/azure/foundry/how-to/view-project-costs)
- [Prompt caching](https://learn.microsoft.com/azure/foundry/openai/how-to/prompt-caching)
- [Azure OpenAI reasoning models](https://learn.microsoft.com/azure/foundry/openai/how-to/reasoning)
- [Use the Azure OpenAI Responses API](https://learn.microsoft.com/azure/foundry/openai/how-to/responses)
- [Region availability for Foundry Models](https://learn.microsoft.com/azure/foundry/foundry-models/concepts/models-sold-directly-by-azure-region-availability)
- [Azure Retail Prices REST API](https://learn.microsoft.com/rest/api/cost-management/retail-prices/azure-retail-prices) and the [Azure OpenAI pricing page](https://azure.microsoft.com/pricing/details/azure-openai/)

## License

This project is licensed under the [MIT License](LICENSE).
