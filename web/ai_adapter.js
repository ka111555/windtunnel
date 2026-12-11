/**
 * Windtunnel Browser Dual-SDK Adapter (OpenAI-compatible + Claude/Anthropic-compatible)
 * Compatible with Vercel AI SDK (@ai-sdk/openai & @ai-sdk/anthropic) provider configuration shapes.
 * Zero backend — calls user-supplied HTTPS/localhost endpoints directly from browser memory.
 */

export const ANTHROPIC_VERSION = "2023-06-01";

export const PROVIDER_PRESETS = {
  nim: {
    label: "NVIDIA NIM",
    protocol: "openai",
    baseUrl: "https://integrate.api.nvidia.com/v1",
    model: "nvidia/nemotron-3.5-bolt-e4b",
    requiresKey: true,
  },
  openai_compat: {
    label: "OpenAI-Compatible",
    protocol: "openai",
    baseUrl: "https://api.openai.com/v1",
    model: "gpt-6-luna",
    requiresKey: true,
  },
  anthropic_compat: {
    label: "Claude / Anthropic-Compatible",
    protocol: "anthropic",
    baseUrl: "https://api.anthropic.com/v1",
    model: "claude-haiku-5-5",
    requiresKey: true,
  },
  groq: {
    label: "Groq",
    protocol: "openai",
    baseUrl: "https://api.groq.com/openai/v1",
    model: "llama-3.1-8b-instant",
    requiresKey: true,
  },
  gemini: {
    label: "Google Gemini",
    protocol: "openai",
    baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai",
    model: "gemini-3.5-flash-lite",
    requiresKey: true,
  },
  cloudflare: {
    label: "Cloudflare Workers AI",
    protocol: "openai",
    baseUrl: "https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/v1",
    model: "@cf/openai/gpt-oss-20b",
    requiresKey: true,
  },
  ollama: {
    label: "Local (Ollama / vLLM / LM Studio)",
    protocol: "openai",
    baseUrl: "http://localhost:11434/v1",
    model: "llama3.2:3b",
    requiresKey: false,
  },
};

export function isLocalBaseUrl(url) {
  return /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(\/|$)/i.test((url || "").trim());
}

export function normalizeBaseUrl(rawUrl, fallbackUrl = "https://api.openai.com/v1") {
  let base = (rawUrl || fallbackUrl || "").trim();
  if (!base) base = fallbackUrl;
  if (!/^https?:\/\//i.test(base)) {
    base = (base.startsWith("localhost") || base.startsWith("127.0.0.1"))
      ? `http://${base}`
      : `https://${base}`;
  }
  return base.replace(/\/+$/, "");
}

export function resolveEndpointUrl(cfg) {
  const preset = PROVIDER_PRESETS[cfg?.provider] || PROVIDER_PRESETS.openai_compat;
  let base = normalizeBaseUrl(cfg?.baseUrl, preset.baseUrl);
  if (cfg?.provider === "cloudflare") {
    const acc = (cfg?.accountId || "").trim();
    if (!acc) throw new Error("Cloudflare Workers AI requires your Cloudflare Account ID.");
    base = base.replace("{ACCOUNT_ID}", encodeURIComponent(acc));
  }
  const proto = cfg?.protocol || preset.protocol || "openai";
  if (proto === "anthropic") {
    if (base.endsWith("/messages")) return base;
    if (base.endsWith("/chat/completions")) return base.replace(/\/chat\/completions$/, "/messages");
    return `${base}/messages`;
  }
  if (base.endsWith("/chat/completions")) return base;
  if (base.endsWith("/messages")) return base.replace(/\/messages$/, "/chat/completions");
  return `${base}/chat/completions`;
}

/**
 * Strip <think>...</think> reasoning blocks and markdown code fences from model output.
 */
export function cleanModelText(raw) {
  let s = String(raw || "");
  s = s.replace(/<think>[\s\S]*?<\/think>/gi, "").trim();
  return s;
}

export function cleanCypherOutput(raw) {
  let s = cleanModelText(raw);
  const fenced = s.match(/```(?:cypher|opencypher|sql)?\s*([\s\S]*?)```/i);
  if (fenced) s = fenced[1].trim();
  s = s.replace(/^`+|`+$/g, "").trim();
  return s;
}

