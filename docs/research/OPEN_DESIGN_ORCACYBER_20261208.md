# Open design — hunt, alert triage and compliance conversation (OrcaCyber 1.5)

Status: design proposal. No product code. Every external claim carries a link; every claim about this
repository carries `file:line`. Anything I could not verify is marked **unverified**.

---

## 0. Method and what I did

Order of work, as the brief asked:

1. **Outward first.** Papers with measured results in blind hunt, alert triage, agentic investigation,
   grounding and regulation reading; open-source harness code where the paper's repository was public
   (`microsoft/SecRL`); and practitioner material on benchmark hygiene.
2. **Then this repository**, read against that evidence: `portal/modules/security/core/{investigator,hunt,
   review,bully}`, `portal/modules/compliance/core`, `portal/platform/inference/router`,
   `config/portal.yaml`, `docs/hunt/`, and `git log` over those trees.
3. **Then** the orchestrator's notes (`APPROACH_*`, `DESIGN_*`, `coding_task/RESEARCH_EXTERNAL_ORCH_*`),
   separately, in §9.2, so that §9.1 is my conclusion and not a reaction.

One bias to declare up front: the strongest single document in this repository is
`docs/hunt/BOTSV2_DIAGNOSIS.md`, because it measures *where* a pipeline lost the attack instead of
scoring the end. The design below is largely an attempt to make that kind of receipt a structural
property instead of an after-the-fact audit.

---

## 1. External evidence

### 1.1 The decisive result: on a blind estate, recall is lost to coverage, not to ranking

