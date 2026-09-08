"""AI HTTP client: protocol adapters, URL normalization, Test Connection."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

import requests

from app.services.ai_settings import AiConfigError, load_settings, redact

PROTOCOL_PATHS = {
    "openai_responses": "/v1/responses",
    "openai_chat": "/v1/chat/completions",
    "anthropic_messages": "/v1/messages",
}
PROTOCOL_METHODS = {
    "openai_responses": "/responses",
    "openai_chat": "/chat/completions",
    "anthropic_messages": "/messages",
}
_VERSIONED_BASE = re.compile(r"/v\d+$")

KNOWN_HOST_PROTOCOL = {
    "api.openai.com": "openai_responses",
    "api.anthropic.com": "anthropic_messages",
}


def resolve_protocol(provider: str, protocol: str, base_url: str = "") -> str:
    if protocol and protocol != "auto":
        if protocol not in PROTOCOL_PATHS:
            raise AiConfigError("Unsupported protocol", "unsupported_protocol")
        return protocol
    host = (urlparse(base_url).netloc or "").lower()
    if host in KNOWN_HOST_PROTOCOL:
        return KNOWN_HOST_PROTOCOL[host]
    if provider == "anthropic":
        return "anthropic_messages"
    if provider == "openai":
        return "openai_responses"
    return "openai_chat"


def normalize_base_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        raise AiConfigError("Invalid Base URL", "invalid_base_url")
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or " " in parsed.netloc:
        raise AiConfigError("Invalid Base URL", "invalid_base_url")
    path = (parsed.path or "").rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{path}"


def build_endpoint(base_url: str, protocol: str) -> str:
    if protocol not in PROTOCOL_PATHS:
        raise AiConfigError("Unsupported protocol", "unsupported_protocol")
    base = normalize_base_url(base_url)
    full = PROTOCOL_PATHS[protocol]
    method = PROTOCOL_METHODS[protocol]
    parsed = urlparse(base)
    existing = (parsed.path or "").rstrip("/")
    if existing.endswith(full) or existing.endswith(method):
        return f"{parsed.scheme}://{parsed.netloc}{existing}"
    # Custom OpenAI-compatible hosts already version the path (/v1, /v4, ...).
    # Append only /chat/completions, not /v1/chat/completions.
    if _VERSIONED_BASE.search(existing):
        return f"{parsed.scheme}://{parsed.netloc}{existing}{method}"
    return f"{parsed.scheme}://{parsed.netloc}{existing}{full}"


def _headers(protocol: str, api_key: str) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if protocol == "anthropic_messages":
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
    else:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _openai_responses_body(model: str, system: str, user: str, *, json_object: bool) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "instructions": system,
        "input": user,
    }
    if json_object:
        body["text"] = {"format": {"type": "json_object"}}
    return body


def _chat_body(model: str, system: str, user: str, *, json_object: bool) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
    }
    if json_object:
        body["response_format"] = {"type": "json_object"}
    return body


def _anthropic_body(model: str, system: str, user: str) -> dict[str, Any]:
    return {
        "model": model,
        "max_tokens": 1200,
        "system": system,
        "messages": [{"role": "user", "content": user}],
    }


def _extract_text(protocol: str, data: dict[str, Any]) -> str:
    if protocol == "openai_responses":
        if isinstance(data.get("output_text"), str) and data["output_text"].strip():
            return data["output_text"]
        chunks: list[str] = []
        for item in data.get("output") or []:
            if not isinstance(item, dict):
                continue
            for part in item.get("content") or []:
                if not isinstance(part, dict):
                    continue
                text = part.get("text") or part.get("output_text")
                if isinstance(text, str):
                    chunks.append(text)
        return "\n".join(chunks)
    if protocol == "openai_chat":
        choices = data.get("choices") or []
        if choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            content = msg.get("content")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                return "".join(
                    str(p.get("text") or "") for p in content if isinstance(p, dict)
                )
        return ""
    # anthropic
    for part in data.get("content") or []:
        if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
            return part["text"]
    return ""


def classify_http_error(status: int, body: str) -> AiConfigError:
    low = (body or "").lower()
    if status in (401, 403) or "invalid api key" in low or "authentication" in low or "unauthorized" in low:
        return AiConfigError("Invalid API key", "invalid_key")
    if status == 429 or "rate limit" in low:
        return AiConfigError("Rate limited", "rate_limited")
    if status == 404 or "model" in low and ("not found" in low or "does not exist" in low):
        if "model" in low:
            return AiConfigError("Model not found", "model_not_found")
        return AiConfigError("Invalid Base URL", "invalid_base_url")
    if "model" in low and ("not found" in low or "does not exist" in low or "unknown model" in low):
        return AiConfigError("Model not found", "model_not_found")
    if status in (400, 422) and "model" in low:
        return AiConfigError("Model not found", "model_not_found")
    if status in (404, 502, 503) and "model" not in low:
        return AiConfigError("Invalid Base URL", "invalid_base_url")
    return AiConfigError(redact(body.strip() or f"Request failed ({status})"), "request_failed")


def complete(
    system: str,
    user: str,
    *,
    settings: dict[str, Any] | None = None,
    json_object: bool = True,
    timeout: int = 45,
) -> str:
    s = settings or load_settings()
    key = str(s.get("apiKey") or "")
    if not key:
        raise AiConfigError("Add an AI API key to enable AI Visual Intent.", "no_key")
    model = str(s.get("model") or "").strip()
    if not model:
        raise AiConfigError("Model not found", "model_not_found")
    protocol = resolve_protocol(str(s.get("provider") or ""), str(s.get("protocol") or "auto"), str(s.get("baseUrl") or ""))
    url = build_endpoint(str(s.get("baseUrl") or ""), protocol)
    def payload(use_json: bool) -> dict[str, Any]:
        if protocol == "openai_responses":
            return _openai_responses_body(model, system, user, json_object=use_json)
        if protocol == "openai_chat":
            return _chat_body(model, system, user, json_object=use_json)
        return _anthropic_body(model, system, user)

    def post(use_json: bool):
        return requests.post(url, headers=_headers(protocol, key), json=payload(use_json), timeout=timeout)

    try:
        r = post(json_object)
        if r.status_code >= 400 and json_object and protocol == "openai_chat":
            retry = post(False)
            if retry.status_code < 400:
                r = retry
    except requests.Timeout as exc:
        raise AiConfigError(f"Request timed out contacting {url}", "request_failed") from exc
    except requests.RequestException as exc:
        raise AiConfigError(f"Could not reach {url}", "invalid_base_url") from exc
    if r.status_code >= 400:
        err = classify_http_error(r.status_code, redact(r.text[:400]))
        if err.code == "invalid_base_url":
            raise AiConfigError(f"Invalid Base URL — nothing at {url}", "invalid_base_url") from err
        raise err
    try:
        data = r.json()
    except ValueError as exc:
        raise AiConfigError("Unsupported protocol", "unsupported_protocol") from exc
    if not isinstance(data, dict):
        raise AiConfigError("Unsupported protocol", "unsupported_protocol")
    text = _extract_text(protocol, data).strip()
    if not text:
        raise AiConfigError("Unsupported protocol", "unsupported_protocol")
    return text


def test_connection(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    s = dict(load_settings())
    if settings:
        for k in ("provider", "baseUrl", "protocol", "model", "apiKey"):
            if settings.get(k) not in (None, ""):
                incoming = settings[k]
                if k == "apiKey" and isinstance(incoming, str) and "••••" in incoming:
                    continue
                s[k] = incoming
    if not s.get("apiKey"):
        raise AiConfigError("Add an AI API key to enable AI Visual Intent.", "no_key")
    if not str(s.get("model") or "").strip():
        raise AiConfigError("Model not found", "model_not_found")
    protocol = resolve_protocol(str(s.get("provider") or ""), str(s.get("protocol") or "auto"), str(s.get("baseUrl") or ""))
    endpoint = build_endpoint(str(s.get("baseUrl") or ""), protocol)
    text = complete(
        "Reply with JSON only.",
        'Return exactly {"ok":true} and nothing else.',
        settings=s,
        json_object=True,
        timeout=25,
    )
    low = text.lower()
    if "ok" not in low and "true" not in low:
        raise AiConfigError("Unsupported protocol", "unsupported_protocol")
    return {
        "ok": True,
        "message": "Connection successful",
        "protocol": protocol,
        "endpoint": endpoint,
    }
