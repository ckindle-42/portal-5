"""Typed obligations and their five elements, read from the register and the atom store."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from portal.modules.compliance.core import cip_register

_DATA = Path(__file__).resolve().parents[2] / "data"
#: The curated requirement corpus replaces the register's verbatim text once committed.
CURATED_CORPUS = _DATA / "curated" / "nerc_cip_requirements_v1.json"


class GapAnalysisError(RuntimeError):
    """The gap analysis cannot proceed with this store or configuration."""


@dataclass(frozen=True)
class RequirementText:
    node_id: str
    standard_revision_id: str
    verbatim_text: str
    measure_text: str
    applicable_systems: str
    source: str


@lru_cache(maxsize=1)
def _curated_nodes() -> dict[str, dict[str, Any]]:
    if not CURATED_CORPUS.is_file():
        return {}
    loaded = json.loads(CURATED_CORPUS.read_text(encoding="utf-8"))
    rows = loaded.get("nodes") if isinstance(loaded, dict) and "nodes" in loaded else loaded
    if isinstance(rows, dict):
        return {str(key): dict(value) for key, value in rows.items()}
    return {str(row["id"]): dict(row) for row in rows or []}


def _field(row: dict[str, Any], name: str) -> str:
    return str(row.get(name) or "").strip()


def requirement_text(node_id: str) -> RequirementText:
    """The authoritative text of one Part: the curated corpus when it is committed, else the register."""
    curated = _curated_nodes().get(node_id)
    if curated is not None:
        missing = [key for key in ("standard", "verbatim_text") if not _field(curated, key)]
        if missing:
            raise GapAnalysisError(f"curated corpus row {node_id!r} lacks {', '.join(missing)}")
        return RequirementText(
            node_id=node_id,
            standard_revision_id=_field(curated, "standard"),
            verbatim_text=_field(curated, "verbatim_text"),
            measure_text=_field(curated, "measure_text"),
            applicable_systems=_field(curated, "applicable_systems"),
            source="curated",
        )
    node = cip_register.node_index().get(node_id)
    if node is None:
        raise GapAnalysisError(f"the register carries no requirement node {node_id!r}")
    return RequirementText(
        node_id=node.id,
        standard_revision_id=node.standard,
        verbatim_text=node.verbatim_text,
        measure_text=node.measure_text,
        applicable_systems=node.applicable_systems,
        source="register",
    )


def _distinct(values: Any) -> list[str]:
    return list(dict.fromkeys(str(v).strip() for v in values if str(v).strip()))


def _json_list(raw: Any) -> list[str]:
    loaded = json.loads(str(raw or "[]"))
    return [str(item) for item in loaded] if isinstance(loaded, list) else []


def atoms_for(repo: Any, node_id: str) -> list[dict[str, Any]]:
    rows = repo._conn.execute(
        """SELECT atom_id, actor, deadline_cadence, conditions_json, exceptions_json,
                  evidence_expectation, clause_text
           FROM obligation_atoms WHERE node_id = ? ORDER BY atom_id""",
        (node_id,),
    ).fetchall()
    return [dict(zip(row.keys(), tuple(row), strict=True)) for row in rows]


def requirement_actors(repo: Any, node_ids: list[str]) -> list[str]:
    """Every actor the atoms of these Parts name, in Part order."""
    return [str(atom["actor"]) for node_id in node_ids for atom in atoms_for(repo, node_id)]


def _majority(values: list[str]) -> str:
    """The value most of ``values`` name, or "" when the lead is tied or nothing is named."""
    counts = Counter(value for value in values if value)
    leaders = [value for value, count in counts.items() if count == max(counts.values(), default=0)]
    return leaders[0] if len(leaders) == 1 and counts[leaders[0]] else ""


def duty_holder(part_actors: list[str], requirement_actors: list[str]) -> str:
    """The actor most of a Part's atoms name, else the requirement's: a clause subject is not a duty-holder."""
    return _majority(part_actors) or _majority(requirement_actors)


def elements_for(
    text: RequirementText, atoms: list[dict[str, Any]], requirement_actors: list[str]
) -> dict[str, str]:
    """Element name -> the words of the obligation that state it ("" when it states none)."""
    conditions = [c for atom in atoms for c in _json_list(atom["conditions_json"])]
    exceptions = [e for atom in atoms for e in _json_list(atom["exceptions_json"])]
    expectations = _distinct(atom["evidence_expectation"] for atom in atoms)
    return {
        "applicability": " ".join(_distinct([text.applicable_systems, *conditions, *exceptions])),
        "actor": duty_holder([str(atom["actor"]) for atom in atoms], requirement_actors),
        "action": text.verbatim_text.strip(),
        "timeframe": " ".join(_distinct(atom["deadline_cadence"] for atom in atoms)),
        "evidence": " ".join(_distinct([text.measure_text, *expectations])),
    }


def text_hash(text: RequirementText, elements: dict[str, str]) -> str:
    basis = json.dumps({"text": text.verbatim_text, "elements": elements}, sort_keys=True)
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()
