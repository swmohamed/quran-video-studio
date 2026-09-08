"""Local AI Visual Intent settings. Keys never leave this machine except to the configured endpoint."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from app.core.config import DATA_DIR

SETTINGS_FILE = DATA_DIR / "ai_settings.json"
EXAMPLE_FILE = DATA_DIR / "ai_settings.example.json"
KEY_ENV = "QVS_AI_API_KEY"

PROVIDERS = ("openai", "anthropic", "custom")
PROTOCOLS = ("auto", "openai_responses", "openai_chat", "anthropic_messages")

DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "provider": "openai",
    "baseUrl": "https://api.openai.com",
    "protocol": "auto",
    "model": "",
    "apiKey": "",
}

PROVIDER_BASE = {
    "openai": "https://api.openai.com",
    "anthropic": "https://api.anthropic.com",
}

_KEY_RE = re.compile(r"(sk-[A-Za-z0-9_-]{8,}|sk-ant-[A-Za-z0-9_-]{8,}|[A-Za-z0-9_\-]{20,})")


class AiConfigError(RuntimeError):
    def __init__(self, message: str, code: str = "request_failed") -> None:
        super().__init__(message)
        self.code = code


def mask_key(key: str) -> str:
    if not key:
        return ""
    if key.startswith("sk-ant-"):
        return "sk-ant-••••••••••••"
    if key.startswith("sk-"):
        return "sk-••••••••••••"
    return "••••••••••••"


def redact(text: str) -> str:
    if not text:
        return text
    return _KEY_RE.sub("••••", text)


def _blank_template() -> dict[str, Any]:
    return dict(DEFAULTS)


def ensure_settings_template() -> None:
    if not SETTINGS_FILE.exists():
        try:
            SETTINGS_FILE.write_text(
                json.dumps(_blank_template(), indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass
    if not EXAMPLE_FILE.exists():
        try:
            EXAMPLE_FILE.write_text(
                json.dumps(_blank_template(), indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass


def _read_file() -> dict[str, Any]:
    ensure_settings_template()
    data = dict(DEFAULTS)
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            data.update(raw)
    except Exception:
        pass
    return data


def load_settings() -> dict[str, Any]:
    data = _read_file()
    provider = str(data.get("provider") or "openai")
    if provider not in PROVIDERS:
        provider = "openai"
    protocol = str(data.get("protocol") or "auto")
    if protocol not in PROTOCOLS:
        protocol = "auto"
    file_key = str(data.get("apiKey") or "")
    env_key = os.environ.get(KEY_ENV) or ""
    key = env_key or file_key
    enabled = bool(data.get("enabled")) and bool(key)
    base = str(data.get("baseUrl") or "").strip() or PROVIDER_BASE.get(provider, "")
    return {
        "enabled": enabled,
        "provider": provider,
        "baseUrl": base,
        "protocol": protocol,
        "model": str(data.get("model") or "").strip(),
        "apiKey": key,
    }


def public_settings() -> dict[str, Any]:
    s = load_settings()
    key = s["apiKey"]
    return {
        "enabled": bool(s["enabled"] and key),
        "provider": s["provider"],
        "baseUrl": s["baseUrl"],
        "protocol": s["protocol"],
        "model": s["model"],
        "hasKey": bool(key),
        "apiKeyMasked": mask_key(key),
    }


def has_ai_key() -> bool:
    return bool(load_settings().get("apiKey"))


def save_settings(patch: dict[str, Any]) -> dict[str, Any]:
    current = _read_file()
    next_data = dict(current)
    if "enabled" in patch and patch["enabled"] is not None:
        next_data["enabled"] = bool(patch["enabled"])
    if patch.get("provider") in PROVIDERS:
        next_data["provider"] = patch["provider"]
        if not str(patch.get("baseUrl") or "").strip():
            if next_data.get("baseUrl") in (*PROVIDER_BASE.values(), "", None):
                next_data["baseUrl"] = PROVIDER_BASE.get(patch["provider"], next_data.get("baseUrl") or "")
    if "baseUrl" in patch and patch["baseUrl"] is not None:
        next_data["baseUrl"] = str(patch["baseUrl"]).strip()
    if patch.get("protocol") in PROTOCOLS:
        next_data["protocol"] = patch["protocol"]
    if "model" in patch and patch["model"] is not None:
        next_data["model"] = str(patch["model"]).strip()
    if "apiKey" in patch and patch["apiKey"] is not None:
        incoming = str(patch["apiKey"])
        if incoming and "••••" not in incoming:
            next_data["apiKey"] = incoming.strip()
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(next_data, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(SETTINGS_FILE, 0o600)
    except OSError:
        pass
    return public_settings()


def settings_path() -> Path:
    return SETTINGS_FILE
