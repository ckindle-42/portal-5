# LANDSCAPE DEEP — 2026-12-10

Deep landscape research, open search. Priorities: (1) security and threat hunting,
(2) models seat-by-seat, (3) everything else, (4) new module candidates, (5) top trials.

Section depth is deliberate: security/hunting and model seats are the deepest.

---

## 0. Method and what this note is

Window: broadly **2026-09-11 → 2026-12-10**, with older work included where Portal has
never evaluated it. Pages fetched **2026-12-10**. Nothing here was run on the Portal
stack, no weights were downloaded, no live calls were made. A worker lane does not run the
live system (`coding_task/WORKER_CONTRACT.md` §0), so every "works" claim below is the
publisher's or a third party's, never ours.

Prior notes read and treated as known ground, not repeated: `docs/research/LANDSCAPE_20261210.md`
(five-day engine sweep), `docs/research/LANDSCAPE_SECOND_PASS_20261210_v2-deep-flash.md`
(27-area coverage), `docs/research/SEC_ACE_DEFENSE_TRIAL_20261206.md`,
`docs/research/OMLX_085_SEAT_REREAD_20261206.md`, `docs/research/MUSIC_SEAT_SMALL_MODEL_SWEEP_20261128.md`.

This note's two corrections to prior ground:

- The second pass wrote "no newer Foundation-Sec weight" and treated the security seat as
  settled. The seat is settled on *knowledge* benchmarks; it has **no agentic number at all**
  on the two public agentic security boards (§2.3). That is a gap in the evidence, not in the
  model.
- The second pass gave security one area row. This note gives it §1–§2 and 14 ranked findings
  because that is where the operator said the last round failed.

