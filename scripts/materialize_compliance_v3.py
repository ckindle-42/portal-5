#!/usr/bin/env python3
"""Materialize the V3 reasoning model from the immutable register and live corpus.

Two distinct jobs live here and are deliberately separated:

* **Source/graph materialization** (the default). It persists extracted
  register/internal data, anchors, atoms, expressions and relationship
  provenance. It emits **no coverage verdicts** — no lexical candidate filter,
  no synthetic boundary proof, no deterministic claim. The run is labelled
  ``v3-source-materialization`` and is not fresh acceptance evidence.
* **Assessment** (``--assess`` / ``assess=True``, explicit opt-in). It invokes
  the one shared assessment service with a pinned source snapshot. Because the
  measured council is expensive, this never happens implicitly: an offline
  materialization command must not silently become thousands of model calls.

Existing historical rows are preserved and keep their engine provenance.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pymupdf

from portal.modules.compliance.core.authority import classify
from portal.modules.compliance.core.cip_register import Register
from portal.modules.compliance.core.operator_profile import profile as _operator_profile


def _entity_id() -> str:
    return str(_operator_profile()["entity"]["id"])


def _entity_name() -> str:
    return str(_operator_profile()["entity"]["name"])


from portal.modules.compliance.core.engine import effective_parts
from portal.modules.compliance.core.ingest import read_sidecar
from portal.modules.compliance.core.internal_model import classify_document, extract_assertions
from portal.modules.compliance.core.models import (
    RelationshipAssertion,
    SourceDocument,
    SourceSection,
)
from portal.modules.compliance.core.obligations import decompose, expression_for
from portal.modules.compliance.core.provenance import text_hash
from portal.modules.compliance.core.repository import Repository
from portal.modules.compliance.core.temporal import now_iso

if TYPE_CHECKING:
    from portal.modules.compliance.core.determination import AssessmentContext


def _pdf_text(path: Path) -> str:
    with pymupdf.open(path) as document:  # type: ignore[no-untyped-call]
        return "\n".join(page.get_text("text") for page in document)


def _id(prefix: str, value: str) -> str:
    return prefix + hashlib.sha256(value.encode()).hexdigest()[:20]


def _anchor(repo: Repository, revision_id: str, label: str, text: str, *, role: str = "") -> str:
    section_id = _id("section-", revision_id + label)
    span_id = _id("span-", revision_id + label + text)
    repo.add_source_section(
        SourceSection(
            section_id=section_id,
            revision_id=revision_id,
            path=label,
            extractor="pymupdf",
            extractor_version=pymupdf.__version__,
            role=role,
        )
    )
    repo.add_source_span(span_id, section_id, 0, len(text), text_hash(text))
    return span_id


def _insert_relationship(repo: Repository, rel: RelationshipAssertion) -> None:
    try:
        repo.propose_relationship(rel)
    except Exception as exc:
        if "UNIQUE constraint failed" not in str(exc):
            raise


def _assess_materialized(
    repo: Repository,
    nodes: list[Any],
    *,
    kb_id: str,
    scope_text: str,
    effective_on: str,
    context: AssessmentContext | None,
) -> int:
    """Explicit assessment mode: run the shared service over a pinned snapshot.

    Only reached when the caller has opted in; it is the one place this script
    may make model calls.
    """
    from portal.modules.compliance.core.assessment import assess_part
    from portal.modules.compliance.core.assessment_source import (
        build_assessment_request,
        build_corpus_snapshot,
    )

    if context is None:
        from portal.modules.compliance.core.runtime_config import build_assessment_context
        from portal.modules.compliance.core.scope_derive import derive_scope

        scope, _ = derive_scope(kb_id)
        context = build_assessment_context(kb_id, scope, effective_on, "", repo)

    snapshot = build_corpus_snapshot(kb_id)
    assessed = 0
    for node in nodes:
        request = build_assessment_request(
            node.id, kb_id=kb_id, scope_text=scope_text, effective_on=effective_on
        )
        request.snapshot = snapshot
        assess_part(request, context)
        assessed += 1
    return assessed


def materialize(
    corpus: Path,
    valid_at: str,
    *,
    assess: bool = False,
    repository: Repository | None = None,
    context: AssessmentContext | None = None,
    kb_id: str = "operator_corpus",
    scope_text: str = "",
) -> dict[str, Any]:
    repo = repository or Repository()
    reg = Register.load()
    nodes = effective_parts(reg, valid_at)
    all_nodes = reg.nodes
    conn = repo._conn
    counts: dict[str, Any] = {
        "governing_nodes": 0,
        "atoms": 0,
        "internal_documents": 0,
        "internal_assertions": 0,
        "assessed_parts": 0,
        "claims_emitted": 0,
        "engine": "v3-assessment" if assess else "v3-source-materialization",
        "emits_coverage_claims": assess,
        "anchor_failures": [],
    }
    with repo._lock, conn:
        conn.execute(
            "INSERT OR IGNORE INTO entity_profiles(entity_id,name,org_id) VALUES (?,?,?)",
            (f"entity-{_entity_id()}", _entity_name(), "default"),
        )
        conn.execute(
            """INSERT OR IGNORE INTO scope_revisions(
                   scope_revision_id,entity_id,registered_functions_json,jurisdiction,
                   populations_json,status,valid_from,recorded_from,org_id)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                "scope-v3",
                f"entity-{_entity_id()}",
                json.dumps(["Transmission Owner", "Transmission Operator"]),
                "NERC",
                json.dumps(["high", "medium", "low"]),
                "candidate",
                valid_at,
                now_iso(),
                "default",
            ),
        )
        for standard in sorted(path.name for path in corpus.iterdir() if path.is_dir()):
            conn.execute(
                "INSERT OR IGNORE INTO asset_groups(group_id,entity_id,category,org_id) VALUES (?,?,?,?)",
                (_id("asset-group-", standard), f"entity-{_entity_id()}", standard, "default"),
            )

    standard_revisions = {}
    governing_anchors = {}
    register_lead_ins = {
        (node.standard, node.requirement): node.verbatim_text
        for node in all_nodes
        if node.granularity == "requirement"
    }
    lead_ins = dict(register_lead_ins)
    for standard in sorted({node.standard for node in all_nodes}):
        pdf = (
            Path(__file__).resolve().parents[1]
            / "portal/modules/compliance/data/cip_pdfs"
            / f"{standard.lower()}.pdf"
        )
        if not pdf.is_file():
            counts["anchor_failures"].append({"standard": standard, "error": "source PDF missing"})
            continue
        raw = pdf.read_bytes()
        # Parts whose requirement has no register-level node (table headers
        # the register build omitted) still inherit a lead-in — take it from
        # the pinned PDF itself, so modality is never silently "proposed".
        from portal.modules.compliance.core.cip_extract import _leadins as _pdf_leadins

        with pymupdf.open(stream=raw, filetype="pdf") as document:  # type: ignore[no-untyped-call]
            doc_text = "\n".join(page.get_text() for page in document)
        for req, (lead, _vrf, _th) in _pdf_leadins(doc_text).items():
            lead_ins.setdefault((standard, req), lead)
        logical_id = f"NERC/{standard}"
        repo.upsert_source_document(
            SourceDocument(logical_id, standard, "NERC", "regulatory_standard", "United States")
        )
        revision = repo.add_document_revision(
            logical_id, str(pdf.resolve()), raw, binding_effect="regulatory"
        )
        standard_revisions[standard] = revision.revision_id
        with repo._lock, conn:
            conn.execute(
                "INSERT OR IGNORE INTO standard_revisions(revision_id,logical_id,family,version,org_id) VALUES (?,?,?,?,?)",
                (
                    revision.revision_id,
                    logical_id,
                    standard.rsplit("-", 1)[0],
                    standard.rsplit("-", 1)[1],
                    "default",
                ),
            )
            conn.execute(
                "INSERT OR IGNORE INTO authority_assertions(assertion_id,revision_id,source_kind,binding_effect,approval_status,verified_at,org_id) VALUES (?,?,?,?,?,?,?)",
                (
                    _id("authority-", revision.revision_id),
                    revision.revision_id,
                    classify("shall", binding_effect="regulatory"),
                    "regulatory",
                    "verified",
                    now_iso(),
                    "default",
                ),
            )

    for node in all_nodes:
        revision_id = standard_revisions.get(node.standard)
        if not revision_id:
            continue
        anchor_id = _anchor(
            repo, revision_id, node.id, node.verbatim_text, role="REGULATORY_REQUIREMENT"
        )
        governing_anchors[node.id] = anchor_id
        with repo._lock, conn:
            conn.execute(
                "INSERT OR IGNORE INTO requirement_nodes(node_id,standard_revision_id,requirement,part,logical_lineage_id,org_id) VALUES (?,?,?,?,?,?)",
                (
                    node.id,
                    revision_id,
                    node.requirement,
                    node.part,
                    f"{node.standard.rsplit('-', 1)[0]}:{node.requirement}:{node.part}",
                    "default",
                ),
            )
        atoms = decompose(
            node.id,
            node.verbatim_text,
            lead_in=lead_ins.get((node.standard, node.requirement), "")
            if node.granularity == "part"
            else "",
            anchor_ids=[anchor_id],
        )
        repo.replace_obligation_derivation(
            node.id,
            [a.to_record() for a in atoms],
            expression_for(atoms, node.verbatim_text),
            expression_id=_id("expr-", node.id),
        )
        # 'identified in Part 2.1' becomes an explicit dependency row
        base_id = node.id.rsplit(" Part ", 1)[0]
        known = {row[0] for row in conn.execute("SELECT node_id FROM requirement_nodes").fetchall()}
        for atom in atoms:
            for ref in atom.depends_on:
                target = f"{base_id} {ref}"
                if target not in known or target == node.id:
                    continue
                repo.add_obligation_dependency(
                    _id("dep-", node.id + atom.atom_id + ref),
                    node.id,
                    atom.atom_id,
                    depends_on_node_id=target,
                    depends_on_ref=ref,
                )
        counts["governing_nodes"] += 1
        counts["atoms"] += len(atoms)

    # Register supersession: a node the current register no longer carries
    # (its extraction changed — e.g. CIP-008-6 R3 became Parts 3.1/3.2) must
    # not keep stale derived rows beside fresh ones. A node is an orphan when
    # it is not in the register while its standard is a register standard —
    # duties from non-register pipelines (CIP-007-7.1) are untouched, whatever
    # revision id scheme they scope to.
    register_node_ids = {node.id for node in all_nodes}
    register_standards = {node.standard for node in all_nodes}
    orphan_rows = conn.execute("SELECT node_id FROM requirement_nodes").fetchall()
    orphans = []
    for (node_id,) in orphan_rows:
        if node_id in register_node_ids:
            continue
        m = re.match(r"(CIP-\d{3}-[\w.]+)\s", node_id + " ")
        if m and m.group(1) in register_standards:
            orphans.append(node_id)
    with repo._lock, conn:
        for node_id in orphans:
            conn.execute("DELETE FROM effectivity_assertions WHERE node_id = ?", (node_id,))
            conn.execute("DELETE FROM obligation_dependencies WHERE node_id = ?", (node_id,))
            conn.execute("DELETE FROM obligation_atoms WHERE node_id = ?", (node_id,))
            conn.execute("DELETE FROM obligation_expressions WHERE node_id = ?", (node_id,))
            conn.execute("DELETE FROM requirement_nodes WHERE node_id = ?", (node_id,))
    if orphans:
        counts["orphaned_register_nodes_removed"] = orphans

    # Placeholder definitions are deleted and never re-created (foundation
    # P3): a defined term is either a verbatim sourced definition (an inline
    # definitions section) or an explicit missing-definition result carried on
    # the governing bundle (definitions_disposition=external_glossary). A
    # fabricated 'Canonical NERC defined term' body is neither.
    with repo._lock, conn:
        conn.execute("DELETE FROM definitions WHERE body LIKE 'Canonical NERC defined term:%'")

    sidecar = read_sidecar()
    internal_by_standard: dict[str, list[dict[str, Any]]] = {}
    for path in sorted(corpus.rglob("*.pdf")):
        logical_id = str(path.relative_to(corpus))
        text = _pdf_text(path)
        revisions = repo.revisions_for_logical_id(logical_id)
        if revisions:
            revision = revisions[-1]
        else:
            kind = classify_document(text)
            repo.upsert_source_document(
                SourceDocument(logical_id, path.stem, _entity_name(), kind, "internal")
            )
            revision = repo.add_document_revision(
                logical_id,
                str(path.resolve()),
                path.read_bytes(),
                binding_effect="internally_mandatory",
            )
        if not text.strip():
            counts["anchor_failures"].append({"document": logical_id, "error": "empty extraction"})
            continue
        anchor_id = _anchor(repo, revision.revision_id, "document", text)
        kind = classify_document(text)
        meta = sidecar.get(logical_id, sidecar.get(path.name, {}))
        standard = meta.get("standard_hint") or (
            path.parent.name if re.fullmatch(r"CIP-\d{3}", path.parent.name) else ""
        )
        control_id = _id("control-", revision.revision_id)
        with repo._lock, conn:
            if kind != "evidence_artifact":
                conn.execute(
                    "DELETE FROM evidence_artifacts WHERE revision_id=?", (revision.revision_id,)
                )
            conn.execute(
                "INSERT OR IGNORE INTO internal_controls(control_id,revision_id,title,org_id) VALUES (?,?,?,?)",
                (control_id, revision.revision_id, f"{kind}: {path.stem}", "default"),
            )
            conn.execute(
                "INSERT OR IGNORE INTO activities(activity_id,control_id,cadence,org_id) VALUES (?,?,?,?)",
                (
                    _id("activity-", revision.revision_id),
                    control_id,
                    "as specified in controlled text",
                    "default",
                ),
            )
            conn.execute(
                "INSERT OR IGNORE INTO roles(role_id,name,org_id) VALUES (?,?,?)",
                (
                    _id("role-", path.parent.name),
                    f"{path.parent.name} responsible owner",
                    "default",
                ),
            )
            conn.execute(
                "INSERT OR IGNORE INTO systems(system_id,name,org_id) VALUES (?,?,?)",
                (
                    _id("system-", path.parent.name),
                    f"{path.parent.name} applicable systems",
                    "default",
                ),
            )
            conn.execute(
                "INSERT OR IGNORE INTO evidence_specs(spec_id,control_id,description,org_id) VALUES (?,?,?,?)",
                (
                    _id("evidence-", revision.revision_id),
                    control_id,
                    "Evidence required by the controlled document",
                    "default",
                ),
            )
            if kind == "evidence_artifact":
                conn.execute(
                    "INSERT OR IGNORE INTO evidence_artifacts(artifact_id,spec_id,period,revision_id,org_id) VALUES (?,?,?,?,?)",
                    (
                        _id("artifact-", revision.revision_id),
                        _id("evidence-", revision.revision_id),
                        "document control period",
                        revision.revision_id,
                        "default",
                    ),
                )
        assertions = extract_assertions(revision.revision_id, text, anchor_id=anchor_id)
        entry = {
            "revision": revision,
            "anchor_id": anchor_id,
            "control_id": control_id,
            "text": text,
            "assertions": assertions,
            "standard": standard,
        }
        internal_by_standard.setdefault(standard, []).append(entry)
        counts["internal_documents"] += 1
        counts["internal_assertions"] += len(assertions)

    # ── graph materialization only; no candidate ranking, no boundary proof,
    # no verdict. The lexical candidate-filter + assess_atom + record_claim
    # path that used to live here is retired (brief §6).
    run_id = repo.record_analysis_run(
        {
            "valid_at": valid_at,
            "corpus": str(corpus.resolve()),
            "engine": counts["engine"],
            "emits_coverage_claims": assess,
        }
    )
    for node in nodes:
        anchor = governing_anchors.get(node.id)
        if not anchor:
            continue
        standard_base = node.standard.rsplit("-", 1)[0]
        eligible = internal_by_standard.get(standard_base, [])
        for doc in eligible:
            rel_id = _id("rel-", node.id + doc["control_id"])
            _insert_relationship(
                repo,
                RelationshipAssertion(
                    rel_id,
                    "IMPLEMENTS",
                    node.id,
                    standard_revisions[node.standard],
                    doc["control_id"],
                    doc["revision"].revision_id,
                    standard_base,
                    [{"governing_anchor_id": anchor, "internal_anchor_id": doc["anchor_id"]}],
                    status="proposed",
                    rationale="content-derived candidate; determination does not depend on approval",
                    # P4 quarantine: folder-scoped candidates are discovery-only.
                    derivation="folder_cartesian",
                ),
            )
            for rel_type, ref in (
                ("PERFORMED_BY", _id("role-", Path(doc["revision"].alias_path).parent.name)),
                ("APPLIES_TO", _id("system-", Path(doc["revision"].alias_path).parent.name)),
                ("EVIDENCED_BY", _id("evidence-", doc["revision"].revision_id)),
                ("HAS_ACTIVITY", _id("activity-", doc["revision"].revision_id)),
            ):
                _insert_relationship(
                    repo,
                    RelationshipAssertion(
                        _id("rel-", doc["control_id"] + rel_type + ref),
                        rel_type,
                        doc["control_id"],
                        doc["revision"].revision_id,
                        ref,
                        None,
                        standard_base,
                        [{"internal_anchor_id": doc["anchor_id"]}],
                        status="proposed",
                        derivation="folder_placeholder_org",
                    ),
                )

    if assess:
        counts["assessed_parts"] = _assess_materialized(
            repo,
            nodes,
            kb_id=kb_id,
            scope_text=scope_text,
            effective_on=valid_at,
            context=context,
        )
        counts["claims_emitted"] = counts["assessed_parts"]

    table_names = (
        "obligation_atoms",
        "obligation_expressions",
        "definitions",
        "authority_assertions",
        "internal_controls",
        "activities",
        "roles",
        "systems",
        "evidence_specs",
        "evidence_artifacts",
        "analysis_runs",
        "claims",
        "claim_evidence",
        "findings",
        "work_items",
        "change_scenarios",
        "scope_revisions",
        "asset_groups",
    )
    counts["tables"] = {
        name: conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0] for name in table_names
    }
    counts["run_id"] = run_id
    counts["foreign_key_violations"] = [
        tuple(row) for row in conn.execute("PRAGMA foreign_key_check")
    ]
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--valid-at", required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--assess",
        action="store_true",
        help=(
            "explicit assessment mode: invoke the shared assessment service with a "
            "pinned snapshot (may make model calls). Default is source/graph "
            "materialization only."
        ),
    )
    parser.add_argument("--kb-id", default="operator_corpus")
    parser.add_argument("--scope", default="")
    args = parser.parse_args(argv)
    result = materialize(
        args.corpus.resolve(),
        args.valid_at,
        assess=args.assess,
        kb_id=args.kb_id,
        scope_text=args.scope,
    )
    payload = json.dumps(result, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n")
    print(payload)
    return 1 if result["anchor_failures"] or result["foreign_key_violations"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
