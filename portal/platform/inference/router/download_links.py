"""Drop download claims that are not backed by a successful file creation."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

_DOWNLOAD_LINE_START = re.compile(
    r"^\s*(?:(?:[-*+>]\s+|\d+[.)]\s+))?(?:\*\*|__)?\s*"
    r"Download(?:\*\*|__)?(?=\W|$)",
    re.IGNORECASE,
)
_DOWNLOAD_TARGET = re.compile(
    r"(?:https?://\S+|www\.\S+|(?:^|\s)(?:file://)?(?:/|\.\.?/|[A-Za-z]:[\\/])\S+"
    r"|(?:^|\s)[\w.-]+(?:[/\\][\w.-]+)+"
    r"|(?:^|\s)[\w.-]+\.[A-Za-z][A-Za-z0-9]{1,12}\b)",
    re.IGNORECASE,
)


def _is_download_link_line(line: str) -> bool:
    return bool(_DOWNLOAD_LINE_START.search(line) and _DOWNLOAD_TARGET.search(line))


# A markdown link whose label or target is an office file this turn did not create.
_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
_OFFICE_EXT_RE = re.compile(r"\.(?:docx|xlsx|pptx)\b", re.IGNORECASE)
_DOWNLOAD_LEADIN_RE = re.compile(
    r"(?:you can\s+)?download(?:\s+it)?(?:\s+(?:from|here))?\s*:?\s*",
    re.IGNORECASE,
)


def _office_link_sub(keep_names: frozenset[str]) -> Callable[[re.Match[str]], str]:
    def _sub(match: re.Match[str]) -> str:
        label, url = match.group(1), match.group(2)
        if not (_OFFICE_EXT_RE.search(label) or _OFFICE_EXT_RE.search(url)):
            return match.group(0)
        if _link_basename(url) in keep_names:
            return match.group(0)
        return ""

    return _sub


def _link_basename(url: str) -> str:
    return url.replace("\\", "/").rsplit("/", 1)[-1]


def _strip_office_markdown(text: str, keep_names: frozenset[str] = frozenset()) -> str:
    return _MD_LINK_RE.sub(_office_link_sub(keep_names), text)


def _has_kept_office_link(text: str, keep_names: frozenset[str]) -> bool:
    return any(_link_basename(m.group(2)) in keep_names for m in _MD_LINK_RE.finditer(text))


_OFFICE_NAME_RE = re.compile(r"[\w.-]+\.(?:docx|xlsx|pptx)\b", re.IGNORECASE)


def prior_office_filenames(messages: list[dict[str, Any]] | None) -> frozenset[str]:
    """Office filenames named in prior assistant or tool messages: those files are real."""
    names: set[str] = set()
    for message in messages or []:
        if message.get("role") not in {"assistant", "tool"}:
            continue
        content = message.get("content")
        if isinstance(content, str):
            text: str | None = content
        elif isinstance(content, list):
            text = " ".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
        else:
            text = None
        if text:
            names.update(_OFFICE_NAME_RE.findall(text))
    return frozenset(names)


def _split_ending(line: str) -> tuple[str, str]:
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith("\n"):
        return line[:-1], "\n"
    return line, ""


def strip_unbacked_download_lines(content: str, keep_names: frozenset[str] = frozenset()) -> str:
    """Remove download lines and office links no create tool returned; a link a prior
    turn's tool result already returned (its name in keep_names) is real and survives."""
    kept: list[str] = []
    for line in content.splitlines(keepends=True):
        body, ending = _split_ending(line)
        if _is_download_link_line(body) and not _has_kept_office_link(body, keep_names):
            continue
        cleaned = _strip_office_markdown(body, keep_names)
        if cleaned != body and (
            not cleaned.strip() or _DOWNLOAD_LEADIN_RE.fullmatch(cleaned.strip()) is not None
        ):
            continue
        kept.append(cleaned + ending)
    return "".join(kept)


# Published OWUI downloads. Host :8924 paths are not user-reachable and are ignored.
_PUBLISHED_FILE_RE = re.compile(
    r"(?:https?://[^\s\"'<>\\]+)?/api/v1/files/[0-9a-fA-F-]{8,}/content/[^\s\"'<>\\)\]]+"
)
_PUBLISHED_ID_RE = re.compile(r"/api/v1/files/([0-9a-fA-F-]{8,})/content/([^/?#]+)")
_EXT_RANK = {
    ".docx": 0,
    ".xlsx": 1,
    ".pptx": 2,
    ".pdf": 3,
    ".png": 4,
    ".jpg": 5,
    ".webp": 6,
    ".mp4": 7,
    ".wav": 8,
    ".mp3": 9,
    ".stl": 10,
    ".glb": 11,
    ".md": 20,
    ".json": 30,
}


