"""
Document Tools MCP Server
Exposes Word, PowerPoint, and Excel document creation as MCP tools.
Generated files are saved under the workspace's generated/documents directory.

Requires: pip install python-docx python-pptx openpyxl
Start with: python -m mcp.documents.document_mcp
"""

from __future__ import annotations

import glob
import ipaddress
import json
import logging
import os
import socket
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urlparse
from xml.etree import ElementTree

from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.platform.data_loader import load_data
from portal.platform.mcp_host import eval_scope
from portal.platform.mcp_host.build_info import build_info
from portal.platform.mcp_host.delivery import category_output_dir
from portal.platform.mcp_host.eval_scope import bind_native_context
from portal.platform.mcp_host.owui_files import publish_file_sync
from portal.platform.mcp_host.tool_support import align_native_tools

if TYPE_CHECKING:
    from docx.document import Document
    from docx.text.paragraph import Paragraph

port = int(os.getenv("DOCUMENTS_MCP_PORT", "8913"))
mcp = MCPServer("document-tools")

# MCPServer.custom_route() has no return annotation upstream (mcp SDK), so mypy
# sees its decorator result as Any and flags every routed handler with
# untyped-decorator. Bind the concrete decorator type once so handlers keep
# their annotations.
_route: Callable[
    ...,
    Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
] = mcp.custom_route

OUTPUT_DIR = Path(os.getenv("WORKSPACE_DIR") or os.getenv("OUTPUT_DIR") or "data/generated")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATES_DIR = Path(__file__).resolve().parents[4] / "config" / "documents" / "templates"


def _published(output_path: Path, noun: str) -> dict[str, Any]:
    """Publish a freshly generated file through Open WebUI and shape the tool result. Under a
    WFE evaluation scope nothing is published: the file stays in the run's namespace and a
    creation receipt is written beside it."""
    scope = eval_scope.EVAL_SCOPE.get()
    if scope:
        rec = eval_scope.receipt(OUTPUT_DIR, scope, noun, output_path)
        return {
            "success": True,
            "filename": output_path.name,
            "receipt": rec,
            "message": f"{noun} created: {output_path.name}",
        }
    pub = publish_file_sync(output_path)
    if "error" in pub:
        # N-22: the file exists; saying success:false orphaned it and invited a duplicate retry.
        return {
            "success": True,
            "published": False,
            "filename": output_path.name,
            "publish_error": pub["error"],
            "message": f"{noun} created at {output_path.name}, but publishing to Open WebUI failed: {pub['error']}",
        }
    return {
        "success": True,
        "filename": pub["filename"],
        "download_url": pub["url"],
        "message": f"{noun} created: {pub['filename']}. [Download]({pub['url']})",
    }


def _with_optional_pdf(result: dict[str, Any], output_path: Path, also_pdf: bool) -> dict[str, Any]:
    if not also_pdf or not result.get("success"):
        return result
    pdf = export_pdf(str(output_path))
    if pdf.get("success"):
        result["pdf"] = pdf
    else:
        result["pdf_note"] = pdf.get("error", "PDF export unavailable")
    return result


def _load_template(template: str | None) -> dict[str, Any]:
    if not template:
        return {}
    safe = "".join(c for c in template if c.isalnum() or c in ("-", "_"))
    path = TEMPLATES_DIR / f"{safe}.json"
    if not safe or not path.is_file():
        raise ValueError(f"Unknown document template: {template}")
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


def _unknown_keys(items: Any, allowed: tuple[str, ...], where: str) -> dict[str, Any] | None:
    """A structured error when an item carries a key the tool would silently drop, else None.

    A create tool must not report success for content it ignored: the model would tell the
    user it wrote text that is not in the file. The error names the accepted keys so the
    model can retry."""
    for i, item in enumerate(items or [], 1):
        if not isinstance(item, dict):
            return {
                "success": False,
                "error": f"{where} {i} must be an object with the keys: {', '.join(allowed)}",
            }
        if extra := sorted(set(item) - set(allowed)):
            return {
                "success": False,
                "error": f"unknown key(s) {extra} in {where} {i}; accepted keys: {', '.join(allowed)}",
            }
    return None


def _non_scalar_cell(rows: Any, where: str) -> dict[str, Any] | None:
    """A structured error when a row is not a flat list of cell values, else None.

    openpyxl's own message ("Cannot convert ['a', 'b'] to Excel") does not say which field is
    wrong, so a seat that nested its header row (``headers: [["a", "b"]]``) retried the same
    call until its budget ran out (WFE wfe_documents_20261017g doc-create-06)."""
    for i, row in enumerate(rows or [], 1):
        cells = row if isinstance(row, list) else [row]
        if any(isinstance(c, (list, dict)) for c in cells):
            return {
                "success": False,
                "error": f"{where} {i} must be a flat list of cell values (text or numbers), "
                f'e.g. ["Name", "Score"]; got {row!r}',
            }
    return None


