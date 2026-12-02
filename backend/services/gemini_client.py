"""Minimal, defensive client for the Gemini REST API (generateContent).

* The API key is read from the environment, sent ONLY in the `x-goog-api-key` header (never in a URL),
  and never logged. It never reaches the browser: the frontend only talks to our own /insights endpoint.
* Structured JSON is requested using the shape documented by Google today (`generationConfig.responseFormat`).
  If the API answers HTTP 400 the client steps down to the older `responseMimeType` shape and finally to
  prompt-only JSON, so a Google-side API change degrades gracefully instead of breaking the feature.
* Every failure is mapped to a GeminiError with a `kind` and a message that is safe to show to end users.
"""
import json
import logging
import re

import httpx

from config import settings

logger = logging.getLogger("campusbite.gemini")


class GeminiError(Exception):
    """`kind`: not_configured | timeout | rate_limited | auth | model_not_found | server | bad_request | blocked | invalid_response"""

    MESSAGES = {
        "not_configured": "AI insights aren't configured on this server.",
        "timeout": "The AI service took too long to respond.",
        "rate_limited": "The AI service is busy right now.",
        "auth": "The AI service is not available right now.",  # deliberately vague: the details are for operators (see logs)
        "model_not_found": "The AI service is not available right now.",
        "server": "The AI service is having problems right now.",
        "bad_request": "The AI service is not available right now.",
        "blocked": "The AI service declined to answer.",
        "invalid_response": "The AI service returned an answer we couldn't use.",
    }

    def __init__(self, kind: str, detail: str = "", retry_after: int | None = None):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail
        self.retry_after = retry_after

    @property
    def user_message(self) -> str:
        return self.MESSAGES.get(self.kind, "The AI service is not available right now.")


_STYLES = ("response_format", "mime_type", "plain")
_BLOCK_REASONS = {"SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "IMAGE_SAFETY"}


def _generation_config(style: str, schema: dict) -> dict:
    cfg: dict = {"temperature": 0.4, "maxOutputTokens": settings.GEMINI_MAX_OUTPUT_TOKENS}
    if style == "response_format":
        cfg["responseFormat"] = {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}}
    elif style == "mime_type":
        cfg["responseMimeType"] = "application/json"
        cfg["responseJsonSchema"] = schema
    return cfg


def _build_body(style: str, system: str, user_text: str, schema: dict) -> dict:
    if style == "plain":  # prompt-only JSON: everything in one user message, schema spelled out
        text = f"{system}\n\nReturn ONLY a JSON object matching this JSON Schema:\n{json.dumps(schema)}\n\nDATA:\n{user_text}"
        return {"contents": [{"role": "user", "parts": [{"text": text}]}], "generationConfig": _generation_config(style, schema)}
    return {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": _generation_config(style, schema),
    }


def _error_text(resp: httpx.Response) -> str:
    try:
        return str(resp.json().get("error", {}).get("message", ""))[:300]
    except Exception:
        return resp.text[:300]


def _extract_json(resp: httpx.Response) -> dict:
    try:
        data = resp.json()
    except ValueError:
        raise GeminiError("invalid_response", "response was not JSON")
    if (data.get("promptFeedback") or {}).get("blockReason"):
        raise GeminiError("blocked", f"prompt blocked: {data['promptFeedback']['blockReason']}")
    candidates = data.get("candidates") or []
    if not candidates:
        raise GeminiError("invalid_response", "no candidates")
    cand = candidates[0]
    finish = cand.get("finishReason")
    if finish in _BLOCK_REASONS:
        raise GeminiError("blocked", f"finishReason={finish}")
    if finish == "MAX_TOKENS":
        raise GeminiError("invalid_response", "output truncated (MAX_TOKENS)")
    parts = (cand.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought"))
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip())
    if not text:
        raise GeminiError("invalid_response", "empty text")
    try:
        parsed = json.loads(text)
    except ValueError:
        raise GeminiError("invalid_response", "text was not valid JSON")
    if not isinstance(parsed, dict):
        raise GeminiError("invalid_response", "JSON was not an object")
    return parsed


def _call_model(client: httpx.Client, model: str, system: str, user_text: str, schema: dict) -> dict:
    url = f"{settings.GEMINI_API_BASE_URL.rstrip('/')}/v1beta/models/{model}:generateContent"
    headers = {"x-goog-api-key": settings.GEMINI_API_KEY.get_secret_value().strip(), "Content-Type": "application/json"}
    last_400 = ""
    for style in _STYLES:
        try:
            resp = client.post(url, headers=headers, json=_build_body(style, system, user_text, schema))
        except httpx.TimeoutException:
            raise GeminiError("timeout", f"model {model}")
        except httpx.TransportError as e:
            raise GeminiError("server", f"network error {type(e).__name__}")
        status = resp.status_code
        if status == 200:
            return _extract_json(resp)
        if status == 400:  # maybe this request *style* is unsupported: try the next one
            last_400 = _error_text(resp)
            logger.warning("Gemini rejected request style '%s' for model %s (HTTP 400: %s)", style, model, last_400)
            continue
        if status in (401, 403):
            logger.error("Gemini rejected the API key/permissions (HTTP %s): %s", status, _error_text(resp))
            raise GeminiError("auth", f"HTTP {status}")
        if status == 404:
            raise GeminiError("model_not_found", f"model {model}")
        if status == 429:
            try:
                retry = int(float(resp.headers.get("retry-after", "")))
            except ValueError:
                retry = None
            raise GeminiError("rate_limited", f"model {model}", retry_after=retry)
        if status >= 500:
            raise GeminiError("server", f"HTTP {status}")
        raise GeminiError("bad_request", f"HTTP {status}: {_error_text(resp)}")
    raise GeminiError("bad_request", f"HTTP 400 for every request style: {last_400}")


def generate_json(system: str, user_text: str, schema: dict) -> tuple[dict, str]:
    """Returns (parsed JSON object, model name used). Raises GeminiError."""
    if not settings.gemini_configured:
        raise GeminiError("not_configured")
    models = [m for m in dict.fromkeys([settings.GEMINI_MODEL.strip(), settings.GEMINI_FALLBACK_MODEL.strip()]) if m]
    last: GeminiError | None = None
    with httpx.Client(timeout=settings.GEMINI_TIMEOUT_SECONDS) as client:
        for model in models:
            try:
                return _call_model(client, model, system, user_text, schema), model
            except GeminiError as e:
                last = e
                logger.warning("Gemini call failed for model %s: %s", model, e)
                if e.kind in ("model_not_found", "rate_limited", "server", "timeout"):
                    continue  # worth trying the fallback model, if there is one
                raise
    raise last or GeminiError("server", "no model configured")
