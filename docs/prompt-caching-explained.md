# Prompt caching, explained simply

This page explains the cache-related terms you see in the demo: **cached input**, **cache write**, **cache TTL** and **cache breakpoint**. Every example uses real requests from this demo, priced at public list prices (Global Standard, per 1 million tokens).

| Price per 1M tokens | gpt-6.1-sol | gpt-6.1-terra |
|---|---:|---:|
| Input (normal) | $2.00 | $1.00 |
| Cached input (cache read) | $0.10 | $0.05 |
| Cache write, 30-minute TTL | $2.50 | $1.25 |
| Cache write, 12-hour TTL | $5.00 | $2.50 |
| Output | $10.00 | $5.00 |

## First, what's a token?

A token is a small piece of text, roughly 4 characters of English. The model reads your prompt as **input tokens** and writes its answer as **output tokens**. You pay for both.

In this demo, every request has two parts:

1. **The Caldova data**: suppliers, inventory, orders, shipments and forecast. It's about **3,356 tokens** and it's the same on every request.
2. **The question**: for example "How many CAL-THX-200 units are on hand?" It's only **40 to 80 tokens** and it changes every time.

So more than 98% of the input is identical on every request. Prompt caching exists for exactly this situation.

## What is prompt caching?

When the model reads a prompt, it does a lot of work to process the text. **Prompt caching** means Foundry keeps that processed work for the beginning of a prompt, so the next request that starts with the **exact same text** doesn't have to be processed again.

That's faster, and it's much cheaper: re-using processed text costs **95% less** than processing it from scratch ($0.10 instead of $2.00 per 1M tokens for Sol).

Two rules:

- The reused part must be **identical**, character for character, and **at the start** of the prompt. One different character in it and the cache isn't used.
- The reused part must be **at least 1,024 tokens**. Short prompts aren't cached.

## Cached input vs. cache write

Think of a photocopy shop that keeps a ready-made master copy of documents you use often.

| | **Cache write** | **Cached input** (cache read) |
|---|---|---|
| What happens | Foundry **saves** the processed text so later requests can reuse it | Foundry **reuses** text it saved earlier |
| When | The first time a prefix is seen (or after the saved copy expired) | Every later request that starts with the same text |
| Price for Sol | **$2.50** per 1M (30-min TTL), **25% more** than normal input | **$0.10** per 1M, **95% less** than normal input |
| Where in `usage` | `input_tokens_details.cache_write_tokens` | `input_tokens_details.cached_tokens` |

You pay a small premium **once** to save the copy, then get a big discount **every time** you reuse it.

Every input token lands in exactly one bucket:

```text
input_tokens  =  uncached input   +   cached input   +   cache write
                 (normal price)       (cheap read)       (save for later)
```

### Example: the same question, before and after the cache was used

The demo's quick question, "How many CAL-THX-200 units are on hand?", sent to Sol twice:

| | 1st time (03:13 UTC): cache **write** | Later (03:19 UTC): cache **read** |
|---|---:|---:|
| Uncached input | 3 tokens × $2.00 = $0.0000060 | 40 tokens × $2.00 = $0.0000800 |
| Cached input | 0 | **3,356 tokens × $0.10 = $0.0003356** |
| Cache write | **3,393 tokens × $2.50 = $0.0084825** | 0 |
| Output | 71 tokens × $10.00 = $0.0007100 | 77 tokens × $10.00 = $0.0007700 |
| **Total** | **$0.0091985** | **$0.0011856** |

The answer is the same, but the second request costs **87% less**, because the Caldova data was read from the cache instead of saved to it.

## What is cache TTL?

**TTL** stands for **time to live**: how long Foundry promises to keep the saved copy available for reuse.

| TTL | What it means | Cost to write (Sol) | Good for |
|---|---|---:|---|
| **30 minutes** (default) | The saved copy stays usable for at least 30 minutes | $2.50 per 1M | Requests that come in bursts (a chat session, a batch job) |
| **12 hours** | The saved copy stays usable for at least 12 hours | $5.00 per 1M | Requests spread out over a working day |

A few things to know:

- It's a **minimum**. Foundry might keep the copy longer, but you can only count on the TTL.
- Reading from the cache costs the same ($0.10 for Sol) whichever TTL you chose. Only the **write** price differs.
- In the demo, you choose it with **Prompt cache TTL: 30 minutes / 12 hours**. The app sends it as `prompt_cache_options.ttl` (`"30m"` or `"12h"`).

### When does caching pay off?

Look only at the 3,356-token Caldova prefix, on Sol:

| Requests within the TTL | No caching (always $2.00) | 30-min cache | 12-hour cache |
|---:|---:|---:|---:|
| 1 | $0.0067 | $0.0084 (more) | $0.0168 (more) |
| 2 | $0.0134 | $0.0087 | $0.0171 (more) |
| 3 | $0.0201 | $0.0091 | $0.0175 |
| 10 | $0.0671 | $0.0114 | $0.0198 |

- The **30-minute** cache pays for itself from the **2nd** request.
- The **12-hour** cache costs twice as much to write, so it pays off from the **3rd** request. It's worth it when those requests are spread over hours, which a 30-minute cache wouldn't cover.

