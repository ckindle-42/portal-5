# Prior art: products and expert practice for signature-free hunting with a local model (2026-12-03)

**Lane:** `lane/hunter-prior-art-products`, base `6d52a089d` (`Merge origin/main (Universal Hunt Slice H7)`).
**Area assigned:** products and how expert hunters work — what Bully, Crogl and other autonomous hunting or
AI-analyst products document about their method (patents, technical docs, engineering blogs, talks, customer
write-ups), which run on private/local models, and the human hunting methods behind them; then map each useful
idea onto our code and say what to keep, replace or delete.
**Companion lanes:** two other lanes cover different starting areas and are compared by the orchestrator; this
document does not try to be the whole field.

**Method and its limits.** All external reading was public web pages, public repositories, arXiv PDFs and one
Black Hat deck, opened 2026-12-03 (a full source list with what was actually read is Appendix A). No third-party
service received anything from this repository, our data, host names or file contents; search terms were generic.
I did not run any downloaded code, install anything, or execute a product. Quotes are verbatim from the page or
file named beside them, with the commit SHA where the source is a repository. **A passing product demo is not
evidence**, so every performance number below says who measured it — `independent`, `maker`, `third party`, or
`claim` — the brief's rule, applied without exception. Reading our own code is at
`6d52a089d`; every `file:line` claim in Part 4 was checked at that base.

**The one correction to the brief's premise, up front.** There is no public AI-SOC or hunting product called
**Bully** that I could find, and I looked in four ways (web search, GitHub, the vendor-landscape reports, the
domains). The name resolves to (a) a WPS Wi-Fi auditing tool, (b) a 2026 code-quality hook for Claude Code
(`dynamik-dev/bully`, Apache-2.0), (c) a small IT consultancy, and (d) one LinkedIn CV line referencing a "Bully
AI". **In this repository, "Bully" is our own program**: `portal/modules/security/core/bully/` (90 modules,
35,318 lines at 2026-10-08, `coding_task/BULLY_CROGL_LESSONS_AND_FACTS_20261008.md` §A2), and the doc's "Crogl"
is the name we gave our own sixteen-module hunt loop (§A2, "Crogl / hunt loop (the 'sixteen modules')"). So the
prior-art notes the brief points at are notes about *our* code and *our* lessons, not a vendor's method.
**Crogl, by contrast, is a real company with a real published method and a patent**, and it is covered properly
in Part 2.2. If the operator meant a private/stealth product called Bully, its method is not public and cannot be
assessed; that is a finding, not a gap I can close.

---

## 0. What "our case" is, in the terms this document compares against

A hunter on one Apple M4 Pro (64 GB) with a 17–25 GB 4-bit MoE at 50–100 tok/s, no cloud at run time, ~30
minutes per hunt, over a multi-index Splunk estate with many sourcetypes, starting **from nothing** (no alert, no
IOC, no hypothesis supplied), with ~45 read-only queries, producing a case whose every sentence is checkable
against rows. Never signatures, IOC lists, detection rules, hand-written attack shapes or a rule engine.

Two distinctions decide most of the comparisons below:

1. **From an alert / advisory vs from nothing.** Most "AI SOC" products are alert-triage products. They receive
   an alert (or a threat-intel advisory) and investigate *that*. A hunt that starts with no hint is a different
   problem: the system must choose where to look. Section 1 marks every entry on this axis, because a product
   that only triages cannot be our base even when its reasoning is excellent.
2. **Where the model runs.** "Local" in marketing often means "in your tenant" (a cloud VPC), not "on your
   machine". Section 1 marks this too: air-gapped-capable and BYO-model are the only forms that satisfy the
   brief's no-cloud-at-run-time limit.

---

## 1. The field

Legend for **Starts from**: `alert` = needs a detection/alert; `advisory` = needs a threat-intel report or IOC;
`hunt` = can be given a hypothesis; `nothing` = can be pointed at an estate with no hint; `stream` = scores
telemetry continuously. **Evidence** = the strongest thing published, and who measured it. **Licence** is the
code licence where code exists; "none/public docs" means closed product.

### 1.1 Products with a documented method

| # | Name | Link (opened 2026-12-03) | Last activity | Licence | What it really does | Tested on / evidence | Starts from | Local / private |
|---|---|---|---|---|---|---|---|---|
| P1 | **Crogl** | https://www.crogl.com/product · /use-cases/threat-hunting · /resources/blog/crogl-skills-soc-institutional-knowledge · patent press https://www.crogl.com/resources/press/patent-us12277177b1 | company 2025-03; free download 2026-07; docs 2026-11 | none (closed); patent **US12277177B1** | Compound AI SOC: semantic knowledge graph over non-normalised sources, agentic orchestration, native query per source, skills as `SKILL.md` dirs, documented clean hunts; hunts start from alerts or from intel advisories | No public benchmark, no customer case with numbers. Patent granted 2025-11-05. **Claim** only | alert / advisory | **Yes** — on-prem, private cloud, **air-gapped**, BYO model ("your AI policy, your models") |
| P2 | **Dropzone AI** | https://www.dropzone.ai/security-privacy-trust · /insights/blog/teaching-ai-soc-agents-to-investigate-a-use-case-in-action · /insights/blog/when-ai-gets-it-wrong-the-critical-importance-of-context-engineering | 2026 | none (closed) | Multi-agent alert investigation on the **OSCAR** loop (Obtain, Strategize, Collect, Analyze, Report); explicit malicious+benign hypotheses; context memory of environment facts; schema learned per SIEM | No published benchmark; vendor says 100+ orgs, SOC 2 Type II. **Claim** | alert | No — dedicated AWS tenant; LLM-as-a-service (Anthropic, Azure OpenAI, Perplexity) |
| P3 | **Prophet Security** | https://www.prophetsecurity.ai/blog/prophet-security-raises-30-million-series-a-led-by-accel · third-party: https://underdefense.com/blog/best-ai-soc-providers/ · https://securityboulevard.com/2026/07/the-12-best-agentic-soc-platforms-in-2026-architectures-autonomy-levels-and-a-full-comparison/ | 2026 | none (closed) | Agentic triage + investigation on the customer's SIEM/EDR/IdP; "plans the questions an experienced analyst would ask" and documents each query; separate Threat Hunter and Detection Advisor | Vendor-stated 10x MTTR, 96% FP reduction (**claim**); third-party review: few independent reviews | alert | Not stated; SaaS |
| P4 | **Intezer** | https://intezer.com/ (vendor pages) · third-party: underdefense comparison above | 2026 | none (closed) | Autonomous SOC: alert triage/investigation with code-reuse ("genetic") malware analysis as its differentiator | Vendor claims; no independent hunting benchmark found | alert | Not found; SaaS |
| P5 | **Elastic Attack Discovery + AlertZero FP/TP** | https://www.elastic.co/docs/solutions/security/ai/attack-discovery · source: `elastic/kibana` `x-pack/solutions/security/plugins/elastic_assistant/server/lib/prompt/prompts.ts` @`40f869b2b4b4` · `src/platform/packages/shared/kbn-workflows/managed/definitions/alertzero/attack_discovery_fp_tp_analysis.yaml` @`e14e12a3d12d` | prompts 2026-10-19; workflow 2026-11-30 | Elastic License 2.0 / AGPL-3.0 / SSPL (tri-licensed, source-available) | Groups **existing alerts** into attack chains with an LLM, then a second, tool-less agent re-judges each chain against entity store + raw events and can only clear it on an affirmative contradiction; deterministic claim-ID check | Prompt-level detail public; an FP/TP eval config exists in-tree (`evals_attack_discovery_fp_tp`); **no published accuracy numbers** found | alert | Runs on any OpenAI-compatible connector, so local is technically possible; Elastic's model performance matrix is frontier-only — local is unevidenced |
| P6 | **Microsoft Security Copilot — Threat Hunting Assistant** | https://learn.microsoft.com/en-us/defender-xdr/advanced-hunting-security-copilot-threat-hunting-assistant · agents card https://learn.microsoft.com/en-us/copilot/security/security-copilot-application-card-agents | 2026-03 | none (closed) | Conversational hunt over Defender/Sentinel: **reads table schemas before writing a query**, keeps session context, explains the logic behind the query, produces observations and follow-up questions; agents have YAML manifests, memory, permissions, node-map traces | No published hunt accuracy; docs describe capability only | hunt (analyst question) | No — Microsoft cloud |
| P7 | **Google Sec-Gemini (Timesketch log reasoning)** | https://github.com/google/sec-gemini (Apache-2.0, SDK only) · docs https://docs.secgemini.google/docs/dfir-howto/ · deck: https://elie.net/static/files/autonomous-timeline-analysis-and-threat-hunting-an-ai-agent-for-timesketch/autonomous-timeline-analysis-and-threat-hunting-an-ai-agent-for-timesketch-blackhat-slides.pdf | repo 672★, 2026; deck BH USA 2025-08 | Apache-2.0 (client); hosted model | Agent builds and maintains an **exploration graph** as its memory (investigative direction → fetch → observation → finding); LLM only ever sees a small fetched subset; **blind** ("not-hinted") investigation is an explicit mode | **Internal eval, numbers disclosed:** 100 compromised VMs, 14 log types, 4.1 M records; not-hinted recall 47% critical / 42% important / 21% supplemental, precision **11%**; hinted 53/40/25, precision 12%; <$3/case; CTF 50% of critical indicators with no scenario | **nothing** (not-hinted) or alert | No — GCP-hosted |
| P8 | **Huntbase (Scout)** | https://docs.huntbase.io/docs/ · /docs/autonomy/ · /docs/autonomy/scout-activity/ | 2026 | none (closed) | Autonomous hunting practice: **ranked hunt list** scored on freshness × exposure × coverage gap × signal strength; explicit skip reasons; daily budgets (defaults 5/day, 2/check, ≥0.5); Shadow mode; "Found" only when checks' verdict is Affected; re-hunt verifies the fix | Docs are unusually specific; no accuracy numbers published | advisory / coverage gap / alert / request | No — SaaS; queries connected sources |
| P9 | **DeepTempo LogLM** | https://www.deeptempo.ai/loglm · /blogs/understanding-loglm-the-deep-learning-foundation-model-built-for-threat-detection · open harness https://github.com/DeepTempo/socbench (Apache-2.0) | 2026-11 | none for the model; harness Apache-2.0 | Encoder-only foundation model over behavioural sequences + classifier heads; continuous scoring, **no chain reconstruction**; zero-shot, on-prem | **Maker:** 99.3% malicious recall / 0.08% FPR in Deutsche Telekom Phase II (**claim**); SOCBench detection 0.95 F1 vs best LLM 0.93 (**self-published**, harness open) | stream | **Yes** — on-prem/air-gapped, "there is no hosted tier" |
| P10 | **Simbian AI** | https://arxiv.org/abs/2604.19533 (the Cyber Defense Benchmark is authored by Simbian researchers) · https://securityboulevard.com/2026/07/the-12-best-agentic-soc-platforms-in-2026-architectures-autonomy-levels-and-a-full-comparison/ | 2026 | none (closed) | "Zero-playbook" alert triage; also published the closest public hunt benchmark (B1 below) | See B1 | alert | Not found |
| P11 | **SentinelOne Purple AI** | https://investors.sentinelone.com/press-releases/news-details/2026/SentinelOne-Opens-Purple-AI-Agentic-Investigation-to-All-Customers-Bringing-Frontier-AI-Directly-Into-the-SOC/default.aspx | 2026-06 | none (closed) | "Zero-click" autonomously initiated investigations on platform telemetry; full evidence chain per verdict | Vendor press release only | alert | No; platform |
| P12 | **Datadog Bits Security Analyst** | https://www.datadoghq.com/blog/bits-ai-security-analyst/ | 2025-06 | none (closed) | Investigates Cloud SIEM signals, plans ATT&CK-based steps, pivots IOCs, returns Benign/Suspicious; "rigorously tested against historical datasets" (no numbers) | **Claim**; no numbers | alert | No |
| P13 | **Command Zero / SenseOn Resolve / Storehouse / Sumo Logic SOC Analyst Agent** | https://www.commandzero.ai/ · https://docs.senseon.io/en/latest/product_features/resolve/ · https://docs.storehousesecurity.com/features/agents/ · https://www.sumologic.com/help/docs/cse/get-started-with-cloud-siem/soc-analyst-agent/ | 2026 | none (closed) | Same shape: alert → plan → read-only evidence → verdict + proposed action; Storehouse and Sumo publish the most explicit plan/hypothesis wording | Docs only; no numbers | alert | No |
| P14 | **Panther AI SOC Agent / 7AI / Exaforce** | https://panther.com/product/ai-soc-agent · https://www.exaforce.com/blogs/reimagining-the-soc-humans-ai-bots-better-faster-cheaper-security-operations | 2026 | none (closed) | Scheduled hunts/prompts over a data lake (Panther); multi-model semantic+behavioural+LLM engine (Exaforce) | Vendor claims; no reproducible evidence | alert / scheduled prompt | No |

