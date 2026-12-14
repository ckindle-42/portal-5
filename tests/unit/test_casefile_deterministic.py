import base64
from collections.abc import Callable

from portal.modules.security.core.casefile.decoder import decode_cell
from portal.modules.security.core.casefile.engine import _report, effect_predicate
from portal.modules.security.core.casefile.evidence import (
    CENSUS_QUERY_RESERVE,
    MODEL_ROOTS,
    RENDERED_RAW_CHARS,
    EvidenceCollector,
    EvidencePack,
    QueryBudget,
    QueryResult,
    _collapse_host_leads,
    enrich_derived_rows,
    extract_xml_event_fields,
    order_census_sourcetypes,
    sourcetype_signal_tier,
)
from portal.modules.security.core.casefile.pivots import PivotRequest, PivotRunner, parse_requests
from portal.modules.security.core.casefile.reader import _json_object, verify_indicators
from portal.modules.security.core.casefile.scope import (
    _KINDS,
    ASSOCIATION_NOTE,
    ASSOCIATION_STATUS,
    _kind,
)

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


def test_v4_outer_json_xml_raw_row_and_grounded_pivots() -> None:
    plan_json = (
        '{"action":"pivot","hypotheses":["Malicious: C2"],"discriminating_question":"C2?",'
        '"pivot_requests":[{"tool":"pivot_network_peer","row_id":"R1","key":"_raw"}]}'
    )
    parsed = _json_object(f"```json\n{plan_json}\n```", "plan")
    assert parsed["action"] == "pivot" and len(parsed["pivot_requests"]) == 1

    xml_raw = (
        "<Event><System><EventID>19</EventID></System><EventData>"
        "<Data Name='Image'>C:\\Windows\\System32\\wbem\\WmiPrvSE.exe</Data>"
        "<Data Name='Consumer'>AtomicConsumer</Data></EventData></Event>" + ("X" * 400)
    )
    extracted = extract_xml_event_fields({"sourcetype": "XmlWinEventLog", "_raw": xml_raw})
    assert extracted["EventCode"] == "19" and extracted["Consumer"] == "AtomicConsumer"
    pack = _pack()
    pack.add_rows(
        "Raw lead sample: fast.log",
        [{"_raw": ("A" * 300) + " 172.19.131.174 -> 10.0.0.5"}],
        1,
    )
    ref = pack.references["R1"]
    assert "172.19.131.174" in ref["raw_row"]["_raw"]
    assert len(ref["row"]["_raw"]) <= RENDERED_RAW_CHARS + 3
    assert "raw_row" not in str(pack.public())

    reqs = parse_requests(
        {
            "pivot_requests": [
                {
                    "tool": "pivot_network_peer",
                    "row_id": "R1",
                    "key": "_raw",
                    "filter_term": "172.19.131.174",
                },
                {
                    "tool": "pivot_network_peer",
                    "row_id": "R1",
                    "key": "_raw",
                    "filter_term": "9.9.9.9",
                },
            ]
        },
        pack.references,
    )
    assert len(reqs) == 1 and reqs[0].value == "172.19.131.174"

    spls: list[str] = []

    def _capture(spl: str, _name: str) -> QueryResult:
        spls.append(spl)
        return _rows()

    runner = PivotRunner(_script(QueryBudget(), _capture), pack, None)
    runner._sourcetype_slice(PivotRequest("pivot_sourcetype_slice", "R1", "s", "/dnsmasq.log"))
    assert any('source="*/dnsmasq.log"' in s for s in spls)
    spls.clear()
    runner._sourcetype_slice(
        PivotRequest(
            "pivot_sourcetype_slice",
            "R1",
            "s",
            "WinEventLog:Microsoft-Windows-Sysmon/Operational",
        )
    )
    assert any('sourcetype="WinEventLog:Microsoft-Windows-Sysmon/Operational"' in s for s in spls)


def test_v4_fqdn_collapse_account_scope_and_multi_row_grounding() -> None:
    leads = {
        ("host", "wrk-abungst"): {
            "entity_type": "host",
            "entity": "wrk-abungst",
            "rank_signals": (1, 0),
            "hypotheses": [{"query_id": "H1", "statement": "s1"}],
        },
        ("host", "wrk-abungst.frothly.local"): {
            "entity_type": "host",
            "entity": "wrk-abungst.frothly.local",
            "rank_signals": (2, 0),
            "hypotheses": [{"query_id": "H2", "statement": "s2"}],
        },
        ("host", "a.corp.local"): {
            "entity_type": "host",
            "entity": "a.corp.local",
            "rank_signals": (1, 0),
            "hypotheses": [],
        },
        ("host", "a.lab.local"): {
            "entity_type": "host",
            "entity": "a.lab.local",
            "rank_signals": (1, 0),
            "hypotheses": [],
        },
    }
    _collapse_host_leads(leads)
    assert ("host", "wrk-abungst.frothly.local") in leads and ("host", "wrk-abungst") not in leads
    assert "wrk-abungst" in leads[("host", "wrk-abungst.frothly.local")].get("aliases", [])
    assert ("host", "a.corp.local") in leads and ("host", "a.lab.local") in leads

    assert _kind("user") == "account" and _kind("account") == "account"
    assert "account" in _KINDS and "unsupported_xyz" not in _KINDS
    assert ASSOCIATION_STATUS == "indicator_associated" and "compromise" in ASSOCIATION_NOTE.lower()

    multi_refs = {
        "R1": {
            "section": "Raw lead sample: error.log",
            "row": {"sourcetype": "apache:error", "msg": "connect 1.2.3.4:4444"},
        },
        "R2": {
            "section": "Pivot pivot_network_peer: 1.2.3.4",
            "row": {"sourcetype": "stream:tcp", "dst": "1.2.3.4"},
        },
    }
    corroborated = _judgement(
        "malicious_activity",
        "confirmed",
        multi_refs,
        [_indicator("R1", "1.2.3.4", False), _indicator("R2", "1.2.3.4", False)],
    )
    assert corroborated["citation_gate"]["passed"] is True
    assert corroborated["compromise_assessment"] == "confirmed"

    same_source_probes = {
        "R1": {
            "section": "Raw lead sample: access.log",
            "row": {
                "sourcetype": "access_combined",
                "uri": "/cgi-bin/.%2e/etc/passwd",
                "status": "404",
            },
        },
        "R2": {
            "section": "Raw lead sample: access.log",
            "row": {
                "sourcetype": "access_combined",
                "uri": "/cgi-bin/.%2e/etc/shadow",
                "status": "404",
            },
        },
    }
    rejected = _judgement(
        "malicious_activity",
        "confirmed",
        same_source_probes,
        [
            _indicator("R1", "/cgi-bin/.%2e/etc/passwd", False),
            _indicator("R2", "/cgi-bin/.%2e/etc/shadow", False),
        ],
    )
    assert rejected["citation_gate"]["passed"] is True
    assert rejected["compromise_assessment"] == "attempted_or_unconfirmed"

    ungrounded = _judgement(
        "malicious_activity",
        "confirmed",
        multi_refs,
        [_indicator("R1", "hallucinated_ioc", False), _indicator("R2", "1.2.3.4", False)],
    )
    assert ungrounded["citation_gate"]["passed"] is False
    assert ungrounded["compromise_assessment"] == "attempted_or_unconfirmed"