### Example from the demo: 30-minute vs. 12-hour write (Terra)

| Request | Cache write | Price | Cost of the write |
|---|---:|---:|---:|
| Quick lookup, TTL 30 minutes (03:25 UTC) | 3,356 tokens | $1.25 per 1M | $0.0041950 |
| Quick lookup, TTL 12 hours (03:28 UTC) | 3,356 tokens | $2.50 per 1M | $0.0083900 |

Foundry reports which TTL each written token used, in `cache_write_tokens_details` (`ttl_30m_tokens` and `ttl_12h_tokens`), so the app prices each one correctly.

## What's a cache breakpoint, and why did the demo need one?

A **breakpoint** is a "save up to here" marker in your prompt. It tells Foundry where the reusable part ends. Everything **before** the breakpoint can be saved and reused. Everything **after** it can change freely.

On GPT-5.6 and later models there are two modes:

- **Implicit** (the default): Foundry puts the breakpoint **at the end of your latest message**, which includes the question.
- **Explicit**: Foundry uses **only** the breakpoints you place yourself.

### Without our own breakpoint (implicit mode)

```text
Request 1:  [ Caldova data (3,356 tokens) | Question A ]▼
                                                        └ breakpoint: saves "Caldova data + Question A"

Request 2:  [ Caldova data (3,356 tokens) | Question B ]▼
                                                        └ looks for "Caldova data + Question B": not saved, so no match
                                                          → saves the whole prompt again (another cache write)
```

The saved copy includes the question, so it only helps if someone asks **exactly the same question** again. Every new question pays for a new cache write.

That's what happened at the start of this demo, on Sol:

| Time (UTC) | Question | Cached input | Cache write |
|---|---|---:|---:|
| 03:13 | Quick stock lookup | 0 | 3,393 |
| 03:16 | Late-shipment risk | **0** | **3,411** (written again) |

### With a breakpoint after the Caldova data (explicit mode)

```text
Request 1:  [ Caldova data (3,356 tokens) ]▼[ Question A ]
                                           └ breakpoint: saves only "Caldova data"

Request 2:  [ Caldova data (3,356 tokens) ]▼[ Question B ]
                                           └ "Caldova data" is saved: match!
                                             → 3,356 tokens are read cheaply; only Question B is normal input
```

Now the saved copy is just the Caldova data, so **any** question can reuse it. After the change, the same Sol questions looked like this:

| Time (UTC) | Question | Uncached input | Cached input | Cache write |
|---|---|---:|---:|---:|
| 03:19 | Quick stock lookup | 40 | **3,356** | 0 |
| 03:21 | Late-shipment risk | 58 | **3,356** | 0 |
| 03:22 | Reorder recommendations | 55 | **3,356** | 0 |
| 03:23 | Supplier risk scorecard | 50 | **3,356** | 0 |

For the late-shipment question, the input part of the cost dropped from **$0.0085** (cache write) to **$0.00045** (cache read).

### How the demo sets the breakpoint

In `app/runner.py`, the Caldova data goes in its own message with a breakpoint, and the request uses explicit mode:

```python
client.responses.create(
    model="gpt-6.1-sol",
    input=[
        {"type": "message", "role": "developer", "content": [
            {"type": "input_text", "text": CALDOVA_DATA,
             "prompt_cache_breakpoint": {"mode": "explicit"}}]},        # save up to here
        {"type": "message", "role": "user", "content": [
            {"type": "input_text", "text": question}]},                  # changes every time
    ],
    extra_body={"prompt_cache_options": {"mode": "explicit", "ttl": "30m"}},
)
```

## Where you see all this in the demo

| In the app | What it shows |
|---|---|
| **Live demo → Prompt cache TTL** | Choose 30 minutes or 12 hours for this request's cache writes. |
| **Live demo → cost formula** | One line each for *Uncached input*, *Cached input (cache read)*, *Cache write (30-min TTL)*, *Cache write (12-hour TTL)* and *Output*, with tokens × price = cost. |
| **Live demo → Raw `usage` object** | The exact numbers Foundry returned: `cached_tokens`, `cache_write_tokens` and `cache_write_tokens_details`. |
| **Request ledger** | *Cached in* and *Cache write* columns for every request, and *Where the money went* by category. |
| **Foundry check → Azure Monitor** | Foundry's own counts of *Cache read* and *Cache write* tokens per deployment, next to the app's. |

## Good to know

- **Caching is best effort.** A request can be handled by a server that doesn't have the saved copy yet, and then Foundry writes it again. In this demo, Terra read the prefix from the cache at 03:18 and 03:19, then wrote it again at 03:25.
- **Each model has its own cache.** A prefix saved for Sol doesn't help Terra.
- **Caches aren't shared between Azure subscriptions.**
- **Older models (before GPT-5.6) don't charge for cache writes** and don't support breakpoints. This only applies to GPT-5.6 and later, like the GPT-6.1 models here.

Source: [Prompt caching in Microsoft Foundry](https://learn.microsoft.com/azure/foundry/openai/how-to/prompt-caching).