### 1.2 Open source that is close enough to read, fork or adopt

| # | Name | Link (opened 2026-12-03) | Activity | Licence | What it really does | Evidence | Starts from | Local |
|---|---|---|---|---|---|---|---|---|
| O1 | **Vigil SOC** | https://github.com/Vigil-SOC/vigil · `core/workflows/definitions/threat-hunt/WORKFLOW.md` @`7449f43edfa1` · `services/agent/plugins/investigate/plugin.yaml` @`057513298693` · `services/agent/eval/REPORT.md` | 470★, commit 2026-12-03 | **Apache-2.0** | Full agentic SOC: Markdown workflows, specialist agents with YAML manifests, MCP tools, **hypothesis hunt loop with a mandatory benign account and an independent critic**, citations + grounding guard, append-only ledger, verdict memory with anti-suppression rules | Eval on **30 synthetic cases**, 3 reps, Claude Haiku 5.5: 0/60 attacks closed benign, 50/60 caught, 2/30 false alarms on benign, F1 89%, $0.0074/case, 72 s/case, 7 model + 13.6 tool calls. Authors say it measures direction, not rates | hunt (refuses a hunt without a hypothesis) / alert | **Yes** — Ollama supported; eval used a cloud model |
| O2 | **AiSOC** | https://github.com/beenuar/AiSOC | 8,886★, pushed 2026-12-03 | **AGPL-3.0** | Self-hosted SIEM/SOAR/AI SOC: 3,026 executable detection rules, entity risk, agent investigation with a replayable ledger; "a hypothesis becomes a hunt… model fills a closed schema, every value is parameter-bound" | `make smoke` 10/10 stages (self); no hunting accuracy | alert / rule | Yes — bundled ~2 GB local model, no API keys |
| O3 | **Agentic Threat Hunting Framework (ATHF)** | https://github.com/Nebulock-Inc/agentic-threat-hunting-framework | 431★, 2026-12-01 | MIT | Methodology + memory layer: LOCK (Learn→Observe→Check→Keep), persistent hunt repository, GATES promotion validation; model-agnostic | Docs/templates, no measured results | hunt | Any |
| O4 | **SecurityClaw** | https://github.com/SecurityClaw/SecurityClaw | 281★, 2026-10-19 | MIT | Skill-based SOC agent over OpenSearch/Elasticsearch; RAG behavioural memory; LLM anomaly validation | No published eval | stream/alert | Yes (Ollama-class) |
| O5 | **FunnyWolf/agentic-soc-platform** | https://github.com/FunnyWolf/agentic-soc-platform | 1,241★, 2026-09-29 | none declared | Agent-centric SOC platform (triage/investigation/enrichment/knowledge) | No published eval | alert | Self-host |
| O6 | **ApexHunter** | https://github.com/bogdanticu88/ApexHunter | 9★, 2026-03 | MIT | YAML playbook executor over EVTX/CSV/JSON/Parquet with local Ollama + DuckDB | No eval | playbook | **Yes** (Ollama, offline) |
| O7 | **NullShift** | https://github.com/hegazi-sec/nullshift | 2026 | (repo) | L1 SOC assistant: playbook + IOC enrichment; autonomous triage/investigator/reporter agents (Pro) | No eval | alert | Ollama option |
| O8 | **NeuroPurple** | https://github.com/JoasASantos/NeuroPurple | 2026-08 | (repo) | Defensive engine incl. hypothesis→query→pivot hunt with cited verdict; reuses an offensive engine as ground-truth generator | No eval | alert / seed | Local models |
| O9 | **hunt-md / SOCBench / Ares** | https://github.com/huntbase-io/hunt-md (MIT, 42★) · https://github.com/DeepTempo/socbench (Apache-2.0, 71★) · https://github.com/crogl/ares (MIT fork of dreadnode/ares) | 2026-11/12 | MIT / Apache-2.0 | A plain-text hunt format; an open AI-SOC benchmark (detection live, **threat hunting on the roadmap**); red-vs-blue agent evaluation on live infrastructure | SOCBench detection leaderboard exists; no hunting benchmark yet | — | — |

### 1.3 Papers and benchmarks that test the actual task

| # | Name | Link | Date | What it measures | Numbers that matter |
|---|---|---|---|---|---|
| B1 | **Cyber Defense Benchmark (CDB)** | https://arxiv.org/abs/2604.19533 (v3) · PDF body read | 2026-04-21, rev. 04-23 | An agent gets an in-memory SQLite of **75 k–135 k raw Windows events, no hint**, 505 columns, **10 rows per query**, **50 queries**, must submit exact timestamps. 106 OTRF procedures, 26 campaigns, 859 runs | Best model (Claude Opus 4.6) coverage 0.55; **3.8% of malicious events flagged** (v3 abstract); no run completes a hunt; passing bar ≥50% recall per ATT&CK tactic — **no model passes** (abstract: 5/13 tactics; the PDF conclusion still prints 7/13 — the paper is internally inconsistent on this one number). Near-zero on Credential Access and Initial Access. Dominant strategy is breadth-first keyword scanning. Cost ≈ $1,672 for 859 runs | 
| B2 | **AuditBench** | https://arxiv.org/abs/2606.10281 | 2026-06-09 | 50+ Linux/Windows audit-log scenarios, benign+malicious; triage, persistence, lateral movement, exfiltration; 5 frontier models | **FP-heavy**: e.g. classification FPR 0–85.7% depending on model and representation; 350 unique FPs, only 1–2 models each; of 19 FPs made by ≥4 models, **18/19 leaned on object names and 17/19 on event sequence**; errors barely overlap across models |
| B3 | **ExCyTIn-Bench** | https://proceedings.mlr.press/v306/wu26bd.html | 2026 | 57 Sentinel log tables, 7,542 questions derived from investigation graphs over a controlled Azure tenant | Best reward **0.606** — the multi-hop join task is unsolved |
| B4 | **CyberSOCEval** | arXiv:2509.20166 (cited in B1's references) | 2025-09 | Malware analysis and threat-intel reasoning | Not hunting; useful as the "curated knowledge ≠ hunting" control |
| B5 | **SIR-Bench** | arXiv:2604.12040 (cited in B1) | 2026 | Investigation depth in incident-response agents | Read via B1's reference list only (see UNPROVEN) |
| B6 | **Sec-ACE (Cisco)** | https://blogs.cisco.com/ai/cisco-foundation-ai-sec-ace-measuring-cybersecurity-agents | 2026-12-02 | 37 scenarios / 325 scored questions: hunting in Windows/AD, APT29, Golden SAML, Log4Shell | Benchmark announced 2026-12-02; results not read (see UNPROVEN) |
| B7 | **SOCBench (DeepTempo)** | https://github.com/DeepTempo/socbench · https://socbench.org/detection/ | 2026-11-30 | Detection over NetFlow with personas and a strict JSON contract; 1,205 units, 7 systems | LogLM 0.95 F1 (self-published), Claude Opus 4.7 0.93; **threat hunting is roadmap, not live** |

**What the field looks like, in one paragraph.** Every commercial "AI SOC" *investigator* I found starts from an
alert or an advisory; the one commercial product that watches continuously (DeepTempo) is a detector, not an
investigator. None advertises a hunt from nothing, and none publishes an independent accuracy number. The only
public evidence that an agent can be pointed at raw telemetry with no hint is Google's Timesketch experiment
(47% critical-indicator recall, 11% precision, frontier model, cloud) and the Cyber Defense Benchmark (best
frontier model 3.8% flag recall under a 50-query budget) — and both say the task is not solved. Meanwhile the
open-source projects closest to our architecture (Vigil, AiSOC) are alert/case systems — Vigil's evaluation ran on
a frontier model, AiSOC ships a small local one but is rule-first; the one with a real evaluation (Vigil) shows a
competent reasoning loop can avoid the catastrophic error we saw (0/60 attacks closed benign) at the cost of holding
many benign cases (11/30 dragged to review after the prompt change; 23/30 before it). That is the
most useful single fact in this document for our design: **a guarded loop buys safety, and pays for it in the
benign-day workload — which is exactly the metric our product has never had.**

---

## 2. The deep reads — the actual prompts, tools and loops

Eight sources were opened in full rather than skimmed: Elastic's Attack Discovery and FP/TP prompts (source), Vigil's
hunt workflow, investigate plugin and eval report (source), Google's Timesketch deck (slides), the Cyber Defense
Benchmark (PDF), Crogl's published method pages and patent release, and Dropzone's two engineering posts plus its
trust page. Huntbase's autonomy docs and Microsoft's Threat Hunting Assistant docs are quoted where they define a
mechanism. For each: what is genuinely documented, what is only marketing, and the licence consequence for us.

### 2.1 Elastic Attack Discovery, and AlertZero's FP/TP re-judge — the best public claim-checking design

**Files (opened 2026-12-03):**
`x-pack/solutions/security/plugins/elastic_assistant/server/lib/prompt/prompts.ts` @`40f869b2b4b4` (last touched
2026-10-19); `src/platform/packages/shared/kbn-workflows/managed/definitions/alertzero/attack_discovery_fp_tp_analysis.yaml`
@`e14e12a3d12d` (2026-11-30). Both are in `elastic/kibana`, tri-licensed **Elastic License 2.0 / AGPL-3.0 / SSPL**.
**Licence consequence: adapt the ideas; do not lift the files.** ELv2 permits use and modification but not offering
the software as a managed service, and the two copyleft options carry obligations; in any case the prompt text is
creative expression and the YAML is a plugin-specific workflow. Re-express the mechanism, do not copy it.

**What it really does.** Two stages, and the split is the point:

1. **Generate** (`ATTACK_DISCOVERY_DEFAULT`): an LLM receives *existing alerts* (anonymised against a field
   allowlist) and is asked to group them into attack chains. The prompt is explicit that this is correlation of
   alerts, not detection from raw events:

   > "As a world-class cyber security analyst, your task is to analyze a set of security events and accurately
   > identify distinct, comprehensive attack chains."

   and it carries a hard-coded benign prior:

   > "**Most alerts are false positives, even if they look alarming or anomalous at first glance.** Exclude alerts
   > or attacks that are likely false positives. For example, legitimate enterprise management tools (SCCM/CCM,
   > Group Policy, etc.) often trigger security alerts during normal operations. Also, Security software (especially
   > DLP), Digital Rights Management packers/protectors, and video game anti-cheats often leverage evasive
   > techniques that may look like malware."

   It also forbids the exact failure mode our own pipeline has ("a bucket of odd things on one host"):

   > "Attack chains must consist of alerts from more than one rule. A single alert, or multiple alerts of the same
   > rule or behavior, should never generate an attack chain."
   > "Do not group alerts solely because they occur on the same host in a short timeframe. They must demonstrate a
   > direct correlation. For example, a malware alert triggers on one process, then a child of this process accesses
   > credentials."

   A second **refine** prompt then removes chains judged likely false positives, and repeats the "more than one
   rule" rule. This is a two-pass generate→critic loop inside one feature.

2. **Re-judge** (`attack_discovery_fp_tp_analysis.yaml`): for every persisted discovery, a *second* agent with
   **no tools at all** re-reads the discovery, its cited alerts, the entity store and raw endpoint events ±2 h, and
   answers one question:

   > "You judge ONE persisted Attack Discovery as a chain: do the world facts around its cited alerts support the
   > attack story it tells? You do not generate a discovery, judge individual detection rules, or confirm
   > compromise. You have no tools; use only the evidence below."
   > "Verdicts: true_positive … false_positive: the world affirmatively refutes the story. inconclusive: you cannot
   > decide from the evidence."
   > "**Missing telemetry is never a false_positive; only an affirmative contradiction is.** The discovery's own
   > markdown is a claim to test, not evidence."

   It runs **four named checks with a status and a result** — `alert_linkage`, `entity_role`, `process_parent`,
   `network_destination` — then applies decision rules in precedence order (inconclusive first; false_positive only
   when a world check contradicts, none supports, and both sources have hits; true_positive only when
   process_parent or network_destination supports and nothing contradicts).

   The claim discipline is programmatic, not requested politely:
   - `claims.world` must cite an `entity.id` or a raw-event `_id` from the hits; `claims.alert_link` must cite at
     least two cited alerts sharing a named field.
   - `check_claim_grounding` walks every claim; if any cited id is not in the returned hits, the verdict is
     **downgraded to inconclusive**: *"A cited world-check id is not in the evidence, so this cannot be classified."*
   - `block_truncated_clear` says truncated evidence cannot clear an attack: a false_positive becomes inconclusive
     when more entities/events matched than were shown. Truncation never blocks an escalation.
   - The workflow version is the prompt version, and the output carries `coverage.alerts.seen/total` and
     `entities/events.truncated`, so a verdict traces to the prompt that produced it and to what it did not see.

**What is documented vs marketing.** Documented: the prompts, the check names, the decision rules, the grounding
downgrade, the truncation rule, the eval suite's existence. Not documented: any accuracy, FP rate, or cost. I found
no published number for Attack Discovery's precision/recall. The Elastic docs say it "requires at least one
configured LLM connector" and recommend their frontier model performance matrix; local models are possible through
an OpenAI-compatible connector but are not benchmarked by Elastic.

**Why it matters to us.** This is the closest production analogue of the claim-checking piece of our design
(`HUNTER_DESIGN_20261202.md` §2.3, "every claim in the verdict must cite a check id whose outcome is hit"), and it
adds three ideas ours does not have:

1. **A second tool-less agent as the judge**, which removes the "the model that found the story also grades it"
   bias. Our judge currently sees a bucket and answers one word (`judge_notables.py:44-56`, `:169`).
2. **"Missing telemetry is never a false positive"** as a hard verdict rule, matched to our `not_observable`
   outcome. Our pipeline drops uninteresting reads rather than recording the absence (design §1.3).
3. **Deterministic downgrade on an ungrounded citation and on truncation.** Our pipeline's `_lead` shows one
   `why` string and two evidence lines (`product_jobs.py:1039-1162`); nothing checks that a sentence's cited row
   exists.

### 2.2 Crogl — the method is real and published; the evidence is not

**Sources (opened 2026-12-03):** product page https://www.crogl.com/product; hunting page
https://www.crogl.com/use-cases/threat-hunting; why-Crogl https://www.crogl.com/why-crogl; skills post
https://www.crogl.com/resources/blog/crogl-skills-soc-institutional-knowledge (2026-06-23); "Proactive threat
hunting: from hypothesis to closure" https://www.crogl.com/resources/blog/proactive-threat-hunting-guide
(2026-11-06); patent release https://www.crogl.com/resources/press/patent-us12277177b1 (2025-11-05) and the
patent's own summary page; Microsoft Marketplace listing; Series A release (2025-03-06); podcast transcript
(2026, Security Unfiltered / ITSPmagazine).

**What is documented.**

- **The architecture is a compound AI system**, not one model: a semantic **knowledge graph** of the customer's
  environment (users, assets, behaviours, relationships, history), an orchestration layer that plans and executes,
  LLM(s) for reasoning and writing, and a tool layer that queries each source **in its native format**. The
  knowledge graph is where field meanings live: "One source calls a field `src_IP`. Another calls it `source_IP`.
  A third dropped it into a nested JSON object three years ago. The graph holds the mapping" (Security Unfiltered
  write-up, 2026-05-16).