ExCyTIn-Bench (ICML 2026, [arXiv:2507.14201](https://arxiv.org/abs/2507.14201), code
[microsoft/SecRL](https://github.com/microsoft/SecRL)) is the closest published analogue of the hunt:
an agent gets a starting alert and a SQL estate of 57 Sentinel tables, and must answer questions whose
ground truth is a path in an alert–entity graph. Numbers that matter here:

| Setting | Mean reward |
|---|---|
| o4-mini, base prompt | 0.368 (best of all models) |
| GPT-4.1 / GPT-4o / Gemini 2.5 Flash | 0.338 / 0.293 / 0.305 |
| **Qwen-3-32B, base prompt** | **0.182** |
| Phi-14B; Qwen-2.5-7B; Llama-3-8B | "barely solves any tasks" (reported as ≈0) |
| Llama-4-17B-Maverick | 0.290 |

So a 32B local model lands at roughly half of a frontier model's multi-hop investigation reward, and
7–14B models land near zero. **A 35B-A3B local model is not going to out-reason the frontier at
search.** Any design that asks the local model to *find* the chain by querying is fighting the
benchmark's own ordering.

The same paper's method table is more useful than its model table (Table 3, §4.2):

| Method (GPT-4o / GPT-4o-mini / o3-mini) | Reward |
|---|---|
| Base | 0.260 / 0.165 / 0.219 |
| + "Strategy" note on using the alert tables as an index | 0.273 / **0.290** / 0.259 |
| ReAct (few-shot from successful traces) | 0.354 / 0.274 / 0.250 |
| **Expel** — distil rules from a small train split, retrieve similar solved examples at inference | **0.390 / 0.311 / 0.265** |
| Strategy + best-of-3 | 0.473 / 0.418 / 0.382 |
| Strategy + reflect, ×3 | 0.505 / 0.440 / 0.394 |
| ReAct + best-of-3 | 0.563 / 0.423 / 0.378 |
| ReAct + reflect, ×3 | 0.563 / **0.452** / 0.414 |

Three readings, all load-bearing for the design:

- **Method beats model size.** GPT-4o-mini with ReAct+reflect (0.452) beats o4-mini base (0.368) and
  GPT-4o base (0.260). Spending a 3× compute multiple on a *small* model is worth more than a bigger
  model at 1×.
- **Retrieved exemplars help the weak model most** (+0.146 for GPT-4o-mini over its base, +0.130 for
  GPT-4o), at 1.6× prompt cost — but the multi-sample methods gain more still.
- **Structure in the prompt ("use the alert tables as an index") is nearly free and large for the weak
  model** (0.165 → 0.290, +0.125).

### 1.2 Why query-driven retrieval loses — the empty-result pathology

Two 2026 papers measure the failure precisely, and it is not "the model couldn't reason".

**Alert-Bench** ([arXiv:2612.08243](https://arxiv.org/abs/2612.08243), NeurIPS 2026) runs 24,960
investigations over 1,664 alerts with 5 strategies × 3 models, alerts and tool interface held fixed:

- "Attack-related alerts are dismissed more often as queries return more empty results." For GPT-4.1,
  ReAct's escalation rate falls from **86.5% with no empty results to 11.9% with two** (ρ positive in
  every model–scenario pair, all p<0.03).
- "None of the strategies separately checks whether its queries covered enough context before making a
  final decision."
- **Revision usually breaks a correct decision**: across the 12 runs with a revision stage, **86% of
  the decisions that revision changed were correct to begin with**; CoVe's revision lowers F1 in 6 of
  6 pairs; Self-Refine is last in 5 of 6 pairs.
- No configuration is best across models and scenarios; the oracle union of five configurations catches
  86–99% of attacks against 60–90% for the best single one.

**"From Investigation Failures to Reliable SOC Agents"** ([arXiv:2610.10608](https://arxiv.org/abs/2610.10608))
is the constructive half, on 1,247 alerts:

- Every one of five approaches missed **at least 40.4%** of attack-related alerts.
- No-record investigations produced 937 correct benign dismissals and **211 false-negative dismissals**
  — class prevalence makes "dismiss on empty" *look* accurate.
- Its fix, **AIDA**: require an explicit proposed decision *before* independent challenge, keep an
  append-only Investigation Ledger, challenge in a **separate reasoning context**, make **dismissal
  require stronger evidence than escalation**, and let a Judge ask for another round when evidence is
  missing. Result: **F1 0.958 vs 0.371–0.744** for the five baselines, false-negative rate **40.4% →
  3.1%**, escalating 18.4% of alerts.

AIDA is, structurally, what `core/investigator/challenge.py` already does (fresh sessions, explicit
ruling, asymmetric burden — see §2). The literature's best result is Portal's architecture. That is a
reason to keep it and stop rebuilding it.

### 1.3 Correlating events into an incident is a solved, unsupervised problem

The reason a SOC needs *cases* and not *findings* is that one intrusion produces many suspicious
events across many sources. Three proven families:

- **Provenance/causality graphs.** HOLMES ([S&P 2019](https://arxiv.org/abs/1810.01594)) correlates
  low-level suspicious flows into high-level scenarios: nine APT scenarios, perfect separation of
  attack vs benign subgraph scores on its dataset, and **no false alarms in a second two-week benign
  period**. NoDoze ([NDSS 2019](https://www.ndss-symposium.org/ndss-paper/nodoze-combatting-threat-alert-fatigue-with-automated-provenance-triage/))
  reduces false alarms by **86%** (314 → FPR 16% at 100% TPR) and shrinks the dependency graph by two
  orders of magnitude.
- **Graph alignment against a behavioural query.** Poirot ([CCS 2019](https://arxiv.org/abs/1910.00056))
  models hunting as inexact subgraph matching between a CTI-derived query graph (10–40 nodes) and a
  provenance graph: **9 of 10 DARPA TC scenarios matched on the first iteration**, all attacks detected
  "with high confidence, no false signals, and in a matter of minutes", and — the useful part — it
  detects *mutated* samples where isolated-IOC tools fail, because it matches relationships, not IoCs.
- **Co-occurrence PMI graphs over alerts.** iPACK ([arXiv:2302.09520](https://arxiv.org/html/2302.09520v1))
  learns static event–event relations from historical co-occurrence (PMI over sliding windows), builds
  a runtime event graph, and prunes "regular" events with the Kneedle knee-point test. No field map, no
  attack shape, no supervision. The caution is documented too: over-aggregation creates meta-alerts
  nobody can explain ([hdl.handle.net/10834/104437](https://hdl.handle.net/10834/104437)).

The transferable idea is the *graph*, not the kernel audit: entities are stable across sources and
schemas; field names are not.

### 1.4 Grounding: substring checks are the floor, entailment is the gate

- **ALCE** ([EMNLP 2023](https://aclanthology.org/2023.emnlp-main.398/)) defines citation recall (is
  every statement supported by its cited passages) and precision, verifies with an NLI model, and
  reports human agreement: Cohen's κ **0.698** for recall, and ALCE-vs-human accuracy **85.1%** for
  recall, 77.6% for precision. Even the best systems lack complete citation support ~50% of the time on
  ELI5. Reranking passages before generation gives the largest single citation-quality gain.
- **MiniCheck** ([EMNLP 2024](https://arxiv.org/abs/2404.10774)) trains 355M/770M fact-checkers on
  GPT-4-synthesised hard grounding data and reaches **GPT-4 accuracy at ~400× lower cost**
  (MiniCheck-FT5 770M: 74.7 BAcc on LLM-AggreFact, GPT-4-level). This is the local entailment model the
  orchestrator wants, and it fits in 64 GB with room to spare.
- **Extractive beats generative for attribution**: ALCE's own comparison shows closed-book citation
  recall collapses (26.7% for ChatGPT/ASQA) while copying spans keeps it near 74%; the fix for a
  transcription-bound local model is to make the *quote* the identifier (Portal already discovered this
  — see `citation_by_quote.py` in §2.5 — and it is the right call).

### 1.5 Compliance: typed obligations + closed-world coverage + deterministic comparison

- **ComplianceNLP** ([arXiv:2604.23585](https://arxiv.org/html/2604.23585)) — knowledge-graph RAG over
  12,847 provisions, multi-task obligation extraction (NER + deontic classification + cross-reference
  resolution), and MiniCheck post-verification. Gap-detection F1 **87.7**, grounding accuracy **94.2%**
  vs **83.7%** for GPT-4+RAG. Crucially the ablation table shows **LLaMA-3-8B+RAG at 87.9 obligation /
  83.5 gap F1**, within noise of GPT-4o+RAG (88.6 / 84.2): *the typed pipeline, not the model, is doing
  the work.* Removing MiniCheck costs ~0.5 gap F1 and 1.2 QA F1.
- **GapToCompliance** ([NLLP 2026](https://aclanthology.org/2026.nllp-1.38.pdf)) — taxonomy-driven,
  "deterministic rules handle the 68% of instances with clear negative evidence (achieving perfect
  accuracy on these); the LLM fallback correctly handles the remaining 32%". Gap-type F1 **0.831 vs
  0.533** for the strongest baseline (naive RAG). Its own diagnosis of why RAG fails is the sentence to
  remember: *"similarity-based retrieval cannot induce numerical comparison."*
- **Obligation extraction is reliable**: five legal-informatics experts measured precision **93%** in
  obligation filtering and **>99%** accuracy classifying obligation type, addressee and predicate
  ([CLSR 2025](https://doi.org/10.1016/j.clsr.2025.106230)). Regulation texts were decomposed into
  "obligation atoms" with duty-holder, object and required outcome — the same unit Portal's register
  already stores.
- **Decomposed binary judgement is the reliable shape**: CheckEval ([EMNLP 2025](https://aclanthology.org/2025.emnlp-main.796/))
  turns an open quality score into decomposed yes/no questions and raises inter-evaluator agreement by
  **0.45** (Krippendorff α 0.48 vs 0.08–0.09 for G-Eval/SEEval), reaching human-rater agreement (κ≈0.7).
  Per-obligation four-way determinations are that shape.

### 1.6 Measurement: most of our "failed approaches" may be noise

- **Run-to-run variance is the first confounder.** Anthropic's *Adding Error Bars to Evals*
  ([arXiv:2411.00640](https://arxiv.org/abs/2411.00640)) shows clustered standard errors can be **3×**
  the naive ones on real evals, and that paired comparisons are a free variance reduction. "7 action
  cases against a bar of 6" on a single run, with `temperature: 1.0` on the investigator seat, cannot
  distinguish a design from a coin.
- **Contamination is real for BOTS.** BOTSv3 answers are public and a dedicated audit site tracks
  per-model "answered from memory alone" with unreviewed items explicitly marked unknown
  ([botsbench.com/contamination](https://botsbench.com/contamination.html)). The correct methodological
  control is the one the 2026 memorization audit used for a different task: a **no-corpus** and a
  **wrong-corpus** control, where failure on a deliberately wrong corpus proves the model is reading the
  supplied text ([AACL 2026](https://doi.org/10.18653/2026.aacl-long.141): wrong-corpus collapses to
  0/12 while no-corpus still scores 4/4 — memorization dominates unless you test it).
- **Long context is not what the config says.** RULER
  ([arXiv:2404.06654](https://arxiv.org/abs/2404.06654), updated table) measures Qwen3-30B-A3B at
  **claimed 128K / effective 64K**, Qwen3-8B 128K/64K, Qwen2-72B 128K/32K — "almost all models fall
  below the threshold before reaching the claimed context lengths". A 262,144-token declared window is a
  *transport* limit, not a working budget.

### 1.7 The task itself: open-ended hunting is where agents collapse (read late, verified)

Found via the orchestrator's research note and verified at the abstract. **Cyber Defense Benchmark**
([arXiv:2604.19533](https://arxiv.org/abs/2604.19533), CC BY-NC-SA) is the closest thing to Portal's
actual task: a SQLite dump of 75,000–135,000 raw Windows events per episode, **no guided question**, flag
the exact malicious timestamps, 106 real procedures over 86 ATT&CK sub-techniques.

- Five frontier models, 26 campaigns: the best (Claude Opus 4.6) flags **3.8% of malicious events**; no
  run by any model finds all flags.
- Their pass bar is ≥50% recall on **every** tactic: the leader clears **5 of 13**, the other four clear
  **zero**.
- Their conclusion is the sentence the design has to answer: "current LLMs are poorly suited for
  open-ended, evidence-driven threat hunting despite strong performance on curated Q&A security
  benchmarks."

Two consequences, and they point in opposite directions from "let the model hunt harder":

1. **The gradable unit is a path against rows, not an open day.** Cotool's BOTSv3 reproduction is that
   shape: 59 published questions, GPT-5.1 and Claude Opus 4.5 at **65%**, at ~122–354 s and ~1.1–1.2M
   tokens per task ([cotool.ai](https://www.cotool.ai/blog/evaluating-gpt-5-1-claude-opus-4-5-and-gemini-3-pro-ai-agents-in)).
   ExCyTIn is the same shape at 0.37–0.61. Portal's own live result (7 key items in case 1 on a real
   attack day, unguided) is *better than the frontier benchmark says to expect*, which is either a real
   strength of the challenge design or a sign the keys are generous — and that is a measurement
   question, not an architecture question (§1.7, V10).
2. **The procedure has to be outside the model.** PEAK ([Splunk SURGe](https://www.splunk.com/en_us/blog/security/peak-hypothesis-driven-threat-hunting.html))
   separates a *baseline* hunt (learn what is ordinary) from a *hypothesis* hunt (write Actor, Behaviour,
   Location, Evidence before searching, then confirm or deny). Portal's investigator prompt is a
   baseline hunt and its verdict labels cases `act` as if a hypothesis had been confirmed. That is a
   semantic bug with a name, not a model weakness.

### 1.8 The strongest local-model result: the controller, not the model, runs the investigation

Also found late (orchestrator's note; abstract verified). **HESP**
([arXiv:2609.33446](https://arxiv.org/abs/2609.33446), code [lzwhehe/HESP](https://github.com/lzwhehe/HESP))
states the failure the brief describes — "small local models … probe without converging, never commit to
a verdict, or dismiss real attacks" — and fixes it by *holding the investigation procedure outside the
model*:

- a **ledger of competing explanations**, not one hypothesis;
- probes chosen by **expected information gain per cost** (read-only), not by the model's curiosity;
- **verdicts accepted only when current evidence supports them**;
- the **controller decides when to stop**;
- **every prediction is journalled before its observation** (kills hindsight, and makes a changed verdict
  a recorded disconfirmation rather than drift).

Measured: 4 pre-registered studies, 5 open-weight models (7B–72B), **7,272 audited episodes**;
Qwen2.5-7B **0.125 → 1.000** verified completion; information-gain ranking **+0.26 to +0.35 on every
model that concludes**; a controller-side stop lifts Llama-3.1-8B — which "never concludes on its own" —
from **0 to 0.917**. And the decomposition is the useful part: *what to probe* and *when to stop* are
different failures, and different small models have different ones.

This is the single most important result for a 64 GB Mac in this whole survey, and it does not appear in
any of the seven designs (the orchestrator's note says so; my own grep of `DESIGN_*` agrees). It changes
§3 below: Portal's loop is open by construction (`loop.py:329-353` "Learn what is ordinary… Explain what
each question will settle", budget `MAX_FREE_TURNS = 40` at `loop.py:28`), and its stop rule is
"budget exhausted or tired" (`loop.py:787`, `tired`), not "the evidence distinguishes the readings".

### 1.9 Prompt and pipeline optimisation is cheaper than fine-tuning

GEPA ([ICLR 2026](https://arxiv.org/abs/2507.19457)) evolves prompts by reflecting on execution traces
and beats GRPO by 6 pp on average (up to 19–20 pp) with **4–35× fewer rollouts**, on Qwen3-8B and
GPT-4.1-mini, including a +9 pp cross-model transfer when optimised on the weaker model. For a local
35B, this means the prompt/pipeline can be tuned against a *scored* slice with cloud help at build time
(the hard constraint only binds the product, not the build), without touching weights.

---

## 2. Diagnosis of this repository

### 2.1 The 31.8k-line statistical path failed for a measurable reason, and the receipt exists

`docs/hunt/BOTSV2_DIAGNOSIS.md` (headline section) is unimpeachable as a measurement:

- the index holds **266,560,601 events across 104 sourcetypes**;
- the behaviour stage read **306,466** of them — **0.115%**;
- **21 of 24 admitted artefacts have zero events in that read slice**;
- and it classifies each loss as (a) source never carded, (b) carded but artefact outside the sampled
  windows, (c) behaviour carried it but no generator scored it, (d) scored but ranked below 100,
  (e) scoreboard missed it — finding that **no artefact is lost at (e)**: "the scoreboard's entity
  surface is sound; every artefact that reaches a notable's text is located".

That is the single most valuable sentence in the repository: **the ranking machinery is fine and the
sampling is broken.** It also matches the code's size distribution — `core/hunt/notables/` is 31,783
lines (`scoreboard.py` 3,423, `behaviours.py` 2,661, `relate.py` 2,642, `inventory.py` 2,022,
`sample.py` 1,817) against 8,208 lines for the investigator that actually found the botsv3 intrusion.
Git history agrees about effort: 278 commits under `core/hunt`, 19 under `core/investigator` — and the
19 are all from 2026-12-03 onward, each one a named failure mode (`4d545b307` "a broad case is checked
step by step", `17b3df169` "overturn an ordinary claim when a step breaks", `1fa0de491` "hold a case at
decide when step and case-level majorities conflict", `784b5a38c` "gate act on case effects").

### 2.2 The investigator is already the literature's best design; it is crippled by configuration

`core/investigator/challenge.py` implements, before the papers were read here, exactly AIDA's shape:

- fresh sessions per case, each with a rotated side (`_VIEWS` at `challenge.py:18-24`), no access to the
  lead's notes: "Another analyst, often wrong, wrote it… Treat it as made up until rows prove it"
  (`challenge.py:63-79`);
- **asymmetric burden of proof** — a hostile claim needs half its steps held, an ordinary claim acts if
  *any* step breaks (`_hostile_majority`, `challenge.py:329-336`); ordinary additionally requires every
  step supported or a recorded absence (`_cover`/`_ordinary_blocks`, `challenge.py:459-491`);
- **an effect gate**: only `effect` or `possible` outcomes can support `act` (`_outcome_gate`,
  `challenge.py:494-515`), added in `784b5a38c`;
- **empty results cannot file a case as ordinary** unless the query actually named the activity in a
  filter position and was not truncated (`_counted` at `challenge.py:438-457` and `loop.absence` at
  `loop.py:957-975`) — this is precisely the coverage check Alert-Bench says *none* of its five
  strategies performs.

That is why keeping this file is the highest-value decision available.

Three configuration facts do most of the damage, and all three are one-line:

1. **The investigator seat runs at `temperature: 1.0`** — `config/portal.yaml:2981-2995`
   (`security-investigator`, `context_limit: 262144`, `predict_limit: 32768`, `temperature: 1.0`,
   `top_p: 0.95`). The brief's "verdicts on broad cases change run to run" is not a property of the
   architecture; it is a sampling parameter. Nothing is measured stably at 1.0 with n=1.
2. **The prompt budget is computed from the transport window, not the effective one**
   (`loop.py:71-84`: `tokens = max(16384, (seat - answer) // concurrent)`, `* 3` chars/token). For the
   lead, `concurrent = 1`, so the budget is `(262144 − 32768) × 3 = 688 KB ≈ 229K tokens` — 3.6× the
   64K effective length RULER measures for this model class. Every long lead session is past the point
   where the benchmark says attention degrades.
3. **The three challengers all run on the lead's own seat.** `config/portal.yaml:2937-2943`
   (`challengers: 3`, `seats: []`, `max_cases: 12`), and `challenge.py:54-60` defaults `seats` to
   `[record["workspace"]]`. The code is honest about it — `render.py:233-260` prints "All 3 challengers
   answered as …, the investigator's own model: one model's reading, checked 3 times" — but honesty is
   not independence. Alert-Bench's oracle-union result (86–99% vs 60–90%) is an argument for *different*
   models, and the repo already has `foundation-sec-8b` seated as the security expert model
   (`config/portal.yaml:2205`).

`max_cases: 12` is the other half of the "7 action cases against a bar of 6" result: every case the
lead hands in is challenged independently and promoted locally. **There is no global capacity decision
and no cross-case merge beyond text-level linking** (`team.py:_link`, `_link_session` at `team.py:993-1040`).
A SOC bar of "≤6 action cases" is a *selection under capacity* problem, and the code has no capacity
objective at all.

### 2.3 The best-designed observation layer in the repo is not in the product path

`core/review/` (6,939 lines, 31 commits) is where the correct instincts live, and the brief is right
that it has no live track record:

- `review/content.py:1-12` — content terms chosen by **inferred role** (ACTION/PAYLOAD), with a
  documented rejection of `bully/behavior_values.py`'s ~60 hand-listed field names
  (`bully/behavior_values.py:32-44` is exactly the "field-name map in the decision path" the brief
  forbids). This is the replacement, written and argued.
- `review/calibration.py:1-12,36-54` — thresholds are **split-conformal quantiles of a benign null**,
  never typed constants: "flag a unit iff its score exceeds the (1−α) conformal quantile… the
  false-raise rate is then at most α by construction".
- `review/funnel.py:13-27` — and the argument for why the library defaults are unusable, measured: the
  shipped `discovery` constants "run over 6,605 benign-dominated synthetic units, flagged **81% of
  benign units** and ranked implants at chance (**AUROC 0.42–0.53**)".
- `review/grounding.py:1-14`, `review/intake.py:1-16` — claims must cite shown evidence and quote
  verbatim; per-source role maps instead of one window-wide map; identifier *values* resolved across
  sources.

It is imported only by `tools/review_mcp.py`, `review_eval/`, and (for a job-cancel exception class)
`hunt/executor.py` — not by the investigator or the hunt's decision path. **The calibrated, schema-free,
grounded layer is a side artefact of the product.**

### 2.4 The hunt's statistical decision path also has a structural blind spot the code review named

`docs/hunt/ORCACYBER_ULTRA_REVIEW_20261202.md:473-474`: "never rare no matter how rare its action is.
That is precisely the cloudobs case: **rare actions by common principals score nothing**", and
`:538` lists "rare action values — enum-field rarity" as "Missing (the cloudobs killer)". Meanwhile the
measurement plan it proposes (`:723-731`) already asks for the right things: member precision, cost,
events read, **read fraction per source**, coverage-of-identity. Those are the coverage metrics the
design below makes first-class.

### 2.5 Compliance: the right contract exists; the wrong gate is wired

Correct and worth keeping: `determination.py:1-26` (five determinations, `ABSENT` = "we read the corpus
to its declared boundary and nothing addresses this" versus `UNRESOLVED` = "could not decide", and
"Collapsing the two is what made the previous build report zero gaps against a real corpus");
`gate.py:1-22` (structural pre-analysis, "**No model call happens in this module**", applicability
first, reference/exception closure, constraint arithmetic); `coverage.py:1-14` ("Coverage by
enumeration… a `FULL` requires a quoted span from both sides that a deterministic checker can locate");
`reading_assembly.py:1-12` ("What replaces the top-k keyhole. Fifteen chunks out of two thousand… is not
a reading — it is a guess with citations attached"); `citation_by_quote.py:1-18` (the quote is the
citation, because "A 20-hex token in the output contract of a 26B local model IS a transcription task").

The weak link is the gate at the *end* of the pipeline. `portal/platform/inference/router/compliance_quotes.py:182-196`
verifies a quotation by **folded substring containment only**, and on failure it **removes the quotation
marks and keeps the sentence**, appending a footer notice (`_NOTICE`, `:29`). Three consequences:

- An unsupported sentence stays in the answer as plain prose. The reader learns that *some* quote failed,
  not which claim is now unsupported.
- Nothing checks that the sentence is *entailed* by the cited text, only that a substring of it appears
  somewhere in this turn's tool payloads (`_source_texts`, `:61-72`, concatenates every `text` /
  `verbatim_text` field of every source tool result — so a quote can be grounded against a passage the
  claim is not about).
- The "quote checks are substring-only" line in the brief is exactly this function. ALCE's NLI check
  (κ 0.698) and MiniCheck's 770M checker are the missing gate.

And the reason a fixed sampling setting "was lost when the seat changed" is visible in code:
`compliance/core/council.py:283-295` — for a workspace-addressed seat it passes `budget = temperature =
None`, i.e. *the module stops owning its decoding* and the workspace's value applies
(`auto-compliance: temperature: 0.7`, `config/portal.yaml:3061`), while `reading_transport.DEFAULT_TEMPERATURE = 0.0`
(`reading_transport.py:179`). The module has two owners of one parameter. A fix that lives in a workspace
is lost when the workspace changes; that is by design, and the design is the defect.

---

## 3. The design — hunt

Name it what it is: a **coverage engine with a reasoning head**. Five stages plus a probe controller,
each with a contract that a receipt can check. The organising principle:

> Code owns coverage, counting, structure and *what to probe next*. The model owns reading, naming and
> narrative. A model's silence never stands in for a negative; only the coverage ledger can.

### Stage 0 — Census and the Coverage Ledger (no model, seconds)

One query shape over the window, then per-index field discovery:

- event grid: `| tstats count by index, sourcetype, host span=1h` — the brief's own receipt says 5,886
  rows in **6.1 s** across 8,422,884 botsv2 events on 2017-08-24. This is cheap enough to run on every
  window of every index.
- field/cardinality: Splunk's `fieldsummary` per index (or per top-N sourcetypes) gives field names,
  distinct counts and top values **from the data**, not from a map. `fieldsummary` is already in the
  read-only command allowlist (`investigator/spl_guard.py:10`) but is used nowhere in the tree — the
  one place it appears is the allowlist.
- history: the same grid over the lookback window (30-day cap already implemented,
  `evidence_splunk.py:24,210`).

Output: **`CoverageLedger`** — for every `(index, sourcetype, host)` cell: events in window, events in
history, first/last seen, distinct-field count, the fields with their cardinalities, and a `read` flag
with the reason if not read. The ledger is a first-class artefact of the run (persisted with the
results) and every later claim is checked against it. This single object makes
`docs/hunt/BOTSV2_DIAGNOSIS.md`'s category (b) — "carded but artefact events outside the sampled
windows" — a *reported* condition rather than an invisible one, and it is what Alert-Bench says no
published agent has.

Cheapness matters: 82 indexes × one aggregate is minutes, not the 4 h the investigator spends, and it
is the only stage that can *promise* coverage.

### Stage 1 — Cell scoring, calibrated (no model)

Score cells, not events, using four schema-free signals:

1. **Temporal burst** — cell volume vs its own history (robust z or Poisson tail). Catches the "newest
   392 window tail misses it" problem by scoring the *cell*, not a sample of rows.
2. **Novelty** — `(cell, field, value)` seen in window but not in history; and its converse, a value that
   *disappears* (a scheduled job that stopped).
3. **Enum rarity** — rare values of low-cardinality fields derived from `fieldsummary`, which is the
   measured gap at `ORCACYBER_ULTRA_REVIEW_20261202.md:473` ("rare actions by common principals score
   nothing"). Cardinality comes from the data, so there is no field-name map.
4. **Cross-source divergence** — an entity present in a source where its historical source-share is ~0
   (the "same account, new kind of place" signal).

Thresholds are **split-conformal quantiles of a benign null** fit on a held-out benign slice, exactly as
`review/calibration.py:36-54` already implements, with α an operator setting and the calibration digest
recorded in the receipt. Not a typed constant, and not the shipped library defaults that
`review/funnel.py:24-27` measured at 81% benign flag rate.

Output: a ranked list of **candidate cells** with their evidence, and a documented **capacity K_cells**
(the operator's reading budget), plus an explicit `unscored` remainder count.

### Stage 2 — Entity expansion: where recall actually comes from (no model, free)

For every entity named by a scored cell or by a detection, and transitively for every entity the
expansion surfaces:

- `trace` the entity (free in the current tool, 20 per session, `loop.py:109-128`): every host, every
  source, first/last, count before vs inside the window, distinct prior UTC days.
- then enumerate **all** rows for that entity in-window, bounded per `(entity, source)` with the cut
  recorded — never silently sampled (`evidence_splunk.py` already refuses to hide a cut answer).
- link entity → co-occurring entities within a time adjacency window, with the **PMI/knee-point**
  scoring of iPACK to prune ubiquitous entities (the algorithm is 20 lines and unsupervised:
  [arXiv:2302.09520 §III-C](https://arxiv.org/html/2302.09520v1)).

This is the provenance-graph insight moved from kernel audits to Splunk's entity space, and it is why
recall is structurally different from today's: an attack is a chain, every hop is an entity the chain
already touched, and each hop's rows are fetched *completely for that entity* before the model sees
anything. The bound is the entity budget, and the bound is *reported*, so "we did not look there" is a
ledger line, not an absence of evidence.

This stage is also where signatures and detections are allowed in — as **seeds** (entities to expand),
never as the basis. That satisfies "signatures and detections may be an input, never the basis".

### Stage 2.5 — The probe plan: code decides what to probe and when to stop (§1.8)

This is the change the HESP result demands, and the one no current design has. Today the model navigates:
it chooses every query and decides when it is done (`loop.py:329-353`, stop at `tired`/budget,
`loop.py:787`). Replace *navigation* with a controller while keeping the model as the *judge*:

- **Hypothesis ledger.** The controller holds at most 3 competing explanations of a candidate (written by
  the model in one cheap call as PEAK's Actor/Behaviour/Location/Evidence), each with the observation
  that would distinguish it. A case's `act` is reachable only from a ledger entry written *before* the
  confirming search — PEAK's baseline-vs-hypothesis split (§1.7).
- **Probe selection.** Probes are enumerated by code from the coverage ledger and the entity graph (which
  cells, sources and entities remain unread for this candidate), each with a *cost* (Splunk seconds, rows,
  prompt bytes) and an *expected information gain* — the probability the outcome separates the top two
  explanations, estimated from the conformal calibration's per-cell rates, not from the model's opinion.
  The controller picks the best gain per cost.
- **Journal before observation.** Each probe's predicted outcome is recorded *before* the search runs and
  compared with the realised outcome. That is the anti-hindsight device: a verdict that flips after a
  probe is auditable as "the prediction failed" rather than as drift, and it turns the free-text
  "not settled / needed" field (`loop.py:259-330`) into a machine-checkable record.
- **Controller stop.** Stop when the ledger is resolved (one explanation survives every distinguishing
  probe) or when the best remaining probe's marginal gain falls below its cost — not when the budget runs
  out.

Evidence: HESP's decomposition — a controller-side stop lifts Llama-3.1-8B, which "never concludes on its
own", from **0 to 0.917** verified completion, and information-gain ranking adds **+0.26 to +0.35 on every
model that concludes** (§1.8; 7,272 episodes, 5 models). Portal's loop has neither, and the brief's "70% of
4 h in thinking tokens" is what an open loop costs.

### Stage 3 — The investigator reads dossiers (model; keep `core/investigator`)

The current loop is kept, with three changes:

- **Input changes from "query the estate" to "read this dossier and account for it".** Each candidate
  arrives with: its rows, its entity timeline (before/inside/after), the peer comparison for the same
  field values, and the coverage statement for each source involved. The model's job shrinks to the part
  it is good at — naming what happened, ordering steps, excluding the innocent explanation — and the
  70% thinking-token cost stops paying for retrieval. Stage 1's "Strategy" lesson
  (0.165 → 0.290 for the weak model, ExCyTIn Table 3) is the same effect.
- **Budget from the effective window.** `prompt_budget` (`loop.py:71-84`) must take a fraction of the
  model's *effective* context (RULER-measured, 64K for this class), not the transport window, e.g.
  `min(seat, effective) * 0.5`. A 262K declared window buys nothing and risks the degradation RULER
  measured.
- **Sampling is contract-owned.** `temperature: 0`, fixed seed, recorded in the receipt; the workspace
  may narrow but not override. The receipt already exists (`render.py:_receipt_line`, `a8204785c`).

The tool surface (`trace`, `more`, `case`, `finding`, `ruling` — `loop.py:109-330`) and the citation
machinery (`cited_rows`/`grounded`/`bears`/`unshown`, `loop.py:932-1150`) are kept unchanged: they are the
reason a claim can be checked at all. What changes is *who navigates*: Stage 2.5 chooses the probes, so
the model's `ruling` answers a probe whose hypothesis and predicted outcome are already on the record.

### Stage 4 — Adversarial check: keep, but make independence real

Keep `challenge.py` in full. Two changes, both small:

- **At least one challenger on a different model family** (`seats: ["security-investigator",
  "auto-security::security-expert-foundation-sec-8b"]` — the model is already seated at
  `config/portal.yaml:2205`). Rotate views across seats so no model is tied to a side (`_specs` already
  rotates; `challenge.py:114-130`). Rationale: Alert-Bench's no-best-configuration result and its
  oracle-union gap are direct evidence that error sets differ by model; a same-model triple estimates
  one model's consistency, not the truth. The code already prints the caveat
  (`render.py:233-260`) — make it not apply.
- **No same-context revision, ever.** Alert-Bench: 86% of revised decisions were right first; CoVe is
  last in 6/6. Portal's challenge *is* separate-context, which is AIDA's winning property; the rule
  should be written down so nobody "improves" it later into refresh loops.

### Stage 5 — Case assembly and capacity selection (code; the missing piece)

Not a judge model. An **incident graph over admitted facts**:

- Nodes: `(entity, time, source)` facts that at least one counted challenger's rows support, plus the
  case's claimed steps as edges.
- Merge cases that share a **distinctive** entity — `loop.distinctive` (`loop.py:1084-1092`) already
  computes "the rarer half of a case's names", which is the right merge key. This is the answer to
  "one attack is one case": today the lead is *told* that (`_case_tool` description, `loop.py:147-225`)
  but nothing enforces it.
- Rank the merged incidents by: (i) does the chain reach an **effect** (`outcome` in
  `challenge.py:494-515`), (ii) how many distinct sources and hosts the chain joins, (iii) temporal
  ordering (does the story have a progression rather than a coincidence), (iv) distinctiveness of the
  shared entities, (v) challenger vote margin.
- **Promote at most K**, where K is the operator's stated action-case capacity for the window (the brief's
  "bar of 6" is exactly this). Everything else is emitted as **context** with a one-line reason
  (`where: "context"` already exists in the verdict vocabulary, `challenge.py:517-580`).

Why this should move the needle: the current system has a per-case objective and no global one. "7 action
cases against a bar of 6" is not seven reasoning errors; it is one selection error made seven times. The
constraint-aware triage literature formalises exactly this — select alerts under capacity with asymmetric
error costs, not classify them
([arXiv:2611.05746](https://doi.org/10.48550/arxiv.2611.05746): PPO policy, Isolation Forest and an
autoencoder all satisfy a strict benign-escalation constraint at M=32 while prioritising *different*
alert clusters — complementarity, not redundancy).

### Memory: yes, but third, and as a ranking aid

The orchestrator's second conclusion (analyst-verdict memory is the missing piece) is half right, and the
evidence is specific:

- **What it demonstrably does**: retrieved solved examples + distilled rules is the best *single-shot*
  method in ExCyTIn (0.390 vs 0.260 base, GPT-4o; 0.311 vs 0.165, GPT-4o-mini), at 1.6× prompt cost.
  So the mechanism works and helps weak models most. Build it.
- **What it cannot do**: fix coverage on an estate the memories were not built on. All 24 botsv2 key
  artefacts are in botsv2; AIT (`wheeler`, `russellmitchell`, `santos`, `kyoushi_s1`) share no entities,
  no sourcetypes, no field vocabulary. A memory of "these shapes were hostile" transfers nothing about
  *where to look*.
- **What it can do harm**: in-context label noise and order sensitivity are well documented, and returns
  are non-monotone with more exemplars. Over-merging on remembered similarity is the failure the
  Norwegian alert-aggregation study warns about (a meta-alert nobody can explain).

So: three narrow uses, in priority order. (1) **Calibration prior** — proven/refuted verdicts adjust the
benign null per cell class, which is a *measured* quantity (`review/store.py` and `review/verdicts.py`
already record them). (2) **Challenger exemplars only** — a handful of proven/refuted pairs as few-shot
for the hostile/ordinary/step rulings, never for the lead's discovery, because that is where ExCyTIn's
gain is measured. (3) **Negative constraints on expansion** — a refuted entity/cell is not re-expanded
for N days, which saves budget. Never (4) "the memory says this is like a known attack" as a case's
support: that is a signature by another name.

---

## 4. The design — alert-driven triage

Same engine, different entry point, because the failure modes are the same and AIDA's win is a *control
flow* win:

1. **Seed** = the alert, its entities, its detector's own fields (roles, not names).
2. **Stage 2 expansion** from those entities, always including the *negative control*: the cell the
   alert came from, read, with the detector's own filter, in-window.
3. **Stage 3-4** read/check as above, with the triage bar: **dismissal requires stronger evidence than
   escalation.** Concretely, a `dismiss` is valid only if (i) the cell and each source the alert touches
   were read (ledger), (ii) a search that *keeps* the claimed activity as a filter term returned zero
   rows without truncation (`loop.absence` already demands this), and (iii) every entity the alert names
   was traced. Otherwise the outcome is `escalate` with `needed: <the missing observation>` — which the
   `ruling` tool already accepts (`loop.py:259-330`, `needed`).
4. **Trajectory receipt.** Persist the queries, the empty-result count, and the decision per alert. The
   single most predictive measured behaviour on the failure side is the empty-result count; a run that
   cannot show it cannot be diagnosed. Alert-Bench's closing recommendation is exactly this: "evaluation
   should examine investigation trajectories alongside final decisions".
5. **No revision stage.** If a second opinion is wanted, it is a *fresh* challenger (Stage 4), not a
   self-review of the same context.

Expected shape on the published numbers: AIDA 0.958 F1 / 3.1% FNR at 18.4% escalation is the ceiling to
aim at; the baselines' 40.4% FNR is what to expect if dismissal stays loose. Those are external numbers
on someone else's data — **unverified for us** until the verification plan in §7 runs.

---

## 5. The design — compliance conversation

Goal, restated as a contract: *every answer accounts for the full enumerated obligation set, quotes the
exact governing text, shows the answer depends on that text, and never reports "not found" for something
the store holds.* Five mechanisms, three of which already exist in some form, and one of which (the echo
gate) exists because the repository has already measured the case where the other two pass a wrong answer.

### 5.1 Scope is a query plan, not a retrieval

Given a question, code resolves a **target obligation set** by enumeration over the typed register
(standard → part → requirement → atom), optionally narrowed by an explicit address the user gave. Retrieval
(BM25/dense) proposes **operator-side** spans only. The governing side is never top-k.

Why: LegalBench-RAG ([arXiv:2408.10343](https://arxiv.org/abs/2408.10343)) grades retrieval of the
*minimal relevant legal span* over 6,858 human-annotated pairs and finds a naive method at k=64 reaching
recall 76.4 with **precision 1.29** — a window full of almost-relevant law is how citations get lost. And
the RIRAG-2025 shared task on a real regulatory corpus
([RegNLP overview](https://aclanthology.org/2025.regnlp-1.1/)) puts the best retrieval at recall@10 0.787
while 7–12B local generators reach only **0.33–0.43 RePASs** against winners at 0.97
([arXiv:2412.06009](https://ar5iv.labs.arxiv.org/html/2412.06009)) — the passage is *found* and the local
model still fails to answer *from* it. Portal's 6,000-character addressed read (`compliance_mcp.py:1813`)
is the right primitive; the change is that "never say not found for held text" must be a **coverage claim**,
and coverage can only be met by enumerating.

### 5.1b Where the atom is decidable, execute it instead of asking

GapToCompliance measured the split: "deterministic rules handle the **68%** of instances with clear
negative evidence (achieving perfect accuracy on these); the LLM fallback correctly handles the remaining
**32%**" ([NLLP 2026](https://aclanthology.org/2026.nllp-1.38.pdf)). Compliance-to-Code formalised 1,159
clauses as executable Python, and [Code-as-Auditor](https://arxiv.org/abs/2609.19199) argues the same
shape: formalise a provision once, separate applicability from compliance from effect, then execute.

NERC CIP is finite and slow-moving, so this is affordable *once per revision*: a numeric threshold
(`max_interval` vs `min_retention` — `gate.py:1-22` already does direction-aware comparison), a named
artefact's presence, a retention duration, an approval record. Those atoms are decided by code, with the
evidence cited by span. The model is asked only about the residual — whether a procedure's prose
discharges a duty — which is where the 32% lives. This is the same "keep and extend" as §5.1: `gate.py`
is already a no-model structural pass and should grow a decidable-atom executor, not be replaced by a
bigger prompt.

### 5.2 Answer = per-obligation determinations, rendered by code

For every atom in the target set, produce exactly one `Determination` (`determination.py:26`) with the
reason and the missing fact when `UNRESOLVED`. The model's turn is narrow: given the atom, the governing
span and the candidate operator span(s) — already assembled whole by `reading_assembly.py` — decide
`SUPPORTED / PARTIAL / CONTRADICTED / ABSENT`. That is the decomposed-binary shape CheckEval measured at
human-rater agreement (α 0.67 vs 0.08), and the shape ComplianceNLP shows an 8B model can execute at
GPT-4o+RAG quality (gap F1 83.5 vs 84.2).

Then **code renders the prose** from the determinations: obligation id, verbatim governing span, verbatim
operator span, determination, reason. The model does not write the citations. This removes the entire
class of defects `answer_contract.py:1-24` catalogues (7 regexes for a section id, 14 decisions of
"operator side", 30 of "valid address", all disagreeing) and the 20-hex transcription problem
`citation_by_quote.py:1-18` describes.

For an aggregate question ("what does R2 oblige / how do R2 and R4 interact"), the synthesis step is the
one place a larger model writes free prose — over the *already rendered* determinations, with citations
carried as tokens by code.

### 5.3 Gate: verbatim, then echo, then entailment, then drop — never de-quote in place

Four gates, in order:

1. **Verbatim** (existing, keep): folded substring against the cited section's text
   (`citation_by_quote.py`, `verbatim.py`).
2. **Cross-side echo** (new, and without it the next gate is dangerous): reject an *operator-side* span
   that is a near-duplicate of the governing span it is offered to satisfy. This is not hypothetical — it
   is measured on this corpus on three models: `config/portal.yaml:3186-3189` records the §A2 read test
   where `gemma4`, `Qwen3.8-27B` and `Qwen3.6-35B-A3B` each read 4/6 with the *same* two failures, one of
   which is "the policy's verbatim restatement of Part 5.2 cited as demonstration". A restatement is
   genuinely present in an operator document and genuinely entailed by the duty, so **both** substring
   grounding and a generic NLI checker pass it. Deterministic near-duplicate detection between the two
   spans (normalised token overlap / shingle Jaccard above a calibrated cut) is the only gate that
   catches it, and the answer must then say "the operator's text repeats the requirement" rather than
   "implemented".
3. **Entailment** (new): a local span-level checker decides whether the claim is supported by *the
   specific cited span*, not by the concatenation of every tool payload this turn — which is what the
   current code does (`compliance_quotes.py:61-72` collects every `text`/`verbatim_text` field of every
   source result into one set). Choose the encoder for licence and window, not brand: MiniCheck-FT5
   (770M, GPT-4-level on grounding, [arXiv:2404.10774](https://arxiv.org/abs/2404.10774)) is the reference;
   a long-context Hallucination-detection encoder with permissive weights may fit a multi-part requirement
   plus operator sections in one pass. ComplianceNLP prices the gate: without it, gap F1 −0.5, QA F1 −1.2.
4. **Drop and count** (new): a claim that fails the gates is removed from the answer body and counted, with
   the failure surfaced per-claim in the receipt. The current behaviour — `compliance_quotes.py:182-196`
   strips quote marks and keeps the sentence — leaves an unsupported assertion reading as narration, with
   one undifferentiated footer.

Two consequences worth stating. First, the *instrument* for "does the answer depend on the rule" is not
a correctness score: it is rule perturbation — remove, swap or negate the governing rule and hold the case
fixed — where most correct verdicts do **not** change ([Verdict Without the Rule, NLLP 2026](https://arxiv.org/pdf/2610.12313)),
and rule-grounded prompting did not reliably fix it. That is why this design renders from determinations
instead of asking the model to obey a prompt rule. Second, the echo gate is a *finding*: an operator
document that copies the standard is a real compliance gap ("restated, not implemented") that the current
pipeline reports as compliance.

### 5.4 Parameters belong to the module

`council.py:283-295` must stop passing `temperature=None` for workspace-addressed seats; the module states
its decoding, the workspace may only narrow (e.g. a lower `predict_limit`), and `settings_audit` fails the
lane when the served value differs from the declared one. That is one line and it is the whole story of
"the 11-27 quoting fix was lost when the seat changed the next day".

### 5.5 Latency

140 s for a two-requirement question is a *decomposition* problem: the current shape asks one model to
read everything and write everything. With per-atom determinations (≈6 atoms/requirement) batched 8 at a
time against the engine's batch limit (`hunt-reasoning: max_concurrent: 8`,
`config/portal.yaml:3022`), two requirements are 2 parallel calls + 1 synthesis. Publish the budget as a
measured target (p95 < 60 s) rather than a hope; the verification plan tests it.

---

## 6. Keep, replace, remove

**Keep (evidence-backed, do not rewrite):**

| Component | Why |
|---|---|
| `core/investigator/{loop,challenge,evidence_splunk,spl_guard,render,spl_time,spl_estate}` | AIDA's winning control flow, already implemented: separate-context challenge, asymmetric burden, effect gate, coverage-aware absence (`challenge.py:438-515`, `loop.py:957-975`). 19 commits of named live failures fixed. |
| `core/review/{calibration,funnel,content,intake,grounding,verdicts,store}` | Split-conformal thresholds, role-inferred content, cross-source entity values, deterministic grounding. Move into the path; this is the observation plane the design needs. |
| `compliance/core/{determination,gate,coverage,reading_assembly,citation_by_quote,answer_contract}` | The correct contracts: enumeration, no-model structural gate, ABSENT≠UNRESOLVED, quote-as-citation. |
| `investigator/spl_guard.py` | Read-only enforcement is a security boundary; keep untouched. |

**Replace:**

| Component | With | Why |
|---|---|---|
| `core/hunt/notables/*` sampling (`sample.py`, `spine.py`, windowed reads) | Stage 0 census + Stage 2 entity expansion | Its own diagnosis: 0.115% of events read, 21/24 artefacts never read, "failure is overwhelmingly upstream of ranking" (`BOTSV2_DIAGNOSIS.md`). |
| `bully/behavior_values.py` field map (`:32-44`) | `review/content.py` role inference | The brief forbids field-name maps in the decision path; the replacement is written and argued. |
| `compliance_quotes.py` de-quote-in-place (`:186-196`) | verbatim → entailment → drop-and-count | ALCE/MiniCheck evidence; current behaviour keeps unsupported prose. |
| `council.py` workspace-owned sampling (`:283-295`) | module-owned, workspace-narrowable | The lost-fix root cause. |
| Per-case local promotion | Stage 5 incident graph + capacity K | 7-vs-6 is a global selection failure; no capacity objective exists today. |
| Model-chosen probes and model-decided stop (`loop.py:329-353`, `tired` at `:787`) | Stage 2.5 controller: hypothesis ledger, EIG/cost probe plan, journalled prediction, controller stop | HESP: controller stop lifts a model that never concludes on its own from 0 to 0.917; +0.26–0.35 from information-gain ranking ([arXiv:2609.33446](https://arxiv.org/abs/2609.33446)). |

**Remove (from the decision path, not from history):**

- The `core/bully` cousin engine and its synthetic-emulation dependency as a *decision* input (26,558
  lines; "never ran on real data in production", brief §Why). Keep anything the review layer still
  imports (`artifact_graph`, `baseline`, `discovery` are used by `review/funnel.py:34-36`) as a library
  under the review plane, not as a product path.
- `_MODEL_TEMPERATURE` as a decision input (`council.py:61-63`) — the module states sampling; a model
  exception belongs in the seat config, audited.
- `temperature: 1.0` on `security-investigator` (`config/portal.yaml:2987`). One line; makes every
  stability claim falsifiable.

---

## 7. Verification plan — run before building

Each item is a command, a pass mark and a kill criterion. All are read-only and cheap; none needs the
product rebuilt. **These are proposed commands — I have run none of them** (the live stack is the
orchestrator's, per the worker contract).

**V1 — Is the census actually exhaustive?** (kills Stage 0 if not)
Run `| tstats count by index, sourcetype, host` over botsv2 2017-08-24; join against
`corpora/botsv2_keys/keys.jsonl`'s 24 admitted artefacts' carrier sourcetypes (the audit column in
`BOTSV2_DIAGNOSIS.md` already lists them). **Pass:** all 24 artefacts' `(index, sourcetype, host)` cells
appear in the ledger and the ledger's event total matches an independent `| tstats count` for the day.
**Kill:** any artefact cell missing → the census query/allowlist is wrong; fix before building anything.

**V2 — Does entity expansion recover the chain?** (kills Stage 2 if not)
For each of the 24 key artefacts, `trace` the artefact value and then its siblings, max 2 hops; count how
many of the attack's documented next-hop entities appear. **Pass:** ≥ 80% of hops reachable within 2 hops
from any key artefact. **Kill:** < 50% → the entity space is too sparse for expansion to carry recall;
fall back to Stage 1 cell scoring only.

**V3 — How much precision is "dismiss on emptiness" buying?** (the Alert-Bench test, on our data)
Run the current investigator on the botsv2 attack day plus 5 quiet days, once as-is and once with the
ruling prompt patched so `ordinary` requires the coverage statement (cell read + filter kept + non-
truncated). Compare action cases and attack recall. **Pass:** the coverage-strict variant holds recall
within 1 case and loses ≥ 1 action case on quiet days. **Kill:** recall drops more than 2 cases → the
system's precision is *entirely* emptiness-driven and the expansion stage must land first.

**V4 — Does revision help or hurt here?** (Alert-Bench predicts hurt)
3 seeds × {challenge as-is, challenge without the ordinary-correction branch (`challenge.py:389-437`)}.
**Pass:** the branch is neutral-or-better on 3 of 3 seeds. **Kill:** it is worse on 2 of 3 → delete the
branch.

**V5 — Is the verdict stable?** (measurement, not design)
Same case, 5 runs, temperature {1.0 (today), 0.0}. Report the distribution of `where` per case. **Pass:**
at 0.0, k=5 identical verdicts on ≥ 80% of cases. **Kill:** still unstable at 0.0 → the instability is
structural (challenger sampling/ordering), and Stage 4's cross-model seat is mandatory.

**V6 — Does compliance depend on the text?** (kills the "we are reading it" claim)
Use the published instrument, not a home-made one: **rule perturbation** — for 20 two-obligation
questions, run {rule present, rule removed, rule swapped with another requirement of the same standard,
rule negated}, case held fixed ([Verdict Without the Rule, NLLP 2026](https://arxiv.org/pdf/2610.12313)).
**Pass:** ≥ 80% of verdicts change under at least one perturbation and the change is in the right
direction. **Kill:** < 40% change → answers are priors; the pipeline is not grounding, and no prompt fix
saves it.

**V7 — Coverage over held text.** 10 multi-obligation questions; compare enumerated atoms to answered
atoms; also list every "not found" and check it against `compliance_sources`/store search. **Pass:** 100%
accounted (each atom has a determination), zero "not found" for text the store holds. **Kill:** any
"not found" for held text → the enumeration contract is not wired.

**V8 — Latency.** p50/p95 of a two-requirement question with the per-atom batching. **Pass:** p95 < 60 s.
**Kill:** > 100 s → the atom batch size or the synthesis model is wrong.

**V9 — Does memory pay?** 1 attack day + 3 quiet days, {with, without} proven/refuted exemplars, 3 seeds
each, paired standard error ([arXiv:2411.00640](https://arxiv.org/abs/2411.00640)). **Pass:** paired 95%
CI excludes zero on action-case precision at equal recall. **Kill:** CI includes zero → defer memory;
it is not the missing piece and should not be built before Stages 0-5.

**V10 — Is our hunt result partly memory?** (must run first; cheap)
No-tools control on the hunt seat: give the model the same window description and the same key-item
questions with **no Splunk access**, and count how many key artefacts it names from weights alone.
**Pass (clean):** ≤ 2 of 24 artefacts — then the botsv2 result is hunting. **Fail:** ≥ 8 of 24 → the
"7 key items in case 1" is partly recall, every botsv2 number must be re-read against a
post-cutoff or entity-obfuscated window (Cyber Defense Benchmark already time-shifts and
entity-obfuscates for exactly this reason, [arXiv:2604.19533](https://arxiv.org/abs/2604.19533)), and the
public BOTS record cannot grade a design.

**V11 — Does the controller beat the open loop?** (the HESP transfer test)
Same attack day, 3 seeds × 2 arms: (A) today's model-navigated loop; (B) Stage 2.5 controller with the
same model as judge. Report: verified cases, action cases, wall time, model tokens, and probes per
resolved hypothesis. **Pass:** (B) resolves ≥ as many key items with fewer probes or less wall time, and
(B) never ends a case without a recorded prediction for each probe. **Kill:** (B) resolves fewer items on
2 of 3 seeds → the controller's gain functions are wrong for Splunk; keep the loop and only take the
stop rule.

---

## 8. Build slices, each provable live in under a day

| Slice | What lands | Live proof |
|---|---|---|
| S1 | `CoverageLedger` from census + `fieldsummary`; receipt line | V1 on one day; ledger printed, cells match `tstats` |
| S2 | Entity expansion + PMI prune + dossier builder | V2; one dossier per artefact, hop coverage printed |
| S3 | Investigator reads dossiers (prompt/budget change, sampling pinned) | one attack day, 1 seed, 3 cases; receipt shows effective-window budget and temperature 0 |
| S4 | Incident merge + capacity K + `context` reason | attack day + 3 quiet days; action cases ≤ K, intrusion still case 1 |
| S5 | Memory append/read as calibration prior + challenger exemplars | V9 paired comparison |
| S6 | Compliance per-atom determinations + code-rendered answer | V6, V7 |
| S7 | Entailment gate (MiniCheck-class local) + drop-and-count | V6 before/after; ungrounded-claim count falls, unsupported prose disappears |
| S8 | Trajectory receipts + clustered-SE reporting in the eval harness | any run; the receipt reports it |
| S9 | Stage 2.5 controller: hypothesis ledger, EIG/cost probe plan, prediction journal, controller stop | V11 (A/B against the open loop); plus a replay of one held record showing every probe's prediction |

Order matters: S1 before everything (it is the coverage contract), then V10 before any botsv2 claim is
believed, S3/S4 before memory, S6/S7 before any compliance prompt work, S9 only after S3 shows the model
can read a dossier it did not choose.

---

## 9. Where I disagree

### 9.1 With the orchestrator's three conclusions

**(1) "The model-led investigator is where recall comes from, and the problem is promotion, stability,
time and memory."**
Half right, and the wrong half is expensive.
*Agree* that the investigator is where **case quality** comes from — it is the only path that has found a
real intrusion, and its control flow matches the best published design (§2.2).
*Disagree* that recall comes from it. The investigator's recall is bounded by the queries it thinks to
ask, and Alert-Bench measures that bound directly (empty results → 86.5% → 11.9% escalation; ≥40.4% of
attacks missed by *every* approach). Recall should come from **coverage** — census + entity expansion —
which is deterministic, cheap and provable (V1, V2). Give the model a complete dossier and its job
becomes judgement, which is what the method table says it is good at.
*Disagree* that stability is an architectural property: the investigator seat runs at `temperature: 1.0`
(`config/portal.yaml:2987`) and every stability claim is n=1. Fix the parameter, measure with k=5 and
clustered SEs, *then* decide whether promotion is unstable.
*Partially agree* on time/promotion: the 4 h / 70% thinking is a retrieval-cost symptom — Stage 2 removes
it — and promotion is a capacity problem with no capacity objective in code (Stage 5).

**(2) "Analyst-verdict memory (proven and refuted cases as cousins and contrast) is the missing piece."**
It is a real, cheap, measurable gain, and it is *not* the missing piece. ExCyTIn measures it as the best
single-shot method (+0.13 to +0.15 reward over base, best for the weakest model) — worth building. But
its gain is smaller than multi-sampling, it cannot transfer coverage across estates with no shared
entities, and ICL is fragile to label noise. Build it third (S5), as a calibration prior for Stage 1 and
few-shot for Stage 4, never as evidence for a case. If V9's CI includes zero, do not build it at all.

**(3) "Compliance should render answers from per-obligation structured judgements checked by code and a
local entailment model."**
**Agree**, and it is already half-built — `determination.py`, `gate.py`, `coverage.py`,
`citation_by_quote.py` are the right contracts. My only disagreement is about what is actually missing,
and it is three concrete things, none of which is "another prompt rule":
(a) the *conversation* path does not use coverage-by-enumeration — it retrieves, so "never say not found
for held text" is a hope, not a property;
(b) the gate is substring-only and *de-quotes in place* instead of dropping and counting
(`compliance_quotes.py:182-196`);
(c) the module does not own its sampling (`council.py:283-295`), which is why a fix vanishes on a seat
change.
With those three, the orchestrator's conclusion is right and the existing code is most of the answer.

### 9.2 With the other notes (read after drafting, per the brief)

I read `coding_task/RESEARCH_EXTERNAL_ORCH_20261208.md` and
`docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md` in full, `APPROACH_COMPLIANCE_HUNT_NEON_20261208.md`
by its headings and its §3/§5, and the seven `DESIGN_*`/`DESIGN_HUNT_BLEND` notes by headings plus a
targeted search for their distinctive claims (census, capacity, controller, memory, executable checks,
entailment). I have not read every line of the 766-line Kimi blend or the 494-line Carbon blend; where I
disagree with them below I am disagreeing with their stated headline claim, not with details I did not
read.

**What I got wrong, and changed because of these notes.** Two findings moved me, and both were found by
the orchestrator's note rather than by me:

- **HESP ([arXiv:2609.33446](https://arxiv.org/abs/2609.33446))** — I had designed a model that reads a
  dossier the controller assembled; HESP shows the *probe plan itself* must be outside the model
  (0.125 → 1.000 on Qwen2.5-7B; stop-rule lifts Llama-3.1-8B 0 → 0.917). That is now Stage 2.5 and V11.
  My §1 originally ranked "give the model a complete dossier" as the top method; HESP ranks "take the
  procedure out of the model" above it, and the evidence is stronger (7,272 episodes, 5 models, a
  pre-registered protocol). §1.8 is placed after §1.6 because I read it after drafting.
- **Cyber Defense Benchmark ([arXiv:2604.19533](https://arxiv.org/abs/2604.19533))** — 3.8% event recall
  at the frontier on the unguided task. I had argued from ExCyTIn that a 35B local model cannot match a
  frontier *search*; CDB says even the frontier cannot do the unguided task at all. That reorders the
  problem: the task must be made gradable (a path against rows), not merely made cheaper.

**The orchestrator's research note — agree on all four measurement items, disagree on the conclusion that
follows from them.**

- *Agree, strongly*: the no-tools BOTS control must come first (my V10), rule perturbation is the right
  compliance instrument (my V6, now citing Verdict Without the Rule instead of my home-made
  counterfactual), citations must be scored separately from correctness, and an external harness is
  better than keys we chose.
- *Disagree with one line*: "no design checks this" is true, but the note's framing — "our 7 of 7 may be
  partly recall" — understates the more likely explanation. Portal found 7 key items *in one case with
  row citations*, on data where a same-day 6.1-second aggregate is available; recall of BOTS answers from
  weights would not produce numbered Splunk rows. The contamination risk is real for a *no-tools* claim
  and for the *verdict* (hostile/ordinary), less so for the *rows*. V10 separates exactly these.
- *Disagree with the ranking of hunt methods*: the note puts HESP/AIDA first (right) and ANCHOR/OCR-APT/
  LARES as "we have not tried" (right), but it does not note that three of those five compute over **all**
  events and Portal's live path computes over **queries the model chose**. That is the coverage gap §2.1
  measures, and it is prior to method choice: OCR-APT's "statistics pick the subgraph, LLM narrates" only
  works if the statistics see every event, which is Stage 0.
- *Agree on compliance, and would go further*: "formalize each requirement once, reviewed offline, then
  execute" is the strongest available idea for a finite, slowly-changing corpus, and it is what makes
  "verdict without the rule" structurally impossible for the decidable atoms. My §5.1b adopts it, with
  GapToCompliance's measured 68/32 split as the budget.

**`APPROACH_COMPLIANCE_HUNT_20261208.md` — the sharpest code walk in the set; one claim I think is wrong.**

- *Agree*: the act rule is the bug, not the query path. `_hostile_majority` turning any broken `ordinary`
  step into `act`, and `_step_tally` counting rulings that `_counted` would reject, are exactly what the
  file:line evidence shows, and "delete the branch that turns any broken ordinary step into `act`" is
  right. `_step_tally` at `challenge.py:389-437` does indeed take the full roster while `_counted`
  (`:438-457`) filters — a real grounding asymmetry.
- *Agree*: the compliance chat path fails on the *contract* (the model may say "no results"; a tool
  message can be emptied to `""`; a quote can be absent from the receipt), not on the store, and the fix
  order (make the payload small → never substitute `""` → require a surviving quote) is correct.
- *Disagree on "rewrite the act rule and leave the rest"*: that treats the 7-vs-6 outcome as a labelling
  error. It is also a *selection* error — 12 cases × 3 same-model challengers with no global capacity
  (Stage 5) means a day with one intrusion and several genuinely suspicious-but-benign activities will
  produce actions for each. Fixing the label without a capacity objective moves the count from 7 to
  maybe 6 on this day and not on the next. My §3 Stage 5 is the missing half; V3/V4 test the label half
  first because it is cheaper.
- *Disagree on PEAK as "adopted as the meaning of `act`"*: adopting the *word* is not adopting the
  procedure. PEAK requires the hypothesis (Actor/Behaviour/Location/Evidence) written **before** the
  search; the current loop's prompt says "Learn what is ordinary" (`loop.py:329-353`) and the case is
  written *after*. My Stage 2.5 makes the ordering structural, which is the part that changes behaviour
  (HESP's journalled prediction is the same idea with a measurement behind it).

**The seven designs — where I agree, and the three places I think the field of them under-specifies.**

Agreement, and I would merge rather than compete on these:
- **Keep the investigator, the challenge roster, the row renderer and replay** (Carbon, Kimi, Neon, Sol,
  Claude, Hunt-blend all say it; my §2.2 gives the code and literature reasons).
- **A native, source-local census that does not pull a fixed raw-event sample** (Carbon's "small-source
  whole-read admission ≤500 window events" is the sharpest version; Neon's "cheap Splunk-side
  aggregations locate targeted windows, then pull candidate subgraphs" is the same idea).
- **Signatures and detections as leads, never verdicts** (all of them).
- **PEAK's baseline-vs-hypothesis split** (Claude, Kimi, Neon, Hunt-blend).
- **Per-obligation structured judgement, code gates, local entailment, extractive render** (Claude's Q1–Q4
  and Carbon's four-check bin are both ahead of my first draft; I have taken the completeness gate (Q3)
  and the echo gate idea from them).

Three places they under-specify, which is where I claim a contribution:

1. **A coverage ledger that every later claim is checked against.** Carbon and Neon both *localise* with
   aggregates; neither makes the localisation a persisted object with a per-claim check. Without that,
   "we did not look there" and "it is not there" remain indistinguishable at the end of a run — which is
   exactly the confusion `BOTSV2_DIAGNOSIS.md` had to be written to undo. S1/V1 is cheap and it is the
   precondition for every coverage claim in every other design.
2. **A capacity objective for `act`.** Every design aims at ≤6 action cases; none makes K an explicit
   input to a selection stage. Ranking is present in all of them (Sol's "≤1 quiet act", Carbon's merge
   weights); selection under a stated capacity is not. See §3 Stage 5.
3. **The controller-run probe plan (HESP).** The orchestrator's note says "All seven designs keep the
   model driving an open loop", and my grep agrees: none mentions HESP, information gain, or a controller
   stop. Given that this is the strongest measured result for 7B–72B local models on the closest task
   (triage), leaving it out is the biggest single omission in the set — larger than any of the
   ingredient differences between the designs.

And one correction to a sibling claim I checked: Carbon reports `config/portal.yaml:3188-3189` as the
Part 5.2 verbatim-restatement defect. It is real and it is *measured on three models in-repo*
(`config/portal.yaml:3186-3189`), which is why my §5.3 puts the echo gate before entailment. It is the
clearest case in the repository where a gate every design proposes (substring + NLI) provably passes a
wrong answer.

---

## 10. Risks and what would kill this

- **The census may be affordable but not free.** 82 indexes × 30-day history × per-index `fieldsummary`
  could be minutes-to-tens-of-minutes and heavy on the lab Splunk. V1 measures one day; add a per-index
  time budget and degrade to top-N sourcetypes by volume, recording the degradation in the ledger.
  If the ledger cannot be produced in < 10 min for a day window, Stage 1 must run on aggregates only.
- **Entity expansion can explode.** A common entity (a domain controller, a shared file server) expands
  to millions of rows. iPACK's knee-point pruning and a hard per-entity row cap with the cut recorded are
  the mitigation; V2 measures hop coverage, and the cap must be tuned on benign volume so that it is a
  precision/recall tradeoff we chose, not one we inherited.
- **A 35B-A3B may not be able to hold a long dossier even within 32K.** RULER says 64K effective for this
  class; that is a *retrieval* benchmark, not multi-hop reasoning. V5's stability test is the early
  warning: if k=5 verdicts disagree at temperature 0 on short dossiers, the model, not the prompt, is the
  ceiling and the answer is smaller per-call tasks (one step at a time), not a bigger window.
- **Stage 5's ranking is a model of what a SOC cares about.** K is an operator number and the ordering is
  a heuristic. It must be reported with its ordering so an analyst can disagree with it, and the ordering
  must be replayable (it is, if it is a function of admitted facts only).
- **Compliance scope creep.** The store holds one framework (NERC CIP) and the operator corpus. Everything
  here is written for "the store's enumerated set"; the moment a second framework arrives without atoms,
  §5.1's coverage claim silently weakens. Make "the store has atoms for this standard" a precondition the
  answer states.
- **The controller may not transfer.** HESP measured a controlled triage environment with simulated
  likelihood tables counted from LLM-free runs; Splunk's estate has no such tables, so Stage 2.5's gain
  estimates must be bootstrapped from the conformal calibration and will be rougher. V11 is the honest
  test, and its kill criterion keeps the loop if the controller loses.
- **The echo gate can over-fire.** A legitimate procedure that quotes the standard before adding its own
  implementable detail is not a gap. The cut must be calibrated on the operator corpus (a benign slice of
  genuinely-compliant procedures) and the finding worded as "restated; check for implementation", never
  as a verdict.
- **Entailment models fail quietly on long spans.** A 770M checker chunked sentence-wise can pass a claim
  whose support is spread across two sentences. Measure the chunking (ComplianceNLP's error analysis puts
  most residual errors on similar-provision confusion, which is exactly chunk-local).
- **Cost.** This design is cheaper than today (census is seconds, expansion is free traces, dossiers
  remove retrieval reasoning) but only if Stage 1's candidate list is genuinely small. If the calibration
  α is set loose, the model sees everything and nothing is gained.

---

## Sources

External, all read at the cited version:

- ExCyTIn-Bench — [arXiv:2507.14201](https://arxiv.org/abs/2507.14201), [microsoft/SecRL](https://github.com/microsoft/SecRL) (numbers from arXiv HTML v3, Tables 2–3).
- Cyber Defense Benchmark — [arXiv:2604.19533](https://arxiv.org/abs/2604.19533) (abstract verified; 3.8%, 5/13 tactics).
- HESP — [arXiv:2609.33446](https://arxiv.org/abs/2609.33446), [lzwhehe/HESP](https://github.com/lzwhehe/HESP) (abstract verified; 0.125→1.000, +0.26–0.35, 0→0.917).
- Alert-Bench — [arXiv:2612.08243](https://arxiv.org/abs/2612.08243) (Table 1, §5.3–5.4).
- AIDA — [arXiv:2610.10608](https://arxiv.org/abs/2610.10608).
- Constraint-aware SOC triage — [arXiv:2611.05746](https://doi.org/10.48550/arxiv.2611.05746).
- Verdict Without the Rule — [arXiv:2610.12313](https://arxiv.org/pdf/2610.12313).
- Code-as-Auditor — [arXiv:2609.19199](https://arxiv.org/abs/2609.19199); Compliance-to-Code — [arXiv:2505.19804](https://arxiv.org/abs/2505.19804).
- LegalBench-RAG — [arXiv:2408.10343](https://arxiv.org/abs/2408.10343); RIRAG-2025 — [RegNLP overview](https://aclanthology.org/2025.regnlp-1.1/); LeSeR — [arXiv:2412.06009](https://ar5iv.labs.arxiv.org/html/2412.06009).
- PEAK — [Splunk SURGe](https://www.splunk.com/en_us/blog/security/peak-hypothesis-driven-threat-hunting.html).
- HOLMES — [arXiv:1810.01594](https://arxiv.org/abs/1810.01594) (§VI-C, Table 11); NoDoze — [NDSS 2019](https://www.ndss-symposium.org/ndss-paper/nodoze-combatting-threat-alert-fatigue-with-automated-provenance-triage/).
- Poirot — [arXiv:1910.00056](https://arxiv.org/abs/1910.00056).
- iPACK — [arXiv:2302.09520](https://arxiv.org/html/2302.09520v1) (§III-C).
- ALCE — [EMNLP 2023](https://aclanthology.org/2023.emnlp-main.398/) (Tables 4–9).
- MiniCheck — [arXiv:2404.10774](https://arxiv.org/abs/2404.10774) (Tables 2–4).
- CheckEval — [EMNLP 2025](https://aclanthology.org/2025.emnlp-main.796/) (Table 2).
- ComplianceNLP — [arXiv:2604.23585](https://arxiv.org/html/2604.23585) (Table 2, ablations).
- GapToCompliance — [NLLP 2026](https://aclanthology.org/2026.nllp-1.38.pdf) (§5.2).
- AI Act obligation extraction — [CLSR 2025](https://doi.org/10.1016/j.clsr.2025.106230).
- RULER — [arXiv:2404.06654](https://arxiv.org/abs/2404.06654) (updated Table 3).
- Adding Error Bars to Evals — [arXiv:2411.00640](https://arxiv.org/abs/2411.00640).
- GEPA — [ICLR 2026](https://arxiv.org/abs/2507.19457) (Table 1).
- Foundation-Sec-8B — [arXiv:2504.21039](https://arxiv.org/html/2504.21039) (Tables 1–2).
- BOTS contamination audit — [botsbench.com/contamination](https://botsbench.com/contamination.html); wrong-corpus control method — [AACL 2026](https://doi.org/10.18653/2026.aacl-long.141).
- CAI (agent-framework-over-model evidence, CTF) — [arXiv:2504.06017](https://arxiv.org/abs/2504.06017) (Tables 2–4).
- Elastic alert triage: 60%→92% after rule investigation guide + 30 days of closure reasons — [25 Aug 2026](https://www.elastic.co/security-labs/alert-triage-agentic-soc-self-correcting-agents); "an empty result does not count as a completed step" — [3 Dec 2026](https://www.elastic.co/security-labs/blog/ai-alert-triage-auto-close-soc-cases); uncited-alert filter — [kibana#247965](https://github.com/elastic/kibana/pull/247965).
- BOTSv3 as 59 published questions, frontier 65% at ~1.1M tokens/task — [cotool.ai](https://www.cotool.ai/blog/evaluating-gpt-5-1-claude-opus-4-5-and-gemini-3-pro-ai-agents-in).
- Provenance IDS survey — [ACM CSUR 2022](https://dl.acm.org/doi/full/10.1145/3539605).

Taken second-hand from the orchestrator's note and not independently verified by me: Elastic's 92%
denominator, the Cotool token figures as a per-task average, and the Cyber Defense / HESP internal
tables beyond their abstracts (I verified the abstracts).
