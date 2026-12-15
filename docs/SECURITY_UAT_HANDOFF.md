# Security Analyst — UAT Handoff

Handoff date: 2026-12-14. Audience: operators and reviewers beginning User
Acceptance Testing (UAT) of the Security Analyst. This document records the
working baseline, the measured evidence available at handoff, its limits, and
what to capture when the analyst gets something wrong.

## Status

The Security Analyst has a working baseline. Formal UAT readiness is pending
live evaluation on unseen cases, including non-HTTP services, mixed estates,
and cases with incomplete telemetry. Use the checklist below to make observed
defects reproducible.

The analyst reads indexed telemetry and returns evidence-grounded assessments.
It is an analyst aid: the operator owns the final verdict and every response
action.

## Production configuration

### Operator workspace: `security-reviewer` (`config/portal.yaml`)

This is the Open WebUI-facing workspace. It uses
`Qwen4-35B-A3B-oQ4e-mtp` with `reasoning_effort: low` and exposes the three
interactive Casefile tools through `com.portal5.review-mcp` on port `8943`:
`casefile_hunt`, `casefile_investigate`, and `casefile_scope`.

Use the tools in this order for a new lead:

1. `casefile_hunt` ranks estate-wide leads for an index and time window; it
   needs no starting entity.
2. `casefile_investigate` reads one chosen entity, returns the evidence and
   four assessment axes, and may request bounded typed pivots.
3. `casefile_scope` sweeps grounded indicators from an investigation across
   the estate to identify associated entities.

The service and tool wrappers are read-only. Give the analyst an index and a
UTC window. For investigation, specify the entity and its type when they are
not clear from the question.

### Investigator seat: `security-investigator` (`config/portal.yaml`)

The internal investigator seat uses `Qwen4-35B-A3B-oQ4e-mtp`, a `262144` token
context window, and `reasoning_effort: high`. It is not exposed to Open WebUI
and has no tools of its own; the caller supplies the evidence pack. It shares
the oMLX model residency used by `compliance-mapping`.

### Casefile engine (`portal/modules/security/core/casefile/`)

- `evidence.py` performs signal-first triage and lossless sparse capture.
  Retained `raw_row` is authoritative for deterministic checks; the separate
  model-facing `_raw` display is compacted to 240 characters. XML
  `<EventData>` and `<UserData>` values are extracted into fields first.
- `decoder.py` uses pure Python to decode supported base64, PowerShell
  base64, and hexadecimal strings found in evidence cells.
- `pivots.py` implements six deterministic typed pivots: process tree, user
  session, network peer, web or application, sourcetype slice, and temporal
  window. The code builds and validates the search from a cited row and field.
- `reader.py` provides the single-schema `plan_pivots()` Pass 1 and the final
  four-axis read in Pass 2. The engine permits one bounded pivot round of up to
  three requests between those reads.
- `engine.py` checks citations and indicators against collected rows and emits
  `citation_gate`, `effect_predicate`, and decision-gate metadata. Concrete
  effects and independent observations constrain `confirmed` and `likely`
  assessments; unsupported verdicts are downgraded.
- `scope.py` sweeps grounded IP, domain, hash, and account indicators. Scope
  results use `association_status: indicator_associated` to describe a match,
  not to declare compromise.

The public MCP wrappers are in
`portal/modules/security/tools/review_mcp.py`. The indexed rows and returned
receipts are the evidence to review; model prose alone is not a finding.

Operators can recover recent run status at `GET /casefile/progress` and a
persisted investigation at `GET /casefile/progress/{run_id}`. Send the
administrator key as an Authorization bearer token. The service uses
`PORTAL5_ADMIN_KEY`, with `PIPELINE_API_KEY` as the fallback when the
administrator key is unset.

## Demonstrated capabilities and measured results

The following figures are the recorded 2026-12-14 handoff results. They are
campaign measurements, not a guarantee for every index, window, or telemetry
shape.

### Post-pivot Set-2 regression

The full live regression at commit `11cac5056` completed all 26 cases:

- 11 of 13 compromised cases were surfaced; the recorded assessment counts
  include 4 `malicious_activity`, 2 `confirmed`, and 1 `likely`.
- There were 0 hard false positives among 13 benign cases, and 8 of 13 benign
  cases were positively resolved.
- Typed pivots ran in all 26 cases; 629 pivot rows were kept, with 94.9% clean
  pivot execution.
- `citation_gate` passed in 21 of 26 cases. There were 0 errors and 0 budget
  aborts.

### Unseen historical generalization

Six unseen cases (`u_sec_01`–`u_sec_06`) covered `hb_ait_wheeler`, `botsv1`,
`botsv2`, and `botsv3`:

- Both benign cases (`hb_ait_wheeler/mail` and `monitoring`) returned
  `benign_activity / none`; there were 0 false positives among those two.
- `hb_ait_wheeler/intranet_server` returned `likely` with
  `citation_gate=True` (`cg=True`).
- The analyst surfaced the Cerber ransomware case on `botsv1/we8105desk` and
  the `botsv3/bstoll-l` case.

### Fresh blind in-house Vulhub validation

The blind capture used index `hb_lab_uat_httpd_20261214` and task `task-1071`.
The analyst received no tool, entity, or CVE hints. It discovered
`10.10.11.50` running Apache 2.4.49 in a Docker container, separated 80 benign
requests from one hidden `CVE-2021-41773` (`T1190`) path traversal request,
and correlated the same-millisecond `mod_cgi` `AH01264` syslog error. The
request targeted `/cgi-bin/.%2e/.%2e/.%2e/etc/passwd` and returned HTTP 404.
The assessment was appropriately bounded: **“not demonstrated; likely a
failed attempt.”**