def _add_hyperlink(paragraph: Paragraph, text: str, url: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    relationship = paragraph.part.relate_to(
        url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", True
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship)
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    props.append(color)
    run.append(props)
    node = OxmlElement("w:t")
    node.text = text
    run.append(node)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def _render_inline(paragraph: Paragraph, node: ElementTree.Element) -> None:
    if node.text:
        paragraph.add_run(node.text)
    for child in node:
        text = "".join(child.itertext())
        if child.tag == "a":
            _add_hyperlink(paragraph, text, child.attrib.get("href", ""))
        else:
            run = paragraph.add_run(text)
            run.bold = child.tag in {"strong", "b"}
            run.italic = child.tag in {"em", "i"}
            if child.tag == "code":
                run.font.name = "Courier New"
        if child.tail:
            paragraph.add_run(child.tail)


def _render_markdown(doc: Document, content: str) -> None:
    import markdown
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    html = markdown.markdown(content, extensions=["extra", "sane_lists"])
    root = ElementTree.fromstring(f"<root>{html}</root>")

    def render_list(node: ElementTree.Element, level: int = 0, ordered: bool = False) -> None:
        for item in node.findall("li"):
            para = doc.add_paragraph(style="List Number" if ordered else "List Bullet")
            para.paragraph_format.left_indent = Pt(18 * level)
            _render_inline(para, item)
            for child in item:
                if child.tag in {"ul", "ol"}:
                    render_list(child, level + 1, child.tag == "ol")

    for node in root:
        if node.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            doc.add_heading("".join(node.itertext()), level=int(node.tag[1]))
        elif node.tag == "p":
            _render_inline(doc.add_paragraph(), node)
        elif node.tag in {"ul", "ol"}:
            render_list(node, ordered=node.tag == "ol")
        elif node.tag == "blockquote":
            para = doc.add_paragraph(style="Intense Quote")
            _render_inline(para, node[0] if len(node) else node)
        elif node.tag == "pre":
            para = doc.add_paragraph()
            run = para.add_run("".join(node.itertext()))
            run.font.name = "Courier New"
            shading = OxmlElement("w:shd")
            shading.set(qn("w:fill"), "F2F2F2")
            para._p.get_or_add_pPr().append(shading)
        elif node.tag == "table":
            rows = node.findall(".//tr")
            width = max((len(row) for row in rows), default=1)
            table = doc.add_table(rows=len(rows), cols=width)
            table.style = "Table Grid"
            for row_index, row in enumerate(rows):
                for col_index, cell in enumerate(row):
                    target = table.cell(row_index, col_index)
                    target.text = "".join(cell.itertext())
                    if cell.tag == "th":
                        for run in target.paragraphs[0].runs:
                            run.bold = True
        elif node.tag == "hr":
            para = doc.add_paragraph("―" * 20)
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER


def _safe_remote_image(source: str) -> Path:
    import httpx

    parsed = urlparse(source)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Remote images must use https")
    for info in socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM):
        address = ipaddress.ip_address(info[4][0])
        if not address.is_global:
            raise ValueError("Private or local image addresses are not allowed")
    suffix = Path(parsed.path).suffix.lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff"}:
        suffix = ".img"
    destination = _unique_path("embedded_image", suffix.lstrip("."))
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        response = client.get(source)
        response.raise_for_status()
        if len(response.content) > 25 * 1024 * 1024:
            raise ValueError("Remote image exceeds 25 MiB")
        destination.write_bytes(response.content)
    return destination


def _resolve_input_path(file_path: str) -> Path:
    """Resolve a read tool's ``file_path``.

    An existing path is used as given. A bare filename (what a user says when
    they hand over "sales.xlsx") is looked up in OUTPUT_DIR, then OUTPUT_DIR/
    uploads (exact name, or OWUI's ``<uuid>_<name>`` form). Falls back to the
    given path so the caller's not-found error is unchanged.
    """
    scope = eval_scope.EVAL_SCOPE.get()
    if scope:  # a WFE row reads only its own fixtures and outputs
        try:
            return eval_scope.confine(OUTPUT_DIR, scope, file_path, sub="in")
        except eval_scope.ScopeError as e:
            # N-23: the read tools return PermissionError as their structured error.
            raise PermissionError(str(e)) from e
    given = Path(file_path)
    if given.exists() or given.name != file_path:
        try:
            return _readable(given)
        except PermissionError as refused:
            # OWUI may send an absolute path from its container. If that path
            # is not readable here, try only its basename through the same
            # confined upload/output lookup used for a bare filename.
            found = _lookup_bare_name(os.path.basename(file_path))
            if found is not None:
                return found
            raise refused
    if found := _lookup_bare_name(file_path):
        return found
    return given.resolve()  # not found anywhere: the caller's not-found error, unchanged


def _office_dir() -> Path:
    """Rule 11 write directory. OUTPUT_DIR is the workspace root in this container."""
    return category_output_dir("documents", root=OUTPUT_DIR)


