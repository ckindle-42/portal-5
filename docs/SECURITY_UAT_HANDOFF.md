# Security Analyst — UAT Handoff

Handoff date: 2026-12-20 (reconciled to the current product; supersedes the
2026-12-14 version, which described the predecessor two-pass pivot
architecture). Audience: operators and reviewers beginning User Acceptance
Testing (UAT) of the Security Analyst. This document records what is deployed,
what it has been measured to do, its limits, and what to capture when the
analyst gets something wrong.

## Status

Initial development is complete and the Security Analyst is live on `main`.
Future refinements are driven by UAT usage and operator-reported defects, not
by planned feature work — the closure format used for Compliance
(`docs/COMPLIANCE_UAT_HANDOFF.md`).

**UAT readiness: recommended for transition (operator approval).** The material
acceptance gaps are closed or honestly bounded: investigative follow-through is
re-demonstrated through the product (see *Follow-through correction* below);
independent structural hunting is demonstrated on representative identity/cloud
and container/workload telemetry; detection findings are used as complementary
input; and long investigations deliver usable, recoverable results. Remaining
items — network long-span ranking/stopping-depth, OT/ICS sub-hour-burst discovery
resolution, and the minor items listed under *Known limitations* — are
non-blocking UAT watch items, not planned feature work. Formal transition into
UAT is the operator's decision.

The analyst reads indexed telemetry and returns evidence-grounded assessments.
It is an analyst aid: the operator owns the final verdict and every response
action.

## One capability, three entry points

The product is a general-purpose **local security analyst**: one investigative
capability that determines what happened, how it originated, what preceded and
followed it, which entities and resources were involved, how far it extended,
whether it was attempted, successful, or a compromise, and what remains
unknown. It is both a threat **hunter** (independent discovery of meaningful
activity) and an **investigator** (evidence-grounded reconstruction of a lead).

The same capability is reached through three entry points:

1. **Proactive hunt.** `casefile_hunt` ranks estate-wide leads from structural
   signals; no starting entity and no supplied alert are needed.
2. **Detection/alert-led.** An operator-supplied alert, or estate detection
   findings the hunt discovers on its own, seeds an investigation. Detections
   are complementary **inputs, not conclusions**: severity and labels never
   substitute for evidence-grounded reasoning, and absence of an alert is not
   cleanliness.
3. **Retrospective.** A downstream observation (for example a suspicious
   logon) is investigated backward to its origin and forward to its follow-on
   activity.

Independent structural discovery — finding consequential activity that no
detection, IOC, known process name, or catalogued vocabulary represents — is
the hunting requirement, across telemetry domains. The accepted implementation
is the simpler baseline + pattern + follow casefile, judged against that
objective; it is not the full OrcaCyber episode/case architecture (see below).

## Production configuration

### Operator workspace: `security-reviewer` (`config/portal.yaml`)

The Open WebUI-facing workspace. Its model, context budget, and sampling live
in `config/portal.yaml` (the source of truth); it runs at low reasoning effort
and exposes the interactive Casefile tools plus the review tools through the
host-native `review-mcp` service (its port is in the `config/portal.yaml` MCP
fleet roster and `docs/generated/REFERENCE.md`).

Use the Casefile tools in this order for a new lead:

1. `casefile_hunt` — proactive estate-wide lead discovery for an index and
   window; needs no starting entity. Omit the window to hunt the index's
   actual active span.
