# Hunter prior art — papers and methods (lane: research papers & methods), 2026-12-03

**Lane:** `lane/hunter-prior-art-papers`, base `6d52a089d`. **Area:** LLM agents for threat
hunting / incident investigation / log forensics; their benchmarks; provenance-graph and causal
detection that learns without signatures; hypothesis testing, abductive reasoning and calibration;
verified claims and grounded reports; planning/exploration under a query budget; long-context agent
memory; foundation models trained on logs.
**Method:** web research + reading public source and full papers + reading this repo and the two
design worktrees (read-only). All links opened **2026-12-03**. No repo data, host names or file
contents were put into any search query or web form (general terms only). No downloaded code was
run; one public repo (`microsoft/SecRL`) was cloned outside the worktree to read, and deleted after.
**Evidence discipline:** every number says who measured it and where; every quoted prompt/tool has
`file:commit` or page/section; claims about our code carry `file:line` verified at `6d52a089d`;
inference is marked **[inferred]**. Depth per source is stated (full text vs abstract-only). This is
a survey, not a live result — nothing here was run against our stack, models or Splunk.

---

## 0. Headline (the honest answer)

**Nobody has demonstrated signature-free, cold-start ("start from nothing") threat hunting over a
real multi-source estate with a model — not even a frontier cloud model.** The one benchmark that
poses exactly our task (raw logs, no hints, no alert, a query budget, find the malicious events) is
the **Cyber Defense Benchmark** (arXiv 2604.19533), and **every model fails it**: the best frontier
model flags only ~3.8% of malicious events, no run ever finds all of them, and open-weight models
score far lower (§2.1). Everything else that "hunts with an LLM" starts from **an alert, an anomaly
detector's output, or a CTI/IOC seed** — i.e. it is *investigation*, not *cold-start discovery*.
That distinction is the whole game for us, and most "AI SOC" work is on the other side of it.

What **is** solved, and borrowable, is the *investigation* half — and it converges strikingly on the
design our own OrcaCyber lanes already wrote:
- **Judgement** improves when the model is forced to state a malicious *and* an ordinary hypothesis
  and *falsify* rather than confirm (ACH-style consistency matrix; PRISM, AgentCDM, EMR-ACH), and
  when confidence is *verbalized after considering the opposite* rather than read from logprobs
  (Just Ask for Calibration). Models do **not** naturally revise a first hypothesis (AbductionBench:
  78.5% of episodes never change it) — revision must be *structurally forced*, exactly as our
  check-outcome-driven REVISE does.
- **Claim checking** is solved by *verification-first* architectures where every claim must resolve
  to a concrete row/edge id or it is dropped, and "evidence not found" is first-class output
  (ProvSEEK Safety Agent, ANTEATER reconstructor, ANCHOR). This is our "every claim cites a hit
  check-id" rule, already published elsewhere.
- **Coverage / context** is handled by filter-then-scrutinize, structural entry-point selection,
  semantic compression of high-degree neighbourhoods, a case file that holds the story (not the
  model's context), and adaptive query broadening when the trail fragments (ANTEATER, SherAgent,
  ExCyTIn env). Our readable-set + estate-summary + case-file design is the same shape.