def _lookup_bare_name(file_path: str) -> Path | None:
    """Find a bare filename in the output directory or its upload namespace."""
    uploads = OUTPUT_DIR / "uploads"
    for candidate in (_office_dir() / file_path, OUTPUT_DIR / file_path, uploads / file_path):
        if candidate.is_file():
            return _readable(candidate)
    if uploads.is_dir():
        matches = sorted(
            uploads.glob(f"*_{glob.escape(file_path)}"), key=lambda m: m.stat().st_mtime
        )
        if matches:
            return _readable(matches[-1])
        # Open WebUI hands the model a file by id (the context's resource-id), and stores it
        # as <id>_<name>: the id alone names the upload too.
        by_id = sorted(uploads.glob(f"{glob.escape(file_path)}_*"), key=lambda m: m.stat().st_mtime)
        if by_id:
            return _readable(by_id[-1])
    return None


def _readable(path: Path) -> Path:
    """N-23: a read stays inside OUTPUT_DIR (with its uploads) or DOCUMENTS_READ_ROOTS."""
    p = path.resolve()
    extra = [
        Path(r).expanduser().resolve()
        for r in os.getenv("DOCUMENTS_READ_ROOTS", "").split(os.pathsep)
        if r
    ]
    roots = [OUTPUT_DIR.resolve(), *extra]
    if not any(p == r or r in p.parents for r in roots):
        raise PermissionError(
            f"{path} is outside the readable roots {[str(r) for r in roots]} (set DOCUMENTS_READ_ROOTS to allow more)"
        )
    return p


def _resolve_image(source: str) -> Path:
    if source.startswith(("http://", "https://")):
        return _safe_remote_image(source)
    scope = eval_scope.EVAL_SCOPE.get()
    if scope:
        return eval_scope.confine(OUTPUT_DIR, scope, source, sub="in")
    name = Path(source).name
    root = OUTPUT_DIR.resolve()
    relative = Path(source) if Path(source).is_absolute() else OUTPUT_DIR / source
    candidates = [relative, _office_dir() / name]
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved.is_file() and resolved.is_relative_to(root):
            return resolved
    raise ValueError("Local images must be files within the output directory")


@_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "documents-mcp", **build_info()})


# Tool manifest for discovery
TOOLS_MANIFEST = load_data("config/inference", "tools_manifest_document_mcp")
_MANIFEST_NAMES = frozenset(t["name"] for t in TOOLS_MANIFEST)


@_route("/tools", methods=["GET"])
async def list_tools(request: Request) -> JSONResponse:
    return JSONResponse({"tools": TOOLS_MANIFEST})


@_route("/tools/{tool_name}", methods=["POST"])
async def invoke_tool(request: Request) -> JSONResponse:
    """REST dispatch endpoint used by portal-pipeline tool_registry."""
    tool_name = request.path_params.get("tool_name", "")
    try:
        body = await request.json()
    except Exception:
        body = {}
    arguments = body.get("arguments", body)
    try:
        scope = eval_scope.parse(body.get("eval")) if isinstance(body, dict) else None
    except eval_scope.ScopeError as e:
        return JSONResponse({"error": f"eval scope: {e}"}, status_code=400)
    # Only the manifest's tools are callable: globals() also holds internal helpers.
    if tool_name not in _MANIFEST_NAMES:
        return JSONResponse({"error": f"Unknown tool: {tool_name}"}, status_code=404)
    token = eval_scope.EVAL_SCOPE.set(scope)
    try:
        result = globals()[tool_name](**arguments)
        return JSONResponse(result)
    except eval_scope.ScopeError as e:
        return JSONResponse({"error": str(e)}, status_code=403)
    except TypeError as e:
        return JSONResponse({"error": f"Invalid arguments for '{tool_name}': {e}"}, status_code=400)
    except Exception as e:
        logger.error("invoke_tool %s failed: %s", tool_name, e, exc_info=True)
        return JSONResponse({"error": str(e)}, status_code=500)
    finally:
        eval_scope.EVAL_SCOPE.reset(token)


logger = logging.getLogger(__name__)


def _unique_path(name: str, ext: str) -> Path:
    """Return a unique output path."""
    uid = uuid.uuid4().hex[:8]
    safe = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in name[:40]).strip("_")
    scope = eval_scope.EVAL_SCOPE.get()
    if scope:
        out = eval_scope.run_root(OUTPUT_DIR, scope) / "out"
        out.mkdir(exist_ok=True)
        return out / f"{safe}_{uid}.{ext}"
    return _office_dir() / f"{safe}_{uid}.{ext}"