### Live operator workflows

- A continuous three-turn chat ran `casefile_hunt`, then
  `casefile_investigate` on `venus`, then `casefile_scope` on `45.77.65.211`.
  Scope uncovered three affected hosts and `10.0.2.107` (`wrk-btun`).
- A natural-language hunt in `hb_ait_wheeler` used non-CIM telemetry and
  proceeded to a `vpn` investigation with zero tool names in the user prompt.
- A natural-language `account:amber.turing` scope covered seven hosts. The
  result explicitly marked `association_status: indicator_associated`, which
  describes indicator matches rather than compromise.

### Efficiency profile

Across the 26 post-pivot Set-2 runs, median wall time was `270.8s` and mean
wall time was `295.6s`. Model inference accounted for 79.7% of the mean
(`235.7s`), with a median `13,376` completion tokens under the investigator's
high reasoning setting. Splunk accounted for 20.2% (`59.8s`); mean query
count was `35.8`, with a maximum of `51` against the 60-query budget.

## Reusable independent lab validation

The Vulhub harness captures service logs and HTTP traffic into a fresh,
zero-label `hb_lab_*` Splunk index. The answer key is written out of band under
`/Volumes/data01/hunt_keys/`; do not include it in the prompt or index used by
the analyst. Capture output reports the index, event count, and answer-key
path.

### Capture one Vulhub target

Preview the capture plan without external actions:

```bash
uv run python scripts/hunt_bed/lab_purple_capture.py \
  --target httpd/cve-2021-41773 \
  --index hb_lab_uat_httpd_20261214_preview \
  --benign-requests 80 \
  --dry-run
```

For a real fresh run, choose a new index suffix and omit `--dry-run`:

```bash
uv run python scripts/hunt_bed/lab_purple_capture.py \
  --target httpd/cve-2021-41773 \
  --index hb_lab_uat_httpd_20261214_uat01 \
  --benign-requests 80
```

Replace `uat01` with an unused suffix for each fresh run.

The target can be a catalog ID or a relative Vulhub path. The index must start
with `hb_lab_`. Keep the generated key at
`/Volumes/data01/hunt_keys/<index>_key.json`; use the captured index and time
window for the blind analyst prompt, then compare the analyst receipt with the
key after the assessment is complete.

### Sweep discovered Vulhub targets

List discovered targets first, then run a bounded fleet capture when the lab
targets are ready:

```bash
uv run python scripts/hunt_bed/lab_vulhub_fleet_sweep.py --discover-only
uv run python scripts/hunt_bed/lab_vulhub_fleet_sweep.py \
  --limit 20 \
  --benign-requests 150
```

Use `--families` to select service families, `--dry-run` to preview a sweep,
and `--state-file` plus `--resume` to continue the same sweep. Each capture
uses an index generated from the target family and CVE and keeps its key out of
band. For a uniquely named repeat, use `lab_purple_capture.py` with a new index.

## Known limitations and appropriate UAT expectations

- **Read-only analyst.** It does not execute containment or remediation. The
  operator owns the verdict, escalation, and response actions.
- **Association is not compromise.** `casefile_scope` reports indicator
  associations. Investigate each entity with `casefile_investigate` before
  concluding that it was compromised.
- **Latency.** Expect about 3–6 minutes for a deep two-pass investigation,
  mostly spent in local `security-investigator` reasoning. `casefile_hunt`
  is much faster, typically about 10–20 seconds.
- **Sparse or buried activity.** Two to four events buried among more than
  30,000 rows, or fields the collector cannot extract, may leave the result at
  `insufficient_evidence` or `attempted_or_unconfirmed`. The analyst should
  report coverage gaps rather than guess.
- **Lab conclusions are bounded by telemetry.** An attack request or a
  suspicious error does not prove successful compromise; report the observed
  response and whether the evidence demonstrates an effect.
- **Coverage varies by source.** Missing sourcetypes, unextracted fields,
  query limits, and incomplete time windows can leave pivots or scope partial.
  Review the receipt's gaps and errors before judging the assessment.

## Rollback

Revert the relevant `config/portal.yaml` and
`portal/modules/security/core/casefile/` changes. Then restart the native
review MCP and rebuild the Pipeline so it serves the restored workspace
configuration:

```bash
launchctl kickstart -k "gui/$(id -u)/com.portal5.review-mcp" && \
  ./launch.sh rebuild portal-pipeline && \
  ./launch.sh up
```

## UAT defect reporting checklist

Include the following with each defect report:

1. **Source and window:** Splunk index, exact UTC start and exclusive end,
   and any relevant sourcetype or source restrictions.
2. **Question:** the exact user prompt and the entity and entity type, if any.
3. **Returned result:** `activity_assessment`, `compromise_assessment`,
   `citation_gate`, `effect_predicate`, and the returned status.
4. **Expected result:** the finding you expected and why, with the supporting
   event fields, row IDs, and event times.
5. **Pivot and scope details:** requested and executed pivots, rows returned
   and kept, affected entities, association status, and any errors or gaps.
6. **Missing or misread evidence:** identify the event, field, or relationship
   that was missed, misinterpreted, or incorrectly treated as proof.
7. **For lab runs:** capture index, answer-key path, capture output, and the
   analyst receipt. Keep the answer key out of the prompt and Splunk index.
