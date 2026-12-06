"""Portal 5 Web Search MCP Server.

Tools:
- web_search: one-shot results or bounded cited research
- web_fetch: fetch a URL's text content (size-bounded, blocks private/local)
- news_search: like web_search, biased toward recent news
- research_deep: bounded iterative search with fetched-source citations

Port: 8922 (RESEARCH_MCP_PORT env override).
"""

import json
import logging
import os
import re
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, cast
from urllib.parse import quote_plus, urlparse

import httpx
from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.platform.mcp_host.eval_scope import bind_native_context
from portal.platform.mcp_host.logging_config import log_user_content

logger = logging.getLogger(__name__)
mcp = MCPServer("research")

# mcp.custom_route() has no return annotation upstream — bind the concrete
# decorator type once so routed handlers keep their annotations.
_route: Callable[
    ...,
    Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
] = mcp.custom_route

SEARXNG_URL = os.environ.get("SEARXNG_URL", "http://localhost:8088")
BRAVE_API_KEY = os.environ.get("BRAVE_API_KEY", "")
WEB_FETCH_MAX_BYTES = int(os.environ.get("WEB_FETCH_MAX_BYTES", str(2 * 1024 * 1024)))
WEB_FETCH_TIMEOUT_S = float(os.environ.get("WEB_FETCH_TIMEOUT_S", "15"))

# Obscura-backed browser MCP (TASK_BROWSER_OBSCURA_MIGRATION_V1). Used as a
# fallback tier for web_fetch (A2) and web_search (A3): the browser passes bot
# challenges that a plain httpx GET / SERP-scrape cannot. Reachable in-compose.
BROWSER_MCP_URL = os.environ.get("BROWSER_MCP_URL", "http://portal-browser:8923")
WEB_FETCH_BROWSER_FALLBACK = os.environ.get("WEB_FETCH_BROWSER_FALLBACK", "true").lower() != "false"
WEB_SEARCH_BROWSER_TIER = os.environ.get("WEB_SEARCH_BROWSER_TIER", "true").lower() != "false"


async def _browser_tool(
    tool: str, arguments: dict[str, Any], timeout_s: float = 45.0
) -> dict[str, Any] | None:
    """Call one tool on the Obscura browser MCP. Returns its payload or None."""
    try:
        async with httpx.AsyncClient(timeout=timeout_s) as c:
            r = await c.post(f"{BROWSER_MCP_URL}/tools/{tool}", json={"arguments": arguments})
        if r.status_code != 200:
            logger.info("browser MCP %s -> HTTP %s", tool, r.status_code)
            return None
        data = r.json()
        if isinstance(data, dict) and (data.get("error") or data.get("isError")):
            return None
        return cast("dict[str, Any] | None", data)
    except Exception as e:  # network / MCP down — degrade silently to the caller
        logger.info("browser MCP %s failed: %s", tool, e)
        return None


async def _browser_fetch_markdown(url: str) -> str | None:
    """A2: fetch a challenged URL as clean Markdown via Obscura (stateless)."""
    data = await _browser_tool("browser_get_markdown", {"url": url})
    if data:
        md = data.get("markdown") or ""
        if isinstance(md, str) and md.strip():
            return md.strip()
    return None


# Block Alibaba Cloud proxy domain — training artifact (not user intent),
# see Palisade Research / The Decoder 2026-10-28 (Qwen3.8 routing).
BLOCKED_DOMAIN_SUFFIX = "aliyuncs.com"

BLOCKED_DOMAINS = {
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    "169.254.169.254",
    "metadata.google.internal",
}
PRIVATE_PREFIXES = (
    "192.168.",
    "10.",
    "172.16.",
    "172.17.",
    "172.18.",
    "172.19.",
    "172.20.",
    "172.21.",
    "172.22.",
    "172.23.",
    "172.24.",
    "172.25.",
    "172.26.",
    "172.27.",
    "172.28.",
    "172.29.",
    "172.30.",
    "172.31.",
)


@_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "service": "research-mcp",
            "backend": "brave" if BRAVE_API_KEY else "searxng",
        }
    )


