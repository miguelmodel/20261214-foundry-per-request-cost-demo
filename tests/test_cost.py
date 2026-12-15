import json
from pathlib import Path

import pytest

from app.cost import PriceNotFoundError, PriceTable, TokenUsage, units_per_token, usage_from_response

ASTRA_TABLE = PriceTable(
    {
        "version": "test",
        "long_context_threshold_tokens": 272_000,
        "models": {
            "gpt-6.2-astra": {
                "short": {"input": 8, "cached_input": 0.40, "cache_write_30m": 10, "cache_write_12h": 20, "output": 40},
                "long": {"input": 16, "cached_input": 0.80, "cache_write_30m": 20, "cache_write_12h": 40, "output": 60},
            }
        },
    }
)
REAL_TABLE = PriceTable.load()


def test_reference_worked_example():
    # 212 input (128 cached), 50 output (42 reasoning) at GPT-6.2 Astra short-context list prices.
    usage = usage_from_response(
        {
            "input_tokens": 212,
            "input_tokens_details": {"cached_tokens": 128},
            "output_tokens": 50,
            "output_tokens_details": {"reasoning_tokens": 42},
            "total_tokens": 262,
        }
    )
    result = ASTRA_TABLE.cost("gpt-6.2-astra", usage)
    assert result.total_units == 27_232_000
    assert result.total_usd == pytest.approx(0.0027232)


def test_reasoning_tokens_not_counted_twice():
    usage = usage_from_response({"input_tokens": 0, "output_tokens": 1000, "output_tokens_details": {"reasoning_tokens": 800}})
    result = REAL_TABLE.cost("gpt-6.1-sol", usage)
    output = next(line for line in result.lines if line.category == "output")
    assert output.tokens == 1000
    assert result.reasoning_tokens == 800
    assert result.total_usd == pytest.approx(1000 * 10.0 / 1e6)


def test_cache_write_priced_by_ttl_details():
    usage = usage_from_response(
        {
            "input_tokens": 5000,
            "input_tokens_details": {
                "cached_tokens": 1000,
                "cache_write_tokens": 3000,
                "cache_write_tokens_details": {"ttl_30m_tokens": 2000, "ttl_12h_tokens": 1000},
            },
            "output_tokens": 100,
        }
    )
    result = REAL_TABLE.cost("gpt-6.1-terra", usage)
    by_cat = {line.category: line for line in result.lines}
    assert by_cat["input"].tokens == 1000
    assert by_cat["cache_write_30m"].tokens == 2000
    assert by_cat["cache_write_12h"].tokens == 1000
    expected = (1000 * 1.0 + 1000 * 0.05 + 2000 * 1.25 + 1000 * 2.5 + 100 * 5.0) / 1e6
    assert result.total_usd == pytest.approx(expected)


def test_cache_write_without_details_uses_requested_ttl():
    raw = {"input_tokens": 2000, "input_tokens_details": {"cache_write_tokens": 1500}, "output_tokens": 0}
    assert usage_from_response(raw).cache_write_30m_tokens == 1500
    twelve = usage_from_response(raw, requested_cache_ttl="12h")
    assert (twelve.cache_write_30m_tokens, twelve.cache_write_12h_tokens) == (0, 1500)


def test_chat_completions_usage_shape():
    usage = usage_from_response(
        {
            "prompt_tokens": 1566,
            "completion_tokens": 1518,
            "total_tokens": 3084,
            "prompt_tokens_details": {"cached_tokens": 1408, "cache_write_tokens": 0},
            "completion_tokens_details": {"reasoning_tokens": 576},
        }
    )
    assert usage == TokenUsage(1566, 1408, 0, 0, 0, 1518, 576, 3084)
    assert usage.uncached_input_tokens == 158


def test_long_context_rates_apply_to_whole_request():
    usage = TokenUsage(input_tokens=300_000, output_tokens=1000)
    result = REAL_TABLE.cost("gpt-6.1-sol", usage)
    assert result.context_tier == "long"
    assert result.total_usd == pytest.approx((300_000 * 4.0 + 1000 * 15.0) / 1e6)


def test_unknown_model_fails_loudly():
    with pytest.raises(PriceNotFoundError):
        REAL_TABLE.cost("gpt-unknown", TokenUsage(input_tokens=10))


def test_price_table_has_every_category_for_both_models():
    data = json.loads((Path(__file__).parents[1] / "app" / "pricing" / "prices.json").read_text())
    for model in ("gpt-6.1-sol", "gpt-6.1-terra"):
        for ctx in ("short", "long"):
            assert set(data["models"][model][ctx]) == {"input", "cached_input", "cache_write_30m", "cache_write_12h", "output"}


def test_units_per_token_is_exact():
    assert units_per_token("0.05") == 500
    with pytest.raises(ValueError):
        units_per_token("0.000001")
