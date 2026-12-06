"""Unified logging configuration and privacy-safe user-content helpers."""

from __future__ import annotations

import logging
import os
import re
from typing import Any

_TRUE = frozenset({"1", "true", "yes", "on"})
_VALID_LEVELS = frozenset({"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"})
_REDACT_KEYS = ("authorization", "api_key", "apikey", "password", "passwd", "pwd", "secret")
_TOKEN_COUNT_KEYS = frozenset(
    {
        "max_tokens",
        "prompt_tokens",
        "completion_tokens",
        "reasoning_tokens",
        "total_tokens",
        "num_tokens",
        "cached_tokens",
    }
)
_INLINE_SECRET_RE = re.compile(
    r"(?i)\b((?:authorization|api[_-]?key|password|passwd|pwd|secret|access[_-]?token|token)"
    r"\s*[:=]\s*)(\S+)"
)
_BEARER_RE = re.compile(r"(?i)\b(bearer\s+)(\S+)")
_KNOWN_TOKEN_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{8,}|xox[baprs]-[A-Za-z0-9-]+|xapp-[A-Za-z0-9-]+|"
    r"hf_[A-Za-z0-9]{10,}|ghp_[A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]{10,})\b"
)


def is_debug_logs_enabled() -> bool:
    """Return True only when the operator explicitly opts into detailed troubleshooting logs."""
    return os.environ.get("PORTAL_DEBUG_LOGS", "").strip().lower() in _TRUE


def effective_log_level(default: str = "INFO") -> str:
    """Resolve the active log level name, upgrading to DEBUG when PORTAL_DEBUG_LOGS is enabled."""
    if is_debug_logs_enabled():
        return "DEBUG"
    raw = os.environ.get("LOG_LEVEL", default).strip().upper()
    return raw if raw in _VALID_LEVELS else default.upper()


def uvicorn_log_level(default: str = "INFO") -> str:
    """Lowercase log level string expected by uvicorn.run / uvicorn.Config."""
    return effective_log_level(default).lower()


def configure_service_logging(
    *,
    default_level: str = "INFO",
    mcp: Any = None,
    fmt: str | None = None,
) -> str:
    """Apply effective_log_level() to root logging and an optional MCPServer instance."""
    level_name = effective_log_level(default_level)
    level_num = getattr(logging, level_name, logging.INFO)
    root = logging.getLogger()
    if not root.handlers:
        kwargs: dict[str, Any] = {"level": level_num}
        if fmt is not None:
            kwargs["format"] = fmt
        logging.basicConfig(**kwargs)
    root.setLevel(level_num)
    if not is_debug_logs_enabled():
        logging.getLogger("httpx").setLevel(logging.WARNING)
    if mcp is not None:
        settings = getattr(mcp, "settings", None)
        if settings is not None and hasattr(settings, "log_level"):
            settings.log_level = level_name
    return level_name


def _is_secret_key(key: str) -> bool:
    lowered = key.strip().lower().replace("-", "_")
    if lowered in _TOKEN_COUNT_KEYS:
        return False
    return any(part in lowered for part in _REDACT_KEYS) or lowered.endswith("token")


def _scrub_text(text: str) -> str:
    cleaned = _BEARER_RE.sub(r"\1<REDACTED>", text)
    cleaned = _INLINE_SECRET_RE.sub(r"\1<REDACTED>", cleaned)
    return _KNOWN_TOKEN_RE.sub("<REDACTED>", cleaned)


def _sanitize_value(value: Any, *, depth: int = 0) -> Any:
    if depth >= 4:
        return "<nested>"
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            out[key_str] = (
                "<REDACTED>" if _is_secret_key(key_str) else _sanitize_value(v, depth=depth + 1)
            )
        return out
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item, depth=depth + 1) for item in value[:20]]
    if isinstance(value, str):
        return _scrub_text(value)
    return value


def redact_secrets(value: Any, *, max_chars: int = 300) -> str:
    """Format value for debug troubleshooting with credentials redacted and length bounded."""
    sanitized = _sanitize_value(value)
    text = sanitized if isinstance(sanitized, str) else repr(sanitized)
    text = _scrub_text(text)
    if len(text) > max_chars:
        return text[:max_chars] + "..."
    return text


def log_user_content(log: logging.Logger, label: str, **fields: Any) -> None:
    """Emit a DEBUG line marked [user-content] only when PORTAL_DEBUG_LOGS is enabled."""
    if not is_debug_logs_enabled():
        return
    parts = [f"{k}={redact_secrets(v)!r}" for k, v in fields.items()]
    log.debug("%s [user-content]: %s", label, " ".join(parts))
