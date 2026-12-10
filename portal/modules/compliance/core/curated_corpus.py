"""The curated NERC CIP requirement corpus: load, requirement text, revision diff."""

from __future__ import annotations

import hashlib
import json
import re
from bisect import bisect_right
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from portal.modules.compliance.core import cip_register

_DATA = Path(__file__).resolve().parent.parent / "data"
CURATED_PATH = _DATA / "curated" / "nerc_cip_requirements_v1.json"

# Typographic glyphs -> one plain character, so a Part reads the same across revisions.
_GLYPHS = {
    0x0002: "-",
    0x00AD: "",
    0x00B7: "•",
    0x2010: "-",
    0x2011: "-",
    0x2012: "-",
    0x2013: "-",
    0x2018: "'",
    0x2019: "'",
    0x201C: '"',
    0x201D: '"',
    0x2022: "•",
    0xF0A7: "•",
    0xF0B7: "•",
}
_RUNHDR_RE = re.compile(r"^CIP[-‐]\d{3}[-‐][\w.]+\s+[-‐–—]\s+\S")
_TITLE_RE = re.compile(r"^(?:Attachment|Appendix) \d+$")
_FOOTER_RES = (re.compile(r"^Page \d+ of \d+$"), re.compile(r"^\d{1,3}$"))
_R_RE = re.compile(
    r"(?ms)^R(\d+)\.\s+(?P<body>.*?)\[(?:Violation\s+Risk\s+Factor|VRF)\s*:\s*(?P<vrf>[^\];]+?)\s*"
    r"(?:;\s*)?(?:Time-?\s*Horizon\s*:\s*(?P<horizon>[^\]]+?)\s*)?\]"
)
_SECOND_BRACKET_RE = re.compile(r"\s*\[?\s*Time-?\s*Horizon\s*:\s*(?P<horizon>[^\]]+?)\s*\]")
_M_RE = re.compile(r"(?m)^M(\d+)\.\s+")
_END_RE = re.compile(r"(?m)^(?:C\.\s+Compliance\b|Violation Severity Level)")
_ITEM_RE = re.compile(r"(?m)^(\d+(?:\.\d+)+)\.?\s+")
_SECTION_RES = (
    re.compile(r"(?m)^Section (\d+)\.\s+[A-Z][^\n:]*:"),
    re.compile(r"(?m)^(\d)\.\s+(?:High|Medium|Low) Impact Rating \([HML]\)\s*$"),
)
_TABLE_HEADER = ("Part", "Applicable Systems", "Measures")
_FIELDS = ("verbatim_text", "applicable_systems", "measure_text")


_WRAP_HYPHEN_RE = re.compile(r"(?<=[\w)])[-] (?=[a-z0-9])")


def canonical(text: str) -> str:
    """Page text with line breaks reflowed and typographic glyphs normalised."""
    reflowed = re.sub(r"\s+", " ", text.translate(_GLYPHS).replace("\xa0", " ")).strip()
    return _WRAP_HYPHEN_RE.sub("-", reflowed)


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


class _Document:
    """The PDF's content lines joined into one text, each offset mapped to its 1-based page."""

    def __init__(self, pdf: Path) -> None:
        import pdfplumber

        lines: list[str] = []
        pages: list[int] = []
        self.titles: list[tuple[int, str]] = []
        with pdfplumber.open(pdf) as opened:
            for number, page in enumerate(opened.pages, 1):
                kept, title = self._lines(page.extract_text() or "")
                if title:
                    self.titles.append((sum(len(line) + 1 for line in lines), title))
                lines.extend(kept)
                pages.extend([number] * len(kept))
        self.text = "\n".join(lines)
        self._offsets = []
        offset = 0
        for line in lines:
            self._offsets.append(offset)
            offset += len(line) + 1
        self._pages = pages

    @staticmethod
    def _lines(page_text: str) -> tuple[list[str], str]:
        """Content lines of one page, and the bare title it opens with ("Attachment 2")."""
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in page_text.split("\n")]
        lines = [line for line in lines if line]
        if not lines:
            return [], ""
        if _RUNHDR_RE.match(lines[0]):
            lines = lines[1:]
        if lines and any(rx.match(lines[-1]) for rx in _FOOTER_RES) and len(lines) > 1:
            lines = lines[:-1]
        if lines and _TITLE_RE.match(lines[0]):
            return lines[1:], lines[0]
        return lines, ""

    def pages(self, start: int, end: int) -> list[int]:
        first = self._pages[bisect_right(self._offsets, start) - 1]
        last = self._pages[bisect_right(self._offsets, max(start, end - 1)) - 1]
        return list(range(first, last + 1))


