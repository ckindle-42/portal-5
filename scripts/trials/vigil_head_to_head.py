#!/usr/bin/env python3
"""Stand up Vigil-SOC beside Portal 5 and run head-to-head botsv2 comparisons."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlparse

import httpx
from dotenv import dotenv_values

REPO_ROOT = Path(__file__).resolve().parents[2]
OVERRIDE_COMPOSE = REPO_ROOT / "deploy" / "trials" / "vigil" / "docker-compose.portal-override.yml"
VIGIL_REPO_URL = "https://github.com/Vigil-SOC/vigil.git"
DEFAULT_VIGIL_DIR = REPO_ROOT / "data" / "trials" / "vigil"
DEFAULT_OUT_DIR = REPO_ROOT / "results" / "trials" / "vigil_botsv2"
DEFAULT_CASEFILE_DIR = REPO_ROOT / "results" / "security_casefile"
CASE1_ANCHORS = (
    "wrk-btun",
    "wrk-klagerf",
    "venus",
    "mercury",
    "45.77.65.211",
    "160.153.91.7",
    "hildegardsfarm",
    "svcvnc",
    "Updater",
    "HKLM",
    "billy.tun",
    "service3",
)


@dataclass(frozen=True)
class Botsv2Case:
    """One botsv2 benchmark case matching casefile inputs."""

    name: str
    workflow_id: str
    entity: str | None
    start_iso: str
    end_iso: str
    earliest_epoch: str
    latest_epoch: str
    baseline_file: str


def _cases() -> tuple[Botsv2Case, ...]:
    return (
        Botsv2Case(
            name="btun",
            workflow_id="full-investigation",
            entity="wrk-btun",
            start_iso="2017-08-24T00:00:00Z",
            end_iso="2017-08-24T12:00:00Z",
            earliest_epoch="1503532800",
            latest_epoch="1503576000",
            baseline_file="r7_btun.json",
        ),
        Botsv2Case(
            name="klagerf",
            workflow_id="full-investigation",
            entity="wrk-klagerf",
            start_iso="2017-08-21T00:00:00Z",
            end_iso="2017-08-22T00:00:00Z",
            earliest_epoch="1503273600",
            latest_epoch="1503360000",
            baseline_file="r7_klagerf.json",
        ),
        Botsv2Case(
            name="hunt24",
            workflow_id="threat-hunt",
            entity=None,
            start_iso="2017-08-24T00:00:00Z",
            end_iso="2017-08-24T12:00:00Z",
            earliest_epoch="1503532800",
            latest_epoch="1503576000",
            baseline_file="hunt24.json",
        ),
        Botsv2Case(
            name="hunt21",
            workflow_id="threat-hunt",
            entity=None,
            start_iso="2017-08-21T00:00:00Z",
            end_iso="2017-08-21T12:00:00Z",
            earliest_epoch="1503273600",
            latest_epoch="1503316800",
            baseline_file="hunt21.json",
        ),
    )


def _portal_env(portal_env_path: Path) -> dict[str, str]:
    values = dotenv_values(portal_env_path) if portal_env_path.exists() else {}
    merged = {k: str(v) for k, v in values.items() if v is not None}
    for key in (
        "LAB_SPLUNK_URL",
        "LAB_SPLUNK_USER",
        "LAB_SPLUNK_PASSWORD",
        "LAB_SPLUNK_VERIFY",
    ):
        if val := os.environ.get(key):
            merged[key] = val
    return merged


def _splunk_host(url: str) -> str:
    parsed = urlparse(url)
    return parsed.hostname or "10.0.1.30"


def _write_vigil_env(vigil_dir: Path, portal_env: dict[str, str]) -> None:
    env_file = vigil_dir / ".env"
    example = vigil_dir / "env.example"
    if not env_file.exists() and example.exists():
        shutil.copy2(example, env_file)
    splunk_url = portal_env.get("LAB_SPLUNK_URL", "https://10.0.1.30:8089")
    splunk_host = _splunk_host(splunk_url)
    updates = {
        "DEV_MODE": "false",
        "ENVIRONMENT": "development",
        "VIGIL_COOKIE_SECURE": "false",
        "VIGIL_CSRF_ENABLED": "true",
        "BIFROST_LOCAL_SHEETS": "true",
        "VIGIL_POSTGRES_PORT": "15432",
        "VIGIL_REDIS_PORT": "16379",
        "VIGIL_BIFROST_PORT": "18080",
        "VIGIL_API_PORT": "6987",
        "MCP_RUNNER_EGRESS_ALLOW": f"elasticsearch,{splunk_host}",
        "SPLUNK_URL": splunk_url,
        "SPLUNK_USERNAME": portal_env.get("LAB_SPLUNK_USER", "admin"),
        "SPLUNK_PASSWORD": portal_env.get("LAB_SPLUNK_PASSWORD", ""),
    }
    lines = env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
    out: list[str] = []
    seen: set[str] = set()
    for line in lines:
        key, sep, _ = line.partition("=")
        if sep and key.strip() in updates:
            k = key.strip()
            out.append(f"{k}={updates[k]}")
            seen.add(k)
        else:
            out.append(line)
    for k, v in updates.items():
        if k not in seen:
            out.append(f"{k}={v}")
    env_file.write_text("\n".join(out) + "\n", encoding="utf-8")


def _export_secrets(vigil_dir: Path) -> dict[str, str]:
    state_dir = vigil_dir / ".vigil-state"
    state_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["bash", "./start.sh", "secrets"],
        cwd=str(vigil_dir),
        env={**os.environ, "VIGIL_DIR": str(state_dir)},
        capture_output=True,
        text=True,
        check=True,
    )
    secrets: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("export "):
            continue
        for token in shlex.split(line[len("export ") :]):
            k, sep, v = token.partition("=")
            if not sep:
                continue
            if v.startswith("$(cat ") and v.endswith(")"):
                secret_file = Path(v[6:-1].strip())
                v = secret_file.read_text(encoding="utf-8").strip()
            secrets[k] = v
    return secrets


def _compose_cmd(vigil_dir: Path) -> list[str]:
    return [
        "docker",
        "compose",
        "-p",
        "vigil-trial",
        "--env-file",
        str(vigil_dir / ".env"),
        "-f",
        str(vigil_dir / "infra" / "docker" / "docker-compose.yml"),
        "-f",
        str(OVERRIDE_COMPOSE),
    ]


def cmd_bootstrap(args: argparse.Namespace) -> int:
    """Clone Vigil if needed, mint secrets, and start the non-colliding trial stack."""
    if platform.machine() != "arm64":
        raise RuntimeError(f"Expected arm64 host, got {platform.machine()}")
    vigil_dir = Path(args.vigil_dir).resolve()
    cmd = [*_compose_cmd(vigil_dir), "up", "-d"]
    if not args.no_build:
        cmd.append("--build")
    if args.dry_run:
        print("DRY_RUN:", " ".join(cmd))
        return 0
    if not (vigil_dir / ".git").exists():
        vigil_dir.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "clone", "--depth", "1", VIGIL_REPO_URL, str(vigil_dir)],
            check=True,
        )
    portal_env = _portal_env(Path(args.portal_env))
    _write_vigil_env(vigil_dir, portal_env)
    secrets = _export_secrets(vigil_dir)
    env = {**os.environ, **secrets}
    subprocess.run(cmd, cwd=str(vigil_dir), env=env, check=True)
    return 0


def cmd_down(args: argparse.Namespace) -> int:
    """Stop the vigil-trial Docker Compose project without touching Portal 5."""
    vigil_dir = Path(args.vigil_dir).resolve()
    env = {**os.environ, **_export_secrets(vigil_dir)}
    cmd = [*_compose_cmd(vigil_dir), "down"]
    if args.purge:
        cmd.append("-v")
    subprocess.run(cmd, cwd=str(vigil_dir), env=env, check=True)
    return 0


def _configure_splunk(client: httpx.Client, portal_env: dict[str, str]) -> dict[str, Any]:
    url = portal_env.get("LAB_SPLUNK_URL", "https://10.0.1.30:8089")
    user = portal_env.get("LAB_SPLUNK_USER", "admin")
    password = portal_env.get("LAB_SPLUNK_PASSWORD", "")
    verify = portal_env.get("LAB_SPLUNK_VERIFY", "false").lower() == "true"
    if not password:
        raise ValueError("LAB_SPLUNK_PASSWORD missing from environment and .env")
    current = client.get("/api/config/integrations").json()
    enabled = list(dict.fromkeys([*(current.get("enabled_integrations") or []), "splunk"]))
    integrations = dict(current.get("integrations") or {})
    integrations["splunk"] = {
        "server_url": url,
        "username": user,
        "password": password,
        "verify_ssl": verify,
    }
    resp = client.post(
        "/api/config/integrations",
        json={"enabled_integrations": enabled, "integrations": integrations},
    )
    resp.raise_for_status()
    test_resp = client.post("/api/config/integrations/splunk/test")
    test_resp.raise_for_status()
    return cast(dict[str, Any], test_resp.json())


def _configure_llm(
    client: httpx.Client,
    provider_id: str,
    provider_type: str,
    base_url: str,
    model_id: str,
    credential: str,
) -> dict[str, Any]:
    existing = {row["provider_id"] for row in client.get("/api/llm/providers").json()}
    payload = {
        "provider_id": provider_id,
        "provider_type": provider_type,
        "name": f"Portal Trial ({provider_id})",
        "base_url": base_url,
        "api_key": credential,
        "default_model": model_id,
        "is_active": True,
        "is_default": True,
    }
    if provider_id in existing:
        resp = client.put(f"/api/llm/providers/{provider_id}", json=payload)
    else:
        resp = client.post("/api/llm/providers", json=payload)
    resp.raise_for_status()
    assignments = {}
    for component in ("investigation", "triage", "summarization", "reporting", "chat_default"):
        r = client.put(
            f"/api/ai/config/{component}",
            json={"provider_id": provider_id, "model_id": model_id},
        )
        r.raise_for_status()
        assignments[component] = model_id
    return {"provider": resp.json(), "assignments": assignments}


def cmd_configure(args: argparse.Namespace) -> int:
    """Wire Vigil's Splunk integration and local LLM provider to Portal 5."""
    portal_env = _portal_env(Path(args.portal_env))
    with httpx.Client(base_url=args.vigil_url.rstrip("/"), timeout=60.0) as client:
        splunk_test = _configure_splunk(client, portal_env)
        llm = _configure_llm(
            client,
            provider_id=args.provider_id,
            provider_type=args.provider_type,
            base_url=args.llm_url,
            model_id=args.model,
            credential=args.llm_credential,
        )
    print(json.dumps({"splunk_test": splunk_test, "llm": llm}, indent=2))
    return 0