/**
 * Unified generateText() compatible with Vercel AI SDK ergonomics,
 * dispatching to either OpenAI-compatible (/chat/completions) or Claude/Anthropic-compatible (/messages).
 */
export async function generateTextDualSDK({ cfg, messages, maxTokens = 1024, temperature = 0.1 }) {
  const preset = PROVIDER_PRESETS[cfg?.provider] || PROVIDER_PRESETS.openai_compat;
  const protocol = cfg?.protocol || preset.protocol || "openai";
  const model = (cfg?.model || preset.model || "").trim();
  if (!model) throw new Error("Model ID is required.");

  const url = resolveEndpointUrl({ ...cfg, protocol });
  const apiKey = (cfg?.apiKey || "").trim();
  if (!apiKey && !isLocalBaseUrl(url) && preset.requiresKey !== false) {
    throw new Error("API key is required for this endpoint (or use a localhost URL).");
  }

  if (protocol === "anthropic") {
    const systemParts = [];
    const anthMsgs = [];
    for (const m of messages || []) {
      if (m.role === "system") {
        if (m.content) systemParts.push(String(m.content));
      } else {
        anthMsgs.push({
          role: m.role === "assistant" ? "assistant" : "user",
          content: String(m.content || ""),
        });
      }
    }
    const body = {
      model,
      max_tokens: maxTokens,
      temperature,
      messages: anthMsgs.length ? anthMsgs : [{ role: "user", content: "Hello" }],
    };
    if (systemParts.length) body.system = systemParts.join("\n\n");

    const headers = {
      "Content-Type": "application/json",
      "anthropic-version": ANTHROPIC_VERSION,
      "anthropic-dangerous-direct-browser-access": "true",
    };
    if (apiKey) headers["x-api-key"] = apiKey;

    let res;
    try {
      res = await fetch(url, { method: "POST", headers, body: JSON.stringify(body) });
    } catch (e) {
      throw new Error(`Network/CORS error calling ${url}: ${e.message}. Ensure the endpoint allows browser CORS or use a CORS-enabled proxy.`);
    }
    if (!res.ok) {
      const errTxt = await res.text().catch(() => "");
      throw new Error(`Anthropic-compat HTTP ${res.status} (${model}): ${errTxt.slice(0, 260)}`);
    }
    const data = await res.json();
    const text = cleanModelText(
      (data.content || [])
        .filter((b) => b && b.type === "text" && b.text)
        .map((b) => b.text)
        .join("\n")
    );
    return { text, usage: data.usage || {}, protocol, url, model };
  }

  // OpenAI-compatible protocol
  const headers = { "Content-Type": "application/json" };
  if (apiKey) headers.Authorization = `Bearer ${apiKey}`;

  const postOpenAI = async (useMaxCompletionTokens = false) => {
    const payload = { model, messages, temperature };
    if (useMaxCompletionTokens) {
      payload.max_completion_tokens = maxTokens;
    } else {
      payload.max_tokens = maxTokens;
    }
    let res;
    try {
      res = await fetch(url, { method: "POST", headers, body: JSON.stringify(payload) });
    } catch (e) {
      throw new Error(`Network/CORS error calling ${url}: ${e.message}. Check URL or CORS settings.`);
    }
    return res;
  };

  let res = await postOpenAI(false);
  if (!res.ok && res.status === 400) {
    const errTxt = await res.text().catch(() => "");
    // Newer OpenAI models (e.g. gpt-6-*, o-series) may require max_completion_tokens instead of max_tokens
    if (/max_completion_tokens|unsupported_parameter/i.test(errTxt)) {
      res = await postOpenAI(true);
      if (!res.ok) {
        const retryErr = await res.text().catch(() => "");
        throw new Error(`OpenAI-compat HTTP ${res.status} (${model}): ${retryErr.slice(0, 260)}`);
      }
    } else {
      throw new Error(`OpenAI-compat HTTP 400 (${model}): ${errTxt.slice(0, 260)}`);
    }
  } else if (!res.ok) {
    const errTxt = await res.text().catch(() => "");
    throw new Error(`OpenAI-compat HTTP ${res.status} (${model}): ${errTxt.slice(0, 260)}`);
  }

  const data = await res.json();
  const msg = data.choices?.[0]?.message || {};
  const rawText = msg.content || msg.reasoning_content || "";
  const text = cleanModelText(rawText);
  return { text, usage: data.usage || {}, protocol, url, model };
}
