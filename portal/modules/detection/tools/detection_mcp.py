"""Portal 5 — Detection-as-Code MCP.

Sigma conversion/validation (pySigma), YARA compile/scan (sandboxed), and a
promotion of the previously eval-siloed live SIEM search tools into a
first-class, read-only, lab-scoped surface. Unifies with — does not duplicate —
the detections_mcp SPL library (that stays for library search/validate).

Port: 8938 (DETECTION_MCP_PORT or MCP_PORT env override).
"""

from __future__ import annotations

import importlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.platform.mcp_host.eval_scope import TOOL_TIMEOUT_META_KEY, bind_native_context
from portal.platform.mcp_host.workspace import get_uploads_dir, resolve_upload_path
from portal.platform.uv_tool import find_uv, uv_argv

logger = logging.getLogger(__name__)
_port = int(os.environ.get("DETECTION_MCP_PORT") or os.environ.get("MCP_PORT", "8938"))
_DEFAULT_ZIRCOLITE_DIR = Path(__file__).resolve().parents[4] / "data" / "trials" / "Zircolite"
_LEVEL_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "informational": 4}
mcp = MCPServer(
    "detection",
    instructions="Detection-as-code — pySigma conversion (Sigma -> SPL/Lucene) with "
    "validation, YARA compile/scan under a sandboxed root, offline EVTX/JSON Sigma "
    "scanning (scan_evtx via Zircolite), and read-only lab-scoped live SIEM search "
    "(query_splunk / query_windows_events) promoted from the blue-eval harness. "
    "The KQL target is retired.",
)

# MCPServer.custom_route() has no return annotation upstream (mcp SDK), so mypy
# sees its decorator result as Any and flags every routed handler with
# untyped-decorator. Bind the concrete decorator type once so handlers keep
# their annotations.
_route: Callable[
    ...,
    Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
] = mcp.custom_route

_YARA_ROOT = Path(
    os.environ.get("DETECTION_YARA_ROOT", os.path.expanduser("~/AI_Output"))
).resolve()

# (module, class) per pySigma backend. Lazy-imported on first convert.
_BACKENDS = {
    "splunk": ("sigma.backends.splunk", "SplunkBackend"),
    "elasticsearch": ("sigma.backends.elasticsearch", "LuceneBackend"),
}
# pysigma-backend-kusto 1.0.1 requires pysigma<2; this extra pins pySigma 2.4.0.
_RETIRED_TARGETS = {
    "kql": (
        "kql retired: pysigma-backend-kusto 1.0.1 requires pysigma<2.0.0; "
        "restore that pin from git history only in an environment held at pySigma 1.5.1"
    ),
}


@mcp.tool()
def convert_sigma(sigma_yaml: str, target: str = "splunk") -> dict[str, Any]:
    """Convert a Sigma rule (YAML string) to a target backend query and validate it.

    target: 'splunk' (SPL) | 'elasticsearch' (Lucene). 'kql' is retired.
    """
    if target in _RETIRED_TARGETS:
        return {"target": target, "valid": False, "error": _RETIRED_TARGETS[target]}
    try:
        from sigma.collection import SigmaCollection

        if target not in _BACKENDS:
            return {"error": f"unknown target {target}; have {sorted(_BACKENDS)}"}
        mod_name, cls_name = _BACKENDS[target]
        backend_cls = getattr(importlib.import_module(mod_name), cls_name)
        rules = SigmaCollection.from_yaml(sigma_yaml)  # parse == validation
        queries = backend_cls().convert(rules)
        return {
            "target": target,
            "valid": True,
            "queries": queries,
            "rule_count": len(rules.rules),
        }
    except Exception as e:  # noqa: BLE001
        return {"target": target, "valid": False, "error": str(e)}


@mcp.tool()
def validate_sigma(sigma_yaml: str) -> dict[str, Any]:
    """Validate a Sigma rule structurally (parse + pySigma) without converting."""
    try:
        from sigma.collection import SigmaCollection

        rules = SigmaCollection.from_yaml(sigma_yaml)
        return {
            "valid": True,
            "rule_count": len(rules.rules),
            "titles": [r.title for r in rules.rules],
        }
    except Exception as e:  # noqa: BLE001
        return {"valid": False, "error": str(e)}


@mcp.tool()
def compile_yara(rule_text: str) -> dict[str, Any]:
    """Compile a YARA rule string; return ok/errors (no scan)."""
    try:
        import yara

        yara.compile(source=rule_text, includes=False)
        return {"valid": True}
    except Exception as e:  # noqa: BLE001
        return {"valid": False, "error": str(e)}