def _published_urls(results: list[dict[str, Any]]) -> list[str]:
    """Absolute published URLs first, one per file id, user-facing extensions before sidecars."""
    by_id: dict[str, str] = {}
    order: list[str] = []
    for result in results:
        content = result.get("content") if isinstance(result, dict) else None
        text = content if isinstance(content, str) else ""
        if isinstance(content, (dict, list)):
            text = json.dumps(content)
        for url in _PUBLISHED_FILE_RE.findall(text):
            match = _PUBLISHED_ID_RE.search(url)
            if match is None:
                continue
            fid = match.group(1)
            current = by_id.get(fid)
            if current is None:
                order.append(fid)
                by_id[fid] = url
            elif url.startswith("http") and not current.startswith("http"):
                by_id[fid] = url
    ranked = sorted(
        order,
        key=lambda fid: _EXT_RANK.get(_url_suffix(by_id[fid]), 50),
    )
    return [by_id[fid] for fid in ranked]


def _url_suffix(url: str) -> str:
    name = url.rsplit("/", 1)[-1]
    dot = name.rfind(".")
    return name[dot:].lower() if dot >= 0 else ""


def missing_published_suffix(answer: str, results: list[dict[str, Any]] | None) -> str:
    """Markdown links for OWUI files a tool published that the answer does not already show."""
    if not results:
        return ""
    links: list[str] = []
    for url in _published_urls(results):
        match = _PUBLISHED_ID_RE.search(url)
        if match is None or match.group(1) in answer:
            continue
        links.append(f"[{match.group(2)}]({url})")
    if not links:
        return ""
    return "\n\n" + "\n".join(links)


# A model echoing a published URL can garble the host (chat.chat.host) or drop
# it; the answer must carry exactly the URL the tool returned.
_URL_JUNK_TAIL = set(",.;:!\"'*_`")
_LINK_STARTS = ("https://", "http://", "/api/v1/files/")
_MAX_LINK_START = max(len(start) for start in _LINK_STARTS)
_URL_SPAN_STOP = re.compile(r"[\s\"'<>\\)\]]")
#: A span longer than any published URL is prose, not a link to hold.
_URL_SPAN_CAP = 4096


def _strip_link_junk(url: str) -> str:
    end = len(url)
    while end > 0 and url[end - 1] in _URL_JUNK_TAIL:
        end -= 1
    return url[:end]


def published_url_map(results: list[dict[str, Any]]) -> dict[str, str]:
    """File id → the absolute URL a tool actually published this turn."""
    mapping: dict[str, str] = {}
    for url in _published_urls(results):
        match = _PUBLISHED_ID_RE.search(url)
        if match is not None:
            mapping.setdefault(match.group(1), url)
    return mapping


def canonical_published_span(span: str, trusted: dict[str, str]) -> str:
    """One completed URL span, rewritten to the trusted URL when its id was published."""
    match = _PUBLISHED_FILE_RE.search(span)
    if match is None:
        return span
    url = _strip_link_junk(match.group(0))
    id_match = _PUBLISHED_ID_RE.search(url)
    if id_match is None:
        return span
    trusted_url = trusted.get(id_match.group(1))
    if trusted_url is None or url == trusted_url:
        return span
    return f"{span[: match.start()]}{trusted_url}{span[match.start() + len(url) :]}"


def canonicalize_published_links(text: str, results: list[dict[str, Any]] | None) -> str:
    """Rewrite published-file URLs in a completed answer to the tool's URLs."""
    trusted = published_url_map(results or [])
    if not trusted:
        return text
    parts: list[str] = []
    pos = 0
    for match in _PUBLISHED_FILE_RE.finditer(text):
        url = _strip_link_junk(match.group(0))
        id_match = _PUBLISHED_ID_RE.search(url)
        trusted_url = trusted.get(id_match.group(1)) if id_match is not None else None
        if trusted_url is None or url == trusted_url:
            continue
        parts.append(text[pos : match.start()])
        parts.append(trusted_url)
        parts.append(text[match.start() + len(url) : match.end()])
        pos = match.end()
    if not parts:
        return text
    parts.append(text[pos:])
    return "".join(parts)


