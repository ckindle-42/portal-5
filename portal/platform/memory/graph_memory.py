"""Portal 5 — Temporal knowledge-graph memory (replaces the flat vector store).

This module owns ALL memory endpoints. ``remember`` extracts entities/relations
and populates the graph on write; ``recall`` is graph-aware (vector seed +
relation expansion). ``memory_mcp.py`` registers these and no longer holds any
flat-vector recall logic.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import lancedb
import pyarrow as pa  # type: ignore[import-untyped]  # pyarrow ships no stubs/py.typed
from prometheus_client import Counter
from starlette.requests import Request
from starlette.responses import JSONResponse

from portal.platform.embedding.client import EmbeddingClient
from portal.platform.embedding.contract import NATIVE_DIM, Role, Task
from portal.platform.lance_guard import list_all_table_names
from portal.platform.mcp_host import eval_scope

LANCE_DIR = os.environ.get("PORTAL5_LANCE_DIR", "/Volumes/data01/portal5_lance")
# EmbeddingGemma 2 (:8946; containers set EG2_EMBEDDING_URL). Memory recall is asymmetric
# retrieval: stored memories and entity names embed as SEARCH documents, lookups as queries.
EMBEDDING_DIM = NATIVE_DIM
# Cosine floor for recalled memories, measured by the memory_recall_floor probe on EG2 SEARCH
# vectors: the highest floor that keeps every query's gold memory (recall_any 0.975 at top-4).
RECALL_FLOOR = float(os.environ.get("MEMORY_RECALL_FLOOR", "0.60"))
DEFAULT_USER = "default"


def _q(value: object) -> str:
    """Quote a value for a LanceDB filter string: single quotes doubled, so user-derived
    names, ids and scopes can never close the literal and change the filter."""
    return str(value).replace("'", "''")


def _user() -> str:
    """The memory owner for this call: the WFE run under an evaluation scope, else the
    operator. Every read and write goes through it, so a scoped call can neither see nor
    change the operator's memories (and entity expansion never crosses users)."""
    scope = eval_scope.EVAL_SCOPE.get()
    return scope["run"] if scope else DEFAULT_USER


MEMORY_TABLE = "memory"
ENTITIES_TABLE = "memory_entities"
RELATIONS_TABLE = "memory_relations"
OLLAMA_CHAT = os.environ.get("OLLAMA_CHAT_URL", "http://portal-pipeline:9099/ollama/api/chat")
# Small, fast, installed — entity/relation extraction runs on every write.
EXTRACT_MODEL = os.environ.get("MEMORY_EXTRACT_MODEL", "gemma4:e4b-it-qat-ctx8k")
_MAX_NODES = int(os.environ.get("MEMORY_GRAPH_MAX_NODES", "200"))
_NAME_RE = re.compile(r"^[^'\"\\]{1,200}$")
# Unfilled placeholders ({line_count}, <output_of_previous_step>); angle form needs an underscore so HTML tags pass.
_PLACEHOLDER_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}|<[A-Za-z_][A-Za-z0-9_]*_[A-Za-z0-9_]*>")
logger = logging.getLogger(__name__)


def unfilled_placeholder(text: str) -> str | None:
    """Return the first unfilled template placeholder in a memory text, else None."""
    match = _PLACEHOLDER_RE.search(text)
    return match.group(0) if match else None


_EXTRACT_FAILURES = Counter(
    "portal5_memory_extract_failures",
    "Graph-memory extraction failures by reason.",
    ("reason",),
)

_db: Any = None
_tables: dict[str, Any] = {}
_client = EmbeddingClient()


class StoreSpaceMismatchError(RuntimeError):
    """The stored vectors are not in the space this module embeds into."""


