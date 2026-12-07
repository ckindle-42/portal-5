"""Generated platform reference plus the doc-truth check that replaces the wiki gates."""

from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path
from typing import Any, cast

import yaml

REFERENCE_PATH = Path("docs/generated/REFERENCE.md")

# Docs a reader trusts today; archives and plans are out of scope (2,104 dead refs unscoped).
CURRENT_DOCS: tuple[str, ...] = (
    "README.md",
    "ROADMAP.md",
    "docs/KNOWN_ISSUES.md",
    "KNOWN_LIMITATIONS.md",
    "docs/HOWTO.md",
    "docs/ADMIN_GUIDE.md",
    "docs/SECURITY_BENCH_EXEC.md",
    "docs/USER_GUIDE.md",
    "docs/CLUSTER_SCALE.md",
    "docs/ALERTS.md",
    "docs/PERFORMANCE.md",
    "docs/MCP_DEV_TOOLING.md",
    "docs/COMPLIANCE_FALLBACK_POLICY.md",
    "docs/BACKUP_RESTORE.md",
    "docs/LAB_SETUP.md",
    "docs/PERSONA_MATRIX_CI.md",
    "docs/AGENT_LOOP.md",
    "docs/DESIGN_WIKI_GENERATION_LOOP_V1.md",
    "docs/security/corpus_injection.md",
    "config/MODEL_CATALOG.md",
    "tests/PORTAL5_BENCH_EXECUTE_V4.md",
    "tests/PORTAL5_BENCH_EXECUTE_V3.md",
)

_PATH_ROOTS = (
    "portal",
    "portal_wiki",
    "portal_mcp",
    "portal_channels",
    "scripts",
    "config",
    "tests",
    "docs",
    "deploy",
    "coding_task",
    "playbooks",
    "prompts",
    "imports",
)
_PATH_RE = re.compile(
    r"(?<![\w/.\-])((?:" + "|".join(_PATH_ROOTS) + r")/[A-Za-z0-9_./\-]*[A-Za-z0-9_\-])"
)
_TRUNCATED_RE = re.compile(r"[_\-.]$")
_LAUNCH_CASE_RE = re.compile(r"^\s+([a-z][a-z0-9-]+)\)", re.MULTILINE)
_LAUNCH_REF_RE = re.compile(r"`(?:\./)?launch\.sh\s+([a-z][a-z0-9-]+)`")
# A doc recording a removed command is history, not a command a reader can run.
_REMOVED_RE = re.compile(
    r"\b(?:deleted|removed|retired|gone|no longer|does not exist|never|deprecated|absent)\b",
    re.IGNORECASE,
)
_VERSION_BANNER_RE = re.compile(r"\bPortal\s+(\d+\.\d+\.\d+)\b")
_VERSION_LINES = 3


def _load_yaml(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], yaml.safe_load(path.read_text(encoding="utf-8")) or {})


def _version(root: Path) -> str:
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data.get("project", {}).get("version", "unknown"))


def _cell(value: Any) -> str:
    text = "—" if value is None or value == "" else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _launch_commands(root: Path) -> list[str]:
    src = (root / "launch.sh").read_text(encoding="utf-8")
    return sorted(set(_LAUNCH_CASE_RE.findall(src)))


def _env_vars(root: Path) -> list[str]:
    src = (root / ".env.example").read_text(encoding="utf-8")
    return sorted(set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]{2,})=", src, re.MULTILINE)))


def _check_count(root: Path) -> int:
    val = root / "scripts" / "validation"
    return sum(
        f.read_text(encoding="utf-8").count("@register(")
        for f in sorted(val.glob("*.py"))
        if f.name != "registry.py"
    )


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    return [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
        *("| " + " | ".join(row) + " |" for row in rows),
        "",
    ]


def _module_rows(root: Path) -> list[list[str]]:
    modules = _load_yaml(root / "config" / "portal.yaml").get("modules") or {}
    return [
        [_cell(name), "yes" if isinstance(spec, dict) and spec.get("enabled") else "no"]
        for name, spec in sorted(modules.items())
    ]