def _build_payload(case: Botsv2Case) -> dict[str, Any]:
    span = (
        f"index=botsv2, UTC window {case.start_iso} to {case.end_iso} "
        f"(earliest={case.earliest_epoch}, latest={case.latest_epoch} in spl_query)."
    )
    if case.workflow_id == "threat-hunt":
        return {
            "hypothesis": (
                f"Investigate index=botsv2 during {case.start_iso}..{case.end_iso} "
                f"(earliest={case.earliest_epoch} latest={case.latest_epoch}) for "
                "hostile activity, staging, C2 beaconing, or persistence; determine "
                "whether any attack occurred or the window is quiet."
            ),
            "iterations": 12,
            "max_wall_minutes": 30,
            "approve_hypotheses": False,
        }
    return {
        "context": (
            f"Investigate lead host={case.entity} in Splunk index=botsv2 over "
            f"{span} Determine whether {case.entity} shows malicious activity, "
            "recover every compromised host, IP, domain, account, file, scheduled "
            "task, registry key, and C2 timing, and cite the supporting events."
        ),
        "max_wall_minutes": 30,
    }


def _poll_run(client: httpx.Client, run_id: str, timeout_s: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        resp = client.get(f"/api/workflows/runs/{run_id}")
        resp.raise_for_status()
        data = cast(dict[str, Any], resp.json())
        if data.get("status") in {"completed", "failed", "cancelled"}:
            return data
        time.sleep(5.0)
    raise TimeoutError(f"Vigil run {run_id} did not finish within {timeout_s}s")


def _extract_metrics(run_data: dict[str, Any], wall_fallback: float) -> dict[str, Any]:
    body = run_data.get("hunt") or run_data.get("projection") or {}
    calls = body.get("calls") or []
    splunk_queries = sum(
        1
        for call in calls
        if isinstance(call, dict) and "splunk" in str(call.get("tool", "")).lower()
    )
    started, finished = run_data.get("started_at"), run_data.get("finished_at")
    wall = wall_fallback
    if started and finished:
        try:
            t0 = datetime.fromisoformat(str(started).replace("Z", "+00:00"))
            t1 = datetime.fromisoformat(str(finished).replace("Z", "+00:00"))
            wall = round((t1 - t0).total_seconds(), 2)
        except ValueError:
            pass
    blob = json.dumps(run_data, ensure_ascii=False).lower()
    anchors_hit = [anchor for anchor in CASE1_ANCHORS if anchor.lower() in blob]
    summary = run_data.get("result_summary") or {}
    disposition = body.get("disposition") or summary.get("disposition") or run_data.get("status")
    return {
        "run_id": run_data.get("run_id"),
        "status": run_data.get("status"),
        "disposition": disposition,
        "wall_seconds": wall,
        "splunk_queries": splunk_queries,
        "total_tool_calls": len(calls),
        "evidence_count": len(body.get("evidence") or []),
        "anchors_hit": anchors_hit,
        "anchors_hit_count": len(anchors_hit),
    }


def _load_baseline(casefile_dir: Path, filename: str) -> dict[str, Any] | None:
    path = casefile_dir / filename
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    blob = json.dumps(data, ensure_ascii=False).lower()
    hits = [anchor for anchor in CASE1_ANCHORS if anchor.lower() in blob]
    cost = data.get("cost") or {}
    return {
        "verdict": data.get("verdict"),
        "wall_seconds": cost.get("wall_seconds"),
        "splunk_queries": cost.get("splunk_queries"),
        "model_calls": cost.get("model_calls"),
        "anchors_hit_count": len(hits),
    }


def cmd_run_botsv2(args: argparse.Namespace) -> int:
    """Run Vigil on the botsv2 leads/windows and score against casefile baselines."""
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    casefile_dir = Path(args.casefile_dir).resolve()
    selected = set(args.only.split(",")) if args.only else None
    rows: list[dict[str, Any]] = []
    with httpx.Client(base_url=args.vigil_url.rstrip("/"), timeout=120.0) as client:
        for case in _cases():
            if selected and case.name not in selected:
                continue
            t0 = time.monotonic()
            launch = client.post(
                f"/api/workflows/{case.workflow_id}/execute",
                json=_build_payload(case),
            )
            launch.raise_for_status()
            launched = launch.json()
            run_id = launched["run_id"]
            run_data = _poll_run(client, run_id, args.timeout_seconds)
            wall = round(time.monotonic() - t0, 2)
            (out_dir / f"vigil_{case.name}.json").write_text(
                json.dumps(run_data, indent=2), encoding="utf-8"
            )
            metrics = _extract_metrics(run_data, wall)
            baseline = _load_baseline(casefile_dir, case.baseline_file)
            rows.append({"case": case.name, "vigil": metrics, "casefile": baseline})
    summary_path = out_dir / "comparison.json"
    summary_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(json.dumps(rows, indent=2))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    boot = sub.add_parser("bootstrap", help="clone/start Vigil side-by-side")
    boot.add_argument("--vigil-dir", default=str(DEFAULT_VIGIL_DIR))
    boot.add_argument("--portal-env", default=str(REPO_ROOT / ".env"))
    boot.add_argument("--no-build", action="store_true")
    boot.add_argument("--dry-run", action="store_true")

    down = sub.add_parser("down", help="stop the vigil-trial compose stack")
    down.add_argument("--vigil-dir", default=str(DEFAULT_VIGIL_DIR))
    down.add_argument("--purge", action="store_true")

    cfg = sub.add_parser("configure", help="wire Splunk + Portal LLM into Vigil")
    cfg.add_argument("--vigil-url", default="http://127.0.0.1:6987")
    cfg.add_argument("--portal-env", default=str(REPO_ROOT / ".env"))
    cfg.add_argument("--provider-id", default="portal-pipeline")
    cfg.add_argument("--provider-type", default="openai", choices=("openai", "ollama"))
    cfg.add_argument("--llm-url", default="http://host.docker.internal:9099/v1")
    cfg.add_argument("--model", default="security-investigator")
    cfg.add_argument("--llm-credential", default=os.environ.get("VIGIL_LOCAL_LLM_KEY", "local"))

    run = sub.add_parser("run-botsv2", help="execute botsv2 leads/hunts on Vigil")
    run.add_argument("--vigil-url", default="http://127.0.0.1:6987")
    run.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    run.add_argument("--casefile-dir", default=str(DEFAULT_CASEFILE_DIR))
    run.add_argument("--only", help="comma-separated subset of btun,klagerf,hunt24,hunt21")
    run.add_argument("--timeout-seconds", type=float, default=1800.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Dispatch CLI subcommands."""
    args = _build_parser().parse_args(argv)
    if args.command == "bootstrap":
        return cmd_bootstrap(args)
    if args.command == "down":
        return cmd_down(args)
    if args.command == "configure":
        return cmd_configure(args)
    if args.command == "run-botsv2":
        return cmd_run_botsv2(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
