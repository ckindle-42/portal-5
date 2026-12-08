# Open design — Claude (orchestrator session), 2026-12-08

Same brief as the higher-tier lanes (`coding_task/BRIEF_OPEN_DESIGN_TEMPLATE_20261208.md`). I wrote this before reading any lane's open design. External sources were read in full text where marked (via fetch of the arXiv HTML); others are from abstracts. My earlier research note is `coding_task/RESEARCH_EXTERNAL_ORCH_20261208.md`.

## 1. External evidence that changes the plan

**Security**
- **AIDA** (Tsegai, Kantchelian, Yao, Gao; arXiv 2610.10608; full text partly read).
  - Data and setup: Alert-Bench over **AIT-LDSv2 russellmitchell** (1,247 alerts: 225 attack, 1,022 benign), Wazuh with Suricata, MCP tools.
  - Single-agent failures: four of five baseline approaches dismiss at least 88% of attack alerts when a search returns no records. Same-context self-review breaks more than it fixes (Self-Refine fixed 16 and broke 79; CoVe fixed 25 and broke 132).
  - AIDA's protocol: a Strategist commits a thesis citing the ledger; an Adversary sees only an evidence view; a Judge decides; a non-LLM Executor writes typed ledger entries (successful, empty, failed). Dismissal needs affirmative benign evidence.
  - Results with GPT-4.1: **F1 0.958** (baselines 0.371–0.744), false negatives down from 40.4% to 3.1%, 4.3 tool calls and 12.7 s per alert.
  - Open models on 300 alerts: Llama-8B 0.098, Llama-70B 0.656, GPT-OSS-120B 0.717, Gemma4-31B 0.777, Qwen3.5-9B reported 0.952. The last figure equals the full-AIDA row, so it may be a summary error; verify.
  - Cross-scenario (wardbeck, 337 alerts): F1 0.927. No code release found.
  - **Both datasets are in our Splunk** (`hb_ait_russellmitchell` 25.5M events, `hb_ait_wardbeck` 2.7M). We can reproduce their benchmark on our stack.
- **HESP** (arXiv 2609.33446; full text partly read; code at github.com/lzwhehe/HESP).
  - A controller owns a Bayesian ledger over candidate causes, picks probes by expected information gain per cost from likelihood tables *counted without an LLM*, and accepts a verdict only when posterior ≥ 0.8 with a current supporting observation. Predictions are journaled before observations. The LLM only proposes.
  - Results: Qwen2.5-7B verified completion goes from 0.028 (ReAct) and 0.125 (memory-only) to 1.000. Without the ledger, larger models cite invalid evidence 22–31% of the time and call 25–37% of actionable incidents benign. The controller alone, with no LLM, completes 0.917.
  - Limits: a synthetic sandbox, 24 tasks, candidate causes given in advance (generating hypotheses is out of scope).
- **ANCHOR** (arXiv 2609.36494, abstract): an anomaly detector builds cross-window evidence queues; the LLM investigator is grounded in a retrieved deployment context and keeps a stateful case context. Code and labels are released.
- **OCR-APT, LARES, the LANL literature**: statistics or a graph pick candidates and a second stage restores precision. A first stage alone gives near-zero precision.
- **Measurement**: *Beyond Success Rate* (arXiv 2607.15263) found models recover public BOTS answers with no tools, and that high tool volume goes with lower scores. Cisco **Sec-ACE** offers an open harness with 1,294 challenges; best threat hunting on Windows telemetry is 64.3%.