def _workspace_rows(root: Path) -> list[list[str]]:
    workspaces = _load_yaml(root / "config" / "portal.yaml").get("workspaces") or {}
    rows = []
    for name, spec in sorted(workspaces.items()):
        if not isinstance(spec, dict):
            continue
        model = spec.get("model_hint") or spec.get("model")
        rows.append(
            [
                f"`{_cell(name)}`",
                _cell(spec.get("module")),
                f"`{_cell(model)}`" if model else "—",
                "yes" if spec.get("expose_to_owui") else "no",
            ]
        )
    return rows


def _persona_rows(root: Path) -> list[list[str]]:
    rows = []
    for path in sorted((root / "config" / "personas").glob("*.yaml")):
        spec = _load_yaml(path)
        rows.append(
            [
                f"`{_cell(spec.get('slug') or path.stem)}`",
                _cell(spec.get("module")),
                f"`{_cell(spec.get('workspace_model'))}`" if spec.get("workspace_model") else "—",
            ]
        )
    return rows


def _fleet_rows(root: Path) -> list[list[str]]:
    rows = []
    for entry in _load_yaml(root / "config" / "portal.yaml").get("mcp_fleet") or []:
        if not isinstance(entry, dict):
            continue
        rows.append(
            [
                f"`{_cell(entry.get('id'))}`",
                _cell(entry.get("name")),
                _cell(entry.get("port")),
                _cell(entry.get("module")),
                "yes" if entry.get("expose_to_pipeline") else "no",
                "yes" if entry.get("expose_to_ide") else "no",
                "yes" if entry.get("host_native") else "no",
            ]
        )
    return rows


def _host_job_rows(root: Path) -> list[list[str]]:
    rows = []
    for job in _load_yaml(root / "config" / "portal.yaml").get("host_jobs") or []:
        if not isinstance(job, dict):
            continue
        rows.append(
            [
                f"`{_cell(job.get('service'))}`",
                _cell(job.get("label")),
                _cell(job.get("module")),
                _cell(job.get("port")),
            ]
        )
    return rows


def _backend_rows(root: Path) -> list[list[str]]:
    rows = []
    for entry in _load_yaml(root / "config" / "backends.yaml").get("backends") or []:
        if not isinstance(entry, dict):
            continue
        rows.append(
            [
                f"`{_cell(entry.get('id'))}`",
                _cell(entry.get("type")),
                _cell(entry.get("group")),
                str(len(entry.get("models") or [])),
            ]
        )
    return rows


def render_reference(root: Path) -> str:
    """Render the reference Markdown from config and code (deterministic, no git state)."""
    lines = [
        "<!-- Generated by `uv run portal docs reference`; edit the sources, never this file. -->",
        "# Platform reference — generated from config and code",
        "",
        "One page for the facts that used to live in `unit-fact-*` and inventory units:",
        "modules, workspaces, personas, MCP servers, host jobs, backends and operator",
        "commands. Every value is read from the file that owns it at build time, so it",
        "cannot drift from the live system. Regenerate with `portal docs build`.",
        "",
        f"Package version: **{_version(root)}**",
        "",
        "## Modules",
        "",
        *_table(["Module", "Enabled"], _module_rows(root)),
        "## Workspaces",
        "",
        *_table(["Workspace", "Module", "Model", "Exposed"], _workspace_rows(root)),
        "## Personas",
        "",
        *_table(["Slug", "Module", "Workspace model"], _persona_rows(root)),
        "## MCP servers",
        "",
        *_table(
            ["ID", "Name", "Port", "Module", "Pipeline", "IDE", "Host-native"],
            _fleet_rows(root),
        ),
        "## Host jobs",
        "",
        *_table(["Service", "launchd label", "Module", "Port"], _host_job_rows(root)),
        "## Inference backends",
        "",
        *_table(["ID", "Type", "Group", "Models"], _backend_rows(root)),
        "## Operator commands",
        "",
        "`./launch.sh` subcommands: " + ", ".join(f"`{c}`" for c in _launch_commands(root)),
        "",
        "## Repository surfaces",
        "",
        f"- Config files (`config/*.yaml`): {len(list((root / 'config').glob('*.yaml')))}",
        f"- Dockerfiles (`Dockerfile*`): {len(list(root.glob('Dockerfile*')))}",
        f"- Environment variables (`.env.example`): {len(_env_vars(root))}",
        f"- Validation checks (`scripts/validation/`): {_check_count(root)}",
        "",
        "Config files: "
        + ", ".join(f"`{p.name}`" for p in sorted((root / "config").glob("*.yaml"))),
        "",
        "Dockerfiles: " + ", ".join(f"`{p.name}`" for p in sorted(root.glob("Dockerfile*"))),
        "",
    ]
    return "\n".join(lines)