@dataclass
class Reading:
    """One Part (or Part-less requirement) as the automated reader reads it from a PDF."""

    id: str
    standard: str
    requirement: str
    part: str
    verbatim_text: str
    applicable_systems: str
    measure_text: str
    pages: list[int] = field(default_factory=list)
    lead_in: str = ""


@dataclass
class RevisionReading:
    standard: str
    source_pdf: str
    source_sha256: str
    lead_ins: dict[str, dict[str, Any]]
    parts: list[Reading]


def _statement_end(match: re.Match[str], text: str) -> tuple[str, int]:
    """(time horizon, offset after the statement's risk brackets)."""
    if match.group("horizon"):
        return match.group("horizon"), match.end()
    second = _SECOND_BRACKET_RE.match(text, match.end())
    if second:
        return second.group("horizon"), second.end()
    return "", match.end()


def _statements(text: str) -> dict[str, dict[str, Any]]:
    """R number -> its statement, VRF, time horizon and offsets."""
    found: dict[str, dict[str, Any]] = {}
    for match in _R_RE.finditer(text):
        number = f"R{match.group(1)}"
        if number in found:
            continue
        horizon, end = _statement_end(match, text)
        found[number] = {
            "text": canonical(match.group("body")),
            "vrf": canonical(match.group("vrf")),
            "time_horizon": canonical(horizon),
            "start": match.start(),
            "end": end,
        }
    return found


def _items(region: str, first: str | None = None) -> list[tuple[str, str, int, int, int]]:
    """(part, own text, marker start, body start, end) of each numbered item, children excluded."""
    marks = [(m.group(1), m.start(), m.end()) for m in _ITEM_RE.finditer(region)]
    out = []
    for index, (part, start, body_start) in enumerate(marks):
        end = marks[index + 1][1] if index + 1 < len(marks) else len(region)
        body = region[body_start:end].strip()
        if body and (first is None or part.split(".")[0] == first):
            out.append((part, canonical(body), start, body_start, end))
    return out


def _table_rows(table: Any, page_number: int, page_text: str) -> list[dict[str, Any]]:
    """Data rows of one Part / Applicable Systems / Requirement(s) / Measures table."""
    extracted = table.extract()
    header = next(
        (
            index
            for index, row in enumerate(extracted[:5])
            if all(name in row for name in _TABLE_HEADER)
        ),
        None,
    )
    if header is None:
        return []
    columns: list[tuple[str, float]] = []
    for name, box in zip(extracted[header], table.rows[header].cells, strict=True):
        if box is not None and name and all(name != known for known, _ in columns):
            columns.append((name, (box[0] + box[2]) / 2))
    names = [name for name, _ in columns]
    centers = [center for _, center in columns]
    caption = " ".join(cell or "" for cell in extracted[max(header - 1, 0)]) + page_text
    requirement = re.search(r"Table (R\d+)", canonical(caption))
    rows = []
    for cells, texts in zip(table.rows[header + 1 :], extracted[header + 1 :], strict=True):
        values = [""] * len(names)
        for box, cell_text in zip(cells.cells, texts, strict=True):
            if box is not None and cell_text:
                center = (box[0] + box[2]) / 2
                column = min(range(len(names)), key=lambda i: abs(centers[i] - center))
                values[column] = f"{values[column]} {cell_text}".strip()
        rows.append(
            {
                "page": page_number,
                "requirement": requirement.group(1) if requirement else "",
                **dict(zip(names, (canonical(value) for value in values), strict=True)),
            }
        )
    return rows


