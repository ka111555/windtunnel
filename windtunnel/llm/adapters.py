"""Custom Dual-SDK Adapter (OpenAI + Anthropic SDKs) and LiteLLM bridge.

Normalizes requests and responses across:
  1. Any OpenAI-compatible REST endpoint (or `openai` Python SDK when installed)
  2. Any Claude / Anthropic-compatible REST endpoint (or `anthropic` Python SDK when installed)
  3. LiteLLM (`litellm.completion`) for 100+ providers when `litellm` is installed

Never logs or echoes API keys.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from .providers import Provider

ANTHROPIC_VERSION = "2023-06-01"


def to_anthropic_payload(
    model: str,
    messages: list[dict],
    *,
    tools: list[dict] | None = None,
    max_tokens: int = 1024,
    temperature: float = 0.0,
) -> dict[str, Any]:
    """Convert OpenAI-style chat messages + tools into Anthropic Messages API shape."""
    system_parts: list[str] = []
    anth_msgs: list[dict[str, Any]] = []

    for m in messages:
        role = m.get("role", "user")
        content = m.get("content") or ""
        if role == "system":
            if content:
                system_parts.append(str(content))
            continue
        if role == "tool":
            anth_msgs.append({
                "role": "user",
                "content": [{
                    "type": "tool_result",
                    "tool_use_id": m.get("tool_call_id") or "tool_0",
                    "content": str(content),
                }],
            })
            continue
        if role == "assistant" and m.get("tool_calls"):
            blocks: list[dict[str, Any]] = []
            if content:
                blocks.append({"type": "text", "text": str(content)})
            for tc in m["tool_calls"]:
                fn = tc.get("function") or {}
                raw_args = fn.get("arguments", "{}")
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                except json.JSONDecodeError:
                    parsed_args = {"raw": raw_args}
                blocks.append({
                    "type": "tool_use",
                    "id": tc.get("id") or "call_0",
                    "name": fn.get("name", ""),
                    "input": parsed_args if isinstance(parsed_args, dict) else {},
                })
            anth_msgs.append({"role": "assistant", "content": blocks})
            continue
        anth_msgs.append({"role": role, "content": str(content)})

    body: dict[str, Any] = {
        "model": model,
        "messages": anth_msgs or [{"role": "user", "content": "Hello"}],
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if system_parts:
        body["system"] = "\n\n".join(system_parts)
    if tools:
        anth_tools = []
        for t in tools:
            fn = t.get("function") or t
            anth_tools.append({
                "name": fn.get("name", ""),
                "description": fn.get("description", ""),
                "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
            })
        body["tools"] = anth_tools
    return body


def from_anthropic_payload(payload: dict[str, Any]) -> tuple[str, list[dict], dict]:
    """Normalize Anthropic Messages API response into (content, tool_calls, usage)."""
    text_parts: list[str] = []
    tool_calls: list[dict] = []
    for block in payload.get("content") or []:
        btype = block.get("type")
        if btype == "text":
            text_parts.append(block.get("text") or "")
        elif btype == "tool_use":
            tool_calls.append({
                "id": block.get("id") or "call_0",
                "type": "function",
                "function": {
                    "name": block.get("name") or "",
                    "arguments": json.dumps(block.get("input") or {}),
                },
            })
    u = payload.get("usage") or {}
    in_tok = int(u.get("input_tokens") or 0)
    out_tok = int(u.get("output_tokens") or 0)
    usage = {
        "prompt_tokens": in_tok,
        "completion_tokens": out_tok,
        "total_tokens": in_tok + out_tok,
    }
    return "\n".join(p for p in text_parts if p).strip(), tool_calls, usage


def dispatch_dual_sdk(
    prov: Provider,
    model: str,
    messages: list[dict],
    *,
    tools: list[dict] | None,
    max_tokens: int,
    temperature: float,
    timeout: float,
    user_agent: str,
) -> tuple[str, list[dict], dict, dict, dict]:
    """Dispatch via LiteLLM, official OpenAI/Anthropic SDK (if enabled), or zero-dep HTTP.

    Returns (content, tool_calls, usage, raw_payload, response_headers).
    """
    use_sdk = os.environ.get("WINDTUNNEL_SDK", "").strip().lower()

    # 1. LiteLLM path (explicit litellm provider or WINDTUNNEL_SDK=litellm)
    if prov.protocol == "litellm" or use_sdk == "litellm":
        import litellm  # type: ignore[import-not-found]

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "timeout": timeout,
        }
        if tools:
            kwargs["tools"] = tools
        if prov.key():
            kwargs["api_key"] = prov.key()
        if prov.resolved_base_url():
            kwargs["api_base"] = prov.resolved_base_url()
        resp = litellm.completion(**kwargs)
        raw = resp.model_dump() if hasattr(resp, "model_dump") else dict(resp)
        msg = raw["choices"][0]["message"]
        content = msg.get("content") or msg.get("reasoning_content") or ""
        return content, msg.get("tool_calls") or [], raw.get("usage") or {}, raw, {}

    # 2. Anthropic / Claude-compatible path (SDK if WINDTUNNEL_SDK=sdk & installed, else HTTP)
    if prov.protocol == "anthropic":
        body = to_anthropic_payload(
            model, messages, tools=tools, max_tokens=max_tokens, temperature=temperature
        )
        if use_sdk == "sdk":
            try:
                import anthropic  # type: ignore[import-not-found]

                client = anthropic.Anthropic(
                    api_key=prov.key(),
                    base_url=prov.resolved_base_url(),
                    timeout=timeout,
                )
                resp = client.messages.create(**body)
                raw = resp.model_dump() if hasattr(resp, "model_dump") else dict(resp)
                content, tool_calls, usage = from_anthropic_payload(raw)
                return content, tool_calls, usage, raw, {}
            except ImportError:
                pass
        req = urllib.request.Request(
            prov.chat_url(),
            data=json.dumps(body).encode(),
            headers={
                "x-api-key": prov.key() or "",
                "anthropic-version": ANTHROPIC_VERSION,
                "Content-Type": "application/json",
                "User-Agent": user_agent,
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = json.loads(resp.read())
            headers = dict(resp.headers)
        content, tool_calls, usage = from_anthropic_payload(raw)
        return content, tool_calls, usage, raw, headers

    # 3. OpenAI-compatible path (SDK if WINDTUNNEL_SDK=sdk & installed, else HTTP)
    body = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"

    if use_sdk == "sdk":
        try:
            import openai  # type: ignore[import-not-found]

            client = openai.OpenAI(
                api_key=prov.key() or "local",
                base_url=prov.resolved_base_url(),
                timeout=timeout,
            )
            resp = client.chat.completions.create(**body)
            raw = resp.model_dump() if hasattr(resp, "model_dump") else dict(resp)
            msg = raw["choices"][0]["message"]
            content = msg.get("content") or msg.get("reasoning_content") or ""
            return content, msg.get("tool_calls") or [], raw.get("usage") or {}, raw, {}
        except ImportError:
            pass

    req = urllib.request.Request(
        prov.chat_url(),
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {prov.key()}",
            "Content-Type": "application/json",
            "User-Agent": user_agent,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = json.loads(resp.read())
        headers = dict(resp.headers)
    if "error" in raw and raw["error"]:
        raise RuntimeError(str(raw["error"]))
    msg = raw["choices"][0]["message"]
    content = msg.get("content") or msg.get("reasoning_content") or ""
    return content, msg.get("tool_calls") or [], raw.get("usage") or {}, raw, headers
