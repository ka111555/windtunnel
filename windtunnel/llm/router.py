"""A multi-provider chat router that avoids rate-limit failures.

Each logical model (models.py) has one or more provider backends. For every
call the router picks an eligible backend, respecting a token/request budget
it tracks per backend from the providers' own advertised limits and from the
rate-limit headers they return. On a 429, 503, timeout, or 5xx it cools that
backend for a short while and fails over to the next one. Because the hot
models are each served by two or three providers, a call only fails when every
backend is simultaneously exhausted, which the pacing is designed to prevent.

Also supports direct `provider:model_id` specs (e.g. `groq:llama-3.3-70b-versatile`,
`gemini:gemini-2.5-flash`) and fails fast with an actionable error if no provider
credentials are configured for the requested model.

No key or header value that could carry a secret is ever logged; only the
request/token counts and the retry-after seconds are kept.
"""
from __future__ import annotations

import random
import threading
import time
import urllib.error
from dataclasses import dataclass, field

from .adapters import dispatch_dual_sdk
from .models import MODELS, Backend, LogicalModel
from .providers import PROVIDERS

USER_AGENT = "windtunnel/0.1 (+https://github.com/windtunnel)"


class RouterError(RuntimeError):
    """Raised when every backend for a model is unavailable."""


@dataclass
class _Window:
    """A 60-second sliding counter of requests and tokens for one backend."""

    events: list[tuple[float, int]] = field(default_factory=list)  # (ts, tokens)
    cooldown_until: float = 0.0

    def prune(self, now: float) -> None:
        cut = now - 60.0
        self.events = [(t, n) for (t, n) in self.events if t >= cut]

    def used(self, now: float) -> tuple[int, int]:
        self.prune(now)
        return len(self.events), sum(n for _, n in self.events)

    def record(self, tokens: int) -> None:
        self.events.append((time.time(), tokens))


@dataclass
class ChatResult:
    content: str
    tool_calls: list[dict]
    usage: dict
    backend: str            # "provider:model"
    raw: dict
    latency_s: float
    attempts: int


