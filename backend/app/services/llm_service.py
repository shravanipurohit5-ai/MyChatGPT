"""AI provider layer for MyChatGPT.

Providers (all keys stay on the backend, read from env at call time):
- ollama    : local Ollama server (OLLAMA_BASE_URL, OLLAMA_MODEL).
              llama3.2 tool-calling is verified; vision only on vision
              models (capability is checked, never assumed).
- cloudflare: Cloudflare Workers AI (existing behaviour, preserved).
              Tool-calling is NOT claimed for this model: tools are fed
              to it as context by the chat orchestrator instead.
- gemini    : Google Gemini REST API (GEMINI_API_KEY / GOOGLE_API_KEY,
              GEMINI_MODEL). No SDK dependency required.
- openai    : OpenAI REST API (OPENAI_API_KEY, OPENAI_MODEL).

Public entry points:
- generate_chat_response(...)  : async, returns LLMResult, supports a
  native tool loop when the model supports tools and a tool_executor
  (the MCP manager) is supplied.
- get_ai_response(...)         : legacy synchronous wrapper kept for
  existing callers (ai_agent). Returns a string; errors keep the
  historical "AI service error:" prefix those callers check for.
- resolve_provider(...)        : request > per-user default >
  AI_PROVIDER env > Cloudflare (if configured) > Ollama.
- get_available_providers()    : for GET /api/models; Ollama is probed
  (2s) so its model capabilities are reported honestly.
"""

import asyncio
import json
import logging
import os
from dataclasses import dataclass, field

import httpx
from dotenv import load_dotenv
from langdetect import DetectorFactory, detect
from langdetect.lang_detect_exception import LangDetectException

load_dotenv()

logger = logging.getLogger("mychatgpt.llm")

# Keep language detection consistent
DetectorFactory.seed = 0

SUPPORTED_LANGUAGES = {
    "en": "English",
    "mr": "Marathi",
    "hi": "Hindi",
    "gu": "Gujarati",
    "te": "Telugu",
    "ta": "Tamil",
}

KNOWN_PROVIDERS = ("ollama", "cloudflare", "gemini", "openai")
PROVIDER_LABELS = {
    "ollama": "Ollama (local)",
    "cloudflare": "Cloudflare Workers AI",
    "gemini": "Google Gemini",
    "openai": "OpenAI",
}

_DEFAULT_MODELS = {
    "ollama": "llama3.2:latest",
    "cloudflare": "@cf/google/gemma-4-26b-a4b-it",
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4o-mini",
}


def detect_language(message: str) -> str:
    """Automatically detect the user's language."""
    try:
        detected_code = detect(message)
        if detected_code in SUPPORTED_LANGUAGES:
            return SUPPORTED_LANGUAGES[detected_code]
        return "English"
    except Exception:
        return "English"


def language_instruction(message: str) -> str:
    language = detect_language(message or "")
    return (
        f"Respond in {language}. "
        f"Understand the user's message in {language}. "
        f"Keep your entire response in {language}, "
        "unless the user explicitly requests another language. "
        "Preserve the original meaning and use natural, clear language. "
        "If the user mixes languages, understand the complete message "
        "and respond naturally in the dominant language."
    )


# ---------------------------------------------------------------------------
# Configuration / resolution
# ---------------------------------------------------------------------------

def _env(name, default=None):
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


def ollama_base_url() -> str:
    return (_env("OLLAMA_BASE_URL", "http://127.0.0.1:11434") or "").rstrip("/")


def default_model_for(provider: str) -> str:
    env_names = {
        "ollama": "OLLAMA_MODEL",
        "cloudflare": "CLOUDFLARE_MODEL",
        "gemini": "GEMINI_MODEL",
        "openai": "OPENAI_MODEL",
    }
    return _env(env_names.get(provider), _DEFAULT_MODELS[provider])


