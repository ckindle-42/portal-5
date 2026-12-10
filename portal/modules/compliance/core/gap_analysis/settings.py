"""Settings of the gap analysis, read from ``config/compliance/gap_analysis.yaml``."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from portal.modules.compliance.core.gap_analysis.elements import GapAnalysisError

_CONFIG = Path(__file__).resolve().parents[5] / "config" / "compliance" / "gap_analysis.yaml"


@dataclass(frozen=True)
class Settings:
    verifier_model: str
    verifier_threshold: float
    top_k: int
    max_chars: int
    max_context_tokens: int


def _section(document: dict[str, Any], name: str) -> dict[str, Any]:
    value = document.get(name)
    return value if isinstance(value, dict) else {}


def load_settings() -> Settings:
    document = yaml.safe_load(_CONFIG.read_text(encoding="utf-8")) or {}
    verifier = _section(document, "verifier")
    model = str(verifier.get("model") or "").strip()
    if not model:
        raise GapAnalysisError(f"{_CONFIG.name} names no verifier model")
    candidates = _section(document, "candidates")
    context = _section(document, "context")
    return Settings(
        verifier_model=model,
        verifier_threshold=float(verifier.get("score_threshold", 0.5)),
        top_k=int(candidates.get("top_k", 8)),
        max_chars=int(candidates.get("max_chars", 3000)),
        max_context_tokens=int(context.get("max_tokens", 16_000)),
    )
