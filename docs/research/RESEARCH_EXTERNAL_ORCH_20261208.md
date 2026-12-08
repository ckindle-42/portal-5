# External research, first pass — orchestrator, 2026-12-08

Done by the orchestrator itself (web search), before re-reading internal docs. Claims are from abstracts or snippets unless marked verified. Each item: what it is, what is measured, why it matters to us, and whether it is in any of our seven designs.

## Our measurement may be wrong (read first)

1. **BOTS data is contaminated for frontier models.** *Beyond Success Rate* (Kassianik, Nelson, Singer; arXiv 2607.15263) found "substantial model-dependent direct answer recovery on public BOTS v1 from no-tools controls". Models answer BOTS questions from memory. botsv2 and botsv3 also have public write-ups. **Our "7 of 7 key items" on botsv2 may be partly recall, not hunting.** No design checks this. A no-tools control on Qwen4 is cheap and must come first. https://arxiv.org/abs/2607.15263
2. **A correct compliance verdict doesn't mean the model used the rule.** *Verdict Without the Rule* (NLLP 2026; arXiv 2610.12313) removed, swapped or negated the governing rule while holding the case fixed: most correct verdicts did not change. Rule-grounded prompting did not reliably fix it. **Our compliance acceptance cases measure answer correctness, which can hide rule-blindness.** The instrument is a rule-perturbation test (their OCS metric). https://arxiv.org/pdf/2610.12313
3. **Score citations separately from correctness.** The EU AI Act Q&A challenge (arXiv 2611.04546) found that answers can be broadly right while citing the wrong provisions; purpose-built assistants reached about 90%. https://arxiv.org/pdf/2611.04546
4. **There is an open, external threat-hunting harness.** Cisco Sec-ACE (2 Dec 2026): 1,294 challenges and an open-sourced harness. Best threat hunting on Windows telemetry is 64.3%. We could score our hunter against it instead of only on keys we chose. https://blogs.cisco.com/ai/cisco-foundation-ai-sec-ace-measuring-cybersecurity-agents

## Hunt: methods with measured results that we have not tried

| Method | Result | Fit to our constraints | In our designs? |
|---|---|---|---|
| **HESP** (arXiv 2609.33446). A controller, not the model, runs the investigation: a ledger of competing explanations, read-only probes chosen by expected information gain per cost, verdicts accepted only when current evidence supports them, a learned stop rule, and each prediction journaled before its observation | Raised Qwen2.5-7B's verified completion from 0.125 to 1.000 across 7,272 audited episodes and 5 open-weight models (7B–72B); runs entirely on local hardware | Built for local models and on-prem telemetry. Directly addresses our 4 h runs with ~70% thinking | **No.** All seven designs keep the model driving an open loop |
| **AIDA** (arXiv 2610.10608) | Trace analysis: attack alerts are dismissed more often when a search returns no records; same-context self-review has a *negative* net correction. Fix: explicit proposed decision, then challenge in a separate context, stronger evidence required before dismissal, append-only ledger | Matches our challengers. **Contradicts our rule that an empty search can support "ordinary"** | Partly (challengers yes; dismissal asymmetry no) |
| **ANCHOR** (arXiv 2609.36494) | Anomaly detector builds cross-window evidence queues; LLM investigator grounded in a retrieved *deployment context* plus a stateful *case context* with a confidence-gated attack-tracking cache; open-sourced code and labels; reports dollar-level costs | "Know the normal" as retrieved context, not a model judgement | Partly (contrast/normal yes; anomaly-queue-first plus case cache no) |
| **OCR-APT** (arXiv 2510.15188) | GNN subgraph anomaly detection, then LLM story reconstruction validated stage by stage; detection F1 0.96 on DARPA TC3/OpTC/NODLINK | Provenance-shaped data; the pattern is "statistics pick the subgraph, LLM narrates and verifies" | No |
| **LARES** (lateral movement) and the LANL literature | Most graph detectors reach high recall at near-0 precision. A two-stage design cut false positives 14–90×. Evaluation papers warn that LANL holds one simulated intrusion | Warns that a graph or anomaly stage alone floods; the second stage matters | No |
| **CyberTeam** (ICML 2026; arXiv 2509.23571) | Structured modular workflows beat open-ended prompting, most where tasks depend on each other | Argues against a long free-form loop | No |
| **HunterAgent** (arXiv 2605.29269) | Unconstrained LLM agents fabricate causal links that violate OS physics. Uses cost-bounded beam search with schema hard-pruning and an epistemic budget | Constrain the model's links with code-checked physics (time order, parentage) | Partly (path gate) |
| **Beyond Success Rate** (above) | On defensive tasks, disciplined tool use beats raw reasoning budget; high tool volume goes with lower scores | Our 25–45 queries per investigator and long thinking may be hurting | No |

**Reality note on our history.** The November statistical hunt failed at its *sampling floor*: it read 0.1% of botsv2, and 21 of 24 artefacts had zero events in the read slice. That was a failure of reading raw events under a budget, not of statistics as such. ANCHOR, OCR-APT and LARES compute over *all* events. In Splunk the equivalent is index-time aggregates (`tstats`, accelerated data models) over the whole window. I can test that live in minutes.

## Compliance: methods with measured results that we have not tried

| Method | Result | Fit | In our designs? |
|---|---|---|---|
| **Code-as-Auditor** (arXiv 2609.19199) and **Compliance-to-Code** (arXiv 2505.19804, 1,159 clauses as executable Python) | Each provision is formalized once into executable logic that separates applicability, compliance and effect; a generator–verifier loop checks the formalization keeps conditions and exceptions; then it executes over case evidence | NERC CIP is a finite, slowly changing corpus: formalize each requirement once, offline, with analyst review, then *execute* instead of asking a model each time. Fixes "verdict without the rule" by construction | **No** (all designs keep a model judging per question) |
| **RefWalk** (Findings EMNLP 2026; arXiv 2605.29742; code github.com/yeongjoonJu/RefWalk) | Citation-closure retrieval follows cross-document references; per-rule attribution maps each claim to its source; trades recall for citation precision | CIP requirements cross-reference the Glossary and other standards; our store has references | Partly (policy graph exists, unused in chat) |
| **ComplianceNLP** deployment (arXiv 2604.23585) | Four-month parallel deployment: grounding about 97% with no cross-references, down to about 85% with three or more; most errors confuse similar provisions; analyst review required at three or more | Gives a real-world reliability curve and a routing rule | No |
| **Verdict Without the Rule** (above) | Use rule perturbation (remove, swap, negate) as the quality test | Our acceptance set can be perturbed today | No |

## What this changes

1. Measure first: run a no-tools contamination control on the hunt seat, run rule-perturbation on compliance, and adopt or port an external harness (Sec-ACE) so results aren't only on data the models may know.
2. Hunt: the controller-run, hypothesis-ledger approach (HESP and AIDA) is the strongest local-model evidence found, and nothing we built resembles it. Whole-window aggregate statistics (not sampled reads) can feed it candidates.
3. Compliance: formalizing requirements as executable checks, reviewed once, is a different approach from every chat-based design we have.

Open: these come from abstracts and snippets. Next is full-text reading of HESP, AIDA, ANCHOR, Code-as-Auditor and RefWalk (code, data, numbers), plus live reality checks.

## Reality check (live, 18:4xZ)
- Whole-window aggregates are cheap: `tstats count by sourcetype host span=1h` over all of botsv2 2017-08-24 = 8,422,884 events, 5,886 rows, 6.1 s; top-sourcetype summary 0.7 s. The November hunt read ~0.1% of raw events under a budget. Full-window statistics over every event are viable on this Splunk.