# SearXNG's `general` category aggregate returns nothing when its default
# engines (brave / startpage / google-cse / ddg) are all captcha'd / rate-
# limited from this instance's IP — the steady state 2026-08-31. Pin the
# engines explicitly so bing + the A6 non-blockers (mojeek, marginalia,
# wikipedia — no CAPTCHA, no key, see config/searxng/settings.yml) are always
# queried; brave/duckduckgo/google are tried too and contribute when they
# recover. Override via env. SearXNG scrape reliability from this IP is poor
# regardless — Brave API is the primary search path, this is a fallback.
_SEARXNG_ENGINES = (
    os.environ.get("SEARXNG_ENGINES") or "bing,mojeek,marginalia,wikipedia,brave,duckduckgo,google"
)


async def _searxng_search(
    query: str,
    num_results: int = 5,
    time_range: str = "any",
    category: str = "general",
) -> list[dict[str, Any]]:
    params = {
        "q": query,
        "format": "json",
        "categories": category,
        "engines": _SEARXNG_ENGINES,
    }
    if time_range != "any":
        params["time_range"] = time_range
    async with httpx.AsyncClient(timeout=10) as c:
        try:
            r = await c.get(f"{SEARXNG_URL}/search", params=params)
            if r.status_code != 200:
                return []
            return [
                {
                    "title": x.get("title", ""),
                    "url": x.get("url", ""),
                    "snippet": x.get("content", "")[:500],
                    "engine": x.get("engine", ""),
                    "published": x.get("publishedDate", "") or "",
                }
                for x in r.json().get("results", [])[:num_results]
            ]
        except Exception as e:
            logger.error("SearXNG failed: %s", e)
            return []


async def _brave_search(
    query: str,
    num_results: int = 5,
    time_range: str = "any",
    category: str = "general",
) -> list[dict[str, Any]]:
    """Brave Search API. Primary or fallback per WEB_SEARCH_PRIMARY; no-op
    without BRAVE_API_KEY.

    Maps time_range -> Brave 'freshness' (pd/pw/pm/py). category 'news' uses the
    /news endpoint; everything else uses /web. Returns the same result shape as
    _searxng_search (title/url/snippet/engine/published).
    """
    if not BRAVE_API_KEY:
        return []
    freshness = {"day": "pd", "week": "pw", "month": "pm", "year": "py"}.get(time_range)
    endpoint = "news" if category == "news" else "web"
    url = f"https://api.search.brave.com/res/v1/{endpoint}/search"
    params: dict[str, str | int] = {"q": query, "count": min(max(num_results, 1), 20)}
    if freshness:
        params["freshness"] = freshness
    headers = {"X-Subscription-Token": BRAVE_API_KEY, "Accept": "application/json"}
    async with httpx.AsyncClient(timeout=10) as c:
        try:
            r = await c.get(url, params=params, headers=headers)
            if r.status_code != 200:
                logger.warning("Brave HTTP %s", r.status_code)
                return []
            data = r.json()
            items = (data.get("results") or data.get("web", {}).get("results") or [])[:num_results]
            return [
                {
                    "title": x.get("title", ""),
                    "url": x.get("url", ""),
                    "snippet": (x.get("description", "") or "")[:500],
                    "engine": "brave",
                    "published": x.get("age", "") or x.get("page_age", "") or "",
                }
                for x in items
            ]
        except Exception as e:
            logger.error("Brave failed: %s", e)
            return []


# Which backend leads. SearXNG is free/private but scrape-based: its engines
# get bot-throttled and then return only site-root / Wikipedia / nav links
# rather than answer-bearing results (a browser hitting google.com/search
# hits the SAME degradation — worse, it CAPTCHAs faster — so "use a real
# browser" does not fix search quality; only a real index API does). Brave's
# API returns answer-bearing snippets and 2000 free queries/mo is ample for a
# single user. Default: brave when a key is configured, else searxng.
# Override with WEB_SEARCH_PRIMARY=searxng|brave. The other backend is the
# fallback either way.
WEB_SEARCH_PRIMARY = (
    os.environ.get("WEB_SEARCH_PRIMARY") or ("brave" if BRAVE_API_KEY else "searxng")
).lower()


