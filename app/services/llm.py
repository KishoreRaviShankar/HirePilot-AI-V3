import json
import re
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
import time
import logging

import httpx
try:
    from google import genai
    from google.genai import types
except ImportError:  # Keep non-AI features usable until dependencies are installed.
    genai = None
    types = None

from app.config import settings

logger = logging.getLogger("hirepilot.llm")


class LLMError(RuntimeError):
    pass


class LLMNotConfigured(LLMError):
    pass


ROLE_PROVIDERS = {
    "extract": settings.llm_extract_provider.lower(),
    "reason": settings.llm_reason_provider.lower(),
    "write": settings.llm_write_provider.lower(),
    "resume": settings.llm_resume_provider.lower(),
    "cover_letter": settings.llm_cover_letter_provider.lower(),
    "interview": settings.llm_interview_provider.lower(),
    "career": settings.llm_career_provider.lower(),
}
GEMINI_MODELS = {
    "extract": settings.gemini_model_fast,
    "reason": settings.gemini_model_reasoning,
    "write": settings.gemini_model_writing,
    "resume": settings.gemini_model_resume,
    "cover_letter": settings.gemini_model_cover_letter,
    "interview": settings.gemini_model_interview,
    "career": settings.gemini_model_career,
}
GROQ_MODELS = {
    "extract": settings.groq_model_fast,
    "reason": settings.groq_model_reasoning,
    "write": settings.groq_model_writing,
    "resume": settings.groq_model_resume,
    "cover_letter": settings.groq_model_cover_letter,
    "interview": settings.groq_model_interview,
    "career": settings.groq_model_career,
}


def _gemini_call(model: str, prompt: str, schema: dict | None) -> str:
    if not settings.gemini_api_key:
        raise LLMNotConfigured("GEMINI_API_KEY is missing. Add it to .env.")
    if genai is None or types is None:
        raise LLMError("Google GenAI SDK is not installed. Run: pip install -r requirements.txt")
    config = {"temperature": 0.15}
    if schema:
        # Gemini Developer API JSON mode supports MIME type here, but rejects
        # some JSON Schema keywords (notably additionalProperties). The schema
        # is included in the prompt by generate_object and parsed/validated
        # locally instead of sending an unsupported response_schema parameter.
        config.update(response_mime_type="application/json")
    with genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=settings.request_timeout_seconds * 1000),
    ) as client:
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(**config),
        )
    if not response.text:
        raise LLMError("Gemini returned an empty response.")
    return response.text


def _groq_call(model: str, prompt: str, schema: dict | None) -> str:
    if not settings.groq_api_key:
        raise LLMNotConfigured("GROQ_API_KEY is missing. Add it to .env.")
    # Groq's OpenAI-compatible Chat Completions endpoint. JSON mode is used
    # for structured tasks; Pydantic validation remains the final guardrail.
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a careful career assistant. Follow the user's task. "
                    "When JSON is requested, return one valid JSON object only."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.15,
    }
    if schema:
        payload["response_format"] = {"type": "json_object"}
    try:
        response = httpx.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.groq_api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=settings.request_timeout_seconds,
        )
        response.raise_for_status()
        body = response.json()
        content = body["choices"][0]["message"]["content"]
        if not content:
            raise LLMError("Groq returned an empty response.")
        return content
    except httpx.HTTPStatusError as exc:
        try:
            code = exc.response.json().get("error", {}).get("code", "")
        except (ValueError, AttributeError):
            code = ""
        safe_code = code if code in {"json_validate_failed", "model_not_found", "rate_limit_exceeded"} else ""
        raise LLMError(f"Groq HTTP {exc.response.status_code} {safe_code}") from None
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise LLMError(f"Groq request failed: {exc}") from exc


def _call(provider: str, model: str, prompt: str, schema: dict | None) -> str:
    if provider == "gemini":
        return _gemini_call(model, prompt, schema)
    if provider == "groq":
        return _groq_call(model, prompt, schema)
    if provider == "ollama":
        try:
            response = httpx.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                json={
                    "model": settings.ollama_model,
                    "stream": False,
                    "format": schema or "json",
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=180,
            )
            response.raise_for_status()
            return response.json()["message"]["content"]
        except Exception as exc:
            raise LLMError(f"Local Ollama request failed: {exc}") from exc
    raise LLMError(
        f"Unknown LLM provider '{provider}'. Use 'gemini', 'groq', or 'ollama'."
    )