- **The patent (US12277177B1, granted 2025-11-05)** is described by the company as covering "builds and maintains a
  dynamic contextual model of each customer's environment… enabling the AI agents to reason about novel threats that
  no playbook anticipated" and "analyze, traverse, and understand security-critical data from multiple sources
  without requiring normalization". **I did not read the claims** (only the release and a summary page), so treat the
  scope as the company's description, not counsel's. It is still an **IP warning for us**: a persistent semantic
  knowledge graph over non-normalised security sources, used to resolve entities and answer investigations, is what
  the description covers. We can use the weaker, older idea of an **estate map built from the data at hand per run**
  (our design §2.2's `resolve`/`value_class`, and what every hunter does by hand) without building that product.
- **Skills are `SKILL.md` directories**: "A Skill is a plain directory built around a `SKILL.md` file that spells
  out its name, when to trigger it, and what to do. A large skill library will not weigh down the agent's context
  because only that name and description load until the skill is invoked." That is the same context-economy trick
  as Claude Code skills, and it is a direct answer to our "long context kept usable" question.
- **Hunts start from an advisory**: the threat-hunt skill accepts a CISA advisory URL/ID, a threat-actor name, a
  CVE, or a local PDF (air-gapped), extracts hashes/IPs/domains/filenames and ATT&CK techniques, and then runs
  federated queries per source. A clean hunt is documented to the same standard as a compromised one: "what was
  searched, what was found, what the determination was".
- **Deployment:** on-prem, private cloud, **air-gapped**, model-agnostic ("your AI policy, your models"; frontier,
  self-hosted, or enterprise LLM services). This is the strongest privacy/local story in the product set.

**What is only marketing.** No public benchmark, no customer case with numbers, no FP rate, no cost per
investigation. The claim "no schema mapping required" is a design statement, not a measurement. The patent is a
grant, not a validation. The "knowledge graph" is unobservable from outside; nothing published shows it resolving a
hard cross-source identity on real data.

**What it means for us.** Crogl's *product shape* (graph + native query + skills + documented clean hunts + air-gap)
is the closest to what the operator asked for, and its **weakness is the same as every other product's**: it starts
from an alert or an advisory. For our cold start it contributes three borrowable ideas and one warning:

1. **Field-meaning resolution learned from the data** (not a hand-written schema map) — matches our `value_class`
   and estate-map primitives, and gives a vocabulary for describing them.
2. **Skills loaded by name/description on demand** — a cheaper way to carry hunting procedure than a long system
   prompt; fits our 8 k seat.
3. **A clean hunt is a first-class deliverable** — the audit record of what was *not* found is the product, not a
   by-product. Our pipeline currently keeps coverage receipts (`censored`, `unavailable:*`) but the case view throws
   them away (design §1.3, "dead ends kept as case content" is listed as missing).
4. **Warning:** the patent. Keep our estate map per-run and derived from the estate; do not market or implement a
   persistent cross-customer semantic graph of non-normalised sources.

**Licence consequence: neither copy nor reimplement the patented mechanism; adapt the ideas only.** The product is
closed and the patent is a grant, so the safe use is the vocabulary (field meanings, skills-on-demand, clean-hunt
record), not the architecture.

### 2.3 Vigil SOC — the only open-source agentic SOC with a published evaluation

**Files (opened 2026-12-03, Apache-2.0):**
`core/workflows/definitions/threat-hunt/WORKFLOW.md` @`7449f43edfa1`;
`services/agent/plugins/investigate/plugin.yaml` @`057513298693` (committed 2026-12-03);
`core/agents/prompts.py` @`3f4e8cddd727`; `services/agent/eval/REPORT.md` (13–14 Oct 2026).
**Licence consequence: Apache-2.0 — we may copy code with attribution.** The question is whether we *should* (Part 5).

**The hunt loop, in its own words.** The workflow file is a hypothesis loop, not a phase chain, and it says why:

> "The hypothesis loop, not a phase chain: the lead decides what to test next from what the evidence has done to
> each belief, and a phase order cannot express that."
> "Deliberately empty. What a hunt is out to test is a claim about one estate at one moment, and a shipped default
> is a claim about neither… So the caller states the hypothesis, and the run is refused without one. **The benign
> account needs no stating: the controller seeds it as the base rate on every hunt, because it is the claim to beat
> rather than an objection to raise.**"

That is a sharper statement of our design's "ordinary explanations are tested as hard as malicious ones" than our
own design has, and it names the mechanism: the benign account is seeded by the controller, not left to the model to
remember. It also separates the two endings our product conflates:

> "Every hypothesis ends as proven, disproven or inconclusive. Inconclusive is a legitimate ending and must be
> reported as itself: **distinguish 'we looked and it was not there' from 'we could not look'** — they read
> identically in a report that does not separate them, and only one of them clears the hypothesis."

**The investigate plugin** (one analyst on one case) is the best public single-agent prompt I read for our
judgement problem. Verbatim, with the parts that matter:

> "A search that returns nothing is a gap, not an answer: the tool saw nothing in the window it searched. Name
> every gap in your answer, or a case closed over a gap reads exactly like one closed over an answer."
> "**The detector's verdict, score or severity is why the case exists, not evidence.** Nor is a finding's triage: an
> earlier single model call that saw that finding alone. Use it as a lead, check what it says against the evidence,
> then cite that."
> "A malicious answer is held to the same standard from the other side. Before you give one, put the most likely
> benign explanation that fits this activity on the record and test it: for scanning, probing or repeated logins
> that is an authorised scanner, vulnerability-management or asset-discovery tool, or a sanctioned test. A scanner's
> own probes do not rule it out… **What rules it out is activity that succeeds or carries on** (a login that works,
> an exploit check the target answers as a compromised host would, data moved, the source reaching on into other
> hosts afterwards) or a record that the source is not a scanner. When the case holds more than one finding, read
> across them, not only the one that opened it. **When nothing rules the benign explanation out, answer suspicious
> and say what would settle it.**"

Its output schema is a contract, not prose: `disposition ∈ {malicious, suspicious, benign, false_positive,
blocked_attempt, inconclusive, needs_review}`, `confidence ∈ {low, medium, high}`, `citations` as result refs,
`gaps`, `next_steps`, `proposed_actions` (required, empty allowed). A dismissal "must stand on a cited result the
record links to a hypothesis". `min_results: 4` forces a run with too few estate results and turns left to keep
going or confirm it is done.

**Memory, and the rule that makes it safe** (`core/agents/prompts.py`, the `_MEMORY_BLOCK`):

> "What comes back is what earlier runs concluded from the evidence they had, not a standing judgement about the
> entity. **A prior verdict of benign is not a reason to look less hard**… **A prior verdict of malicious is not
> evidence for a new one either — recall never corroborates.** … Memory may change what you look at first. It never
> changes what counts as having found something; you conclude from evidence you gathered yourself."

This is the answer to our missing piece 4 in one paragraph, and it is a direct contradiction of a suppression list.

**The evaluation** (`REPORT.md`, 14 Oct 2026): 30 synthetic cases, three repetitions, Claude Haiku 5.5, the same
model grading both engines, prices at list. Headline for the "kernel" engine: **0/60 attacks closed as benign**,
50/60 caught, 10/60 held for review, **2/30 false alarms on benign**, 17/30 benign closed, F1 89%, $0.0074/case,
72 s/case, 7.0 model calls and 13.6 tool calls per case. The authors are careful: "Thirty synthetic cases measure
direction, not rates." The most interesting line for us is the guard's cost: on 13 Oct the dismissal guard upheld
6 of 17 dismissals and held 11 for a person, "so with Haiku as the reviewer, the guard costs 11 correct closures and
buys nothing measurable"; the follow-up changed the *reviewer prompt* (two independent positive sources can uphold
a dismissal) and the guard then upheld 23/23 — and the authors note that this set "does not show that the guard
still catches unsound ones." **That is the honest shape of the trade we will have to make too: a safety guard is
free on attacks in this sample and expensive on quiet days, and its calibration is a prompt, not a threshold.**

**What is documented vs marketing.** Everything above is in the repository. Not documented: local-model
performance (the eval used a cloud model); anything on a real estate; any cold-start hunt (the hunt workflow
requires a hypothesis, and there is no path from "unknown estate" to a hypothesis in the public tree).