@mcp.tool()
def create_word_document(
    title: str,
    content: str,
    author: str = "Portal AI",
    images: list[dict[str, Any]] | None = None,
    template: str | None = None,
    also_pdf: bool = False,
) -> dict[str, Any]:
    """
    Create a Word (.docx) document from a title and markdown-style content.

    Content supports:
    - '# Heading' → H1 heading
    - '## Heading' → H2 heading
    - '### Heading' → H3 heading
    - '- item' → bullet list item
    - Regular text → body paragraph
    - Pipe rows with a '|---|---|' separator line → a table (header row first)

    Args:
        title: Document title (also used as filename base)
        content: Document body; supports basic markdown headings and bullets
        author: Author name for document metadata (default "Portal AI")

    Returns:
        dict with success, path (server path), and filename
    """
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Inches, Pt, RGBColor
    except ImportError:
        return {
            "success": False,
            "error": "python-docx not installed. Run: pip install python-docx",
        }

    if bad := _unknown_keys(images, ("source", "path_or_url", "caption", "width_in"), "image"):
        return bad
    try:
        doc = Document()
        theme = _load_template(template)
        doc.core_properties.author = author
        doc.core_properties.title = title

        styles = doc.styles
        if theme.get("body_font"):
            styles["Normal"].font.name = theme["body_font"]
        if theme.get("heading_font"):
            for level in range(1, 7):
                styles[f"Heading {level}"].font.name = theme["heading_font"]
        if theme.get("accent_color"):
            color = RGBColor.from_string(theme["accent_color"].lstrip("#"))
            for level in range(1, 7):
                styles[f"Heading {level}"].font.color.rgb = color

        # Title heading
        heading = doc.add_heading(title, level=0)
        heading.runs[0].font.size = Pt(24)

        _render_markdown(doc, content)

        for image in images or []:
            source = image.get("source") or image.get("path_or_url")
            if not source:
                continue
            doc.add_picture(
                str(_resolve_image(str(source))), width=Inches(float(image.get("width_in", 6)))
            )
            if image.get("caption"):
                caption = doc.add_paragraph(str(image["caption"]))
                caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
                for run in caption.runs:
                    run.italic = True
                    run.font.size = Pt(9)

        if theme.get("footer"):
            footer = doc.sections[0].footer.paragraphs[0]
            footer.text = theme["footer"]
            footer.alignment = WD_ALIGN_PARAGRAPH.CENTER

        output_path = _unique_path(title, "docx")
        doc.save(str(output_path))
        return _with_optional_pdf(_published(output_path, "Document"), output_path, also_pdf)
    except Exception as e:
        logger.exception("Word document creation failed")
        return {"success": False, "error": str(e)}


@mcp.tool()
def create_powerpoint(
    title: str,
    slides: list[dict[str, Any]],
    author: str = "Portal AI",
    template: str | None = None,
    also_pdf: bool = False,
) -> dict[str, Any]:
    """
    Create a PowerPoint (.pptx) presentation.

    Each slide dict should have:
    - 'title': slide title (str)
    - 'content': slide body text or bullet points (str, newline-separated)
    - 'notes': speaker notes (str, optional)

    Args:
        title: Presentation title (used as filename base)
        slides: List of slide dicts with 'title', 'content', and optional 'notes'
        author: Author name for metadata (default "Portal AI")

    Returns:
        dict with success, path (server path), and filename
    """
    try:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.util import Inches
    except ImportError:
        return {
            "success": False,
            "error": "python-pptx not installed. Run: pip install python-pptx",
        }

    if bad := _unknown_keys(slides, ("title", "content", "notes", "chart", "images"), "slide"):
        return bad
    for n, slide_data in enumerate(slides or [], 1):
        if bad := _unknown_keys(
            [slide_data["chart"]] if slide_data.get("chart") else [],
            ("type", "title", "categories", "series"),
            f"chart of slide {n}",
        ) or _unknown_keys(
            slide_data.get("images"),
            ("source", "path_or_url", "left_in", "top_in", "width_in"),
            f"image of slide {n}",
        ):
            return bad
    try:
        prs = Presentation()
        theme = _load_template(template)
        prs.core_properties.author = author
        prs.core_properties.title = title

        # Title slide
        title_layout = prs.slide_layouts[0]
        title_slide = prs.slides.add_slide(title_layout)
        title_slide.shapes.title.text = title

        # Content slides
        content_layout = prs.slide_layouts[1]
        for slide_data in slides:
            slide = prs.slides.add_slide(content_layout)
            slide.shapes.title.text = slide_data.get("title", "")
            body = slide.placeholders[1]
            tf = body.text_frame
            tf.clear()

            body_text = slide_data.get("content", "")
            if isinstance(body_text, (list, tuple)):  # models often send bullets as a list
                body_text = "\n".join(str(item) for item in body_text)
            body_lines = [line for line in str(body_text).splitlines() if line.strip()]
            for index, line in enumerate(body_lines):
                paragraph = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
                _set_powerpoint_bullet(paragraph, line)

            if "notes" in slide_data and slide_data["notes"]:
                notes_slide = slide.notes_slide
                notes_slide.notes_text_frame.text = slide_data["notes"]

            chart_spec = slide_data.get("chart")
            if chart_spec:
                from pptx.chart.data import CategoryChartData
                from pptx.enum.chart import XL_CHART_TYPE

                chart_types = {
                    "bar": XL_CHART_TYPE.COLUMN_CLUSTERED,
                    "line": XL_CHART_TYPE.LINE,
                    "pie": XL_CHART_TYPE.PIE,
                }
                chart_data = CategoryChartData()  # type: ignore[no-untyped-call]  # python-pptx untyped upstream
                chart_data.categories = chart_spec.get("categories", [])
                for series in chart_spec.get("series", []):
                    chart_data.add_series(  # type: ignore[no-untyped-call]  # python-pptx untyped upstream
                        series.get("name", ""), series.get("values", [])
                    )
                graphic_frame = slide.shapes.add_chart(
                    chart_types.get(
                        str(chart_spec.get("type", "bar")).lower(), XL_CHART_TYPE.COLUMN_CLUSTERED
                    ),
                    Inches(1),
                    Inches(2),
                    Inches(8),
                    Inches(4.5),
                    chart_data,
                )
                graphic_frame.chart.has_title = bool(chart_spec.get("title"))
                if chart_spec.get("title"):
                    graphic_frame.chart.chart_title.text_frame.text = str(chart_spec["title"])

            for image in slide_data.get("images", []):
                source = image.get("source") or image.get("path_or_url")
                if source:
                    slide.shapes.add_picture(
                        str(_resolve_image(str(source))),
                        Inches(float(image.get("left_in", 1))),
                        Inches(float(image.get("top_in", 2))),
                        width=Inches(float(image.get("width_in", 6))),
                    )

            if theme.get("accent_color") and slide.shapes.title:
                color = RGBColor.from_string(  # type: ignore[no-untyped-call]  # python-pptx untyped upstream
                    theme["accent_color"].lstrip("#")
                )
                for paragraph in slide.shapes.title.text_frame.paragraphs:
                    for run in paragraph.runs:
                        run.font.color.rgb = color
                        if theme.get("heading_font"):
                            run.font.name = theme["heading_font"]

        output_path = _unique_path(title, "pptx")
        prs.save(str(output_path))
        return _with_optional_pdf(_published(output_path, "Presentation"), output_path, also_pdf)
    except Exception as e:
        logger.exception("Presentation creation failed")
        return {"success": False, "error": str(e)}