def provider_configured(provider: str) -> bool:
    if provider == "ollama":
        # Always "configured" (default local URL); reachability is probed
        # separately by get_available_providers().
        return bool(ollama_base_url())
    if provider == "cloudflare":
        return bool(_env("CLOUDFLARE_ACCOUNT_ID") and _env("CLOUDFLARE_API_TOKEN"))
    if provider == "gemini":
        return bool(_env("GEMINI_API_KEY") or _env("GOOGLE_API_KEY"))
    if provider == "openai":
        return bool(_env("OPENAI_API_KEY"))
    return False


def supports_tools(provider: str, model: str) -> bool:
    if provider == "cloudflare":
        return False  # not verified for the configured model; never claim it
    if provider in ("gemini", "openai"):
        return True
    if provider == "ollama":
        name = (model or "").lower()
        # Observed via /api/tags: llama3.2 advertises tools, gemma does not.
        return "llama" in name or "qwen" in name or "mistral" in name
    return False


def supports_vision(provider: str, model: str) -> bool:
    if provider in ("cloudflare", "gemini", "openai"):
        return True
    if provider == "ollama":
        name = (model or "").lower()
        return "vision" in name or "llava" in name
    return False


@dataclass
class ResolvedProvider:
    provider: str
    model: str
    error: str | None = None
    http_status: int = 503

    @property
    def tools_supported(self):
        return supports_tools(self.provider, self.model)

    @property
    def vision_supported(self):
        return supports_vision(self.provider, self.model)


def resolve_provider(
    provider=None,
    model=None,
    default_provider=None,
    default_model=None,
) -> ResolvedProvider:
    explicit = (provider or "").strip().lower() or None
    user_default = (default_provider or "").strip().lower() or None
    env_default = (_env("AI_PROVIDER") or "").strip().lower() or None

    chosen = None
    chosen_from_user_default = False
    if explicit:
        if explicit not in KNOWN_PROVIDERS:
            return ResolvedProvider(
                provider=explicit,
                model=model or "",
                error=(
                    f"Unknown AI provider '{explicit}'. "
                    f"Known providers: {', '.join(KNOWN_PROVIDERS)}."
                ),
                http_status=400,
            )
        if not provider_configured(explicit):
            env_hint = {
                "cloudflare": "CLOUDFLARE_ACCOUNT_ID/CLOUDFLARE_API_TOKEN",
                "gemini": "GEMINI_API_KEY",
                "openai": "OPENAI_API_KEY",
                "ollama": "OLLAMA_BASE_URL",
            }[explicit]
            return ResolvedProvider(
                provider=explicit,
                model=model or default_model_for(explicit),
                error=f"The '{explicit}' AI provider is not configured on the server ({env_hint}).",
                http_status=503,
            )
        chosen = explicit
    elif user_default in KNOWN_PROVIDERS and provider_configured(user_default):
        chosen = user_default
        chosen_from_user_default = True
    elif env_default in KNOWN_PROVIDERS and provider_configured(env_default):
        chosen = env_default
    elif provider_configured("cloudflare"):
        chosen = "cloudflare"
    else:
        chosen = "ollama"

    chosen_model = (
        (model or "").strip()
        or (default_model if chosen_from_user_default else None)
        or default_model_for(chosen)
    )
    return ResolvedProvider(provider=chosen, model=chosen_model)