2. `casefile_investigate` — reads one chosen entity (host, user, ip, hash, or
   process), drives its own evidence collection, and returns the four
   assessment axes. Pass `hunt_run_id` + `hunt_rank` to inherit a hunt lead's
   index, entity, window, and hypotheses; when called with just index + entity
   that match a recent persisted hunt lead, the lead is inherited automatically
   (an explicit argument that disagrees falls back to the caller's framing).
3. `casefile_scope` — sweeps grounded indicators across the estate. Pass
   `casefile_run_id` to inherit an investigation's index, window, and produced
   indicators; bare indicators (ip/account/url/path/hash) have their kind
   inferred, and `type:value` still works.

The service and tool wrappers are read-only. Give the analyst an index and a
UTC window ("indexed history" means the whole index); specify the entity and
its type when they are not clear from the question. Times accept `now`,
`-24h`, `0`, a UTC date, an ISO stamp, or epoch seconds; end is exclusive.

The workspace also exposes the review tools (`review_queue`, `review_explain`,
and the review lifecycle) for reviewing a known concern, and explicitly-named
long-running investigation / risk-hunt workflows. Normal Casefile turns use
only the three Casefile tools.

### Investigator seat: `security-investigator` (`config/portal.yaml`)

The internal seat behind `casefile_investigate`. It is not exposed to Open
WebUI and has no workspace tools of its own; the caller supplies the guarded
read-only query path. It runs at high reasoning effort on a large context
window and shares oMLX model residency with `compliance-mapping`. The seat is
single: run investigations sequentially, not concurrently.

### Casefile engine (`portal/modules/security/core/casefile/`)

- `evidence.py` — the hunt: current-versus-prior-7d baselines plus structural
  discovery leads (temporal novelty, rarity/peer deviation, within-window
  temporal contrast, behavioral structure), complementary behavior-class
  vocabulary leads, and estate detection-findings leads. Signal-first triage
  and lossless sparse capture; retained `raw_row` is authoritative for
  deterministic checks. Detection-findings rows are excluded from baseline
  aggregates (no self-reinforcement).
- `follow.py` — the **replacement model-driven investigator**. The investigator
  model drives its own lead-seeded collection over the raw telemetry through
  the same fail-closed, budgeted, index-confined query path (a read-only SPL
  tool plus a free `more` tool to read the remainder of a cut result), then the
  reader rubric assesses the gathered pack. It resolves identities, scopes to
  the host/object of the event, follows consequential relationships across
  sources and hosts, and weighs competing explanations. Reporting-integrity
  guidance distinguishes "not collected" from "no rows exist" and directs a
  broad enough host process-creation read to catch threads run by other
  accounts. When a host lead carries a flagged credential-access behavior
  class, that class is pre-collected deterministically so the decisive rows
  are read regardless of the lead account.
- `reader.py` — the final four-axis assessment rubric: `activity_assessment`,
  `compromise_assessment`, `indicators_and_techniques`, `scope_and_pivots`.
- `engine.py` — checks citations and indicators against collected rows and
  emits `citation_gate`, `effect_predicate`, and decision-gate metadata.
  Concrete effects and independent observations constrain `confirmed` and
  `likely`; unsupported verdicts are downgraded.
- `scope.py` — sweeps grounded IP, domain, hash, and account indicators.
  Results use `association_status: indicator_associated` to describe a match,
  not to declare compromise.
- `decoder.py` — pure-Python decoding of supported base64, PowerShell base64,
  and hexadecimal strings found in evidence cells.

The earlier two-pass pivot planner (Pass 1 plan / bounded pivot round / Pass 2
read) is retired from the investigate path; collection is model-driven. The
public MCP wrappers are in `portal/modules/security/tools/review_mcp.py`. The
indexed rows and returned receipts are the evidence to review; model prose
alone is not a finding.

### Detection findings as complementary input

Applicable real detections are run on demand over an estate's historical
window through authorized direct Splunk REST (the investigator's guarded query
tool refuses macros, so detection SPL cannot run through it). The resulting
findings are stored **in the estate index** under a marked sourcetype
(`portal5:finding`) with provenance, keeping index confinement intact. The hunt
surfaces affected entities as complementary leads with detection context; the
investigator assesses significance from evidence, investigates beyond the
finding, and still discovers activity that generated no detection. This is not
a detection-engine initiative: findings come from real execution on real
telemetry, none are manufactured, and independent proactive hunting is
preserved.

## Structural hunting (OrcaCyber-informed)

Methodology reference: `docs/hunt/ORCACYBER_HUNT_PLAN.md`. A structural audit
of existing hunt receipts established which concepts are genuinely
operational:

**Primary — operational structural discovery (across domains):**

- **Temporal novelty** — new versus the prior 7 days, new hosts, late
  first-appearance within the window.
- **Rarity / peer deviation** — estate-rare destinations, within-window
  estate-rarity, and burst (a peak bucket well above the mean).
- **Within-window temporal contrast** — burst / late-first / rarity /
  prevalence contrasts. This is the **dominant** discovery signal; in the
  recorded evaluations it surfaced the consequential entities in the Windows,
  cloud-identity, network, and container-audit estates on structural evidence,
  independently of vocabulary or detection leads.
- **Behavioral structure** — security-sourcetype triage and cloud-principal API
  patterns.

**Complementary — not the core:**

- Behavior-class **vocabulary leads** (web-exploit terms, credential-access
  tooling terms). These assist, but the structural signals already surface the
  consequential entities independently. Adding vocabulary for each missed
  activity is not the hunting method.
- **Estate detections as signal** — input, not verdict.

At investigation level, cross-source relationships are operational through
scope indicator correlation and model-driven pivoting, and the collection pack
is episode-like (one entity, ordered events, a bounded window, a chronological
timeline). This is **not** the full OrcaCyber S0–S7 flow-join / episode-builder
/ union-find case architecture; the accepted simpler baseline + pattern +
follow implementation is what is judged against the product objective.

Independent structural discovery on unfamiliar, non-labeled telemetry has been
demonstrated at application level on cloud-identity and container-audit
estates (below). Network-sensor long-span ranking and OT/ICS sub-hour-burst
resolution remain bounded watch items, not overclaims.

## Demonstrated capabilities and measured results

Verification levels are named honestly: **end-user** = the real Open WebUI UI
via browser, natural language, no forced tools; **application** = the Open
WebUI API through the normal configured path; **service/component** = direct
endpoint or function exercise. A component success is never a product claim.
These are campaign measurements, not a guarantee for every index, window, or
telemetry shape.

### Product workflows

- **End-user baseline.** A continuous natural-language conversation ran hunt →
  investigate → scope on a small web-application lab index and produced a
  cited answer; the operator challenged the conclusion and the analyst
  retained context and answered from the cited rows. A benign control estate
  returned no lead (no false positive); a thin-telemetry case returned
  `insufficient_evidence`; a cloud estate surfaced a privileged-principal lead
  assessed suspicious/attempted.
- **Proactive hunt (application).** Generalized web-exploit discovery with a
  decision-gate downgrade (`confirmed` → `attempted_or_unconfirmed`) when the
  effect was not demonstrated.
- **Naming-bias control (application).** A controlled comparison under a
  neutral index name produced the identical lead, verdict, and reconstruction;
  the CVE was cited from training knowledge as post-hoc context only. Naming
  does not materially bias the analyst.
- **Retrospective entry (application).** From a downstream logon observation,
  the analyst reconstructed backward origin (persistence, C2, loader delivery)
  and forward lateral movement, correctly flagged the logon as downstream,
  kept initial access unproven, and treated lateral targets as association-only
  until investigated.
- **Detection-led entry (application).** From a supplied alert, the analyst
  reconstructed delivery, multiple persistence mechanisms, a UAC bypass
  (outcome unverified), C2, and lateral movement; preserved account ambiguity;
  and did not call account-layer effects compromise.
- **Coverage semantics (application).** `baseline_unavailable` is reported only
  for a confirmed-empty prior window; a failed prior query carries an error.
  The model distinguishes collection limits from cleanliness and from search
  failure.
- **Analytical integrity and safeguards** held across these runs:
  attempted/successful/compromise distinguished; association ≠ compromise;
  competing explanations preserved; unknowns named; decisions deferred to the
  human; read-only.

Supporting work at service/component/deterministic level (not product claims):
CIM/data-model mapping corrections enabled cross-domain discovery entity
framing; detection applicability was validated on demand on real telemetry;
lab-environment remediation and coverage reconciliation were verified
deterministically.

### Independent structural discovery (application; universal questions, hidden ground truth)

Live re-evaluations on unfamiliar telemetry, no expected activity supplied:

- **Cloud identity (mail + audit) — PASS.** The consequential actor was
  surfaced by within-window authentication contrast (estate rarity + temporal
  burst) and cloud-principal behavioral triage — all structural; no vocabulary
  or detection lead fired. Follow-through organically reached the
  mail-suppression rule and the privileged-account-creation chain. The decision
  gate downgraded compromise (no message-trace proof of exfiltration); benign
  provisioning/admin noise was separated from malicious action; scope was
  association-only with its coverage boundary stated.
- **Container-platform audit — PASS.** Structural discovery (estate rarity)
  surfaced the consequential user lead. The model cleared a benign top-ranked
  system service account, then pivoted to the consequential lead — correct
  multi-lead triage. Benign discrimination was exemplary (namespace teardown ≠
  anti-forensics; routine reconciliation ≠ malicious). Reconstruction covered
  secrets access, admission-webhook manipulation, and the certificate-request
  lifecycle; a benign-with-competing-explanations assessment was defensible,
  with sharp artifacts preserved unresolved.
- **Network sensor — PARTIAL.** Source-IP entity framing is fixed (structural
  burst/late-first signals) and benign discrimination was proven at row level.
  But on a long-span estate, ranking elevated benign late-onset noise above
  attack-window sources, a lead cap dropped the primary attackers, and the
  model stopped after one benign lead instead of iterating; the kill chain was
  not reconstructed. Watch item: long-span ranking + stopping depth.
- **OT/ICS simulation — discovery UNPROVEN.** The hunt returned zero leads and
  behaved exemplarily: fail-closed, no fabrication, absence of leads reported
  as a coverage gap rather than cleanliness. The bounded root cause is a
  discovery-resolution limit (sub-hour burst inside a longer window; see watch
  items), not a model or reporting failure.

### Detection self-discovery (application)

On a Windows domain estate enriched with real detection findings, a
universal-question run (no alert supplied) autonomously retrieved the findings
as complementary hunt leads, used them as input, and reconstructed activity
beyond them, while preserving a competing explanation (an adversary-simulation
exercise). Independent no-detection discovery was preserved: structural leads
surfaced activity that no enabled detection covers. The full synthesized
response was lost to a non-streaming client timeout, but the server-side
receipts persisted and were recovered — the resilience behavior described
below, observed in practice.

### Follow-through correction — closed (re-demonstrated through the product)

Adjudication of the Windows-domain runs found a material follow-through gap:
investigations anchored on the lead's account/thread and missed a distinct
credential-access thread on a lateral-movement target run by a different
account, and overclaimed absence of process rows they had never read. The
proportionate corrections, all merged to `main`:

- A generalized credential-access **behavior-class discovery lead** plus
  reporting-integrity guidance (commit `44d04decd`): the hunt surfaces such
  threads as host leads regardless of the lead account.
- Two operator-approved fixes (merge `881e50c30`): **(A)** the `review_queue`
  listing payload is bounded (compact rows; detail via `review_explain`) so it
  no longer exhausts the per-turn byte budget and refuse subsequent investigate
  results; **(B)** `casefile_investigate` auto-inherits a matching recent hunt
  lead and pre-collects the flagged behavior class on the host, so the decisive
  rows are read regardless of account. No new vocabulary, no per-case machinery,
  no safeguard weakening.

Both fixes are **component-verified on real data** (read-only) and were then
**re-demonstrated live through the product** (application level: Open WebUI API →
`security-reviewer`, universal estate question, no expected activity supplied).
On the corrected stack the investigator autonomously pursued multiple distinct
threads and **reconstructed the previously-missed credential-access thread** on
the lateral-movement target — the LSASS-injection credential extraction targeting
the domain krbtgt account, attributed **T1003.001** (not DCSync; no replication
evidence), with the downstream golden-ticket / pass-the-ticket chain — and
**delivered the completed assessments to the user** (no tool-result byte-budget
refusals; the earlier "undetermined everywhere" outcome is gone). Citation,
decision and grounding gates stayed fail-closed (downgrading unsupported claims);
benign discrimination and reporting integrity were preserved. **Requirement 1
(investigative follow-through) is satisfied at application level.** This is
correction-validation on a known estate; independent generalization is carried by
the breadth re-evaluations above. Residual non-blocking watch items: a
citation-format friction on one host case (section names placed in a row-id
field, correctly downgraded), and the broad host process-census depth remains
model-guided rather than deterministic.

### Runtime expectations (measured)

- **Inference dominates** (~80% of wall time; Splunk ~20%). The hunt itself is
  deterministic (no model call) and completes in tens of seconds. A focused
  investigate runs roughly 12–17 model calls within a fixed query budget, with
  prompt-token volumes in the hundreds of thousands on large estates; history
  compression cuts redundant re-transmission (~77% measured) with the verdict
  preserved.
- **Full hunt + investigate + scope turns (application level):** a focused
  investigation completes in about **5–12 minutes on a small/bounded index**
  and about **15–26 minutes on a large estate**. Deep follow-through can exceed
  the small-index band (a cloud-identity run measured ~24 minutes on a small
  index). **Multi-thread broader investigations run longer still** — tens of
  minutes to over an hour.
- These are honest per-index profiles from completed runs, not a guarantee for
  every telemetry shape. The **streaming UI** (progress visible, no hard total
  timeout) plus server-side persistence and the recovery endpoint make long
  runs operationally usable. Non-streaming API clients need generous timeouts
  (≥1500–2400 s) for large estates; the product path is streaming.
- Historical note: the Dec-14 Set-2 profile (median 270.8 s / mean 295.6 s,
  inference 79.7%) was measured on the predecessor two-pass architecture and is
  superseded by the current-path figures above.

## Operational usability, persistence, and recovery

- **No hard total timeout in the streaming product path.** Verified in
  configuration, code, and live long-running receipts: the Open WebUI client
  timeout is unset, the Pipeline deadline is idle-based and resets on progress
  frames / tool dispatch / liveness, and SSE keepalives hold the stream. The
  earlier 40-minute result loss was a **non-streaming harness** client timeout,
  not the product path.
- **Completed receipts persist server-side** under
  `~/.portal5/review_state/casefiles/<run_id>.json` (`REVIEW_STATE_DIR`
  overrides). A completed investigation survives a client timeout or
  disconnect; results are not lost for completed runs.
- **Recovery endpoints** on the `review-mcp` service (port in
  `docs/generated/REFERENCE.md`):
  - `GET /casefile/progress` — active and recent runs (optionally
    `?index=<name>`).
  - `GET /casefile/progress/{run_id}` — the full persisted receipt.
  - Authenticate with a Bearer token: `PORTAL5_ADMIN_KEY`, which defaults to
    `PIPELINE_API_KEY` when unset.

  ```bash
  # REVIEW_MCP_PORT: see the MCP fleet roster in docs/generated/REFERENCE.md
  curl -H "Authorization: Bearer $PIPELINE_API_KEY" \
    "http://127.0.0.1:${REVIEW_MCP_PORT}/casefile/progress"
  curl -H "Authorization: Bearer $PIPELINE_API_KEY" \
    "http://127.0.0.1:${REVIEW_MCP_PORT}/casefile/progress/<run_id>"
  ```

- **Recovery / re-synthesis steps.** (1) List recent runs and find the
  `run_id`. (2) Fetch the full receipt. (3) The narrative is a **regenerable
  view over the durable receipt**: ask the workspace to re-synthesize the answer
  from the receipt, or continue downstream stages by reference —
  `casefile_investigate` with `hunt_run_id` + `hunt_rank`, or `casefile_scope`
  with `casefile_run_id`. Reference inheritance re-derives the index, window,
  entity, and grounded indicators without re-running Splunk or model
  collection.
- **Bounded review listing.** `review_queue` returns compact rows (default 20,
  capped at 50; `more_available` flags the rest). Drill into a concern with
  `review_explain(concern_id)` for its claims and verbatim cited events. This
  keeps the per-turn byte budget safe for subsequent Casefile results.
- **Retention.** The progress tracker and persisted casefile receipts keep the
  **newest 50** runs; export anything you need to keep beyond that.
- **Interrupted mid-run.** A run killed before completion leaves no receipt and
  may leave a stale "running" progress entry (no startup reconciliation yet).
  This is cosmetic; completed runs remain recoverable.

## Reusable independent lab validation

The Vulhub harness captures service logs and HTTP traffic into a fresh,
zero-label `hb_lab_*` Splunk index. The answer key is written out of band; the
capture output reports its path. Keep the key out of the analyst prompt and
index, and compare the receipt with the key only after the assessment is
complete.

### Capture one Vulhub target

Preview the capture plan without external actions:

```bash
uv run python scripts/hunt_bed/lab_purple_capture.py \
  --target httpd/cve-2021-41773 \
  --index hb_lab_uat_httpd_preview \
  --benign-requests 80 \
  --dry-run
```

For a real fresh run, choose a new index suffix and omit `--dry-run`:

```bash
uv run python scripts/hunt_bed/lab_purple_capture.py \
  --target httpd/cve-2021-41773 \
  --index hb_lab_uat_httpd_uat01 \
  --benign-requests 80
```

Replace `uat01` with an unused suffix for each fresh run. The target can be a
catalog ID or a relative Vulhub path; the index must start with `hb_lab_`. Use
the captured index and time window for the blind analyst prompt.

### Sweep discovered Vulhub targets

```bash
uv run python scripts/hunt_bed/lab_vulhub_fleet_sweep.py --discover-only
uv run python scripts/hunt_bed/lab_vulhub_fleet_sweep.py \
  --limit 20 \
  --benign-requests 150
```

Use `--families` to select service families, `--dry-run` to preview, and
`--state-file` plus `--resume` to continue a sweep. Each capture uses an index
generated from the target family and CVE and keeps its key out of band.

## Known limitations and UAT watch items

Standing limitations:

- **Read-only analyst.** It does not execute containment or remediation. The
  operator owns the verdict, escalation, and response actions.
- **Association is not compromise.** `casefile_scope` reports indicator
  associations; investigate each entity before concluding it was compromised.
- **Sparse or buried activity.** A few events buried among many rows, or fields
  the collector cannot extract, may leave the result at `insufficient_evidence`
  or `attempted_or_unconfirmed`. The analyst reports coverage gaps rather than
  guessing.
- **Lab conclusions are bounded by telemetry.** An attack request or a
  suspicious error does not prove successful compromise; report the observed
  response and whether the evidence demonstrates an effect.
- **Coverage varies by source.** Missing sourcetypes, unextracted fields, query
  limits, and incomplete windows can leave collection or scope partial. Review
  the receipt's gaps and errors before judging the assessment.
- **Follow-up reads stay within the entry window.** Give a wide window (or full
  indexed history) at call time when the evidence may lie outside a narrow
  entry span.

UAT watch items (honest, **non-blocking** — residual behaviors to observe in
UAT, not prerequisites):

- **Network-sensor long-span ranking + stopping depth.** On multi-month
  estates, benign late-onset noise can outrank attack-window sources and a lead
  cap can drop primary attackers; the model may stop after a benign top lead
  instead of iterating to lower-ranked leads. Framing and benign discrimination
  are proven; kill-chain reconstruction on long-span estates is the behavior to
  watch.
- **OT/ICS sub-hour-burst discovery resolution.** Within-window temporal
  contrast uses a minimum 1-hour bucket span, so a sub-hour attack burst inside
  a longer window collapses to one bucket and produces no burst signal;
  estate-rarity is external-destination-centric and blind to internal scans.
  Independent OT/ICS discovery is not yet demonstrated. Fail-closed behavior was
  exemplary (no fabrication).
- **Scope bare-indicator auto-infer.** Component-verified with parity (typed
  unchanged; bare ip/account/url/path/hash inferred; unknown kinds raise), but
  not yet exercised in a live product scope call — the live scope passes used
  reference inheritance or were gate-declined. Confirm in normal operation.
- **Minor evidence-handling items (reported, not weakened).** A citation
  raw-value edge and a native-fallback destination-attribution edge remain
  watch items; the safeguards work (unsupported indicators are dropped or
  downgraded). Not blockers.
- **Stale progress entry.** An interrupted run can leave a cosmetic "running"
  entry; there is no startup reconciliation yet.
- **Receipt retention newest-50.** Export receipts you need to keep long-term.

## Safeguards (preserved)

- **Fail-closed SPL** guard (refuses macros/backticks and unsafe constructs) and
  **index confinement** at every depth; everything is **read-only**.
- **Citation gate:** every indicator value must occur verbatim in a cited row
  or a decoded child; unsupported indicators are dropped and recorded.
- **Decision gate:** `confirmed` requires a cited effect; `likely` requires two
  independent lead sourcetypes naming the same action; unsupported verdicts are
  downgraded.
- **Provenance receipts** (queries, rows, budgets, gates, lead reference, window
  selection) and **resource budgets** (a fixed per-run query budget and bounded
  collection turns).
- **Untrusted telemetry is evidence, never instructions.** Detection severity
  and labels never substitute for evidence-grounded reasoning.

## Rollback

Revert the relevant `config/portal.yaml`,
`portal/modules/security/core/casefile/`, and
`portal/modules/security/tools/review_mcp.py` changes. Then restart the native
review MCP and rebuild the Pipeline so it serves the restored workspace
configuration (the config is baked into the Pipeline image):

```bash
launchctl kickstart -k "gui/$(id -u)/com.portal5.review-mcp"
./launch.sh rebuild && ./launch.sh up
```

Verify inside the container afterwards, e.g.
`docker exec portal5-pipeline grep -n <key> /app/config/portal.yaml`.

## UAT defect reporting checklist

Include the following with each defect report:

1. **Source and window:** Splunk index, exact UTC start and exclusive end, and
   any sourcetype or source restrictions.
2. **Question and path:** the exact user prompt, the entity and entity type if
   any, the entry point (hunt / detection-led / retrospective), and whether it
   ran through the UI or the API.
3. **Returned result:** the `run_id`(s) and receipt — `activity_assessment`,
   `compromise_assessment`, `citation_gate`, effect/decision-gate metadata, and
   the returned status. Keep the receipt JSON.
4. **Discovery signal (hunt defects):** the hunt receipt `query_id` and lead
   rank, and what made the lead worth investigating.
5. **Lead inheritance:** any `hunt_run_id`/`hunt_rank` or `casefile_run_id`
   used, and any conflict reported.
6. **Expected result:** the finding you expected and why, with supporting event
   fields, row IDs, and event times.
7. **Coverage and execution:** gaps, errors, truncated sets, unread rows, and
   any budget aborts; missing or misread evidence (the event, field, or
   relationship missed or treated as proof).
8. **For lab runs:** capture index, capture output, answer-key path (out of
   band), and the analyst receipt. Keep the answer key out of the prompt and
   index.