def _table_parts(pdf: Path) -> list[dict[str, Any]]:
    """Table rows with continuation rows joined into the Part row they continue."""
    import pdfplumber

    joined: list[dict[str, Any]] = []
    with pdfplumber.open(pdf) as opened:
        for page_number, page in enumerate(opened.pages, 1):
            page_text = page.extract_text() or ""
            for table in page.find_tables():
                for row in _table_rows(table, page_number, page_text):
                    previous = joined[-1] if joined else None
                    if row["Part"] or not previous or previous["requirement"] != row["requirement"]:
                        joined.append({**row, "pages": [page_number]})
                        continue
                    previous["pages"].append(page_number)
                    for name in previous.keys() & row.keys():
                        if row[name] and name not in ("page", "requirement", "Part"):
                            previous[name] = f"{previous[name]} {row[name]}".strip()
    return joined


def _reading(
    standard: str,
    requirement: str,
    part: str,
    row: dict[str, str],
    pages: list[int],
    label: str = "Part",
) -> Reading:
    address = f"{standard} {requirement}" + (f" {label} {part}" if part else "")
    return Reading(
        id=address,
        standard=standard,
        requirement=requirement,
        part=part,
        verbatim_text=row.get("verbatim_text", ""),
        applicable_systems=row.get("applicable_systems", ""),
        measure_text=row.get("measure_text", ""),
        pages=pages,
        lead_in=row.get("lead_in", ""),
    )


def _table_readings(standard: str, rows: list[dict[str, Any]]) -> list[Reading]:
    return [
        _reading(
            standard,
            row["requirement"],
            row["Part"],
            {
                "verbatim_text": row.get("Requirements") or row.get("Requirement", ""),
                "applicable_systems": row.get("Applicable Systems", ""),
                "measure_text": row.get("Measures", ""),
            },
            row["pages"],
        )
        for row in rows
        if row["Part"]
    ]


def _prose_readings(
    standard: str, number: str, region: str, base: int, doc: _Document, systems: str = ""
) -> list[Reading]:
    """Parts laid out as a numbered list; applicability is the parent item's text when it has one."""
    items = _items(region, number[1:])
    own = {part: text for part, text, _, _, _ in _items(region)}
    return [
        _reading(
            standard,
            "Attachment 1" if systems else number,
            part,
            {
                "verbatim_text": text,
                "applicable_systems": systems,
                "lead_in": own.get(part.rsplit(".", 1)[0], ""),
            },
            doc.pages(base + start, base + end),
        )
        for part, text, start, _, end in items
    ]


def _attachment_region(doc: _Document) -> tuple[int, int]:
    """Attachment 1 runs from its first section title to the page where the next attachment begins."""
    start = re.search(
        r"(?m)^(?:Required Sections for Cyber Security Plan\(s\)|Impact Rating Criteria)", doc.text
    )
    if not start:
        return 0, 0
    opened = [title for offset, title in doc.titles if offset <= start.start()]
    later = [
        offset
        for offset, title in doc.titles
        if offset > start.start() and title != (opened[-1] if opened else "")
    ]
    return start.start(), min(later) if later else len(doc.text)


def _sections(region: str) -> list[tuple[int, str, int, int, str]]:
    """(header start, number, header end, style) of every attachment section, in page order."""
    found = []
    for index, rx in enumerate(_SECTION_RES):
        for match in rx.finditer(region):
            found.append(
                (match.start(), match.group(1), match.end(), "tier" if index else "section")
            )
    return sorted(found)


