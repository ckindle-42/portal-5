# Trial T001 RESULT — Vigil-SOC Agentic SOC Platform (2026-12-10)

## RESULT
partial — Code complete, gates green, side-by-side arm64 harness and Compose override committed (`6ace826a1`, `285d59f87`); unproven against the live Vigil stack, Pipeline, and `botsv2` Splunk lab — orchestrator runs the live proof.

## Do-item status
1. **Code walk:** PASS (verified at HEAD `412cd7b4e`).
   - `portal/modules/security/core/casefile/engine.py:1-417` matches the draft description (`investigate`, `_follow_up_read`, `_decision_failures`, `_benign_gate`, `_supported_weight`).
   - `portal/modules/security/tools/review_mcp.py:214` is `investigation_start` (with `risk_hunt_start` at `:171` and `casefile` tools in the same module).
   - `portal/modules/security/core/casefile/reader.py:22` targets `WORKSPACE = "security-investigator"`, which exists in `config/portal.yaml:2987`.
2. **Primary source verification:** PASS (verified in `coding_task/scratch/vigil` clone of `github.com/Vigil-SOC/vigil`).
   - License: `Apache-2.0` (`coding_task/scratch/vigil/LICENSE`).
   - `infra/docker/Dockerfile.backend` supports `arm64` (`linux/arm64`) as well as `amd64`; only the optional `splunk` lab service in `infra/docker/docker-compose.yml:1428` pins `platform: linux/amd64` behind `profiles: [splunk]` and is not started.
   - `core/integrations/splunk/descriptor.py` registers `id="splunk"` (`mcp_server_names=("splunk-selfhosted",)`), fields `server_url`, `username`, `password`, `verify_ssl`.
   - `core/llm/providers/registry.py` accepts `VALID_PROVIDER_TYPES = {"anthropic", "openai", "ollama", "vertex", "openrouter"}` and `COMPONENTS = ("chat_default", "triage", "investigation", "summarization", "reporting")`.
   - `core/workflows/definitions/` contains `full-investigation` (`WORKFLOW.md`) and `threat-hunt` (`WORKFLOW.md`), and `core/workflows/workflows_router.py:105` accepts `context`, `hypothesis`, `iterations`, `max_wall_minutes`, and `approve_hypotheses`.
3. **Side-by-side hosting & wiring:** PASS (committed in `6ace826a1`, secret resolution fixed in `285d59f87`).
   - `deploy/trials/vigil/docker-compose.portal-override.yml` offsets Vigil ports away from Portal 5 (`bifrost` `18080`, `postgres` `15432`, `redis` `16379`, `backend` `6987`, `soc-daemon` not started so `:9090` stays free), enables `DEV_MODE=true` for local API automation, and sets `MCP_RUNNER_EGRESS_ALLOW` for the lab Splunk host (`10.0.1.30`).
   - `scripts/trials/vigil_head_to_head.py` implements `bootstrap` (arm64 check, clone, `.env` wiring, isolated `.vigil-state` secret minting/file resolution, Compose up), `configure` (Splunk integration + `/api/llm/providers` + `/api/ai/config/*` pointing to `http://host.docker.internal:9099/v1` model `security-investigator`), `run-botsv2` (`btun`, `klagerf`, `hunt24`, `hunt21`), and `down`.
