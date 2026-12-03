from decimal import Decimal
from types import SimpleNamespace

import pytest

from qa.pricing import cost_usd


def usage(input=0, output=0, cache_read=None, cache_write=None):
    return SimpleNamespace(
        input_tokens=input, output_tokens=output,
        cache_read_input_tokens=cache_read, cache_creation_input_tokens=cache_write,
    )


def test_cost_opus():
    assert cost_usd("claude-opus-5-5", usage(1_000_000, 1_000_000)) == Decimal("24.00")


def test_cost_sonnet():
    assert cost_usd("claude-sonnet-5-5", usage(1_000_000, 1_000_000)) == Decimal("12.00")


def test_cost_haiku():
    # 1M input would cross Haiku's 100K long-prompt tier, so price a 100K prompt
    assert cost_usd("claude-haiku-5-5", usage(100_000, 1_000_000)) == Decimal("0.51")


def test_cost_opus_cache_read():
    assert cost_usd("claude-opus-5-5", usage(cache_read=1_000_000)) == Decimal("0.20")


def test_cost_none_fields_are_zero():
    assert cost_usd("claude-haiku-5-5", usage(None, None)) == Decimal(0)


def test_cost_unknown_model_raises():
    with pytest.raises(KeyError):
        cost_usd("gpt-5", usage(1, 1))


def test_cost_haiku_long_prompt_tier():
    # prompt (input + cache read + cache write) over 100K tokens is priced at the higher tier
    assert cost_usd("claude-haiku-5-5", usage(150_000, 0)) == Decimal("0.075")
    assert cost_usd("claude-haiku-5-5", usage(100_000, 0)) == Decimal("0.010")


def test_cost_sonnet_cache_write():
    assert cost_usd("claude-sonnet-5-5", usage(cache_write=1_000_000)) == Decimal("2.50")
