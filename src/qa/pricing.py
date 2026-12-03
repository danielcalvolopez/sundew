from decimal import Decimal
from typing import NamedTuple

MTOK = Decimal(1_000_000)


class ModelPrice(NamedTuple):
    input: Decimal
    output: Decimal
    cache_read: Decimal
    cache_write: Decimal  # 5-minute cache writes


def _p(*values: str) -> ModelPrice:
    return ModelPrice(*(Decimal(v) for v in values))


# $ per MTok, from https://platform.claude.com/docs/en/about-claude/pricing (read 2026-11-17).
PRICES: dict[str, ModelPrice] = {
    "claude-opus-5-5": _p("4", "20", "0.20", "5"),
    "claude-sonnet-5-5": _p("2", "10", "0.10", "2.50"),
    "claude-haiku-5-5": _p("0.10", "0.50", "0.01", "0.125"),
}
# Haiku 5.5 is priced per request by prompt length (input + cache reads + cache writes).
LONG_PROMPT_TOKENS = 100_000
LONG_PROMPT_PRICES: dict[str, ModelPrice] = {
    "claude-haiku-5-5": _p("0.50", "2.50", "0.05", "0.625"),
}


def cost_usd(model: str, usage) -> Decimal:
    price = PRICES[model]
    tokens_in = getattr(usage, "input_tokens", None) or 0
    tokens_out = getattr(usage, "output_tokens", None) or 0
    cache_read = getattr(usage, "cache_read_input_tokens", None) or 0
    cache_write = getattr(usage, "cache_creation_input_tokens", None) or 0
    if model in LONG_PROMPT_PRICES and tokens_in + cache_read + cache_write > LONG_PROMPT_TOKENS:
        price = LONG_PROMPT_PRICES[model]
    total = (
        tokens_in * price.input
        + tokens_out * price.output
        + cache_read * price.cache_read
        + cache_write * price.cache_write
    )
    return total / MTOK
