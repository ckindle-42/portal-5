# Trial T036 RESULT — Local Sigma Engine (Zircolite v4.10.2 / RSigma) (2026-12-10)

## RESULT
partial — Code complete, gates green, `scan_evtx` MCP wrapper (`3d854ec0d`) and Zircolite v4.10.2 vs `risk_hunt` head-to-head harness (`e54e1dc8c`) committed; unproven against live `botsv2` Splunk and raw EVTX corpora — orchestrator runs the live proof.

## Do-item status
1. **Code walk:** PASS (verified at HEAD `412cd7b4e`).
   - `portal/modules/security/core/investigator/risk_hunt.py:33-35` defines `_SIGMA_API` and `_SIGMA_ARCHIVE`. At HEAD, `risk_hunt` fetches SigmaHQ YAML, compiles rules via `pySigma` `sqliteBackend` (`_rule_specs` `:302-378`, `_duck_sql` `:385-395`), exports events from `SplunkEvidence` (`:1785-1900`) or `DuckDBEvidence` (`:1794-1799`, `:1903-1955`), evaluates SQL in DuckDB (`_score_rules`), computes entity rankings/propagation (`_rank`, `_cloud_links`, `_network_links`), and triages flagged entities (`_triage`).
   - `portal/modules/detection/tools/detection_mcp.py:57` is `_BACKENDS` (`splunk`, `elasticsearch`, `kql`), now extended with `scan_evtx` (`:420-469`) and `ready()["capabilities"]["zircolite"]` (`:486`).
2. **Primary source & licence verification:** PASS.
   - **Zircolite (`github.com/wagga40/Zircolite`, tag `v4.10.2`, `c392a00`):** Cloned into `coding_task/scratch/Zircolite`. `LICENSE` is **LGPL-3.0-or-later** (`GNU LESSER GENERAL PUBLIC LICENSE`, Version 3). Both `scan_evtx` and `zircolite_head_to_head.py` invoke Zircolite strictly as an external CLI subprocess (`subprocess.run`), maintaining a clean LGPL-3.0 process boundary. `pyproject.toml` requires Python `>=3.12` (`README.md` supports `3.12`–`3.14` on Apple Silicon arm64 with optional Cython `_flatten_native` kernel); `rules/README.md` documents `rules_windows_merged.json` as default alongside per-source `rules/licenses/` and `rules/release-manifest.json`.
   - **RSigma (`rsigma.io`, `v0.30.0`, `MIT`):** Verified as a Rust CLI + streaming daemon with `rsigma` / `rsigma-cli` / `pysigma-backend-rsigma`; deferred in favor of the Zircolite `scan_evtx` CLI wrapper shape specified in the brief.
3. **A/B arm beside incumbent:** PASS (committed in `3d854ec0d`, `e54e1dc8c`).
   - `risk_hunt.py` remains untouched and default.
   - `portal/modules/detection/tools/detection_mcp.py` adds `scan_evtx` (sandboxed under `DETECTION_EVTX_ROOT` / `DETECTION_YARA_ROOT` / `~/AI_Output`, resolving `ZIRCOLITE_BIN` / `ZIRCOLITE_DIR` / `data/trials/Zircolite`, ruleset resolution across Zircolite bundled rules and `~/AI_Output/review/sigmahq/rules`, pipelines `sysmon` + `windows-logsources`, auto `--json-input` for `.jsonl`/`.ndjson`).
   - `scripts/trials/zircolite_head_to_head.py` provides `bootstrap` (clone `v4.10.2`, verify LGPL-3.0 `LICENSE`, `uv sync --python 3.13`), `run-window` (exports the exact Splunk window via `SplunkEvidence` + `risk_hunt._event_export_query` with Windows XML/WinEventLog field normalization, runs Zircolite over `~/AI_Output/review/sigmahq/rules`, runs/loads `risk_hunt` on the same window, and diffs matched rule IDs/titles + wall times), and `run-evtx` (native `.evtx` scan + optional DuckDB estate `risk_hunt` diff).
4. **Live proof handoff:** PASS (ready for orchestrator execution; worker never runs live Splunk, lab, or `~/AI_Output/`).

## Baseline Risk-Hunt Inspection (read-only)
Five prior `risk_hunt` records under `~/AI_Output/review/risk_hunts/` (`2017-08-24T00:00:00Z`–`2017-08-25T00:00:00Z`, `indexes=['botsv2']`) predate HEAD and all ended `status="failed"` with `exported_events=0` (e.g. `4865d89ab0174fd9af29cda882fde504`), so both the `risk_hunt` baseline at HEAD and the Zircolite arm will be measured side-by-side by the orchestrator's `run-window` execution.

## WHAT CHANGED
- `portal/modules/detection/tools/detection_mcp.py`: added `scan_evtx` MCP tool, Zircolite command/ruleset resolvers, and `ready()["capabilities"]["zircolite"]` (`3d854ec0d`, `e54e1dc8c`).
- `tests/unit/test_mcp_fleet_single_source.py`: added `"scan_evtx"` to `NATIVE_TOOL_NAMES["detection"]` (`3d854ec0d`, net `+0` test lines).
- `scripts/trials/zircolite_head_to_head.py`: `bootstrap`, `run-window`, and `run-evtx` A/B comparison CLI (`e54e1dc8c`).
- `scripts/OPERATOR_TOOLS.md`: registered `scripts/trials/zircolite_head_to_head.py` (`e54e1dc8c`).

