"""Logical models and the provider backends that serve them.

A *logical model* is one set of weights. Several providers may serve the same
weights (gpt-oss-120b runs on both Groq and Cloudflare), so the router can
spread load and fail over between them without changing which model answers.
That is what keeps the harness clear of per-provider QPM/TPM limits while
keeping every arm of an experiment on a single, named model.

`tpm` / `rpm` are the provider's advertised budget for that backend, used by
the router to pace itself. `weight` biases backend choice toward the fast,
unmetered providers. Verified reachable with tool calls on 2026-11-29.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from .providers import PROVIDERS


@dataclass(frozen=True)
class Backend:
    provider: str          # key into providers.PROVIDERS
    model: str             # provider-specific model id
    weight: float = 1.0    # higher = preferred
    tpm: int | None = None  # tokens/min the provider allows, if known
    rpm: int | None = None  # requests/min the provider allows, if known


@dataclass(frozen=True)
class LogicalModel:
    name: str
    role: str              # "frontier", "small", or "aux"
    backends: list[Backend] = field(default_factory=list)


# gpt-oss-120b: the frontier model for the headline experiment. Two providers.
_GPT_OSS_120B = LogicalModel(
    name="gpt-oss-120b",
    role="frontier",
    backends=[
        Backend("cloudflare", "@cf/openai/gpt-oss-120b", weight=3.0),
        Backend("groq", "openai/gpt-oss-120b", weight=1.0, tpm=8000, rpm=1000),
    ],
)

# gpt-oss-20b: the small model for the headline experiment. Two providers.
_GPT_OSS_20B = LogicalModel(
    name="gpt-oss-20b",
    role="small",
    backends=[
        Backend("cloudflare", "@cf/openai/gpt-oss-20b", weight=3.0),
        Backend("groq", "openai/gpt-oss-20b", weight=1.0, tpm=8000, rpm=1000),
    ],
)

# qwen3.8-27b: cross-model robustness check. Two providers (not on NIM).
_QWEN_27B = LogicalModel(
    name="qwen3.8-27b",
    role="aux",
    backends=[
        Backend("cloudflare", "@cf/qwen/qwen3.8-27b", weight=2.0),
        Backend("groq", "qwen/qwen3.8-27b", weight=1.0, tpm=8000, rpm=1000),
    ],
)

# The frontier model for the headline experiment: a Frontier-class MoE model
# on NIM, which stays clean at trial concurrency <= 4.
_NEMOTRON_ULTRA = LogicalModel(
    name="nemotron-ultra",
    role="frontier",
    backends=[Backend("nim", "nvidia/nemotron-3-ultra-550b-a55b", weight=1.0, rpm=40)],
)

# The small model for the headline experiment: a 4B model, sub-second, that
# tolerates high concurrency on NIM. The "cheap model + evolved harness" arm.
_NEMOTRON_BOLT = LogicalModel(
    name="nemotron-bolt",
    role="small",
    backends=[Backend("nim", "nvidia/nemotron-3.5-bolt-e4b", weight=1.0)],
)

# A fast 30B MoE on NIM, an extra eval point between the two headline models.
_NEMOTRON_LIGHTNING = LogicalModel(
    name="nemotron-lightning",
    role="aux",
    backends=[Backend("nim", "nvidia/nemotron-3.5-lightning-30b-a3b", weight=1.0)],
)

# Gemini aux model, distinct family, reliable on the free tier.
_GEMINI_FLASH_LITE = LogicalModel(
    name="gemini-flash-lite",
    role="aux",
    backends=[Backend("gemini", "gemini-3.5-flash-lite", weight=1.0)],
)


# Universal OpenAI-compatible model (works with OpenAI, OpenRouter, Ollama, vLLM, etc.).
_OPENAI_COMPAT = LogicalModel(
    name="openai-compat",
    role="aux",
    backends=[
        Backend("openai", os.environ.get("OPENAI_MODEL", "gpt-6-luna"), weight=1.0),
        Backend("openai_compat", os.environ.get("OPENAI_COMPAT_MODEL", "gpt-6-luna"), weight=1.0),
    ],
)

# Universal Claude / Anthropic-compatible model (Messages API).
_CLAUDE_COMPAT = LogicalModel(
    name="claude-compat",
    role="frontier",
    backends=[
        Backend("anthropic", os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5"), weight=1.0),
    ],
)

MODELS: dict[str, LogicalModel] = {
    m.name: m
    for m in [
        _GPT_OSS_120B,
        _GPT_OSS_20B,
        _QWEN_27B,
        _NEMOTRON_ULTRA,
        _NEMOTRON_BOLT,
        _NEMOTRON_LIGHTNING,
        _GEMINI_FLASH_LITE,
        _OPENAI_COMPAT,
        _CLAUDE_COMPAT,
    ]
}

# The two models the headline experiment compares, plus the skill compiler.
FRONTIER = "nemotron-ultra"
SMALL = "nemotron-lightning"
COMPILER = "nemotron-ultra"

# Ordered preference lists per role when auto-selecting from available API keys.
ROLE_PREFERENCES: dict[str, list[str]] = {
    "frontier": [
        "nemotron-ultra", "claude-compat", "gpt-oss-120b",
        "openai-compat", "gemini-flash-lite", "qwen3.8-27b", "gpt-oss-20b",
    ],
    "small": [
        "nemotron-lightning", "openai-compat", "claude-compat",
        "gpt-oss-20b", "gemini-flash-lite", "qwen3.8-27b", "nemotron-bolt",
    ],
    "stumbler": [
        "nemotron-bolt", "openai-compat", "claude-compat",
        "gpt-oss-20b", "gemini-flash-lite", "qwen3.8-27b",
    ],
    "compiler": [
        "nemotron-ultra", "claude-compat", "gpt-oss-120b",
        "openai-compat", "gemini-flash-lite", "qwen3.8-27b",
    ],
}


def available_providers() -> list[str]:
    """Return provider names whose required environment variables are set."""
    return [name for name, prov in PROVIDERS.items() if prov.available()]


def model_available(model_spec: str) -> bool:
    """True if at least one backend for `model_spec` has credentials set."""
    if ":" in model_spec:
        prov_name, _ = model_spec.split(":", 1)
        prov = PROVIDERS.get(prov_name)
        return bool(prov and prov.available())
    lm = MODELS.get(model_spec)
    if not lm:
        return False
    return any(PROVIDERS[b.provider].available() for b in lm.backends)


def available_models() -> list[str]:
    """Return all registered logical model names with at least one ready backend."""
    return [name for name in MODELS if model_available(name)]


def resolve_model(preferred: str, role: str = "small") -> str:
    """Return `preferred` when available (or direct `provider:model_id`),
    otherwise fall back to the highest-priority available model for `role` so
    Windtunnel runs cleanly with ANY configured provider key (NIM, Cloudflare,
    Groq, or Gemini)."""
    if preferred and preferred != "auto" and model_available(preferred):
        return preferred
    for candidate in ROLE_PREFERENCES.get(role, []):
        if model_available(candidate):
            return candidate
    for candidate in MODELS:
        if model_available(candidate):
            return candidate
    return preferred
