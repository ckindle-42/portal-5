"""Unified Release 1.0 QAT data model.

Every stage produces QATResult rows keyed to the QATScenario that ran; the
runner aggregates them into StageSummary objects and report.py renders them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Status(StrEnum):
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
    SKIP = "SKIP"
    BLOCKED = "BLOCKED"
    UNGRADED = "UNGRADED"


class DefectClass(StrEnum):
    """Where a FAIL belongs, per the Release 1.0 acceptance vocabulary."""

    PRODUCT_BUG = "PRODUCT_BUG"
    UX_RENDER_GAP = "UX_RENDER_GAP"
    MODEL_QUALITY_GAP = "MODEL_QUALITY_GAP"
    INFRA_ENV_GAP = "INFRA_ENV_GAP"


@dataclass
class RubricCriterion:
    """One operator-scored (1-5) or machine-prefilled rubric line."""

    key: str
    label: str
    guidance: str
    weight: float = 1.0
    auto: bool = False
    score: int | None = None


_PHASE_ORDER: dict[tuple[int, str], int] = {
    (0, "preflight"): 0,
    (1, "hardening"): 1,
    (2, "smoke_routing"): 10,
    (2, "reasoning_vision_research"): 20,
    (2, "coding_cad_docs_data_infra"): 30,
    (2, "daily_omlx"): 40,
    (2, "personas_pin_sweep"): 50,
    (2, "media_heavy"): 60,
    (2, "jarvis_personal"): 70,
    (2, "compliance_smoke"): 80,
    (3, "security_canonical"): 100,
    (3, "security_hunt"): 110,
    (3, "security_adversarial"): 120,
    (4, "adaptive_deep"): 200,
    (5, "human_grade"): 300,
    (5, "compliance_uat"): 310,
    (5, "security_uat"): 320,
    (5, "orchestration_arm"): 390,
}

_WORKING_SET_MAP: dict[str, str] = {
    "auto-compliance": "compliance-interactive",
    "compliance-mapping": "compliance-interactive",
    "security-reviewer": "security-hunt",
    "hunt-reasoning": "security-hunt",
    "auto-security": "security-hunt",
    "auto-audio": "media",
    "auto-daily": "daily",
    "auto-research": "research",
    "auto-coding": "coding",
    "auto-documents": "documents",
    "auto-council": "documents",
    "auto-reasoning": "reasoning",
    "auto-vision": "vision",
    "auto-general-uncensored": "uncensored",
    "auto": "infra",
}


def working_set_id(stage: int, model_slug: str) -> str:
    """Map a stage and workspace slug to its QAT2 Deliverable B working set."""
    if stage <= 0:
        return "00-preflight"
    if stage == 1:
        return "01-hardening"
    base = (model_slug or "auto").split("::", 1)[0]
    return _WORKING_SET_MAP.get(base, base)


@dataclass
class QATScenario:
    """One executable acceptance scenario.

    Gated phases run in stage/phase order; within each phase scenarios are
    grouped by working set then resolved model to minimise engine swaps.
    """

    scenario_id: str
    title: str
    stage: int
    phase: str
    tier: int
    model_slug: str
    kind: str = "chat"
    prompts: tuple[str, ...] = ()
    artifact_kind: str = ""
    rubric: tuple[RubricCriterion, ...] = ()
    tools: tuple[str, ...] = ()
    function_calling: bool = False
    browser: bool = False
    tags: tuple[str, ...] = ()
    notes: str = ""
    expected: str = ""
    enabled: bool = True
    requires: tuple[str, ...] = ()
    expected_tools: tuple[str, ...] = ()
    expected_any_tools: tuple[str, ...] = ()
    timeout_s: float = 180.0
    attachment: str = ""
    artifact_min_duration_s: float | None = None
    working_set: str = ""
    resolved_model: str = ""
    section: str = ""

    def cascade_key(self) -> tuple[int, int, str, str, str, str, str]:
        phase_tier = _PHASE_ORDER.get((self.stage, self.phase), self.tier)
        ws = self.working_set or working_set_id(self.stage, self.model_slug)
        model = self.resolved_model or self.model_slug
        return (self.stage, phase_tier, self.phase, ws, model, self.model_slug, self.scenario_id)


@dataclass
class QATResult:
    scenario_id: str
    status: Status = Status.SKIP
    detail: str = ""
    defect_class: DefectClass | None = None
    duration_s: float = 0.0
    chat_id: str = ""
    served_model: str = ""
    backend: str = ""
    artifacts: tuple[str, ...] = ()
    evidence: dict[str, object] = field(default_factory=dict)
    slow_seat_s: float | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "scenario_id": self.scenario_id,
            "status": self.status.value,
            "detail": self.detail,
            "defect_class": self.defect_class.value if self.defect_class else None,
            "duration_s": round(self.duration_s, 3),
            "slow_seat_s": round(self.slow_seat_s, 3) if self.slow_seat_s is not None else None,
            "chat_id": self.chat_id,
            "served_model": self.served_model,
            "backend": self.backend,
            "artifacts": list(self.artifacts),
            "evidence": self.evidence,
        }

    @classmethod
    def from_dict(cls, row: dict[str, object]) -> QATResult:
        defect = row.get("defect_class")
        return cls(
            scenario_id=str(row.get("scenario_id", "")),
            status=Status(str(row.get("status", "SKIP"))),
            detail=str(row.get("detail", "")),
            defect_class=DefectClass(str(defect)) if defect else None,
            duration_s=float(row.get("duration_s", 0.0) or 0.0),
            chat_id=str(row.get("chat_id", "")),
            served_model=str(row.get("served_model", "")),
            backend=str(row.get("backend", "")),
            artifacts=tuple(str(a) for a in row.get("artifacts") or ()),
            evidence=dict(row.get("evidence") or {}),
            slow_seat_s=float(row["slow_seat_s"]) if row.get("slow_seat_s") is not None else None,
        )


@dataclass
class GateReport:
    """Outcome of one inter-phase gate pass."""

    phase: str
    checks: tuple[QATResult, ...] = ()
    memory_used_pct: float = -1.0
    resident_models: int = -1
    ok: bool = False
    blocked: bool = False
    waited_s: float = 0.0
    budget_s: float = 0.0
    block_reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "phase": self.phase,
            "checks": [c.to_dict() for c in self.checks],
            "memory_used_pct": self.memory_used_pct,
            "resident_models": self.resident_models,
            "ok": self.ok,
            "blocked": self.blocked,
            "waited_s": self.waited_s,
            "budget_s": self.budget_s,
            "block_reasons": list(self.block_reasons),
        }


@dataclass
class StageSummary:
    stage: int
    phase: str
    results: list[QATResult] = field(default_factory=list)
    gate: GateReport | None = None

    def counts(self) -> dict[str, int]:
        out = {s.value: 0 for s in Status}
        for r in self.results:
            out[r.status.value] += 1
        return out


def classify_defect(
    *,
    infra_hop_failed: bool = False,
    browser_error: bool = False,
    model_output_miss: bool = False,
    tool_misbehaved: bool = False,
) -> DefectClass:
    """Defect class for a FAIL, first match wins in the order operators triage."""
    if infra_hop_failed:
        return DefectClass.INFRA_ENV_GAP
    if browser_error:
        return DefectClass.UX_RENDER_GAP
    if tool_misbehaved:
        return DefectClass.PRODUCT_BUG
    if model_output_miss:
        return DefectClass.MODEL_QUALITY_GAP
    return DefectClass.PRODUCT_BUG