def _attachment_readings(standard: str, doc: _Document) -> list[Reading]:
    """Attachment 1 sections and their items: a titled section is a Part row, an impact tier a Section row."""
    begin, finish = _attachment_region(doc)
    if not begin:
        return []
    region = doc.text[begin:finish]
    sections = _sections(region)
    out: list[Reading] = []
    for index, (header_start, number, header_end, style) in enumerate(sections):
        limit = sections[index + 1][0] if index + 1 < len(sections) else len(region)
        body = region[header_end:limit]
        items = _items(body, number)
        head_end = items[0][2] if items else len(body)
        heading = region[header_start:header_end]
        tier = heading if style == "tier" else ""
        head = canonical(heading + region[header_end : header_end + head_end])
        out.append(
            _reading(
                standard,
                "Attachment 1",
                number,
                {"verbatim_text": head, "applicable_systems": ""},
                doc.pages(begin + header_start, begin + header_end + head_end),
                "Section" if style == "tier" else "Part",
            )
        )
        own = {part: text for part, text, _, _, _ in items}
        base = begin + header_end
        out.extend(
            _reading(
                standard,
                "Attachment 1",
                part,
                {
                    "verbatim_text": text,
                    "applicable_systems": canonical(tier),
                    "lead_in": own.get(part.rsplit(".", 1)[0], "") or head,
                },
                doc.pages(base + start, base + end),
            )
            for part, text, start, _, end in items
        )
    return out


def read_revision(pdf: Path | str) -> RevisionReading:
    """The automated reading of one standard revision: lead-ins and Parts, verbatim, with pages."""
    pdf = Path(pdf)
    doc = _Document(pdf)
    statements = _statements(doc.text)
    measures = {f"M{match.group(1)}": match for match in _M_RE.finditer(doc.text)}
    match = re.search(r"CIP-\d{3}-[\w.]+", canonical(doc.text[:3000]))
    standard = match.group(0) if match else pdf.stem.upper()
    lead_ins: dict[str, dict[str, Any]] = {}
    parts: list[Reading] = []
    tables = _table_parts(pdf)
    starts = sorted(stamp["start"] for stamp in statements.values())
    for number, stamp in statements.items():
        following = min(
            (start for start in starts if start > stamp["start"]), default=len(doc.text)
        )
        end = _END_RE.search(doc.text, stamp["end"])
        limit = min(following, end.start()) if end else following
        lead_ins[number] = {
            "text": stamp["text"],
            "vrf": stamp["vrf"],
            "time_horizon": stamp["time_horizon"],
            "pages": doc.pages(stamp["start"], stamp["start"] + len(stamp["text"])),
        }
        measure = measures.get(f"M{number[1:]}")
        if measure and measure.start() < limit:
            lead_ins[number]["measure"] = canonical(doc.text[measure.end() : limit])
            lead_ins[number]["measure_pages"] = doc.pages(measure.start(), measure.end())
            limit = measure.start()
        rows = [row for row in tables if row["requirement"] == number]
        if rows:
            parts.extend(_table_readings(standard, rows))
        else:
            base = stamp["end"]
            found = _prose_readings(standard, number, doc.text[base:limit], base, doc)
            parts.extend(found)
            if not found:
                parts.append(
                    _reading(
                        standard,
                        number,
                        "",
                        {"verbatim_text": stamp["text"]},
                        lead_ins[number]["pages"],
                    )
                )
    parts.extend(_attachment_readings(standard, doc))
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    return RevisionReading(standard, pdf.name, digest, lead_ins, parts)


def load_corpus(path: Path | str = CURATED_PATH) -> dict[str, dict[str, Any]]:
    """Curated rows by id; an absent corpus file yields no rows."""
    target = Path(path)
    if not target.is_file():
        return {}
    loaded = json.loads(target.read_text(encoding="utf-8"))
    rows = loaded.get("nodes") if isinstance(loaded, dict) else loaded
    return {str(row["id"]): row for row in rows or []}


@lru_cache(maxsize=1)
def _corpus() -> dict[str, dict[str, Any]]:
    return load_corpus()


