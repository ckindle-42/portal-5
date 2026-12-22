"""Verifier framework: run each verifiers/ script inside the network-less RE container, never on the host, with JOB_DIR only."""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from pathlib import Path

from .re_client import REClient, REClientError


@dataclass
class VerifierResult:
    name: str
    passed: bool
    output: str
    exit_code: int


@dataclass
class Verdict:
    results: list[VerifierResult]

    @property
    def all_pass(self) -> bool:
        return bool(self.results) and all(r.passed for r in self.results)

    @property
    def all_fail(self) -> bool:
        return bool(self.results) and all(not r.passed for r in self.results)

    @property
    def partial_pass(self) -> bool:
        if not self.results:
            return False
        return any(r.passed for r in self.results) and any(not r.passed for r in self.results)

    @property
    def no_verifiers(self) -> bool:
        return len(self.results) == 0

    @property
    def label(self) -> str:
        if self.no_verifiers:
            return "NO VERIFIERS REGISTERED"
        if self.all_pass:
            return "ALL PASS"
        if self.all_fail:
            return "ALL FAIL"
        return "PARTIAL PASS"

    def __str__(self) -> str:
        if self.no_verifiers:
            return "VERDICT: NO VERIFIERS REGISTERED — not success; treat as incomplete."
        lines = [f"VERDICT: {self.label}"]
        for r in self.results:
            lines.append(f"  {r.name}: {'PASS' if r.passed else 'FAIL'}")
        if self.partial_pass:
            failed = [r.name for r in self.results if not r.passed]
            lines.append(f"\nFailed: {', '.join(failed)}")
            lines.append("A single passing check is not completion.")
            lines.append("Revise the hypothesis that explains the failures.")
        return "\n".join(lines)


def discover_verifiers(job_dir: Path) -> list[Path]:
    vdir = job_dir / "verifiers"
    if not vdir.is_dir():
        return []
    return [
        f
        for f in sorted(vdir.iterdir())
        if f.is_file() and f.suffix in {".sh", ".py"} and not f.name.startswith(".")
    ]


def _container_command(script: Path, job_dir: Path) -> str:
    """`bash` or `python3` on /work/<rel> inside the container, with JOB_DIR=/work only."""
    try:
        rel = script.relative_to(job_dir).as_posix()
    except ValueError:
        rel = script.name
    interpreter = "python3" if script.suffix == ".py" else "bash"
    return f"JOB_DIR=/work {interpreter} {shlex.quote(f'/work/{rel}')}"


def run_verifier(
    script: Path,
    job_dir: Path,
    *,
    timeout: int = 30,
    re_client: REClient | None = None,
    project: str = "",
) -> VerifierResult:
    """Run one verifier in the RE container (never host); exit 0 = PASS."""
    if re_client is None or not project:
        return VerifierResult(
            script.stem,
            False,
            "ERROR: verifiers run in the RE container; pass an RE client and project",
            -1,
        )
    try:
        res = re_client.exec(
            command=_container_command(script, job_dir),
            project=project,
            timeout=timeout,
        )
        return VerifierResult(
            name=script.stem,
            passed=res.get("exit_code") == 0,
            output=(res.get("stdout", "") + res.get("stderr", "")).strip(),
            exit_code=res.get("exit_code", -1),
        )
    except REClientError as exc:
        return VerifierResult(script.stem, False, f"ERROR: {exc}", -1)
    except Exception as exc:  # noqa: BLE001
        return VerifierResult(script.stem, False, f"ERROR: {exc}", -1)


def run_all(
    job_dir: Path,
    *,
    timeout: int = 30,
    re_client: REClient | None = None,
    project: str = "",
) -> Verdict:
    return Verdict(
        [
            run_verifier(s, job_dir, timeout=timeout, re_client=re_client, project=project)
            for s in discover_verifiers(job_dir)
        ]
    )