def write_reference(root: Path) -> tuple[Path, bool]:
    """Write the reference, returning (path, changed)."""
    path = root / REFERENCE_PATH
    text = render_reference(root)
    previous = path.read_text(encoding="utf-8") if path.exists() else ""
    if previous == text:
        return path, False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path, True


def reference_stale(root: Path) -> bool:
    path = root / REFERENCE_PATH
    return not path.exists() or path.read_text(encoding="utf-8") != render_reference(root)


def _served_model_ids(root: Path) -> frozenset[str]:
    """`portal/<workspace>` is an OpenAI-style model id, not a filesystem path."""
    workspaces = _load_yaml(root / "config" / "portal.yaml").get("workspaces") or {}
    names = {str(name) for name in workspaces}
    names.update(p.stem for p in (root / "config" / "personas").glob("*.yaml"))
    names.update(n.replace("-", "").replace("_", "") for n in list(names))
    return frozenset(f"portal/{n}" for n in names)


def _gitignored(root: Path, candidates: list[str]) -> set[str]:
    if not candidates:
        return set()
    queries = [q for cand in candidates for q in (cand, f"{cand}/")]
    out = subprocess.run(
        ["git", "check-ignore", "--stdin"],
        cwd=root,
        input="\n".join(queries),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    hit = set(out.stdout.splitlines())
    return {cand for cand in candidates if cand in hit or f"{cand}/" in hit}


def _path_findings(root: Path, doc: str, text: str) -> list[str]:
    model_ids = _served_model_ids(root)
    missing = []
    for match in _PATH_RE.finditer(text):
        candidate = match.group(1)
        if _TRUNCATED_RE.search(candidate) or candidate in model_ids:
            continue
        if (root / candidate).exists():
            continue
        missing.append(candidate)
    ignored = _gitignored(root, sorted(set(missing)))
    return [
        f"{doc}: names repo path `{p}`, which does not exist"
        for p in sorted(set(missing) - ignored)
    ]


def _launch_findings(root: Path, doc: str, text: str) -> list[str]:
    commands = set(_launch_commands(root))
    lines = text.splitlines()
    findings = []
    for match in _LAUNCH_REF_RE.finditer(text):
        command = match.group(1)
        if command in commands:
            continue
        line = lines[text.count("\n", 0, match.start())]
        if _REMOVED_RE.search(line):
            continue
        findings.append(f"{doc}: names `launch.sh {command}`, which launch.sh does not implement")
    return findings


def _version_findings(root: Path, doc: str, text: str) -> list[str]:
    version = _version(root)
    header = "\n".join(text.splitlines()[:_VERSION_LINES])
    banners = sorted(set(_VERSION_BANNER_RE.findall(header)))
    return [
        f"{doc}: version banner {found} does not match the package version {version}"
        for found in banners
        if found != version
    ]


def doc_findings(root: Path) -> list[str]:
    """Every current doc reference that is false: missing path, command or version."""
    findings: list[str] = []
    for rel in CURRENT_DOCS:
        path = root / rel
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        findings += _path_findings(root, rel, text)
        findings += _launch_findings(root, rel, text)
        findings += _version_findings(root, rel, text)
    if reference_stale(root):
        findings.append(
            f"{REFERENCE_PATH.as_posix()}: generated reference is stale — run `portal docs build`"
        )
    return findings