def _partial_start_tail(text: str) -> int:
    """Trailing characters that may still grow into a URL start."""
    for length in range(min(len(text), _MAX_LINK_START), 0, -1):
        tail = text[-length:]
        if any(len(start) > length and start.startswith(tail) for start in _LINK_STARTS):
            return length
    return 0


def _next_link_start(text: str, pos: int) -> int | None:
    found: int | None = None
    for start in _LINK_STARTS:
        index = text.find(start, pos)
        if index != -1 and (found is None or index < found):
            found = index
    return found


class PublishedLinkGuard:
    """Streamed prose keeps only tool-published URLs: a URL span is held until
    its terminating character, then re-emitted as the URL the tool returned.

    Text without a URL start streams through unchanged; only the span itself
    is ever held.
    """

    def __init__(self, trusted: Callable[[], dict[str, str]]) -> None:
        self._trusted = trusted
        self._pending = ""
        self._url: str | None = None

    def feed(self, text: str) -> str:
        data = f"{self._pending}{text}"
        self._pending = ""
        out: list[str] = []
        pos = 0
        url: str | None = self._url
        self._url = None
        while pos < len(data):
            if url is None:
                start = _next_link_start(data, pos)
                if start is None:
                    keep = _partial_start_tail(data[pos:])
                    out.append(data[pos : len(data) - keep] if keep else data[pos:])
                    if keep:
                        self._pending = data[-keep:]
                    break
                out.append(data[pos:start])
                url = data[start]
                pos = start + 1
                continue
            stop = _URL_SPAN_STOP.search(data, pos)
            if stop is None:
                url += data[pos:]
                if len(url) > _URL_SPAN_CAP:
                    out.append(url)
                    url = None
                break
            url += data[pos : stop.start()]
            out.append(canonical_published_span(url, self._trusted()))
            url = None
            pos = stop.start()
        self._url = url
        return "".join(out)

    def finish(self) -> str:
        """Flush a held span and any partial start as ordinary text."""
        pending, held = self._pending, self._url
        self._pending = ""
        self._url = None
        if held is None:
            return pending
        return pending + canonical_published_span(held, self._trusted())


def _creates_files(name: str) -> bool:
    return name.startswith("create_") or name == "convert_document"


def offers_file_creation(tools: Any) -> bool:
    """Whether the request offered a create/convert tool. Only those turns are filtered: a
    workspace with no file tools may legitimately say "Download VS Code from https://…"."""
    for tool in tools or []:
        spec = tool.get("function", tool) if isinstance(tool, dict) else None
        name = spec.get("name") if isinstance(spec, dict) else None
        if isinstance(name, str) and _creates_files(name):
            return True
    return False


def successful_file_creation(result: dict[str, Any]) -> bool:
    """Whether a dispatched tool result confirms a create/convert success."""
    name = str(result.get("name") or "")
    if not _creates_files(name):
        return False
    try:
        payload = json.loads(result.get("content") or "")
    except (json.JSONDecodeError, TypeError):
        return False
    return isinstance(payload, dict) and payload.get("success") is True


def _download_prefix_status(line: str) -> str:
    """Return possible/candidate/no while the beginning of a streamed line arrives."""
    prefix = line.lstrip()
    if not prefix:
        return "possible"

    if prefix.startswith(("**", "__")):
        prefix = prefix[2:].lstrip()
    elif prefix[0] in "*-+>":
        if len(prefix) == 1:
            return "possible"
        if not prefix[1].isspace():
            return "no"
        prefix = prefix[1:].lstrip()
        if prefix.startswith(("**", "__")):
            prefix = prefix[2:].lstrip()

    if not prefix:
        return "possible"
    if len(prefix) < len("Download"):
        return "possible" if "Download".lower().startswith(prefix.lower()) else "no"
    if prefix[: len("Download")].lower() != "download":
        return "no"

    suffix = prefix[len("Download") :]
    if not suffix:
        return "possible"
    if suffix.startswith(("**", "__")):
        suffix = suffix[2:]
    if not suffix:
        return "possible"
    return "candidate" if not (suffix[0].isalnum() or suffix[0] == "_") else "no"


