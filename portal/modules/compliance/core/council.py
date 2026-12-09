"""The council (TASK_COMPLIANCE_REASONING_V6 P5).

V4's mechanics, unchanged: sealed packets, cite-or-drop, quorum computed in
code, dissent recorded as ``S04_INTERPRETATION_DISPUTE``. Two things are new
for V6:

  - judgment is **listwise over the CU plan** — one model call per governing
    anchor, the seat seeing every candidate at once so it can weigh the
    relationships among them, not one call per atom;
  - a **second, separate call performs the exception override** against the
    reference closure whenever the first call judges the CU unmet.

The packet is the structured JSON ``GateResult.to_council_packet()`` produces —
never raw document text (the KG-representation literature finds structured JSON
beats prose for fact-intensive judgment). Inference from silence is forbidden
in the seat contract and tested: an ambiguous or under-evidenced packet returns
``insufficient``, never a guess.

The model call is injected (``seat_fn``); the default talks to Ollama. No seat
ever sees another seat's answer, the prior determination, the approval state or
a gold label.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from portal.modules.compliance.core import cancellation

SeatFn = Callable[[str, str, str], str]  # (model, system, user) -> raw text

_DETERMINATIONS = ("SUPPORTED", "PARTIAL", "CONTRADICTED", "ABSENT", "INSUFFICIENT")
_UNMET = ("PARTIAL", "CONTRADICTED", "ABSENT")
_FINDING_TYPES = ("", "GAP", "CONTRADICTION", "OUTDATED_LANGUAGE", "WEAK_MAPPING")

# A judgment is a reasoning task. 900 tokens fitted a one-sentence rationale
# with reasoning suppressed; it cannot hold a read of a Part plus its
# candidates. Raised with the suppression removed (f350324a solved a /v1 leak by
# disabling thought; /api/chat separates the channels).
# Legacy seats without a workspace use this output budget; workspace-addressed
# seats take their output limit from the workspace configuration.
_SEAT_BUDGET = 8192

# Per-call reasoning provenance for the run receipt. Bounded: this module is
# imported by a long-lived MCP server, so an unbounded list would be a slow leak.
_LAST_TRACE: deque[dict[str, Any]] = deque(maxlen=256)

# reading_transport.DEFAULT_TEMPERATURE (0.0, greedy) is the right default for
# a JSON-verdict task on an instruct model — deterministic, reproducible. It is
# the WRONG default for a reasoning model: DeepSeek's own model card explicitly
# warns that greedy decoding on DeepSeek-R1 causes repetition loops and
# incoherent output, and recommends 0.5-0.7 (0.6) with top_p 0.95.
# This table preserves that per-model exception for legacy seats without a
# workspace; workspace-addressed seats take temperature from their workspace.
_MODEL_TEMPERATURE: dict[str, float] = {
    "hf.co/unsloth/DeepSeek-R1-0528-Qwen3-8B-GGUF:Q4_K_XL-ctx64k": 0.6,
}

_SEAT_SYSTEM = (
    "You are one sealed seat on a compliance review council. You receive a "
    "PRE-ANALYZED problem as JSON: one governing compliance unit already "
    "decomposed into subject/constraint/condition/context, its applicability "
    "state, its reference closure, its exception clauses, and a list of "
    "candidate internal commitments each already checked for actor alignment "
    "and (where a quantity exists) constraint direction.\n"
    "Decide whether the candidates, taken together, satisfy the governing "
    "unit. RULES:\n"
    "- Judge only this governing unit. Do not invent obligations.\n"
    "- A candidate the gate marked MORE_RESTRICTIVE or EQUIVALENT SATISFIES "
    "the constraint — stricter is never a violation.\n"
    "- Do NOT infer from silence. If the packet lacks evidence you need, or "
    "applicability is UNKNOWN/CONFLICTED, return INSUFFICIENT.\n"
    "- ABSENT = the packet is complete and no candidate addresses the unit.\n"
    # Y21: every other finding_type had a stated trigger; OUTDATED_LANGUAGE had
    # none, so it was unreachable by construction. All three roster seats then
    # missed P6J-19 together — the premise said a local term was "last aligned
    # to the glossary in 2019", and each seat read the alignment and dropped the
    # date. A finding type you offer without a rule is a finding type you never
    # get. See tests/unit/test_compliance_y21_error_classes.py.
    "- A term alignment that is DATED or described as last checked/aligned at "
    "some past time is not current alignment. If the candidate rests on such a "
    "term, the mapping is stale: return PARTIAL with OUTDATED_LANGUAGE, even "
    "when the substantive duty (frequency, actor, threshold) is otherwise "
    "satisfied.\n"
    "- Cite only refs that appear in the packet.\n"
    'Return ONE JSON object: {"determination":'
    '"SUPPORTED|PARTIAL|CONTRADICTED|ABSENT|INSUFFICIENT",'
    '"finding_type":null|"GAP"|"CONTRADICTION"|"OUTDATED_LANGUAGE"|"WEAK_MAPPING",'
    '"cited_refs":["..."],"confidence":0.0-1.0,"rationale":"one sentence"}'
)

_OVERRIDE_SYSTEM = (
    "You are checking one thing only: a compliance unit was judged NOT met. "
    "You are given that unit and the full text of every unit reachable through "
    "its reference edges. Decide whether any of those referenced units is a "
    "valid exception, derogation or 'unless' that OVERRIDES the violation for "
    "this actor.\n"
    "Do not re-judge the original question. Do not infer from silence.\n"
    'Return ONE JSON object: {"overrides": true|false, '
    '"exception_ref": "<ref or null>", "rationale": "one sentence"}'
)


@dataclass
class SeatOpinion:
    seat_id: str
    model: str
    determination: str = "INSUFFICIENT"
    finding_type: str = ""
    cited_refs: list[str] = field(default_factory=list)
    confidence: float = 0.0
    rationale: str = ""
    valid: bool = False
    dropped: str = ""  # "" | reason a cite-or-drop / parse rule dropped this seat

    @property
    def votes(self) -> bool:
        return self.valid and not self.dropped and self.determination != "INSUFFICIENT"


@dataclass
class CouncilResult:
    anchor: str
    determination: str  # a _DETERMINATIONS value, or "ESCALATE"
    finding_type: str
    quorum_required: int
    roster: int
    votes: dict[str, int]
    dissent: list[str]  # seat ids that voted against the decision — S04 material
    opinions: list[SeatOpinion]
    citations: list[str]
    override: dict[str, Any] | None = None
    rationale: str = ""

    @property
    def sme_decision_kind(self) -> str:
        return "S04_INTERPRETATION_DISPUTE" if self.determination == "ESCALATE" else ""


def _packet_allowlist(packet: dict[str, Any]) -> set[str]:
    refs = {packet["governing_unit"]["ref"]}
    refs |= set(packet.get("reference_closure", []))
    for c in packet.get("candidates", []):
        if c.get("commitment_id"):
            refs.add(c["commitment_id"])
    return refs


def _parse_seat(seat_id: str, model: str, raw: str, allowlist: set[str]) -> SeatOpinion:
    op = SeatOpinion(seat_id=seat_id, model=model)
    obj = _json_object(raw)
    if obj is None:
        op.dropped = "no JSON object"
        return op
    parsed = _validated_seat_fields(obj)
    if isinstance(parsed, str):
        op.dropped = parsed
        return op
    det, ft, cited, confidence, rationale = parsed
    op.determination = det
    op.finding_type = ft
    op.cited_refs = cited
    op.confidence = confidence
    op.rationale = rationale[:400]
    op.valid = True
    # cite-or-drop: a determination resting on a ref outside the packet is dropped
    off = [r for r in cited if not _ref_in_allowlist(r, allowlist)]
    if det in ("SUPPORTED", "PARTIAL", "CONTRADICTED") and (not cited or off):
        op.dropped = f"cite-or-drop: {'no citation' if not cited else f'off-packet {off}'}"
    return op


def _validated_seat_fields(
    obj: dict[str, Any],
) -> tuple[str, str, list[str], float, str] | str:
    required = {"determination", "finding_type", "cited_refs", "confidence", "rationale"}
    if not required.issubset(obj) or not set(obj).issubset(required):
        return "seat response does not match the declared schema"
    decision = _seat_decision(obj)
    if isinstance(decision, str):
        return decision
    cited = _seat_citations(obj.get("cited_refs"))
    if isinstance(cited, str):
        return cited
    confidence = _seat_confidence(obj.get("confidence"))
    if isinstance(confidence, str):
        return confidence
    rationale = obj.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        return "missing rationale"
    return (*decision, cited, confidence, rationale)


def _seat_decision(obj: dict[str, Any]) -> tuple[str, str] | str:
    raw_det = obj.get("determination")
    if not isinstance(raw_det, str):
        return "invalid determination"
    det = raw_det.strip().upper()
    if det not in _DETERMINATIONS:
        return f"invalid determination {det!r}"
    raw_ft = obj.get("finding_type")
    if raw_ft is not None and (
        not isinstance(raw_ft, str) or raw_ft.strip().upper() not in _FINDING_TYPES[1:]
    ):
        return "invalid finding_type"
    return det, raw_ft.strip().upper() if isinstance(raw_ft, str) else ""


def _seat_citations(value: Any) -> list[str] | str:
    if not isinstance(value, list) or any(
        not isinstance(ref, str) or not ref.strip() for ref in value
    ):
        return "cited_refs must be an array of exact reference IDs"
    return [ref.strip() for ref in value]


def _seat_confidence(value: Any) -> float | str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "invalid confidence"
    confidence = float(value)
    if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
        return "invalid confidence"
    return confidence


def _ref_in_allowlist(ref: str, allowlist: set[str]) -> bool:
    r = re.sub(r"\s+", " ", ref).strip().lower()
    return any(r == re.sub(r"\s+", " ", a).strip().lower() for a in allowlist)


def _json_object(text: str) -> dict[str, Any] | None:
    """Accept only the final answer as one JSON object.

    Searching prose for braces can turn a reasoning example into a vote. The
    reasoning transport already separates the thought channel; malformed or
    prose-wrapped output must remain a missing vote and let the fixed council
    denominator escalate.
    """
    try:
        value = json.loads(text.strip())
    except (json.JSONDecodeError, TypeError):
        return None
    return value if isinstance(value, dict) else None


def _seat_address(seat: dict[str, Any]) -> str:
    """What the transport is asked to serve this seat: the compliance-owned
    workspace id when the roster names one (PIPELINE_ALIGNMENT_V1 §P1), else
    the raw tag. The pipeline resolves a workspace id to itself, so a hint
    registered by another lane can never capture a seat that declares its
    home; ``model`` stays the tag for receipts and the temperature table."""
    return str(seat.get("workspace") or seat.get("model", ""))


def _ollama_seat(model: str, system: str, user: str, *, workspace_addressed: bool = False) -> str:
    """One council seat, through the shared reasoning transport.

    ``SeatFn`` still returns ``str`` — the seat's answer is its JSON content, so
    nothing downstream changes shape. What changes is that the seat is allowed
    to reason: the previous transport sent ``think: false`` because a Qwen3 /
    DeepSeek / GLM-Z1 template opened ``<think>`` and leaked it into strict-JSON
    content or ate a 900-token budget before the closing brace (f350324a). On
    native ``/api/chat`` the trace comes back as ``message.thinking``, a
    separate field, so the leak is solved by reading the right field and sizing
    the budget — not by disabling reasoning on a task that is entirely reading
    and comparing.

    The trace is recorded rather than dropped. ``_LAST_TRACE`` lets a run
    receipt state, per call, whether the seat actually reasoned or was
    downgraded for lacking the capability — which two of the three D0-M seats
    are, so the distinction has to be visible.
    """
    from portal.modules.compliance.core.reading_transport import (
        DEFAULT_PRESENCE_PENALTY,
        DEFAULT_TEMPERATURE,
        chat,
    )
    from portal.platform.inference.model_addressing import workspace_model_hint

    if workspace_addressed:
        budget = None
        temperature = DEFAULT_TEMPERATURE
    else:
        # Preserve legacy model-hint resolution for seats without a workspace.
        tag = workspace_model_hint(model) or model
        budget = _SEAT_BUDGET
        temperature = _MODEL_TEMPERATURE.get(tag, DEFAULT_TEMPERATURE)
    result = chat(
        model,
        system,
        user,
        budget=budget,
        fmt="json",
        temperature=temperature,
        presence_penalty=DEFAULT_PRESENCE_PENALTY,
    )
    _LAST_TRACE.append(
        {
            "model": model,
            "reasoned": result.reasoned,
            "downgraded": result.get("downgraded", ""),
            "thinking_chars": len(result.thinking),
            "elapsed": result.get("elapsed", 0.0),
            # Who answered and with what, when the pipeline served the seat:
            # workspace, backend, served model, and the applied sampling /
            # thinking / window (None when the trace did not record them).
            "workspace": result.get("workspace", ""),
            "route_backend": result.get("route_backend", ""),
            "served_model": result.get("served_model", ""),
            "correlation_id": result.get("correlation_id", ""),
            "applied_options": result.get("applied_options"),
        }
    )
    return result.content


def _default_seat_fn(seats: list[dict[str, str]]) -> SeatFn:
    """The Ollama seat; a seat that names a workspace leaves budget and sampling to it."""
    workspace_seats = {_seat_address(s) for s in seats if s.get("workspace")}

    def fn(model: str, system: str, user: str) -> str:
        return _ollama_seat(model, system, user, workspace_addressed=model in workspace_seats)

    return fn


def _collect_opinions(
    seats: list[dict[str, str]], fn: SeatFn, user: str, allowlist: set[str]
) -> list[SeatOpinion]:
    opinions: list[SeatOpinion] = []
    for seat in seats:
        cancellation.check()  # stop between seats once the client has gone
        try:
            raw = fn(_seat_address(seat), _SEAT_SYSTEM, user)
        except Exception as exc:  # noqa: BLE001 - a failed seat is a non-vote, not a crash
            op = SeatOpinion(seat_id=seat["id"], model=seat["model"], dropped=f"seat error: {exc}")
            opinions.append(op)
            continue
        opinions.append(_parse_seat(seat["id"], seat["model"], raw, allowlist))
    return opinions


def run_council(
    packet: dict[str, Any],
    seats: list[dict[str, str]],
    *,
    seat_fn: SeatFn | None = None,
    quorum: float = 0.66,
    reference_texts: dict[str, str] | None = None,
) -> CouncilResult:
    """Listwise judgment over one anchor's CU plan, quorum in code, then an
    exception-override second call if the decision is unmet.

    ``seats`` is a list of ``{"id","label","model"}``. ``seat_fn`` is injected
    for tests; the default talks to Ollama. ``reference_texts`` maps a
    reference-closure ref to its verbatim text for the override call."""
    fn = seat_fn or _default_seat_fn(seats)
    anchor = packet["governing_unit"]["ref"]
    allowlist = _packet_allowlist(packet)
    user = json.dumps(packet, indent=2, ensure_ascii=False)
    opinions = _collect_opinions(seats, fn, user, allowlist)

    roster = len(seats)
    required = math.ceil((quorum * roster) - 1e-9)
    voting = [o for o in opinions if o.votes]
    counts = Counter(o.determination for o in voting)
    votes = {d: counts.get(d, 0) for d in _DETERMINATIONS}
    top = max(votes.values(), default=0)
    leaders = [d for d, c in votes.items() if c == top and c > 0]

    if len(leaders) == 1 and top >= required:
        decision = leaders[0]
        rationale = f"{decision} reached {top}/{roster} votes (needed {required})"
    else:
        decision = "ESCALATE"
        rationale = f"no determination reached {required}/{roster} votes — S04"

    finding_type = ""
    if decision in _UNMET:
        ft_counts = Counter(
            o.finding_type for o in voting if o.determination == decision and o.finding_type
        )
        finding_type = ft_counts.most_common(1)[0][0] if ft_counts else ""

    dissent = [o.seat_id for o in voting if o.determination != decision]
    citations = sorted({r for o in voting for r in o.cited_refs if _ref_in_allowlist(r, allowlist)})

    override = None
    if decision in _UNMET and packet.get("reference_closure"):
        override = _run_override(packet, decision, seats, fn, reference_texts or {})
        if override and override.get("overrides"):
            decision = "SUPPORTED"
            finding_type = ""
            rationale += f"; overturned by exception {override.get('exception_ref')}"

    return CouncilResult(
        anchor=anchor,
        determination=decision,
        finding_type=finding_type,
        quorum_required=required,
        roster=roster,
        votes=votes,
        dissent=dissent,
        opinions=opinions,
        citations=citations,
        override=override,
        rationale=rationale,
    )


def _run_override(
    packet: dict[str, Any],
    decision: str,
    seats: list[dict[str, str]],
    fn: SeatFn,
    reference_texts: dict[str, str],
) -> dict[str, Any] | None:
    material = {
        "governing_unit": packet["governing_unit"],
        "judged": decision,
        "referenced_units": [
            {"ref": r, "text": reference_texts.get(r, "(text not supplied)")}
            for r in packet["reference_closure"]
        ],
        "exception_clauses": packet.get("exception_clauses", []),
    }
    user = json.dumps(material, indent=2, ensure_ascii=False)
    yes = 0
    ref = None
    n = 0
    for seat in seats:
        cancellation.check()
        try:
            obj = _json_object(fn(_seat_address(seat), _OVERRIDE_SYSTEM, user))
        except Exception:  # noqa: BLE001
            continue
        if not obj:
            continue
        n += 1
        if obj.get("overrides") is True:
            yes += 1
            ref = ref or obj.get("exception_ref")
    if n == 0:
        return None
    return {"overrides": yes > n / 2, "exception_ref": ref, "yes": yes, "asked": n}