@mcp.tool()
def scan_yara(rule_text: str, target_path: str) -> dict[str, Any]:
    """Compile a YARA rule and scan a file under the sandboxed root; return matches."""
    try:
        uploaded = resolve_upload_path(target_path)
        if uploaded is None:
            return {"error": f"target is not an uploaded file: {target_path}"}
        p = uploaded.resolve()
        uploads = get_uploads_dir().resolve()
        if uploads not in p.parents or not p.is_file():
            return {"error": f"target is not a file under uploads: {target_path}"}
        if p != _YARA_ROOT and _YARA_ROOT not in p.parents:
            return {"error": f"target escapes sandbox root {_YARA_ROOT}"}
        import yara

        rules = yara.compile(source=rule_text, includes=False)
        matches = rules.match(str(p))
        return {
            "target": str(p),
            "match_count": len(matches),
            "matches": [{"rule": m.rule, "tags": list(m.tags)} for m in matches],
        }
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


@mcp.tool()
def query_splunk(
    spl: str, earliest: str = "-24h", latest: str = "now", max_results: int = 100
) -> dict[str, Any]:
    """Run a read-only SPL search against the lab SIEM.

    Promoted from the blue-eval harness — reuses SplunkBackend's REST connection
    primitive and the same subsearch / pipe-command guardrails. Never writes.
    """
    try:
        from portal.modules.security.core.siem.spl_backend import (
            _EPISODE_PIPE_COMMANDS,
            SplunkBackend,
        )

        requested = (spl or "").strip()
        if any(tok in requested for tok in ("[", "]", "`", ";")):
            return {"error": "query rejected: subsearches and command separators are not allowed"}
        if requested.lower().startswith("search "):
            requested = requested[7:].strip()
        for segment in requested.split("|")[1:]:
            cmd = segment.strip().split(maxsplit=1)[0].lower() if segment.strip() else ""
            if cmd and cmd not in _EPISODE_PIPE_COMMANDS:
                return {"error": f"query rejected: pipeline command {cmd!r} is not allowed"}

        be = SplunkBackend()
        base = f"search index={be.index}"
        search = f"{base} | search {requested}" if requested else f"{base} | head {max_results}"
        rows = be._run_search(search, earliest, latest)[:max_results]
        return {
            "spl": search,
            "requested_spl": spl,
            "time_bounds": {"earliest": earliest, "latest": latest},
            "row_count": len(rows),
            "rows": rows,
        }
    except Exception as e:  # noqa: BLE001
        return {"error": f"live Splunk unavailable ({e}); requires the lab SIEM reachable"}


@mcp.tool(meta={TOOL_TIMEOUT_META_KEY: 95})
def query_windows_events(
    event_ids: list[int] | None = None, max_records: int = 50
) -> dict[str, Any]:
    """Read-only Windows Security event-log query on the lab DC.

    Promoted from the blue-eval harness — reuses the lab exec primitive
    (`_lab_mcp_call`) and DC credentials; issues a single Get-WinEvent read.
    """
    try:
        # portal.modules.security.core._data binds the LAB_* coordinates and
        # the `_lab_mcp_call` exec primitive inside a try/except ImportError
        # (bench_lab_exec is only importable when the lab env is up), so mypy
        # treats them as conditionally-defined and not statically importable.
        # Access them defensively via the module — identical runtime result,
        # since _data always binds them (real import or synthetic fallback).
        from portal.modules.security.core import _data as _lab_data
        from portal.modules.security.core.siem.collect import (
            strip_nxc_line_prefix,
            unwrap_mcp_stdout,
        )

        lab_exec_available = cast(bool, getattr(_lab_data, "_LAB_EXEC_AVAILABLE", False))
        lab_dc = cast(str, getattr(_lab_data, "_LAB_DC", ""))
        lab_admin_pass = cast(str, getattr(_lab_data, "_LAB_ADMIN_PASS", ""))
        lab_mcp_call = cast(
            Callable[..., dict[str, Any]], getattr(_lab_data, "_lab_mcp_call", None)
        )

        if not (lab_exec_available and lab_dc):
            return {"error": "lab DC exec not available; requires the lab reachable"}
        ids = ",".join(str(int(e)) for e in (event_ids or [4624, 4625, 4688, 4768, 4769]))
        cap = max(1, min(int(max_records), 200))
        ps = (
            f"Get-WinEvent -FilterHashtable @{{LogName='Security';Id={ids}}} "
            f"-MaxEvents {cap} | Format-List Id,TimeCreated,Message"
        )
        code = f"nxc winrm {lab_dc} -u administrator -p '{lab_admin_pass}' -X \"{ps}\" 2>&1"
        r = lab_mcp_call(code, timeout=90)
        raw = strip_nxc_line_prefix(unwrap_mcp_stdout(r.get("output", "")))
        text = "\n".join(ln for ln in raw.splitlines() if not ln.lstrip().startswith("[*]"))[:16000]
        return {"dc": lab_dc, "event_ids": ids, "max_records": cap, "events": text}
    except Exception as e:  # noqa: BLE001
        return {"error": f"live DC unavailable ({e}); requires the lab reachable"}


