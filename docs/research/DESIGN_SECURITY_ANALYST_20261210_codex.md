# Independent design: a local security analyst

## 1. Problem model

An analyst performs six different jobs, and the product should show the boundary between them:

1. **Discover:** examine the estate without assuming an alert, named host, or attack technique. Produce a ranked set of anomalous entities and time windows, including what parts of the estate were not examined.
2. **Hypothesize:** turn a candidate or operator question into a falsifiable claim with expected evidence, expected counterevidence, a time window, and a list of sources that could answer it. Keep baseline hunts, hypothesis hunts, and detector-led hunts as separate entry modes. PEAK explicitly distinguishes these three hunt styles and requires a hypothesis to be testable ([PEAK](https://www.splunk.com/en_us/blog/security/peak-hypothesis-driven-threat-hunting.html)).
3. **Gather:** run bounded, typed reads against the source that owns each fact. Store each returned row once with its query, source, event time, stable row ID, and coverage status.
4. **Pivot:** follow evidence-bearing relationships such as host→address→sensor flow→account→other host. A pivot is a candidate edge until a returned row proves it; name similarity or model prose alone does not join entities.
5. **Scope:** expand only from evidenced indicators, retain the row IDs for each affected entity and relationship, and expose omitted or failed sweeps. Scope is a graph of supported edges, not a list of guessed neighbors.
6. **Conclude:** choose `malicious`, `benign`, or `insufficient`. Malicious requires positive, grounded evidence of harmful behavior. Benign requires positive evidence for an ordinary explanation and sufficient coverage for the relevant behaviors. Missing or ambiguous telemetry, a failed query, truncation, or exhausted budget yields insufficient. “No hit” is a query result, not a verdict.

Speed and depth genuinely conflict when reading raw events across many sources or widening a lead to additional hosts. They do not conflict when work is repeated: inventory, stable evidence references, typed pivot results, and completed claims should be reused rather than asked for again. The reference run had 442 unique queries; only two repeated exactly, while challenge sessions spent 248 queries and 15,155 model-seconds re-deriving pivots already found by earlier sessions. Empty searches alone consumed 3,043 model-seconds. Those measurements point to duplicated reasoning and weak source selection, not simple SPL deduplication as the main cost ([diagnosis](../findings/DIAG_SECURITY_INVESTIGATION_20261210.md#L37-L83)).

## 2. Architecture

### Ten-line architecture summary

1. One local coordinator owns a run, a hard budget, and a coverage ledger.
2. A full source census records where each source and field is present for the requested window.
3. Cheap deterministic generators examine every in-scope source before model triage.
4. Independent generators produce ranked candidate entities and time windows with their own evidence.
5. Candidate merging deduplicates identical evidence but preserves generator diversity and disagreement.
6. A local model turns only selected candidates into falsifiable hypotheses and proposes typed reads.
7. Deterministic tools execute reads, validate joins, cache results, and attach stable row references.
8. A local model interprets a compact evidence graph and states competing explanations and gaps.
9. Code enforces the three verdict gates; insufficient coverage cannot become benign.
10. A human can confirm, reject, or defer a case; that disposition is versioned and never silently relabeled.

### Components and responsibility

**1. Source catalog and coverage ledger.** Start with a complete per-index/window census of `sourcetype`, `source`, host, event count, time span, and discoverable fields; record census truncation, parser failures, and source freshness. Maintain reviewed source-to-entity maps where possible. Unknown field shapes remain unknown until a sample is checked; do not have an LLM create a mapping that becomes trusted merely because it is syntactically plausible. The current casefile uses static CIM mappings, limits metadata reads to the top 20 sourcetypes and sources, then uses only the top three sourcetypes or two sources in its raw fallback (`portal/modules/security/core/casefile/evidence.py:28-76,1014-1140`). That is too narrow to serve as the evidence boundary for this product.

**2. Discovery layer.** For each source, run bounded aggregate queries over the whole requested window: event volume and distinct entities by time bucket, first-seen values, rare peer behavior, sequence changes, and source-specific cheap rules. Keep signature hits, deviations, peer rarity, and novelty as separate generators; retain each generator’s explanation and coverage. Existing notables code already has separate deviation, misfit, peer-rare, alerts, set-novelty, and similar-to-known generators (`portal/modules/security/core/hunt/notables/scoreboard.py:48-52`); its behavior stage collects inventory and behavior rows with a coverage receipt (`portal/modules/security/core/hunt/notables/run.py:562-624`). Keep those concepts as candidate producers, but require a live multi-window precision/recall review before trusting their rankings.

Run local signature scanning as one discovery channel where its input format fits. The live T036 receipt records Zircolite scanning 170,572 exported BOTSv2 events in 22.1 seconds, with 36 rules matched and 1.03 GB peak RSS; the same receipt says precision was not yet measured (`docs/findings/TRIAL_T036_ZIRCOLITE_20261210.md:61-71`). The wrapper is available for EVTX scanning (`portal/modules/detection/tools/detection_mcp.py:432-497`), while the security detection library provides SPL lookup and local syntax validation (`portal/modules/security/tools/detections_mcp.py:75-162`). Keep the scanner and local rule library as candidate generators, not as a complete hunt or a benignness oracle. A rule miss cannot imply absence of compromise.

**3. Candidate selection.** Rank for analyst attention, not verdict. Use a portfolio cut that retains candidates from multiple source families and generator types, then merge only duplicate evidence. Preserve a lower-ranked sample so a dominant noisy detector cannot monopolize the budget. Do not seed this pass with attack labels, known hostnames, or the expected answer. This follows the evidence that open-ended raw-log hunting and graph-conditioned investigation are different problem shapes: Cyber Defense tests open hunting over unhinted raw Windows logs and reports 3.8% exact malicious-event recall for its best evaluated model ([Cyber Defense Benchmark](https://arxiv.org/abs/2604.19533)); ExCyTIn instead derives questions from expert-created investigation graphs over 57 Sentinel tables, with 7,542 generated questions ([ExCyTIn-Bench](https://proceedings.mlr.press/v306/wu26bd.html)). Neither result estimates this local design’s accuracy.

**4. Shared investigation graph.** Create a graph of typed entities and evidence-bearing relationships. Each edge stores the exact source, query, row IDs, event-time interval, and join fields. Keep raw and normalized forms side by side. The model can request operations such as “read FTP rows for this address in this window” or “look for process and account events on this newly evidenced host”; code validates whether the entity and fields are authorized and known, executes the query, and marks the result complete, partial, empty, or failed. Freeform SPL can remain in an explicitly advanced analyst mode behind the existing constrained search guard, but it is not the default planner API.

Investigation research supports graph-shaped, multi-hop questions as a useful representation, but the benchmark evidence is conditioned on known investigation paths. ExCyTIn does not establish that an agent can discover those paths from scratch ([ExCyTIn-Bench](https://proceedings.mlr.press/v306/wu26bd.html)). KAIROS demonstrates anomaly scoring and attack-footprint reconstruction on whole-system provenance streams, which is a useful pattern for event relationships, not proof that its model transfers to heterogeneous Splunk data ([KAIROS](https://tfjmp.org/publications/2024-sp.pdf)). I would borrow row-backed graph edges and compact path summaries, not require a graph neural network.

**5. Local model roles.** Use one seated local model as the case planner and interpreter. It proposes the next information-seeking typed read, explains why it could distinguish the current hypotheses, and writes the final narrative from the evidence graph. Do not parallelize a team of independent investigators by default. A second local model may act as a skeptic only on final cases where coverage is complete and the result would change an operator decision; its job is to find a contradictory row or unsupported claim, not to repeat the whole search. All model output is an untrusted proposal. No cloud inference, API key, or network lookup is required.

**6. Verdict and operator surface.** Keep hard verdict checks in code: every factual claim must cite returned rows; every pivot must cite its join evidence; coverage is explicit by source and hypothesis; conflicting evidence or missing core sources prevents benign. The current casefile already has the three verdict names, grounded claim gates, positive benign support, and core-model coverage requirements (`portal/modules/security/core/casefile/engine.py:102-133,168-239,330-385`). Keep those gates as the baseline, but expand coverage from six CIM models to the source catalog and require a positive ordinary explanation that addresses the tested hypothesis.

Use the review service for operator disposition, not as a substitute for proactive discovery. It fetches source windows, runs the deterministic review path, applies defense search, and uses recorded verdict anchors only with the recorded benign calibration window (`portal/modules/security/core/review/service.py:141-177`). The review MCP already exposes run, result, verdict, queue, and explain operations (`portal/modules/security/tools/review_mcp.py:64-165`). Keep those human review functions and connect them to the case ledger rather than adding a second disposition store.

**Keep, change, discard.** Keep source-local baselines, separate hypothesis and blind modes, row citations, three verdicts, and human disposition. Change the default investigator from freeform model-directed search to deterministic broad discovery followed by a shared bounded graph investigation. Replace the casefile’s loudest-three raw fallback with census-led source selection and source-specific typed reads. Change the separate scope command into an automatic bounded follow-on for a supported malicious case, because the current casefile report advertises scope separately and its `investigate()` only builds and judges a lead without expanding scope (`portal/modules/security/core/casefile/engine.py:382-405`; `portal/modules/security/core/casefile/cli.py:24-86`). Discard parallel challenge sessions that reopen already answered pivots; preserve an optional human-triggered deep mode. The current challenge code counts supported verdicts through `_counted`, but `_step_tally` tallies entries from the full roster (`portal/modules/security/core/investigator/challenge.py:389-456,517-524`); the new ledger should make the same counted evidence set govern both summaries and verdicts.

Keep ATT&CK as an optional hypothesis vocabulary and source checklist, not as a claim of telemetry coverage. The MITRE MCP maps techniques to data sources and local detections, but its implementation includes a curated event/source map (`portal/modules/security/tools/mitre_mcp.py:460-557`). Keep vulnerability intelligence out of the mandatory evidence path: its MCP client calls NVD, EPSS, KEV, OSV, CISA, and other remote endpoints (`portal/modules/vulnintel/tools/vulnintel_mcp.py:1-8,49-68`), so it violates a no-network default. Operator-requested enrichment may be an optional separate action with returned sources clearly marked as external; it must not change a verdict without local evidence.

## 3. Cost control

The reference was not expensive because it literally repeated the same SPL. Of 442 queries, 440 were unique; 127 empty searches cost 3,043 model-seconds, and 248 challenge queries consumed 15,155 model-seconds while re-deriving earlier pivots (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:48-60,69-83`). The casefile’s 18 searches were comparatively cheap but shallow: the pack did not obtain the host’s first address, omitted raw FTP/TCP evidence and second-host process rows, and displayed command text with a 2,000-character cap (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:146-169`). Therefore the control should reduce model-authored query count without shrinking source coverage.

* **Pay once for inventory:** cache the source catalog and index/window aggregates with a source/config fingerprint. If the window or index changes, invalidate only affected inventory.
* **Keep broad work cheap:** run summary queries and supported rule scans across all in-scope source families; never send a full event stream to the model. Export raw events only for candidates and bounded time ranges.
* **Use the same evidence twice:** investigator, skeptic, and final answer read the same row-ID ledger. A new question must identify what evidence would discriminate the hypotheses; exact and semantically equivalent reads return cached results.
* **Bound the planner:** cap model turns, context bytes, tool reads, row count, and wall time per case; cap total cases and total run cost. Let the operator raise a budget deliberately. Do not spend remaining model calls merely because a challenge roster has slots left.
* **Budget for branches by expected information:** prefer a typed query likely to resolve a central fork (e.g. sensor traffic for a host’s observed address) over another broad count. Stop when more reads cannot change the verdict or after a hard budget boundary.
* **Show incomplete work:** report every unscanned source, failed query, truncated row set, parser error, and exhausted budget. A run can be useful and partial, but partial coverage cannot produce benign.
* **Measure resource cost honestly:** count Splunk query seconds, rows/bytes read, model calls and seconds, prompt/completion tokens, peak unified memory, and wall time by stage. The measured Zircolite run is an existence proof for one day and one input path, not a forecast for all 275M events (`docs/findings/TRIAL_T036_ZIRCOLITE_20261210.md:63-71`).

## 4. Evidence basis

| Design choice | Status | Evidence and limit |
|---|---|---|
| Keep blind baseline, hypothesis-driven, and detector-led modes distinct. | **ESTABLISHED** | PEAK names these three hunt modes and describes testable hypotheses ([PEAK](https://www.splunk.com/en_us/blog/security/peak-hypothesis-driven-threat-hunting.html)). Existing notables generators are separate, but their live accuracy for this task is **HYPOTHESIS** (`portal/modules/security/core/hunt/notables/scoreboard.py:48-52`). |
| Use broad deterministic signals before local-model interpretation. | **ESTABLISHED / HYPOTHESIS** | Cyber Defense reports poor open-ended raw-log recall for its evaluated frontier models; it does not measure the seated local models or this architecture ([Cyber Defense Benchmark](https://arxiv.org/abs/2604.19533)). That supports not relying on unaided LLM search; improvement in local top-k discovery remains a **HYPOTHESIS**. |
| Use one shared, evidence-linked graph and typed pivots. | **ESTABLISHED / HYPOTHESIS** | ExCyTIn and KAIROS publish graph-based investigation or reconstruction patterns ([ExCyTIn-Bench](https://proceedings.mlr.press/v306/wu26bd.html), [KAIROS](https://tfjmp.org/publications/2024-sp.pdf)). Their settings do not prove transfer to this Splunk estate. Typed edge correctness and reduced cost here are **HYPOTHESES**. |
| Reuse the three verdicts and strengthen coverage gates. | **ESTABLISHED** | Current casefile code already requires grounded claims, positive benign support, and core coverage for benign (`portal/modules/security/core/casefile/engine.py:102-133,168-239,330-385`). Extending coverage to a full source census is a design change whose false-benign rate is **HYPOTHESIS** until live evaluation. |
| Keep Zircolite and local SPL as candidate generators only. | **ESTABLISHED / HYPOTHESIS** | The local T036 receipt measured 36 matched rules in 55.5 seconds total and explicitly leaves precision unmeasured (`docs/findings/TRIAL_T036_ZIRCOLITE_20261210.md:61-71`). Using it to rank useful cases without burying quiet data remains a **HYPOTHESIS**. |
| Make remote intelligence optional and outside verdict proof. | **ESTABLISHED** | The current vulnerability-intel service is outbound HTTPS to external services (`portal/modules/vulnintel/tools/vulnintel_mcp.py:1-8,49-68`), while the product constraint prohibits API-key dependencies and cloud inference (`coding_task/generated/DESIGN_SECURITY_ANALYST_20261210.md:18-22,53-58`). |
| Do not add more investigator sessions as the first cost fix. | **ESTABLISHED** | Diagnosis measures 15,155 model-seconds in challenge and identifies pivots already found earlier in the run (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:69-83`). Better results from a shared ledger and one planner remain **HYPOTHESES**. |

## 5. Cheapest decisive validations before build

These are live checks for the orchestrator; I did not run the live system. Save receipts only under this workspace’s `coding_task/scratch/`, and keep labels out of the analyst prompts.

1. **Can the required evidence be reached at all?** On the known BOTSv2 window, use the current read-only Portal/Splunk path for three small reads: host `wrk-btun` to its observed address; that address in `stream:ftp`; and the same address in `stream:tcp`. Include the `source`, `sourcetype`, timestamp, and event identity in every result. Then run current scope from the casefile receipt. Success is source-backed rows for the raw sensor pivots and a scope list whose affected hosts each cite returned rows. Failure is empty/unavailable `stream:*`, an unverified host/address join, or scope omitting identified connected hosts. This is decisive because the diagnosis traces the missing case facts to raw `stream:ftp`/`stream:tcp` and omitted host pivots (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:152-169,195-201`).

2. **Can no-alert discovery surface multiple leads within a bounded cost?** Run the incumbent lead ranker on one held-out known-positive window and one held-out quiet window, before any seed or rule tuning. The exact existing command shape is:

   ```bash
   uv run python -m portal.modules.security.core.casefile hunt --index botsv2 --start <UTC_START> --end <UTC_END>
   ```

   Preserve both JSON outputs in `coding_task/scratch/`. Score incident-level lead recall at fixed top-K, distinct hosts and stages represented, false cases per host-day, query seconds, and wall time. A positive window with no useful lead or a quiet window with a dominant false candidate falsifies the assumption that the current candidate layer is a viable starting point. This `hunt` command is documented as ranking leads without requiring an alert (`portal/modules/security/core/casefile/cli.py:37-48,108-115`).

3. **Do current verdict semantics reject unsupported conclusions?** Using actual held records, inspect one known malicious lead, one known benign activity, and one record with a real telemetry gap through the same evidence-and-decision route. Use the BOTSv2 malicious lead as the initial case, but select the benign and gap examples from the separately held scoring set before starting. Success: malicious claims cite positive event rows; benign has positive ordinary evidence plus required coverage; the gap record is `insufficient`, with missing sources named. Failure: zero results become benign, coverage holes are hidden, or claim references do not resolve. The current casefile already exposes `missing_evidence`, `citation_gate`, and `decision_gate`, so this check is a small live review of gates, not a build (`portal/modules/security/core/casefile/engine.py:330-385`).

Do not build the graph/model layer until (1) proves the raw evidence reachable and (2) gives the candidate layer a nontrivial useful signal. If either fails, the cheapest repair is source or candidate instrumentation, not a larger model or more sessions.

## 6. End-to-end evaluation

Run the full analyst on held-out windows spanning several attack procedures, source mixes, benign services, and at least one real telemetry-gap condition. Freeze source maps, rule sets, candidate ranker, budgets, and model prompts before evaluation. The model receives the same unlabeled index/time window as an analyst would; the scorer alone holds attack labels. Include multiple simultaneous incidents in some windows and quiet controls. Never tune to `wrk-btun` alone.

Report these results by window, by source family, and in aggregate:

* **Proactive discovery:** incident and key-stage recall at top 5/10/25 leads; precision at those cutoffs; unique incident hypotheses found; false cases per host-day; lead rank stability across repeat runs. Score discovery even when the detector arm is empty.
* **Hypothesis quality:** proportion of proposed hypotheses with explicit testable predictions, appropriate source/time coverage, and a disposition supported by rows. Separate confirmed, contradicted, and untestable due to missing telemetry.
* **Evidence and pivots:** precision/recall of evidence edges against held-out ground truth; row citation validity; unsupported claim count; source diversity; query errors and empty results; truncation and censored entity count.
* **Scope:** affected host/user/address/process precision and recall, whether each in-scope node and relation is reachable in the report, and false cross-host joins. Score what is missing as well as what is found.
* **Verdicts:** confusion matrix for malicious and benign, false-benign count/rate called out separately, insufficient/abstain rate, and coverage-conditioned accuracy. A high abstain rate is a usability cost but preferable to mislabeled benign on incomplete telemetry.
* **Operating cost:** total wall time and per-stage wall time, Splunk calls/seconds, rows and bytes, model calls/seconds/tokens, peak unified memory, and whether any source or case hit a hard budget. Plot quality and coverage against budget; do not compare query count alone.

Use the two BOTSv2 reference receipts as a diagnostic comparison only: compare F1–F12 within the same single-host case, not the investigator’s eight estate cases against one casefile lead. The diagnosis itself says these are different jobs (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:7-13,93-108`). The current investigator and casefile already expose different run modes and cost/evidence shapes (`portal/modules/security/tools/review_mcp.py:171-288`; `portal/modules/security/core/casefile/engine.py:389-416`).

## 7. Assessment against criteria

Ratings are design potential, not measured product results. Confidence is low until the pre-build checks and end-to-end evaluation run.

| Criterion | Rating | Assessment |
|---|---:|---|
| Functional capability | 4/5 | The staged design covers blind discovery through disposition, and preserves an explicit path for hypotheses. It depends on source catalogs and parsers covering the actual estate. |
| Reliability | 3/5 | Deterministic gates and one shared evidence ledger limit unsupported conclusions, but source freshness, field mapping, and partial query behavior remain failure points. |
| Accuracy | 2/5 | No live top-k, scope, or three-way verdict quality has been measured for this design or the seated local models. The graph and typed-query approach is promising, not proof. |
| Operating efficiency | 4/5 | Deterministic broad screening should cost less than model-written searches; live scanner speed is encouraging. Full-estate transfer and model latency still need measurement. |
| Maintainability | 3/5 | Typed interfaces, one ledger, and shared gates are tractable. Integrating the existing investigator, casefile, notables, review, detection, and MCP surfaces creates migration and ownership risk. |
| Suitability for local models | 3/5 | Models see compact, cited evidence and make bounded choices rather than scan hundreds of millions of events. Local quality, context needs, and memory fit under real concurrency remain unknown. |

**Integration effort:** medium-high, estimated 4–8 engineer-weeks for source catalog/typed reads, shared evidence ledger and planner, verdict integration, and end-to-end evaluation, excluding new model training. The estimate is a **HYPOTHESIS**; source heterogeneity or required Splunk/Malcolm adapters could move it substantially. It does not outweigh the functional and accuracy evidence.

## 8. Risks and uncertainties

* **Candidate blindness:** a generator portfolio can systematically miss behaviors that do not create its chosen features. Keep source and generator coverage visible; test against multiple attack families and quiet windows.
* **Baseline poisoning and seasonality:** “normal” can include old compromise, and daily/weekly differences can look anomalous. Baselines must be time-aware and never serve alone as benign proof.
* **Telemetry semantics:** a populated CIM model is not equivalent to raw source completeness. The observed casefile packed rows from other sources while missing the sensor streams needed for the attack chain (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:152-169`).
* **Bad joins:** shared IPs, NAT, reused accounts, stale hostnames, and clock skew can create false scope. Every relation needs source-row proof and a relation type with explicit time validity.
* **Model overstatement:** a plausible explanation can exceed rows; decoding, entity linking, and ATT&CK mapping must be reproducible and tied to original values. The diagnosis notes that some reference narrative claims were absent from the returned rows (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:271-271`).
* **Local memory contention:** a second model or many concurrent cases may evict weights or slow the service. Start sequentially; raise concurrency only after recording peak memory and complete run outcomes.
* **Scanner precision:** 36 local Zircolite rule matches are not 36 incidents; the live receipt leaves precision open (`docs/findings/TRIAL_T036_ZIRCOLITE_20261210.md:67-71`).
* **External enrichment drift:** online threat feeds change and may leak queried indicators. Keep them disconnected from default local evidence and label their timestamps and provenance if an operator opts in.
* **Work split:** this is a design only. No product code changed and no live system, Splunk, or lab check was run here. The orchestrator owns the three pre-build live validations and all accuracy claims.
