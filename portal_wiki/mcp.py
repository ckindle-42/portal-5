"""Docs MCP tools — plain-text retrieval over the repository's own docs.

Tools: wiki.search, wiki.get_unit, wiki.explain
The knowledge-unit store is retired. What a reader trusts now is `docs/` plus
the generated reference, so these tools search that tree directly and return
the paths they read. `docs/_archive/` is history and is never searched.
"""

from __future__ import annotations

import logging
import math
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_ROOT = REPO_ROOT / "docs"
# Root-level docs a reader trusts (README, KNOWN_LIMITATIONS, ...) are indexed too.
ROOT_DOCS = ("README.md", "ROADMAP.md", "KNOWN_LIMITATIONS.md", "CHANGELOG.md", "CLAUDE.md")
_ARCHIVE_PREFIX = "docs/_archive/"
_MAX_BYTES = 2_000_000
_PREVIEW_CHARS = 240


def _doc_paths() -> list[Path]:
    """Every searchable doc: `docs/**/*.md` minus the archive, plus root docs."""
    paths = [
        p
        for p in sorted(DOCS_ROOT.rglob("*.md"))
        if not p.relative_to(REPO_ROOT).as_posix().startswith(_ARCHIVE_PREFIX)
    ]
    paths.extend(REPO_ROOT / name for name in ROOT_DOCS if (REPO_ROOT / name).is_file())
    return paths


def _rel(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _title(text: str, path: Path) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem


def _preview(text: str, terms: list[str]) -> str:
    """The first line naming a term, so a hit shows why it matched."""
    for line in text.splitlines():
        low = line.lower()
        if any(term in low for term in terms) and line.strip():
            return line.strip()[:_PREVIEW_CHARS]
    return text.strip()[:_PREVIEW_CHARS]


def _score(path: Path, text: str, terms: list[str]) -> tuple[float, int]:
    """Path and heading matches outrank log-damped body hits, so a long plan loses to the guide."""
    rel = _rel(path).lower()
    title = _title(text, path).lower()
    low_text = text.lower()
    score = 0.0
    hits = 0
    for term in terms:
        count = low_text.count(term)
        hits += count
        if count:
            score += math.log1p(count)
        if term in rel:
            score += 3.0
        if term in title:
            score += 2.0
    if rel.count("/") == 1 and rel.startswith("docs/"):
        score += 3.0  # a top-level operator doc beats a program/report subdir
    return score, hits


def _terms(query: str) -> list[str]:
    return [t for t in re.split(r"\W+", query.lower()) if len(t) > 1]


def wiki_search(query: str, top_k: int = 10) -> dict[str, Any]:
    """Search the repository docs by keyword.

    Args:
        query: search query (keyword or phrase)
        top_k: max results (default 10)

    Returns:
        dict with matching docs, their paths and a matching line from each.
    """
    terms = _terms(query)
    if not terms:
        return {"query": query, "count": 0, "results": [], "searched": 0}

    scored: list[tuple[float, int, Path, str]] = []
    for path in _doc_paths():
        try:
            text = path.read_text(encoding="utf-8")[:_MAX_BYTES]
        except (OSError, UnicodeDecodeError):
            continue
        score, hits = _score(path, text, terms)
        if hits:
            scored.append((score, hits, path, text))

    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    results = [
        {
            "path": _rel(path),
            "title": _title(text, path),
            "score": round(score, 3),
            "preview": _preview(text, terms),
        }
        for score, _hits, path, text in scored[:top_k]
    ]
    return {
        "query": query,
        "count": len(results),
        "results": results,
        "searched": len(scored),
    }


def _resolve(path: str) -> Path | None:
    """A doc path, repo-relative or under docs/, inside the searchable tree."""
    candidate = (REPO_ROOT / path).resolve()
    try:
        candidate.relative_to(REPO_ROOT)
    except ValueError:
        return None
    if candidate.suffix != ".md" or not candidate.is_file():
        return None
    if _rel(candidate).startswith(_ARCHIVE_PREFIX):
        return None
    return candidate


def wiki_get_unit(path: str) -> dict[str, Any]:
    """Get one doc's full text by its repo-relative path.

    Args:
        path: repo-relative doc path (e.g. "docs/HOWTO.md")

    Returns:
        dict with the doc path, title, body and the citation it came from.
    """
    resolved = _resolve(path)
    if resolved is None:
        return {"error": f"Doc '{path}' not found under docs/"}
    text = resolved.read_text(encoding="utf-8")
    return {
        "path": _rel(resolved),
        "title": _title(text, resolved),
        "body": text,
        "sources": [{"type": "doc", "path": _rel(resolved)}],
    }


def wiki_explain(query: str) -> dict[str, Any]:
    """Explain something by searching the docs and citing what was read.

    Args:
        query: what to explain (e.g. "workspace routing")

    Returns:
        dict with answer text and the doc paths it cites.
    """
    search_result = wiki_search(query, top_k=3)
    if not search_result["results"]:
        return {"query": query, "answer": f"No docs found for: {query}", "sources": []}

    top = search_result["results"]
    answer_parts = [f"**{r['title']}** ({r['path']}): {r['preview']}" for r in top]
    return {
        "query": query,
        "answer": "\n\n".join(answer_parts),
        "sources": [r["path"] for r in top],
        "docs_referenced": [r["path"] for r in top],
    }