async def get_available_providers() -> list:
    """Provider/model list for the UI, with honest availability."""
    providers = []

    # Ollama: probe /api/tags (short timeout) for real model capabilities.
    ollama_models = []
    ollama_available = False
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{ollama_base_url()}/api/tags")
            if resp.status_code == 200:
                ollama_available = True
                for entry in resp.json().get("models", []) or []:
                    caps = entry.get("capabilities") or []
                    ollama_models.append(
                        {
                            "id": entry.get("name"),
                            "supports_tools": "tools" in caps,
                            "supports_vision": "vision" in caps or supports_vision("ollama", entry.get("name") or ""),
                        }
                    )
    except Exception:
        ollama_available = False
    providers.append(
        {
            "id": "ollama",
            "label": PROVIDER_LABELS["ollama"],
            "available": ollama_available,
            "models": ollama_models,
        }
    )

    for provider in ("cloudflare", "gemini", "openai"):
        configured = provider_configured(provider)
        providers.append(
            {
                "id": provider,
                "label": PROVIDER_LABELS[provider],
                "available": configured,
                "models": (
                    [
                        {
                            "id": default_model_for(provider),
                            "supports_tools": supports_tools(provider, default_model_for(provider)),
                            "supports_vision": supports_vision(provider, default_model_for(provider)),
                        }
                    ]
                    if configured
                    else []
                ),
            }
        )
    return providers


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------

@dataclass
class LLMResult:
    answer: str | None = None
    provider: str = ""
    model: str = ""
    error: str | None = None
    http_status: int = 503
    tool_calls: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Canonical messages -> provider payloads
# Canonical: {role: system|user|assistant|tool, content: str,
#             name?: tool name (tool role), tool_call_id?: str,
#             tool_calls?: [{id,name,arguments}] (assistant role),
#             image_data_url?: "data:<mime>;base64,..." (user role)}
# Tools (MCP format): [{name, description, input_schema}]
# ---------------------------------------------------------------------------

def _tool_fields(tool):
    if isinstance(tool, dict):
        return (
            tool.get("name", ""),
            tool.get("description", ""),
            tool.get("input_schema") or tool.get("inputSchema") or {},
        )
    return (
        getattr(tool, "name", ""),
        getattr(tool, "description", ""),
        getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", {}) or {},
    )


def _clean_schema(schema: dict) -> dict:
    cleaned = {
        k: v for k, v in dict(schema or {}).items() if k not in ("$schema",)
    }
    return cleaned or {"type": "object", "properties": {}}


def _split_data_url(data_url: str):
    header, _, data = (data_url or "").partition(",")
    mime = header[5:].split(";")[0] if header.startswith("data:") else "image/jpeg"
    return mime, data


def _ollama_payload(resolved, messages, tools):
    out = []
    for msg in messages:
        entry = {"role": msg["role"], "content": msg.get("content") or ""}
        if msg.get("name") and msg["role"] == "tool":
            entry["name"] = msg["name"]
        if msg.get("image_data_url"):
            _mime, b64 = _split_data_url(msg["image_data_url"])
            entry["images"] = [b64]
        if msg.get("tool_calls"):
            entry["tool_calls"] = [
                {
                    "function": {
                        "name": call["name"],
                        "arguments": call.get("arguments") or {},
                    }
                }
                for call in msg["tool_calls"]
            ]
        out.append(entry)
    payload = {"model": resolved.model, "messages": out, "stream": False}
    if tools:
        payload["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": _clean_schema(schema),
                },
            }
            for name, description, schema in (_tool_fields(t) for t in tools)
        ]
    return payload


def _openai_payload(resolved, messages, tools):
    out = []
    for msg in messages:
        role = msg["role"]
        if role == "tool":
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": msg.get("tool_call_id") or msg.get("name") or "tool",
                    "content": msg.get("content") or "",
                }
            )
            continue
        entry = {"role": role}
        if msg.get("tool_calls"):
            entry["content"] = msg.get("content") or ""
            entry["tool_calls"] = [
                {
                    "id": call.get("id") or call["name"],
                    "type": "function",
                    "function": {
                        "name": call["name"],
                        "arguments": json.dumps(call.get("arguments") or {}),
                    },
                }
                for call in msg["tool_calls"]
            ]
        elif msg.get("image_data_url"):
            entry["content"] = [
                {"type": "text", "text": msg.get("content") or ""},
                {
                    "type": "image_url",
                    "image_url": {"url": msg["image_data_url"], "detail": "high"},
                },
            ]
        else:
            entry["content"] = msg.get("content") or ""
        out.append(entry)
    payload = {"model": resolved.model, "messages": out, "temperature": 0.7}
    if tools:
        payload["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": _clean_schema(schema),
                },
            }
            for name, description, schema in (_tool_fields(t) for t in tools)
        ]
    return payload