def _set_powerpoint_bullet(paragraph: Any, line: str) -> None:
    from pptx.oxml.ns import qn
    from pptx.oxml.xmlchemy import OxmlElement

    text = line.strip()
    if text.startswith(("- ", "* ", "• ")):
        text = text[2:].lstrip()
    paragraph.text = text
    paragraph.level = 0
    p_pr = paragraph._p.get_or_add_pPr()
    for tag in ("a:buNone", "a:buChar"):
        for existing in p_pr.findall(qn(tag)):
            p_pr.remove(existing)
    bullet = OxmlElement("a:buChar")
    bullet.set("char", "•")
    p_pr.insert_element_before(bullet, "a:tabLst", "a:defRPr", "a:extLst")


@mcp.tool()
def create_excel(
    title: str,
    data: list[Any] | None = None,
    sheets: list[dict[str, Any]] | None = None,
    sheet_name: str = "Sheet1",
    charts: list[dict[str, Any]] | None = None,
    also_pdf: bool = False,
) -> dict[str, Any]:
    """
    Create an Excel (.xlsx) spreadsheet.

    Simple usage (flat rows):
        data: List of rows (first row treated as headers), e.g. [["Name","Score"],["Alice",95]]
        sheet_name: Tab name (default "Sheet1")

    Advanced usage (multiple sheets):
        sheets: List of sheet dicts, each with 'name', 'headers', and 'rows'

    Args:
        title: Spreadsheet title (used as filename base)
        data: Simple list of rows (first row is headers)
        sheets: Advanced — list of sheet dicts with 'name', 'headers', 'rows'
        sheet_name: Sheet tab name when using data parameter (default "Sheet1")

    Returns:
        dict with success, path (server path), and filename
    """
    try:
        import openpyxl
        from openpyxl.styles import Font
    except ImportError:
        return {
            "success": False,
            "error": "openpyxl not installed. Run: pip install openpyxl",
        }

    if bad := _unknown_keys(sheets, ("name", "headers", "rows"), "sheet") or _unknown_keys(
        charts,
        (
            "sheet",
            "type",
            "title",
            "min_col",
            "max_col",
            "min_row",
            "max_row",
            "cats_col",
            "anchor",
        ),
        "chart",
    ):
        return bad
    if bad := _non_scalar_cell(data, "row"):
        return bad
    for n, sheet_data in enumerate(sheets or [], 1):
        if bad := _non_scalar_cell(
            [sheet_data.get("headers") or []], f"headers of sheet {n}"
        ) or _non_scalar_cell(sheet_data.get("rows"), f"sheet {n} row"):
            return bad
    try:
        wb = openpyxl.Workbook()
        wb.properties.title = title

        if data is not None:
            # Simple mode: flat list of rows
            ws = wb.active
            ws.title = sheet_name
            for i, row in enumerate(data):
                ws.append(row)
                if i == 0:
                    # Bold first row (headers)
                    for cell in ws[1]:
                        cell.font = Font(bold=True)
        elif sheets is not None:
            default_sheet = wb.active
            first = True
            for sheet_data in sheets:
                if first:
                    ws = default_sheet
                    ws.title = sheet_data.get("name", "Sheet1")
                    first = False
                else:
                    ws = wb.create_sheet(title=sheet_data.get("name", "Sheet"))

                headers = sheet_data.get("headers", [])
                if headers:
                    ws.append(headers)
                    for cell in ws[1]:
                        cell.font = Font(bold=True)

                for row in sheet_data.get("rows", []):
                    ws.append(row)
        else:
            return {"success": False, "error": "Provide either 'data' or 'sheets' parameter"}

        if charts:
            from openpyxl.chart import BarChart, LineChart, PieChart, Reference

            chart_types = {"bar": BarChart, "line": LineChart, "pie": PieChart}
            for spec in charts:
                target = wb[spec["sheet"]] if spec.get("sheet") in wb.sheetnames else wb.active
                chart = chart_types.get(str(spec.get("type", "bar")).lower(), BarChart)()
                chart.title = spec.get("title", "")
                chart.add_data(
                    Reference(
                        target,
                        min_col=int(spec["min_col"]),
                        max_col=int(spec["max_col"]),
                        min_row=int(spec["min_row"]),
                        max_row=int(spec["max_row"]),
                    ),
                    titles_from_data=True,
                )
                if spec.get("cats_col"):
                    chart.set_categories(
                        Reference(
                            target,
                            min_col=int(spec["cats_col"]),
                            max_col=int(spec["cats_col"]),
                            min_row=int(spec["min_row"]) + 1,
                            max_row=int(spec["max_row"]),
                        )
                    )
                target.add_chart(chart, spec.get("anchor", "H2"))

        output_path = _unique_path(title, "xlsx")
        wb.save(str(output_path))
        return _with_optional_pdf(_published(output_path, "Spreadsheet"), output_path, also_pdf)
    except Exception as e:
        logger.exception("Spreadsheet creation failed")
        return {"success": False, "error": str(e)}


