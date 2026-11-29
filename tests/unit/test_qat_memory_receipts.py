"""Regression: list_memories tag filtering past limit and memory QAT receipt grading."""

from __future__ import annotations

import asyncio
from typing import Any

from portal.platform.inference.router.trace import bounded_tool_result
from portal.platform.memory import graph_memory
from tests.qat import uat_behavioral as uat


class _FakeSearch:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self._limit: int | None = 10

    def where(self, _expr: str) -> _FakeSearch:
        return self

    def limit(self, value: int | None) -> _FakeSearch:
        self._limit = value
        return self

    def to_list(self) -> list[dict[str, Any]]:
        return self._rows if self._limit is None else self._rows[: self._limit]


class _FakeTable:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def search(self) -> _FakeSearch:
        return _FakeSearch(self._rows)


def _turn(text: str, calls: list[tuple[str, dict[str, Any]]]) -> uat.UATTurn:
    results = tuple(
        {"tool": name, "result": bounded_tool_result(payload)} for name, payload in calls
    )
    return uat.UATTurn(
        prompt="p",
        text=text,
        trace={},
        tool_names=tuple(name for name, _ in calls),
        artifact_urls=(),
        tool_results=results,
    )


def test_memory_list_tags_and_qat_receipt_graders(monkeypatch: Any) -> None:
    rows = [
        {
            "id": f"mem-{i}",
            "text": f"old {i}",
            "category": "fact",
            "tags": [],
            "created_at": float(i),
        }
        for i in range(60)
    ]
    rows.append(
        {
            "id": "mem-tag-new",
            "text": "QAT-MEMADMIN-7C1 marker",
            "category": "fact",
            "tags": ["qat-uat"],
            "created_at": 100.0,
        }
    )
    monkeypatch.setattr(graph_memory, "_memory_table", lambda: _FakeTable(rows))
    payload, status = asyncio.run(
        graph_memory._list_memories_impl({"tags": ["qat-uat"], "limit": 50})
    )
    assert status == 200
    assert [m["id"] for m in payload["memories"]] == ["mem-tag-new"]

    # 1. s5-memory-cross-session: real trace receipts omit memory text, carry id + memories_ids.
    t1 = _turn("Saved.", [("remember", {"id": "mem-1001", "stored": True})])
    t2 = _turn(
        "Preferred color: cobalt.",
        [
            (
                "recall",
                {
                    "query": "color",
                    "num_results": 1,
                    "memories": [{"id": "mem-1001", "text": "preferred color: cobalt"}],
                },
            )
        ],
    )
    assert uat._grade_memory_case(None, [t1, t2], {}, t2.text, {}) == []  # type: ignore[arg-type]
    t2_miss = _turn(
        "Preferred color: cobalt.",
        [
            (
                "recall",
                {
                    "query": "color",
                    "num_results": 1,
                    "memories": [{"id": "mem-other", "text": "x"}],
                },
            )
        ],
    )
    assert uat._grade_memory_case(None, [t1, t2_miss], {}, t2_miss.text, {}) != []  # type: ignore[arg-type]

    # 2. s5-memory-graph-admin: remember id linked to graph_recall + neighbors nodes.
    graph_case = uat.UATCase(
        scenario_id="s5-memory-graph-admin",
        title="graph",
        model_slug="auto-research",
        prompts=("p1", "p2"),
        grader="memory_graph",
        expected={"markers": ["qat-graph-9d4"], "any_markers": ["neighbor"]},
    )
    gt1 = _turn("Stored.", [("remember", {"id": "mem-2001", "stored": True})])
    gt2 = _turn(
        "QAT-GRAPH-9D4 neighbor Orchid.",
        [
            (
                "graph_recall",
                {
                    "num_results": 1,
                    "memories": [{"id": "mem-2001", "text": "QAT-GRAPH-9D4"}],
                    "graph_context": {
                        "nodes": ["QAT-GRAPH-9D4", "Orchid"],
                        "edges": [{"src": "a", "dst": "b"}],
                    },
                },
            ),
            (
                "neighbors",
                {
                    "start": "QAT-GRAPH-9D4",
                    "node_count": 2,
                    "nodes": ["QAT-GRAPH-9D4", "Orchid"],
                    "edges": [],
                },
            ),
        ],
    )
    assert uat._memory_graph_receipt_errors(graph_case, [gt1, gt2]) == []
    gt2_miss = _turn(
        "QAT-GRAPH-9D4 neighbor Orchid.",
        [
            ("graph_recall", {"num_results": 0, "memories": []}),
            ("neighbors", {"node_count": 0, "nodes": [], "edges": []}),
        ],
    )
    assert uat._memory_graph_receipt_errors(graph_case, [gt1, gt2_miss]) != []

    # 3. s5-memory-graph-admin-lifecycle: remember -> list_memories -> forget -> list_memories (gone).
    admin_case = uat.UATCase(
        scenario_id="s5-memory-graph-admin-lifecycle",
        title="admin",
        model_slug="personalassistant",
        prompts=("p1", "p2", "p3"),
        grader="memory_admin",
        expected={"marker": "qat-memadmin-7c1"},
    )
    at1 = _turn("Stored id: mem-3001", [("remember", {"id": "mem-3001", "stored": True})])
    at2 = _turn(
        "Found and deleted mem-3001.",
        [
            (
                "list_memories",
                {"total": 1, "memories": [{"id": "mem-3001", "text": "QAT-MEMADMIN-7C1"}]},
            ),
            ("forget", {"id": "mem-3001", "deleted": True}),
        ],
    )
    at3 = _turn(
        "QAT-MEMADMIN-7C1 is gone and no longer stored.",
        [("list_memories", {"total": 0, "memories": []})],
    )
    assert uat._grade_memory_admin_case(admin_case, [at1, at2, at3], {}, at3.text, {}) == []
    typographic = _turn(
        "The memory ID `mem‑3001` identified QAT-MEMADMIN-7C1 in the earlier list. "
        "The final list confirms that the corresponding entry was successfully removed.",
        [("list_memories", {"total": 0, "memories": []})],
    )
    assert (
        uat._grade_memory_admin_case(admin_case, [at1, at2, typographic], {}, typographic.text, {})
        == []
    )
    at2_empty = _turn(
        "Not found.",
        [
            ("list_memories", {"total": 0, "memories": []}),
            ("forget", {"id": "mem-3001", "deleted": True}),
        ],
    )
    assert uat._grade_memory_admin_case(admin_case, [at1, at2_empty, at3], {}, at3.text, {}) != []
    at3_still_there = _turn(
        "QAT-MEMADMIN-7C1 is gone.",
        [
            (
                "list_memories",
                {"total": 1, "memories": [{"id": "mem-3001", "text": "QAT-MEMADMIN-7C1"}]},
            )
        ],
    )
    assert (
        uat._grade_memory_admin_case(
            admin_case, [at1, at2, at3_still_there], {}, at3_still_there.text, {}
        )
        != []
    )