## EVIDENCE
- `uv run python scripts/trials/zircolite_head_to_head.py bootstrap --dry-run`, `run-window --dry-run`, and `run-evtx --evtx sample.evtx --compare-risk-hunt --dry-run` printed valid JSON plans on `arm64`.
- `uv run pytest tests/unit/ -q && uv run ruff check . && uv run ruff format --check . && uv run mypy portal/ && python3 scripts/complexity_report.py --gate` passed (`177 passed, 1 skipped`, `All checks passed!`, `3251 files already formatted`, `Success: no issues found in 636 source files`, complexity `[complexity] GATE OK`).
- `diff_lint.py` against `--brief coding_task/generated/LANE_SEC_CHALLENGE_20261210.md` exited `0` with no findings (`testbudget` net `+0`).
- `bash scripts/ci_local.sh` passed `ruff check .` and `ruff format --check .`, then hung in `env -i HOME=$FAKE_HOME` when `scripts/validation/lab.py:74` (`check_lab_setup_readiness`) invoked `scripts/lab_ready.py` SSH to `root@10.0.0.203` without host SSH keys (`root@10.0.0.203's password:`).

## ORCHESTRATOR RUNS
From the main checkout `/Users/chris/projects/portal-5` (with `.env` holding `LAB_SPLUNK_*`):
```bash
uv run python scripts/trials/zircolite_head_to_head.py bootstrap --zircolite-dir data/trials/Zircolite
uv run python scripts/trials/zircolite_head_to_head.py run-window \
  --indexes botsv2 --start 2017-08-24T00:00:00Z --end 2017-08-25T00:00:00Z \
  --rules-dir ~/AI_Output/review/sigmahq/rules \
  --out-dir results/trials/zircolite_botsv2
```
Optional raw EVTX head-to-head (once T024 EVTX corpora or a sample `.evtx` directory are available):
```bash
uv run python scripts/trials/zircolite_head_to_head.py run-evtx \
  --evtx <path-to-evtx-dir-or-file> --compare-risk-hunt \
  --out-dir results/trials/zircolite_evtx
```
- **Worked:** `bootstrap` prints `status: "ready"` and `license: "LGPL-3.0-or-later"`; `run-window` writes `results/trials/zircolite_botsv2/comparison.json` with `zircolite_wall_seconds`, `zircolite_rules_matched`, `risk_hunt_status: "complete"|"partial"`, `risk_hunt_wall_seconds`, `risk_hunt_rules_matched`, and `diff.by_rule_id` (`shared_count`, `zircolite_only`, `risk_hunt_only`, `jaccard`).
- **Did not work:** `bootstrap` fails `uv sync` on arm64/Python 3.13, `run-window` fails Splunk export (`0` rows / timeout / auth), Zircolite exits non-zero, or `risk_hunt` ends `failed`.

## UNPROVEN
- Zircolite `v4.10.2` `uv sync` + Cython `_flatten_native` compilation and runtime execution on this arm64 host.
- Live Splunk `botsv2` export + Zircolite vs `risk_hunt` head-to-head matched rulesets, Jaccard overlap, and wall-time measurements.
- `detection_mcp` `scan_evtx` tool execution against real EVTX/JSONL telemetry over MCP.

## OPEN / RISK
- `scripts/ci_local.sh` uses `env -i HOME="$FAKE_HOME"`, causing `scripts/validation/lab.py:74` (`lab_ready.run_readiness()`) to prompt for `root@10.0.0.203`'s SSH password; pre-existing CI script / validation interaction.
- In `run-window`, Zircolite runs over `events.jsonl` exported from Splunk (`_flatten_splunk_row_for_zircolite` normalizes XML `<Event>` and WinEventLog `EventCode`/`LogName` aliases), whereas on raw `.evtx` (`run-evtx`) Zircolite reads binary EVTX chunks natively; compare both latency and rule parity separately.

## Live receipt (orchestrator, 2026-12-10)

`run-window --indexes botsv2 --start 2017-08-24T00:00:00Z --end 2017-08-25T00:00:00Z --rules-dir ~/AI_Output/review/sigmahq/rules`, run against the lab Splunk:

| Arm | Status | Events | Rules matched | Wall time |
|---|---|---|---|---|
| Zircolite v4.10.2 | complete | 170,572 exported (33.5 s) | 36 (319,876 matched events) | 22.1 s scan, 55.5 s total; peak RSS 1.03 GB |
| risk_hunt (incumbent) | **failed**: `RuntimeError: event export exceeded 256,000,000 characters` | 0 | — (3,077 rules compiled) | 222.3 s |

- **Finding:** the incumbent risk_hunt cannot export one full botsv2 day. Zircolite scans that same day in seconds.
- **Not yet measured:** precision. Some of the 36 matched rules are high-volume, for example `Failed Logon From Public IP`. Grade the matches against the botsv2 attack steps before any adoption decision.
- **Next:** the incumbent has to complete on the same window, through smaller windows or a raised export cap, so the detection sets can be compared rule by rule.