def _provider_model(provider: str, role: str) -> str:
    if provider == "gemini":
        return GEMINI_MODELS.get(role, settings.gemini_model_reasoning)
    if provider == "groq":
        return GROQ_MODELS.get(role, settings.groq_model_reasoning)
    return settings.ollama_model


COOLDOWN = {}


def error_kind(exc):
    msg = str(exc).lower()
    for tokens, label in [(("json_validate_failed", "incompatible json"), "invalid JSON"), (("429", "quota", "resource_exhausted"), "rate limit or quota"), (("503", "504", "500", "502", "timeout", "timed out", "unavailable", "deadline", "connection"), "temporarily unavailable"), (("401", "403", "api_key_invalid"), "authentication or access denied"), (("404", "model_not_found"), "model unavailable"), (("missing", "not installed"), "not configured"), (("400",), "invalid request")]:
        if any(t in msg for t in tokens):
            return label
    return "request failed"


def parse_object(raw, schema):
    try:
        raw = raw.strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I)
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError()
        Draft202012Validator(schema).validate(result)
        return result
    except (ValueError, ValidationError, TypeError, AttributeError):
        raise LLMError("incompatible JSON") from None


def generate(role: str, prompt: str, schema: dict | None = None) -> str:
    primary = ROLE_PROVIDERS.get(role, settings.llm_reason_provider.lower())
    fallback = settings.llm_fallback_provider.lower()
    if fallback == primary:
        fallback = "groq" if primary == "gemini" else "gemini"
    providers = [primary] if primary == "ollama" else list(dict.fromkeys([primary, fallback]))
    errors = []
    for provider in providers:
        if not provider:
            continue
        if COOLDOWN.get(provider, 0) > time.monotonic():
            errors.append(f"{provider}: temporary cooldown")
            continue
        alt = settings.gemini_fallback_model if provider == "gemini" else settings.groq_fallback_model if provider == "groq" else settings.ollama_model
        models = list(dict.fromkeys([_provider_model(provider, role), alt]))
        for model in models:
            stop_provider = False
            for attempt in range(2):
                try:
                    raw = _call(provider, model, prompt if attempt == 0 else prompt + "\nReturn only one valid JSON object. Use empty values for unknown facts.", schema if attempt == 0 else None)
                    if schema:
                        parse_object(raw, schema)
                    return raw
                except Exception as exc:
                    kind = error_kind(exc)
                    errors.append(f"{provider}/{model}: {kind}")
                    logger.warning("LLM failure provider=%s role=%s category=%s", provider, role, kind)
                    if kind in {"temporarily unavailable", "rate limit or quota"}:
                        COOLDOWN[provider] = time.monotonic() + 30
                        stop_provider = True
                    elif kind in {"authentication or access denied", "not configured"}:
                        stop_provider = True
                    if stop_provider or kind != "invalid JSON" or not schema:
                        break
            if stop_provider:
                break
    raise LLMError("AI providers unavailable: " + "; ".join(dict.fromkeys(errors)))


def generate_object(role: str, prompt: str, schema: dict) -> dict:
    instruction = "\n\nReturn exactly one JSON object matching this schema, without markdown: " + json.dumps(schema, ensure_ascii=False)
    return parse_object(generate(role, prompt + instruction, schema), schema)


def test_provider(provider):
    model = _provider_model(provider, "extract")
    try:
        schema = {"type": "object", "properties": {"ok": {"const": True}}, "required": ["ok"]}
        parse_object(_call(provider, model, 'Return JSON {"ok":true}', schema), schema)
        COOLDOWN.pop(provider, None)
        return {"ok": True, "model": model, "message": "Connection and JSON test passed"}
    except Exception as exc:
        return {"ok": False, "model": model, "message": error_kind(exc)}