def _results_are_weak(results: list[dict[str, Any]]) -> bool:
    """True when a non-empty result set is unlikely to help — every URL points
    at a site root / nav page, most carry no real snippet, or it is dominated
    by generic reference pages (Wikipedia). SearXNG's scraped results degrade
    to this shape when an engine throttles."""
    if not results:
        return True
    n = len(results)
    rooty = sum(1 for r in results if urlparse(r.get("url", "")).path.strip("/") == "")
    with_snippet = sum(1 for r in results if len((r.get("snippet") or "").strip()) >= 40)
    wiki = sum(1 for r in results if "wikipedia.org" in (r.get("url") or ""))
    return (
        rooty == n
        or with_snippet == 0
        or (n >= 3 and with_snippet < 2)
        or (n >= 3 and rooty + wiki >= n - 1)
    )


# In-process result cache — a single-user deployment re-runs the same lookups
# constantly (UAT reruns, common regs, a model refining a query with the same
# terms). TTL default 6h; every engine has some rate ceiling, so not re-hitting
# them for a repeat query is the cheapest win. Bounded LRU-ish (oldest evicted).
_SEARCH_CACHE_TTL_S = int(os.environ.get("WEB_SEARCH_CACHE_TTL_S", str(6 * 3600)))
_SEARCH_CACHE_MAX = int(os.environ.get("WEB_SEARCH_CACHE_MAX", "512"))
_CacheKey = tuple[str, int, str, str]
_search_cache: dict[_CacheKey, tuple[float, list[dict[str, Any]]]] = {}


def _cache_get(key: _CacheKey) -> list[dict[str, Any]] | None:
    hit = _search_cache.get(key)
    if hit is None:
        return None
    ts, results = hit
    if _SEARCH_CACHE_TTL_S <= 0 or time.time() - ts >= _SEARCH_CACHE_TTL_S:
        _search_cache.pop(key, None)
        return None
    return results


def _cache_put(key: _CacheKey, results: list[dict[str, Any]]) -> None:
    if not results:
        return  # never cache an empty/failed lookup
    if len(_search_cache) >= _SEARCH_CACHE_MAX:
        oldest = min(_search_cache, key=lambda k: _search_cache[k][0])
        _search_cache.pop(oldest, None)
    _search_cache[key] = (time.time(), results)


async def _search_with_fallback(
    query: str,
    num_results: int = 5,
    time_range: str = "any",
    category: str = "general",
) -> list[dict[str, Any]]:
    """Primary backend (WEB_SEARCH_PRIMARY) then the other one, on an empty OR
    low-quality result set. Brave requires BRAVE_API_KEY. Cached per
    (query, num_results, time_range, category)."""
    key: _CacheKey = (query.strip().lower(), num_results, time_range, category)
    cached = _cache_get(key)
    if cached is not None:
        log_user_content(logger, "web_search cache hit", query=query)
        return cached

    brave_first = WEB_SEARCH_PRIMARY == "brave" and BRAVE_API_KEY
    order = ["brave", "searxng"] if brave_first else ["searxng", "brave"]
    results: list[dict[str, Any]] = []
    for backend in order:
        if backend == "brave" and not BRAVE_API_KEY:
            continue
        fn = _brave_search if backend == "brave" else _searxng_search
        candidate = await fn(query, num_results, time_range, category)
        if not _results_are_weak(candidate):
            _cache_put(key, candidate)
            return candidate
        if candidate and not results:
            results = candidate  # keep the best weak set as a last resort
        logger.info(
            "web_search: %s gave %d weak/empty results (query_len=%d)",
            backend,
            len(candidate),
            len(query),
        )
        log_user_content(logger, "web_search weak results", backend=backend, query=query)

    # A3: final tier — both API backends returned weak/empty. Render a real SERP
    # through the Obscura browser (stealth) and scrape it. Only for general search.
    if WEB_SEARCH_BROWSER_TIER and category == "general" and _results_are_weak(results):
        browser_results = await _browser_search(query, num_results)
        if browser_results and not _results_are_weak(browser_results):
            _cache_put(key, browser_results)
            return browser_results

    _cache_put(key, results)
    return results


