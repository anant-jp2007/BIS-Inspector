"""Client calls and provider fallback for the language model."""

from typing import Any
import httpx

if "." in __package__:
    from ..llm.providers import _chat_endpoint, _detect_provider
    from ..runtime import log, settings
else:
    from llm.providers import _chat_endpoint, _detect_provider
    from runtime import log, settings


def _llm_candidates() -> list[tuple[str, str, str, str]]:
    """(provider, key, base_url, model) in preference order, deduplicated by key."""
    raw = [
        (settings.OPENROUTER_API_KEY, settings.OPENROUTER_MODEL or settings.LLM_MODEL, "openrouter.ai"),
        (settings.XAI_API_KEY, settings.XAI_MODEL, "api.x.ai"),
        (settings.OPENAI_API_KEY, settings.LLM_MODEL, settings.OPENAI_BASE_URL),
    ]
    out, seen = [], set()
    for key, model, base_hint in raw:
        key = (key or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        provider, base = _detect_provider(key, base_hint)
        if provider == "xai" and not model.startswith("grok"):
            model = settings.XAI_MODEL
        out.append((provider, key, base, model))
    pref = settings.LLM_PROVIDER.lower().strip()
    if pref != "auto":
        out.sort(key=lambda c: 0 if c[0] == pref else 1)
    return out


def _call_llm(messages: list[dict], max_tokens: int = 1800, timeout: int = 90, json_mode: bool = False):
    last_error = None
    for provider, key, base_url, model in _llm_candidates():
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        if provider == "openrouter":
            headers["HTTP-Referer"] = "http://localhost:3000"
            headers["X-Title"] = "BIS Inspector"
        body: dict[str, Any] = {"model": model, "messages": messages, "temperature": 0.15, "max_tokens": max_tokens}
        if provider == "groq" and "gpt-oss" in model:
            body["reasoning_effort"] = "low"
        if json_mode and provider in {"groq", "openai-compatible", "openrouter"}:
            body["response_format"] = {"type": "json_object"}
        endpoint = _chat_endpoint(base_url)
        try:
            with httpx.Client(timeout=timeout) as client:
                log.info("LLM request provider=%s model=%s endpoint=%s", provider, model, endpoint)
                response = client.post(endpoint, headers=headers, json=body)
                if response.status_code == 400 and "response_format" in body:
                    body.pop("response_format")
                    response = client.post(endpoint, headers=headers, json=body)
            if response.status_code == 200:
                return response, provider, model
            last_error = f"{provider} {response.status_code}: {response.text[:250]}"
            log.warning("LLM error %s", last_error)
        except Exception as exc:
            last_error = f"{provider}: {exc}"
            log.warning("LLM error %s", last_error)
    raise RuntimeError(last_error or "No LLM API key configured")


def _llm_text(response) -> str:
    return (response.json()["choices"][0]["message"].get("content") or "").strip()


def _llm_available() -> bool:
    return bool(_llm_candidates())