def requirement_text(node_id: str) -> dict[str, str]:
    """Curated text for one requirement id, else the register's, labelled by ``source``."""
    curated = _corpus().get(node_id)
    if curated is not None:
        pick = lambda key: str(curated.get(key) or "")  # noqa: E731 - one-line field read
        return {
            "verbatim_text": pick("verbatim_text"),
            "measure_text": pick("measure_text"),
            "applicable_systems": pick("applicable_systems"),
            "lead_in": pick("lead_in_text"),
            "source": "curated",
        }
    node = cip_register.node_index().get(node_id)
    if node is None:
        return {
            "verbatim_text": "",
            "measure_text": "",
            "applicable_systems": "",
            "lead_in": "",
            "source": "unavailable",
        }
    parent = next(
        (
            candidate.verbatim_text
            for candidate in cip_register.Register.load().nodes
            if candidate.standard == node.standard
            and candidate.requirement == node.requirement
            and candidate.granularity == "requirement"
        ),
        "",
    )
    return {
        "verbatim_text": node.verbatim_text,
        "measure_text": node.measure_text,
        "applicable_systems": node.applicable_systems,
        "lead_in": parent,
        "source": "register",
    }


def _diff_rows(reading: RevisionReading, curated: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Parts whose reading differs from the corpus row of the same id, and Parts only one side has."""
    review: list[dict[str, Any]] = []
    lead_ins = reading.lead_ins
    read_ids = {part.id for part in reading.parts}
    for part in reading.parts:
        row = curated.get(part.id)
        if row is None:
            review.append({"id": part.id, "change": "ADDED"})
            continue
        lead = lead_ins.get(part.requirement, {}).get("text", "")
        lead_measure = lead_ins.get(part.requirement, {}).get("measure", "")
        lead_in = " ".join(value for value in (lead, part.lead_in) if value)
        pairs = [
            ("verbatim_text", str(row.get("verbatim_text") or ""), part.verbatim_text),
            (
                "applicable_systems",
                str(row.get("applicable_systems") or ""),
                part.applicable_systems,
            ),
            ("measure_text", str(row.get("measure_text") or ""), part.measure_text or lead_measure),
        ]
        if part.part:
            pairs.append(("lead_in", str(row.get("lead_in_text") or ""), lead_in))
        fields = [name for name, was, now in pairs if _squash(was) != _squash(now)]
        if fields:
            review.append({"id": part.id, "change": "CHANGED", "fields": fields})
    for number, lead in lead_ins.items():
        node_id = f"{reading.standard} {number}"
        if node_id in read_ids:
            continue
        read_ids.add(node_id)
        row = curated.get(node_id)
        if row is None:
            review.append({"id": node_id, "change": "ADDED"})
            continue
        pairs = [
            ("verbatim_text", str(row.get("verbatim_text") or ""), lead["text"]),
            ("measure_text", str(row.get("measure_text") or ""), lead.get("measure", "")),
        ]
        fields = [name for name, was, now in pairs if _squash(was) != _squash(now)]
        if fields:
            review.append({"id": node_id, "change": "CHANGED", "fields": fields})
    review.extend(
        {"id": node_id, "change": "REMOVED"} for node_id in sorted(set(curated) - read_ids)
    )
    return {
        "standard": reading.standard,
        "source_pdf": reading.source_pdf,
        "source_sha256": reading.source_sha256,
        "parts_read": len(read_ids),
        "review": review,
    }


def diff_revision(pdf: Path | str, corpus: Path | str | None = None) -> dict[str, Any]:
    """Parts of one PDF revision that differ from the curated corpus and need review."""
    reading = read_revision(Path(pdf))
    rows = load_corpus(corpus or CURATED_PATH)
    curated = {
        node_id: row
        for node_id, row in rows.items()
        if str(row.get("standard", "")).casefold() == reading.standard.casefold()
    }
    return _diff_rows(reading, curated)


def main(argv: list[str] | None = None) -> int:
    """``python -m portal.modules.compliance.core.curated_corpus diff --pdf <file>``."""
    import argparse

    parser = argparse.ArgumentParser(prog="curated_corpus")
    sub = parser.add_subparsers(dest="command", required=True)
    differ = sub.add_parser("diff", help="list Parts of a PDF revision that differ from the corpus")
    differ.add_argument("--pdf", required=True)
    differ.add_argument("--corpus", default=str(CURATED_PATH))
    args = parser.parse_args(argv)
    result = diff_revision(args.pdf, args.corpus)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 1 if result["review"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