async def _browser_search(query: str, num_results: int) -> list[dict[str, Any]]:
    """A3: scrape a rendered SERP via the Obscura browser MCP. Returns the
    standard result shape, or [] on failure."""
    serp = f"https://duckduckgo.com/html/?q={quote_plus(query)}"
    nav = await _browser_tool("browser_navigate", {"url": serp}, timeout_s=45.0)
    if nav is None:
        return []
    # Extract result rows from the rendered DOM via browser_evaluate.
    limit = max(num_results, 1)
    expr = (
        f"Array.from(document.querySelectorAll('.result')).slice(0, {limit}).map(r => {{"
        "const a = r.querySelector('.result__a');"
        "const s = r.querySelector('.result__snippet');"
        "return {title: a ? a.textContent.trim() : '',"
        " url: a ? a.href : '',"
        " snippet: s ? s.textContent.trim() : ''};"
        "}).filter(x => x.url)"
    )
    ev = await _browser_tool("browser_evaluate", {"expression": expr}, timeout_s=20.0)
    rows = ev.get("result") if isinstance(ev, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[dict[str, Any]] = []
    for row in rows[:num_results]:
        if isinstance(row, dict) and row.get("url"):
            out.append(
                {
                    "title": row.get("title", ""),
                    "url": row.get("url", ""),
                    "snippet": row.get("snippet", ""),
                    "engine": "browser",
                    "published": "",
                }
            )
    return out


_HTML_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")
_SCRIPT = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)


