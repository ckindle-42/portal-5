import base64
from collections.abc import Callable

from portal.modules.security.core.casefile.decoder import decode_cell
from portal.modules.security.core.casefile.engine import _report, effect_predicate
from portal.modules.security.core.casefile.evidence import (
    CENSUS_QUERY_RESERVE,
    MODEL_ROOTS,
    EvidenceCollector,
    EvidencePack,
    QueryBudget,
    QueryResult,
    enrich_derived_rows,
    order_census_sourcetypes,
    sourcetype_signal_tier,
)
from portal.modules.security.core.casefile.reader import verify_indicators

_HEX = "636174202F6574632F736861646F77"
_SHADOW = "cat /etc/shadow"
_NOISE = "00112233445566778899aabb"
_UNREAD = {
    "entity": "peer",
    "relation": "unsampled_sourcetype",
    "status": "unread",
    "row_ids": [],
    "gap": "tier 3 not sampled",
}


def _pack() -> EvidencePack:
    return EvidencePack("idx", "host", "web01", 0.0, 1.0)


def _rows(*pairs: tuple[str, ...]) -> QueryResult:
    return QueryResult(("sourcetype", "events"), tuple(pairs), False, 0.0)


def _script(budget: QueryBudget, respond: Callable[[str, int], QueryResult]) -> EvidenceCollector:
    collector = EvidenceCollector("idx", 0.0, 1.0, budget)
    seen: list[str] = []

    def query(spl: str, *_args: object, **_kwargs: object) -> QueryResult:
        seen.append(spl)
        budget.check()
        budget.queries += 1
        return respond(spl, len(seen))

    collector.query = query  # type: ignore[method-assign]
    collector.seen = seen  # type: ignore[attr-defined]
    return collector


def _audit_refs(result: str) -> dict[str, dict[str, object]]:
    common = {"index": "idx", "entity_type": "host", "entity": "web01"}
    parent = {"type": "USER_CMD", "res": result, "cmd": _HEX}
    child = {
        "derived": True,
        "parent_row_id": "R1",
        "parent_field": "cmd",
        "encoding": "hex_utf8",
        "decoded_text": _SHADOW,
    }
    return {
        "R1": {"section": "Raw lead sample: audit.log", "row": parent, **common},
        "R1.dec": {"section": "Decoded lead payloads", "row": child, **common},
    }


def _indicator(row_id: str, value: str, derived: bool) -> dict[str, object]:
    return {"value": value, "kind": "file", "source_row_id": row_id, "derived": derived}


def _judgement(activity: str, compromise: str, refs: dict | None, indicators: list) -> dict:
    pack = _pack()
    if refs:
        pack.references = refs  # type: ignore[assignment]
    answer = {
        "activity_assessment": activity,
        "compromise_assessment": compromise,
        "indicators_and_techniques": indicators,
        "scope_and_pivots": [_UNREAD],
    }
    return _report(answer, [pack], "idx", "host", "web01", 0.0, 1.0, QueryBudget())


def test_decode_hex_powershell_and_one_derived_child() -> None:
    assert decode_cell(_HEX) == {"encoding": "hex_utf8", "decoded_text": _SHADOW}
    assert decode_cell(_NOISE) is None
    assert decode_cell(f"{_NOISE} {_HEX}")["decoded_text"] == _SHADOW
    command = "Get-Content C:\\Windows\\System32\\config\\SAM"
    encoded = base64.b64encode(command.encode("utf-16le")).decode("ascii")
    found = decode_cell(f"powershell -EncodedCommand {encoded}")
    assert found == {"encoding": "powershell_base64_utf16le", "decoded_text": command}
    pack = _pack()
    pack.references["R1"] = {
        "section": "Endpoint.Processes evidence",
        "row": {"cmd": _HEX, "args": f"-EncodedCommand {encoded}"},
        "index": "idx",
        "entity_type": "host",
        "entity": "web01",
    }
    assert enrich_derived_rows(pack) == 1
    assert pack.references["R1.dec"]["row"]["decoded_text"] == _SHADOW
    assert [key for key in pack.references if str(key).endswith(".dec")] == ["R1.dec"]