- **Memory of normal** without a suppression list = *deployment-context baselines* that calibrate
  anomaly judgement + a *confidence-gated* case cache that re-confirms rather than suppresses
  (ANCHOR, MAGIC's model adaption). Our benign-memory "one confirming check, not a full loop" is right.
- **Proof** is where the field is most damaging to its own claims: the provenance-IDS literature's
  near-perfect scores collapse under strict, own-label, node-level scoring (ORTHRUS "Quality of
  Attribution"; ThreaTrace's "0.938 precision" is **7/994 = 0.007** strict). This validates our
  link-precision / quiet-step-recall / benign-day-case-count discipline and warns us our own past
  "wins" were instrument faults.

**Recommendation (§5): finish our own design; borrow five mechanisms (§6); do not adopt or fork any
external project.** The closest forkable code (SecRL/ExCyTIn, MIT) is alert-anchored QA and cannot
score "nothing found"; the provenance detectors are the wrong substrate and their precision is
inflated; the closest-in-spirit systems (ProvSEEK/ANTEATER/ANCHOR) are CTI/anomaly-seeded,
provenance-graph-based, and shown only on frontier cloud models.

---

## 1. The field

Strict column: **starts from** = `nothing` (cold-start discovery), `alert` (an incident/alert is
given), `anomaly` (an unsupervised detector's output is the seed), `CTI` (threat-report/IOC/playbook
seed). "Small-model evidence" = was anything at our scale (≤~30B, local) actually measured?
Licence: paper licence stated; **repo code licence "unverified" means I did not open the LICENSE —
verify before copying code; the *idea* is adaptable from every paper regardless.** Depth: F = full
text/source opened, A = abstract/landing only.

| Project / paper | Link (opened 2026-12-03) | Last activity | Licence | What it really does | Tested on | Starts from | Small-model evidence | Depth |
|---|---|---|---|---|---|---|---|---|
| **Cyber Defense Benchmark** (Chona, Kozlov, Kumar) | arxiv.org/abs/2604.19533 | v3 2026-04-23 | CC BY-NC-SA 4.0 (paper); repo not found | Cold-start hunt: raw Windows logs, no hints, SQL (≤10 rows), 50-query budget, flag malicious timestamps; Coverage Score | 106 OTRF Security-Datasets procedures, 26 campaigns, 75k–135k rows/campaign, 1–5% malicious | **nothing** | Open-weight tested are *huge* MoE (Kimi K2.6, Qwen3.6 Plus, DeepSeek V3.2, MiniMax M2.7), all fail; no ≤30B local model tested | F (abs) + body via search |
| **ExCyTIn-Bench / SecRL** (Wu et al., Microsoft) | arxiv.org/abs/2507.14201 ; github.com/microsoft/SecRL | repo commit `a1b234f7` 2026-08-27; ICML 2026 | **MIT (code, verified)**; CC BY 4.0 (paper) | LLM agent answers a security question by querying a MySQL log DB; bipartite alert-entity graph gives ground truth + per-step decayed reward | 57 Sentinel tables, 8 incidents, 7542 Qs / 589 test, Alpine Ski House synthetic tenant | **alert** (question + alert context given) | Phi-4-14B 0.085; Llama4-17B-Mav 0.290; Qwen3-32B 0.182 (Table 2) | F (html + repo code) |
| **ORTHRUS** (Jiang et al., UBC/Oxford) | usenix.org/conference/usenixsecurity25/presentation/jiang-baoxiang ; github.com/ubc-provenance/orthrus | USENIX Sec 2025 | paper USENIX; repo unverified | Node-level provenance anomaly detection + "Quality of Attribution"; auto-threshold, K-means outlier clustering, dependency-analysis attack reconstruction | DARPA E3/E5 (CADETS/THEIA/CLEARSCOPE) | **anomaly** | none (GNN, not LLM) | F (PDF via search) |
| **KAIROS** (Cheng et al., UBC) | arxiv.org/abs/2308.05034 ; github.com/ubc-provenance/kairos | S&P 2024 | paper IEEE; repo unverified | Streaming TGN encoder-decoder, edge reconstruction error = anomaly; time-window queues; summary graphs | DARPA E3/E5, OpTC, Manzoor | **anomaly** | none | F (html via search) |
| **MAGIC** (Jia et al., Fudan) | usenix.org/conference/usenixsecurity24/presentation/jia-zian ; github.com/FDUDSDE/MAGIC | USENIX Sec 2024 | paper USENIX; repo unverified | Masked graph autoencoder + KNN/KD-tree outlier; multi-granularity; model adaption (analyst feedback + forgetting) | StreamSpot, Unicorn Wget, DARPA E3 | **anomaly** | none | F (PDF via search) |
| **FLASH** (Rehman et al., DART Lab) | ieeexplore.ieee.org/document/10646725 ; github.com/DART-Laboratory/Flash-IDS | S&P 2024 | paper IEEE; repo unverified | Word2Vec semantic + temporal encoding, GraphSage GNN, embedding-recycling DB (Persistent Node Identifier), XGBoost | DARPA E3/OpTC, StreamSpot, Unicorn | **anomaly** | none | F (IEEE via search) |
| **ProvSEEK** (Mukherjee, Kantarcioglu, VT) | arxiv.org/abs/2508.21323 | v2 2025-11-17 | CC BY-NC-ND 4.0 (paper); code unverified | 3 agents (Investigation/Follow-Up/Safety) + CTI-RAG + provenance SQL + autoencoder filter; verification-first, every claim → row/edge id | DARPA E3/E5 + OpTC | **CTI** (+ anomaly filter) | **GPT-4o/4.1/5 only**; smolagents can point at vLLM/Ollama but *untested* | F (html) |
| **ANTEATER** (SIGMOD 2026) | doi.org/10.1145/3802012 ; upenn.ferric.systems/dbscholar/sigmod_papers/2026/10.1145_3802012.pdf | SIGMOD 2026 (2026-05-18) | paper ACM; open-source site, licence unverified | Filter (flow-based BERT density anomaly) → Scrutinize (explorer/reconstructor/manager LLM agents on provenance graph) → NL report | 6 datasets, 16 subsets | **anomaly** | 3 LLMs incl. qwen-max-latest (cloud); no local ≤30B | F (PDF via search) |
| **ANCHOR** ("Know the Normal, Track the Attack", Zheng et al.) | arxiv.org/abs/2609.36494 | v1 2026-09-29 | arXiv nonexclusive-distrib; repo not found | Deployment Context (env baselines + high-risk knowledge) + Case Context (confidence-gated Attack-Tracking Cache); calibrates anomaly by relation type, links windows | 6 DARPA E3/E5, 3 OSes | **anomaly** | "fixed LLM backbone" (unspecified); dollar-level/day | A |
| **SherAgent** (Li et al., Zhejiang) | arxiv.org/abs/2607.09176 | v1 2026-07-10 | arXiv nonexclusive-distrib; repo not found | Iterative query-filter backtracking over provenance; broadens query when causal chain fragments; precision filtering + strategic node selection | Real SOC of a major Internet corp (billions of users) | **alert** | not stated; <$0.10, <4 min/investigation | A |
| **AbductionBench** (Salimi et al., Sharif) | arxiv.org/abs/2611.10705 | v1 2026-11-07 | CC BY 4.0; anonymous repo | Unified abductive-reasoning eval: generation/selection × static/passive/interactive; trace + interaction measures | 27 datasets, 10 domains (incl. Cybersecurity, Computing Systems) | n/a (reasoning benchmark) | **Gemma-4-E4B/E2B, Qwen-3.5-4B/2B served locally (vLLM)** — mid/low pack | F (html) |
| **PRISM** ("Make LLMs See Like Investigators") | aclanthology.org/2026.acl-long.1056.pdf | ACL 2026 | paper ACL; code unverified | 4 role agents: Evidence Analyst → M.O.M.A Profiler → ACH Competitive Hypothesis Evaluator (C/I/N matrix, Inconsistency Score) → Adjudicator | MuSR murder-mystery, 10 LLMs | n/a (narrative culprit inference) | **"regardless of model scale"** — gains hold across sizes | F (PDF via search) |
| **AgentCDM** | arxiv.org/abs/2508.11995 ; doi.org/10.1609/aaai.v40i41.40803 | AAAI 2026 | paper AAAI; code unverified | ACH-inspired structured multi-agent decision-making; 2-stage training (scaffold → curriculum removal), soft ACH reward | MMLU, MMLU-PRO, ARC-Challenge | n/a | **Mistral-7B +29.3, Meta-Llama-3 +22.5, Qwen-7B** on MMLU-PRO | F (html via search) |
| **EMR-ACH** (Evidence Matrix Reasoning) | apartsinprojects.github.io/EMR-ACH/paper/index.html | project page (2026) | unverified | ACH as evidence-matrix inference: analysis A × influence I, diagnosticity d_j=Var_k[I_jk], argmax; contrastive indicator generation; adversarial advocate+judge variant | ForecastBench, GDELT-CAMEO, Earnings (leakage-guarded) | n/a (forecasting) | inference-only, no training; model sizes not stated | F (page via search) |
| **ACH critical review** | doi.org/10.1080/02684527.2024.2304934 | Intell. & Nat. Security 2024 | paper Taylor&Francis | 6 experiments / 7 articles: ACH has **little-to-no benefit on human judgment quality, may harm it** | human analysts | n/a | n/a (the honest negative for ACH) | A |
| **Just Ask for Calibration** (Tian et al.) | arxiv.org/abs/2305.14975 | EMNLP 2023 | paper ACL; code unverified | Verbalized confidence better-calibrated than logprobs for RLHF-LMs; "consider the opposite" (multiple hypotheses) improves it; CoT does not | TriviaQA, SciQ, TruthfulQA | n/a | Llama-2-70B-chat weaker than GPT/Claude but still improves | F (html) |
| **Chain-of-Verification (CoVe)** | arxiv.org/abs/2309.11495 | ACL Findings 2024 | paper ACL | draft → plan verification Qs → answer independently (factored) → revise; reduces hallucination | Wikidata, MultiSpanQA, longform (FactScore) | n/a | Llama-65B few-shot | F (html via search) |
| **ALCE** (Gao et al., Princeton) | arxiv.org/abs/2305.14627 ; github.com/princeton-nlp/ALCE | EMNLP 2023 | paper ACL; repo unverified | Citation eval: citation recall (NLI entailment) + precision (irrelevant citations); AIS framework | ASQA, QAMPARI, ELI5 | n/a | best models lack complete citation support 50% of time (ELI5) | F (html via search) |
| **D-Bot** (Tsinghua) | arxiv.org/abs/2312.01454 ; github.com/TsinghuaDatabaseGroup/DB-GPT | VLDB 2024 | paper VLDB; repo unverified | DB diagnosis: doc knowledge extraction, tool retrieval (Sentence-BERT), tree-search RCA (ToT+reflection), multi-expert cross-review | 539 anomalies, 6 applications | **alert** (alert rules) | GPT-3.5/GPT-4; no local ≤30B | F (ar5iv via search) |
| **AIOpsLab** (Microsoft) | github.com/microsoft/AIOpsLab ; MLSys 2025 PDF | MLSys 2025 | repo unverified (Microsoft) | Cloud-ops agent framework: deploy/inject-fault/workload/telemetry; detection/localization/RCA/mitigation; TTD/TTM/steps/tokens | 100 problems (48 evaluated) | **alert** (fault + problem info) | GPT-3.5/4 agents; FLASH agent 59.3%, REACT 55.9% | F (PDF via search) |
| **KnowLog** | doi.org/10.1145/3597503.3623304 ; github.com/LeaperOvO/KnowLog | ICSE 2024 | paper ACM; repo unverified | Knowledge-enhanced PLM for log understanding (abbreviations + NL descriptions + contrastive) | 6 log-understanding tasks | n/a (log semantics) | small PLM, fine-tuned | A |
| **LogLLM** | doi.org/10.1109/tse.2026.3740394 ; github.com/guanwei49/LogLLM | TSE 2024/26 | paper IEEE; repo unverified | BERT + projector + Llama, regex preprocessing, QLoRA 4-bit, **supervised** sequence anomaly detection | HDFS, BGL, Liberty, Thunderbird | n/a (anomaly) | Llama (size unspecified), 4-bit QLoRA | F (TSE via search) |
| **LILAC** | doi.org/10.1145/3643733 ; github.com/logpai/LILAC | FSE 2024 | paper ACM; repo unverified | LLM log parsing + adaptive parsing cache (tree), ICL hierarchical sampling + KNN demos, cache refine | Loghub-2.0 (50M msgs, <3500 templates) | n/a (parsing) | LLM via API; cache cuts queries orders of magnitude | F (ACM via search) |
| **REMem** | arxiv.org/abs/2602.13530 | 2026-02 | unverified | Episodic memory: time-aware gists + (subject,predicate,object) facts + temporal qualifiers; agentic retriever; robust refusal | LoCoMo, REALTALK, Complex-TR, Test of Time | n/a (memory) | beats Mem0/HippoRAG2/Graphiti | A+ (sections via search) |
| **LongMemEval / V2** | arxiv.org/abs/2410.10813 ; arxiv.org/abs/2605.12493 | 2025 / 2026-05 | repo github.com/xiaowu0162/LongMemEval | Long-term memory eval: extraction, multi-session, temporal, knowledge-update, **abstention**; V2 adds env gotchas/premise awareness | 500 Qs / V2 451 Qs, up to 115M tokens | n/a (memory) | commercial assistants 30% accuracy drop | A+ |
| **A-MEM** | arxiv.org/abs/2502.12110 ; github.com/WujiangXu/AgenticMemory | 2025 | repo unverified | Zettelkasten agentic memory: dynamic indexing/linking, memory evolution | LoCoMo, DialSim | n/a (memory) | 6 foundation models | A+ |
| **Towards Agentic Investigation of Security Alerts** | doi.org/10.1109/bigdata66926.2025.11402161 | IEEE BigData 2025 | paper IEEE | LLM + predefined queries + constrained tools (SQL over Suricata + grep); overview → select queries → extract evidence → verdict | Suricata logs, hypothetical IDS alert | **alert** | **Gemma 81%**, GPT-5-mini 100% malicious; benign 2/400 false-malicious | A+ (Table III via search) |
| **iThelma** | doi.org/10.1109/cns66487.2025.11195050 | IEEE CNS 2025 | paper IEEE | Playbook-driven hunt-script generation/validation in sandbox, consensus voting, co-occurrence scheduling | not stated in abstract | **CTI** (human playbooks) | not stated | A |
| **Threat-Knowledge-Augmented Attack Investigation** | arxiv.org/abs/2509.01271 | 2025-09 | unverified | Kill-Chain-aligned threat knowledge base, stage-aware units, iterative retrieval + causal reasoning → report | 15 scenarios, 4.3M events, Win/Linux | **CTI** | TPR 97.1%/FPR 0.2% vs ATLAS 79.2%/29.1%; model not stated | A |
| **Sec-Gemini / Timesketch AI agent** (Google) | elie.net/talk/autonomous-timeline-analysis-and-threat-hunting-an-ai-agent-for-timesketch | Black Hat USA 2025 | **closed product** | Autonomous timeline analysis + hunting "without needing predefined attack signatures"; Timesketch AI Panel | 100 real-world compromised systems | **alert/incident** (compromise given) | not disclosed; claims high recall/precision (maker claim) | A (talk page) |
| **Eval audits** (see §2.3) | arxiv.org/abs/2609.33532 ; arxiv.org/abs/2608.01454 ; jasondliu.com/papers/sp25-wwtawwtal.pdf ; usenix.org/system/files/usenixsecurity25-bilot.pdf | 2025–2026 | various | Audit provenance-IDS evaluation: label choice, neighbourhood credit, checkpoint leakage, synthetic background, initialization variance | DARPA TC/OpTC, ATLAS | n/a | n/a | A+/F (sections) |

**Reading of the table (strict):** the only `nothing` row is the Cyber Defense Benchmark, and it is a
*benchmark that models fail*, not a working hunter. Every working system is `alert`/`anomaly`/`CTI`
seeded. **[inferred]** The field has converged on *investigation given a seed*; cold-start discovery
over a heterogeneous estate is open. Our project is on the open side, which is why our own history
(R1 statistics-only, R2 notables) keeps failing — we are attempting the unsolved part, and the
solved part (investigation) is what we should borrow.

---

## 2. Read the real thing (deep reads, with quotes)

### 2.1 Cyber Defense Benchmark — our exact task, and everyone fails it
*Opened: abs v3 (full) + body via search-extracted PDF; numbers below marked by version.*

The task is ours: "given a database of raw Windows event logs with **no guided questions or hints**,
identify the exact timestamps of malicious events" (v3 abstract). Mechanics (body): in-memory
SQLite, 75k–135k records, 1–5% malicious; each turn the agent executes a SQL query (≤10 result rows)
or submits timestamps; episode ends on all-correct, **50-query budget**, or give-up; scored
CTF-style against **Sigma-rule-derived ground truth** (Sigma is used *only to label ground truth for
scoring*, not as the detector — the same scorer-plane-only role our labels play).

Results (v3 abstract, authoritative): best model **Claude Opus 4.6 submits correct flags for only
3.8% of malicious events on average**; **no run across any model ever finds all flags**; passing =
≥50% recall on *every* ATT&CK tactic; the leader clears that on **5 of 13 tactics**, the other four
on zero. The body leaderboard (earlier version, *version-uncertain*) reports a Coverage Score
(narrative-step coverage) of Opus 4.6 **0.55**, and open-weight **Kimi K2.6 0.20, Qwen3.6 Plus 0.19,
MiniMax M2.7 0.15, DeepSeek V3.2 0.10** — all far below frontier, and these open-weight models are
*huge* MoE, not our 17–25 GB 4-bit class. A key qualitative finding (body): "agents **observe more
malicious events than they explicitly report**" (Opus 4.6 observes ~159 flags, submits ~113) — an
*attribution/reporting* failure, not only a search failure. Limitations (body): single-rollout,
Windows-only, zero-shot prompting (no RL), per-chain attribution not done; an "alert-augmented"
setting is proposed as *future work*.

**Fit / cost:** this is the strongest external evidence that our cold-start ambition is at the
frontier of difficulty, and that **coverage + reporting** (not query mechanics) is the binding
constraint. It is Windows-only and ~100k rows — *easier* than our multi-host, multi-source,
millions-of-events estate. Licence CC BY-NC-SA 4.0 (non-commercial, share-alike) → **idea only**,
and no repo was found. **[inferred]** Our 26B seat will not beat these numbers; the honest target is
quiet-step recall on a bounded estate, measured strictly, not "find everything."

### 2.2 ExCyTIn-Bench / SecRL — the closest forkable code (MIT), but alert-anchored QA
*Opened: full arXiv html + cloned repo `microsoft/SecRL` @ `a1b234f7` (MIT, verified LICENSE).*

The actual agent prompt (`secgym/agents/baseline_agent.py:16-29`, commit `a1b234f7`):
> "You are a security analyst. You need to answer a given security question by querying the
> database. The logs are stored in a MySQL database… Note there are more than 20 tables… you may
> need to explore the schema or check example entries… Your response should always be a
> thought-action pair: Thought: <your reasoning> Action: <your SQL query>… (1) execute[<your query>]
> (2) submit[<your answer>]."

The reasoning-model variant adds the grounding rule (`O1_PROMPT`, `:48`): **"DO NOT make assumptions
about the data that are not observed in the logs."** The environment (`secgym/excytin_env.py`) caps
results: `max_entry_return=15`, `max_str_len=100000`, `SET SESSION MAX_EXECUTION_TIME=30000`; on
overflow it returns *"Retrieved N entries. Displaying first 15 entries."* (`:251-258`) — the same
shaping/trimming discipline as our `hunt_v2.py` (40 rows / 6000 chars / "[more rows not shown]").
The `layer` flag (`:358-380`) switches `alert` (AlertEvidence/AlertInfo/SecurityAlert present) vs
`log` (those tables removed) vs `alert_only`.

Grading (`secgym/evaluator.py`): answer-correct → reward 1; else per-step decayed reward along the
gold shortest path, `discount_factor=0.4` (`:351-371`). The fuzzy judge **penalizes enumeration**:
"an overly large enumeration (>15 is the strict limit) that includes the golden answer and lacks
relevance… should be considered false" (`:25`), with the worked example that listing many IPs is
*incorrect* because "it will be hard to conduct further investigation" (`:46-48`). This is the same
**Quality-of-Attribution** principle as ORTHRUS (§2.3) and our rejection of the 795-member case.

A sample question (`secgym/questions/o1/v1/test/incident_5*.json`) confirms it is **alert-anchored**:
`context` = "A command and control behavior was blocked on host `vnevado-win10r`… process ID 1332…
`curl http://vectorsandarrows.com`", `question` = "What is the IP address associated with the Manatee
Tempest activity group…?", `answer` = a specific IP, `solution` = 2 steps, `start_alert`/`end_alert`/
`shortest_alert_path` given. The agent is *told the incident and asked a specific question*.

Numbers (paper Table 2, measured by the authors, GPT-4o judge, temp 0, max_step 25): Claude-Opus-4.5
**0.606**, GPT-5.1-high 0.582, Sonnet-4.5 0.487, o3 0.456, Llama4-17B-Mav **0.290**, Qwen3-235B-thinking
0.302, Qwen3-32B 0.182, **Phi-4-14B 0.085** ("barely solves any tasks"; Qwen-2.5-7B/Llama-3-8B similar,
omitted). Schema is *not* provided; Pearson(query-success-rate, reward) = **0.86**. Methods (Table 3):
ReAct+Reflect best at k=3 (0.563 GPT-4o); Expel best single-trial (0.390, 9 turns, 1.6× cost).
**Ablation (Table 4) is the load-bearing result for us:** raw+alert per-incident **0.260**, **raw-only
0.213**, alert-only 0.459; full 44-day history 0.248. Removing the alert tables *drops* reward —
"alert logs created with rules, heuristics, and ML-based detections are crucial for investigation."

**Fit / cost:** MIT code is copyable, and the agent loop + process reward + anti-enumeration judge
are directly reusable. But it is **QA toward a known answer from a given alert**, with no estate
orientation, no conjunction seeding, no malicious/ordinary hypotheses, and **no way to score "nothing
found"** — its reward is shortest-path-to-a-known-entity. The `log`-layer ablation is the closest it
gets to cold-start, and it still hands the agent a question + context. **[inferred]** Forking it
would give us a working SQL-agent skeleton but none of the seven missing pieces; we would rebuild
our design on top anyway. Borrow the skeleton + the enumeration penalty + the "Retrieved N / shown M"
receipt; do not adopt.

### 2.3 ORTHRUS + the evaluation audits — the proof discipline we must adopt
*Opened: ORTHRUS USENIX PDF (full via search); audits via search-extracted sections/abstracts.*

ORTHRUS's thesis is our thesis: near-perfect reported accuracy, yet industry won't adopt, because
**Quality of Attribution (QoA)** — "the amount of effort required from a human analyst to investigate
an IDS's detection output, uncover the root causes… and dismiss potential false alarms" — is terrible.
It names **three flawed evaluation strategies** (§2): *Neighborhood* (any node within 2 hops of a
ground-truth node counts as attack — ThreaTrace/FLASH/MAGIC), *Batch* (whole time-window scored —
KAIROS/EdgeTorrent), *Source* (all descendants of an attack source — R-CAID). All overestimate. The
authors manually re-labeled: where prior work counted **thousands** of malicious nodes, they identify
**41–123**; true prevalence is **1:10,000 to 1:1,000,000**. On E3-CADETS, ORTHRUS-full flags 48 nodes
(25 TP / 23 FP, precision **0.52**) vs FLASH 2,394 (13 TP / 2,381 FP, precision **<1%**). They use
**MCC + precision**, not accuracy/AUC/F1 ("a classifier that always predicts negatives could achieve
over 99% accuracy"). Detection mechanics: GNN encoder, **automatic anomaly threshold = max score on a
held-out benign validation day**, K-means (2 clusters) to split benign-anomalies from malicious,
15-min dependency-analysis window with backward/forward tracing to entry/exit nodes + criticality
score. Repo caveat (README): "original results could not be exactly replicated due to a missing
PYTHONHASHSEED affecting Gensim's Word2Vec."

The audits make this quantitative and damning:
- **"Where the Numbers Come From"** (arXiv 2609.33532, 2026-09): audits 9 implementations, runs 4.
  ThreaTrace CADETS: **7/994 = 0.0070** strict precision vs **12847/13690 = 0.9384** with neighbourhood
  credit. MAGIC CADETS precision **0.944 with ThreaTrace labels but <0.001 with ORTHRUS labels** —
  *the label set alone flips the score*. Removing test-label checkpoint selection lowers Attack
  Detection Precision by **0.16–0.33**. A buffer-reuse defect gave a linear encoder unintended
  degree-dependent inputs. Proposes six checkable "STRICT" reporting requirements.
- **"How Benchmarks and Evaluation Protocols Shape Conclusions"** (arXiv 2608.01454, 2026-08): pair
  ADP with **AP (primary ranking metric under imbalance), AUROC, MCC**; keep checkpoint selection and
  threshold calibration *independent of the held-out period* (temporal-leakage / data-snooping);
  **multi-seed** reporting (initialization variance); REAPr process-level labels + "contaminated"
  nodes excluded. Notes process-level labels can't distinguish failed actions / persistence / lateral
  movement from a compromised process's benign actions.
- **"What We Talk About When We Talk About Logs"** (Liu et al., S&P 2025): **synthetic background
  inflates True-Negative-Rate; conspicuous malicious activity inflates True-Positive-Rate**. DARPA
  TC/OpTC used automated workload generators (repetitive, near-identical provenance neighbourhoods);
  system tasks dominate background. Standardized labeling = forward-trace(root) ∩ backward-trace(impact),
  with a **Contaminated** label for ambiguous nodes withheld from test.
- **"Sometimes Simpler is Better"** (Bilot et al., USENIX Sec 2025): introduces ADP; single-threshold
  metrics bias by thresholding strategy.

**Fit / cost:** this is the strongest support for our own scoreboard discipline (PRACTITIONER_REVIEW
§2H "reachable ceiling / recall of reachable"; HUNTER_DESIGN §3.4 link-precision, quiet-step-recall,
benign-day-case-count, flip-fixture). **[inferred]** Our past "wins" (sampled-read, broken-key,
795-member case) are exactly the inflated-precision artifacts these audits expose. Adopt: own-label
strict precision *beside* any relaxed credit; AP/MCC over AUC/F1; multi-seed; benign-day count;
contaminated/not-observable exclusion; calibration never on the test period. Cost: a scoring-script
change, zero telemetry. KAIROS's "adjusted" Table V (manually reclassifying "fake FPs" as TP) is the
same move the audits forbid — report it, don't emulate it.

### 2.4 ProvSEEK — verification-first claim checking (but CTI-seeded, frontier-only)
*Opened: full arXiv html v2.*

Three agents (§IV): **Investigation** (interpret intent, gather initial evidence), **Follow-Up**
(close evidence gaps, bounded CoT, step budget increased *only* when prior outputs explicitly
recommend deeper probing), **Safety** ("ensures that the draft answer contains verifiable evidence…
if the answer relies on inconclusive, missing, or unverifiable evidence, it invokes the Follow-Up
Agent"). Three engines: CTI-RAG (extract IOCs from threat reports), System Data Retrieval
(provenance-aware, **type-specific SQL** for process/file/IP, duplicate collapse), Filtration
(autoencoder reconstruction-error rarity filter, threshold on held-out benign validation).

The verification contract (§V-B) is exactly our claim-checking rule:
> "artifact hypotheses must resolve to concrete node and edge identifiers, [so] the agent **cannot
> 'invent' a process or file without a corresponding row match**, and typed validators further
> prevent cross-type leakage (e.g., a file basename being misinterpreted as a process)."

The final report (Fig. 5) carries: Conclusion + confidence, observed TTPs, **Grounded evidence (edge
ids)**, **"Negative indicators (evidence not found)"**, Interpretation, Immediate actions — and
"Absence of known… payloads or the listed C2 IPs… **limits attribution strength to medium**." This is
our dead-ends-as-evidence + capped-confidence + `not_observable`, published. Tools (Table I):
Provenance SQL Explorer, Artifact Lookup, Event Lookup Resolver, Type-Aware Correlator, Summarizer,
CTI Retriever, Plan Generator, Follow-up Planner, Plan Validator, Safety Checker, Confidence Validator.

Numbers (authors, DARPA E3/E5+OpTC): +22%/29% precision/recall vs strawman + SOTA PIDS; +34%
contextual precision/recall for intel extraction; 1.42× tokens / 1.63× time for 50× DB. **Backends
ablation (§VI-F): GPT-4o, GPT-4.1, GPT-5 ONLY** — GPT-5 F1≈0.89–0.93, GPT-4o 0.75–0.78. "Thinking
capacity alone is insufficient; models that coordinate tool calls, respect role decomposition, and
adaptively modulate depth achieve the best trade-off." Implementation: smolagents + LangGraph,
PostgreSQL + ChromaDB + ada-002; wrappers "can be configured to use any compatible LLM endpoint (e.g.,
vLLM or Ollama)" — **but this was not evaluated**. Error analysis: context explosion, incorrect
correlation, hallucinated artifacts (2/50 on CADETS E5); "majority of errors… from LLM's limitation of
extracting relevant artifacts from threat reports."

**Fit / cost:** the Safety-Agent verification gate, type-aware correlation, negative-indicator report
and bounded follow-up are directly borrowable *ideas*. **Two hard limits:** (1) it is **CTI/IOC-seeded**
("Based on Drakon dropper attack artifact, was I attacked?") — the operator forbids IOC feeds as the
answer, so we take the *verification architecture*, not the seeding; (2) **shown only on frontier cloud
models** — no evidence it survives our 26B local seat. Licence CC BY-NC-ND 4.0 (no derivatives) →
**idea only**. **[inferred]** A separate Safety/verifier pass costs extra model calls; at 50–100 tok/s
on one M4 Pro we must budget it (our design folds verification into *code*, which is cheaper and
stronger — keep code-owned checks, add the *report-time* "drop sentences citing nothing" gate).

### 2.5 ANTEATER — filter-then-scrutinize, and our four failure modes named
*Opened: full SIGMOD PDF via search (upenn mirror).*

Architecture: **Filter** = lightweight flow-based anomaly detector (BERT semantic vectors + invertible
transformations, density estimation; low-probability tail = anomaly) reduces millions of logs to a
candidate set; **Scrutinize** = three LLM agents on the provenance graph built from filtered logs:
**A_explorer** (local one-hop exploration + preliminary labeling), **A_reconstructor** (evidence-based
reasoning: is this a meaningful attack fragment? → time-stamped narrative → infer node roles →
propose next node; verifies timestamp order is logically consistent), **A_manager** (maintains an
**investigation knowledge base**, non-redundant merge, re-validates new findings, supplies prior
knowledge to mitigate local hallucination). Thesis: "an attack is a combination of **anomalous system
behavior and malicious intent**" — the scrutinize stage distinguishes statistical deviation from
genuine intent.

It names **our exact challenges** (§4.2): (1) **Unknown Entry Point** (cold-start, no prior knowledge);
(2) **Context Window Bottleneck** ("even the one-hop neighborhood of a single high-degree node can
exhaust the context capacity"); (3) **Fallacies of Local Reasoning and Cascading Errors** (local
hallucinations "treated as facts for subsequent judgments… cascading errors"); (4) **Catastrophic
Forgetting** ("new information crowds out and overwrites early core clues"). Mitigations: entry =
**M highest in/out-degree nodes** → behavioral profiles → LLM ranks suspicion → depth-first;
**Tool_1** returns one-hop edges **sorted chronologically** and does **semantic compression** (merge
nodes with identical edge-property distributions, **keep a local mapping table** so labels resolve
back to original nodes); the knowledge base holds the story so the model never carries it all.

Numbers (authors): filter TPR **99.8%** / FPR **7.66%** (16 subsets); scrutinize reduces graph scale
for manual inspection **92.8%** while retaining **89.7%+**; **600× less token overhead, 40× fewer
request interactions** vs direct-LLM investigation; 3 LLMs tested, qwen-max-latest best. Crucial
honesty: **"the lack of explicit labels for 'benign anomalies' in all current public datasets makes
direct quantitative evaluation challenging"** — they evaluate indirectly (filter output mixes 18,373
true attack logs with 227,546 benign FPs; the investigation must isolate the true ones).

**Fit / cost:** this is the closest published analogue of our loop + case file, and it independently
derives our design's load-bearing choices (code/knowledge-base holds the story; chronological
entity-scoped reads; semantic compression; cascading-error prevention). The high-degree entry-point
seed is a *structural* cold-start candidate (like our Q1–Q4), but it sits **behind an anomaly filter**
— so it is anomaly-seeded, not pure cold-start, and the role list includes attack nouns ("C2 Server
IP, Dropper") which our §2.4 line forbids in decision code. **[inferred]** Borrow: the
semantic-compression-with-resolve-back trimming, the chronological one-hop tool, the
explorer/reconstructor/manager separation of *propose / verify / remember*, and the benign-anomaly
evaluation honesty. The "benign anomalies have no labels" gap is **our piece-7 problem too** — our
quiet-period / benign-day case-count metric is the right answer and is *not* standard in this literature.

### 2.6 ANCHOR + SherAgent — memory of normal, and adaptive broadening
*Opened: abstracts only (both).*

**ANCHOR** (arXiv 2609.36494) states our two judgement failures verbatim: "Direct LLM analyses of
local anomalous subgraphs **lack deployment-specific normal-behavior knowledge and validated attack
state** across evidence fragments. This can cause **unsupported attack interpretations of routine
activities** and **incorrect attribution of temporally dispersed evidence** to attack stages." Its
fix: **Deployment Context** = "environment-specific interaction and object baselines together with
high-risk security knowledge" (= our estate normal), and **Case Context** = "a **confidence-gated
Attack-Tracking Cache** to maintain investigation state across windows," correlating current evidence
with **high-confidence prior findings**. It "calibrates anomaly judgments by relation type and links
anomalous windows through rare relation-role patterns," preserving causal structure, temporal
boundaries and cross-window continuity. Evaluated on 6 DARPA E3/E5 (3 OSes), gains persist under a
fixed LLM backbone, full audit day at dollar-level API cost.

**SherAgent** (arXiv 2607.09176): built with a real SOC (billions of users) whose existing LLM workflow
triages tens of thousands of alerts daily. Iterative **"query-filter" backtracking**; to overcome
"fragmented causal chains caused by missing events, the system **dynamically calibrates query
conditions to broaden the search scope**," plus precision filtering and strategic node selection to
mitigate dependency explosions. +31.1% / +63.7% end-to-end investigation success vs legacy / SOTA;
**<$0.10 API cost, <4 min per investigation**; user study confirms reduced analyst overhead.

**Fit / cost:** ANCHOR's *confidence-gated* case cache + deployment baselines is the precise answer to
piece 4 ("memory of normal without becoming a suppression list"): baselines **calibrate** judgement,
the cache tracks **attack** state and only correlates **high-confidence** priors — it does not blanket-
suppress. This is sharper than our benign-memory sketch and worth adopting. SherAgent's
**broaden-the-query-when-the-trail-fragments** is exactly our adaptive window (HUNTER_DESIGN §1.3
"the window follows the story… widens when the trail thins"), independently validated in a real SOC.
Both are anomaly/alert-seeded and provenance-based; ANCHOR's backbone is unspecified, SherAgent's
cost is cloud-API. **[inferred]** Ideas adapt to our DuckDB/Splunk entity-scoped reads; neither is
forkable for our substrate. Licences: arXiv nonexclusive (repos not found) → idea only.

### 2.7 AbductionBench + ACH-for-LLMs + calibration — the judgement mechanism
*Opened: AbductionBench full html; PRISM/AgentCDM/EMR-ACH full via search; calibration full html;
ACH critical review abstract.*

**AbductionBench** (arXiv 2611.10705) is the empirical core for pieces 1–2. 27 datasets, 10 domains,
three evidence-delivery modes (static / passive / interactive). Eight LLMs incl. **Gemma-4-E4B/E2B and
Qwen-3.5-4B/2B served locally on vLLM** (our seat class). Findings:
- **Models rarely revise.** On AthenaBench (threat-actor attribution, passive), "in **78.5%** of the
  400 episodes the model names the **same actor at every turn**"; only 7 episodes go wrong→correct,
  2 correct→wrong; "final accuracy nearly equals first-turn accuracy… models **anchor on the
  explanation formed from the first evidence and do not update it**." (§4.10)
- **Relevance declines as the episode proceeds** (§4.9): relevant-action share falls Gemini-3.8-Flash
  52%→25%, Gemma-4-31B 46%→24%, GPT-5.6-Luna 37%→18%, Qwen-3.5 30%→<10%. "**A longer interview is not
  a more informative one**"; "a relevant first question is associated with a correct final answer."
- **CoT is not uniformly beneficial**; longer traces → lower accuracy; "**unresolved contradiction** is
  higher in incorrect chains from the very first steps… the earliest trace signal of an eventual
  error" (§4.8). Generation is harder than selection (art SCS 84.5 → Gen 38.2). Interactive/passive
  are hardest: cloud_opsbench best 10.0, **4 of 8 LLMs score 0.0**. Gemma-4-E4B averages 41.4 (IO) /
  47.8 (CoT); Qwen-3.5-2B last (25.4/27.2). Judge = gpt-oss-120b.

**ACH operationalized for LLMs** (this is the brief's starting name, and it is real and recent):
- **PRISM** (ACL 2026.acl-long.1056): four role agents — A1 Evidence Analyst (filter noise, extract
  evidence), A2 Investigative Profiler (**M.O.M.A** = Motive-Opportunity-Means-Alibi per suspect),
  A3 **Competitive Hypothesis Evaluator** (Heuer's ACH), A4 Final Adjudicator (verdict + confidence +
  reasoning). A3 builds a **consistency matrix M ∈ {C,I,N}^{|E|×|S|}** (Consistent / Inconsistent /
  Neutral) and an **Inconsistency Score Inc(s) = Σ_e I(M_e,s = I)**; the principle: "**a single piece
  of strongly inconsistent evidence (I) is more decisive for hypothesis rejection than multiple
  consistent evidence (C)**"; diagnostic evidence is C for one suspect but I for another. Tested on
  10 LLMs / MuSR; "PRISM… consistently outperformed existing general-purpose strategies across all
  models, with its effectiveness manifesting **regardless of model scale**."
- **AgentCDM** (AAAI 2026, arXiv 2508.11995): ACH-inspired hypothesis-evidence matrix, falsification
  ("least disconfirming evidence"), adversarial testing, report with rationale for rejecting
  alternatives; two-stage training (explicit ACH scaffold → curriculum removal; soft ACH reward =
  BGE-M3 cosine to the protocol). **Mistral-7B +29.3, Meta-Llama-3 +22.5** on MMLU-PRO; beats
  Qwen-7B-R1 (65.2 vs 58.0). Even zero-shot ACH prompting helps.
- **EMR-ACH**: ACH as evidence-matrix inference — analysis matrix A (article×indicator), influence
  matrix I (indicator×hypothesis), **diagnosticity d_j = Var_k[I_jk]** (variance of the influence row
  = how much the indicator discriminates), Score(h)=Σ d_j·A_ij·I_jh, argmax. **Contrastive indicator
  generation**: for each hypothesis pair, generate indicators that "strongly distinguish h_a from
  h_b." Multi-agent adversarial variant (advocate per hypothesis + judge). Inference-only.
- **sats4llms** (mattdot.github.io/sats4llms): "ACH requires **multi-step sequential LLM queries** — a
  single zero-shot prompt fails ACH because the task is fundamentally evaluative and depends on
  hypotheses being generated before evidence can be evaluated."
- **The honest negative:** the **ACH critical review** (Intell. & Nat. Security 2024,
  doi 10.1080/02684527.2024.2304934) finds ACH "has **little to no overall benefit on judgment
  quality, and may even harm it**" for *human* analysts (6 experiments). **Reconciliation
  [inferred]:** ACH's value for *humans* is unproven; the *LLM* gains (PRISM/AgentCDM) come from the
  **structure** — decomposition into sequential stages, explicit falsification, contrast, diagnosticity
  — not from ACH as a magic technique. We should borrow the structure and not over-claim.

**Calibration** (Just Ask for Calibration, EMNLP 2023, arXiv 2305.14975): for RLHF-LMs, **verbalized
confidence is better-calibrated than conditional logprobs** (~50% relative ECE reduction on
TriviaQA/SciQ/TruthfulQA); **generating and evaluating multiple hypotheses before confidence improves
calibration** ("considering the opposite", Lord et al. 1985); CoT does *not* improve verbalized
calibration; Llama-2-70B-chat is weaker than GPT/Claude but still improves over its logprobs. Metrics:
ECE, temperature-scaled ECE, **Brier score** (proper scoring rule), selective-accuracy AUC.

**Fit / cost:** this is the mechanism for our judgement failures and it maps 1:1 onto our design:
- Our mandatory **malicious + ordinary** hypotheses = PRISM A2/A3 and calibration's "consider the
  opposite." Our "attack only if a check outcome is **incompatible with the ordinary** explanation"
  = ACH's **Inconsistency Score** (one I beats many C). Our "checks whose result **differs** between
  the two explanations" = EMR-ACH **diagnosticity = variance** / PRISM diagnostic evidence.
- **AbductionBench proves the prompt alone won't do it** — models anchor and don't revise. Our
  check-outcome-driven REVISE (status changes *only* on a returned check) is the structural forcing
  that the benchmark says is necessary. Keep it; don't rely on "please revise."
- Our CLASSIFY `p` currently reads **logprob mass** (`hunt/judge.py` `_token_mass`, per HUNTER_DESIGN
  §1.1). The calibration paper suggests **verbalized p after stating both hypotheses** may be better
  calibrated on our RLHF/QAT seat — a concrete, cheap A/B (§6.1). Caveat: the paper's open-model
  (Llama-2-70B) results were weaker, so this is *unproven on our seat*.
- PRISM/AgentCDM gains hold at **7B–31B scale** → the structure survives small models, unlike the
  cold-start search task. Licence: paper ACL/AAAI; code unverified → idea only (the matrix is trivial
  to implement ourselves).

### 2.8 The provenance substrate (KAIROS / MAGIC / FLASH) + log foundation models
*Opened: KAIROS arXiv html, MAGIC USENIX PDF, FLASH IEEE, LogLLM TSE, LILAC ACM (full via search);
KnowLog abstract.*

These are **anomaly detectors, not hunters** — the brief allows anomaly scoring only as an *input* to
investigation, so their value to us is substrate, memory and evaluation, not detection.
- **KAIROS** (S&P 2024): streaming TGN/UniMP encoder-decoder, edge **reconstruction error** = anomaly,
  trained on benign only (attack-agnostic); **time-window queues** correlate suspicious nodes over
  time to catch low-and-slow; compact summary graphs. 100% recall on DARPA E3/E5/OpTC, precision
  0.438–1.0; the "adjusted" Table V reclassifies "fake FPs" (entities still compromised) as TP — the
  move §2.3's audits forbid.
- **MAGIC** (USENIX Sec 2024): masked graph autoencoder + KNN/KD-tree outlier; multi-granularity
  (batch + entity); **model adaption** for concept drift — analyst-confirmed feedback retrains, and a
  **discounting mechanism forgets the oldest embeddings** when memory grows. DARPA avg 99.91% recall /
  0.15% FPR; two-stage detection cuts false alarms 40/day → 24/day.
- **FLASH** (S&P 2024): **Word2Vec semantic encoder** over node attributes (process name, command line,
  file path, IP/port) + **temporal positional encoding** + GraphSage GNN; **embedding-recycling DB**
  keyed by a **Persistent Node Identifier (PNI)** that *abstracts away user/execution-specific info* so
  embeddings generalize across hosts; reuse requires Jaccard=1 neighbourhood match (84% hit rate).
  E3 labels taken from ThreaTrace (the inflated neighbourhood labels).
- **Log foundation models:** **KnowLog** (ICSE 2024) enhances a PLM with abbreviation/NL-description
  knowledge + contrastive learning for universal log representations (piece 6: field meanings).
  **LogLLM** (TSE) = BERT + projector + Llama, regex preprocessing (no parser), QLoRA 4-bit,
  **supervised** sequence anomaly detection (HDFS/BGL/Liberty/Thunderbird, F1 0.959). **LILAC**
  (FSE 2024) = LLM log parsing + **adaptive parsing cache** (tree, LCS-similarity refine), ICL
  hierarchical sampling + KNN demos; +69.5% template F1, queries cut orders of magnitude (50M msgs,
  <3500 templates). **LLM4Log** (TOSEM 2026) and "System Log Parsing with LLMs: A Review"
  (arXiv 2504.04877) are the surveys.

**Fit / cost:** for **piece 6** (many indexes/sourcetypes, no hand-written mapping): FLASH's **PNI
abstraction** + Word2Vec-on-attributes is the published way to learn entity identity that generalizes
across hosts without a per-source schema; LILAC's **adaptive cache** learns templates/field meanings
from data and refines them for consistency (our `cards.py` role-learning analogue); ProvSEEK's
**type-aware correlator** joins process→file→IP without cross-type leakage (our `resolve()`).
For **piece 4**: MAGIC's **forgetting/discounting** + ORTHRUS's **fresh-benign-validation threshold**
are the published anti-staleness mechanisms; ANCHOR's confidence gate is the anti-suppression mechanism.
**Hard limit:** these are GNN/PLM detectors on *kernel provenance graphs*, not LLM agents on Splunk raw
events; none is our hunter, and §2.3 says their detection precision is inflated. **[inferred]** We
adapt the *identity-abstraction, adaptive-cache, concept-drift-forgetting and strict-eval* ideas; we do
not adopt the detectors. LogLLM is supervised (needs labels) and sequence-anomaly only — it does not
express conjunction or meaning, so it cannot be our judge. Repos unverified licences → idea only.

---

## 3. The seven missing pieces — best idea, who uses it, evidence, fit, cost

**1. Judgement (weigh hostile vs innocent, and prove it helps).**
*Best idea:* **ACH-style falsification with a consistency matrix + diagnosticity, decomposed into
sequential stages, plus verbalized confidence after considering the opposite.** *Who:* PRISM (A3
C/I/N matrix, Inc(s)=ΣI, "one I beats many C"), EMR-ACH (d_j=Var_k[I_jk], contrastive indicators),
AgentCDM (scaffold→curriculum), Just Ask for Calibration (consider-the-opposite), ProvSEEK/ANCHOR
(confidence-gated, deployment baselines). *Evidence it works:* PRISM "regardless of model scale"
(10 LLMs, MuSR); AgentCDM Mistral-7B +29.3 / Llama-3 +22.5 (MMLU-PRO); calibration ~50% ECE reduction
(GPT/Claude; weaker on Llama-2-70B). *Evidence it's needed:* AbductionBench — models **don't revise**
(78.5% anchored) and **unresolved contradiction is the earliest error signal**; our own flip fixture
(`hunt/judge.py:37-43` itemwise yes/no, 0.9995 vs 0.0158 on identical `sudo` evidence, per
HUNTER_DESIGN §1.1). *Counter-evidence:* ACH critical review — no benefit for *human* judgment; the
LLM gain is from structure, not ACH per se. *Fit:* our TRIAGE (malicious+ordinary+separating checks)
and CLASSIFY (attack only if incompatible-with-ordinary) already implement this; add the explicit
C/I/N matrix + diagnosticity weighting and a verbalized-p A/B. *Cost:* prompt + a small scoring
function; one extra contrast payload per CLASSIFY; no new telemetry. **Nobody has proven this on a
26B local seat over a real estate — that is our §3.2 probe.**

**2. Coverage (orient, plan, avoid tunnel vision, know what you haven't looked at).**
*Best idea:* **structural cold-start seeds + consume the estate's OWN alert stream as a cheap seed +
adaptive query-broadening when the trail fragments + semantic-compression chronological entity tool +
a coverage ledger.** *Who:* ANTEATER (high-degree entry nodes, Tool_1 compression, knowledge base),
SherAgent (broaden scope on fragmentation), ExCyTIn (schema exploration; ablation shows own-alerts
help), our Q1–Q4 + readable set. *Evidence:* ExCyTIn raw-only 0.213 vs raw+alert 0.260 (alerts help);
SherAgent +31.1%/+63.7% success in a real SOC; ANTEATER −92.8% inspection scale, 600× fewer tokens;
AbductionBench relevance-decline (longer ≠ more informative) and Cyber Defense Benchmark coverage
failure (best 3.8% flags, observe>report). *Fit:* our estate summary + Q1–Q4 + readable-set narration
is the orientation; add (a) the index's own notable/alert events as one candidate source (the
PRACTITIONER_REVIEW §4 "consuming the index's own alert events is not a signature"), (b) adaptive
window that widens on a thin trail, (c) semantic compression with resolve-back for high-degree
entities, (d) a read/coverage ledger ("what I have not looked at"). *Cost:* code (aggregation +
compression + ledger), bounded extra queries. **Cold-start discovery itself is unsolved (Cyber
Defense Benchmark) — expect partial coverage; measure quiet-step recall honestly, don't promise all.**

**3. Claim checking (tie every sentence to rows a program can verify).**
*Best idea:* **verification-first gate — a claim must resolve to a concrete row/edge id or it is
dropped; "evidence not found" is first-class; measure citation recall/precision.** *Who:* ProvSEEK
(Safety Agent, "cannot invent a process or file without a corresponding row match", negative
indicators, capped confidence), ANTEATER (reconstructor verifies timestamp order + fragment validity),
ALCE (citation recall via NLI entailment + precision), CoVe (factored verification answered
independently of the draft). *Evidence:* ProvSEEK +22%/29% precision/recall and only 2/50 hallucinated
artifacts; ALCE best models lack complete support 50% of the time (the bar is low); CoVe FactScore
55.9→71.4. *Fit:* our design already drops model sentences citing no hit check-id and re-verifies
links at CLASSIFY; add a **report-time citation audit** (recall = every case sentence cites a hit
check; precision = no irrelevant citations) and keep the *code* (not a second LLM) as the verifier —
cheaper and stronger than CoVe's self-verification. *Cost:* a scoring pass over the case file; zero
telemetry. **Solved in principle (ProvSEEK/ALCE); unproven on our seat.**

**4. Memory of normal (remember the estate and prior verdicts without a suppression list).**
*Best idea:* **deployment-context baselines that *calibrate* judgement + a *confidence-gated* case
cache that *re-confirms* benign, never blanket-suppresses + explicit forgetting of stale embeddings.**
*Who:* ANCHOR (Deployment Context + confidence-gated Attack-Tracking Cache), MAGIC (model adaption +
discounting/forgetting), ORTHRUS (fresh-benign-validation threshold), REMem (episodic facts +
temporal grounding + robust refusal), LongMemEval (knowledge-update + abstention), MemoryAgentBench
(selective forgetting). *Evidence:* ANCHOR fixes "unsupported attack interpretations of routine
activities"; MAGIC adaption reduces FPR; LongMemEval commercial assistants drop 30% (memory is hard).
*Fit:* wire `notables/verdicts.py:226 record_verdict` (verified **no caller** in hunt/ at HEAD) to a
confidence-gated benign store; a recurring benign card opens with its prior verdict and needs **one
confirming check**, not a full loop (HUNTER_DESIGN §2.6); baselines calibrate, they don't gate.
*Cost:* one store + wiring; the danger to test is **a true attack that resembles a previously-benign
pattern must still be caught** (§6.3 falsifier). **The suppression-list failure mode is named in the
literature (concept drift / contaminated nodes) but no one has proven a benign-memory that is safe
against mimicry on a real estate — ours to prove.**

**5. Tools and prompts (what the model gets, shaping/trimming, long context, actual prompts).**
*Best idea:* **one read-only entity-scoped query tool + higher-level pivots (resolve, timeline,
value_class, first_seen) + chronological one-hop with semantic compression + "Retrieved N / shown M"
receipts + a check menu in the prompt + the case file holds the story.** *Who:* ExCyTIn (`execute[]`/
`submit[]`, schema exploration, 15-entry/100k-char cap, `baseline_agent.py:16-29`), ProvSEEK (12 typed
tools), ANTEATER (Tool_1/Tool_2, compression+mapping), D-Bot (tool retrieval, tree-search+reflection),
our `hunt_v2.py` (sql/report, 40 rows/6000 chars) and HUNTER_DESIGN §2.3 tool table. *Evidence:*
ExCyTIn Pearson(query-success, reward)=0.86 (valid queries are the bottleneck); ANTEATER 600× token
reduction from compression+filtering; D-Bot GPT-4 Acc 0.754 vs vanilla 0.351 (tools+tree-search help).
*Fit:* our tool set is already the union of these; add semantic compression for high-degree entities
and keep the **check menu** (HUNTER_DESIGN §2.7 turn 5 marks free-form check-choosing "26B-doubtful"
without it). *Cost:* code; bounded model calls. **The actual published prompts (ExCyTIn BASE_PROMPT,
ProvSEEK role personas, PRISM A1–A4) are quoted in §2 — copyable ideas, MIT only for SecRL code.**

**6. Many indexes/sourcetypes (field meanings, entity joins, one order, no hand mapping).**
*Best idea:* **learn field roles + entity identity from data (PNI-style abstraction / adaptive
template cache / type-aware correlation), join on value+role across sources, order by timestamp.**
*Who:* FLASH (PNI abstracts user/execution-specific info, Word2Vec on attributes, temporal encoding),
LILAC (adaptive parsing cache, consistency refine), KnowLog (abbreviation/description knowledge),
ProvSEEK (type-aware correlator, event-type resolver, no cross-type leakage), our `cards.py` role
learning + `resolve()`. *Evidence:* FLASH 84% embedding reuse across hosts (identity generalizes);
LILAC +69.5% template F1 with orders-of-magnitude fewer queries; ProvSEEK type separation reduces
ambiguity. *Fit:* our estate map (IP↔host↔zone↔account from logs that name both, e.g. machine-account
logons, Sysmon SourceHostname+SourceIp) is the PNI/type-aware idea on Splunk; the ainc7 hand hunt's
decisive joins were exactly cross-source value+role joins (transcript moves 6, 9). *Cost:* aggregation
queries (minutes on accelerated indexes; the SPLUNK_REALISM constraint that `tstats` sees only
index-time fields applies). **Solved as substrate (provenance/parsing literature); the cross-index
*meaning* join is ours to build — no published system does it on a Splunk estate without a schema.**

**7. Proof (benchmarks for unseen attacks AND quiet periods; how false alarms are counted).**
*Best idea:* **strict, own-label, node/step-level scoring with no neighbourhood credit; AP/MCC over
AUC/F1; multi-seed; temporal-leak-free calibration; contaminated/not-observable exclusion; AND a
benign-day / quiet-period case-count.** *Who:* ORTHRUS (QoA), the four audits (§2.3), AIOpsLab
(detection/localization/RCA/mitigation taxonomy, TTD), Cyber Defense Benchmark (cold-start Coverage
Score, ≥50%-every-tactic pass bar), ANTEATER (benign-anomaly honesty). *Evidence:* ThreaTrace 0.938→
0.007 strict; MAGIC 0.944→<0.001 on label swap; synthetic background inflates TNR (Liu S&P25);
Cyber Defense Benchmark all-fail. *The gap:* **no public benchmark scores quiet periods / benign-day
false cases for cold-start estate hunting** — ANTEATER explicitly says benign-anomaly labels don't
exist; Cyber Defense Benchmark is attack-only Windows; ExCyTIn is alert-anchored QA. *Fit:* our
scoreboard (quiet-step recall, link precision, benign-day case count, flip fixture, instrument-fault
findings, cold-vs-informed) is **ahead of the published benchmarks** on the quiet-period axis; adopt
the audits' strict-precision/AP/MCC/multi-seed discipline. *Cost:* scoring-script change. **"Nobody
has solved proof for unseen attacks AND quiet periods on a real multi-source estate" — and we can
show we looked: the closest (Cyber Defense Benchmark) is attack-only, Windows-only, ~100k rows.**

---

## 4. Where outside work supports / contradicts / improves our design docs

- **HUNTER_DESIGN_20261202.md §2.1 (chosen design A + C-seeds + B-priors):** *supported* by ANTEATER
  (filter→scrutinize, knowledge-base holds story), ProvSEEK (code/agent verification), SherAgent
  (adaptive broadening). The "model never holds the story — the case file does" (§2.7) is independently
  derived by ANTEATER's catastrophic-forgetting mitigation (§2.5).
- **§2.2 Q1–Q4 structural cold-start questions:** *supported* by ANTEATER's high-degree entry seeds and
  our own ainc7 transcript; *contradicted-in-degree* by the Cyber Defense Benchmark, which shows even
  frontier models can't cover a cold-start estate — so Q1–Q4 are necessary but **not sufficient**;
  expect partial coverage. The four questions are epistemics, not attack shapes — this survives the
  "no signature" line better than ANTEATER's role list ("C2 Server IP, Dropper"), which we should NOT copy.
- **§2.3 TRIAGE/REVISE/CLASSIFY (mandatory malicious+ordinary, separating checks, contrast non-cases):**
  *strongly supported* by PRISM A3 (C/I/N + Inc score), EMR-ACH (diagnosticity=variance, contrastive
  indicators), calibration (consider-the-opposite). *Improved by:* making diagnosticity **computable**
  (EMR-ACH d_j=Var) rather than asking the model to "prefer separating checks"; and **AbductionBench
  warns** the REVISE prompt alone won't force revision — keep status changes strictly check-outcome-driven.
- **§1.1 / judge.py:37-43 itemwise yes/no + logprob p:** *contradicted* by the calibration paper
  (verbalized p better than logprobs for RLHF models) and by our own flip fixture. The design already
  deletes the itemwise QUESTION; **add** a verbalized-p A/B (§6.1).
- **§2.6 benign memory / priors:** *improved by* ANCHOR's **confidence-gated** cache + deployment
  baselines (sharper than "attach prior verdict"), and MAGIC's forgetting. The anti-suppression
  requirement is exactly ANCHOR's "validated attack state" + the audits' "contaminated" exclusion.
- **§3.4 scoreboard (quiet-step recall, link precision, benign-day count, flip fixture):** *strongly
  supported* by ORTHRUS QoA + the four audits; *improved by* adding **strict own-label precision beside
  relaxed credit, AP/MCC, multi-seed, temporal-leak-free calibration** (§2.3). Our benign-day metric is
  **ahead of every published benchmark** (none scores quiet periods).
- **ORCACYBER_HUNT_PLAN / DEEP_DIVE_2/3 and HUNT_DESIGN_20261202.md (orca) §4.4 four seed shapes:**
  the Ultra2 design already records the orchestrator's rejection of these as hand-written (they
  generalize one attack family). *Outside work confirms the rejection:* ANTEATER/ExCyTIn seed
  *structurally* (degree, schema, alerts), not with attack shapes; PRISM/EMR-ACH seed *hypotheses*
  contrastively. The orca §4.2 PLAN/CLASSIFY/NAME prompts are the same shape as ProvSEEK's
  Investigation/Follow-Up/Safety — borrow the **separate verifier role**, not the attack-noun seeds.
- **PRACTITIONER_REVIEW.md §4 C1/C2 (value inventory, cross-source value-flow, case promotion):**
  *supported* by FLASH PNI / ProvSEEK type-aware correlator (cross-source identity) and LILAC
  (value/template lists). The "aggregate first, then read the localised slice exhaustively" is
  ANTEATER's filter-then-scrutinize and ExCyTIn's "aggregate first" prompt.
- **BULLY_CROGL_LESSONS §C (truth leaks, bench drifts from product, label noise):** *supported* by the
  audits' label-sensitivity (MAGIC 0.944→<0.001) and checkpoint-leakage findings — our LOFO +
  provenance-stamping + mechanical truth-strip is the right discipline, now with external validation.

---

## 5. Build, borrow or adopt

**Strongest honest case for ADOPT/FORK:** `microsoft/SecRL` (ExCyTIn-Bench) is **MIT**, actively
maintained (commit `a1b234f7`, 2026-08-27; ACESEvals RLVR harness 2026-08-26), and is literally an LLM
agent querying a SQL log database with a thought-action loop, schema exploration, result trimming, a
fine-grained per-step process reward, and an anti-enumeration LLM judge. One could fork it, swap MySQL
for our DuckDB/Splunk adapter, and reuse the agent loop + evaluator + RL harness. The provenance
systems (KAIROS/MAGIC/FLASH/ORTHRUS) are open-source and battle-tested on DARPA; ProvSEEK/ANTEATER/
ANCHOR are the closest in *spirit* (verification-first, case state, deployment context).

**Why that case fails (decisive):**
1. **Task mismatch.** SecRL is *alert-anchored QA toward a known answer*; its own ablation shows
   removing alerts drops reward, and it has **no mechanism to score "nothing found,"** no estate
   orientation, no conjunction seeding, no malicious/ordinary hypotheses, no quiet-period metric. Our
   task is cold-start discovery over a multi-index estate — the part SecRL doesn't do and the Cyber
   Defense Benchmark shows is unsolved. Forking gives a skeleton, not the product.
2. **Substrate mismatch.** The provenance detectors run on *whole-system kernel provenance graphs*
   (CADETS/THEIA/CLEARSCOPE), not Splunk raw events across many indexes/sourcetypes. We have no
   provenance graph; building one is a different product. And §2.3's audits say their detection
   precision is inflated — adopting them adopts the inflation.
3. **Seeding mismatch.** ProvSEEK/ANTEATER/ANCHOR/iThelma/threat-knowledge-augmented are CTI/anomaly/
   playbook-seeded. The operator forbids IOC feeds, signatures and attack-shape rules as the answer.
   We can borrow their *verification and memory architecture* but not their seeding.
4. **Hardware/model mismatch.** ProvSEEK is shown only on GPT-4o/4.1/5; ANTEATER on cloud qwen-max;
   SecRL's best open-weight 17B is 0.29 and Phi-4-14B 0.085; Cyber Defense Benchmark's open-weight
   models are huge MoE that still fail. **No external system is demonstrated on a 17–25 GB 4-bit local
   seat doing cold-start estate hunting.** The ACH-structure gains (PRISM/AgentCDM) *do* survive 7B–31B,
   which is exactly the part we should borrow.
5. **Licence mismatch for code.** Only SecRL is verified permissive (MIT). ProvSEEK is CC BY-NC-ND
   (no derivatives), Cyber Defense Benchmark CC BY-NC-SA (non-commercial), the rest unverified — so
   "fork the code" is mostly not available; "adapt the idea" always is.

**Recommendation: finish our own design** (HUNTER_DESIGN_20261202.md design A, with C's readable-set
narration as seed generator and B demoted to ordering priors), **borrowing the five mechanisms in §6.**
Our design already subsumes the solved investigation half and is *ahead* of the published benchmarks on
quiet-period proof. The external work's value is (a) independent confirmation that the architecture is
right, (b) five concrete mechanisms to add, (c) the strict-eval discipline, and (d) the sobering
evidence that cold-start coverage is the unsolved frontier — so we measure it honestly rather than
promise it. **Do not adopt or fork any external project.** The one codebase worth copying *from* (MIT)
is SecRL's agent-loop/evaluator skeleton and its anti-enumeration judge rule, re-homed onto our estate.

---

## 6. The short list (≤5, ordered by help; cheapest experiment on our existing harness + falsifier)

Harness = `hunt_v2.py` cold-start loop (one SQL tool, ~45 queries), the stored runs, the flip fixture
(identical `sudo` evidence, 0.9995 vs 0.0158), and the committed probe payloads
(`coding_task/scratch/probe_payloads/`, HUNTER_DESIGN §3.2). All experiments are offline re-analysis or
orchestrator-run model probes; none writes live state.

1. **Contrastive falsification verdict** (PRISM A3 C/I/N + Inc score; EMR-ACH diagnosticity=Var;
   calibration consider-the-opposite). *Experiment:* on the probe payloads, replace CLASSIFY with a
   mandatory {malicious, ordinary, per-check C/I/N matrix, verdict=attack only if a check is **I** with
   ordinary, verbalized p} + the two resolved-benign contrast cases; run on the two estates that
   misjudged (admin→"compromise", real download→"benign") and the flip fixture, through the real seat.
   *Shows it helps:* misjudgements correct AND flip fixture gives the same verdict cross-family.
   *Falsifier:* misjudgements persist, or the flip fixture still flips, or verbalized p is no better
   calibrated than logprob mass (Brier/ECE) on our seat.

2. **Verification-first claim gate + citation audit** (ProvSEEK Safety Agent; ALCE recall/precision;
   ANTEATER reconstructor). *Experiment:* add a report-time pass that drops any case sentence not citing
   a **hit** check-id and re-runs each link's fact query; score citation recall/precision on stored-run
   case files. *Helps:* recall rises (fewer unsupported sentences) with no loss of true steps; times/
   hosts copied wrongly are caught. *Falsifier:* the gate drops true evidence (recall falls) or lets
   wrong times/hosts through (precision unchanged) — i.e. code re-verification doesn't catch the errors
   the model actually makes.

3. **Coverage: own-alert seed + adaptive broaden + semantic-compression chronological entity tool +
   coverage ledger** (ANTEATER Tool_1/high-degree; SherAgent broaden-on-fragmentation; ExCyTIn ablation;
   PRACTITIONER_REVIEW C1/C2). *Experiment:* on the estate where two models tunnel-visioned on SSH/VPN
   noise and missed the Mac file-encryption, add (a) the index's own notable events as one candidate
   source, (b) a window that widens when a trail thins, (c) merge identical-distribution neighbours with
   a resolve-back map, (d) a "what I have not looked at" ledger; re-run within the same query budget.
   *Helps:* the missed host/source enters the top cases; quiet-step recall rises; budget unchanged.
   *Falsifier:* coverage of the missed source doesn't improve, or compression loses the decisive row,
   or own-alerts add only noise (the estate has no useful alert stream).

4. **Confidence-gated case memory + deployment baselines, re-confirm not suppress** (ANCHOR Case
   Context; MAGIC adaption/forgetting). *Experiment:* wire `verdicts.py:226 record_verdict` to a
   confidence-gated benign store; second ainc7 run after ~10 verdicts — mail-build/`king` candidates
   resolve in ≤1 confirming check; AND plant an attack that resembles a previously-benign pattern.
   *Helps:* second run cheaper on benign cards AND the mimicry attack still caught. *Falsifier:* the
   benign memory **suppresses a true attack** (the suppression-list failure), or the second run is no
   cheaper, or baselines gate rather than calibrate.

5. **STRICT proof discipline** (ORTHRUS QoA; audits 2609.33532 / 2608.01454; Liu S&P25; Bilot USENIX25).
   *Experiment:* re-score stored runs with **own-label strict precision beside neighbourhood credit**,
   AP/MCC (not AUC/F1), multi-seed, benign-day case count, contaminated/not-observable exclusion, and
   calibration never on the test period. *Helps:* exposes which past "wins" were inflated (the audits
   predict most are) and gives a comparable, leak-free board. *Falsifier:* our wins survive strict
   scoring unchanged (then the discipline isn't binding here) — but the external audits strongly
   suggest they will not.

---

## 7. Hard limits check

- **One M4 Pro / 64 GB, 17–25 GB 4-bit MoE, 50–100 tok/s, ≤30 min, no cloud at run time.** The
  investigation half (bounded read-or-choose calls, case file holds the story) fits: ExCyTIn uses
  ≤25 steps, ANTEATER cuts tokens 600×, SherAgent <4 min/investigation (cloud), ProvSEEK dollar-level/
  day (cloud). **[inferred]** Our 26B seat at 8k context can do NARRATE/TRIAGE/REVISE/CLASSIFY as
  bounded tasks (HUNTER_DESIGN §2.7 marks them 26B-plausible *with* the check menu and contrast); the
  cold-start *search* is the risk (Cyber Defense Benchmark). Multi-agent role decomposition
  (ProvSEEK/ANTEATER/PRISM) costs extra calls — on one seat at 50–100 tok/s, prefer **code-owned
  verification + a single report-time gate** over a second verifier model.
- **Frontier-only ideas, flagged:** ProvSEEK (GPT-4o/4.1/5 only), ANTEATER (cloud qwen-max), SherAgent
  (cloud API), Sec-Gemini (closed), Cyber Defense Benchmark leaders (cloud). **Survives small models:**
  ACH structure (PRISM "regardless of scale", AgentCDM Mistral-7B/Qwen-7B), calibration
  consider-the-opposite (Llama-2-70B improves, weaker), AbductionBench local Gemma-4-E4B/Qwen-3.5-4B
  (mid-pack — usable but not strong). **No evidence any cold-start hunter survives our seat** — that is
  the open question our §3.2 probe must answer.
- **Licences:** copy code only from **SecRL (MIT, verified)**. ProvSEEK CC BY-NC-ND and Cyber Defense
  Benchmark CC BY-NC-SA restrict the *text*; **ideas are adaptable from every paper**. All other repo
  code licences **unverified — check before copying**. No `.env`, no secrets, no live writes here.

---

## 8. Sources opened (all 2026-12-03) and depth

Full text/source opened (F): SecRL repo code (`a1b234f7`) + ExCyTIn arXiv 2507.14201 html; ProvSEEK
2508.21323v2 html; AbductionBench 2611.10705 html; Just Ask for Calibration 2305.14975v2 html;
ORTHRUS USENIX25 PDF, KAIROS 2308.05034 html, MAGIC USENIX24 PDF, FLASH IEEE 10646725, ANTEATER
SIGMOD26 PDF, PRISM ACL26 PDF, AgentCDM 2508.11995 html, EMR-ACH page, CoVe 2309.11495 html, ALCE
2305.14627 html, D-Bot 2312.01454 ar5iv, AIOpsLab MLSys25 PDF, LogLLM TSE, LILAC ACM, eval-audit
sections (2609.33532, 2608.01454, Liu S&P25, Bilot USENIX25) — via search-extracted full text.
Abstract/landing only (A): Cyber Defense Benchmark 2604.19533 (abs v3 full; body via search,
version-uncertain leaderboard), ANCHOR 2609.36494, SherAgent 2607.09176, KnowLog, ACH critical review,
REMem/LongMemEval/A-MEM (sections via search), BigData agentic investigation, iThelma,
threat-knowledge-augmented 2509.01271, Sec-Gemini talk page.
**Not opened / could not verify:** Cyber Defense Benchmark repo (none found) and full v3 PDF body
(webfetch rejects PDF; leaderboard numbers are version-uncertain); ANCHOR/SherAgent full bodies and
repos; licences of all repos except SecRL. These are listed in UNPROVEN below.

## RESULT
done — survey complete, all six parts answered, short list written; committed on lane branch.

## WHAT CHANGED
- `docs/hunt/HUNTER_PRIOR_ART_PAPERS_20261203.md`: new prior-art survey (papers & methods lane) — field table, 8 deep reads with quotes, seven missing pieces, design-doc reconciliation, build/borrow/adopt, 5-item short list, hard-limits check, sources-opened log.

## EVIDENCE
- Repo state: `git rev-parse --short HEAD` = `6d52a089d`; branch `lane/hunter-prior-art-papers`.
- Our-code claims verified at HEAD: `hunt/judge.py:37-43` QUESTION = "…Answer with one word: yes or no." + attack-noun list; `notables/verdicts.py:226 def record_verdict` with **no caller** in `hunt/` (grep); `relate.py:49 MAX_SEEDS=40`; `generators.py:31 NOTABLE_BUDGET=300`; `behaviours.py:69 BEHAVIOUR_TOTAL_EVENTS=400_000`.
- SecRL cloned outside worktree, `git rev-parse HEAD` = `a1b234f7a846133f08b7b5e1614c5c63b96f3b5c`, LICENSE = MIT; quotes read from `baseline_agent.py:16-29`, `excytin_env.py:251-258,358-380`, `evaluator.py:25,46-48,351-371`, sample `incident_5` question. Clone deleted after reading.
- Complexity census scope (`scripts/complexity_report.py:180,211,269`): code files `.py/.sh/.yaml/.toml/.mk`, blobs `.json/.jsonl/.csv/.log` inside `portal/` — a `docs/hunt/*.md` file affects **no gated metric**.
- Gates: see below (run after writing).

## ORCHESTRATOR RUNS
This is a research/docs deliverable; there is no live system to run for it. The orchestrator's next actions are judgement, not a command:
1. Compare this lane against the other two prior-art lanes (the brief says three run it).
2. The five short-list experiments (§6) are model probes / offline re-scores on the existing cold-start harness and stored runs — run them through the real seat per HUNTER_DESIGN §3.2 (`coding_task/scratch/probe_payloads/`, temperature 0, `tool_choice: none`). What shows success/failure is stated per item in §6.
3. If any short-list mechanism is adopted into product code, that is a separate build dispatch with its own live gate (`./scripts/smoke_stream.sh` if streaming; the §3.2 probe live through the Pipeline seat).

## UNPROVEN
- Every external number is the **authors' measurement**, quoted from the opened paper/repo, not re-measured by me; I ran no model, no benchmark, no live system.
- Cyber Defense Benchmark leaderboard/Coverage-Score numbers are from a search-extracted PDF body of **uncertain version** (v3 abstract differs: 3.8% flags / 5-of-13 tactics / 86 sub-techniques); I opened the v3 abstract in full but could not fetch the v3 PDF body (webfetch rejects PDF). The headline "all models fail cold-start" is consistent across versions.
- ANCHOR and SherAgent: **abstract only** — full bodies, repos and licences not opened; their mechanisms are quoted from the abstract.
- ProvSEEK/ANTEATER/ANCHOR survival on a **small local seat**: unproven (ProvSEEK explicitly GPT-4o/4.1/5 only). PRISM/AgentCDM small-model gains are on narrative/MMLU tasks, **not** cold-start estate hunting.
- Repo code licences except SecRL (MIT): **unverified** — marked "idea only / check before copying."
- Whether our 26B seat can do NARRATE/TRIAGE/CLASSIFY reliably: **[inferred]** from payload sizes and the design's replay, settled only by the §3.2 live probe (orchestrator).
- The short-list experiments' outcomes: none run here; each is a hypothesis with a stated falsifier.

## OPEN / RISK
- Scope: I covered my area (papers & methods) deeply and followed strong leads (ProvSEEK/ANTEATER/ANCHOR/SherAgent, ACH-for-LLMs, eval audits). I did **not** survey commercial closed "AI SOC" products beyond Sec-Gemini (other lanes may); Bully/Crogl are covered by our own docs, not re-surveyed.
- The field moves fast and several sources are 2026 arXiv preprints (AbductionBench, ANCHOR, SherAgent, Cyber Defense Benchmark, PRISM/AgentCDM) — peer-review status varies; I marked venue where known and preprint where not.
- ACH's human-judgment benefit is **contradicted** (critical review) while its LLM-structure benefit is supported (PRISM/AgentCDM); I reconciled this as "borrow the structure, don't over-claim" — the reviewer should keep that nuance.
- No product code, config, persona, port or `.env` was touched; only one new markdown doc. Working tree should be clean after commit. No gated complexity metric rises (docs are out of census scope).
- The doc names repo-relative paths (`hunt/judge.py`, `notables/verdicts.py`, etc.) verified to exist at HEAD, for the pre-push doc-path drift check.