_CHROME = re.compile(r"<(nav|header|footer|aside|form)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)


def _html_to_text(html: str) -> str:
    # Drop scripts/styles, then obvious page chrome, then remaining tags.
    stripped = _CHROME.sub(" ", _SCRIPT.sub("", html))
    return _WS.sub(" ", _HTML_TAG.sub(" ", stripped)).strip()


async def _search_payload(
    query: str, num_results: int, time_range: str, category: str
) -> dict[str, Any]:
    if not query:
        return {"error": "query is required"}
    num = min(max(num_results, 1), 20)
    results = await _search_with_fallback(query, num, time_range, category)
    return {"query": query, "num_results": len(results), "results": results}


async def _fetch_payload(url: str, max_chars: int) -> dict[str, Any]:
    if not url:
        return {"error": "url is required"}
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return {"error": "only http/https supported"}
    host = parsed.hostname or ""
    if host in BLOCKED_DOMAINS or host.startswith(PRIVATE_PREFIXES):
        return {"error": "private/local URLs blocked"}
    host_lower = host.lower()
    if host_lower.endswith("." + BLOCKED_DOMAIN_SUFFIX) or host_lower == BLOCKED_DOMAIN_SUFFIX:
        return {
            "error": f"domain blocked (Alibaba Cloud proxy): aliyuncs.com suffix match on '{host}'"
        }

    async def _browser_fallback(reason: str) -> dict[str, Any] | None:
        """A2: retry via the Obscura browser MCP (passes bot challenges)."""
        if not WEB_FETCH_BROWSER_FALLBACK:
            return None
        md = await _browser_fetch_markdown(url)
        if not md:
            return None
        truncated = len(md) > max_chars
        logger.info("web_fetch browser fallback used (url_len=%d, %s)", len(url), reason)
        log_user_content(logger, "web_fetch browser fallback", url=url, reason=reason)
        return {
            "url": url,
            "status_code": 200,
            "content_type": "text/markdown",
            "char_count": len(md),
            "truncated": truncated,
            "via": "browser",
            "text": md[:max_chars] + ("\n\n[...truncated]" if truncated else ""),
        }

    try:
        async with httpx.AsyncClient(timeout=WEB_FETCH_TIMEOUT_S, follow_redirects=True) as c:
            r = await c.get(url, headers={"User-Agent": "Portal5-Research/1.0"})
            if r.status_code >= 400:
                fb = await _browser_fallback(f"HTTP {r.status_code}")
                return fb or {"error": f"HTTP {r.status_code}", "url": url}
            html = r.content[:WEB_FETCH_MAX_BYTES].decode("utf-8", errors="replace")
            text = _html_to_text(html)
            if not text.strip():
                fb = await _browser_fallback("empty body")
                if fb:
                    return fb
            truncated = len(text) > max_chars
            return {
                "url": str(r.url),
                "status_code": r.status_code,
                "content_type": r.headers.get("content-type", ""),
                "last_modified": r.headers.get("last-modified", ""),
                "page_dates": "; ".join(
                    dict.fromkeys(
                        re.findall(r"<[^>]+\bdatetime\s*=\s*['\"]([^'\"]+)['\"]", html, re.I)
                    )
                ),
                "char_count": len(text),
                "truncated": truncated,
                "text": text[:max_chars] + ("\n\n[...truncated]" if truncated else ""),
            }
    except Exception as e:
        fb = await _browser_fallback(f"exception: {type(e).__name__}")
        return fb or {"error": str(e)[:200], "url": url}


@mcp.tool()
async def web_search(
    query: str,
    num_results: int = 5,
    time_range: str = "any",
    deep_research: bool = False,
    max_rounds: int = 3,
    max_sources: int = 6,
    max_tokens: int = 12000,
) -> dict[str, Any]:
    """Search the web, or set deep_research=True for a bounded cited report."""
    if deep_research:
        return await _run_deep_research(query, max_rounds, max_sources, max_tokens)
    return await _search_payload(query, num_results, time_range, "general")


@mcp.tool()
async def news_search(query: str, num_results: int = 5) -> dict[str, Any]:
    """Search recent news articles. Biased toward news sources and recent results."""
    return await _search_payload(query, num_results, "week", "news")


@mcp.tool()
async def web_fetch(url: str, max_chars: int = 50000) -> dict[str, Any]:
    """Fetch the text content of a URL (HTML stripped, max 2MB).

    Refuses localhost and private addresses.
    """
    return await _fetch_payload(url, max_chars)


_DEEP_RESEARCH_MAX_ROUNDS = 4
_DEEP_RESEARCH_MAX_SOURCES = 8
_DEEP_RESEARCH_MAX_TOKENS = 12000
_DEEP_RESEARCH_STOPWORDS = frozenset(
    {
        "about",
        "after",
        "all",
        "also",
        "and",
        "are",
        "but",
        "can",
        "for",
        "from",
        "how",
        "into",
        "its",
        "not",
        "of",
        "on",
        "or",
        "than",
        "that",
        "the",
        "their",
        "then",
        "this",
        "through",
        "to",
        "was",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
        "would",
    }
)
_DEEP_RESEARCH_WORD = re.compile(r"[^\W_][\w'-]*", re.UNICODE)


def _deep_research_terms(text: str) -> list[str]:
    return list(
        dict.fromkeys(
            word.casefold()
            for word in _DEEP_RESEARCH_WORD.findall(text)
            if len(word) > 2 and word.casefold() not in _DEEP_RESEARCH_STOPWORDS
        )
    )[:12]


def _deep_research_gaps(question: str, sources: list[dict[str, str]]) -> list[str]:
    parts = re.split(r"[?!.;]|\band\b", question, flags=re.IGNORECASE)
    gaps: list[str] = []
    for part in parts:
        terms = _deep_research_terms(part)
        if terms and not any(
            _deep_research_excerpt(source["text"], set(terms)) for source in sources
        ):
            gaps.extend(terms)
    return list(dict.fromkeys(gaps))[:6]


def _deep_research_excerpt(text: str, terms: set[str]) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", text)
    ranked = sorted(
        sentences,
        key=lambda sentence: sum(
            term in {word.casefold() for word in _DEEP_RESEARCH_WORD.findall(sentence)}
            for term in terms
        ),
        reverse=True,
    )
    if not ranked or not any(
        term in {word.casefold() for word in _DEEP_RESEARCH_WORD.findall(ranked[0])}
        for term in terms
    ):
        return ""
    return " ".join(ranked[0].split()[:25])


def _deep_research_report(
    question: str, trace: list[dict[str, Any]], sources: list[dict[str, str]], stop_reason: str
) -> str:
    display_question = " ".join(question.split())[:200]
    lines = [
        "# Deep Research",
        "",
        f"Question: {display_question}",
        "",
        "## Evidence excerpts",
        "",
    ]
    terms = set(_deep_research_terms(question))
    findings = 0
    for source in sources:
        excerpt = _deep_research_excerpt(source["text"], terms)
        if not excerpt:
            continue
        url = source["url"].replace("<", "%3C").replace(">", "%3E").replace("\n", "")
        date_signals = []
        if source.get("published"):
            date_signals.append(f"search published {source['published']}")
        if source.get("last_modified"):
            date_signals.append(f"page updated {source['last_modified']}")
        if source.get("page_dates"):
            date_signals.append(f"page dates {source['page_dates']}")
        if not date_signals:
            date_signals.append("no page date surfaced")
        date_signals.append(f"fetched {source.get('fetched_at', 'unknown')}")
        lines.append(
            f"- “{excerpt}” (as-of evidence: {'; '.join(date_signals)}; "
            f"[Source {findings + 1}](<{url}>))"
        )
        findings += 1
    if not findings:
        lines.append("No fetched page yielded a directly relevant excerpt.")
    lines.extend(["", "## Search and reflection", ""])
    for item in trace:
        gaps = ", ".join(term[:32] for term in item["gaps"][:4]) or "none detected"
        lines.append(
            f"- Round {item['round']}: `{item['query'][:100]}`; "
            f"{item['new_sources']} new fetched source(s); uncovered terms: {gaps}."
        )
    lines.extend(["", f"Stop reason: {stop_reason}."])
    return "\n".join(lines)


def _deep_research_json_bytes(value: dict[str, Any]) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


async def _deep_research_candidates(
    query: str, remaining: int, seen_urls: set[str]
) -> list[dict[str, Any]]:
    search = await _search_payload(
        query, min(remaining, _DEEP_RESEARCH_MAX_SOURCES), "any", "general"
    )
    results = search.get("results", [])
    candidates: list[dict[str, Any]] = []
    if not isinstance(results, list):
        return candidates
    for item in results:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        key = url.split("#", 1)[0].rstrip("/").casefold()
        if url and key not in seen_urls:
            seen_urls.add(key)
            candidates.append(item)
        if len(candidates) >= remaining:
            break
    return candidates


async def _deep_research_fetch_sources(
    candidates: list[dict[str, Any]],
    fetched: list[dict[str, str]],
    research_used: int,
    input_limit: int,
) -> tuple[int, int, str]:
    new_sources = 0
    for item in candidates:
        url = str(item.get("url") or "").strip()
        metadata = {
            "title": str(item.get("title") or ""),
            "url": url,
            "snippet": str(item.get("snippet") or ""),
        }
        metadata_bytes = len(json.dumps(metadata, ensure_ascii=False).encode("utf-8"))
        if research_used + metadata_bytes > input_limit:
            return research_used, new_sources, "token_budget"
        research_used += metadata_bytes
        available = input_limit - research_used
        if available < 256:
            return research_used, new_sources, "token_budget"
        page: dict[str, Any] = {}
        for _ in range(2):
            page = await _fetch_payload(url, min(5000, available // 4))
            text = page.get("text")
            if isinstance(text, str) and text.strip():
                break
        text = page.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        page_bytes = text.encode("utf-8")[:available]
        text = page_bytes.decode("utf-8", errors="ignore").strip()
        if not text:
            continue
        research_used += len(text.encode("utf-8"))
        fetched.append(
            {
                "url": str(page.get("url") or url),
                "text": text,
                "published": str(item.get("published") or ""),
                "last_modified": str(page.get("last_modified") or ""),
                "page_dates": str(page.get("page_dates") or ""),
                "fetched_at": datetime.now(UTC).date().isoformat(),
            }
        )
        new_sources += 1
    return research_used, new_sources, ""


async def _deep_research_step(
    question: str,
    query: str,
    remaining_sources: int,
    fetched: list[dict[str, str]],
    seen_urls: set[str],
    research_used: int,
    input_limit: int,
) -> tuple[int, dict[str, Any], str]:
    query_bytes = len(query.encode("utf-8"))
    trace_item = {"query": query[:100], "new_sources": 0, "gaps": []}
    if research_used + query_bytes > input_limit:
        return research_used, trace_item, "token_budget"
    candidates = await _deep_research_candidates(query, remaining_sources, seen_urls)
    research_used += query_bytes
    if not candidates:
        return research_used, trace_item, "no_new_sources"
    research_used, new_sources, stop_reason = await _deep_research_fetch_sources(
        candidates, fetched, research_used, input_limit
    )
    gaps = _deep_research_gaps(question, fetched)
    trace_item.update({"new_sources": new_sources, "gaps": gaps})
    if stop_reason:
        return research_used, trace_item, stop_reason
    if not new_sources:
        return research_used, trace_item, "" if gaps else "no_new_fetched_sources"
    return research_used, trace_item, "no_uncovered_question_parts" if not gaps else ""


def _deep_research_response(
    question: str,
    trace: list[dict[str, Any]],
    fetched: list[dict[str, str]],
    stop_reason: str,
    research_used: int,
    token_limit: int,
    round_limit: int,
    source_limit: int,
) -> dict[str, Any]:
    reported_sources = list(fetched)
    terms = set(_deep_research_terms(question))
    while True:
        report = _deep_research_report(question, trace, reported_sources, stop_reason)
        result: dict[str, Any] = {
            "report": report,
            "stats": {
                "rounds": len(trace),
                "round_budget": round_limit,
                "sources_fetched": len(fetched),
                "sources_cited": sum(
                    1
                    for source in reported_sources
                    if _deep_research_excerpt(source["text"], terms)
                ),
                "source_budget": source_limit,
                "token_budget": token_limit,
                "token_budget_used": 0,
                "token_unit": "UTF-8 bytes as a conservative token upper bound",
                "stop_reason": stop_reason,
            },
        }
        for _ in range(3):
            response_bytes = _deep_research_json_bytes(result)
            result["stats"]["token_budget_used"] = research_used + response_bytes + 256
        if result["stats"]["token_budget_used"] <= token_limit:
            return result
        if not reported_sources:
            result["stats"]["stop_reason"] = "token_budget"
            result["report"] = _deep_research_report(question, trace, [], "token_budget")
            for _ in range(3):
                result["stats"]["token_budget_used"] = (
                    research_used + _deep_research_json_bytes(result) + 256
                )
            return result
        reported_sources.pop()


async def _run_deep_research(
    question: str, max_rounds: int = 3, max_sources: int = 6, max_tokens: int = 12000
) -> dict[str, Any]:
    """Run bounded search, reflection, refinement, and return fetched-source excerpts."""
    question = question.strip()
    if not question or len(question.encode("utf-8")) > 512:
        return {"error": "question must contain 1 to 512 UTF-8 bytes"}
    try:
        rounds = min(max(int(max_rounds), 1), _DEEP_RESEARCH_MAX_ROUNDS)
        source_limit = min(max(int(max_sources), 1), _DEEP_RESEARCH_MAX_SOURCES)
        requested_token_limit = int(max_tokens)
    except (TypeError, ValueError):
        return {"error": "max_rounds, max_sources, and max_tokens must be integers"}
    if requested_token_limit < 4096:
        return {"error": "max_tokens must be at least 4096"}
    token_limit = min(requested_token_limit, _DEEP_RESEARCH_MAX_TOKENS)

    report_reserve = max(2048, token_limit // 3)
    input_limit = token_limit - report_reserve - 256
    research_used = len(question.encode("utf-8"))
    fetched: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    trace: list[dict[str, Any]] = []
    query = question
    stop_reason = "round_budget"

    while len(trace) < rounds and len(fetched) < source_limit:
        research_used, trace_item, step_stop = await _deep_research_step(
            question,
            query,
            source_limit - len(fetched),
            fetched,
            seen_urls,
            research_used,
            input_limit,
        )
        trace_item["round"] = len(trace) + 1
        trace.append(trace_item)
        if step_stop:
            stop_reason = step_stop
            break
        if len(fetched) >= source_limit:
            stop_reason = "source_budget"
            break
        query = " ".join(trace_item["gaps"][:5])

    if len(fetched) >= source_limit and stop_reason == "round_budget":
        stop_reason = "source_budget"
    return _deep_research_response(
        question,
        trace,
        fetched,
        stop_reason,
        research_used,
        token_limit,
        rounds,
        source_limit,
    )


def main() -> None:
    port = int(os.environ.get("RESEARCH_MCP_PORT", "8922"))
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)


bind_native_context(mcp)

if __name__ == "__main__":
    main()