def _sandboxed_path(target_path: str, root: Path) -> Path:
    candidate = (
        Path(target_path).resolve()
        if os.path.isabs(target_path)
        else (root / target_path).resolve()
    )
    if candidate != root and root not in candidate.parents:
        raise ValueError(f"target escapes sandbox root {root}")
    return candidate


def _resolve_zircolite_command() -> tuple[list[str], Path | None] | None:
    explicit_bin = os.environ.get("ZIRCOLITE_BIN", "").strip()
    zdir_env = os.environ.get("ZIRCOLITE_DIR", "").strip()
    zdir = Path(zdir_env).expanduser().resolve() if zdir_env else _DEFAULT_ZIRCOLITE_DIR
    if explicit_bin:
        bin_path = Path(explicit_bin).expanduser().resolve()
        if bin_path.is_file():
            return [str(bin_path)], zdir if zdir.is_dir() else None
        which_bin = shutil.which(explicit_bin)
        if which_bin:
            return [which_bin], zdir if zdir.is_dir() else None
    script = zdir / "zircolite.py"
    if script.is_file():
        venv_python = zdir / ".venv" / "bin" / "python"
        if venv_python.is_file():
            return [str(venv_python), str(script)], zdir
        if find_uv():
            return uv_argv("run", "--directory", str(zdir), "python", str(script)), zdir
    which_default = shutil.which("zircolite")
    return ([which_default], zdir if zdir.is_dir() else None) if which_default else None


def _resolve_zircolite_ruleset(ruleset_path: str | None, root: Path, zdir: Path | None) -> Path:
    ai_out = Path(os.environ.get("AI_OUTPUT_DIR", os.path.expanduser("~/AI_Output"))).expanduser()
    sigmahq_dir = (ai_out / "review" / "sigmahq").resolve()
    if not ruleset_path:
        if zdir is not None:
            for name in (
                "rules_windows_merged.json",
                "rules_windows_sysmon.json",
                "rules_windows_generic.json",
            ):
                if (candidate := zdir / "rules" / name).is_file():
                    return candidate
        if (cached := sigmahq_dir / "rules").is_dir():
            return cached
        raise FileNotFoundError("no default ruleset found; pass ruleset_path")
    raw = Path(ruleset_path).expanduser()
    if raw.is_absolute():
        resolved = raw.resolve()
        outside_root = resolved != root and root not in resolved.parents
        outside_zdir = zdir is None or (resolved != zdir and zdir not in resolved.parents)
        outside_sigma = resolved != sigmahq_dir and sigmahq_dir not in resolved.parents
        if outside_root and outside_zdir and outside_sigma:
            raise ValueError(f"ruleset escapes sandbox root {root}")
        return resolved
    if zdir is not None:
        rules_root = (zdir / "rules").resolve()
        candidate = (rules_root / raw).resolve()
        if candidate.exists() and rules_root in candidate.parents:
            return candidate
    return _sandboxed_path(ruleset_path, root)


def _zircolite_args(
    cmd: list[str],
    zdir: Path | None,
    target: Path,
    ruleset: Path,
    tmp: Path,
    *,
    pipelines: list[str] | None,
    after: str | None,
    before: str | None,
    min_level: str | None,
    json_input: bool,
) -> list[str]:
    args = [
        *cmd,
        "-q",
        "-e",
        str(target),
        "-r",
        str(ruleset),
        "-o",
        str(tmp / "detected_events.json"),
        "-l",
        str(tmp / "zircolite.log"),
        "--performance-json",
        str(tmp / "perf.json"),
    ]
    if zdir is not None and (zdir / "config" / "config.yaml").is_file():
        args.extend(["-c", str(zdir / "config" / "config.yaml")])
    if json_input or (target.is_file() and target.suffix.lower() in {".jsonl", ".ndjson"}):
        args.append("--json-input")
    if ruleset.is_dir() or ruleset.suffix.lower() in {".yml", ".yaml"}:
        for pipe in pipelines if pipelines is not None else ["sysmon", "windows-logsources"]:
            if pipe.strip():
                args.extend(["-p", pipe.strip()])
    for flag, val in (("-A", after), ("-B", before), ("--min-level", min_level)):
        if val:
            args.extend([flag, val])
    return args