def _docx_to_pdf(src: Path, out_path: Path) -> None:
    """Pure-Python docx→PDF via python-docx + PyMuPDF Story (no LibreOffice needed)."""
    from xml.sax.saxutils import escape

    import pymupdf
    from docx import Document as _Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    parts: list[str] = []
    for block in _Document(str(src)).iter_inner_content():
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if not text:
                continue
            style = block.style.name if block.style else ""
            if style.startswith("Heading"):
                level = min(int(next((c for c in style if c.isdigit()), "1")), 6)
                parts.append(f"<h{level}>{escape(text)}</h{level}>")
            elif style == "Title":
                parts.append(f"<h1>{escape(text)}</h1>")
            else:
                parts.append(f"<p>{escape(text)}</p>")
        elif isinstance(block, Table):
            rows = "".join(
                "<tr>" + "".join(f"<td>{escape(cell.text)}</td>" for cell in row.cells) + "</tr>"
                for row in block.rows
            )
            parts.append(f"<table>{rows}</table>")
    story: Any = pymupdf.Story(html="<html><body>" + "".join(parts) + "</body></html>")  # type: ignore[no-untyped-call]
    writer: Any = pymupdf.DocumentWriter(str(out_path))  # type: ignore[no-untyped-call]
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (36, 36, -36, -36)
    more = True
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()


@mcp.tool()
def convert_document(
    source_path: str,
    target_format: str,
) -> dict[str, Any]:
    """Convert a document to another format ('pdf', 'docx', 'pptx', 'xlsx').

    source_path accepts a full path, a bare filename, or an Open WebUI download
    URL (/api/v1/files/<id>/content/<name>); bare names resolve against the
    output directory. LibreOffice is preferred when installed; docx→pdf falls
    back to a pure-Python render (python-docx + PyMuPDF) without it. Other
    cross-format conversions require LibreOffice.
    """
    import shutil
    import subprocess

    _allowed_target_formats = frozenset({"pdf", "docx", "pptx", "xlsx"})

    try:
        src = _resolve_input_path(source_path)
    except PermissionError as e:  # N-23: a refusal is the tool's structured error, not a 500
        return {"error": str(e)}
    if not src.exists():
        return {"error": f"Source file not found: {source_path}"}

    target_format = target_format.lower().lstrip(".")
    if target_format not in _allowed_target_formats:
        return {
            "error": (
                f"Unsupported target_format {target_format!r}. "
                f"Allowed: {sorted(_allowed_target_formats)}"
            )
        }
    out_path = _unique_path(src.stem, target_format)

    # Attempt LibreOffice conversion for cross-format (best quality)
    try:
        result = subprocess.run(
            [
                "libreoffice",
                "--headless",
                "--convert-to",
                target_format,
                "--outdir",
                str(out_path.parent),
                str(src),
            ],
            capture_output=True,
            timeout=60,
        )
        if result.returncode == 0:
            # LibreOffice writes to same dir as source — find the output file
            converted = src.parent / f"{src.stem}.{target_format}"
            if converted.exists():
                shutil.move(str(converted), str(out_path))
                return {**_published(out_path, "Converted document"), "method": "libreoffice"}
    except (FileNotFoundError, subprocess.TimeoutExpired):
        logger.debug(
            "LibreOffice conversion failed (not installed or timed out) — using copy fallback"
        )
    except OSError as e:
        logger.debug("LibreOffice subprocess error: %s", e)

    # Fallback: copy with new extension (only meaningful for same-family formats)
    same_family = {
        frozenset({"docx", "doc"}),
        frozenset({"pptx", "ppt"}),
        frozenset({"xlsx", "xls"}),
    }
    src_ext = src.suffix.lstrip(".").lower()
    if src_ext == "docx" and target_format == "pdf":
        try:
            _docx_to_pdf(src, out_path)
            return {**_published(out_path, "Converted document"), "method": "pymupdf"}
        except Exception:
            logger.exception("Pure-Python docx→pdf fallback failed")
    is_same_family = any({src_ext, target_format} <= fam for fam in same_family)

    if not is_same_family:
        return {
            "error": (
                f"Cannot convert {src_ext!r} → {target_format!r} without LibreOffice. "
                "Install LibreOffice for PDF and cross-format conversion."
            ),
            "install": "brew install libreoffice  # or apt-get install libreoffice",
        }

    shutil.copy2(str(src), str(out_path))
    return {
        **_published(out_path, "Converted document"),
        "method": "copy",
        "note": f"Copied {src_ext} → {target_format}. "
        "Install LibreOffice for true format conversion.",
    }


