"""Optional tone polish. Missing keys and provider errors keep the deterministic draft."""

from __future__ import annotations

import logging
import os

import httpx

logger = logging.getLogger("support_agent")

_SYSTEM = (
    "You tighten the tone of a customer-service draft. Do not add facts, "
    "numbers, order ids, prices, or promises that are not already in the draft. "
    "If the draft refuses, defers, or says it cannot do something, keep that. "
    "Keep the sentence that says the draft has not been sent. "
    "Return only the revised draft."
)


def llm_configured() -> bool:
    return bool(os.environ.get("OPENAI_API_KEY", "").strip())


def _llm_allowed() -> bool:
    raw = os.environ.get("AGENT_ENABLE_LLM", "true").strip().lower()
    return raw in {"1", "true", "yes", "on"}


async def maybe_polish(reply: str, *, enabled: bool) -> tuple[str, bool]:
    if not enabled:
        return reply, False
    if not _llm_allowed():
        logger.info("polish_fallback reason=disabled")
        return reply, False
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        logger.info("polish_fallback reason=missing_openai_api_key")
        return reply, False

    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    payload = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": reply},
        ],
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
            text = str(data["choices"][0]["message"]["content"]).strip()
    except Exception:
        logger.warning("polish_fallback reason=provider_error")
        return reply, False

    if not text or len(text) < 20 or len(text) > 4000:
        logger.info("polish_fallback reason=empty_or_oversized")
        return reply, False
    if "has not been sent" not in text.lower():
        logger.info("polish_fallback reason=dropped_unsent_notice")
        return reply, False
    if "cannot" in reply.lower() and "cannot" not in text.lower():
        logger.info("polish_fallback reason=dropped_refusal")
        return reply, False
    return text, True