class DownloadLineFilter:
    """Stream content immediately except a possible Download line.

    Candidate link lines are held until the turn establishes whether a file was
    created. Ordinary lines stream as soon as they stop matching the line prefix.
    """

    def __init__(self, keep_names: frozenset[str] = frozenset()) -> None:
        self._line = ""
        self._link = ""
        self._mode = "prefix"
        self._deferred: list[str] = []
        self._keep_downloads = False
        self._keep_names = keep_names

    def _settle_download_line(self, line: str) -> str:
        """Strip unbacked office links; drop the line when only a download lead-in remains."""
        cleaned = _strip_office_markdown(line, self._keep_names)
        if cleaned != line and (
            not cleaned.strip() or _DOWNLOAD_LEADIN_RE.fullmatch(cleaned.strip()) is not None
        ):
            return ""
        return cleaned

    def _complete_line(self, emitted: list[str]) -> None:
        line = self._line
        self._line = ""
        self._mode = "prefix"
        if self._keep_downloads:
            emitted.append(line)
            return
        if _is_download_link_line(line) and not _has_kept_office_link(line, self._keep_names):
            self._deferred.append(line)
            return
        settled = self._settle_download_line(line)
        if settled:
            emitted.append(settled)

    def _take_non_download(self) -> str:
        """Emit a non-Download prefix, holding a trailing ``[`` as a possible link."""
        bracket = self._line.rfind("[")
        if bracket == -1:
            text = self._line
            self._line = ""
            self._mode = "passthrough"
            return text
        head = self._line[:bracket]
        self._link = self._line[bracket:]
        self._line = ""
        self._mode = "link"
        return head

    def _link_char(self, char: str) -> str:
        """Hold a markdown span. An office-file link is deferred until a create succeeds."""
        self._link += char
        if char == "\n":
            text = _strip_office_markdown(self._link, self._keep_names)
            self._link = ""
            self._mode = "prefix"
            return text
        if "](" in self._link and char == ")":
            text = self._link
            self._link = ""
            self._mode = "passthrough"
            if _strip_office_markdown(text, self._keep_names) != text:
                self._deferred.append(text)
                return ""
            return text
        if re.fullmatch(r"\[[^\]]*\]", self._link):
            return ""
        if "](" not in self._link and re.match(r"\[[^\]]*\]", self._link):
            text = self._link
            self._link = ""
            self._mode = "passthrough"
            return text
        if len(self._link) > 600 and "](" not in self._link:
            text = self._link
            self._link = ""
            self._mode = "passthrough"
            return text
        return ""

    def _feed_free(self, char: str) -> str:
        if self._mode == "link":
            return self._link_char(char)
        if char == "[":
            self._mode = "link"
            self._link = "["
            return ""
        if char == "\n":
            self._mode = "prefix"
        return char

    def feed(self, text: str) -> str:
        if self._keep_downloads:
            return text

        emitted: list[str] = []
        for char in text:
            if self._mode in {"passthrough", "link"}:
                emitted.append(self._feed_free(char))
                continue

            self._line += char
            if self._mode == "candidate":
                if char == "\n":
                    self._complete_line(emitted)
                continue

            if char == "\n":
                emitted.append(self._line)
                self._line = ""
                self._mode = "prefix"
                continue

            status = _download_prefix_status(self._line)
            if status == "candidate":
                self._mode = "candidate"
            elif status == "no":
                emitted.append(self._take_non_download())

        return "".join(emitted)

    def mark_successful_creation(self) -> str:
        """Keep and release held link lines once a create tool succeeds."""
        self._keep_downloads = True
        pending = "".join(self._deferred) + self._line + self._link
        self._deferred.clear()
        self._line = ""
        self._link = ""
        self._mode = "prefix"
        return pending

    def finish(self) -> str:
        """Flush ordinary pending text and discard unbacked link lines."""
        link = _strip_office_markdown(self._link, self._keep_names)
        if self._keep_downloads:
            pending = "".join(self._deferred) + self._line + self._link
        else:
            pending = self._line
            if _is_download_link_line(pending) and not _has_kept_office_link(
                pending, self._keep_names
            ):
                pending = ""
            else:
                pending = self._settle_download_line(pending)
            pending += link
        self._deferred.clear()
        self._line = ""
        self._link = ""
        self._mode = "prefix"
        return pending