def test_sourcetype_tiers_census_reserve_and_coverage() -> None:
    names = ("Perfmon:*", "stream:http", "audit.log", "error-too_small", "table_io_waits")
    counts = ("1", "80", "12", "4", "9")
    ordered = [
        str(row["sourcetype"])
        for row in order_census_sourcetypes(
            [
                {"sourcetype": name, "events": count}
                for name, count in zip(names, counts, strict=True)
            ]
        )
    ]
    assert ordered == ["audit.log", "stream:http", "Perfmon:*", "error-too_small", "table_io_waits"]
    assert [sourcetype_signal_tier(name) for name in ordered] == [1, 1, 3, 3, 3]

    budget = QueryBudget(query_limit=20)
    budget.queries = budget.query_limit - CENSUS_QUERY_RESERVE

    def one_census(_spl: str, nth: int) -> QueryResult:
        if nth > 1:
            raise RuntimeError("census sampled past the query reserve")
        return _rows(("stream:http", "4"), ("Perfmon:*", "9"))

    collector = _script(budget, one_census)
    pack = _pack()
    collector._census_fallback(pack, dict.fromkeys(MODEL_ROOTS, "no_coverage"), None)
    assert len(collector.seen) == 1  # type: ignore[attr-defined]
    assert budget.queries < budget.query_limit
    assert {item["reason"] for item in pack.census_skips} == {"query_reserve"}

    by_model = {
        "Endpoint.Processes": _rows(("sysmon", "2")),
        "Authentication": QueryResult(("sourcetype",), (), False, 0.0, absent=True),
        "Network_Traffic": QueryResult(("sourcetype",), (), False, 0.0, error="socket down"),
        "Network_Resolution": QueryResult(("sourcetype",), (), False, 0.0),
        "Web": QueryResult(("sourcetype", "events"), (("access", "1"),), True, 0.0),
        "Intrusion_Detection": QueryResult(("sourcetype",), (), False, 0.0),
    }
    covered = _script(
        QueryBudget(),
        lambda spl, _nth: next(row for name, row in by_model.items() if f"datamodel={name}" in spl),
    )
    assert covered.coverage(_pack()) == {
        "processes": "ok",
        "authentication": "no_coverage",
        "network_traffic": "error",
        "network_resolution": "no_coverage",
        "web": "partial",
        "ids": "no_coverage",
    }


def test_effect_unread_scope_and_indicator_folding() -> None:
    cited = [_indicator("R1.dec", "/etc/shadow", True)]
    benign = _judgement("benign_activity", "confirmed", None, [])
    assert benign["activity_assessment"] == "benign_activity"
    assert benign["compromise_assessment"] == "none"
    assert benign["scope_and_pivots"][0]["status"] == "unread"
    success = effect_predicate(
        {"indicators_and_techniques": cited}, _audit_refs("success"), "host", "web01"
    )
    assert success["passed"] is True and success["effect"] == "audit_command_execution"
    failed_refs = _audit_refs("failed")
    failed = _judgement("malicious_activity", "confirmed", failed_refs, cited)
    assert (
        effect_predicate({"indicators_and_techniques": cited}, failed_refs, "host", "web01")[
            "passed"
        ]
        is False
    )
    assert failed["activity_assessment"] == "malicious_activity"
    assert failed["compromise_assessment"] == "attempted_or_unconfirmed"
    references = {
        "R2": {
            "section": "Endpoint.Processes evidence",
            "row": {"path": "C:/Windows/System32/config/SAM"},
        },
        **_audit_refs("success"),
    }
    valid, failures = verify_indicators(
        {
            "indicators_and_techniques": [
                _indicator("R2", "c:\\windows\\system32\\config\\sam", False),
                _indicator("R1.dec", "\\ETC\\SHADOW", True),
                _indicator("R2", "c:\\windows\\system32\\config\\ntds.dit", False),
            ]
        },
        references,
    )
    assert [item["value"] for item in valid] == [
        "c:\\windows\\system32\\config\\sam",
        "\\ETC\\SHADOW",
    ]
    assert len(failures) == 1 and "absent" in failures[0]