def _open_checked(db: Any, name: str) -> Any:
    """Open an existing table, refusing one whose vectors are another dimension: a store left at
    1024d by the retired :8917 embedder must be re-embedded, never queried with 768d vectors."""
    tbl = db.open_table(name)
    if "vector" not in tbl.schema.names:
        return tbl
    vec = tbl.schema.field("vector").type
    if getattr(vec, "list_size", EMBEDDING_DIM) != EMBEDDING_DIM:
        raise StoreSpaceMismatchError(
            f"{name} holds {vec.list_size}d vectors, this build embeds {EMBEDDING_DIM}d: "
            "run `python -m portal.platform.memory.reembed`"
        )
    return tbl


def _conn() -> Any:
    global _db
    if _db is None:
        from portal.platform.lance_guard import require_lance_dir

        require_lance_dir(LANCE_DIR)
        os.makedirs(LANCE_DIR, exist_ok=True)
        _db = lancedb.connect(LANCE_DIR)
    return _db


def _ensure_columns(tbl: Any, fields: list[Any]) -> Any:
    """Add nullable columns an older store lacks; no-op once present."""
    missing = pa.schema([f for f in fields if f.name not in tbl.schema.names])
    if len(missing):
        tbl.add_columns(missing)  # mutates in place; returns a result object, not the table
    return tbl


def _memory_table() -> Any:
    if "mem" not in _tables:
        db = _conn()
        schema = pa.schema(
            [
                pa.field("id", pa.string()),
                pa.field("user_id", pa.string()),
                pa.field("text", pa.string()),
                pa.field("category", pa.string()),
                pa.field("tags", pa.list_(pa.string())),
                pa.field("vector", pa.list_(pa.float32(), EMBEDDING_DIM)),
                pa.field("embedding_version", pa.string()),
                pa.field("created_at", pa.float64()),
                pa.field("last_accessed_at", pa.float64()),
                pa.field("access_count", pa.int64()),
                pa.field("superseded_at", pa.float64()),
                pa.field("superseded_by", pa.string()),
            ]
        )
        _tables["mem"] = (
            db.create_table(MEMORY_TABLE, schema=schema)
            if MEMORY_TABLE not in list_all_table_names(db)
            else _ensure_columns(
                _open_checked(db, MEMORY_TABLE),
                [pa.field("superseded_at", pa.float64()), pa.field("superseded_by", pa.string())],
            )
        )
    return _tables["mem"]


def _entities() -> Any:
    if "ent" not in _tables:
        db = _conn()
        schema = pa.schema(
            [
                pa.field("id", pa.string()),
                pa.field("user_id", pa.string()),
                pa.field("name", pa.string()),
                pa.field("etype", pa.string()),
                pa.field("vector", pa.list_(pa.float32(), EMBEDDING_DIM)),
                pa.field("embedding_version", pa.string()),
                pa.field("first_seen", pa.float64()),
                pa.field("last_seen", pa.float64()),
                pa.field("mention_count", pa.int64()),
            ]
        )
        _tables["ent"] = (
            db.create_table(ENTITIES_TABLE, schema=schema)
            if ENTITIES_TABLE not in list_all_table_names(db)
            else _open_checked(db, ENTITIES_TABLE)
        )
    return _tables["ent"]


def _relations() -> Any:
    if "rel" not in _tables:
        db = _conn()
        schema = pa.schema(
            [
                pa.field("id", pa.string()),
                pa.field("user_id", pa.string()),
                pa.field("src", pa.string()),
                pa.field("dst", pa.string()),
                pa.field("rel_type", pa.string()),
                pa.field("observed_at", pa.float64()),
                pa.field("source_memory_id", pa.string()),
                pa.field("weight", pa.float64()),
                pa.field("invalidated_at", pa.float64()),
                pa.field("invalidated_by", pa.string()),
            ]
        )
        _tables["rel"] = (
            db.create_table(RELATIONS_TABLE, schema=schema)
            if RELATIONS_TABLE not in list_all_table_names(db)
            else _ensure_columns(
                db.open_table(RELATIONS_TABLE),
                [pa.field("invalidated_at", pa.float64()), pa.field("invalidated_by", pa.string())],
            )
        )
    return _tables["rel"]