4. **Live proof handoff:** PASS (ready for orchestrator execution; worker never runs live stack or lab).
5. **Restart framing:** PASS (recorded in `deploy/trials/vigil/README.md` and below).
   - **What Vigil replaces if adopted:** Custom `casefile/engine.py`, `casefile/scope.py`, `casefile/evidence.py`, and `investigator/` loop guarantees (replaced by Vigil's BullMQ agent runtime, `full-investigation` / `threat-hunt` workflows, append-only Postgres run ledger, approval/autonomy ladder, and `splunk-selfhosted` MCP).
   - **What Portal 5 keeps:** `Open WebUI (:8080) -> Portal Pipeline (:9099) -> oMLX (:8085) / Ollama (:11434)`, the review service (`:8943`), and the `botsv2` / lab Splunk corpora.

## Baseline Casefile Metrics (measured from `/Users/chris/projects/portal-5/results/security_casefile/`)

Scored with the same 12 Case-1 anchors used in `scripts/trials/vigil_head_to_head.py`:

| Case | File | Verdict / Status | Wall (s) | Splunk Queries | Model Calls | Anchors Hit |
|---|---|---|---|---|---|---|
| `btun` | `r7_btun.json` | `malicious` / `complete` | `128.639` | `18` | `12` | `8 / 12` |
| `klagerf` | `r7_klagerf.json` | `insufficient` / `complete` | `131.515` | `18` | `15` | `2 / 12` |
| `hunt24` | `hunt24.json` | `None` (hunt) / `complete` | `9.103` | `12` | `0` | `6 / 12` |
| `hunt21` | `hunt21.json` | `None` (hunt) / `complete` | `10.683` | `12` | `0` | `0 / 12` |

Vigil columns remain unmeasured until the orchestrator executes `run-botsv2`.

## WHAT CHANGED
- `deploy/trials/vigil/docker-compose.portal-override.yml`: non-colliding port overrides, `DEV_MODE=true`, `host.docker.internal`, and Splunk egress allowlist (`6ace826a1`).
- `deploy/trials/vigil/README.md`: port map, restart framing, and operator commands (`6ace826a1`).
- `scripts/trials/vigil_head_to_head.py`: `bootstrap`, `configure`, `run-botsv2`, `down` CLI (`6ace826a1`, secret-file resolution fix in `285d59f87`).
- `scripts/OPERATOR_TOOLS.md`: documented the `scripts/trials/vigil_head_to_head.py` commands (`6ace826a1`).

## EVIDENCE
- `uv run python scripts/trials/vigil_head_to_head.py bootstrap --dry-run` printed the full `docker compose -p vigil-trial ... -f deploy/trials/vigil/docker-compose.portal-override.yml up -d --build` command cleanly.
- `uv run pytest tests/unit/ -q && uv run ruff check . && uv run ruff format --check .` passed (`177 passed, 1 skipped`, `All checks passed!`, `3249 files already formatted`).

## ORCHESTRATOR RUNS
From the main checkout `/Users/chris/projects/portal-5` (with Portal 5 running and `.env` holding `LAB_SPLUNK_*`):
```bash
uv run python scripts/trials/vigil_head_to_head.py bootstrap --vigil-dir data/trials/vigil
uv run python scripts/trials/vigil_head_to_head.py configure --vigil-url http://127.0.0.1:6987
uv run python scripts/trials/vigil_head_to_head.py run-botsv2 --vigil-url http://127.0.0.1:6987 --out-dir results/trials/vigil_botsv2
uv run python scripts/trials/vigil_head_to_head.py down --vigil-dir data/trials/vigil
```
- **Worked:** `configure` returns `splunk_test` success and provider/component bindings; `run-botsv2` writes `vigil_<case>.json` and `comparison.json` with `status: "completed"` and head-to-head `wall_seconds`, `splunk_queries`, `evidence_count`, and `anchors_hit_count` vs `casefile`.
- **Did not work:** Compose build/startup failure on arm64, `splunk_test` failure (egress/auth), Bifrost-to-Pipeline `:9099/v1` call errors, or workflow runs ending `failed`/timed out.

## UNPROVEN
- Docker build and runtime health of all `Vigil-SOC/vigil` containers (`backend`, `agent-worker`, `agent-serve`, `bifrost`, `mcp-runner`, `postgres`, `redis`) on this arm64 host.
- End-to-end Splunk REST/MCP query execution from `mcp-runner` against `LAB_SPLUNK_URL` (`10.0.1.30:8089`) and Bifrost routing to `http://host.docker.internal:9099/v1` (`security-investigator`).
- Actual Vigil `botsv2` facts-found, queries, and wall-time metrics vs the `casefile` baseline.

## OPEN / RISK
- `infra/docker/docker-compose.yml` in upstream Vigil sets fixed `container_name: deeptempo-*`; this will not collide with `portal5-*` containers, though only one Vigil trial stack can run at a time.
- `_extract_metrics` reads `run_data["hunt"]` / `run_data["projection"]` based on Vigil's `GET /api/workflows/runs/{run_id}` projection schema; verify exact field keys on the first completed run.
