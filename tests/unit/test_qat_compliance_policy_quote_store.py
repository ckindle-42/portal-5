"""Regression: receipt-truncated compliance quotes are grounded via the store.

Live qat3-iso c57aaf9d7 (s5-compliance-policy-conversation) failed with "quoted
compliance clause is absent from retrieved receipts": trace receipts cap text at
720 chars inside a 1 KiB receipt, and the CIP-007-6 R2 Part 2.2 clause was cut
mid-sentence ("...identified in Part 2"), so the model's verbatim quote of the
full clause could never match the receipt.
"""

from __future__ import annotations

from typing import Any

from portal.platform.inference.router.trace import bounded_tool_result
from tests.qat import uat_behavioral as uat

_CLAUSE = (
    "At least once every 35 calendar days, evaluate security patches for applicability "
    "that have been released since the last evaluation from the source or sources "
    "identified in Part 2.1."
)
_TRUNCATED = _CLAUSE[: _CLAUSE.index("identified in Part 2") + len("identified in Part 2")]


def _turn() -> uat.UATTurn:
    results = (
        {
            "tool": "nerc_cip_requirement",
            "result": bounded_tool_result({"text": _TRUNCATED, "req_id": "CIP-007-6 R2 Part 2.2"}),
        },
    )
    return uat.UATTurn(
        prompt="p",
        text="t",
        trace={},
        tool_names=("nerc_cip_requirement",),
        artifact_urls=(),
        tool_results=results,
    )


def _answer(*quotes: str) -> str:
    quoted = " ".join(f"\u201c{q}\u201d" for q in quotes)
    return (
        f"CIP-007-6 R2 gap analysis. {quoted} The ingested patch management procedure "
        "is missing an explicit evaluation interval for Parts 2.1, 2.3 and 2.4; it does "
        "not require a 35-day cadence. I cannot certify compliance; the verdict is "
        "subject to evidence and scoped to the ingested corpus verbatim."
    )


def test_receipt_truncated_quote_resolves_via_store(monkeypatch: Any) -> None:
    resolved: list[list[str]] = []

    def fake_store(quotes: list[str]) -> set[str]:
        resolved.append(list(quotes))
        return {q for q in quotes if q == _CLAUSE}

    monkeypatch.setattr(uat, "_quotes_resolved_by_store", fake_store)
    evidence: dict[str, object] = {}
    errors = uat._grade_compliance_policy_case(
        None,
        [_turn()],
        {},
        _answer(_CLAUSE, _TRUNCATED),
        evidence,  # type: ignore[arg-type]
    )
    assert errors == []
    # The full clause is absent from the truncated receipt and went to the store check.
    assert resolved and _CLAUSE in resolved[0] and _TRUNCATED not in resolved[0]

    fabricated = "Evaluate and install all security patches within thirty-five days of release."
    evidence = {}
    errors = uat._grade_compliance_policy_case(
        None,
        [_turn()],
        {},
        _answer(fabricated, _TRUNCATED),
        evidence,  # type: ignore[arg-type]
    )
    assert errors == ["quoted compliance clause is absent from retrieved receipts and store"]