def _cloudflare_payload(resolved, messages):
    out = []
    for msg in messages:
        role = msg["role"]
        if role == "tool":
            out.append(
                {
                    "role": "user",
                    "content": f"[Tool result for {msg.get('name', 'tool')}]\n{msg.get('content') or ''}",
                }
            )
            continue
        if msg.get("image_data_url"):
            content = [
                {"type": "text", "text": msg.get("content") or ""},
                {
                    "type": "image_url",
                    "image_url": {"url": msg["image_data_url"], "detail": "high"},
                },
            ]
            out.append({"role": role, "content": content})
        else:
            out.append({"role": role, "content": msg.get("content") or ""})
    return {"messages": out, "temperature": 0.7}


def _gemini_payload(resolved, messages, tools):
    contents = []
    system_texts = []
    for msg in messages:
        role = msg["role"]
        if role == "system":
            if msg.get("content"):
                system_texts.append(msg["content"])
            continue
        if role == "tool":
            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": msg.get("name") or "tool",
                                "response": {"result": msg.get("content") or ""},
                            }
                        }
                    ],
                }
            )
            continue
        parts = []
        if msg.get("tool_calls"):
            for call in msg["tool_calls"]:
                parts.append(
                    {
                        "functionCall": {
                            "name": call["name"],
                            "args": call.get("arguments") or {},
                        }
                    }
                )
        else:
            parts.append({"text": msg.get("content") or ""})
        if msg.get("image_data_url"):
            mime, b64 = _split_data_url(msg["image_data_url"])
            parts.append({"inline_data": {"mime_type": mime, "data": b64}})
        contents.append(
            {"role": "model" if role == "assistant" else "user", "parts": parts}
        )
    payload = {
        "contents": contents,
        "generationConfig": {"temperature": 0.7},
    }
    if system_texts:
        payload["system_instruction"] = {
            "parts": [{"text": "\n\n".join(system_texts)}]
        }
    if tools:
        payload["tools"] = [
            {
                "functionDeclarations": [
                    {
                        "name": name,
                        "description": description,
                        "parameters": _clean_schema(schema),
                    }
                    for name, description, schema in (_tool_fields(t) for t in tools)
                ]
            }
        ]
    return payload


# ---------------------------------------------------------------------------
# Single provider calls (one round; tool loop lives in generate_reply)
# ---------------------------------------------------------------------------

def _timeout() -> float:
    try:
        return float(_env("LLM_TIMEOUT_SECONDS", "90"))
    except (TypeError, ValueError):
        return 90.0


