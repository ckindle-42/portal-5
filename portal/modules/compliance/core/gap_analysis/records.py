"""Typed records of the gap analysis: the judge's strict response schemas and the stored report."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ELEMENTS: tuple[str, ...] = ("applicability", "actor", "action", "timeframe", "evidence")
CLAIM_STATUSES: tuple[str, ...] = ("COVERED", "PARTIAL", "MISSING", "CONFLICTING")
#: The obligation states nothing for this element (a Part with no timeframe).
NOT_STATED = "NOT_STATED"
#: The judge could not decide: the call failed or its object was unusable.
UNRESOLVED = "UNRESOLVED"
ELEMENT_STATUSES: tuple[str, ...] = (*CLAIM_STATUSES, NOT_STATED, UNRESOLVED)
#: Elements a recommendation is written for.
NON_COVERED: tuple[str, ...] = ("PARTIAL", "MISSING", "CONFLICTING")

CURRENT = "CURRENT"
NEEDS_REVALIDATION = "NEEDS-REVALIDATION"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Judgement(_Strict):
    """What the judge decided about one candidate section."""

    candidate_index: int
    status: Literal["COVERED", "PARTIAL", "MISSING", "CONFLICTING"]
    obligation_quote: str = ""
    policy_quote: str = ""
    rationale: str = ""


class ConflictClaim(_Strict):
    """Two candidates whose grounded statements are incompatible with each other."""

    a: int
    b: int
    detail: str


class JudgeResponse(_Strict):
    judgements: list[Judgement]
    conflicts: list[ConflictClaim] = Field(default_factory=list)


class Recommendation(_Strict):
    element: str
    recommendation: str


class RecommendationResponse(_Strict):
    recommendations: list[Recommendation]


class CallReceipt(BaseModel):
    """What one model call cost and which engine answered."""

    call: str
    model: str = ""
    served_model: str = ""
    correlation_id: str = ""
    estimated_context_tokens: int = 0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    elapsed_s: float = 0.0
    stop_reason: str = ""
    attempts: int = 1
    error: str = ""


class Candidate(BaseModel):
    """One operator section offered to the judge."""

    candidate_index: int
    section_id: str
    document_title: str = ""
    document_logical_id: str = ""
    document_revision_id: str = ""
    path: str = ""
    title: str = ""
    char_start: int = -1
    char_end: int = -1
    supplied_chars: int = 0
    truncated: bool = False
    found_by: str = ""


class VerifierResult(BaseModel):
    score: float | None = None
    supported: bool | None = None
    mode: str = "not_checked"
    detail: str = ""


class Evidence(BaseModel):
    """One candidate's judgement of one element, with both quotes rendered by code."""

    candidate_index: int
    section_id: str
    document_title: str = ""
    document_revision_id: str = ""
    claimed_status: str
    status: str
    grounded: bool
    obligation_quote: str = ""
    obligation_quote_located: bool = False
    policy_quote: str = ""
    policy_quote_start: int = -1
    policy_quote_end: int = -1
    policy_text_sha256: str = ""
    rationale: str = ""
    verifier: VerifierResult = Field(default_factory=VerifierResult)


class DocumentConflict(BaseModel):
    """Two operator statements that cannot both be followed for one element."""

    a: int
    b: int
    section_ids: list[str]
    document_titles: list[str]
    cross_document: bool
    detail: str
    status: str
    verifier: VerifierResult = Field(default_factory=VerifierResult)


class ElementRecord(BaseModel):
    element: str
    status: str
    obligation_text: str = ""
    #: typed — read from the register row and its atoms; extracted — quoted from the Part text.
    obligation_text_source: str = "typed"
    standard_revision_id: str
    candidates: list[Candidate] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    conflicts: list[DocumentConflict] = Field(default_factory=list)
    not_addressed: list[int] = Field(default_factory=list)
    recommendation: str = ""
    calls: list[CallReceipt] = Field(default_factory=list)
    error: str = ""


class ObligationRecord(BaseModel):
    """One Part of a requirement: the register's typed row and its five elements."""

    requirement_id: str
    standard_revision_id: str
    text: str
    text_source: str = "register"
    requirement_text_sha256: str = ""
    governing_revision_ids: list[str] = Field(default_factory=list)
    elements: list[ElementRecord] = Field(default_factory=list)


class GapReport(BaseModel):
    report_id: str
    requirement_ref: str
    standard_revision_id: str
    generated_at: str
    status: str
    judge_model: str = ""
    verifier_model: str = ""
    candidates: dict[str, int] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)
    supersedes: dict[str, Any] = Field(default_factory=dict)
    obligations: list[ObligationRecord] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)
    error: str = ""


class Revalidation(BaseModel):
    report_id: str
    status: str
    records: list[dict[str, Any]] = Field(default_factory=list)


def claim_schema() -> dict[str, Any]:
    return JudgeResponse.model_json_schema()


def verifier_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"score": {"type": "number", "minimum": 0, "maximum": 1}},
        "required": ["score"],
        "additionalProperties": False,
    }
