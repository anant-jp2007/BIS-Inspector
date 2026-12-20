"""Normalize LLM provider names and OpenAI-compatible endpoints."""


def _clean_llm_base_url(url: str) -> str:
    """Strip any endpoint suffix so '/chat/completions' is appended exactly once."""
    url = (url or "").strip().rstrip("/")
    suffixes = ("/chat/completions", "/completions", "/responses")
    changed = True
    while changed:
        changed = False
        for suffix in suffixes:
            if url.lower().endswith(suffix):
                url = url[: -len(suffix)].rstrip("/")
                changed = True
    return url


def _chat_endpoint(base_url: str) -> str:
    return _clean_llm_base_url(base_url) + "/chat/completions"


def _detect_provider(key: str, base: str = "") -> tuple[str, str]:
    k, b = (key or "").strip(), (base or "").lower()
    if k.startswith("gsk_") or "groq.com" in b:
        return "groq", "https://api.groq.com/openai/v1"
    if k.startswith("xai-") or "api.x.ai" in b:
        return "xai", "https://api.x.ai/v1"
    if k.startswith("sk-or-") or "openrouter.ai" in b:
        return "openrouter", "https://openrouter.ai/api/v1"
    return "openai-compatible", _clean_llm_base_url(base) or "https://api.openai.com/v1"
