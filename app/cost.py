"""Per-request cost engine for Foundry model calls (no gateway).

cost = uncached_input x input_price
     + cached_input   x cached_input_price
     + cache_write    x cache_write_price (30-minute or 12-hour TTL rate)
     + output         x output_price          (reasoning tokens are already inside output)

Prices are per 1M tokens. Math is done in integer units of 1e-10 USD, so a price per 1M tokens
maps to an exact integer number of units per token (price x 10^4).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

UNITS_PER_USD = 10**10
TOKENS_PER_PRICE_UNIT = 1_000_000
DEFAULT_PRICES_PATH = Path(__file__).parent / "pricing" / "prices.json"

CATEGORY_LABELS = {
    "input": "Uncached input",
    "cached_input": "Cached input (cache read)",
    "cache_write_30m": "Cache write (30-min TTL)",
    "cache_write_12h": "Cache write (12-hour TTL)",
    "output": "Output (includes reasoning)",
}


class PriceNotFoundError(KeyError):
    """Raised when a model or price category is missing. Never price an unknown model at $0."""


@dataclass
class TokenUsage:
    input_tokens: int = 0
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    cache_write_30m_tokens: int = 0
    cache_write_12h_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0

    @property
    def uncached_input_tokens(self) -> int:
        return max(self.input_tokens - self.cached_tokens - self.cache_write_tokens, 0)


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def usage_from_response(usage: Any, requested_cache_ttl: str = "30m") -> TokenUsage:
    """Normalize a Responses API or Chat Completions `usage` object (dict or SDK model)."""
    if usage is not None and not isinstance(usage, dict) and hasattr(usage, "model_dump"):
        usage = usage.model_dump()
    inp = _get(usage, "input_tokens", _get(usage, "prompt_tokens", 0)) or 0
    out = _get(usage, "output_tokens", _get(usage, "completion_tokens", 0)) or 0
    in_det = _get(usage, "input_tokens_details") or _get(usage, "prompt_tokens_details") or {}
    out_det = _get(usage, "output_tokens_details") or _get(usage, "completion_tokens_details") or {}
    cached = _get(in_det, "cached_tokens", 0) or 0
    cache_write = _get(in_det, "cache_write_tokens", 0) or 0
    ttl_det = _get(in_det, "cache_write_tokens_details") or _get(usage, "cache_write_tokens_details") or {}
    ttl_30m = _get(ttl_det, "ttl_30m_tokens")
    ttl_12h = _get(ttl_det, "ttl_12h_tokens")
    if ttl_30m is None and ttl_12h is None:
        # No per-TTL breakdown: price every cache write at the TTL the request asked for.
        ttl_30m, ttl_12h = (0, cache_write) if requested_cache_ttl == "12h" else (cache_write, 0)
    return TokenUsage(
        input_tokens=int(inp),
        cached_tokens=int(cached),
        cache_write_tokens=int(cache_write),
        cache_write_30m_tokens=int(ttl_30m or 0),
        cache_write_12h_tokens=int(ttl_12h or 0),
        output_tokens=int(out),
        reasoning_tokens=int(_get(out_det, "reasoning_tokens", 0) or 0),
        total_tokens=int(_get(usage, "total_tokens", inp + out) or 0),
    )


def units_per_token(price_per_million: float | str | Decimal) -> int:
    units = Decimal(str(price_per_million)) * UNITS_PER_USD / TOKENS_PER_PRICE_UNIT
    if units != units.to_integral_value():
        raise ValueError(f"Price {price_per_million} has more precision than 1e-10 USD per token")
    return int(units)


def units_to_usd(units: int) -> Decimal:
    return Decimal(units) / UNITS_PER_USD


@dataclass
class CostLine:
    category: str
    label: str
    tokens: int
    price_per_million: float
    meter: str
    units: int
    usd: float


@dataclass
class CostBreakdown:
    model: str
    context_tier: str
    lines: list[CostLine]
    total_units: int
    total_usd: float
    reasoning_tokens: int
    price_version: str
    price_source: str
    usage: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class PriceTable:
    def __init__(self, data: dict):
        self.data = data
        self.models: dict = data["models"]
        self.version: str = data.get("version", "unknown")
        self.source: str = data.get("source", "")
        self.long_context_threshold: int = int(data.get("long_context_threshold_tokens", 272_000))

    @classmethod
    def load(cls, path: Path | str = DEFAULT_PRICES_PATH) -> "PriceTable":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def context_tier(self, input_tokens: int) -> str:
        return "long" if input_tokens > self.long_context_threshold else "short"

    def price(self, model: str, context: str, category: str) -> float:
        try:
            return float(self.models[model][context][category])
        except KeyError as err:
            raise PriceNotFoundError(f"No list price for {model} / {context} / {category}") from err

    def meter(self, model: str, context: str, category: str) -> str:
        return self.models.get(model, {}).get("meters", {}).get(context, {}).get(category, "")

    def cost(self, model: str, usage: TokenUsage) -> CostBreakdown:
        if model not in self.models:
            raise PriceNotFoundError(f"Model '{model}' is not in the price table (version {self.version})")
        ctx = self.context_tier(usage.input_tokens)
        rows = [
            ("input", usage.uncached_input_tokens),
            ("cached_input", usage.cached_tokens),
            ("cache_write_30m", usage.cache_write_30m_tokens),
            ("cache_write_12h", usage.cache_write_12h_tokens),
            ("output", usage.output_tokens),
        ]
        lines = []
        for category, tokens in rows:
            price = self.price(model, ctx, category)
            units = tokens * units_per_token(price)
            lines.append(
                CostLine(
                    category=category,
                    label=CATEGORY_LABELS[category],
                    tokens=tokens,
                    price_per_million=price,
                    meter=self.meter(model, ctx, category),
                    units=units,
                    usd=float(units_to_usd(units)),
                )
            )
        total = sum(line.units for line in lines)
        return CostBreakdown(
            model=model,
            context_tier=ctx,
            lines=lines,
            total_units=total,
            total_usd=float(units_to_usd(total)),
            reasoning_tokens=usage.reasoning_tokens,
            price_version=self.version,
            price_source=self.source,
            usage=asdict(usage),
        )

    def estimate(self, model: str, input_tokens: int, output_tokens: int) -> float:
        """Rough live estimate while a response streams: input treated as uncached, visible output only."""
        return self.cost(model, TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens)).total_usd

    def public_view(self) -> dict:
        return {k: v for k, v in self.data.items()}
