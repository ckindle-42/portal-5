# Vigil-SOC Side-by-Side Trial Stack (T001)

This directory hosts Vigil-SOC (`Apache-2.0`, `github.com/Vigil-SOC/vigil`) beside Portal 5 on `linux/arm64` without replacing the incumbent `casefile` engine or colliding with reserved Portal 5 ports (`config/portal.yaml`).

## Port Map (Offset from Portal 5)

| Service | Vigil Default | Trial Host Binding | Portal 5 Port Avoided |
|---|---|---|---|
| `bifrost` | `8080` | `127.0.0.1:18080` | Open WebUI (`8080`) |
| `postgres` | `5432` | `127.0.0.1:15432` | Host PostgreSQL (`5432`) |
| `redis` | `6379` | `127.0.0.1:16379` | Host Redis (`6379`) |
| `backend` | `6987` | `127.0.0.1:6987` | Reserved `8912-8948`, `9099` |
| `soc-daemon` (`--profile daemon`) | `9090` | Not started by default (`--profile daemon` omitted) | Prometheus (`9090`) |

## Restart Framing (T001 Do 5)

- **What Vigil replaces if adopted:** Custom investigation/hunt loop and gating in `portal/modules/security/core/casefile/engine.py`, `portal/modules/security/core/casefile/scope.py`, `portal/modules/security/core/casefile/evidence.py`, and the custom `investigator/` open loop (replaced by Vigil's BullMQ agent runtime, `investigate`/`hunt` plugins, append-only Postgres run ledger, approval/autonomy ladder, and `splunk-selfhosted` MCP).
- **What Portal 5 keeps:** `Open WebUI (:8080) -> Portal Pipeline (:9099) -> oMLX (:8085) / Ollama (:11434)` (Vigil's Bifrost routes to Pipeline `:9099/v1` with `model=security-investigator`), the review service (`:8943`), and the `botsv2` / lab Splunk corpora.

## Commands

Run via `scripts/trials/vigil_head_to_head.py` (orchestrator-only for live execution):

```bash
uv run python scripts/trials/vigil_head_to_head.py bootstrap --vigil-dir data/trials/vigil
uv run python scripts/trials/vigil_head_to_head.py configure --vigil-url http://127.0.0.1:6987
uv run python scripts/trials/vigil_head_to_head.py run-botsv2 --vigil-url http://127.0.0.1:6987 --out-dir results/trials/vigil_botsv2
uv run python scripts/trials/vigil_head_to_head.py down --vigil-dir data/trials/vigil
```

## Security note (2026-12-10)

CSRF stays enabled and DEV_MODE stays off for the trial stack. If `configure` fails against a CSRF-enabled Vigil, make the harness fetch and send the token. Do not disable CSRF to get around it.