**What it means for us.** Vigil is the strongest evidence in this survey that a guarded, hypothesis-led loop with
citations is buildable and safe *on its own test set*, and it is Apache-2.0. It is **not** our product: it is
case/alert-centric, it refuses a hunt without a hypothesis, and its evaluation says nothing about a 25 GB model or a
cold start. Part 5 takes the adopt/fork question seriously anyway.

### 2.4 Google Sec-Gemini on Timesketch — the only public blind hunt with numbers

**Source (opened 2026-12-03):** Black Hat USA 2025 deck, "Autonomous Timeline Analysis and Threat Hunting: AI Log
Reasoning Capability in Timesketch", Kantchelian, van Dantzig, Kramer, Köpper, Morley, Momeni, Pavlidis, Bursztein
(https://elie.net/static/files/autonomous-timeline-analysis-and-threat-hunting-an-ai-agent-for-timesketch/autonomous-timeline-analysis-and-threat-hunting-an-ai-agent-for-timesketch-blackhat-slides.pdf);
plus the current Sec-Gemini docs and repo (Apache-2.0 client only).

**The method, which is the most directly transferable idea in the survey.** The deck names the failure of the
"classic agent" plainly: context-window overflow ("fetched log records accumulate, context window fills in few
steps"), poor explainability ("100s of pages of free-form text"), and the LLM losing the goal ("repeatedly fetches
the same records, persists in dead-end directions"). Their fix is to make the **investigation state an explicit
graph, not the chat history**:

> (deck, "Exploration Graph as Agent Memory") "Edge (→) means general logical entailment: specialization of, analysis of,
> answer to, etc. Four node types: Investigative direction · Fetch records operation · Observations on fetched
> records · Investigative finding from fetched records."
> "LLM updates the exploration graph in 3 phases: 1. Examine graph and prioritize best investigative directions…
> 2. Perform fetch record ops to advance selected directions… 3. Analyze fetched records… Repeat."
> "LLM only sees targeted, small subset of logs at every round. Explainable… **Verifiable: Every finding holds a
> reference to one or more supporting log records.**"

The task is exactly ours in miniature: a Linux VM, ~1 M log records, 7 log types; "Sec-Gemini performs **blind
investigation** — not given detection nor any starting point — 'find and explain all attacker actions'."

**The numbers.** 100 compromised VMs, 14 log types, 4.1 M+ records, 38 annotated records per case on average.
Not-hinted: recall 47% critical / 42% important / 21% supplemental, **precision 11%**; hinted: 53/40/25, precision
12%; under $3 per case. CTF: 60% of critical indicators with the scenario given, 50% without. These are the
authors' own eval, on their own corpus, with a frontier model — but the split between hinted and not-hinted is the
honest measurement we have been missing: **blind hunting costs ~6 points of critical recall and ~1 point of
precision, not an order of magnitude.**

**Licence consequence: ideas only.** The Apache-2.0 repository is the SDK/TUI, not the agent; the log-reasoning
harness shown in the deck is not public. There is no code of theirs to copy for this capability.

**What it means for us.** Three things, in order of value:

1. **The exploration graph is the answer to "what have I not looked at".** Our case file (design §2.3) has a chain
   and a check ledger but no representation of *open directions*; the deck's four node types are the minimal
   addition that makes coverage auditable. It also fixes the context problem structurally: the model never carries
   the history, it reads a small state.
2. **Every finding carries a row reference** — the same claim discipline as Elastic, arrived at independently.
3. **A blind mode is measurable and worth measuring**: the deck's hinted/not-hinted pair is exactly the
   experiment our harness should run (our `HUNTER_DESIGN` §3.4 "time-to-first-true" and "quiet-step recall" are the
   compatible metrics).

### 2.5 Dropzone AI — OSCAR, hypotheses, and two context bugs worth stealing the lesson from

**Sources (opened 2026-12-03):** https://www.dropzone.ai/security-privacy-trust;
https://www.dropzone.ai/insights/blog/teaching-ai-soc-agents-to-investigate-a-use-case-in-action;
https://www.dropzone.ai/insights/blog/when-ai-gets-it-wrong-the-critical-importance-of-context-engineering;
docs https://docs.dropzone.ai/llms-full.txt. Closed source, cloud only.

**The method.** "Obtain, Strategize, Collect, Analyze, Report" (OSCAR). For one failed-login alert the agent:
classifies the event type, "translates the login failures into a problem space", lays out hypotheses — "Was this
simply a user mistyping their password repeatedly? Could it be an automated brute-force attempt? Or is it an early
indicator that the account itself may already be compromised?" — converts them into investigative questions ("Which
user account…? How many failed attempts…? Were attempts from one IP or multiple geographies? … Did the account
eventually succeed, and from where?"), queries SIEM/identity/enrichment "with purpose, aligning queries to the
investigative hypotheses formed earlier", and writes "what was tested, what was confirmed, and what was ruled out".
It adapts query syntax to each deployment's field names ("In one SIEM, a failed login might be labeled `status=401`,
while in another it could be logged as `failureReason=invalidCredentials`"). Context memory holds environment facts
and "is a source of evidence, not decision logic."

**The engineering post is the most useful thing in their public writing.** Their chunking code sent the original
query only with the first chunk of log data; chunks 2..N arrived without it, and the model "did exactly what it
should do: analyze the data it could see and draw logical conclusions. Those conclusions were wrong, but they were
reasonable given the incomplete information. **This wasn't a hallucination. This was a context engineering
failure.**" Their fixes: prepend the query to *every* chunk, and split the investigation into small discrete tasks
("Summarize the logs in this chunk", "Identify the top three anomalous IP addresses", "Determine if this
authentication pattern is suspicious").

**What is documented vs marketing.** Documented: the loop, the hypothesis style, the context-memory category, the
chunking failure and fix. Marketing: "100+ organizations", "10x", all accuracy language. No benchmark.

**Licence consequence: neither copy nor adapt code (closed); the lesson is free.** The engineering post is a
description of a failure and a fix, not a licensed implementation.

**What it means for us.** Two direct lessons for missing piece 5 (tools/prompts/context): (a) **a tool result must
carry the question that produced it into every chunk the model sees** — our executor returns rows and a receipt,
but the model's follow-up call must re-state the question or it will re-derive meaning from a fragment; (b) **small
named tasks beat one big investigation prompt**, which is exactly our design's NARRATE/TRIAGE/REVISE split and is
now corroborated by a production team's failure.

### 2.6 Huntbase — the coverage practice, written down

**Source (opened 2026-12-03):** https://docs.huntbase.io/docs/ and /docs/autonomy/ and /docs/autonomy/scout-activity/.
Closed product; docs unusually specific.

**The mechanism.** A **ranked hunt list**: each idea has a title, a hypothesis, starting entities, ATT&CK techniques
and a score in [0,1] that "weighs how fresh the signal is, how much of your estate is exposed, how big the coverage
gap is and how strong the signal is". Ideas come from new intel that touches assets, ATT&CK techniques with no
detection, patterns in an entity graph, due scheduled hunts, suspicious triaged alerts, and requests. Duplicates are
excluded while queued/running, when an open hunt covers an entity, or within 72 h. **Every skip is recorded with a
reason**: "Daily budget used up · An open hunt already covers it · Hunted in the last 72 hours · Score below the
threshold · Autonomous hunting is off or Doesn't touch your assets". Budgets default to 5 hunts/day, 2 per check,
checked every 30 min, minimum score 0.5; leftover ideas stay queued. **Shadow** mode fills and ranks the list but
starts nothing. A result of **Found** requires the checks' verdict to be Affected (or Can't confirm plus at least
one finding) — "Scout can't record Found on its own say-so" — and a **re-hunt** verifies the fix.

**What is documented vs marketing.** Documented: the scoring components, the skip reasons, the budgets, the modes,
the verification rule. Marketing: "autonomous", "never stops". No accuracy numbers.

**Licence consequence: ideas only (closed product, documentation).** The scoring components and skip reasons are
described in prose; there is no code to copy.

**What it means for us.** This is the best public articulation of the two things our pipeline cannot do: **account
for what it did not look at, and say why**. Our candidate pool (`HUNTER_DESIGN` §2.2 Q1–Q4) is exactly a ranked
list, but we have no skip ledger, no dedupe rule, and no distinction between "budget exhausted" and "score below
threshold". A `skipped: [{idea, reason}]` array on the run is a small, directly testable addition.

### 2.7 The Cyber Defense Benchmark — the closest public test of our exact task

**Source (opened 2026-12-03):** https://arxiv.org/abs/2604.19533 (v3) and the PDF body (Simbian AI technical report,
April 2026).

**The task is ours, minus Splunk and minus the local model.** An in-memory SQLite table `logs` with **505 text
columns** (every Windows/Sysmon EventData field in the corpus) plus `raw_json`; four indexes on EventID, Computer,
Hostname, User; **results truncated to 10 rows with the full count reported**; 50 queries per episode (1.5× safety
cap at 75 turns); 75 k–135 k records per campaign, 1–5% malicious; 500 synthetic benign Sysmon process-create rows
shuffled in so "no process-creation event is automatically suspicious". Three tools, one action schema:

```
HunterAction { reasoning: str; tool: run_sql | submit_flags | give_up;
               sql_query?: str; submitted_timestamps?: list }
```

**The results and, more importantly, the failure analysis.** Best model coverage 0.55, 3.8% of malicious events
flagged, no run completes; zero/near-zero on Credential Access and Initial Access. The paper's diagnosis (§10.1, p. 13):

> "Search-space intractability. A 10-row result limit against 75K-135K records forces agents into an
> information-gathering problem that cannot be solved by breadth-first scanning within 50 queries. Effective threat
> hunting requires **semantic compression**: formulating queries that retrieve high-density malicious evidence."
> "Attribution gap. The consistent gap between `n_flags_in_query` and `n_flags_in_submitted` indicates agents
> observe malicious evidence but fail to attribute it."
> "Tactic blind spots… require very specific query patterns… that current models do not spontaneously generate
> without explicit detection-engineering training."

And the dominant strategy, from a real trace (§9.5, p. 12): `COUNT(*)` → `GROUP BY EventID` → `WHERE CommandLine LIKE '%encoded%'
OR LIKE '%bypass%' OR LIKE '%invoke%'` — i.e. **the frontier models, given no hints, reinvent keyword signatures**.
This is the most important negative result in the survey for our design's claim that the model's general knowledge
can replace a rule list: under a tight budget, what the models actually do is write rule-shaped queries, and they
still miss most of the attack.

**Licence consequence: read and cite.** arXiv shows CC BY-NC-SA 4.0 for the paper; the campaign harness and traces
are distributed for evaluation, not for commercial reuse. Ideas and numbers are usable with attribution; code is not.

**What is documented vs marketing.** It is a paper, released with the 26 campaign seeds, all 859 hunt traces and the
scoring harness. The campaign generator is proprietary; the pre-built campaign JSON for a seed is distributed. There
is one internal inconsistency (abstract "5 of 13 tactics", PDF conclusion "7 of 13"); the direction is unchanged.

### 2.8 Microsoft's Threat Hunting Assistant, in one paragraph (documented method, no numbers)

The docs describe a conversational hunt: it "inspects which tables are available and reads their schemas before
writing a query, so queries are based on the actual data in your environment rather than assumed table names"; it
tracks session context, evaluates results and "adjusts its approach if it did not answer your question, for example
by bringing in an additional table"; it shows the KQL, "explain the logic behind the query", observations/charts and
follow-up questions. This is **schema discovery before query generation** — the same principle as our cards stage
and Crogl's field mapping — and it is the cheapest, most concrete answer to missing piece 6 (many indexes and
sourcetypes). It is also a hunt *assistant*: the human supplies the question, so it says nothing about cold start.
No accuracy is published; the agent card is explicit that node maps show "summarized information" and do not capture
"the specific operations or decisions made within each step." **Licence consequence: adapt the idea only** (product
docs, no code).

---

## 3. Evidence, separated from claims

The table below is the whole evidentiary base I would defend. "Independent" means the people who measured are not
the people selling the thing (or the measurement is a public harness anyone can re-run); "maker" means the vendor
measured its own product; "third party" means an analyst firm or reviewer, which is still not a controlled test.