def _summarize_zircolite_hits(
    raw_list: list[Any], max_rules: int, max_matches_per_rule: int
) -> tuple[list[dict[str, Any]], int]:
    total = sum(int(item.get("count") or 0) for item in raw_list if isinstance(item, dict))
    ranked = sorted(
        (item for item in raw_list if isinstance(item, dict)),
        key=lambda item: (
            _LEVEL_ORDER.get(str(item.get("rule_level") or "").lower(), 9),
            -int(item.get("count") or 0),
        ),
    )
    rules: list[dict[str, Any]] = []
    for item in ranked[: max(1, max_rules)]:
        matches = item.get("matches")
        sample = matches[: max(0, max_matches_per_rule)] if isinstance(matches, list) else []
        rules.append(
            {
                "id": item.get("id", ""),
                "title": item.get("title", ""),
                "level": item.get("rule_level", "unknown"),
                "tags": item.get("tags", []),
                "count": int(item.get("count") or 0),
                "sample_matches": sample,
            }
        )
    return rules, total


def _execute_zircolite(
    cmd: list[str],
    zdir: Path | None,
    target: Path,
    ruleset: Path,
    *,
    pipelines: list[str] | None,
    after: str | None,
    before: str | None,
    min_level: str | None,
    json_input: bool,
    max_rules: int,
    max_matches_per_rule: int,
) -> dict[str, Any]:
    timeout = float(os.environ.get("ZIRCOLITE_TIMEOUT_SECONDS", "300"))
    with tempfile.TemporaryDirectory(prefix="zircolite-scan-") as tmpdir:
        tmp = Path(tmpdir)
        args = _zircolite_args(
            cmd,
            zdir,
            target,
            ruleset,
            tmp,
            pipelines=pipelines,
            after=after,
            before=before,
            min_level=min_level,
            json_input=json_input,
        )
        t0 = time.monotonic()
        proc = subprocess.run(
            args,
            cwd=str(zdir) if zdir is not None else str(tmp),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        wall = round(time.monotonic() - t0, 3)
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip()[:800]
            return {"error": f"zircolite exited {proc.returncode}: {err}", "wall_seconds": wall}
        outfile, perf_file = tmp / "detected_events.json", tmp / "perf.json"
        raw = json.loads(outfile.read_text(encoding="utf-8")) if outfile.is_file() else []
        perf = json.loads(perf_file.read_text(encoding="utf-8")) if perf_file.is_file() else None
    raw_list = raw if isinstance(raw, list) else []
    rules, total_matches = _summarize_zircolite_hits(raw_list, max_rules, max_matches_per_rule)
    return {
        "engine": "zircolite",
        "target": str(target),
        "ruleset": str(ruleset),
        "wall_seconds": wall,
        "rules_matched": len(raw_list),
        "total_matched_events": total_matches,
        "rules": rules,
        "performance": perf,
    }


@mcp.tool()
def scan_evtx(
    target_path: str,
    ruleset_path: str | None = None,
    pipelines: list[str] | None = None,
    after: str | None = None,
    before: str | None = None,
    min_level: str | None = None,
    json_input: bool = False,
    max_rules: int = 50,
    max_matches_per_rule: int = 5,
) -> dict[str, Any]:
    """Scan an EVTX or JSONL target under the sandboxed root using Zircolite Sigma rules."""
    try:
        resolved = _resolve_zircolite_command()
        if resolved is None:
            return {
                "error": (
                    "Zircolite CLI not found; bootstrap via "
                    "`uv run python scripts/trials/zircolite_head_to_head.py bootstrap` "
                    "or set ZIRCOLITE_BIN / ZIRCOLITE_DIR"
                )
            }
        cmd, zdir = resolved
        evtx_root = Path(
            os.environ.get("DETECTION_EVTX_ROOT")
            or os.environ.get("DETECTION_YARA_ROOT")
            or os.path.expanduser("~/AI_Output")
        ).resolve()
        target = _sandboxed_path(target_path, evtx_root)
        if not target.exists():
            return {"error": f"target not found: {target}"}
        ruleset = _resolve_zircolite_ruleset(ruleset_path, evtx_root, zdir)
        if not ruleset.exists():
            return {"error": f"ruleset not found: {ruleset}"}
        return _execute_zircolite(
            cmd,
            zdir,
            target,
            ruleset,
            pipelines=pipelines,
            after=after,
            before=before,
            min_level=min_level,
            json_input=json_input,
            max_rules=max_rules,
            max_matches_per_rule=max_matches_per_rule,
        )
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


@_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "detection-mcp", "port": _port})


@_route("/ready", methods=["GET"])
async def ready(request: Request) -> JSONResponse:
    caps: dict[str, bool] = {}
    for name, mod in (("pysigma", "sigma.collection"), ("yara", "yara")):
        try:
            importlib.import_module(mod)
            caps[name] = True
        except Exception:  # noqa: BLE001
            caps[name] = False
    caps["zircolite"] = _resolve_zircolite_command() is not None
    return JSONResponse({"port": _port, "capabilities": caps})


bind_native_context(mcp)

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=_port)
