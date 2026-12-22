# Open-source prior art for a signature-free hunter (2026-12-03)

Lane: open-source projects and their code. Pages and commits below were opened on 2026-12-03. Clones lived under `/tmp/prior-art-read` and were deleted after quoting. Nothing from this repository was put in a search. No downloaded code was run.

This is a reading, not a live hunt. "Helps on our estates" is unproven until the orchestrator runs the experiments in the short list.

## What we were looking for

A hunter that starts from nothing on a multi-index estate, asks separating questions, and files a case whose sentences a program can check. The current experiment is one local model, one read-only SQL tool, about 45 queries, raw `events(t, host, source, raw)` (`/Users/chris/projects/portal-5/coding_task/scratch/coldhunt/hunt_v2.py:23-32`, read only). The 2026-12-02 design (`HUNTER_DESIGN_20261202.md` in the ultra2 worktree, Part 2) chooses an investigating model, seeds it from an estate summary plus a readable set, and demotes labelled attacks to ordering priors. The operator's addendum (`coding_task/HUNT_DESIGN_ADDENDUM_20261202.md`) requires conjunctions across indexes, not a rule list. R2 (`coding_task/HUNT_PROBLEM_STATEMENT_R2_20261112.md` §1) still describes notables learned from labels. Where those two disagree, this note follows the 2026-12-02 design and the addendum, and says so.

Hard filter used below: a project that only triages an alert, or that only answers a question already pointed at the attack, is not our case. It can still lend a mechanism.

## 1. The field

Serious projects opened. "Starts from" is what the code does, not the marketing.