| Claim | Who measured | Numbers | Verdict |
|---|---|---|---|
| An agent given raw logs and no hint fails badly at hunting | Simbian, public harness + traces (B1) | best 3.8% flag recall, coverage 0.55, 0/26 campaigns complete; no model passes ≥50%/tactic | **Independent, reproducible** (harness and traces released) |
| Blind hunting by a frontier model is possible but low-precision | Google, internal eval on 100 VMs (2.4) | not-hinted 47% critical recall, 11% precision, <$3/case | **Maker-internal**, but method and numbers disclosed |
| LLM investigation of audit logs is false-positive-heavy and name-driven | AuditBench, academic (B2) | FPR 0–85.7%; 18/19 common FPs relied on object names, 17/19 on sequence | **Independent** |
| A guarded agent loop can avoid closing attacks as benign | Vigil, own synthetic set (2.3) | 0/60 attacks closed benign; 2/30 false alarms; 11/30 benign held (23/30 before the prompt change); F1 89% | **Maker (open harness, synthetic)**, authors state it measures direction |
| Missing telemetry must not clear a case; claims must cite returned IDs | Elastic, production workflow (2.1) | no outcome numbers; the mechanism is the evidence | **Design evidence, not performance** |
| An explicit exploration graph beats chat history for long investigations | Google deck (2.4) | qualitative + the hinted/not-hinted gap | **Claim with supporting numbers**, no ablation published |
| An encoder over behavioural sequences detects better than an LLM per alert | DeepTempo, own SOCBench (B7) | 0.95 vs 0.93 F1; 99.3% recall / 0.08% FPR at DT | **Maker / self-published harness** |
| Commercial AI SOCs reduce MTTR / false positives by large factors | Prophet, Dropzone, Intezer, SentinelOne | 10x, 96%, etc. | **Claim** — no independent test found |
| A semantic graph over non-normalised sources is novel and patented | Crogl / USPTO | patent US12277177B1 | **Grant** (novelty is a legal finding, not a security result) |
| A cold-start hunt over a multi-index estate with a 25 GB local model is achievable in ~30 min | nobody | — | **Not shown anywhere.** This is our claim to test, not to borrow |

**Things the field was shown to get wrong** (kept because they are the traps we are most likely to repeat):

1. **Breadth-first keyword scanning under a query budget** (B1). The models wrote `LIKE '%encoded%'` because that is
   the cheapest way to compress a haystack; it is also a signature. A budgeted hunter needs a different compression
   primitive (entity/pivot queries), or it becomes a rule engine with extra steps.
2. **Object-name suspicion** (B2). The most common cross-model false positive was "this filename looks like
   credential theft" — the same class as our "daily admin routine = confirmed compromise".
3. **Context loss across chunks** (Dropzone). Not a model failure; a plumbing failure, and it produced a wrong
   conclusion stated confidently.
4. **Judging a bucket with no contrast** (our own history, `HUNTER_DESIGN` §2.1/§3.4: 0.9995 vs 0.0158 on the same
   sudo line). Elastic's generate→refine and Vigil's independent critic are both attempts to fix this; neither
   publishes a controlled comparison against the itemwise prompt.
5. **The attribution gap** (B1): models see malicious rows and do not report them. A program that requires explicit
   timestamp/row submission is a *measurement* fix (it makes the gap visible), not a reasoning fix.

---

## 4. The seven missing pieces, and what each would take

For each piece: the best idea found, who uses it, the evidence, how it fits our hardware and our no-signature
rule, and what it costs. "Fit" is a judgement and is marked **[inference]** where it is mine rather than a source's.
All `file:line` are at `6d52a089d`.

### 4.1 Judgement — weighing hostile against innocent, and proving it helps

**Best idea found: make the benign explanation a mandatory, checkable object, and let only an affirmative
contradiction produce "attack".**

Elastic's FP/TP agent is the clearest production implementation (2.1): the model must run four named checks and
record `supports | contradicts | neutral` for each; the verdict rules are a precedence list; `false_positive`
requires at least one contradiction and no support *and* both sources present; missing telemetry can never clear
an attack. Vigil adds the two things Elastic's version lacks: a **mandatory benign account seeded by the controller
on every hunt** (`WORKFLOW.md`: "the claim to beat rather than an objection to raise") and an **independent critic**
that argues the strongest benign explanation before a verdict stands (`plugin.yaml`: "put the most likely benign
explanation … on the record and test it"; "when nothing rules the benign explanation out, answer suspicious").
Dropzone's OSCAR loop is the same shape in a commercial product: it states the brute-force, compromised-account and
user-error hypotheses for one login alert, and tests each. Our own design already asks for this in TRIAGE/CLASSIFY
(`HUNTER_DESIGN_20261202.md` §2.3) — the contribution of the field is that **two independent teams make the benign
twin compulsory and the clearing condition affirmative, not the absence of evidence.**

**Evidence it helps.** Vigil's eval (2.3): 0/60 attacks closed benign across 3 reps, 2/30 false alarms on benign —
but 11/30 benign cases dragged to review after the prompt change (23/30 before it), and the authors show the
guard's strictness is set by a prompt, not a measured threshold. AuditBench (B2) shows the failure this fixes: models are over-suspicious and lean on object
names; 18/19 of the shared false positives were name-based. Elastic's refine pass exists specifically to remove
those chains. Our own 0.9995/0.0158 flip is the same failure and is already a named fixture in our plan
(`HUNTER_DESIGN` §3.4 item 7).

**Fit.** The 25 GB seat does not need to *invent* the benign reading; the prompt can require it and the code can
check it. What it must not do is enumerate benign tools (Elastic's SCCM/DLP/anti-cheat list is exactly the
hand-written allowlist the operator rejected). The safe form is: **one sentence of benign explanation + the check
that separates it + a precedence rule over check outcomes**. That is reading and one-step selection, which is
within the seat's competence **[inference]**; it is also what the design's §3.2 probe already tests.

**Cost.** Low: prompt + verdict rules + a fixture set (the 0.9995/0.0158 flip pair + the daily-admin case + two
quiet days). No new data path. The expensive part is the *evaluation*: you need paired benign cases on the same estate,
which we have (botsv2 non-attack days, ainc7 Oct 29–Nov 3).

**In our tree now.** The itemwise judge is `judge_notables.py:44-56` (`QUESTION`) and `:169` ("Answer with one
word: yes or no"); the case variant is `:49-56`/`:675`. Its prompt literally contains an attack-noun list
("scanning, exploitation, credential abuse, unauthorized access, command execution, tampering or exfiltration")
and a benign-noun list ("boot, scheduled jobs, service restarts, log rotation, software updates") — the §2.4 line
says these must go. **Replace**: the judge's *question* (not its client machinery: `OpenAICompatibleClient`,
`BackpressureClient`, `_token_mass` are reusable). **Keep**: logprob mass as the `p` in a contrastive verdict.
**Delete** when slice 4 lands: `judge_notables.py`'s itemwise path and the `CASE_ORDER_HEAD` top-50 gate.

### 4.2 Coverage — orienting in an unknown estate, planning, avoiding tunnel vision, knowing what was not looked at

**Best idea found: an explicit exploration state that is not the chat history, plus a ranked queue whose skips are
recorded with reasons.**

Google's exploration graph (2.4) is the strongest direct answer: four node types (investigative direction, fetch
operation, observation, finding), and each round the model *looks at the graph, prioritises directions, fetches a
small subset, and appends*. This is exactly "what have I not looked at", and it makes the blind hunt measurable.
Huntbase (2.6) answers the *scheduling* half: a ranked hunt list scored on freshness × exposure × coverage gap ×
signal strength, a skip reason for every idea not run, budgets, and Shadow mode. PEAK's topic backlog and time-box
(Appendix A) are the human version; TaHiTI's "inconclusive is a valid outcome" is the vocabulary.

**Evidence.** Sec-Gemini's not-hinted run: 47% critical recall, 11% precision, <$3/case on 100 VMs — the only public
blind number. The CDB (B1) shows the failure mode without such a structure: breadth-first keyword scanning, near-zero
Credential Access. Huntbase publishes the mechanism but no accuracy.

**Fit.** The graph is cheap to store (JSONL), cheap to render, and it decouples the model from a 12-step history —
which is precisely the seat's limit. It also gives the *case view* something to show: open directions, dead ends,
and what was never fetched. The ranked queue is our Q1–Q4 candidates with one addition: **a skip ledger**.

**Cost.** Medium for the graph (a new state object + prompt + renderer; ~1 slice), low for the skip ledger
(a list on the run + reasons from the existing budget code).

**In our tree now.** The closest existing thing is the design's case file (§2.3), not code. Today:
`relate.py:49` (`MAX_SEEDS = 40`) and `:51` (`MAX_EVENTS_PER_QUERY = 20`) bound what is expanded; `:717`
(`_union_within`) merges by shared value rather than recording a question; `product_jobs.py:60` (`LEADS_LIMIT = 10`)
and the optional judge cap (`judge_notables.py` top-50) bound what is ever read. Nothing records *why* a candidate
was not examined. **Keep**: the executor's coverage discipline (`executor.py:36` `CENSORED`, `:357-380` per-kind
`censored` counts, `receipt.py:66-68` `unavailable:`) — this is the honesty layer the field mostly lacks.
**Replace**: the seed/union mechanism as the *head* of the decision path, with the four-question candidate stack.
**Delete**: `relate.py`'s union/case builder, `spine.py`, `window_activity.py`, `episodes.py`, `graph.py`,
`baselines.py`, `observations.py`, `order.py`, `ranking.py` — the design's §3.1 list stands, and nothing external
argues for keeping them.

### 4.3 Claim checking — every sentence tied to rows a program can verify

**Best idea found: a deterministic grounding pass with a downgrade, and a truncation rule.**

Elastic's `check_claim_grounding` + `block_truncated_clear` (2.1) is the most complete public design: each claim
carries an id; an id not present in the evidence downgrades the verdict to `inconclusive`; truncated evidence cannot
clear an attack; the prompt is told the discovery's own prose "is a claim to test, not evidence". Vigil's version is
the same idea with `citations` as result refs and a `grounded` requirement; Sec-Gemini's is "every finding holds a
reference to one or more supporting log records"; the CDB's *attribution gap* (Opus 4.6 saw 159 flags on average and submitted 113) is
the measurement that shows why a passive citation request is not enough — the program must force the id.

**Evidence.** No product publishes a grounding rate. The mechanism is validated only by construction (the downgrade
is deterministic and cannot be talked out of) and by the failure it prevents (AuditBench's confidently-wrong
narratives). This is a case where **the absence of a published metric is itself a finding**: nobody is measuring
whether their case text is true.

**Fit.** Perfect for a local model: the checker is code, the model only has to *cite*, and a 25 GB model can copy a
row id more reliably than it can avoid inventing a hostname. The cost is in the case renderer: every sentence needs
a claim object, which means the writer must be a program assembling model-supplied fields, not the model writing
prose (our design already says "the writer (code) drops model sentences that cite nothing", §2.3).

**Cost.** Low-to-medium: a claim schema, a verifier over the run's stored rows, and a downgrade rule. The harness
already stores evidence lines with source references (`product_jobs.py:1154-1162` `_case_evidence`), so the ids
exist; the work is making the model produce them and the writer enforce them.

**In our tree now.** `product_jobs.py:1112-1162` (`case_view`, `_case_evidence`) renders an anchor, counts and two
evidence lines of ≤150 chars; there is no claim object and no verification. `judge_notables.py` reads p_yes from
logprob mass (`_token_mass`) — a probability, not a citation. **Replace**: the case writer/renderer.
**Keep**: the evidence-line storage and the byte-budget paging (`_page_view`), which already exist.
**Delete**: nothing extra beyond §3.1; this piece is mostly additive.

### 4.4 Memory of normal — remembering the estate and the analyst's rulings without a suppression list

**Best idea found: memory may change where you look first, never what counts as found — and benign memory is a
prior requiring one confirming check, not a filter.**

Vigil's `_MEMORY_BLOCK` (2.3) states the rule better than anything else I read: "A prior verdict of benign is not a
reason to look less hard… recall never corroborates… Memory may change what you look at first. It never changes what
counts as having found something." Crogl's knowledge graph is the *content* (assets, behaviours, relationships,
history) but not the rule. Dropzone's "Context Memory is a source of evidence, not decision logic" is the same
principle. PEAK's baseline hunt contributes the human practice: document "known benign outliers" so future hunts do
not re-derive them (Appendix A, PEAK baseline section). Huntbase's 72-hour dedupe is *operational* memory (do not
re-hunt the same idea), which is safe because it never suppresses a finding, only a duplicate hunt.