class LLMRouter:
    def __init__(self, *, est_tokens_per_call: int = 2000, max_attempts: int = 14):
        self._win: dict[str, _Window] = {}
        self._lock = threading.Lock()
        self._est = est_tokens_per_call
        self._max_attempts = max_attempts
        self.calls = 0
        self.failovers = 0

    # -- backend selection ------------------------------------------------
    def _key(self, b: Backend) -> str:
        return f"{b.provider}:{b.model}"

    def _resolve_logical(self, model: str) -> LogicalModel:
        if model in MODELS:
            return MODELS[model]
        if ":" in model:
            prov_name, raw_model = model.split(":", 1)
            if prov_name in PROVIDERS and raw_model:
                return LogicalModel(
                    name=model,
                    role="custom",
                    backends=[Backend(prov_name, raw_model, weight=1.0)],
                )
        known = ", ".join(sorted(MODELS))
        provs = ", ".join(sorted(PROVIDERS))
        raise RouterError(
            f"Unknown model {model!r}. Use a registered model ({known}) "
            f"or a direct '<provider>:<model_id>' spec ({provs})."
        )

    def _eligible(self, b: Backend, now: float) -> bool:
        if not PROVIDERS[b.provider].available():
            return False
        w = self._win.setdefault(self._key(b), _Window())
        if now < w.cooldown_until:
            return False
        reqs, toks = w.used(now)
        if b.rpm is not None and reqs + 1 > b.rpm:
            return False
        if b.tpm is not None and toks + self._est > b.tpm:
            return False
        return True

    def _order(self, model: LogicalModel, now: float) -> list[Backend]:
        ready = [b for b in model.backends if self._eligible(b, now)]
        # Weight-dominant order: a higher weight always sorts first, with a
        # small jitter only to break ties between equal weights.
        ready.sort(key=lambda b: -(b.weight + random.random() * 0.25))
        return ready

    def _soonest_ready(self, model: LogicalModel, now: float) -> float:
        waits = []
        for b in model.backends:
            if not PROVIDERS[b.provider].available():
                continue
            w = self._win.setdefault(self._key(b), _Window())
            waits.append(max(0.0, w.cooldown_until - now))
        return min(waits) if waits else 1.0

    # -- the call ---------------------------------------------------------
    def chat(
        self,
        model: str,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        timeout: float = 90.0,
    ) -> ChatResult:
        lm = self._resolve_logical(model)
        if not any(PROVIDERS[b.provider].available() for b in lm.backends):
            needed = sorted({
                PROVIDERS[b.provider].key_env
                + (f"+{PROVIDERS[b.provider].url_env}" if PROVIDERS[b.provider].url_env else "")
                for b in lm.backends
            })
            raise RouterError(
                f"{model}: no configured provider credentials. Set one of: {', '.join(needed)}"
            )

        attempts = 0
        waits_without_call = 0
        last_err: Exception | None = None
        t_start = time.time()

        while attempts < self._max_attempts:
            now = time.time()
            with self._lock:
                order = self._order(lm, now)
                if not order:
                    wait = min(5.0, self._soonest_ready(lm, now) + 0.1)
                # reserve nothing yet; record after response
            if not order:
                waits_without_call += 1
                if waits_without_call > self._max_attempts * 2:
                    raise RouterError(
                        f"{model}: all backends remained in cooldown/rate-limit window ({last_err})"
                    )
                time.sleep(wait)
                continue

            backend = order[0]
            key = self._key(backend)
            attempts += 1
            try:
                result = self._one_call(
                    backend, messages, tools, max_tokens, temperature, timeout
                )
            except _Retryable as e:
                last_err = e
                self.failovers += 1
                with self._lock:
                    w = self._win.setdefault(key, _Window())
                    w.cooldown_until = time.time() + e.cooldown
                time.sleep(min(2.0, e.cooldown * 0.25) + random.random() * 0.4)
                continue

            with self._lock:
                self._win.setdefault(key, _Window()).record(
                    result.usage.get("total_tokens") or self._est
                )
                self.calls += 1
            result.attempts = attempts
            result.latency_s = round(time.time() - t_start, 2)
            return result

        raise RouterError(f"{model}: no backend succeeded after {attempts} attempts ({last_err})")

    def _one_call(self, backend, messages, tools, max_tokens, temperature, timeout) -> ChatResult:
        prov = PROVIDERS[backend.provider]
        t0 = time.time()
        try:
            content, tool_calls, usage, payload, headers = dispatch_dual_sdk(
                prov,
                backend.model,
                messages,
                tools=tools,
                max_tokens=max_tokens,
                temperature=temperature,
                timeout=timeout,
                user_agent=USER_AGENT,
            )
            if headers:
                self._note_headers(backend, headers)
        except urllib.error.HTTPError as e:
            retry_after = _parse_retry_after(dict(e.headers))
            if e.code in (429, 500, 502, 503, 504):
                raise _Retryable(e.code, retry_after or _backoff(e.code))
            if e.code in (400, 422):
                raise _Retryable(e.code, 30.0)
            detail = e.read().decode(errors="replace")[:200]
            raise RouterError(f"{self._key(backend)} HTTP {e.code}: {detail}")
        except (urllib.error.URLError, TimeoutError) as e:
            raise _Retryable(0, 3.0) from e
        except RuntimeError as e:
            raise _Retryable(0, 3.0) from e

        return ChatResult(
            content=content,
            tool_calls=tool_calls,
            usage=usage,
            backend=self._key(backend),
            raw=payload,
            latency_s=round(time.time() - t0, 2),
            attempts=0,
        )

    def _note_headers(self, backend: Backend, headers: dict) -> None:
        # If a provider reports remaining tokens near zero, cool it proactively.
        rem = headers.get("x-ratelimit-remaining-tokens") or headers.get(
            "X-RateLimit-Remaining-Tokens"
        )
        if rem is not None:
            try:
                if int(float(rem)) < self._est:
                    reset = _parse_retry_after(headers) or 2.0
                    with self._lock:
                        self._win.setdefault(self._key(backend), _Window()).cooldown_until = (
                            time.time() + reset
                        )
            except ValueError:
                pass


class _Retryable(Exception):
    def __init__(self, code: int, cooldown: float):
        super().__init__(f"retryable {code}")
        self.code = code
        self.cooldown = cooldown


def _backoff(code: int) -> float:
    return {429: 7.0, 503: 4.0, 500: 3.0, 502: 3.0, 504: 3.0, 400: 30.0, 422: 30.0}.get(code, 2.0)


def _parse_retry_after(headers: dict) -> float | None:
    for k in ("retry-after", "Retry-After", "x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
        v = headers.get(k)
        if not v:
            continue
        v = str(v).strip()
        try:
            if v.endswith("ms"):
                return float(v[:-2]) / 1000.0
            if v.endswith("s") and not v.endswith("ms"):
                # groq gives e.g. "2.107s" or "1m26.4s"
                total, rest = 0.0, v
                if "m" in rest:
                    mins, rest = rest.split("m", 1)
                    total += float(mins) * 60
                total += float(rest.rstrip("s") or 0)
                return total
            return float(v)
        except ValueError:
            continue
    return None