@mcp.tool()
def export_pdf(source_path: str) -> dict[str, Any]:
    """Export a generated Office document to PDF (LibreOffice when installed,
    pure-Python docx→pdf fallback otherwise).

    Never renames or copies Office bytes into a misleading .pdf file.
    """
    return convert_document(source_path, "pdf")


@mcp.tool()
def prepare_embed_image(
    image_url: str,
    caption: str = "",
    width_in: float = 6.0,
) -> dict[str, Any]:
    """Build an image spec accepted by Word documents and PowerPoint slides."""
    return {"source": image_url, "caption": caption, "width_in": width_in}


@mcp.tool()
def list_generated_files() -> list[dict[str, Any]]:
    """List recently generated documents, newest first, including legacy root files."""
    files: list[dict[str, Any]] = []
    seen: set[str] = set()
    folders = [_office_dir()]
    if OUTPUT_DIR.is_dir():
        folders.append(OUTPUT_DIR)
    for folder in folders:
        entries = sorted(
            (f for f in folder.iterdir() if f.is_file()),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        for entry in entries:
            if entry.name in seen:
                continue
            seen.add(entry.name)
            files.append(
                {
                    "filename": entry.name,
                    "path": str(entry),
                    "size_bytes": entry.stat().st_size,
                    "type": entry.suffix.lstrip("."),
                }
            )
            if len(files) >= 20:
                return files
    return files


@mcp.tool()
def read_word_document(
    file_path: str,
    include_tables: bool = True,
) -> dict[str, Any]:
    """Extract text content and structure from an existing Word (.docx) file.

    Returns headings, paragraphs, and table data.

    Args:
        file_path:      Absolute path to the .docx file to read
        include_tables: Whether to include table cell content (default True)

    Returns:
        dict with success, metadata, content (list of blocks), and optional tables
    """
    try:
        from docx import Document as _Document
    except ImportError:
        return {
            "success": False,
            "error": "python-docx not installed. Run: pip install python-docx",
        }

    try:
        src = _resolve_input_path(file_path)
    except PermissionError as e:  # N-23: a refusal is the tool's structured error, not a 500
        return {"success": False, "error": str(e)}
    if not src.exists():
        return {"success": False, "error": f"File not found: {file_path}"}
    if src.suffix.lower() != ".docx":
        return {"success": False, "error": f"Expected .docx file, got: {src.suffix}"}

    try:
        doc = _Document(str(src))
        blocks: list[dict[str, Any]] = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            style = para.style.name if para.style else "Normal"
            blocks.append({"type": style, "text": text})

        result: dict[str, Any] = {
            "success": True,
            "filename": src.name,
            "author": doc.core_properties.author or "",
            "title": doc.core_properties.title or "",
            "paragraph_count": len(blocks),
            "content": blocks,
        }

        if include_tables and doc.tables:
            tables_data = []
            for i, table in enumerate(doc.tables):
                rows = []
                for row in table.rows:
                    rows.append([cell.text.strip() for cell in row.cells])
                tables_data.append({"table_index": i, "rows": rows})
            result["tables"] = tables_data

        return result
    except Exception as e:
        logger.exception("Word document read failed")
        return {"success": False, "error": str(e)}


@mcp.tool()
def read_excel(
    file_path: str,
    max_rows: int = 500,
) -> dict[str, Any]:
    """Extract data from an existing Excel (.xlsx) spreadsheet.

    Returns sheet names and row data for each sheet.

    Args:
        file_path: Absolute path to the .xlsx file to read
        max_rows:  Maximum rows to return per sheet (default 500)

    Returns:
        dict with success, filename, sheet_count, and sheets (list of sheet dicts)
    """
    try:
        import openpyxl as _openpyxl
    except ImportError:
        return {"success": False, "error": "openpyxl not installed. Run: pip install openpyxl"}

    try:
        src = _resolve_input_path(file_path)
    except PermissionError as e:  # N-23: a refusal is the tool's structured error, not a 500
        return {"success": False, "error": str(e)}
    if not src.exists():
        return {"success": False, "error": f"File not found: {file_path}"}
    if src.suffix.lower() not in {".xlsx", ".xlsm"}:
        return {"success": False, "error": f"Expected .xlsx/.xlsm file, got: {src.suffix}"}

    try:
        wb = _openpyxl.load_workbook(str(src), read_only=True, data_only=True)
        sheets_data = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows: list[list[str]] = []
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if max_rows and i >= max_rows:
                    break
                rows.append([str(cell) if cell is not None else "" for cell in row])
            sheets_data.append(
                {
                    "name": sheet_name,
                    "row_count": len(rows),
                    "truncated": max_rows > 0 and len(rows) >= max_rows,
                    "rows": rows,
                }
            )
        wb.close()

        return {
            "success": True,
            "filename": src.name,
            "sheet_count": len(sheets_data),
            "sheets": sheets_data,
        }
    except Exception as e:
        logger.exception("Excel read failed")
        return {"success": False, "error": str(e)}


@mcp.tool()
def read_powerpoint(
    file_path: str,
) -> dict[str, Any]:
    """Extract text and speaker notes from an existing PowerPoint (.pptx) file.

    Returns slide titles, content blocks, and notes.

    Args:
        file_path: Absolute path to the .pptx file to read

    Returns:
        dict with success, filename, slide_count, and slides (list of slide dicts)
    """
    try:
        from pptx import Presentation as _Presentation
    except ImportError:
        return {
            "success": False,
            "error": "python-pptx not installed. Run: pip install python-pptx",
        }

    try:
        src = _resolve_input_path(file_path)
    except PermissionError as e:  # N-23: a refusal is the tool's structured error, not a 500
        return {"success": False, "error": str(e)}
    if not src.exists():
        return {"success": False, "error": f"File not found: {file_path}"}
    if src.suffix.lower() != ".pptx":
        return {"success": False, "error": f"Expected .pptx file, got: {src.suffix}"}

    try:
        prs = _Presentation(str(src))
        slides_data = []
        for i, slide in enumerate(prs.slides):
            title = ""
            content_blocks: list[str] = []
            for shape in slide.shapes:
                if not shape.has_text_frame:
                    continue
                shape_text = shape.text_frame.text.strip()
                if not shape_text:
                    continue
                if shape.shape_id == 1 or (
                    hasattr(slide.shapes, "title") and shape == slide.shapes.title
                ):
                    title = shape_text
                else:
                    content_blocks.append(shape_text)

            notes = ""
            if slide.has_notes_slide:
                notes = slide.notes_slide.notes_text_frame.text.strip()

            slides_data.append(
                {
                    "slide_number": i + 1,
                    "title": title,
                    "content": content_blocks,
                    "notes": notes,
                }
            )

        return {
            "success": True,
            "filename": src.name,
            "author": prs.core_properties.author or "",
            "slide_count": len(slides_data),
            "slides": slides_data,
        }
    except Exception as e:
        logger.exception("PowerPoint read failed")
        return {"success": False, "error": str(e)}


@mcp.tool()
def read_pdf(
    file_path: str,
    max_pages: int = 50,
    include_tables: bool = True,
) -> dict[str, Any]:
    """Extract text content from an existing PDF file page by page.

    Also extracts tables when present. Requires pdfplumber.

    Args:
        file_path:      Absolute path to the .pdf file to read
        max_pages:      Maximum pages to extract (default 50, 0 = all pages)
        include_tables: Whether to extract table data alongside text (default True)

    Returns:
        dict with success, filename, page_count, pages (list of page dicts),
        and optional tables per page
    """
    try:
        import pdfplumber as _pdfplumber
    except ImportError:
        return {
            "success": False,
            "error": "pdfplumber not installed. Run: pip install pdfplumber",
        }

    try:
        src = _resolve_input_path(file_path)
    except PermissionError as e:  # N-23: a refusal is the tool's structured error, not a 500
        return {"success": False, "error": str(e)}
    if not src.exists():
        return {"success": False, "error": f"File not found: {file_path}"}
    if src.suffix.lower() != ".pdf":
        return {"success": False, "error": f"Expected .pdf file, got: {src.suffix}"}

    try:
        pages_data = []
        with _pdfplumber.open(str(src)) as pdf:
            total_pages = len(pdf.pages)
            limit = total_pages if max_pages == 0 else min(max_pages, total_pages)

            for i in range(limit):
                page = pdf.pages[i]
                text = (page.extract_text() or "").strip()
                page_dict: dict[str, Any] = {
                    "page_number": i + 1,
                    "text": text,
                    "char_count": len(text),
                }

                if include_tables:
                    raw_tables = page.extract_tables()
                    if raw_tables:
                        page_dict["tables"] = [
                            [[str(cell) if cell is not None else "" for cell in row] for row in tbl]
                            for tbl in raw_tables
                        ]

                pages_data.append(page_dict)

        return {
            "success": True,
            "filename": src.name,
            "total_pages": total_pages,
            "pages_extracted": len(pages_data),
            "truncated": len(pages_data) < total_pages,
            "pages": pages_data,
        }
    except Exception as e:
        logger.exception("PDF read failed")
        return {"success": False, "error": str(e)}


bind_native_context(mcp)
align_native_tools(mcp, TOOLS_MANIFEST)

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