def graph_stats() -> dict[str, Any]:
    """On-demand completeness probe (C2). A silent restore shortfall — the store
    coming back from a tarball with the `memory` table but not the graph tables
    (the exact conflation that put T8's 73/216/193 in doubt) — shows here as
    memories>0 with entities==0 and `graph_intact` False.
    """
    db = _conn()
    names = set(list_all_table_names(db))
    memories = _memory_table().count_rows()
    entities = _entities().count_rows() if ENTITIES_TABLE in names else 0
    relations = _relations().count_rows() if RELATIONS_TABLE in names else 0
    return {
        "lance_dir": LANCE_DIR,
        "memories": memories,
        "entities": entities,
        "relations": relations,
        "tables": sorted(names),
        # a populated memory store with no graph is a restore shortfall
        "graph_intact": not (memories > 0 and entities == 0),
    }


_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


def _token(value: Any, what: str) -> str:
    """A memory id or category, checked before it is put in a LanceDB filter: those filters
    are SQL-like, so an unchecked `x' OR '1'='1` would match every row (N-27)."""
    if not isinstance(value, str) or not _TOKEN_RE.match(value):
        raise ValueError(f"invalid {what}: {value!r}")
    return value


def _safe(name: str) -> str:
    if not name or not _NAME_RE.match(str(name)):
        raise ValueError(f"invalid entity name: {name!r}")
    return str(name)


async def _embed(text: str, role: Role) -> list[float]:
    return (await _client.embed_texts([text], task=Task.SEARCH, role=role, dim=EMBEDDING_DIM))[0]


async def _version() -> str:
    """Served model + revision + dim, stamped on every stored vector so a swap is detectable."""
    return await _client.version_tag(EMBEDDING_DIM)