**Evidence.** No measured effect found for any of them. Vigil's eval note that its recall/guard trade-off is a
prompt setting, not a validated threshold, is the closest thing to evidence that this is hard. Our own history is
the counter-evidence to the naive version: a suppression list is how attackers hide (the "benign history burying a
compromised host" failure Vigil's ADR names).

**Fit.** Our design's first-seen/pair tables are the right substrate; the external contribution is the **rule**:
store the resolved-benign *card + the check that resolved it*, and on a repeat require one confirming check — never
skip. That is cheap and testable (run 2 after 10 verdicts, measure checks-to-resolution on the mail-build and
`king` candidates, per `HUNTER_DESIGN` §3.3 slice 5).

**In our tree now.** The hunt's own verdict table has no caller: `notables/verdicts.py:226` `record_verdict` is not
called anywhere on the product path (a repo-wide grep finds only the definition). What *is* wired is the review
service's separate store: `review_mcp.py:168-180` (`review_verdict`) → `core/review/service.py:269-280` →
`core/review/verdicts.record_verdict`. So today an analyst verdict on a hunt case does not change the next hunt at
all. **Keep and wire**: `notables/verdicts.py`. **Replace**: its row shape to hold the resolving check id, not just the
verdict. **Delete**: nothing.

### 4.5 Tools and prompts — what the model gets, how results are shaped, how a long context stays usable

**Best idea found: small named tasks, a tiny result budget with the full count, and the question re-stated with
every chunk.**

The concrete numbers from production and public work:

- CDB: **10 rows per query**, full count always reported, **505 flat columns**, 50-query budget (2.7). The flat
  schema is deliberate: "forces agents to reason about which fields carry signal".
- Elastic: prompt sandwich (format instructions / prompt / anonymised alerts), output caps (details ≤2,750 chars,
  summary ≤200), a `continue` prompt for truncated JSON, and a refine pass (2.1).
- Dropzone: the original query prepended to **every** chunk; investigations split into named micro-tasks ("Summarize
  the logs in this chunk", "Identify the top three anomalous IP addresses") (2.5).
- Crogl/Vigil: skills/tools loaded by name and description only, body on demand (2.2, 2.3); Vigil's `max_turns: 24`,
  `min_results: 4`, `finish_with: tool`.
- Sec-Gemini: the model sees only the fetched subset; the graph holds the rest (2.4).
- Microsoft: read the schema before writing the query; show the query logic (2.8).

**Evidence.** Dropzone's chunking bug is the only *causal* evidence in the set: removing the query from chunks 2..N
produced a confidently wrong conclusion, and adding it back fixed the class. The rest are design choices without
ablations. CDB's result is evidence *against* one common choice: with a 10-row cap and a 50-query budget, an agent
that does not do entity-scoped pivots fails.

**Fit.** Our existing executor already caps rows and reports censoring; what it does not do is (a) put the question
in every payload, (b) offer a menu of named tools so a small model does not have to invent a pivot, (c) keep the
history out of the context. The tool menu matters for a 26B: the design's §2.7 marks TRIAGE "26B-plausible" *with*
the check menu and "doubtful" without it. That is a concrete, cheap experiment (two prompt variants, same payloads).

**Cost.** Low for (a) and (c); medium for (b) (the tool layer: `query`, `resolve`, `value_class`, `first_seen`,
`pairs`, `timeline` — six code-owned tools, each a thin wrapper over the executor).

**In our tree now.** `executor.py` (881 lines) and `notables/receipt.py` are the keepers. `hunt/investigate.py`
(1,084 lines, a real pivot loop) is imported only by `hunt/jobs.py:36`, and `jobs.py` is not on the product path;
`bully/investigation_pivot.py` is scripts-only. The design says delete both copies and re-express the primitive as
tools — external evidence agrees (the useful part is the primitive, not either implementation). **Keep**: executor,
receipt, budget plumbing. **Replace**: the model door's questions (`judge_notables` prompts) and the investigator's
two half-wired copies. **Delete**: `hunt/investigate.py`, `bully/investigation_pivot.py`, `notables/behaviours.py`'s
400 k-event census as the head (`behaviours.py:69`), keeping only its read planner.

### 4.6 Many indexes and sourcetypes — field meanings, joining an entity across sources, one order in time

**Best idea found: learn field roles from the data per source, resolve entities by joining the sources that name
both, and keep one clock.**

Crogl's field-meaning graph (2.2) and Microsoft's "read the schema before writing the query" (2.8) are the same
idea at different strengths: do not assume `src_IP` == `source_IP`; look. Dropzone learns each deployment's field
names in advance (2.5). The human method in our own `PRACTITIONER_REVIEW.md` §1.1 (eight aggregations, in order,
before reading a row) and §1.3 (the first ten queries) is the most complete procedure found anywhere, and PEAK's
baseline "data dictionary" is its published cousin. The ainc7 transcript is the existence proof that value+role
joins work: IP→host via the DC's `MEDIA$` machine-account logons (move 6), account→host via 4624/4776, host→zone via
Sysmon `SourceHostname` (move 9).

**Evidence.** ExCyTIn-Bench (B3) is the negative: 57 Sentinel tables, multi-hop questions, best reward 0.606. CDB's
505-column flat schema is a partial positive (models can navigate columns when the schema is visible) but its tactic
blind spots show that *knowing* the schema is not the same as knowing which field carries the answer. No product
publishes a cross-source join accuracy.

**Fit.** Our estate map + `value_class` primitive (design §2.2 Q4, §2.3 tools) is the right shape and is
deliberately per-run (avoids Crogl's patent framing and the normalisation trap). The cost is the query budget: each
resolution is a bounded query, and with 45 queries total, the resolver must be cached per estate (the design's
"summary pass" — minutes, 0 model calls).

**Cost.** Medium: the estate summary is a real slice (`hunt/estate.py` in the design; substrate exists in
`notables/inventory.py`, 2,022 lines, and the cards stage's field statistics). The single-clock discipline is
nearly free and caught a real error in the ainc7 hunt (transcript move 12).

**In our tree now.** `cards.py:34-35` learns role fields per source but `:38-43` (`CARD_KIND_CONSUMERS`) then lets
that classification *gate* which sources later stages see; `:49` (`NUMERIC_SHARE_FOR_MEASUREMENT`) and `:37`
(`FAST_ALERT` regex) are format heuristics that decide meaning. **Keep**: `prepare_cards`, `parse.py`, `sample.py`
read modes as the summary's substrate. **Replace**: the card's consumer-gate role and its kind heuristics.
**Delete**: the gate. (This is the design's own call, §3.1; the external work supports it — nobody else drops a
source from investigation on the basis of a format guess.)

### 4.7 Proof — unseen attacks *and* quiet periods, and how false alarms are counted

**Best idea found: score per attack step and per tactic, separately on hinted and blind runs, and count benign-day
cases as a first-class number.**

The public evidence base is thinner than the marketing suggests, and that is the finding:

- CDB (B1) scores **coverage per ATT&CK tactic** on raw logs with no hint, and its passing bar is ≥50% recall on
  *every* tactic. Its limitation, stated by the authors: Windows only, no Linux/CloudTrail/flows, no alert-augmented
  setting, single rollout, and its ground truth is Sigma-derived (a signature rule set grading a signature-free
  hunt — an irony worth flagging to the operator).
- Sec-Gemini (2.4) reports **hinted vs not-hinted** recall and precision on real compromised VMs, with a cost per
  case. That is the only public blind number with precision.
- AuditBench (B2) measures FPR on benign scenarios and finds models over-suspicious; it also shows FPs barely
  overlap across models, which argues for an ensemble as a cheap FP reducer.
- Vigil (2.3) counts "missed attacks closed benign", "attacks held", "false alarms on benign", "benign closed",
  F1, cost, calls, wall time — and says its 30 synthetic cases measure direction, not rates.
- DeepTempo's SOCBench (B7) is a real open harness, but **threat hunting is on its roadmap, not live**; its live
  detection score is self-published.
- Nobody publishes a **quiet-period** false-alarm rate on a real estate, and nobody publishes a **cold-start**
  hunt benchmark. Our design's metrics (`HUNTER_DESIGN` §3.4: quiet-step recall, link precision, order
  correctness, time-to-first-true, benign-day case count, cold vs informed) are, as far as this survey found,
  ahead of the public state of the art in *definition*, and unproven in *execution*.

**Fit.** Our harness already has the families and the labels; what it lacks is a scoring run on a **quiet day with
no attack** as a first-class result, and a per-tactic display. Both are cheap. The CDB's Sigma-derived ground truth
is a warning: if our labels come from rules, our "no signature" hunter is being graded by signatures; we should pair
label-based scoring with an independent narrative check (the attacker's own timeline, as the ainc7 addendum did).

**Cost.** Low for the metrics (the data exists); medium for a sealed run and a second scorer.

**In our tree now.** `notables/scoreboard.py` (3,423 lines) scores stages that the design deletes; re-pointing it is
slice 7. The ainc7 hand hunt and its label table (`HUNTER_DESIGN_TRANSCRIPT_20261202.md`) are the best existing
worked example of what a scored run should output. **Keep**: the scoreboard's per-family discipline and LOFO.
**Replace**: its metrics. **Delete**: the stage scores for deleted stages.

### 4.8 The summary in one table — what to keep, replace, delete, from external evidence

| Our element (`file:line`) | External support | Disposition |
|---|---|---|
| Budgets, censoring, receipts (`executor.py:36,357-380`, `receipt.py:66-68`) | Nobody in the survey publishes coverage receipts; Elastic's `coverage` object is the closest | **Keep** wholesale |
| Itemwise judge (`judge_notables.py:44-56,169`) | Elastic's two-pass refine, Vigil's critic, AuditBench's over-suspicion | **Replace** question with malicious+benign+tests; **keep** client/logprobs |
| Cards' consumer gate (`cards.py:38-43`) | Crogl/Microsoft learn fields, they do not drop sources | **Delete** gate; keep field facts |
| Behaviour census as head (`behaviours.py:69`) | CDB: breadth-first counting fails | **Delete** as head; keep read planner |
| `relate` union + case builder (`relate.py:717`, `CASE_WEIGHTS:60`) | Elastic forbids "same host, short window"; link precision metric | **Delete**; replace with questioned pivots |
| `MAX_SEEDS`/`MAX_EVENTS` (`relate.py:49,51`) | Huntbase's budgets/skip reasons; CDB's 10-row cap | **Replace** with budgets + skip ledger |
| Hunt verdict store (`notables/verdicts.py:226`) | Vigil's memory rule; Dropzone's context memory | **Wire**; add resolving check id |
| Investigator copies (`hunt/investigate.py`, `bully/investigation_pivot.py`) | Sec-Gemini graph + tools | **Delete** both; re-express as 6 tools |
| Case view (`product_jobs.py:1112-1162`) | Elastic claims/grounding; Sec-Gemini row refs; Vigil citations | **Replace** with chain+claims+gaps |
| Scoreboard (`notables/scoreboard.py`) | CDB per-tactic, Sec-Gemini hinted/blind, Vigil safety rows | **Replace** metrics; keep per-family/LOFO form |
| Estate = one index (`review_mcp.py:249-254`) | Addendum; Crogl federated; our own hand hunt | **Replace** with `indexes=[…]` |

### 4.9 Where the outside work supports, contradicts or improves our documents

| Our document / section | External work | Verdict |
|---|---|---|
| `HUNTER_DESIGN_20261202.md` §1.3 root cause ("every stage ranks unusualness; nothing holds meaning, order or a discriminating question") | CDB's breadth-first keyword strategy and near-zero quiet-tactic recall; AuditBench's name-driven FPs; DeepTempo's "structure of sequences" argument | **Supports.** The failure is not ours alone; it is what happens when a model is given a haystack and a budget. |
| §2.2 Q1–Q4 ("no attack nouns, same questions of any estate") | No product or paper found that does this. Elastic, Dropzone, Vigil, Crogl and Microsoft all embed attack nouns, benign allowlists or ATT&CK in their prompts; Sec-Gemini's graph is the closest to noun-free | **Unsupported by prior art, not contradicted.** It is our differentiator and our risk; the CDB shows noun-free models fall back to keyword scanning, so the four questions need code support (the estate map), not just a prompt. |
| §2.2 "readable set narrated whole" | PEAK baseline (read a small source whole); Google's "LLM only sees a targeted subset" is the opposite for big sources; Dropzone's chunking failure | **Supports for small sources; contradicts for big ones.** Keep the split; never narrate a big source. |
| §2.3 mandatory malicious + ordinary reading; CLASSIFY with contrast non-cases | Elastic's refine pass; Vigil's controller-seeded benign account + critic; Dropzone's three hypotheses; our own flip fixture | **Strongly supports**, and improves it: the benign account should be seeded by the controller, not left to TRIAGE; the clearing rule should be "affirmative contradiction only". |
| §2.3 "every claim cites a check id whose outcome is hit" | Elastic `check_claim_grounding` + truncation; Vigil grounded/citations; Sec-Gemini row refs | **Supports**, and adds the truncation rule and the deterministic downgrade. |
| §2.3 stop rule "two REVISE rounds add nothing" | Huntbase budgets; Vigil `max_turns`/`min_results`; Sec-Gemini graph expansion | **Supports**; add "a run that stops on budget must list open directions" (Huntbase skip reasons). |
| §2.4 "no attack noun in `portal/` decision code" | Elastic's prompt has SCCM/DLP/anti-cheat; CDB's models write `LIKE '%encoded%'`; every vendor uses ATT&CK | **Contradicts the field, not our rule.** Keep the rule; it is stricter than any product and is the operator's requirement. Expect it to cost recall until the estate map does the work. |
| §2.5 Splunk reality (tstats can't see search-time fields; full stats ~2 h; no accelerated models) | Microsoft's schema-read-first; Crogl's native-format query; PEAK's aggregation-first | **Supports** the design's acceptance of sampled summaries and entity-scoped loop queries. |
| §2.6 priors only order, LOFO, benign memory | Vigil's memory rule; Dropzone "facts not decision logic"; our own R2 contract | **Supports**; add "a prior benign verdict requires one confirming check". |
| §3.2 probe (NARRATE ×2, TRIAGE ×1, CLASSIFY ×2) | Dropzone's micro-tasks; Elastic's no-tools judge; Vigil's `min_results` | **Improves**: make the CLASSIFY run a three-way contrast (attack case, benign twin, unrelated benign) and add a truncation case. |
| §3.4 metrics | CDB per-tactic + Sec-Gemini hinted/blind + Vigil safety/workload rows | **Supports**, with one addition: a **quiet-day run** is the single most important number and no public benchmark reports one. |
| `HUNT_DESIGN_20261202.md` (orca) §4.3/4.4 four seed shapes | Our own later doc (`HUNTER_DESIGN` §1.2, §2.1) already shows the seeds were one-family generalizations; the CDB shows shape-based seeds collapse to keyword rules | **Contradicts** the seeds as the cold-start mechanism; **supports** the later Q1–Q4 + narration design. |
| `PRACTITIONER_REVIEW.md` §1.1–1.3, §S1–S6 | PEAK baseline, Crogl field graph, Microsoft schema-first, our ainc7 joins | **Supports** almost line for line. The one improvement from outside: **S6's read-slice ledger is exactly Huntbase's skip reasons**, so implement it with the same "reason per skipped candidate" shape and it becomes a product feature, not just an audit. |

---

## 5. Build, borrow or adopt — the strongest honest case, then the recommendation

### 5.1 The case for adopting or forking something

**Vigil SOC (Apache-2.0) is the only serious candidate, and the case is real.** It already has: an agent kernel
with turn/result budgets; a hypothesis loop with a controller-seeded benign account; an independent critic and a
dismissal guard; citations with a grounding requirement; append-only run ledgers; verdict memory with an explicit
anti-suppression rule; MCP tool integration; Markdown workflows a human can edit; and a working evaluation harness
with a published report. Its licence permits us to copy code with attribution. If we forked it, we would inherit
all of that, plus its UI and service stack, and we would be building on a project that is actively developed (470
stars, commits the day this was written) and that already supports a local Ollama model.

**Why I would still not fork it — four reasons, in order of weight.**

1. **It does not solve our problem; it solves the adjacent one.** Every public workflow in Vigil starts from an
   alert, a case, or a hypothesis the caller supplies. Its hunt workflow *refuses* a run without a hypothesis
   (`WORKFLOW.md`: "the run is refused without one"). Our problem is the step before that: an estate with no alert
   and no hypothesis, 45 queries to find where to look. Forking Vigil gets us a better case investigator and still
   leaves the cold start unbuilt — which is the part that has failed four times.
2. **Its evidence is not our evidence.** The eval is 30 synthetic cases graded by the same model family, on
   `anthropic/claude-haiku-5.5`, at ~$0.007/case. There is no local-model result, no real estate, no multi-million-event
   corpus, and no cold start. The parts most likely to break on a 26B at 8 k context — the long workflows, the
   critic, the tool menu — are exactly the parts the eval does not exercise.
3. **It is a product, not a kernel.** Adopting it means adopting its case/finding data model, its service, its
   auth and its UI, and then bending them to a Splunk estate and our review MCP. CLAUDE.md's architecture rule is
   extend via the Pipeline/MCP, not replace the stack; a second SOC platform with its own database is a large,
   permanent surface for a module that is supposed to be a capability of ours.
4. **The parts worth having are small enough to re-express.** The controller-seeded benign account is ~10 lines of
   prompt and a verdict rule. The citations/grounding guard is a schema plus a checker. The memory rule is a
   paragraph. The ledger is a file. Copying the *ideas* (and, where the licence allows, a short prompt fragment
   with attribution) is a slice; adopting the platform is a quarter.

**The other candidates, disposed of honestly:**

- **AiSOC** (8,886 stars, self-hosted, local model): **AGPL-3.0 is a hard blocker** for a product we ship — the
  combined work would have to be AGPL. It is also rule-first (3,026 executable detection rules), the opposite
  of the requirement. Do not adopt; the one idea worth taking is its **closed-schema, parameter-bound hunt
  generation** ("the model fills a closed schema and every value is bound as a parameter, so it cannot express a
  query at all") — a tool-safety pattern for a small model.
- **ATHF / hunt-md** (MIT): a hunt record format and promotion gates. Useful as documentation discipline, not as a
  hunter. Our case-file schema is richer; do not adopt.
- **Elastic Attack Discovery / AlertZero**: source-available under ELv2/AGPL/SSPL, but the code is a Kibana plugin
  and the prompts are copyrighted expression. **Adapt the ideas; do not copy.** Its FP/TP workflow is the single
  most valuable thing to re-express (Part 4.1/4.3).
- **Crogl**: closed, patented (US12277177B1). **Ideas only**, and the patent is a reason to keep our estate map
  per-run and data-derived rather than a persistent non-normalised knowledge graph.
- **Sec-Gemini**: Apache-2.0 client, hosted model, no agent harness in the repo. **Idea only** (exploration graph).
- **DeepTempo LogLM / SOCBench**: the model is proprietary and encoder+classifier (a learned attack-shape
  detector, which our rule forbids as the decider); the harness is Apache-2.0 but its hunting capability is
  roadmap. Not an adopt.
- **Microsoft / Prophet / Dropzone / Intezer / SentinelOne / Panther / Datadog**: closed, cloud, alert-first.
  Documentation is useful for method comparison only.

### 5.2 Recommendation

**Finish ours; borrow five patterns; fork nothing.** Specifically:

1. Keep the product shape we already decided (code owns facts and budgets; the model reads and chooses checks; the
   case file holds the story).
2. Import the *rules* that the field has converged on, each small and testable: controller-seeded benign account;
   affirmative-contradiction clearing; missing/truncated telemetry cannot clear; claims must cite rows the program
   returned; prior benign verdicts require one confirming check; every skipped candidate is recorded with a reason.
3. Add the two structures we lack and everyone else has: an **explicit exploration state** (Google's four node types
   are enough) and a **ranked candidate queue with a skip ledger** (Huntbase's shape).
4. Keep our two genuine differentiators: the **estate map + Q1–Q4** cold start (nobody else has a public cold start)
   and the **readable-set narration** (nobody else reads small sources whole with a model; PEAK does it by hand).
5. Do not import attack nouns, ATT&CK gating, benign allowlists, anomaly scores as verdicts, or a persistent
   knowledge graph. Those are the field's defaults and the operator's explicit prohibitions.

**What would change this recommendation:** if a fork spike showed that Vigil's kernel runs a 26B at 8 k context
through its eval at comparable safety *and* a cold-start front end could be bolted on in under a slice, the fork
becomes rational. That is a two-day spike the orchestrator can run outside this worktree; it is not a decision this
document can make from public docs.

---

## 6. The short list — five things to take, in order

Each entry: the idea, its source, the cheapest experiment **on our existing harness**, and the result that would
show it does not help. All five are offline-testable; the orchestrator runs the model calls.

### 1. Benign twin + affirmative-contradiction verdict (judgement)

**Take:** every candidate gets a mandatory ordinary reading and at least one separating check; a verdict of attack
requires a check outcome incompatible with the ordinary reading; missing telemetry can never clear a candidate.
Source: Elastic FP/TP precedence rules (2.1) + Vigil's controller-seeded benign account and critic (2.3).

**Cheapest experiment.** Build a 12-item fixture from data already on disk: 4 attack candidates (the ainc7 media
entry, the 7045 service install, the SSH spray, one ainc7 quiet step), 4 benign (the Nov-4 mail build, `king`'s
conhost, mailrelay's monitoring trio, one cron burst), 2 quiet-day candidates from Oct 30, and 2 truncation cases
(evidence capped mid-window). Run three prompt arms at temperature 0, 3 reps each, through the hunt seat:
(a) today's itemwise yes/no (`judge_notables.py:44-56`), (b) malicious+ordinary+one check, (c)
(b) plus two resolved-benign contrast cases and the "affirmative contradiction only" rule. Score: attacks closed
benign, benign closed, benign held, and verdict stability across reps.

**What would show it does not help:** any arm closes an attack as benign; arm (c) holds more than half the benign
items (workload cost with no safety gain); or the 0.9995/0.0158 pair still flips under (c).

### 2. Claim ledger with a deterministic grounding downgrade (claim checking)

**Take:** the case writer emits claim objects (sentence, check id, cited row ids); code drops or downgrades any
sentence whose ids are not in the returned rows; truncated evidence cannot clear a case. Source: Elastic
`check_claim_grounding` / `block_truncated_clear` (2.1); Vigil citations (2.3); Sec-Gemini row refs (2.4).

**Cheapest experiment.** Take the stored botsv2 run's top 5 cases and the ainc7 case text (already written), ask the
model to rewrite each as claims with row ids **using only the evidence lines already stored**, then run the checker.
Measure: share of sentences that produce a real row id, share the checker rejects, and how many true statements are
lost. No new pipeline, no queries.

**What would show it does not help:** the model cannot cite ids for more than half of its own true statements (then
the writer must generate claims from structured fields, not prose — a bigger change), or the checker rejects more
than 20% of correct citations (then the id scheme is wrong and must be fixed before the idea is judged).

### 3. Exploration graph as agent memory (coverage)

**Take:** persist the investigation as a graph of investigative directions → fetches → observations → findings;
the model sees the graph plus one small fetched subset, never the chat history. Source: Sec-Gemini Timesketch
(2.4); corroborated indirectly by Dropzone's context-loss lesson (2.5).

**Cheapest experiment.** Implement the graph as a JSONL state file and a prompt in the existing loop; replay the
ainc7 cold start with the same 45-query budget. Measure: repeated-query rate (same query twice), time-to-first-true
against the 08:50 entry, number of open directions at stop, and quiet-step recall of the 19 small labelled steps.

**What would show it does not help:** repeated-query rate and time-to-first-true are no better than the linear
loop, or the model produces invalid graph updates on more than 20% of turns (then the schema is too rich for the
seat — fall back to the flat case file).

### 4. Ranked candidate queue with a skip ledger (coverage/accounting)

**Take:** every candidate the cold start raises gets a score and a status; every candidate not examined records
one of a small set of reasons (below threshold, budget, duplicate, not-observable, already covered by an open
case). Source: Huntbase (2.6); PEAK's backlog/time-box; our `PRACTITIONER_REVIEW.md` §S6 read-slice ledger.

**Cheapest experiment.** On ainc7 and Oct 30, run only the candidate generator (no model, no loop) and log every
candidate with its score and disposition. Cross it against the labelled steps. Measure: how many labelled quiet
steps were (a) never a candidate, (b) a candidate below the cut, (c) skipped for budget, (d) examined. This is a
pure offline measurement over existing code.

**What would show it does not help:** the misses are overwhelmingly (a) — then the candidate generator, not the
budget, is the problem and slicing the ledger is premature; or more than 80% of skips are "budget" (then the score
is not discriminating and the ledger is decoration).

### 5. Readable-set narration probe (cold start seed)

**Take:** read every source whose day fits the context **whole**, and have the model narrate routine vs odd *by
comparison with that source's own other lines*, naming no tools. Source: our design §2.2/§2.3 (C), corroborated by
PEAK's "read the small sources whole" practice and by the ainc7 hand hunt (the seed was a reading act on 2,428
lines).

**Cheapest experiment.** The design's §3.2 six-call probe, extended by one decoy: NARRATE on (i) the Nov-5 auth.log
chunk around 13:17 UTC, (ii) a same-size Oct-30 normal chunk, (iii) the Nov-4 mail-build chunk (the estate's loudest
benign anomaly). Score: does (i) mark the spray odd without naming a tool; does (ii) mark nothing; does (iii) avoid
calling the build an attack.

**What would show it does not help:** (i) misses the spray on 2 of 3 fresh chunks, or (iii) produces an attack
narrative for the benign build (the false positive that beat hunt2), or the narration costs more than ~10 calls for
the readable set on a real estate.

**Ordering rationale.** #1 and #2 change what the model is asked and what the analyst sees, cost almost nothing,
and address the two failures the operator named first (judgement, wrong times/hosts). #3 and #4 address coverage,
which is the failure that made models spend the budget on SSH noise. #5 is the seed generator and is the only one
that requires the model to be good at reading rather than choosing; it is last because the design's own §3.2 probe
already covers it and the other four are cheaper to falsify.

---

## Appendix A — every external source opened (2026-12-03), and what was read

"Opened" means the page/PDF/file was fetched and read in this run; "snippet" means only a search-result extract was
seen and the claim is marked as such in the text. Repository SHAs are the file's last-touching commit.

| Source | URL | What was read |
|---|---|---|
| Crogl product | https://www.crogl.com/product | full page |
| Crogl threat hunting | https://www.crogl.com/use-cases/threat-hunting | full page |
| Crogl why | https://www.crogl.com/why-crogl | full page |
| Crogl skills post | https://www.crogl.com/resources/blog/crogl-skills-soc-institutional-knowledge | full page (SKILL.md, trigger/load model) |
| Crogl hunting guide | https://www.crogl.com/resources/blog/proactive-threat-hunting-guide | full page |
| Crogl patent release | https://www.crogl.com/resources/press/patent-us12277177b1 | full page |
| Crogl patent summary (alt) | https://www.crogl.co/resources/press/crogl-granted-patent-for-analyzing-non-normalized-data | full page |
| Crogl knowledge-engine interview | https://www.crogl.co/resources/press/security-unfiltered-monzy-merza-knowledge-engine | full page (field-mapping quote) |
| Crogl Series A | https://www.crogl.com/resources/press/series-a-launch | full page |
| Crogl quick-start PDF | https://www.crogl.com/downloads/crogl-quick-start-guide.pdf | snippet (skills list) |
| Crogl marketplace listing | https://marketplace.microsoft.com/en-us/product/crogl.crogl-ai-ent-sec-vm | full page |
| Dropzone trust/privacy | https://www.dropzone.ai/security-privacy-trust | full page (OSCAR, memory, architecture) |
| Dropzone use case | https://www.dropzone.ai/insights/blog/teaching-ai-soc-agents-to-investigate-a-use-case-in-action | full page |
| Dropzone context engineering | https://www.dropzone.ai/insights/blog/when-ai-gets-it-wrong-the-critical-importance-of-context-engineering | full page |
| Dropzone docs | https://docs.dropzone.ai/llms-full.txt | full text (context memory "facts, not analysis") |
| Prophet Series A | https://www.prophetsecurity.ai/blog/prophet-security-raises-30-million-series-a-led-by-accel | full page |
| Prophet launch | https://www.prophetsecurity.ai/blog/announcing-prophet-security | full page |
| Prophet third-party | https://underdefense.com/blog/best-ai-soc-providers/ · https://securityboulevard.com/2026/07/the-12-best-agentic-soc-platforms-in-2026-architectures-autonomy-levels-and-a-full-comparison/ · https://www.itsecurityguru.org/2026/03/12/top-ai-soc-analyst-platforms-in-2026/ | pages (vendor comparison, autonomy levels) |
| SACR landscape | https://softwareanalyst.io/reports/sacr-ai-soc-market-landscape-for-2025 | snippet (market structure, "two paradigms") |
| Elastic Attack Discovery docs | https://www.elastic.co/docs/solutions/security/ai/attack-discovery | full page |
| Elastic prompts | `elastic/kibana` `x-pack/solutions/security/plugins/elastic_assistant/server/lib/prompt/prompts.ts` @`40f869b2b4b4` | full file (ATTACK_DISCOVERY_DEFAULT/REFINE/CONTINUE) |
| Elastic FP/TP workflow | `elastic/kibana` `src/platform/packages/shared/kbn-workflows/managed/definitions/alertzero/attack_discovery_fp_tp_analysis.yaml` @`e14e12a3d12d` | full file (781 lines) |
| Elastic eval config | `.../evals_attack_discovery_fp_tp/stateful/classic.stateful.config.ts` | file (eval suite exists) |
| Microsoft Threat Hunting Assistant | https://learn.microsoft.com/en-us/defender-xdr/advanced-hunting-security-copilot-threat-hunting-assistant | full page (English version via search extract; German page opened in full) |
| Microsoft agent card | https://learn.microsoft.com/en-us/copilot/security/security-copilot-application-card-agents | full page (manifest, memory, node map) |
| Google Sec-Gemini repo | https://github.com/google/sec-gemini | repo page (Apache-2.0, SDK only) |
| Sec-Gemini docs | https://docs.secgemini.google/docs/dfir-howto/ · /docs/architecture-and-security/ | full pages |
| Sec-Gemini Black Hat deck | https://elie.net/static/files/autonomous-timeline-analysis-and-threat-hunting-an-ai-agent-for-timesketch/autonomous-timeline-analysis-and-threat-hunting-an-ai-agent-for-timesketch-blackhat-slides.pdf | full slide text (exploration graph, metrics) |
| Huntbase docs | https://docs.huntbase.io/docs/ · /docs/autonomy/ · /docs/autonomy/scout-activity/ | full pages |
| DeepTempo LogLM | https://www.deeptempo.ai/loglm · /blogs/understanding-loglm-the-deep-learning-foundation-model-built-for-threat-detection · /learning-center/behavioral-anomaly-detection | full pages |
| SOCBench | https://github.com/DeepTempo/socbench · https://socbench.org/detection/ | README full; leaderboard lines |
| CDB paper | https://arxiv.org/abs/2604.19533 (v3 abstract) · PDF body via `pymupdf` | abstract + methodology/limits/references |
| AuditBench | https://arxiv.org/abs/2606.10281 | abstract + results tables + error analysis |
| ExCyTIn-Bench | https://proceedings.mlr.press/v306/wu26bd.html | abstract |
| Sec-ACE | https://blogs.cisco.com/ai/cisco-foundation-ai-sec-ace-measuring-cybersecurity-agents | blog page |
| Vigil repo | https://github.com/Vigil-SOC/vigil | repo + tree |
| Vigil hunt workflow | `core/workflows/definitions/threat-hunt/WORKFLOW.md` @`7449f43edfa1` | full file |
| Vigil investigate plugin | `services/agent/plugins/investigate/plugin.yaml` @`057513298693` | full file |
| Vigil prompts | `core/agents/prompts.py` @`3f4e8cddd727` | full file (memory block, skills) |
| Vigil eval report | `services/agent/eval/REPORT.md` | full file (both runs) |
| Vigil manifests | `core/agents/manifests/threat_hunter.yaml`, `.../investigator.yaml` | full files |
| AiSOC | https://github.com/beenuar/AiSOC | README (AGPL, rules, closed-schema hunt) |
| ATHF | https://github.com/Nebulock-Inc/agentic-threat-hunting-framework | README (LOCK, GATES) |
| SecurityClaw / FunnyWolf / ApexHunter / NullShift / NeuroPurple / hunt-md / Ares | GitHub repo pages | description, stars, licence, last push |
| PEAK framework | https://www.splunk.com/en_us/pdfs/gated/ebooks/splunk-peak-threat-hunting-framework.pdf (text via search extract) | Prepare/Execute/Act, three hunt types, baseline data dictionary, "known benign outliers", hypothesis refinement, documentation |
| PEAK blog | https://www.splunk.com/en_us/blog/security/peak-threat-hunting-framework.html | snippet |
| TaHiTI whitepaper | https://www.nvb.nl/media/vw3iwzhb/tahiti-threat-hunting-methodology_v20.pdf (text via search extract) | Initiate/Hunt/Finalize, hypothesis properties, three outcomes |
| SentinelOne press | https://investors.sentinelone.com/press-releases/news-details/2026/SentinelOne-Opens-Purple-AI-Agentic-Investigation-to-All-Customers-Bringing-Frontier-AI-Directly-Into-the-SOC/default.aspx | full page |
| Datadog Bits | https://www.datadoghq.com/blog/bits-ai-security-analyst/ | full page |
| Command Zero / SenseOn / Storehouse / Sumo | product/doc pages | full pages (loop descriptions) |
| Panther AI SOC | https://panther.com/product/ai-soc-agent | full page |
| Exaforce | https://www.exaforce.com/blogs/reimagining-the-soc-humans-ai-bots-better-faster-cheaper-security-operations | full page |
| "Bully" search | web search + https://bully.ai (domain marketplace) + `dynamik-dev/bully` + LinkedIn snippet | four checks; no hunting product |

## Appendix B — what I did not open, and what that costs

- **SIR-Bench** (arXiv:2604.12040), **CyberSOCEval** (arXiv:2509.20166): known only through the CDB's reference
  list. Their numbers are not used here.
- **Sec-ACE** results: the benchmark was announced 2026-12-02; I read the announcement, not a results table.
- **Elastic's Attack Discovery evaluation results**: the suite exists in-tree; no published result table was found.
- **Any vendor's private documentation, SOC 2 reports, or customer contracts.** Not accessible.
- **Crogl's actual product**: unobservable; everything about its internals is the company's own description plus the
  patent summary.
- **Bully** as an AI-SOC product: not found. See the note at the top.
- **Open weights model evaluations**: none run (this lane is forbidden to run models; the orchestrator owns that).

## Appendix C — the ten-line short list

1. Mandatory ordinary reading per candidate; attack only on an affirmative contradiction; missing telemetry never clears.
2. Deterministic claim ledger: every case sentence cites returned row ids, or it is dropped/downgraded.
3. Truncated or censored evidence cannot clear a case (one rule, two lines of code).
4. Controller-seeded benign account on every hunt, and an independent critic before a verdict stands.
5. Prior benign verdicts require one confirming check; recall may change what you look at first, never what counts as found.
6. A ranked candidate queue with a skip ledger and reasons (budget, threshold, duplicate, not observable).
7. An explicit exploration graph (direction → fetch → observation → finding) instead of chat history as memory.
8. A tool menu of six code-owned primitives (query, resolve, value_class, first_seen, pairs, timeline) so a 26B chooses, not invents.
9. Small named tasks, question re-stated in every payload, 10-row results with the full count, skills loaded by name.
10. Score per tactic and per step, on hinted and blind runs, with quiet-day case count and benign-held workload as headline rows.