async def _call_once(resolved, messages, tools):
    """Returns (answer|None, tool_calls, error|None)."""
    provider = resolved.provider
    try:
        async with httpx.AsyncClient(timeout=_timeout()) as client:
            if provider == "ollama":
                resp = await client.post(
                    f"{ollama_base_url()}/api/chat",
                    json=_ollama_payload(resolved, messages, tools),
                )
                if resp.status_code >= 400:
                    return None, [], f"Ollama HTTP {resp.status_code}."
                message = (resp.json() or {}).get("message") or {}
                calls = []
                for call in message.get("tool_calls") or []:
                    fn = call.get("function") or {}
                    calls.append(
                        {
                            "id": call.get("id") or fn.get("name") or "tool",
                            "name": fn.get("name") or "",
                            "arguments": fn.get("arguments") or {},
                        }
                    )
                return message.get("content"), calls, None

            if provider == "openai":
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    json=_openai_payload(resolved, messages, tools),
                    headers={
                        "Authorization": f"Bearer {_env('OPENAI_API_KEY')}",
                        "Content-Type": "application/json",
                    },
                )
                if resp.status_code >= 400:
                    return None, [], f"OpenAI HTTP {resp.status_code}."
                choices = (resp.json() or {}).get("choices") or []
                message = (choices[0].get("message") or {}) if choices else {}
                calls = []
                for call in message.get("tool_calls") or []:
                    fn = call.get("function") or {}
                    raw_args = fn.get("arguments") or {}
                    if isinstance(raw_args, str):
                        try:
                            raw_args = json.loads(raw_args) if raw_args else {}
                        except (ValueError, TypeError):
                            raw_args = {}
                    calls.append(
                        {
                            "id": call.get("id") or fn.get("name") or "tool",
                            "name": fn.get("name") or "",
                            "arguments": raw_args,
                        }
                    )
                return message.get("content"), calls, None

            if provider == "gemini":
                api_key = _env("GEMINI_API_KEY") or _env("GOOGLE_API_KEY")
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{resolved.model}:generateContent"
                )
                resp = await client.post(
                    url,
                    json=_gemini_payload(resolved, messages, tools),
                    headers={
                        "x-goog-api-key": api_key or "",
                        "Content-Type": "application/json",
                    },
                )
                if resp.status_code >= 400:
                    return None, [], f"Gemini HTTP {resp.status_code}."
                candidates = (resp.json() or {}).get("candidates") or []
                parts = []
                if candidates:
                    parts = (candidates[0].get("content") or {}).get("parts") or []
                texts = []
                calls = []
                for part in parts:
                    if "text" in part:
                        texts.append(part["text"])
                    fn_call = part.get("functionCall") or {}
                    if fn_call.get("name"):
                        calls.append(
                            {
                                "id": fn_call.get("name"),
                                "name": fn_call["name"],
                                "arguments": fn_call.get("args") or {},
                            }
                        )
                return "".join(texts) or None, calls, None

            if provider == "cloudflare":
                account_id = _env("CLOUDFLARE_ACCOUNT_ID")
                url = (
                    "https://api.cloudflare.com/client/v4/accounts/"
                    f"{account_id}/ai/run/{resolved.model}"
                )
                resp = await client.post(
                    url,
                    json=_cloudflare_payload(resolved, messages),
                    headers={
                        "Authorization": f"Bearer {_env('CLOUDFLARE_API_TOKEN')}",
                        "Content-Type": "application/json",
                    },
                )
                if resp.status_code >= 400:
                    logger.warning(
                        "Cloudflare HTTP %s: %s", resp.status_code, resp.text[:500]
                    )
                    return None, [], f"Cloudflare HTTP {resp.status_code}."
                data = resp.json() or {}
                if not data.get("success"):
                    return None, [], "Cloudflare inference failed."
                result = data.get("result") or {}
                answer = result.get("response") if isinstance(result, dict) else None
                if not answer and isinstance(result, dict):
                    choices = result.get("choices") or []
                    if choices:
                        answer = choices[0].get("message", {}).get("content")
                return (str(answer) if answer else None), [], None

    except httpx.TimeoutException:
        return None, [], f"{provider} request timed out."
    except httpx.HTTPError as exc:
        logger.warning("%s connection error: %s", provider, exc)
        return None, [], f"Could not connect to {provider}."
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        logger.warning("%s invalid response: %s", provider, exc)
        return None, [], f"Invalid response from {provider}."

    return None, [], f"Unknown AI provider '{provider}'."


# ---------------------------------------------------------------------------
# Orchestrated generation (native tool loop when supported)
# ---------------------------------------------------------------------------