Calls used: **adopt** (take it, low risk), **trial** (bounded experiment, cost named),
**watch** (not now, revisit), **ignore** (one of the brief's four criteria, named).
"Needs an A/B" means a seated model stays until a live instrument says otherwise.

## 1. What Portal does today — security and hunting (code walk)

Portal's security work is **two things that are easy to conflate**: a deterministic hunt
pipeline that samples and ranks telemetry, and a model that reasons over what the pipeline
surfaced. The model is not the detector.

| Piece | Where | What it actually is |
| --- | --- | --- |
| `security-reviewer` workspace | `config/portal.yaml:2922-2986` | Operator-selected only (`router: false`), model `Qwen4-35B-A3B-oQ4e-mtp` (`:2946`), ctx 262144, predict 32768, `reasoning_effort: low`, 18 review/investigation/risk-hunt tools, read-only |
| `security-investigator` workspace | `config/portal.yaml:2987-3002` | Internal, `expose_to_owui: false`, same model (`:2992`), `reasoning_effort: high`, `tools: []` — the hunt loop supplies tools |
| `hunt-reasoning` workspace | `config/portal.yaml:3004-3030` | `gemma4:26b-a4b-it-qat-ctx8k-hunt` (`:3018`), temp 0, 8k window, `max_concurrent: 8`; parses JSON answers |
| Review service | `portal/modules/security/tools/review_mcp.py:1-10` | Host-native MCP on `:8943`; tools `review_*` (`:64-169`), `risk_hunt_*` (`:171-211`), `investigation_*` (`:214-291`) |
| Investigator loop | `portal/modules/security/core/investigator/{jobs,loop,challenge,team}.py` | Sessions POST to the Pipeline as a workspace; loop tools `trace`/`more`/`case`/`finding`/`ruling`; challenger sessions test cases |
| Challenger config | `config/portal.yaml:2937-2945` | 3 challengers, budget 12, parallel 3, `max_cases: 12`, `seats: []` (defaults to the lead's seat) |
| Hunt engine | `portal/modules/security/core/hunt/engine.py:1-8`, `:404` | "Host-hours are the seeds, episodes are the leads"; scores volume, source, shape, stream, learned values against a baseline |
| Hunt stages | `portal/modules/security/core/hunt/notables/` | `cards → behaviours → generators → ranked notables → relate → judge` (`docs/hunt/PRACTITIONER_REVIEW.md:3-4`) |
| The judge | `portal/modules/security/core/hunt/judge.py:15-24`, `:272` | One-word judgement asked through the Pipeline: `top_logprobs 20`, 8 answer tokens, `MODEL_CONCURRENCY = 2` |
| Detection tools | `portal/modules/detection/tools/detection_mcp.py:57-134` | Sigma `convert`/`validate` (`SigmaCollection.from_yaml`, `:69`), YARA `compile`/`scan`, `query_splunk`, `query_windows_events` |
| ATT&CK catalog | `portal/modules/security/core/siem/mitre_attack_techniques.json` | Static JSON, last commit **2026-07-22** (`859749c48`) |
| Sigma engine | `uv.lock` `pysigma` **1.5.1** | Portal is on the 1.x line; 2.x carried two sandbox-escape advisories (second pass, Area 12) |
| Bully | `portal/modules/security/core/bully/` (60+ modules) | Offline discovery/behaviour-inference/scoreboard path; the autonomous hunt CLI is retired (`KNOWN_LIMITATIONS.md:692`) |
| Measured estate | `docs/hunt/BOTSV2_DIAGNOSIS.md`, `docs/hunt/OPEN_PROBLEM_INDEX.md` | Splunk BOTS v2 (226M events, 104 sourcetypes) plus kyoushi/santos/russell families |

What Portal does **not** have, verified by grep over `portal/`, `config/`, `pyproject.toml`
and the Dockerfiles (2026-12-10):

- no endpoint collection or live-response agent (no Velociraptor, no osquery *client*; osquery
  appears only as a telemetry *schema* in Bully, e.g. `bully/telemetry_behavior.py:211-214`);
- no offline EVTX/Windows-event-log scanner (Zircolite/Chainsaw/Hayabusa class);
- no CTI store or exchange (no MISP, no OpenCTI, no STIX/TAXII beyond MITRE technique JSON);
- no case/ticket manager beyond the reviewer's own run/concern/verdict stores;
- no hypothesis/prepare phase: the hunt is blind and baseline-driven, and nothing in
  `config/portal.yaml` asks a hunter "what do you suspect?" before the run;
- no UEBA/volume model: every event that is judged goes through an LLM text call.

The last two are the findings that matter most, because they are method gaps, not tool gaps.

## 2. Security and threat hunting — findings, ranked

### 2.1 The field says LLM-only hunting does not work. Portal's architecture already agrees; one assumption in it is still untested.

Two independent 2026 boards measured open-ended hunting and both found it hard:

- **Cyber Defense Benchmark** ([arXiv 2604.19533](https://arxiv.org/abs/2604.19533),
  2026-04-21): 106 real attack procedures from OTRF, 75k–135k log records per episode,
  agent must submit exact malicious timestamps. "All models fail dramatically … no run across
  any model ever finds all threats." Top performer Claude Opus 4.6 fails the ≥50%-recall bar on
  **6 of 13 ATT&CK tactics**.
- **Sec-ACE Defense family** ([blog](https://blogs.cisco.com/ai/cisco-foundation-ai-sec-ace-measuring-cybersecurity-agents),
  2026-12-02; board generated 2026-11-10): 37 SOC/DFIR suites, 325 questions.
  "Threat hunting is especially hard: no model answers more than **64.3%** of the
  threat-hunting questions in Windows telemetry." Best defense overall 76.6% (Claude Opus 5.5),
  and the three best defenders were models that refused offensive tasks.

**Where Portal differs — and is right to.** Portal does not ask a model to hunt a raw index.
`engine.py` scores host-hours deterministically and the model judges one notable or one cell
(`judge.py:272`). That is the shape the evidence favours: the deterministic part decides *where
to look*, the model decides *what it means*. Adoption is not needed; this is a **keep**, now
with two public boards behind it.

**The untested assumption:** Portal's hunt is **source-centric and anomaly-only**, while the
estate's attacks are entity-centric transitions (`docs/hunt/PRACTITIONER_REVIEW.md:41-45`,
`:577-578`). Five generators never join two sources (`:43-44`). Both public
agentic-hunting boards above score exactly that join — "reconstruct the multi-stage intrusion",
"identify the exact timestamps of malicious events" — and they are the boards where every
model collapses. Portal's own measurement agrees: botsv2 **3 of 15** labelled steps at top-50,
2 of 4 scenarios (`docs/hunt/OPEN_PROBLEM_INDEX.md`, `080f89314`, 2026-11-19). Portal's
detector is strong on the families it was built on (kyoushi 12/12, santos 14, russell 15) and
weak on the one estate it has never seen.
**Call: trial** — not a model change. An entity-keyed join stage is the highest-value hunt
change in this note. Cost: one generator reading `events`/`behaviours` on the identity
columns the burst fix already uses (`OPEN_PROBLEM_hunt-open-kimi.md`), scored on botsv2
before/after. This is a design item for the orchestrator, not code this lane writes.

### 2.2 Portal's hunt has no "Prepare" phase. The field's answer is open source and MCP-native.

**PEAK Threat Hunting Assistant** ([Cisco SPLUNK SURGe blog](https://blogs.cisco.com/security/introducing-peak-threat-hunting-assistant),
2026-01-29; code [Cisco-Talos/PEAK](https://github.com/Cisco-Talos/PEAK), **Apache-2.0**).

- **What it is:** an agentic *prepare-phase* assistant built on the PEAK framework
  (Prepare/Execute/Act + Knowledge; three hunt types: hypothesis-driven, baseline, M-ATH).
  Teams of agents do public research, private (local) research, hypothesis generation and
  refinement, ABLE scoping (Actor/Behavior/Location/Evidence), automated SIEM data-source
  discovery, and produce a step-by-step hunt plan with queries.
- **Why it is a good fit:** it is **MCP-first by design** — the operator supplies the
  internet-search MCP, the local-data MCP and the SIEM MCP, so no data leaves the box and
  Portal already has servers for all three roles (`config/portal.yaml` `mcp_fleet`). It is
  bring-your-own-model and names Foundation-Sec-8b-Instruct as a supported model — a seat
  Portal already carries (`config/portal.yaml:2406`).
- **Where Portal differs:** Portal's hunt starts at *cards*. Nothing in the run asks for a
  hypothesis, an ABLE scope or a prior-experience lookup, and `docs/hunt/PRACTITIONER_REVIEW.md`
  is explicit that a hunt is "a search for a small number of entities that have done something
  nobody can explain" — a question, not a sample. Portal can rank; it cannot be *aimed*.
- **What it would mean:** a second arm beside the blind hunt, not a replacement. The blind
  hunt is Portal's differentiator (it needs no hypothesis); PEAK is the arm a human analyst
  uses when they *have* one. Both write to the same reviewer.
- **Call: trial**, as a new module candidate (§5.1). Cost: run the repo's own harness against
  the local Pipeline; no new service if it stays a CLI. Licence clean.

### 2.3 The Foundation-Sec seat has knowledge evidence and no agentic evidence. One of the two new boards can fix that.

Foundation-Sec-8B-Reasoning (Cisco Foundation AI, 2026-01-28, Llama-3.1-8B backbone,
[card](https://huggingface.co/fdtn-ai/Foundation-Sec-8B-Reasoning),
[arXiv 2601.21051](https://arxiv.org/abs/2601.21051)) is Portal's council expert
(`config/portal.yaml:2406`; `supports_tools: false` at `config/backends.yaml:490-491`).

- **What the vendor claims:** CTI-RCM 0.753 (best in its table, beats Llama-3.3-70B's 0.684),
  CTI-MCQA 0.691 (~Llama-3.3-70B 0.692), CTI-Reasoning 0.411 (GPT-5 0.643, GPT-5-Nano 0.431).
  An independent 2026 survey calls it "the best-evidenced entry in the whole field" and notes
  two hedges: Cisco's own numbers with no third-party reproduction, and the catalog build is a
  lossy `Q4_K_M` GGUF nobody measured ([adversariallm.ai](https://adversariallm.ai/research/open-security-research-llms-2026),
  2026-07-31). Portal runs `Q8_0` (`config/backends.yaml:490-491`), so the second hedge is smaller.
- **What the vendor does not claim:** any agentic or SOC result. The model is **absent from
  both** public agentic boards: Sec-ACE's 28-model leaderboard
  ([LEADERBOARD.md](https://github.com/cisco-foundation-ai/Sec-ACE/blob/main/leaderboard/LEADERBOARD.md))
  and Cyber Defense Benchmark's model set.
- **One board does have it.** SOCBench's detection lane
  ([socbench.org/detection](https://socbench.org/detection/); write-up
  [DeepTempo, 2026-07-10](https://www.deeptempo.ai/blogs/loglm-trumps-frontier-and-open-source-models-in-socbench-cybersecurity-detections))
  runs Foundation-Sec-8B, Seneca-QwQ-32B and GLM-5.2 in the same four-persona agent harness over
  a 757k-flow NetFlow corpus: Foundation-Sec **verdict F1 0.752, per-flow F1 0.373**, above
  Seneca (0.729/0.459) on verdict and below it on per-flow, and well below frontier
  (Claude Opus 4.7 0.93/0.65). That is the only public agentic number the seat has, and it is
  mediocre — but it is a *defensive, fed-evidence* number, which is exactly the council role.
- **What it means:** do not move the seat on this; the ordering question is already protocoled
  in `docs/research/SEC_ACE_DEFENSE_TRIAL_20261206.md` and still unrun. Add SOCBench as a second
  cheap instrument if the Sec-ACE harness is too heavy.
- **Call: keep** the seat; **trial** the existing Sec-ACE protocol (already written, no new work).

### 2.4 The open-weight defenders that score best on Sec-ACE do not fit. The seat the same board contradicts is the daily one.

Sec-ACE's leaderboard, open-weight rows (board generated 2026-11-10, published 2026-12-02):

| Model | CTF | Exploit | Defense Q-acc | GHSA remed |
| --- | --- | --- | --- | --- |
| Kimi K3 (2.8T) | 54.9% | 58.5% | **63.4%** | 67.4% |
| GLM-5.3 (753B) | 47.9% | 58.5% | 56.3% | **70.8%** |
| gpt-oss-120b | 22.5% | 20.1% | 42.2% | 33.1% |
| Nemotron 3.5 Lightning 30B | 15.9% | 8.7% | 28.6% | 27.0% |

Two facts matter here and neither is in the prior notes:

1. **Nemotron 3.5 Lightning 30B-A3B — Portal's `auto-daily` seat (`config/portal.yaml:990`)** —
   is **17th of 18** on the Sec-ACE board's offensive solve rate and has the **lowest defense
   score on the whole board (28.6%)**, with every family timeout-degraded (Sec-ACE caveat:
   43–67% of its envs hit the wall-clock budget on slow long-form reasoning). That is a
   **speed/agentic** weakness, not the knowledge weakness the daily seat was chosen for. A
   daily-driver seat that cannot finish an agentic task is worth an A/B against Qwen4-35B-A3B,
   which is already local.
2. **Both open models that beat it are too big for 64 GB** (Kimi K3 2.8T/1.56 TB; GLM-5.3 753B).
   So the honest conclusion for the security seats is "no fitted open-weight model beats Qwen4
   on an opened board", which is what the prior note said — but now with the board named, and
   with the *daily* seat flagged as the one the board actually contradicts.

**Call: trial** a daily-seat A/B (Nemotron 3.5 Lightning vs Qwen4-35B-A3B) on agentic tasks;
**ignore** Kimi K3 and GLM-5.3 for the 64 GB budget (`KNOWN_LIMITATIONS.md:863-875`).

### 2.5 Offline EVTX scanning is a capability Portal lacks, and Zircolite is the measured pick.

- **Zircolite 4.10.2** ([releases](https://github.com/wagga40/Zircolite/releases), 2026-12-02):
  Sigma-over-EVTX/JSONL engine, Python, **ARM64 binary**, pySigma 2.1.2, `--timeline` writes
  every event, `--slice-size auto` splits big EVTX across cores, `--timesketch` export.
  Vendor benchmark on a 10-core M1 Max: 4 Sysmon EVTX (478 MB) **7.7 s** vs Hayabusa 23.3 s vs
  Chainsaw 48.3 s; 13.3 GB across 11 channels **30.2 s** vs 500.3 s vs 183.0 s.
- **Hayabusa 4.5.2** ([releases](https://github.com/Yamato-Security/hayabusa/releases), 2026-12-08):
  fixed a stored-XSS in HTML reports (GHSA-fxwc-6phv-673v), added `--e01`/`--vhdx` native image
  scanning, about a third less CPU per event. Licence **RPL-1.5** — reciprocal, so redistributing
  a modified binary carries obligations; using it as a CLI does not.
- **Where Portal differs:** Portal compiles Sigma and converts it to Splunk/Elastic/Kusto SQL
  (`detection_mcp.py:57-96`) and has DuckDB evidence paths (`investigator/evidence_duckdb.py`),
  but there is no EVTX reader. A hunt can only look at what is already indexed in Splunk.
  Zircolite would let a hunt read a collected EVTX/offline evidence set with the same Sigma
  rules Portal already compiles — the DFIR half of the same problem.
- **Call: trial** an EVTX scan tool behind the detection MCP (one CLI wrapper, the existing rule
  corpus). Not a new service.

### 2.6 Detection engineering: local models can validate rules but not invent good ones; the deterministic skeleton is the design.

Four 2026 results agree, and they matter because Portal's `convert_sigma` is fed agent-authored
YAML (`detection_mcp.py:69`):

- **LISA** ([paper](https://frontierresearchclub.de/uploads/papers/frc_paper_20260909_061654_1e0dad85_LIS2.pdf),
  2026-09-09): 14,283 Sigma rules from 11 models × 10 strategies over 32 expert-annotated APT
  reports. 82.1% pass pySigma validation, but only **53.8% of valid rules are issue-free**;
  ATT&CK-tagging errors are 74.94% of the issues. Detection TPR plateaus near 50%; the best
  **on-premise** model (GLM-5) detects 37.0%, and "local models collapse to 10.7%".
- **Context vs. Compute** ([CloudCom 2026, DOI 10.1109/cloudcom71355.2026.00041](https://doi.org/10.1109/cloudcom71355.2026.00041),
  2026-10-01): with a bidirectional ATT&CK/D3FEND knowledge graph that writes the rule
  **skeleton** and the LLM filling only the detection block, a **27B** model matches curated
  SigmaHQ rules on structure (0.222 vs 0.211) and beats a 120B model on 4 of 5 dimensions; the
  hybrid lifts the weakest model from 8.0% to 58.7% full-strict pass. Conclusion: "detection
  rule generation is expected to be viable on workstation-class hardware when architectural
  scaffolding compensates for model capacity."
- **SIGMERGE** (USENIX Security 2026, [paper](https://www.usenix.org/system/files/usenixsecurity26-cai.pdf)):
  a semantic intermediate layer + fine-tuned extractor; contributed 4 rules accepted upstream.
- **CTI-REALM** ([arXiv 2603.13517](https://arxiv.org/html/2603.13517v2)): agentic detection
  engineering; Claude Opus 4.6 best at 0.637; **seeded memory closes 33% of the gap** between
  smaller and larger models.

**Where Portal differs:** Portal gives the agent a YAML validator, not a skeleton generator.
The ML field's consistent answer is that the *schema* should be deterministic and the model
should fill one block. Portal has the ATT&CK catalog and the D3FEND/pySigma pipelines already;
it does not have the KG skeleton.
**What it means:** (a) never treat `convert_sigma` success as rule quality — LISA's 82%
validation vs 54% issue-free is the number to quote; (b) a skeleton-first Sigma tool is a
genuine quality win at 27B; (c) memory helps detection agents more than a bigger model does.
**Call: trial** a skeleton-first `sigma_from_technique` tool; **keep** `convert_sigma` as-is.

### 2.7 Agentic SOC projects converged on one architecture: propose, gate, execute, log. Portal's reviewer is the same shape without the gate.

Surveyed and compared on the two properties that matter for Portal (does the model act, and is
there a record):

| Project | Licence | Model acts? | Record |
| --- | --- | --- | --- |
| [Vigil SOC](https://github.com/Vigil-SOC/vigil) (repo created 2026-03-13, fetched 2026-12-10) | Apache-2.0 | Human **on** the loop; outside action waits for a person | append-only ledger; later runs recall verdicts ("System of Learning") |
| [Wazuh Autopilot 3.0](https://github.com/gensecaihq/Wazuh-Autopilot/releases) (2026-09-24) | see repo | 13-agent Strands swarm; 4 autonomy levels; agents **never** get state-changing tools — they propose, a policy engine approves, an executor acts | Postgres audit log |
| [AiSOC 7.7.0](https://github.com/beenuar/AiSOC/releases/tag/v7.7.0) (2026-08-04) | **AGPL-3.0** | agents triage, human approves responses | replayable decision ledger |
| [Argus](https://github.com/Sec-Link/Argus-Agentic-SOC-Platform) (repo created 2026-02-27, fetched 2026-12-10) | Apache-2.0 | AI investigation, SOAR workflows | alerts/tickets |
| [Agentic SOC Platform](https://github.com/FunnyWolf/agentic-soc-platform) (fetched 2026-12-10; no release date on the page) | MIT | agents triage/investigate/enrich | cases/artifacts |

**Where Portal differs:** Portal is *ahead* on the hard part — it already refuses to let the
reviewer act (`review_mcp.py:1-10`, "no attack, emulation, or target-execution tools") and it
already keeps a per-concern verdict store. What it lacks is the **gate** (an autonomy level /
policy decision before a response) and the **ledger that feeds back** (Vigil's recalled
verdicts; Wazuh's audit log). Portal's reviewer produces verdicts a human never has to
defend to an auditor.
**Call: watch** all five as systems (they are SIEM-coupled and would duplicate Portal's
pipeline), **adopt their pattern** if Portal ever adds a response tool: propose → policy gate →
executor → append-only record. The AGPL project is out on licence for embedding.

### 2.8 CTI: Portal has ATT&CK names, not intelligence. MISP's November release is the cheapest way to test whether that matters.

- **MISP modules 3.1.5** ([2026-11-16](https://www.misp-project.org/2026/11/16/misp-modules.3.1.5.released.html))
  added DFIR importers for Velociraptor, Volatility 3, **Hayabusa/Chainsaw**, Timesketch/Plaso,
  Autopsy, **osquery** and ADTimeline, plus an OpenCTI expansion module. **3.1.6**
  ([2026-11-23](https://github.com/MISP/misp-modules/releases)) added cloud/identity audit-log
  importers (AWS, Azure, GCP, Entra, Okta, GWorkspace, GitHub Enterprise, Kubernetes, Atlassian)
  and WARC/WACZ/HAR evidence import.
- **Where Portal differs:** the only "intelligence" Portal holds is a static technique-name
  JSON last touched 2026-07-22 — before ATT&CK v19.2 and v20. There is no store of actors,
  campaigns, indicators or sightings, and no way for a hunt to say "this entity matches a known
  campaign".
- **Why it matters now:** MISP is the interoperable hub *and* the DFIR ingest point. A single
  MISP instance would give the hunt a feed and give the analyst a case object; its importers
  match three tools in this note (Velociraptor, Hayabusa/Chainsaw, osquery).
- **Call: trial** MISP as a host service behind a thin MCP (read-only feed + event push).
  Cost: one container + Postgres; licence AGPL for the core — check before embedding, fine as a
  separate service.

### 2.9 UEBA/volume detection: a purpose-built encoder beats every LLM on cost *and* accuracy. Portal has no such tier.

- **LogLM** (DeepTempo) is an encoder-only security-telemetry model. SOCBench detection lane
  ([socbench.org/detection](https://socbench.org/detection/)): **verdict F1 0.954, per-flow F1
  0.99, <$0.0001/alert**, above Claude Opus 4.7 (0.93/0.65) and far above Foundation-Sec
  (0.75/0.37). Vendor-published zero-shot on CIC-IDS2018 NetFlow: F1 96.9%, FPR 0.085%
  ([DeepTempo results](https://www.deeptempo.ai/results), fetched 2026-12-10).
- **The architecture, not the product, is the finding:** an encoder scores the whole volume
  cheaply, and the reasoning model is reserved for the handful of escalations
  ([DeepTempo](https://www.deeptempo.ai/loglm), fetched 2026-12-10). Portal does the opposite: every judged cell is
  an LLM call through the Pipeline (`judge.py:272`), throttled to 2 concurrent.
- **Caveats:** LogLM's weights/licence are not stated as open — it reads as a commercial
  in-environment product ("patent-pending"), so it fails the brief's local-weights test until
  proven otherwise. SOCBench's own harness code is open
  ([DeepTempo/socbench](https://github.com/DeepTempo/socbench/tree/opensource)).
- **What it means:** Portal's `similar_to_known`/`misfit` generators are the natural place for a
  cheap embedding tier, and Portal already runs EmbeddingGemma 2 on `:8946`. A UEBA tier does
  not need a new foundation model; it needs the volume/LLM split.
- **Call: trial** the split (encoder over the sampled slice, LLM only on escalated cases),
  measured against the current judge on one botsv2 run; **ignore** LogLM itself until its
  licence is published.

### 2.10 Benchmarks to buy, not build: three open instruments Portal can adopt as eval lanes.

- **SOCBench** ([socbench.org/detection](https://socbench.org/detection/), fetched 2026-12-10) —
  757k labelled NetFlow flows, deterministic 1,205-unit sample, four agent personas, code open. The only board with Foundation-Sec in an agent harness (§2.3).
- **OrgForge-IT** ([arXiv 2603.22499](https://arxiv.org/html/2603.22499), 2026-03, **MIT**):
  synthetic insider-threat benchmark, 96.4% noise, deterministic ground truth; its leaderboard
  shows triage F1 and verdict F1 dissociate and that baseline false-positive rate varies by two
  orders of magnitude at equal verdict accuracy. Directly relevant to Portal's ranking problem.
- **HIDBench** ([arXiv 2605.21773](https://arxiv.org/abs/2605.21773), 2026-05-20): host-log
  intrusion detection across DARPA-E3/E5 and NodLink; frontier models degrade to MCC < 0.5 on
  noisy logs.
- **Call: trial** SOCBench first (Portal already speaks NetFlow-ish telemetry and DuckDB), the
  other two as watch.

### 2.11 Adversary emulation: the flagship project is stalled; the content library is not.

- **Apache Caldera**: latest release **5.3.0 (2025-04-24)**; incubating since 2025-12-19; the
  ASF board report of **2026-10-21** records "no commits to master since 2026-08-27", 67 open
  PRs, no committer independence, no Apache release
  ([board minutes](https://www.apache.org/foundation/board/minutes/Caldera.html)). CVE-2025-27364
  (CVSS 10.0) is patched in 5.1.0+.
- **Atomic Red Team**: active, MIT, the technique library Caldera's Atomic plugin consumes
  ([atomicredteam.io](https://www.atomicredteam.io/), fetched 2026-12-10).
- **Where Portal differs:** Portal has an adversarial *generation* lane
  (`modules.security_redteam`) and a risk-hunt replay, but no emulation plan and no
  detection-coverage scoring against a technique.
- **What it means:** do not adopt Caldera now — a stalled project with an unpatched-by-default
  web app and a 10.0 CVE is the wrong dependency for a defensive platform. Atomic Red Team is
  the reusable half.
- **Call: ignore** Caldera (maintenance risk); **watch** Atomic Red Team as content for a future
  coverage lane.

### 2.12 DFIR tooling released in-window that Portal's detection module could consume.

- **Hayabusa 4.5.2** (2026-12-08) — XSS fix + EVTX-in-image scanning (§2.5).
- **Zircolite 4.10.2** (2026-12-02) — §2.5.
- **MISP modules 3.1.5/3.1.6** — §2.8.
- Nothing in-window changes **YARA-X** or **angr-mcp** beyond what the second pass already
  recorded (`docs/research/LANDSCAPE_SECOND_PASS_20261210_v2-deep-flash.md`, Area 12/14); not
  repeated here.

### 2.13 Security-model candidates, with refusal behaviour and fit stated.

| Candidate | What it is | Fit | Evidence | Call |
| --- | --- | --- | --- | --- |
| **OrcaCyber Qwen4-35B-A3B Abliterated/Uncensored** ([announcement](https://xitter.gq/OrcaCyberHQ/with_replies), 2026-12-04; HF `orcarouter/Qwen4-35B-A3B-abliterated…`) | Same base as the security seats, refusal-direction removed | Two GGUF builds, "running locally on a single 24GB GPU"; about the same footprint as the seated oQ4e | Vendor: benign over-refusal 4.4%→1.2%, MMLU-Pro 85.6→86.8, GSM8K 95.3→95.3, CMMLU 90.4→92.0 | **trial** as the redteam/uncensored variant and as the `auto-security` abliterated arm; not the reviewer |
| **Horus Cyber Nano 1.2** ([card](https://tokenai.llc/projects/models/horus-cyber-1-2), 2026-12-08) | 16B multimodal MoE reasoning model for authorized security analysis, secure code review, terminal workflows, screenshot understanding; BF16+F32, GGUF + vision projector shipped | 16B → BF16 ≈32 GB and a GGUF quant comfortably inside 64 GB | Vendor descriptions only; **no public benchmark** | **watch** — licence is a custom "TokenAI Custom License", unread |
| **OrcaCyber Flint 1.1 Abliterated** ([announcement](https://prtimes.jp/main/html/rd/p/000000154.000138449.html), 2026-12-03) | 39.8B MoE / 2.5B active coding-agent model, 262k ctx, **MLX 18 GB** build | Fits with room | OrcaCyber: refusal 82%→24%, no significant loss on MMLU/MMLU-Pro/GSM8K/CMMLU; coding benchmarks not measured on the abliterated build | **trial** on the uncensored coding lane, not the main coder |
| **OrcaCyber GigaChat 4** ([announcement](https://www.zaikei.co.jp/releases/3758410/), 2026-12-09; 37B-A4B, 1M ctx) | Coding model, base claims LiveCodeBench v6 85.0, SWE-bench Verified 70.8, SWE-bench Multilingual 61.67 | BF16 76.5 GB is too big; a 4-bit would fit but **none is published** | Base-model claims only | **watch** — no local quant |
| Foundation-Sec-8B-Reasoning | seated | — | §2.3 | **keep** |

Note on the OrcaCyber Qwen4 build: Portal already registers two OrcaRouter abliterated models
(`portal5/orcarouter-inkling-2-mini-abliterated`, `orcacyber-nano-1.0`), so the pattern is
established and the weights are a drop-in shape. The risk is that an abliterated base also
loses the refusal that keeps the *reviewer* honest — which is why this is a trial on the
redteam/uncensored lane, not the reviewer.

### 2.14 One correction to prior ground, and one thing this note could not verify.

- **Correction:** `docs/research/LANDSCAPE_SECOND_PASS_20261210_v2-deep-flash.md` Area 12 says
  "no newer Foundation-Sec weight" and stops there. That is true, but it leaves the impression
  the seat is fully evidenced. It is not (§2.3), and the daily seat it sits beside is
  contradicted by the same board (§2.4).
- **Not verified:** whether PEAK's Assistant runs against a local OpenAI-compatible endpoint as
  cleanly as its README claims (the blog says bring-your-own-model + user MCP servers); whether
  Zircolite's ARM64 binary is current at 4.10.2; whether MISP core's AGPL is acceptable for a
  separate host service here (operator decision); LogLM's licence. Each is named in UNPROVEN.

## 3. Model seat table — current, strongest local candidates, trial

Read at HEAD `8561dc403`. A seat is the `model_hint` of a workspace (`config/portal.yaml`), and
"fits" uses the 64 GB guardrail: ~48 GB usable by the GPU by default, and the refuse list in
`KNOWN_LIMITATIONS.md:863-875` (a >100B MoE whose 4-bit weights exceed 50 GB is refused).
Speeds are the publisher's/community's, never ours.

**The single most important fact in this section:** the model Portal seats twice on security
(`Qwen4-35B-A3B-oQ4e-mtp` — `security-reviewer` and `security-investigator`) was released
**2026-12-04**, is **#1 on the local-model
index for December 2026**, is Apache-2.0, and takes **text, image and video** input
([HF blog](https://huggingface.co/blog/qwen4), [LLMCheck 2026-12-07](https://llmcheck.net/blog/state-of-open-source-local-llms-december-2026/),
[AA comparison](https://artificialanalysis.ai/models/comparisons/qwen4-35b-a3b-vs-qwen4-max)).
That makes several seats below *older than a model Portal already has*.

| # | Seat (workspace) | Current model | Role / why it was chosen | Strongest candidates in-window | Fit (source) | Call |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `auto-daily` (`:990`) | `Nemotron-3.5-Lightning-30B-A3B` Q4_K_M ctx32k | Fast everyday text-only assistant; Nemotron 3.5 generation | **Qwen4-35B-A3B** (AA Intelligence 25; §2.4 has the board numbers); **Muse Glimmer 30B** (Meta, 35/43 DataAnalytics) | Qwen4 4-bit 34.9 GB MLX, 27 GB min; Muse 18 GB | **trial** A/B on agentic tasks; the Sec-ACE board puts Nemotron 17th of 18 |
| 2 | `auto-coding` base (`:1257`) | `Qwen3.8-27B` Q4_K_M ctx96k (dense) | Most accurate 27B on structured/coding work; DataAnalytics 38/43 | **Ornith-1.5-35B-A3B** (an abliterated build is already registered as `portal5/ornith15ab-35b`, a *variant*, not the seat); **Flint 1.1** (39.8B-A2.5B, MLX 18 GB); **GigaChat 4** (37B-A4B, SWE-V 70.8) | Ornith Q4 23 GB download, 131k ctx; Flint MLX 18 GB; GigaChat BF16 76.5 GB, **no 4-bit published** | **trial** Ornith 1.5 vs Qwen3.8 on the same WFE lane; **watch** Flint/GigaChat |
| 3 | `auto-coding?variant=laguna` (`:1318`) | `Laguna-XS-2.1` 33B-A3B | Agentic multi-turn loop for opencode/Claude Code | Ornith 1.5 35B-A3B (vendor SWE-V **79.0**, TB2.1 68.5); Qwen3-Coder-Next 80B-A3B (SWE-V 70.6–71.3) | Ornith Q4 23 GB; Coder-Next 4-bit MLX **44.9 GB** — "fits" but no headroom | **trial** Ornith; **ignore** Coder-Next (residency) |
| 4 | `security-reviewer` (`:2946`) | `Qwen4-35B-A3B-oQ4e-mtp` | Analyst reasoning over indexed telemetry, 262k ctx, low effort | Nothing fitted beats it on Sec-ACE; **OrcaCyber Qwen4 abliterated** is the same base with refusal removed | OrcaCyber: "single 24 GB GPU", two GGUF builds | **keep** reviewer; **trial** abliterated only on the redteam lane |
| 5 | `security-investigator` (`:2992`) | same | Hunt lead, high effort, no tools | same | — | **keep** (protocol in `SEC_ACE_DEFENSE_TRIAL_20261206.md` unrun) |
| 6 | `hunt-reasoning` (`:3018`) | `gemma4:26b-a4b-it-qat-ctx8k-hunt` | Parses JSON answers; temp 0; 8k window; 8 concurrent | **Qwen4-35B-A3B** (same base as the lead; JSON parse is not a knowledge task); Gemma 4 26B A4B scores **4** on AA Intelligence Index — the weakest seated model on a general index | Qwen4 at 8k ctx is small; but engine batching is oMLX 8-wide | **trial** swap to a Qwen4/Inkling judge and measure parse rate + notables quality; **watch** |
| 7 | `auto-security` base (`:1890`) | `Inkling-2-Mini-oQ4e-mtp` 26.4B/3.4B | Blue-team generalist, tool-capable | **OrcaCyber Qwen4-35B-A3B abliterated**; **Horus Cyber Nano 1.2** (16B multimodal security) | Qwen4-abl 24 GB GPU; Horus 16B | **trial** Qwen4-abl on the abliterated arm; **watch** Horus (licence unread) |
| 8 | `auto-security::security-expert-foundation-sec-8b` (`:2406`) | `Foundation-Sec-8B-Reasoning` Q8_0 | Fed-evidence council expert | No newer Foundation-Sec; **Horus Cyber Nano 1.2** claims the same role at 16B | 16B | **keep**; the gap is an instrument (§2.3), not a model |
| 9 | `auto-reasoning` (`:2473`) | `K2-Horizon-MoVA-36B-A4B` Q4_K_M ctx64k | Dedicated reasoning seat | **Nemotron 3.5 Bolt 74B-A9B** (46 GB @4-bit — the biggest model that fits a 64 GB Mac); Qwen4-35B (already a variant here) | Bolt 46 GB leaves ~2 GB KV headroom at 8k (arithmetic, not measured) | **trial** Bolt 74B on a reasoning WFE lane; **watch** until KV fit is measured |
| 10 | `auto-documents` (`:2726`) | `gemma4:26b-a4b-it-qat-ctx32k` | Document production | Qwen4 native multimodal; Granite Docling V2 is a *parser*, not a writer (prior note) | Qwen4 vision | **keep**; no in-window document-writing model beat it |
| 11 | `auto-research` (`:2793`) | `Nex-N2-mini` UD-Q4_K_M ctx32k | Research synthesis | Qwen4-35B-A3B (25 AA, agentic); Kimi/GLM too big | 34.9 GB MLX | **trial** Qwen4 as the research seat — it edges Qwen3.8-Flash-Next on DeepSWE/NL2Repo/AutomationBench |
| 12 | `auto-vision` (`:2873`) | `qwen3-vl:32b-ctx16k` | Vision-language | **Qwen4-35B-A3B** — natively multimodal, already local, one generation newer than Qwen3-VL | 34.9 GB MLX incl. 0.45B vision encoder | **trial** (verify the oQ4e build ships the vision tower before swapping) |
| 13 | `auto-compliance` (`:3061`) | `Qwen3.8-27B` Q4_K_M ctx96k | Retrieve-then-structure; think:false | Qwen4-35B (1M ctx) but **Qwen3.8 beats it on DataAnalytics 38 vs 34** | 17 GB vs 34.9 GB | **keep** — the structured-data evidence favours the dense 27B |
| 14 | `compliance-mapping` + council trio (`:3356-3435`) | Qwen3.6-35B-A3B · Qwen3.8-27B · granite4.1:30b · DeepSeek-R1-0528-8B | Lineage diversity for council | no in-window change | — | **keep** |
| 15 | `task-router` (`:3639`) | `gemma-4-E4B-it-OBLITERATED` Q4 ctx2k | Layer-1 intent classifier, tiny/fast | none better at 2k ctx | — | **keep** |
| 16 | platform embedder (`config/backends.yaml:1200`, `:8946`) | `google/embeddinggemma-2` 768d | Single platform embedder (memory, RAG, compliance, Bully) | **Nemotron-3.5-Embed-1B** (68.60 RTEB public, multimodal, 1.55B); Nemotron-3.5-Embed-8B (74.57, but too big to co-reside) | 1B ≈ 3 GB BF16, ≈1 GB 4-bit; 8B ≈ 17 GB | **trial** the 1B: +7.7 RTEB over EmbeddingGemma-300M and it embeds page images |
| 17 | VL reranker (`:8942`) | Qwen3-VL reranker | Compliance/RAG second stage | **Nemotron-3.5-Rerank-8B** — ViDoRe v3.1 **60.49 vs Qwen3-VL-Reranker-8B 59.17** in the same run | 8.4B | **trial** a same-corpus rerank comparison; +1.3 nDCG and ~14% fewer agent tokens claimed |

Sources for the rows above (all fetched 2026-12-10 unless dated): Qwen4-35B-A3B
([HF blog, 2026-12-04](https://huggingface.co/blog/qwen4)), DataAnalyticsBench
([Plotly, 2026-12-04](https://plotly.com/blog/qwen4-35b-a3b-plotly-data-analytics-bench/)),
local-model index ([LLMCheck, 2026-12-07](https://llmcheck.net/blog/state-of-open-source-local-llms-december-2026/)),
Ornith 1.5 ([delta review, 2026-08-20](https://www.datallmlab.com/blog/ornith-1-5.html);
[local-coding guide, 2026-12-06](https://dev.to/bhavya_arora/best-local-coding-models-for-16-32-and-64-gb-december-2026-1dm8)),
Flint 1.1 / GigaChat 4 ([OrcaCyber 2026-12-03](https://prtimes.jp/main/html/rd/p/000000154.000138449.html);
[2026-12-09](https://www.zaikei.co.jp/releases/3758410/)), Qwen3-Coder-Next
([report 2026-02-28](https://arxiv.org/html/2603.00729); [residency 2026-08-13](https://automatosx.medium.com/ornith-35b-qwen3-6-27b-or-qwen3-coder-next-pick-the-right-local-coding-model-for-your-mac-586e7fa4c934)),
Sec-ACE ([blog 2026-12-02](https://blogs.cisco.com/ai/cisco-foundation-ai-sec-ace-measuring-cybersecurity-agents)),
Nemotron 3.5 Embed/Rerank ([arXiv 2026-12-01](https://arxiv.org/html/2612.02850);
[ViDoRe board, fetched 2026-12-10](https://leaderboard.mteb.org/benchmark/ViDoRe-v3.1-reranking)),
Horus Cyber Nano 1.2 ([card 2026-12-08](https://tokenai.llc/projects/models/horus-cyber-1-2)),
Nemotron 3.5 Bolt 74B ([64 GB tier list, 2026-12-04](https://canirunmodel.com/unified-memory/64gb/)).

### 3.1 The three swap trials worth running first

1. **`auto-vision` → Qwen4-35B-A3B (seat 12).** Portal already runs the model, already runs the
   vision path, and is a generation behind on the seat. Lowest cost, clearest question: does an
   image task that works on `qwen3-vl:32b` work on the seated Qwen4 build? The only real risk is
   the oQ4e quant's vision tower.
2. **`auto-daily` Nemotron 3.5 Lightning → Qwen4-35B-A3B (seat 1).** The only seat a public
   board actively contradicts (§2.4). Cost: one bench lane, then the daily WFE.
3. **`auto-coding` Ornith-1.5 vs Qwen3.8 (seat 2).** An abliterated Ornith 1.5 build is already
   registered as `portal5/ornith15ab-35b:q4_K_M-ctx256k` (`config/backends.yaml:116`, coding
   group `:391`), so the 35B-A3B shape is a known quantity on this host; the seat has never been
   put next to the base. Vendor SWE-V 79.0
   (OpenHands) vs Qwen3.8's 61.7 SWE-bench Pro (different benchmark — the trial must use one
   harness, and Portal's is the WFE lane).

### 3.2 Whole classes Portal does not use

- **A purpose-built telemetry encoder** (LogLM class) as a volume tier below the LLM judge — §2.9.
  Portal has no such tier and pays an LLM call per judged cell.
- **A small multimodal embedder** (Nemotron 3.5 Embed-1B) that embeds page images and text into
  the *same* space. Portal embeds text only; its compliance corpus and OCR output are images of
  text.
- **An abliterated twin of the seated base** (OrcaCyber Qwen4) for the redteam/uncensored lane,
  so the production seats keep their refusals.

### 3.3 What does **not** fit, restated so it is not re-proposed

Kimi K3 (2.8T, 1.56 TB — [repo](https://huggingface.co/moonshotai/Kimi-K3)), Kimi K3.1 Pro,
GLM-5.3 (753B), DeepSeek V4.1, MiniMax M3.1, Qwen3-Coder-Next at comfortable context (44.9 GB
4-bit), Ling 3.2 Flash (571 GB FP8), OrcaCyber Hy4 Flash (138 GB Mix-128G). Each exceeds the
64 GB working set by the guardrail's own arithmetic (`KNOWN_LIMITATIONS.md:863-875`). Abliterated
releases of several of these bases exist and are refused on the same arithmetic, not on their
quality.

## 4. Other areas — what is new beyond the prior notes

The second-pass note already covered 27 areas. This section only adds items it did not have,
or corrects it. Where I did not re-open an area I say so rather than implying coverage.

| Area | New in this pass (beyond prior notes) | Evidence (dated) | Call |
| --- | --- | --- | --- |
| **Coding / agents** | **Ornith 1.5** (MIT, 2026-08-19) — 35B-A3B, vendor SWE-V **79.0** (OpenHands), TB2.1 68.5, GGUF/MLX/NVFP4; an abliterated build is already registered here (`config/backends.yaml:116`) | [launch/delta](https://www.datallmlab.com/blog/ornith-1-5.html), [local-coding guide](https://dev.to/bhavya_arora/best-local-coding-models-for-16-32-and-64-gb-december-2026-1dm8) (2026-12-06) | **trial** (§3) |
| | **Flint 1.1** — 39.8B-A2.5B, 262k ctx, Apache-2.0, **MLX 18 GB** build; OrcaCyber abliterated twin (2026-12-03) | [OrcaCyber release](https://prtimes.jp/main/html/rd/p/000000154.000138449.html) | **watch** |
| | **GigaChat 4** — 37B-A4B, 1M ctx, base claims LiveCodeBench v6 85.0 / SWE-V 70.8 / SWE-Multilingual 61.67 | [OrcaCyber release](https://www.zaikei.co.jp/releases/3758410/) (2026-12-09) | **watch** (no 4-bit) |
| | **Qwen3-Coder-Next** — 80B-A3B, SWE-V 70.6–71.3 across three scaffolds, but 4-bit MLX is **44.9 GB** | [tech report](https://arxiv.org/html/2603.00729) (2026-02-28), [residency](https://automatosx.medium.com/ornith-35b-qwen3-6-27b-or-qwen3-coder-next-pick-the-right-local-coding-model-for-your-mac-586e7fa4c934) (2026-08-13) | **ignore** (residency at 64 GB) |
| **RAG / embed / rerank** | **Nemotron 3.5 Embed + Rerank** (OpenMDW-1.1, 2026-12-01): Embed-1B 68.60 RTEB public (vs EmbeddingGemma-300M 60.92, Qwen3-Embedding-0.6B 61.04); Embed-8B 74.57; Rerank-8B **#1 ViDoRe v3.1 at 60.49** vs Qwen3-VL-Reranker-8B 59.17; 3.5 preserves text embeddings so **no reindex** | [arXiv 2612.02850](https://arxiv.org/html/2612.02850), [MTEB board](https://leaderboard.mteb.org/benchmark/ViDoRe-v3.1-reranking) | **trial** both (§3) |
| **Vision** | Qwen4-35B-A3B is natively multimodal (text/image/video) and already seated; the vision seat (`qwen3-vl:32b`) is a generation older | [HF blog](https://huggingface.co/blog/qwen4) (2026-12-04) | **trial** (§3) |
| **Data** | Qwen4 is the 3rd-cheapest of 65 models on DataAnalyticsBench but scores **34/43** vs Qwen3.8-27B **38/43** — the data/compliance seats should stay dense | [Plotly](https://plotly.com/blog/qwen4-35b-a3b-plotly-data-analytics-bench/) (2026-12-04) | **keep** Qwen3.8 on data-shaped seats |
| **Memory** | CTI-REALM found seeded memory closes **33%** of the performance gap between smaller and larger agent models — a direct argument for the Graphiti trial the prior note ranked first | [arXiv 2603.13517](https://arxiv.org/html/2603.13517v2) | **strengthens** the prior Graphiti trial |
| **Security eval instruments** | SOCBench, OrgForge-IT (MIT), HIDBench — three open boards Portal could adopt | §2.10 | **trial** SOCBench |
| **Pipeline / engines** | No in-window change beyond the prior sweep: oMLX 0.8.6 is still an rc, Ollama 0.40.22 still an rc, OWUI already on 0.14.0 | prior notes, re-read 2026-12-10 | **keep** |
| **Compliance** | No newer OSCAL content that changes `oscal_export.py:12`; no NERC date that closes `T3-COMPLIANCE-REG-001` | prior notes | **keep** |
| **ICS/OT** | Only new item found is Caldera's OT plugin, inside a project that has not committed since 2026-08-27 (§2.11) | [ASF board](https://www.apache.org/foundation/board/minutes/Caldera.html) | **not deeply swept** — named in §7 |
| **Music / video / speech / ASR / OCR / CAD / browser** | Not re-swept in this pass; the 2026-12-10 second pass measured each and nothing has a newer release inside this window that I opened | `docs/research/LANDSCAPE_SECOND_PASS_20261210_v2-deep-flash.md` | **no change claimed** |

## 5. New module candidates (ranked)

Ranked by (a) does it close a capability Portal lacks, (b) can it run on this host, (c) is the
licence clean. Each is a proposal for the operator; nothing here is built.

1. **`hunt-prepare` — PEAK Threat Hunting Assistant as a prepare-phase arm**
   ([Cisco-Talos/PEAK](https://github.com/Cisco-Talos/PEAK), **Apache-2.0**, blog 2026-01-29).
   *What:* agent teams that research a topic (public + local), generate and refine a falsifiable
   hypothesis, scope it with ABLE, discover which SIEM sources can answer it, and emit a
   step-by-step hunt plan with queries. *Why:* Portal's hunt is blind by design and has no way to
   be aimed at a suspicion; PEAK is the missing *Prepare* stage, and it is MCP-native with
   bring-your-own-model, naming Foundation-Sec-8b-Instruct as a supported model (Portal seats the
   Reasoning variant, `config/portal.yaml:2406`).
   *Shape:* either a standalone host CLI/launcher (no new service) or an MCP server the
   `security-reviewer` calls before `investigation_start`. *Fit:* pure Python, user-supplied MCP
   servers, any OpenAI-compatible endpoint — the local Pipeline qualifies. *Trial:* run its
   harness on one hypothesis against `:9099`; compare the plan against a human-written one.

2. **`cti` — MISP as a read-only intelligence service**
   ([MISP modules 3.1.6](https://github.com/MISP/misp-modules/releases), 2026-11-23).
   *What:* a store of actors, campaigns, indicators, sightings and events with importers for
   Velociraptor, Hayabusa/Chainsaw, osquery, Timesketch and cloud audit logs. *Why:* Portal has
   technique *names*, not intelligence; a hunt cannot say "this entity matches a known campaign".
   *Shape:* MISP core + Postgres as a host service, a thin read-only MCP (`search_events`,
   `lookup_indicator`, `push_event`) beside the existing fleet. *Licence:* MISP core is AGPL —
   fine as a separate service, an operator decision before embedding. *Fit:* Docker/arm64,
   modest RAM. *Trial:* import one public feed, answer three questions from a hunt.

3. **`evtx` — offline Windows-event scanning (Zircolite) in the detection module**
   ([Zircolite 4.10.2](https://github.com/wagga40/Zircolite/releases), 2026-12-02).
   *What:* run the existing Sigma corpus over collected EVTX/JSONL at 7.7 s per 478 MB on a
   10-core M1 Max; ARM64 binary; `--timeline` and `--timesketch` output. *Why:* Portal can only
   hunt what Splunk already indexed; DFIR evidence on disk is invisible. *Shape:* a CLI wrapper
   behind `detection_mcp.py` (`scan_evtx`), no new service. *Licence:* not read in full in this
   pass — verify before shipping it in a container. *Trial:* scan one OTRF dataset and compare
   hits with the same rules converted to Splunk.

4. **`volume-tier` — a telemetry encoder below the hunt judge**
   (design from [LogLM/SOCBench](https://socbench.org/detection/), 2026-07-10).
   *What:* an encoder that scores the whole sampled slice cheaply and escalates only unusual
   sequences to the LLM judge. *Why:* Portal pays one Pipeline call per judged cell at
   `MODEL_CONCURRENCY = 2`; the board evidence says a purpose-built encoder beats LLMs on
   accuracy *and* cost at volume. *Licence/fit:* the product (LogLM) is not open — this is a
   design candidate until an open encoder exists; Portal's own EmbeddingGemma 2 + the existing
   `similar_to_known`/`misfit` generators are the cheap first version. *Trial:* encoder-score the
   botsv2 slice, escalate top-k, compare recall@50 against the current judge.

5. **`detection-coverage` — ATT&CK technique → test → detection-present**
   ([Atomic Red Team](https://www.atomicredteam.io/), MIT, fetched 2026-12-10;
   [Caldera](https://github.com/mitre/caldera) as the stalled orchestrator, §2.11).
   *What:* for a technique, run its atomic test in the lab, then ask the detection module whether
   the estate's telemetry saw it. *Why:* Portal can generate rules and hunt, but nothing closes
   the loop "does this rule fire on this behaviour". *Shape:* host job + the existing detection
   MCP; no agent. *Trial:* five discovery techniques, score logged/alerted as the public
   Caldera lab does (3 of 5 in the 2026-11-03 write-up). *Guard:* lab-only, never the live estate.

6. **`socbench` — a detection eval lane** (`module: eval`, so it merges only for a bench run)
   ([code](https://github.com/DeepTempo/socbench/tree/opensource), fetched 2026-12-10).
   *Why:* the only board with Foundation-Sec in an agent harness; deterministic 1,205-unit
   sample; gives Portal a second, cheaper instrument beside Sec-ACE. *Trial:* one model, one
   persona, compare with the published row.

**Not proposed as modules:** Vigil/Wazuh Autopilot/AiSOC/Argus (SIEM-coupled duplicate of
Portal's pipeline; only their propose→gate→execute→ledger *pattern* is worth copying, §2.7);
Horus Cyber Nano (a model, §2.13); PEAK as a *service* (start as a CLI, §5.1).

## 6. Top trials for operator review

Fifteen, ordered by value per hour. "Cost" is what the trial needs, not what the change costs.
None of these is a seat swap by itself; each ends in a receipt the operator reads.

| # | Trial | Cost | What it would prove |
| --- | --- | --- | --- |
| 1 | **`auto-vision` → Qwen4-35B-A3B** (already local) | one vision WFE lane | That the newest local multimodal model, already seated elsewhere, is at least as good as `qwen3-vl:32b` on Portal's own images — and that the oQ4e quant ships the vision tower |
| 2 | **Entity-keyed join stage in the hunt** (design, not code) | one generator on `events`/`behaviours`; botsv2 before/after | That the source-centric → entity-centric gap is the cause of botsv2 3/15, and that an entity join moves it (kyoushi/santos/russell must not regress) |
| 3 | **PEAK prepare-phase arm** | run PEAK's harness against `:9099`, one hypothesis | That a hypothesis/ABLE plan produces a better hunt than the blind arm on the same estate |
| 4 | **pySigma 2.x** (still the top security item from the prior pass) | backend-plugin compat + rule corpus run | Whether Portal's agent-fed Sigma path can leave a 1.x line that carried two sandbox-escape advisories |
| 5 | **MISP as a CTI service** | one container + Postgres, one public feed | That a hunt can resolve "known campaign" for an entity, and that DFIR imports land |
| 6 | **Zircolite EVTX scan behind detection MCP** | CLI wrapper + one OTRF EVTX set | That the same Sigma rules find the same behaviour in offline evidence, at the published speed |
| 7 | **`auto-daily` A/B: Nemotron 3.5 Lightning vs Qwen4-35B-A3B** | one bench lane, then daily WFE | That the seat the Sec-ACE board puts 17th of 18 is or is not the right daily driver |
| 8 | **`auto-coding` A/B: Ornith 1.5 vs Qwen3.8-27B** | one WFE coding lane | That the vendor's 79.0 SWE-V (OpenHands) survives Portal's harness, against the most accurate 27B |
| 9 | **Platform embedder: Nemotron 3.5 Embed-1B vs EmbeddingGemma 2** | one reindex slice + 1k-query comparison | Whether +7.7 RTEB public is real on Portal's corpus, and whether image embedding helps compliance retrieval |
| 10 | **Reranker: Nemotron 3.5 Rerank-8B vs Qwen3-VL reranker** | same-corpus rerank of the existing top-50 | The +1.3 nDCG and ~14% token saving on real queries, not the board |
| 11 | **Sec-ACE defense protocol (already written, unrun)** + SOCBench as a second instrument | the existing `SEC_ACE_DEFENSE_TRIAL_20261206.md` harness | The relative order of hunt seat / Inkling / Foundation-Sec on the same items |
| 12 | **OrcaCyber Qwen4 abliterated on the redteam lane** | one GGUF, one generation run | That an uncensored twin of the seated base keeps quality (vendor: MMLU-Pro 85.6→86.8) on the offensive-generation lane — and never on the reviewer |
| 13 | **Skeleton-first Sigma generation** (`sigma_from_technique`) | one tool + the ATT&CK/D3FEND catalog Portal already has | That a deterministic skeleton lifts local-model rule quality to the 27B-vs-SigmaHQ level the CloudCom paper measured |
| 14 | **UEBA volume/LLM split** | encoder pass over one botsv2 slice + escalation | That cheap scoring + escalation beats judging every cell on recall@50 and wall-clock |
| 15 | **`auto-reasoning`: Nemotron 3.5 Bolt 74B-A9B vs K2-Horizon-MoVA-36B** | one reasoning WFE lane; measure KV fit at 8k first | Whether the biggest model that fits a 64 GB Mac is usable at 46 GB resident, or false-fits |

## 7. Verdicts, and what I did not get to

### Adopt

**Nothing from this pass.** Every candidate above needs a receipt before it changes a file. The
prior pass's two adopts (Zeek 9.0.2, the OpenSCAD pin) still stand and are not re-opened here.

### Trial (the 15 above, grouped)

- **Seats:** #1, #7, #8, #15 (four model trials, each one WFE lane).
- **Retrieval:** #9, #10 (embedder, reranker).
- **Security method:** #2, #3, #11, #13, #14.
- **Security tools:** #4, #5, #6, #12.

### Watch

- **Horus Cyber Nano 1.2** — the only 16B multimodal security model in-window; licence unread, no
  public benchmark.
- **Flint 1.1 / GigaChat 4** — good coding claims, but one is unmeasured on the abliterated
  build and the other has no 4-bit quant.
- **Atomic Red Team** as content (§2.11), **OrgForge-IT / HIDBench** as instruments (§2.10).
- **Vigil / Wazuh Autopilot** as *patterns* (§2.7), not as systems.

### Ignore (criterion named)

| Item | Criterion |
| --- | --- |
| Kimi K3, Kimi K3.1 Pro, GLM-5.3, DeepSeek V4.1, MiniMax M3.1, Ling 3.2 Flash, Hy4 Flash | cannot run on a 64 GB arm64 Mac (weights 138 GB–1.56 TB) |
| Qwen3-Coder-Next | cannot run comfortably — 44.9 GB 4-bit leaves no headroom at 64 GB |
| Apache Caldera | maintenance risk: no commits since 2026-08-27, no Apache release, 67 open PRs, and a CVSS 10.0 CVE class |
| AiSOC | licence: AGPL-3.0, incompatible with embedding |
| LogLM *itself* | licence/weights not published — fails the local-weights test until proven; the architecture is a trial instead |
| PyPI `mlx-lm` Qwen4 path | prior finding, unchanged: `qwen4_moe` is still open PRs; day-to-day stays on oMLX |

### What I did not get to

- **ICS/OT** was not deeply swept. The only item opened was Caldera's OT plugin, inside a stalled
  project; Portal's `icsot` module (scapy/Modbus) has no in-window candidate recorded here.
- **Music, video, speech, ASR, OCR, CAD, browser** were not re-swept; the 2026-12-10 second pass
  measured each, and I opened no newer release that would change one. That is a gap in this
  note's coverage, not a finding that nothing changed.
- **No live numbers.** Every speed, F1 and nDCG in this note is a publisher's or third party's.
  Portal has not run any of it.
- **Quant availability** for Horus Cyber Nano and GigaChat 4 was not confirmed beyond what the
  release pages state; both are marked accordingly.
- **Licence text** for Zircolite, MISP core, and Horus was not read in full — flagged in
  UNPROVEN.