async def _extract(text: str) -> dict[str, Any]:
    """Extract entities + relations from text via the local model. Returns
    ``{"entities":[[name,type],...], "relations":[[src,rel,dst],...]}``. Failures
    are non-fatal — the memory still stores; extraction quality is worked live."""
    prompt = (
        "Extract entities and relations as strict JSON with keys 'entities' "
        "(list of [name, type]) and 'relations' (list of [src, relation, dst]). "
        "Only output JSON.\n\nTEXT:\n" + text[:2000]
    )
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(
                OLLAMA_CHAT,
                headers={"Authorization": f"Bearer {os.environ.get('PIPELINE_API_KEY', '')}"},
                json={
                    "model": EXTRACT_MODEL,
                    "stream": False,
                    "think": False,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            r.raise_for_status()
            content = r.json()["message"]["content"]
        m = re.search(r"\{.*\}", content, re.S)
        data = json.loads(m.group(0)) if m else {}
        return {
            "entities": [_norm_entity(e) for e in data.get("entities", []) or []],
            "relations": [_norm_relation(r) for r in data.get("relations", []) or []],
        }
    except Exception as exc:  # extraction is best-effort; the write still succeeds
        status = (
            exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else "unavailable"
        )
        if isinstance(exc, httpx.HTTPStatusError):
            reason = f"http_{status}"
        elif isinstance(exc, httpx.TimeoutException):
            reason = "timeout"
        elif isinstance(exc, (json.JSONDecodeError, KeyError, ValueError)):
            reason = "invalid_response"
        else:
            reason = "request_error"
        logger.warning(
            "Graph-memory extraction failed model=%s status=%s reason=%s",
            EXTRACT_MODEL,
            status,
            reason,
        )
        _EXTRACT_FAILURES.labels(reason=reason).inc()
        return {"entities": [], "relations": []}


def _norm_entity(item: Any) -> tuple[str, str]:
    """Normalise one extracted entity to (name, type). Local models emit either
    ``["Foo", "asset"]`` or ``{"name": "Foo", "type": "asset"}`` (key names vary)."""
    if isinstance(item, dict):
        name = (
            item.get("name")
            or item.get("entity")
            or item.get("id")
            or next(iter(item.values()), "")
        )
        etype = item.get("type") or item.get("etype") or item.get("category") or "concept"
        return str(name), str(etype)
    if isinstance(item, (list, tuple)):
        return (str(item[0]) if item else ""), (str(item[1]) if len(item) > 1 else "concept")
    return str(item), "concept"


def _norm_relation(item: Any) -> tuple[str, str, str]:
    """Normalise one extracted relation to (src, rel_type, dst). Models emit
    ``["A", "rel", "B"]`` or ``{"src": "A", "relation": "rel", "dst": "B"}``
    (key names vary: source/subject/from, relation/predicate/type, target/object/to)."""
    if isinstance(item, dict):
        src = item.get("src") or item.get("source") or item.get("subject") or item.get("from") or ""
        rel = (
            item.get("relation")
            or item.get("rel")
            or item.get("predicate")
            or item.get("type")
            or item.get("rel_type")
            or "related_to"
        )
        dst = item.get("dst") or item.get("target") or item.get("object") or item.get("to") or ""
        return str(src), str(rel), str(dst)
    if isinstance(item, (list, tuple)) and len(item) >= 3:
        return str(item[0]), str(item[1]), str(item[2])
    return "", "", ""


async def _upsert_entity(name: str, etype: str = "concept") -> None:
    name = _safe(name)
    tbl = _entities()
    now = time.time()
    existing = (
        tbl.search().where(f"user_id = '{_q(_user())}' AND name = '{_q(name)}'").limit(1).to_list()
    )
    if existing:
        e = existing[0]
        tbl.delete(f"id = '{_q(e['id'])}' AND user_id = '{_q(_user())}'")
        e["last_seen"] = now
        e["mention_count"] = int(e.get("mention_count", 0)) + 1
        e.pop("_distance", None)
        tbl.add([e])
        return
    vec = await _embed(f"{name} ({etype})", Role.DOCUMENT)
    tbl.add(
        [
            {
                "id": str(uuid.uuid4()),
                "user_id": _user(),
                "name": name,
                "etype": etype,
                "vector": vec,
                "embedding_version": await _version(),
                "first_seen": now,
                "last_seen": now,
                "mention_count": 1,
            }
        ]
    )


def _superseded_relations(new_rows: list[dict[str, Any]]) -> dict[str, str]:
    """Invalidate relations contradicted by new_rows; return {old id: superseding id}."""
    tbl = _relations()
    now = time.time()
    supersedes: dict[str, str] = {}
    for row in new_rows:
        for old in (
            tbl.search()
            .where(f"user_id = '{_q(_user())}' AND src = '{_q(row['src'])}'")
            .limit(500)
            .to_list()
        ):
            if old.get("user_id") != _user():  # defense in depth: never mutate another user's row
                continue
            if (
                old["dst"] == row["dst"]
                or old["rel_type"] != row["rel_type"]
                or old.get("invalidated_at") is not None
            ):
                continue
            tbl.delete(f"id = '{_q(old['id'])}' AND user_id = '{_q(_user())}'")
            old.pop("_distance", None)
            old["invalidated_at"] = now
            old["invalidated_by"] = row["source_memory_id"]
            tbl.add([old])
            if old["source_memory_id"]:
                supersedes[old["source_memory_id"]] = row["source_memory_id"]
            logger.info(
                "memory supersession: %s --%s--> %s invalidated by memory %s",
                old["src"],
                old["rel_type"],
                old["dst"],
                old["invalidated_by"],
            )
    return supersedes


def _mark_superseded(old_id: str, new_id: str) -> None:
    """Stamp a memory superseded by a newer contradicting one; kept, not deleted."""
    tbl = _memory_table()
    now = time.time()
    for r in (
        tbl.search().where(f"user_id = '{_q(_user())}' AND id = '{_q(old_id)}'").limit(1).to_list()
    ):
        if r.get("superseded_at") is not None:
            return
        tbl.delete(f"id = '{_q(old_id)}' AND user_id = '{_q(_user())}'")
        r.pop("_distance", None)
        r["superseded_at"] = now
        r["superseded_by"] = new_id
        tbl.add([r])
        logger.info("memory %s superseded by %s", old_id, new_id)


async def _ingest_graph(text: str, source_memory_id: str, supersede: bool = True) -> dict[str, str]:
    ex = await _extract(text)
    for name, etype in ex["entities"]:
        try:
            await _upsert_entity(name, etype)
        except Exception:  # noqa: BLE001 — one bad entity must not abort ingestion
            continue
    now = time.time()
    rows: list[dict[str, Any]] = []
    for src_raw, rel_raw, dst_raw in ex["relations"]:
        try:
            src, rel_type, dst = _safe(src_raw), str(rel_raw), _safe(dst_raw)
        except ValueError:
            continue
        await _upsert_entity(src)
        await _upsert_entity(dst)
        rows.append(
            {
                "id": str(uuid.uuid4()),
                "user_id": _user(),
                "src": src,
                "dst": dst,
                "rel_type": rel_type,
                "observed_at": now,
                "source_memory_id": source_memory_id,
                "weight": 1.0,
            }
        )
    supersedes = _superseded_relations(rows) if supersede and rows else {}
    if rows:
        _relations().add(rows)
    for old_id, new_id in supersedes.items():
        _mark_superseded(old_id, new_id)
    return supersedes


def _rels_for(names: set[str]) -> list[dict[str, Any]]:
    tbl = _relations()
    out: dict[str, Any] = {}
    for name in names:
        try:
            n = _safe(name)
        except ValueError:
            continue
        for r in (
            tbl.search()
            .where(f"user_id = '{_q(_user())}' AND (src = '{_q(n)}' OR dst = '{_q(n)}')")
            .limit(100)
            .to_list()
        ):
            if r.get("invalidated_at") is None:  # recall expands current facts only
                out[r["id"]] = r
    return list(out.values())


# ── Tool impls (plain args in, (payload, status) out) — native tools and REST
# routes both call these; eval scope always arrives via the EVAL_SCOPE context. ──
async def _remember_impl(args: dict[str, Any]) -> tuple[dict[str, Any], int]:
    text = (args.get("text") or "").strip()
    if not text:
        return {"error": "text is required"}, 400
    if len(text) > 4000:
        return {"error": "text too long (max 4000 chars)"}, 400
    placeholder = unfilled_placeholder(text)
    if placeholder is not None:
        return {
            "error": f"memory text has an unfilled template placeholder {placeholder!r}; "
            "substitute the real value before remembering"
        }, 400
    try:
        vec = await _embed(text, Role.DOCUMENT)
        version = await _version()
    except Exception as e:  # noqa: BLE001
        return {"error": f"embedding failed: {e}"}, 503
    now = time.time()
    mid = str(uuid.uuid4())
    category = args.get("category", "fact")
    _memory_table().add(
        [
            {
                "id": mid,
                "user_id": _user(),
                "text": text,
                "category": category,
                "tags": args.get("tags", []),
                "vector": vec,
                "embedding_version": version,
                "created_at": now,
                "last_accessed_at": now,
                "access_count": 0,
            }
        ]
    )
    graph_updated = True
    graph_error: str | None = None
    try:
        superseded = await _ingest_graph(text, mid)  # populate the graph on write
    except Exception as e:  # noqa: BLE001 — memory is stored; report the graph failure
        logger.warning("memory %s stored but graph update failed: %s", mid, e)
        superseded = {}
        graph_updated = False
        graph_error = str(e)
    payload: dict[str, Any] = {
        "id": mid,
        "stored": True,
        "category": category,
        "graph_updated": graph_updated,
    }
    if graph_error is not None:
        payload["graph_error"] = graph_error
    if superseded:
        payload["superseded_memories"] = sorted(superseded)
    return payload, 200


async def _recall_impl(args: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Graph-aware recall: vector-seed memories + entities, expand relations,
    return memories with connected context. Replaces flat top-K."""
    query = args.get("query", "")
    if not query:
        return {"error": "query is required"}, 400
    top_k = min(max(int(args.get("top_k", 5)), 1), 20)
    category = args.get("category")
    tags = args.get("tags", [])
    hops = min(int(args.get("hops", 2)), 3)
    include_superseded = bool(args.get("include_superseded", False))
    try:
        qvec = await _embed(query, Role.QUERY)
    except Exception as e:  # noqa: BLE001
        return {"error": f"embedding failed: {e}"}, 503
    mtbl = _memory_table()
    try:
        category = _token(category, "category") if category else None
    except ValueError as e:
        return {"error": str(e)}, 400
    where = f"user_id = '{_user()}'" + (f" AND category = '{category}'" if category else "")
    seed_mem = [
        r
        for r in mtbl.search(qvec).metric("cosine").where(where).limit(min(top_k * 3, 60)).to_list()
        if 1 - r.get("_distance", 1.0) >= RECALL_FLOOR
    ]
    if not include_superseded:  # current facts by default; superseded history stays queryable
        seed_mem = [r for r in seed_mem if r.get("superseded_at") is None]
    if tags:
        ts = set(tags)
        seed_mem = [r for r in seed_mem if ts & set(r.get("tags", []))]
    now = time.time()
    for r in seed_mem:
        recency = max(0, 1 - (now - r.get("last_accessed_at", 0)) / (90 * 86400))
        r["_score"] = r.get("_distance", 1.0) - 0.05 * recency
    seed_mem = sorted(seed_mem, key=lambda r: r["_score"])[:top_k]
    memories = [
        {
            "id": r["id"],
            "text": r["text"],
            "category": r["category"],
            "tags": r["tags"],
            "similarity": round(1 - r.get("_distance", 1.0), 3),
            "created_at": r["created_at"],
            **(
                {"superseded_at": r["superseded_at"], "superseded_by": r["superseded_by"]}
                if r.get("superseded_at") is not None
                else {}
            ),
        }
        for r in seed_mem
    ]
    # graph expansion from entities near the query
    try:
        seed_ent = (
            _entities()
            .search(qvec)
            .metric("cosine")
            .where(f"user_id = '{_q(_user())}'")
            .limit(3)
            .to_list()
        )
    except Exception:  # noqa: BLE001
        seed_ent = []
    frontier = {e["name"] for e in seed_ent}
    nodes, edges = set(frontier), []
    for _ in range(hops):
        rels = _rels_for(frontier)
        new = set()
        for r in rels:
            edges.append({"src": r["src"], "dst": r["dst"], "rel_type": r["rel_type"]})
            for side in (r["src"], r["dst"]):
                if side not in nodes and len(nodes) < _MAX_NODES:
                    new.add(side)
                    nodes.add(side)
        if not new:
            break
        frontier = new
    uniq = list({(e["src"], e["dst"], e["rel_type"]): e for e in edges}.values())
    return (
        {
            "query": query,
            "num_results": len(memories),
            "memories": memories,
            "graph_context": {"nodes": sorted(nodes), "edges": uniq},
        },
        200,
    )


async def _forget_impl(args: dict[str, Any]) -> tuple[dict[str, Any], int]:
    try:
        mid = _token(args.get("id", ""), "id")
    except ValueError as e:
        return {"error": f"id is required and must be a memory id: {e}"}, 400
    try:  # only the caller's own memory (the operator, or an evaluation run)
        _memory_table().delete(f"id = '{_q(mid)}' AND user_id = '{_q(_user())}'")
        _relations().delete(f"source_memory_id = '{_q(mid)}' AND user_id = '{_q(_user())}'")
        return {"id": mid, "deleted": True}, 200
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}, 500


async def _list_memories_impl(args: dict[str, Any]) -> tuple[dict[str, Any], int]:
    category = args.get("category")
    tags = args.get("tags", [])
    limit = min(int(args.get("limit", 50)), 500)
    try:
        category = _token(category, "category") if category else None
    except ValueError as e:
        return {"error": str(e)}, 400
    where = f"user_id = '{_user()}'" + (f" AND category = '{category}'" if category else "")
    rows = _memory_table().search().where(where).limit(None).to_list()
    if tags:
        ts = set(tags)
        rows = [r for r in rows if ts & set(r.get("tags", []))]
    rows.sort(key=lambda r: float(r.get("created_at") or 0.0), reverse=True)
    rows = rows[:limit]
    return (
        {
            "total": len(rows),
            "memories": [
                {
                    "id": r["id"],
                    "text": r["text"][:200],
                    "category": r["category"],
                    "tags": r["tags"],
                    "created_at": r["created_at"],
                    "superseded_at": r.get("superseded_at"),
                    "superseded_by": r.get("superseded_by"),
                }
                for r in rows
            ],
        },
        200,
    )


async def _clear_memories_impl(args: dict[str, Any]) -> tuple[dict[str, Any], int]:
    if args.get("confirm_token") != "YES_DELETE_ALL":
        return {"error": "confirm_token must be 'YES_DELETE_ALL'"}, 400
    for t in (_memory_table(), _entities(), _relations()):
        t.delete(f"user_id = '{_q(_user())}'")
    return {"deleted": "all", "user_id": _user()}, 200


# ── New graph tools ──────────────────────────────────────────────────────────
async def _link_impl(args: dict[str, Any]) -> tuple[dict[str, Any], int]:
    try:
        src, dst = _safe(args["src"]), _safe(args["dst"])
        await _upsert_entity(src)
        await _upsert_entity(dst)
        rid = str(uuid.uuid4())
        _relations().add(
            [
                {
                    "id": rid,
                    "user_id": _user(),
                    "src": src,
                    "dst": dst,
                    "rel_type": args.get("rel_type", "related_to"),
                    "observed_at": time.time(),
                    "source_memory_id": args.get("source_memory_id", ""),
                    "weight": float(args.get("weight", 1.0)),
                }
            ]
        )
        return {"id": rid, "linked": True}, 200
    except KeyError as e:
        return {"error": f"missing arg: {e}"}, 400
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}, 400


async def _neighbors_impl(args: dict[str, Any]) -> tuple[dict[str, Any], int]:
    try:
        start = _safe(args["name"])
        hops = min(int(args.get("hops", 1)), 3)
        frontier, nodes, edges = {start}, {start}, []
        for _ in range(hops):
            new = set()
            for r in _rels_for(frontier):
                edges.append({"src": r["src"], "dst": r["dst"], "rel_type": r["rel_type"]})
                for side in (r["src"], r["dst"]):
                    if side not in nodes and len(nodes) < _MAX_NODES:
                        new.add(side)
                        nodes.add(side)
            if not new:
                break
            frontier = new
        uniq = list({(e["src"], e["dst"], e["rel_type"]): e for e in edges}.values())
        return {
            "start": start,
            "node_count": len(nodes),
            "nodes": sorted(nodes),
            "edges": uniq,
        }, 200
    except KeyError as e:
        return {"error": f"missing arg: {e}"}, 400
    except ValueError as e:
        return {"error": str(e)}, 400


async def _entity_timeline_impl(args: dict[str, Any]) -> tuple[dict[str, Any], int]:
    try:
        name = _safe(args["name"])
        rels = (
            _relations()
            .search()
            .where(f"user_id = '{_q(_user())}' AND (src = '{_q(name)}' OR dst = '{_q(name)}')")
            .limit(500)
            .to_list()
        )
        rels.sort(key=lambda r: r.get("observed_at", 0))
        return (
            {
                "entity": name,
                "event_count": len(rels),
                "timeline": [
                    {
                        "observed_at": r["observed_at"],
                        "src": r["src"],
                        "dst": r["dst"],
                        "rel_type": r["rel_type"],
                        "source_memory_id": r.get("source_memory_id", ""),
                        "invalidated_at": r.get("invalidated_at"),
                        "invalidated_by": r.get("invalidated_by"),
                    }
                    for r in rels
                ],
            },
            200,
        )
    except KeyError as e:
        return {"error": f"missing arg: {e}"}, 400
    except ValueError as e:
        return {"error": str(e)}, 400


# ── REST routes: read the body's `arguments`, wrap the impl's (payload, status)
# in a JSONResponse — nothing else. ───────────────────────────────────────────
def _args_route(
    impl: Callable[[dict[str, Any]], Awaitable[tuple[dict[str, Any], int]]],
) -> Callable[[Request], Awaitable[JSONResponse]]:
    async def run(request: Request) -> JSONResponse:
        payload, status = await impl((await request.json()).get("arguments", {}))
        return JSONResponse(payload, status_code=status)

    return run


_remember = _args_route(_remember_impl)
_recall = _args_route(_recall_impl)
_forget = _args_route(_forget_impl)
_list_memories = _args_route(_list_memories_impl)
_clear_memories = _args_route(_clear_memories_impl)
_link = _args_route(_link_impl)
_neighbors = _args_route(_neighbors_impl)
_entity_timeline = _args_route(_entity_timeline_impl)


async def migrate_existing() -> dict[str, Any]:
    """One-way, in-task migration: process every existing memory into the graph."""
    rows = _memory_table().search().where(f"user_id = '{_q(_user())}'").limit(100000).to_list()
    done = 0
    for r in rows:
        await _ingest_graph(r["text"], r["id"], supersede=False)  # migration never invalidates
        done += 1
    return {"migrated": done}


def _scoped(handler: Any) -> Any:
    """Bind the request body's WFE evaluation scope (`eval`) around a route handler."""

    async def run(request: Request) -> JSONResponse:
        try:
            body = await request.json()
            scope = eval_scope.parse(body.get("eval")) if isinstance(body, dict) else None
        except eval_scope.ScopeError as e:
            return JSONResponse({"error": f"eval scope: {e}"}, status_code=400)
        except Exception:  # noqa: BLE001 — a body the handler itself will reject
            scope = None
        token = eval_scope.EVAL_SCOPE.set(scope)
        try:
            resp: JSONResponse = await handler(request)
            return resp
        finally:
            eval_scope.EVAL_SCOPE.reset(token)

    return run


async def _forget_scope(request: Request) -> JSONResponse:
    """Harness-only cleanup: delete everything the evaluation run stored (memories,
    entities, relations). Requires a scope; never a tool."""
    scope = eval_scope.EVAL_SCOPE.get()
    if scope is None:
        return JSONResponse({"error": "an evaluation scope is required"}, status_code=400)
    for t in (_memory_table(), _entities(), _relations()):
        t.delete(f"user_id = '{_q(scope['run'])}'")
    return JSONResponse({"deleted": "all", "user_id": scope["run"]})


def register_memory_routes(mcp: Any) -> None:
    """Register ALL memory endpoints (replacements + graph tools) on the server."""
    mcp.custom_route("/tools/remember", methods=["POST"])(_scoped(_remember))
    mcp.custom_route("/tools/recall", methods=["POST"])(_scoped(_recall))
    mcp.custom_route("/tools/forget", methods=["POST"])(_scoped(_forget))
    mcp.custom_route("/tools/list_memories", methods=["POST"])(_scoped(_list_memories))
    mcp.custom_route("/tools/clear_memories", methods=["POST"])(_scoped(_clear_memories))
    mcp.custom_route("/tools/link", methods=["POST"])(_scoped(_link))
    mcp.custom_route("/tools/neighbors", methods=["POST"])(_scoped(_neighbors))
    mcp.custom_route("/tools/entity_timeline", methods=["POST"])(_scoped(_entity_timeline))
    mcp.custom_route("/tools/graph_recall", methods=["POST"])(
        _scoped(_recall)
    )  # recall is graph-aware
    mcp.custom_route("/eval/forget_scope", methods=["POST"])(_scoped(_forget_scope))