async def generate_reply(
    messages,
    provider=None,
    model=None,
    default_provider=None,
    default_model=None,
    tools=None,
    tool_executor=None,
) -> LLMResult:
    resolved = resolve_provider(provider, model, default_provider, default_model)
    if resolved.error:
        return LLMResult(
            provider=resolved.provider,
            model=resolved.model,
            error=resolved.error,
            http_status=resolved.http_status,
        )

    has_image = any(m.get("image_data_url") for m in messages)
    if has_image and not resolved.vision_supported:
        return LLMResult(
            provider=resolved.provider,
            model=resolved.model,
            error=(
                f"The selected model '{resolved.model}' does not support "
                "image input. Please choose a vision-capable model."
            ),
            http_status=400,
        )

    offer_tools = tools if (tools and tool_executor and resolved.tools_supported) else None
    executed = []
    working = list(messages)

    for round_index in range(4):
        use_tools = offer_tools if round_index < 3 else None
        answer, calls, error = await _call_once(resolved, working, use_tools)
        if error:
            return LLMResult(
                provider=resolved.provider,
                model=resolved.model,
                error=error,
                tool_calls=executed,
            )
        if calls and use_tools:
            working.append(
                {
                    "role": "assistant",
                    "content": answer or "",
                    "tool_calls": calls,
                }
            )
            for call in calls:
                result_text, ok = await tool_executor(call["name"], call.get("arguments") or {})
                executed.append(
                    {
                        "name": call["name"],
                        "arguments": call.get("arguments") or {},
                        "success": bool(ok),
                        "result_preview": (result_text or "")[:300],
                    }
                )
                working.append(
                    {
                        "role": "tool",
                        "name": call["name"],
                        "tool_call_id": call.get("id"),
                        "content": result_text or "",
                    }
                )
            continue
        if calls and not use_tools:
            return LLMResult(
                provider=resolved.provider,
                model=resolved.model,
                error="The selected model requested a tool but tool-calling could not be completed.",
                tool_calls=executed,
            )
        if not answer or not str(answer).strip():
            return LLMResult(
                provider=resolved.provider,
                model=resolved.model,
                error="Empty AI response.",
                tool_calls=executed,
            )
        return LLMResult(
            answer=str(answer),
            provider=resolved.provider,
            model=resolved.model,
            tool_calls=executed,
        )

    return LLMResult(
        provider=resolved.provider,
        model=resolved.model,
        error="The AI used too many tool steps without finishing.",
        tool_calls=executed,
    )


async def generate_chat_response(
    message,
    image_data_url=None,
    system_prompt=None,
    history=None,
    provider=None,
    model=None,
    default_provider=None,
    default_model=None,
    tools=None,
    tool_executor=None,
) -> LLMResult:
    system_parts = []
    if system_prompt:
        system_parts.append(system_prompt)
    system_parts.append(language_instruction(message or ""))

    messages = [{"role": "system", "content": "\n\n".join(system_parts)}]
    for item in history or []:
        role = item.get("role") if isinstance(item, dict) else getattr(item, "role", None)
        content = item.get("content") if isinstance(item, dict) else getattr(item, "content", None)
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    user_message = {"role": "user", "content": message or ""}
    if image_data_url:
        user_message["image_data_url"] = image_data_url
    messages.append(user_message)

    return await generate_reply(
        messages,
        provider=provider,
        model=model,
        default_provider=default_provider,
        default_model=default_model,
        tools=tools,
        tool_executor=tool_executor,
    )


def get_ai_response(
    message: str,
    image_data_url: str = None,
    system_prompt: str = None,
    history=None,
    provider=None,
    model=None,
) -> str:
    """Legacy synchronous wrapper (no tool-calling), preserved for
    existing callers such as ai_agent. Errors keep the historical
    "AI service error:" prefix."""
    try:
        result = asyncio.run(
            generate_chat_response(
                message,
                image_data_url=image_data_url,
                system_prompt=system_prompt,
                history=history,
                provider=provider,
                model=model,
            )
        )
    except RuntimeError:
        # Called from inside a running event loop: sync callers must not
        # do this (asyncio.run cannot nest). Async callers should await
        # generate_chat_response instead.
        return "AI service error: synchronous AI call inside an event loop."
    if result.error:
        return f"AI service error: {result.error}"
    return result.answer or "AI service error: Empty AI response."