| Project | Opened | Last commit seen | Licence | What it really does | Tested on | Starts from |
|---|---|---|---|---|---|---|
| Timesketch log analyzer + Sec-Gemini client | [repo](https://github.com/google/timesketch), [dev note](https://timesketch.org/developers/log-analyzer-agent/), [BH PDF](https://i.blackhat.com/BH-USA-25/Presentations/Kantchelian-Autonomous-Timeline-Analysis.pdf) | `857504e` 2026-11-26 (clone). Release tag 20261014 on the tags page | Apache-2.0 for Timesketch. Sec-Gemini agent is not in the repo | Streams a sketch's events to an external agent; stores findings only when they name `record_id`s | Maker slides: one hard case, millions of logs. Not a quiet estate | A sketch, usually one host's timeline. Prompt asks "has this host been compromised" |
| microsoft/SecRL (ExCyTIn-Bench) | [repo](https://github.com/microsoft/SecRL), [v3 html](https://arxiv.org/html/2507.14201v3) | `a1b234f` 2026-08-27 | MIT | SQL agent over 57 Sentinel-shaped MySQL tables; reward on a given question | 8 incidents, questions from alert graphs. Authors' table | A question whose answer is a graph node. Not from nothing |
| Mulder | [repo](https://github.com/calebevans/mulder), [SANS press](https://www.sans.org/press/announcements/sans-names-the-five-winners-of-find-evil-2026) | `2ef9073` 2026-12-02 | Apache-2.0 | DFIR MCP: disk, memory, pcap. Findings refused unless `evidence_refs` are real successful tool-call ids | Find Evil! 2026, practitioner judges. Frontier model in the harness | A directory of evidence, not a live SIEM |
| TRUDI | [repo](https://github.com/nebulae/trudi) | `d7eca52` 2026-10-30 | MIT | Same contest class. A second model must state malicious and benign hypotheses; server gates refuse a confirmed finding with no hypothesize call | Same contest. Claude is the analyst in the README | A case question plus evidence. Can refute a planted briefing |
| HolmesGPT | [repo](https://github.com/HolmesGPT/holmesgpt), prompts at `b213f87` | `b213f87` 2026-12-02 | Apache-2.0 | SRE loop over logs, metrics, Kubernetes. Context spill, compaction, skills | Published numbers found are Kubernetes faults, not attacks | An alert or a human question |
| OpenRelik agents (ADK) | [repo](https://github.com/openrelik/openrelik-agents-adk) | `191f1ea` 2025-07-28 | Apache-2.0 | Manager delegates a forensic sub-agent. Prompt assumes an incident | No public result found in the repo | An incident report |
| mcp-for-splunk | [repo](https://github.com/deslicer/mcp-for-splunk) | `3cbcbdc` 2026-12-01 | Apache-2.0 | SPL tools: oneshot search, jobs, saved searches. No hunter loop | None claimed as a hunt | Whatever the client asks |
| Elastic Security MCP app | [repo](https://github.com/elastic/example-mcp-app-security), [docs](https://www.elastic.co/docs/solutions/security/mcp-app/elastic-security-mcp-app) | `f03e1f2` 2026-10-15 | Repo is a reference UI. AlertZero is product | Tools call Elastic APIs: alert triage, attack discovery, an ES\|QL hunt workbench | Not a measured hunt in the repo | Alerts, or a human hunt prompt |
| Tracecat | [repo](https://github.com/TracecatHQ/tracecat), [agent docs](https://docs.tracecat.com/agents/ai-agent) | `cbd21f1` 2026-12-03 | AGPL-3.0 | Workflow platform. `ai.agent` is a step with a tool allow-list | No hunt benchmark in the docs opened | An alert or a case trigger |

Looked at and set aside, with the reason:

- **Sec-Gemini itself** ([google/sec-gemini](https://github.com/google/sec-gemini), commit `7e482ba` 2026-11-17) ships notebooks and an SDK. The log-reasoning agent is invite-only. The exploration graph is described in the Black Hat slides, not in code we can copy.
- **Splunk MCP Server** (product). Blogs of 2026-09-08 and 2026-11-17 describe search, index discovery, and alert read tools. No hunter prompt is published. Advisories SVD-2026-1004 / CVE-2026-76286 and CVE-2026-76404 are about the server, not about hunting quality.
- **Elastic AlertZero** ([labs post](https://www.elastic.co/security-labs/blog/ai-soc-agents-alertzero-workers), 2026-11-23; [air-gap post](https://www.elastic.co/blog/elastic-security-alertzero-nvidia-nemotron-3-ultra), 2026-12-01). Hunt Watch is described as searching when no alert has fired. The agent source is not in the example repo. The published run is the maker's, on NVIDIA Nemotron 3 Ultra and 8× B200, 69 scenarios. That is not an M4.
- **OpenRelik workers and the GTI workflow** ([workers](https://openrelik.org/workers/), [blog](https://security.googlecloudcommunity.com/community-blog-42/automating-forensic-triage-from-raw-disk-to-threat-context-with-openrelik-and-google-threat-intelligence-8567), 2026-11-17). Plaso, strings, and a YARA-from-a-prompt worker. The model expands a scenario into YARA terms. That is a signature pipeline. Out.
- **Ardea** ([discuss post](https://discuss.elastic.co/t/self-hosted-tool-local-ai-triage-for-elastic-security-alerts-feedback-welcome/392003), 2026-11-28). Local Ollama, read-only, cites queries, closes only some alert classes. Starts from detection alerts. Repo not read line by line.
- **ForensIQ, Neo-DFIR, dfir-threat-intel-agent, AgentDFIR, AgentTrace.** Small or aimed at a different object (IOC feeds, or forensics of AI-agent transcripts). Not estate hunting.
- **Sentora** (press mentions, 2026-11-27). Local model on top of Sigma-style detection. Out by the brief.
- **Cyber Triage 4.1** ([blog](https://www.cybertriage.com/blog/cyber-triage-4-1-bring-your-own-ai-and-new-dfir-timelines/), 2026-11-25). Closed. The model narrates items the product already scored bad. Not a cold hunt.
- **adk_runbooks** ([repo](https://github.com/dandye/adk_runbooks)). SOC skills and IR plans on Gemini. The skills are written procedures. Not opened past the README; treated as a runbook catalog, which we are not adopting.

Contest that mattered: **SANS Find Evil! 2026** (15 Apr–15 Jun 2026). Press (2026-08-27): 123 submissions, 90 incident responders, 1,775 evaluations. Winners had to correct their own errors, trace every finding to an artifact, and emit a narrative. Mulder (1st, Apache-2.0) and TRUDI (2nd, MIT) ship on SIFT. Both wrap a frontier model. The judges' quoted praise is about evidence gates, not about the model.

## 2. What the best ones actually do

### Timesketch log analyzer — bind the sentence to a row, then stop

Commit `857504e`. The feature sends every event in the sketch's active timelines to an outside agent (`timesketch/lib/llms/features/log_analyzer.py`, class `LogAnalyzer`, "This feature always processes ALL events"). The default prompt in `data/timesketch.conf:549-554`:

```
Perform a forensics investigation on the provided logs. Determine if the
host has been compromised, and if so, reconstruct the complete attacker
timeline, from initial compromise to actions on objectives.
```

A finding with no `record_id` is dropped (`log_analyzer.py:222-232`). The Sec-Gemini provider (`timesketch/lib/llms/providers/secgemini_log_analyzer_agent.py:166-184`) tells the cloud agent to call `describe_available_logs` and `search_logs` with the sketch id, or to abort if those tools fail. Upload-to-Google is a config flag, default false.

`timesketch.conf:497-500` says this feature "will not work with default LLM providers" and needs a dedicated agent. Ollama exists (`timesketch/lib/llms/providers/ollama.py`) for summarize / NL2Q, not for this loop. The summarize prompt (`data/llm_summarize/prompt.txt`) asks a model to narrate a JSON blob already selected by a search. That is a reading aid.

The Black Hat USA 2025 slides (Kantchelian et al., PDF URL above; text below is the search index of that PDF, 3,840,559 bytes downloaded, not re-rendered with `pdftotext`) describe Sec-Gemini, which is not this repo. They separate investigation (start from an alert) from detection (blind: "find and explain all attack actions"). They describe an exploration graph: the model sees a small slice per round, hypotheses are self-curated, and each judgement links to log lines an analyst can accept or reject. One scored case on the slides: 14 log types, 4.1M+ records, 38 annotated records; recall on critical indicators 53% and 47% on two reported settings; precision 12% and 11%. Maker's measurement, one illustrated case, frontier model. Precision of about one in eight is a false-alarm problem, not a solved hunter.

Fit: the `record_id` drop matches `HUNTER_DESIGN` §2.3 ("every claim cites a check id; the writer drops the rest"). Streaming the whole sketch does not fit 45 queries or 64 GB. The exploration graph is the idea, and it is closed. DFIQ question libraries in Timesketch are hand-written investigative questions; the 2026-12-02 design bars attack nouns in the decision path (§2.4). Do not import DFIQ as the seed.

### ExCyTIn-Bench — the SQL loop, measured, and it is not a cold hunt

Commit `a1b234f`. `secgym/agents/baseline_agent.py:16-29`:

```
You are a security analyst.
You need to answer a given security question by querying the database.
...
(1) execute[<your query>], which executes the SQL query
(2) submit[<your answer>], which is the final answer to the question
```

`secgym/excytin_env.py:86-87` caps a fat result at 15 rows and 100,000 characters. `max_steps` in the README's reported runs is 25. Temperature 0. The evaluator (`secgym/evaluator.py:350-371`) gives reward 1 if a judge model says the final answer matches, else a discounted sum (factor 0.4) over whether earlier steps match a golden solution. README: GPT-4o is the judge. Questions are generated from graphs built with "expert-crafted detection logic" (paper abstract; README §Question Generation). So the task starts one hop away from an alert, with the answer defined as a node.

Table 2 of arxiv 2507.14201v3 (opened 2026-12-03), authors' numbers, baseline agent: Claude-Opus-4.5 **0.606**, GPT-5.1 high reasoning **0.582**, Qwen-3-32b **0.182**, Llama4-Maverick-17B **0.290**, Phi-4-14B **0.085**. The paper says Qwen-2.5-7B and Llama-3-8B "barely solve any tasks" and were omitted. Open models were served on DeepInfra, not on an M4. v2's abstract said the best was 0.368; v3's 0.606 is a later frontier model, not a change in the task.

The code can hide alert tables (`excytin_env.py` `check_layer("log")`). The v3 table that was opened is not split by that layer, so no log-only delta is claimed here. Strategy prompt text in the paper tells the model to start from the incident and the alert tables. That is the opposite of our cold start.

Fit: this is the strongest public evidence that a ~17B open model can do multi-hop SQL over security tables **when the question is given**, and that a 14B model mostly cannot. It does not measure "nothing is wrong" days. The reward is a second model. Copying the loop is allowed (MIT). Copying it as our product would measure the wrong task.

### Mulder — the citation is a gate, not a request

Commit `2ef9073`. `src/mulder/server/tools/findings.py:275-333`. `submit_finding` refuses `evidence_refs` that are not successful calls to evidence tools in the audit log. A failed call, or a call to a findings/narrative/report tool, is refused. The docstring says a confirmed finding wants two sources; the code warns below two, it does not hard-fail that case (`findings.py:375-381`). Timestamps that are not precise ISO-8601 copied from tool output are nullified. Titles prefixed `[NEGATIVE]` record a hypothesis that was ruled out.

Show HN (the author's post, retrieved via search): tool output goes to SQLite FTS; the model searches slices instead of holding the whole dump. That is the same pressure as Holmes spill-to-disk, applied to DFIR.

Fit: this is the claim-check we can implement in the harness without a second model. It does not check that a host name in the prose is a host name in the rows — only that some successful call was cited. Our design's re-run of the link query is stricter and still worth it. Mulder's five phases and 145 tools are a disk-image product. Forking it would mean leaving Splunk. Apache-2.0: the gate function may be copied with the notice. The contest used a frontier model (Claude Code, per the author's HN post). No local-model score was found.

### TRUDI — hostile and innocent, and a list of what was not opened

Commit `d7eca52`. `tools/reasoning.py:1912-1936` (`_HYPOTHESIZE_SYS`): generate ranked alternatives, "both malicious and benign", and put in `priority_tools` the calls that decide the **top two**, "not just tools that support the leading one." `tools/reasoning.py:1943-1966` (`_HYPOTHESIZE_ABSENCE_SYS`): given categories already examined, name categories not touched, ranked by expected information gain, and forbid proposing what is already on the examined list. `tools/_gates/hypothesize_required.py:17-49`: a CONFIRMED or LIKELY finding whose claim is a real act is rejected if the trace has no successful `reason.hypothesize`. `tools/reasoning.py:2775-2790`: a second prompt audits whether each concrete value in the finding appears in the cited tool rows.

The plan prompt (`reasoning.py:1888-1907`) also says "Specific TTPs to hunt for given the scenario." That sentence is the thing the operator rejected. Take the hypothesize and absence prompts. Do not take the TTP plan.

Cost: README describes three model roles (analyst, director, reviewer). On one M4 that is three loads or one model playing all three. The absence review is a model call over a category list. Our estate summary can build that list in code (`HUNTER_DESIGN` §2.2) and spend the model only on the separating question. MIT: prompts and the gate may be copied with the notice. Shown on frontier models in a contest, not on a 20 GB local model, and not on a quiet Splunk estate. SANS press quotes a judge: at call 54 TRUDI got an empty result on briefed indicators and refuted the briefing. That is one judged anecdote, not a false-alarm rate.

### HolmesGPT — how a long investigation stays inside a context window

Commit `b213f87`, `holmes/plugins/prompts/generic_ask.jinja2` (raw file at that commit). The system text says: call tools before answering; use five whys and follow the cause into the next service; distinguish confirmed facts from hypotheses and hedge the rest; do not invent values you cannot see; if a similarly named entity has data and the exact name does not, say both and do not merge them. `conversation_history_compaction.jinja2` (an older blob `62c3898` still linked from master history, and the file is still in the tree) tells a model to summarize the investigation, keep verbatim log extracts, and list tool calls with full arguments unless an argument exceeds 200 characters. DeepWiki's reading of `holmes/core/tools_utils/tool_context_window_limiter.py` (not re-copied here line by line): oversized tool results are stored on disk and the model receives a path plus a preview.

Independent-of-the-authors writeup opened: Aurora SRE, 2026-06-03, HolmesGPT 0.43.0, 19 injected Kubernetes faults × 2, a judge model scored 31/38 correct, 6 partial, 1 wrong, median 45 s. That is not security telemetry. It is evidence the loop finishes small investigations. CNCF sandbox since 2025-10-08. Apache-2.0.

Fit: the prompt lines transfer. The Kubernetes skill catalog does not — a skill that says "fetch the runbook for this alert" is how a rule engine sneaks back in. Holmes starts from an alert (`FEATURES.md` RCA section). Operator mode (README) watches for problems in the background; the problems it knows how to see are the ones its toolsets and skills name.

### mcp-for-splunk — a search tool, not a hunter

Commit `3cbcbdc`. `src/mcp_server_for_splunk/tools/search/oneshot_search.py:36-50`: `run_oneshot_search` takes SPL, default window `-15m` to `now`, page size default 50, max page 100, and tells the model to poll a job if the search is not done. There is no case file, no hypothesis, no citation check. Useful as a reminder that a Splunk tool should return a page and a job id, not an unbounded dump. Our harness is DuckDB over a parquet export (`hunt_v2.py:14-22`), so this server is not on the experiment path. Apache-2.0. Adopting it would add a second query language and no judgement.

### OpenRelik agents — an incident router, frozen

Commit `191f1ea` (2025-07-28). `agents/dfir_multi_agent/instructions.md` (blob at HEAD): the manager reads "a new incident", sets objectives such as initial access, and delegates. Sub-agents must return control. No citation gate in that file. The org's workers were still pushed in January 2026; this agent repo was not. Apache-2.0. Not a cold hunter. The LLM Prompter worker on the workers page is "run a prompt on a UTF-8 file." That is a one-shot read, which is design C's narration only if something else chooses the file.

### Elastic and Splunk product agents — documented, not source

Elastic's example MCP app (commit `f03e1f2`) exposes Alert Triage, Attack Discovery, and Threat Hunt as UI tools over Elasticsearch. Docs say Threat Hunt returns an ES|QL workbench. The hunt procedure is not in that repo. AlertZero's Hunt Watch is the closest product sentence to "start with no alert." The only numbers opened are the maker's 69 scenarios on 8× B200. No precision, no quiet-day count, no small-model number. Treat as a product claim.

Splunk's MCP blogs list search and alert tools under the caller's Splunk role. They do not publish a hunt prompt. Nothing to borrow except least privilege, which we already have by giving the model one read-only SQL function.

### Tracecat — automation, AGPL, alert-shaped

Docs example `ai.agent` (opened 2026-12-03): instructions "You are a security triage agent", `max_tool_calls: 6`, tools such as Slack and GitHub, output a verdict and a summary. Architecture page: the platform picks the tool allow-list; the model does not. That default-deny is a good safety property and a bad hunter — our model must be allowed to write the next SQL. AGPL-3.0: do not copy the runtime into this tree. The idea "a case comment is written by a workflow, not by the model alone" matches our design's code-owned case file. Last commit the day of this note; the project is alive and pointed at a different job.

## 3. Evidence, separated from claims

Authors, and what they measured:

- ExCyTIn Table 2, v3 html, baseline agent, temperature 0, max 25 steps, GPT-4o judge (README). Best 0.606 (Claude-Opus-4.5). Best open model in that table under ~32B active-looking sizes: Llama4-Maverick-17B at 0.290. Phi-4-14B at 0.085. Qwen3-32B at 0.182. These are question-answering rewards, not "did it file the right case on a quiet week."
- Sec-Gemini slides: critical-indicator recall about 50%, precision about 11–12%, on one illustrated multi-million-line case. Maker. Frontier model. Not replicated here.
- Find Evil!: 1,775 practitioner evaluations of harnesses. No public per-case precision table was opened. The published result is "evidence gates beat an unconstrained model," from the press quotes, not a numeric false-alarm rate.
- HolmesGPT: 31/38 on injected Kubernetes faults (Aurora, 2026-06-03). Not attacks.

Shown to fail, in the authors' own words:

- ExCyTIn: Phi-4-14B and the omitted 7–8B models barely solve the given-question task. A model that cannot finish a pointed SQL investigation will not finish a cold hunt by prompting alone. Inference, from their table plus our task being strictly harder.
- Sec-Gemini slides: precision 11–12% means most linked records were not the annotated attack records. A "link every sentence to a row" rule does not by itself stop a false case.
- Timesketch conf: the log-analyzer path does not run on the Ollama provider. The local-model story for that feature is not in the code.
- TRUDI README table: if the reviewer key is unset, "Findings are never challenged." The behaviour the contest rewarded is the gate, and it is easy to turn off. Our gate has to be code, or the same thing happens when the second call is skipped.

No independent replication of a signature-free cold hunt on a SIEM, with a small local model, on both an attacked window and a quiet window, was found in this lane. That absence is a finding. Bully/Crogl in this tree are not that either (`coding_task/BULLY_CROGL_LESSONS_AND_FACTS_20261008.md` A3: the production loop had not completed a hunt as of that note).

## 4. The seven missing pieces

### 1. Judgement (hostile versus innocent)

Best idea found: force both readings, and force the next tool to be one that would separate them. TRUDI `_HYPOTHESIZE_SYS` (`reasoning.py:1912-1924`) and the server gate that will not accept CONFIRMED without a hypothesize call. Our `HUNTER_DESIGN` §2.3 TRIAGE/CLASSIFY already says this, including contrast non-cases. Outside work supports that section. It does not prove a 26B local model obeys it. ExCyTIn has no innocent twin; the question assumes an investigation. Timesketch's default prompt assumes compromise and asks for the attacker timeline, which is how a quiet admin day becomes "confirmed."

Fit: one extra instruction in `hunt_v2.py`'s system text, plus a code check that a case labelled attack quotes a query result that the model said would be different under the innocent reading. Cost: a few hundred prompt tokens and a reject-and-retry, inside the existing 45 calls. A second reviewer model does not fit a 30-minute hunt on one 64 GB machine if it means swapping weights.

Evidence it works: contest anecdote and judges' comments, frontier models. Not a counted false-alarm drop on a SIEM.

### 2. Coverage and tunnel vision

Best idea found: an explicit list of what was examined, and a pass that may only propose what is absent. TRUDI `_HYPOTHESIZE_ABSENCE_SYS` (`reasoning.py:1943-1962`). Mulder's phase 4, per the README, audits tools that applied and were never called. Holmes says follow the cause into the next component, which helps after a lead and does not orient an unknown estate.

What does not work for us: giving the model the whole timeline (Timesketch) or 145 forensic tools (Mulder). With 45 queries the orientation has to be computed. That is `HUNTER_DESIGN` §2.2's estate summary. Nothing opened computes "sources not queried" for a Splunk-like table and injects it as a tool result. That is a small harness change, not a new product.

Evidence: none on SIEM tunnel vision. The Mac-encryption miss in the brief is the test, not a result from these repos.

### 3. Claim checking

Best idea found, in order of how hard they are to fool:

1. Mulder: cited id must be a successful evidence call (`findings.py:319-333`). A model can still cite a real call and mis-copy a field.
2. Timesketch: finding dropped with no `record_id` (`log_analyzer.py:227-232`). Same limit.
3. TRUDI cite-check prompt (`reasoning.py:2775-2790`): a model checks that values appear in the cited rows. The checker can be wrong, and it costs another frontier call.
4. Our design §2.3: re-run the link query. Strictest. Not implemented in `hunt_v2.py`, which stores the report text as the model wrote it (`hunt_v2.py:61`).

Fit: do (1) and a string check — every host, timestamp, and count in a case sentence must occur in a tool message already in the transcript — before spending a re-query budget. Cost: pure code on the saved jsonl, no model. If the model paraphrases times ("about 13:00"), the check fails closed and the sentence is dropped. That failure mode is the experiment.

Nobody opened a checker that understands "the same second rendered in another timezone" except TRUDI's evaluate prompt (`reasoning.py:1989-1991`), which tells the reviewer that a whole-hour offset can be local time. That rule is worth copying as a comment in the checker, not as a model call.

### 4. Memory of normal, without a suppression list

Nobody in this lane has a measured answer. What exists:

- Holmes skills and runbooks: static, alert-shaped, and they become a list of what to ignore if written as "this is normal."
- ExCyTIn Expel: distil rules from a training split (paper § on methods). That is the signature list R2 and the 2026-12-02 design both refuse as a gate.
- Timesketch: an analyst accepts or rejects a conclusion in the UI. The decision is a person's, stored on the sketch. No paper opened shows the next hunt using those rejects without hiding a later attacker who looks similar.
- TRUDI `[NEGATIVE]`-style ruled-out findings in Mulder are per case, not per estate across days.

`HUNTER_DESIGN` §2.6 (check-payoff table, provenance, family under test excluded) is ahead of the open code that was read. It is also unproven, and Bully's lesson 9 (`BULLY_CROGL_LESSONS` §C) says truth leaks through whatever you retrieve. A memory that retrieves "we ruled this shape benign" will hide the next attacker who matches the shape. The open projects do not show a way out. The safe subset that does appear in code: per-hunt negatives (Mulder) and contrast examples drawn from this run's own dismissed candidates (our CLASSIFY prompt), not a durable suppression store.

### 5. Tools and prompts

What the model is actually given:

- ExCyTIn: one SQL action, schema via `DESCRIBE`, 15-row cap, thought-then-action, 25 steps. Prompt forbids unobserved assumptions (`baseline_agent.py:48`).
- hunt_v2: one SQL action, 40 rows, 6,000 characters (`hunt_v2.py:21-22`), 45 calls, past reasoning sent back (the file's own header).
- Holmes: many observability tools, parallel calls, spill to disk, compaction, "hedge what you did not see."
- TRUDI/Mulder: hundreds of typed forensic tools, output in a side store, model pulls slices.
- Timesketch Sec-Gemini client: two tools, `describe_available_logs` and `search_logs`, or a file upload.
- mcp-for-splunk: SPL, 50-row page, job id for the rest.

The pattern that repeats: the model must not see the estate. It sees a page, a schema, or a slice it asked for. hunt_v2 already does the page. It does not do a side store, so a 45-step transcript of 6 KB pages is the context. Holmes compaction is the remedy when that transcript exceeds the window. A case file the code writes (design §2.3) is the same idea and keeps the facts out of a summary model, which can drop the one row that mattered. Prefer the code-owned case file over a compaction model.

Prompts that are worth stealing as sentences, not as systems: Holmes "distinguish confirmed facts from hypotheses"; TRUDI "both malicious and benign" and "discriminators for the top two"; ExCyTIn "do not assume data you have not observed." Prompts to refuse: Timesketch "reconstruct the attacker timeline" as the opening; TRUDI plan item "TTPs to hunt for."

Local-model evidence: ExCyTIn's 17B open model at 0.290 versus 0.606 for Opus, on an easier task, with the question given, in the cloud. Holmes and the contest winners were not shown on a 17–25 GB 4-bit model. Timesketch's hunt path refuses the Ollama provider. Inference: prompt shape will move a local model; it will not close a 0.3-versus-0.6 gap by itself.

### 6. Many indexes and sourcetypes, without a hand-written map

Two open answers, both incomplete:

- **Parse everything first.** Plaso/Timesketch/OpenRelik normalize logs into a common event. That is a hand-written parser per source. It is how their agent joins a user across records. It violates "no mapping per source" if we treat the parser as the product. It is also why their `record_id` check is easy: the row already has fields.
- **Do not parse. Let the model DESCRIBE.** ExCyTIn. The paper's Figure 4 caption says the agent explores table schemas as it goes. Qwen3-32B scores 0.182 at that. Fifty-seven tables were still designed by Sentinel. Raw Splunk sourcetypes are harder than those tables.

No project opened learns field roles from unlabelled raw text with a small model and then joins entities across sources without a parser. hunt_v2 leaves that to the model inside SQL (`json_extract_string` on `raw`). The design's estate summary (vocabularies, estate map) is the computed middle, and it is not in these repos. Cross-index join in the hand hunt was a value join (transcript moves 6–9, ultra2). None of the SIEM agents publish that join as code that is not a CIM data model. Elastic and Splunk product hunts assume ECS or CIM. That is a hand-written map with a logo.

### 7. Proof

Public sets that were opened:

- ExCyTIn: attacked incidents only, questions given, reward is an LLM judge, no quiet period in the table. Good for "can this model write SQL toward a known answer." Bad for false alarms. The authors say so by the task definition: every item has an answer node.
- Find Evil!: evidence bundles and a case question. Judges attacked the harness. Not a false-alarm rate on benign weeks.
- Sec-Gemini slides: one compromised-host style case, precision reported, so they counted extra records. Not a quiet estate, and not reproducible from the open Timesketch repo.
- Holmes Aurora eval: injected faults, a judge, no benign week.

Nothing opened counts a false alarm as "a case filed on a window where the labels say nothing happened," with the model blinded, on a small local model. That is still our scoreboard (`HUNT_PROBLEM_STATEMENT_R2` §1 "few false cases"; the 2026-12-02 design §3.4). Using ExCyTIn as the acceptance test would train the hunter to answer pointed questions and would hide the quiet-day failure. Do not adopt it as the proof. Do use its table as the prior: if the seat cannot beat Phi-4's shape of result on a *given* question, it will not cold-hunt.

## 5. Build, borrow, or adopt

The strongest case for adopting someone else's project: Mulder plus TRUDI won a large practitioner contest by making the model cite tool output and by forcing a second hypothesis, and both are permissively licensed. If our job were "a directory of disk images and memory dumps, frontier model allowed, one case at a time," forking Mulder would be the honest engineering choice. The SANS judges were incident responders, and they preferred that shape.

That is not the job. The job is a Splunk estate, many indexes, a 17–25 GB local model, no case folder handed over, and a quiet week that must stay quiet. Mulder does not speak SQL over raw logs. TRUDI's plan prompt hunts TTPs. Timesketch's hunt agent is a cloud service. ExCyTIn starts from a question built out of alerts. Holmes starts from a pager. Elastic and Splunk's MCP servers are tools without a loop. OpenRelik's agent repo has not moved since July 2025 and starts from an incident. Tracecat is AGPL workflow automation.

Recommendation: finish our harness. Do not fork. Borrow three mechanisms, listed below, and keep the 2026-12-02 case file. The open work supports §2.3 (hypotheses and claim checks) and contradicts any urge to stream the whole estate into the model or to open with "reconstruct the attack." It does not support §2.2's four structural questions with numbers — nobody published that — and it does not support a durable "normal" store.

## 6. Short list

Order is the order that would help the current harness most. Each experiment is a change to the prompt or a post-check on a saved `hunt_v2` transcript. The orchestrator runs the model.

1. **Citation gate, code only.** Drop any case sentence whose host, time, or count is not a substring of an earlier tool result. Helps claim checking even when the model is unchanged. Does not help if the model cited a real page and still picked the wrong row — then add "the cited query id must be the one that returned that substring." It did not help if true attack sentences are dropped only because of paraphrase, and a normalize-the-time pass is required before judging the model. Source: Mulder `findings.py:319-333`, Timesketch `log_analyzer.py:227-232`.

2. **Benign twin before an attack label.** Prompt: for every lead, one hostile sentence, one innocent sentence, and the query that separates them; the report may say attack only by naming that query's result. Helps if the daily-admin false case from the brief becomes unsure or benign, and the real attack case still names the malicious rows. It did not help if both the false case and the real case become unsure, or the real case is now called benign. Source: TRUDI `reasoning.py:1912-1924`; already the intent of design §2.3 CLASSIFY.

3. **Examined-set nudge.** Code counts distinct `source` and `host` values touched versus a one-shot census query, and at calls 20 and 35 appends "not yet queried: …". Helps if a source family that was missed (the encrypted-files shape) receives at least one later query. It did not help if the model restates the gap and keeps querying the noisy source. Source: TRUDI `reasoning.py:1943-1962`, with the list computed in code so we do not spend a second model.

4. **Case file instead of a growing transcript.** Code appends a short ledger (lead, both readings, queries, hit/miss) and, after a token threshold, sends the ledger plus the latest page rather than every SQL result. Helps if the same model, same budget, cites fewer impossible hosts than the full-transcript run on the same window. It did not help if the ledger summary drops the row the attack depended on (compare to the full transcript by the citation gate). Source: Holmes compaction prompt; design §2.3. Prefer code ledger over a summarizer model.

5. **Do not adopt ExCyTIn as the score.** If a seat is in doubt, one cheap prior is allowed: give it an ExCyTIn-style *given* question against our own schema and see whether it can return a value that is in the rows. A seat that cannot do that is not a cold-hunt seat. A seat that can is not thereby a hunter. Their 17B result of 0.290 against Opus 0.606 (Table 2, v3) is the scale of the gap on the easier task. Source: `baseline_agent.py:16-29`, arxiv 2507.14201v3 Table 2.

Not on the list, on purpose: importing DFIQ, Sigma, YARA, Elastic rules, Splunk saved searches, TRUDI's TTP plan, or a durable benign-memory store. Each of those is a list that hides the next attacker or answers "does this look like attack A."

## Licences, for the orchestrator

Apache-2.0 (Timesketch client, Mulder, HolmesGPT, OpenRelik agents, mcp-for-splunk): code and prompt text may be copied with the licence and notice. Sec-Gemini's agent may not; it is not in the Apache tree. MIT (SecRL, TRUDI): same, with the copyright notice. AGPL-3.0 (Tracecat): do not copy into this repository. Elastic AlertZero and Splunk MCP Server: ideas only, from blogs. Contest harnesses other than the two winners were not read.
