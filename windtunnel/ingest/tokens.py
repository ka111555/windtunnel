"""A small, dependency-free token estimator.

For the CLI-vs-MCP comparison we need a token count that is stable and
explainable, not tied to one vendor's tokenizer. We report the exact
character count (indisputable) and an estimate of ~4 characters per token,
the widely used rule of thumb for English + JSON. Both are labelled as such
wherever they are shown, so no number pretends to be a specific model's
tokenizer output.
"""
from __future__ import annotations

import math


def char_len(text: str) -> int:
    return len(text)


def est_tokens(text: str) -> int:
    """Estimate tokens as ceil(chars / 4). Documented heuristic, not a
    model-specific tokenizer."""
    return math.ceil(len(text) / 4)