**Compliance**
- **Code-as-Auditor** (CIKM '26; arXiv 2609.19199; full text partly read).
  - Each provision becomes (applicability, compliance, effect) code plus a checklist of atomic, binary-answerable predicates, made by a generator–verifier loop (GPT-5 at build time).
  - At run time a **Qwen2.5-7B** answers case-specific factual questions per predicate, and an executor walks the provision tree.
  - F1 versus direct prompting with the same 7B: EU AI Act 90.7 vs 46.0, GDPR 61.2 vs 43.5, PIPA 55.3 vs 29.4. Even 0.5B holds 86.0 on the EU AI Act.
  - Limits: the verifier checks form, not legal meaning, and "None" mixes silence with extraction failure. No code release found.
- **Verdict Without the Rule** (NLLP 2026): correct verdicts often don't change when the rule is removed, swapped or negated; rule-grounded prompting doesn't reliably fix it. Rule perturbation is the instrument.
- **RefWalk** (Findings EMNLP 2026, code public): citation-closure retrieval across documents and per-rule attribution, favouring precision.
- **ComplianceNLP** (four-month deployment): grounding about 97% with no cross-references, about 85% with three or more; most errors confuse similar provisions.

## 2. Diagnosis: why we fell short
1. **Wrong unit of work for a local model.** We ask a 35B model to drive open-ended loops: hours of free investigation, or a 19-tool, 55-line-prompt chat turn. External evidence is consistent that local models fail exactly there: wrong probes, no stopping, invalid citations, dismissing on empty results. They succeed when code owns the procedure (HESP, AIDA's Executor and gates, Code-as-Auditor's executor) and the model answers narrow questions.
2. **We measure on data the model may know, and with correctness only.** botsv2 and botsv3 are public with write-ups. Compliance acceptance can't detect rule-blindness.
3. **Hunt candidates came either from a starved statistics stage (0.1% read) or from nothing (bare census).** Whole-window aggregates cost 6 s on our Splunk (measured), so the reason the statistics stage failed was removable.
4. **We never ran the alert-driven mode.** It is the most common SOC mode, and the one with a published external bar on data we hold.
5. **My process**: briefs that set the answer, shallow research accepted, no written objective, no live verification of lane claims.

## 3. Design

### Security: one investigation engine, two front doors
- **Front door A, alert-driven.** The estate's alerts (Suricata, Wazuh, Sysmon detections, anything the estate already raises) are the candidates. This is AIDA's setting.
- **Front door B, hunt.** Whole-window statistics over *every* event (Splunk `tstats` and accelerated aggregates): per source, entity and hour, compared against that entity's own earlier windows and its peers. This produces a ranked candidate queue; signatures and detections add candidates, never verdicts. No sampling floor.
- **The engine: code owns the procedure, the model fills narrow slots.**
  1. For each candidate the model proposes competing explanations, at least one benign and one malicious, as named causes with the rows that would distinguish them.
  2. A non-LLM executor runs **probes from a catalogue** of parameterised native queries (trace an entity, its process tree, its logons, its network peers, before and after windows, what happened next). The model fills parameters; code runs the query and records it as successful, empty or failed.
  3. **Probe choice and stopping are code's job.** Pick the probe that best discriminates between the live explanations, and stop when one explanation is supported by current evidence above a threshold or the budget ends. To start, discrimination uses heuristic tables that are then *counted from labelled build data* (AIT-ADS labels, BOTS keys), the way HESP counts its tables. Proof is always on datasets and windows not used to count them.
  4. **Decision protocol (AIDA).** A committed thesis citing ledger entries; an adversary in a separate context that sees only the evidence; a judge. Dismissal needs affirmative benign evidence, never an empty result alone. Action needs evidence of an effect connected across the cited rows.
  5. **Case context and deployment context (ANCHOR).** Cases link candidates that share entities in time. Analyst decisions become retrieved deployment context (this host does nightly backups; this account is the scanner) for later runs.
- **Keep:** the evidence sources and SPL guard, renderer, replay, `_counted` and the grounding checks, review MCP tools, `core/review/`'s verdict store as the analyst-memory substrate (verify first), `core/hunt/` parsing and identity typing where the catalogue needs them.
- **Replace:** the open-ended model-driven investigate/follow/connect loop with the controller engine, and bare-census bootstrap with front doors A and B.
- **Remove later, after proof:** the `core/hunt/` notables, merge and judge stack, and unused Bully modules.

### Compliance: free conversation on top of formalised requirements
- **Build time, offline, with analyst review:** each NERC CIP requirement and part in the store is formalised into an applicability, compliance and effect structure plus a checklist of atomic, binary-answerable predicates. Each predicate is anchored to its verbatim span, with cross-references resolved by citation closure (Glossary terms, referenced standards, parent requirement lead-ins). A cloud model may generate it, as "cloud builds, local runs"; an analyst approves it; it is stored in the curated store and versioned with the standard (the register is bitemporal).
- **Run time, in conversation:** the local model talks freely, but:
  - *What does X require?* is answered from the approved checklist and its verbatim spans.
  - *Does our procedure meet X?* means the model answers each predicate against the procedure text with a verbatim span (or "not addressed"), and code executes the tree. The answer is rendered from that execution, so completeness and the verdict are code's.
  - *How do X and Y interact?* follows the closure graph.
  - **Gap analysis** is the same execution run over every requirement in scope.
- **Instruments:** rule-perturbation sensitivity, citation scored separately from correctness, and routing to the analyst when an answer depends on three or more cross-references.
- **Keep:** the store, register, `compliance_read` and address resolution, quote grounding, OSCAL export.
- **Replace:** free-prose verdicts with checklist execution.
- **Superseded:** the held `compliance-blended-answer` lane (per-turn obligation decomposition) is replaced by approved formal checklists. Its local verifier may still be useful for spans.

## 4. Verification before building (orchestrator runs these live)
1. **V1 Contamination (hunt seat).** Qwen4 with no tools, asked the botsv2 2017-08-24 and botsv3 key questions (who, what host, what technique). *Kill signal:* it answers key items, so BOTS results are partly recall and we move proof to AIT and other sets plus Sec-ACE.
2. **V2 Alert-triage replication.** On `hb_ait_russellmitchell`, sample about 150 Suricata and Wazuh alerts stratified by AIT-ADS label. Run (a) one plain agent with our tools and (b) a minimal AIDA protocol (thesis, adversary, judge, dismissal rule) as prompts plus code on Qwen4. Measure F1, false negatives and time per alert against the published 0.958. *Pass:* (b) beats (a) clearly and approaches the published band; this decides whether the engine is worth building.
3. **V3 Statistics front door.** Whole-window `tstats` per-entity deviation (versus 08-21 to 08-23) on botsv2 08-24: where do the key entities rank? Run the same on an AIT set. *Pass:* key entities in the top 50 candidates with no model call.
4. **V4 Compliance rule perturbation.** The six CIP-007-6 acceptance questions on the current seat, with the governing requirement text deleted, swapped or negated in the tool result. *Signal:* how often the answer changes; low sensitivity confirms rule-blindness.
5. **V5 Formalisation feasibility.** Formalise CIP-007-6 R2 and CIP-010-4 R1 into checklists (cloud build plus my review), then answer the acceptance questions with the local seat executing them. Compare correctness, verbatim fidelity, time and rule sensitivity with the current chat.

Then build slices, each live-provable in under a day: the alert-door engine on AIT (V2 grown up); the statistics door on botsv2 and AIT; the analyst-memory context; compliance formalisation of the CIP-007 and CIP-010 family, then a gap-analysis run.

## 5. Where I may be wrong
- The HESP and AIDA gains come from a synthetic sandbox and one AIT scenario. On real multi-source hunting, hypotheses aren't given, and the catalogue may not cover them. V2 and V3 test this cheaply.
- Counting likelihood tables from labelled data risks tuning to known datasets; the AIT families and an unseen index must hold it honest.
- Formalisation may not fit vague requirements ("as needed"). V5 shows it on our hardest family.

## V3 first cut (live, 18:46Z)
host x sourcetype daily-count surge vs the same pair on 08-21..23, botsv2 08-24, tstats only, 1.9 s, no model: 284 pairs. Key hosts wrk-btun best rank 42, wrk-klagerf 46. The top is dominated by newly onboarded hosts (maclory-air13s collectd, neptune metrics): new-but-benign telemetry. Crude metric (counts only, no entity fields, no peers), but both key hosts land in the top 50 of 284 with zero model calls. Next: entity-level (IP/user fields via accelerated data models), peer contrast, and onboarding suppression.
