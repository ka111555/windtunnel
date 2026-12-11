"""Provider endpoints supporting OpenAI-compatible, Claude/Anthropic-compatible, and LiteLLM.

Keys come from environment variables only (see .env.example). Nothing here is
secret, and no key is ever written to a transcript, cache, or log.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    key_env: str
    # Extra env var the URL template needs (e.g. Cloudflare's account id).
    url_env: str | None = None
    # Optional env var allowing the user to override base_url for any compatible endpoint.
    base_url_env: str | None = None
    # Wire protocol: "openai" (/chat/completions), "anthropic" (/messages), or "litellm".
    protocol: str = "openai"

    def key(self) -> str | None:
        if self.key_env == "":
            return None
        return os.environ.get(self.key_env)

    def resolved_base_url(self) -> str:
        override = os.environ.get(self.base_url_env, "").strip() if self.base_url_env else ""
        base = override or self.base_url
        if self.url_env:
            base = base.format(**{self.url_env: os.environ.get(self.url_env, "")})
        return base.rstrip("/")

    def chat_url(self) -> str:
        base = self.resolved_base_url()
        if self.protocol == "anthropic":
            if base.endswith("/messages"):
                return base
            return base + "/messages"
        if base.endswith("/chat/completions"):
            return base
        return base + "/chat/completions"

    def available(self) -> bool:
        if self.protocol == "litellm":
            try:
                import litellm  # noqa: F401
                return True
            except ImportError:
                return False
        # Allow keyless local OpenAI-compatible servers (e.g. Ollama/vLLM) when base_url_env is set.
        if self.base_url_env and os.environ.get(self.base_url_env) and self.key():
            return True
        if not self.key():
            return False
        if self.url_env and not os.environ.get(self.url_env):
            return False
        return True


PROVIDERS: dict[str, Provider] = {
    "nim": Provider(
        "nim",
        "https://integrate.api.nvidia.com/v1",
        "NVIDIA_API_KEY",
        base_url_env="NIM_BASE_URL",
        protocol="openai",
    ),
    "groq": Provider(
        "groq",
        "https://api.groq.com/openai/v1",
        "GROQ_API_KEY",
        base_url_env="GROQ_BASE_URL",
        protocol="openai",
    ),
    "gemini": Provider(
        "gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "GEMINI_API_KEY",
        base_url_env="GEMINI_BASE_URL",
        protocol="openai",
    ),
    "cloudflare": Provider(
        "cloudflare",
        "https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/v1",
        "CLOUDFLARE_API_TOKEN",
        url_env="CLOUDFLARE_ACCOUNT_ID",
        protocol="openai",
    ),
    "openai": Provider(
        "openai",
        "https://api.openai.com/v1",
        "OPENAI_API_KEY",
        base_url_env="OPENAI_BASE_URL",
        protocol="openai",
    ),
    "openai_compat": Provider(
        "openai_compat",
        "https://api.openai.com/v1",
        "OPENAI_COMPAT_API_KEY",
        base_url_env="OPENAI_COMPAT_BASE_URL",
        protocol="openai",
    ),
    "anthropic": Provider(
        "anthropic",
        "https://api.anthropic.com/v1",
        "ANTHROPIC_API_KEY",
        base_url_env="ANTHROPIC_BASE_URL",
        protocol="anthropic",
    ),
    "claude": Provider(
        "claude",
        "https://api.anthropic.com/v1",
        "ANTHROPIC_API_KEY",
        base_url_env="ANTHROPIC_BASE_URL",
        protocol="anthropic",
    ),
    "litellm": Provider(
        "litellm",
        "",
        "",
        protocol="litellm",
    ),
}
