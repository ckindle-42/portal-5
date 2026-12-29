"""PDF-page rendering + figure-page selection — moved from
``rag_multimodal`` (SEAM V1 P2).

``render_pages`` is the only impure part (it shells to pymupdf and writes PNGs);
``figure_pages`` is pure over the ``_PAGE_TEXT_LEN`` map ``render_pages``
populates. Rendered files are tagged with a hash of the source PDF's resolved
path so two same-stem PDFs in one KB cannot overwrite each other, and the
returned list reports the source document's full page count (``truncated``)
when the page limit cuts rendering short.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

MAX_PAGES = int(os.environ.get("RAG_MAX_PAGES", "500"))


class RenderedPages(list[tuple[int, str]]):
    """Rendered pages plus the source document's full page count."""

    total_pages: int = 0

    @property
    def truncated(self) -> bool:
        return self.total_pages > len(self)


# S0: how much extractable text a rendered page had. A page whose text layer is
# already rich is, by definition, covered by the prose chunks — transcribing it
# would duplicate the text arm. Populated by `render_pages`, consumed by
# `figure_pages`.
_PAGE_TEXT_LEN: dict[str, int] = {}
# Below this many characters of extractable text, a page is treated as a figure.
FIGURE_PAGE_MAX_TEXT = int(os.environ.get("RAG_FIGURE_PAGE_MAX_TEXT", "200"))

# SUBSTRATE_MIGRATION_V1 P3.1 (O7). "all" — index every rendered page in the
# visual arm (the pre-P3.1 behaviour: a prose page is then indexed twice, once
# as text chunks and once as a page image, and searched with the same qvec —
# the collision VL_TEXT_GATE exists to referee). "figures" — index only the
# pages `figure_pages` keeps, so a prose page lives in the text arm only.
VISUAL_SCOPE = os.environ.get("RAG_VISUAL_SCOPE", "all")


def render_pages(pdf_path: str, out_dir: Path, dpi: int = 150) -> list[tuple[int, str]]:
    import pymupdf

    out_dir.mkdir(parents=True, exist_ok=True)
    pages = RenderedPages()
    # pymupdf.open is the Document class itself (open = Document), whose __init__
    # is untyped and lacks a recognised __iter__ — treat the handle as untyped
    # and duck-type the Page objects it yields.
    doc: Any = pymupdf.open(pdf_path)  # type: ignore[no-untyped-call]
    pages.total_pages = len(doc)
    # Two PDFs with the same stem in one KB must not overwrite each other's pages.
    tag = hashlib.sha1(str(Path(pdf_path).resolve()).encode()).hexdigest()
    for i, page in enumerate(doc):
        if i >= MAX_PAGES:
            break
        p = out_dir / f"{Path(pdf_path).stem}_{tag}_p{i:04d}.png"
        page.get_pixmap(dpi=dpi).save(str(p))
        pages.append((i, str(p)))
        _PAGE_TEXT_LEN[str(p)] = len(page.get_text().strip())
    doc.close()
    return pages


def figure_pages(pages: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """S0: the subset of pages worth transcribing.

    Deterministic, not model-judgement. The obvious design — prompt the vision
    model to answer NONE on a body-text page — was measured and does not hold:
    the strongest transcribers are OCR models that transcribe *everything*
    (glm-ocr, Nanonets-OCR2, minicpm-v4.5 all scored 0/4 on NONE discipline).
    Trusting self-abstention would duplicate every prose page into the text arm.
    PyMuPDF already tells us the text-layer length for free during render, so
    the filter is exact and costs nothing — and it makes NONE discipline
    irrelevant to model selection."""
    return [(pn, img) for pn, img in pages if _PAGE_TEXT_LEN.get(img, 0) < FIGURE_PAGE_MAX_TEXT]
