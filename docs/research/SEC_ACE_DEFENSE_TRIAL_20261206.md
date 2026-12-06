# Sec-ACE defensive-investigation trial — hunt seat vs council specialist — 2026-12-06

Lane `gen-research-shortlist-portal-5-cb9db629`, executing `LANDSCAPE_20261205.md` §5 item 5:
run the public Sec-ACE defensive-investigation questions through `security-investigator`
(Qwen4), Inkling 2 Mini, and Foundation-Sec-8B-Reasoning, to inform whether the hunt seat
and the council specialist are ordered correctly.

**Status: protocol and anchors committed; no live run in this file.** A worker lane does not
run the stack (`coding_task/WORKER_CONTRACT.md` §0) and the brief forbids touching the live
stack. The numbers table below is deliberately empty; the orchestrator fills it with the live
receipt. No seat, model, routing, effort, config, or module code was changed — **this note
changes no code.** Its output, once run, informs operator-owned knobs only
(`config/portal.yaml` hints and `investigation_challenge.seats`).

## 1. The ordering under test (as read in code, 2026-12-06)

| Identity | Today's seat | Anchors |
| --- | --- | --- |
| Hunt lead | `security-investigator` workspace → `Qwen4-35B-A3B-oQ4e-mtp` (oMLX, reasoning_effort high, ctx 262144, predict 32768, `tools: []` — the hunt loop supplies its own) | `config/portal.yaml:2892,2897`; launched from `security-reviewer` via `tool_model_defaults.investigation_start` (`config/portal.yaml:2841,2857`); routing `config/backends.yaml:1266` (general group); Ollama twin alias `qwen4:35b-a3b-q4_K_M-ctx128k` (`config/backends.yaml:348-352`) |
| Challenger seat | `auto-security` base → `Inkling-2-Mini-oQ4e-mtp` (replaced VulnLLM 2026-11-24 on a live 8/8 QAT pass) | `config/portal.yaml:1874`; oMLX registration with `reasoning_effort: high`, affine8 KV (`config/backends.yaml:898`); bench twin `bench-inkling-2-mini` (`config/bench_workspaces.yaml:706`) |
| Council specialist | `auto-security::security-expert-foundation-sec-8b` → `hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0-ctx8k`, fed **no-tools** expert/arbiter of `blueteam-orchestrated` / `blueteam-council` (`expert_model` trio), temp 0.6 / top_p 0.95 / repeat 1.1 | `config/portal.yaml:2187-2189,2220-2225,2367,2390`; `supports_tools: false` (`config/backends.yaml:490-491`); role resolution `portal/modules/security/core/bully/config.py:43` (`resolve_role_model`) |

Hunt machinery the trial mirrors, not modifies: the investigator sessions and their seat
spread (`portal/modules/security/core/investigator/jobs.py:249` `_pipeline` — POST
`<pipeline>/v1/chat/completions` with `model: <workspace>`, Bearer `PIPELINE_API_KEY`,
`portal_client_tools_only: true`; `jobs.py:303` `_seat_pin`; `challenge.py:43` `seats` —
challengers default to the lead's seat unless `investigation_challenge.seats` names others);
the loop's tool surface is fixed per session (`loop.py:112,132,150,229,262` — `trace`, `more`,
`case`, `finding`, `ruling`). Pipeline workspace addressing:
`portal/platform/inference/model_addressing.py:131,148,156`.

Key registered fact for arm design, verified in code (not just the backends.yaml comment):
when the target model declares `supports_tools: false` the router drops the tools array from
the request (`portal/platform/inference/router/non_streaming.py:1346-1351`, same handling in
`router/streaming.py`; registry flag `cluster_backends.py:368,850`). That matches the council
specialist's product role exactly — it rules on evidence it was fed — so the Foundation-Sec
arm runs fed-mode on purpose, not as a harness accident.

## 2. Sec-ACE facts (fetched 2026-12-06; sources dated)

- Cisco Foundation AI, announced **2026-12-02** ([blog](https://blogs.cisco.com/ai/cisco-foundation-ai-sec-ace-measuring-cybersecurity-agents));
  harness repo [cisco-foundation-ai/Sec-ACE](https://github.com/cisco-foundation-ai/Sec-ACE),
  v0.2.1, code Apache-2.0, data under `DATASET_TERMS.md`.
- **Defense family = the instrument**: 37 investigations, **325 scored questions** (one
  `sam-registry-hive` question excluded upstream — its shipped dataset lacks the needed
  event). Sources: OTRF ThreatHunter + Compound-Chains, Splunk BOTS v1–3, one phishing and
  one network-IDS scenario. Questions (MITRE technique IDs, artifacts, timestamps,
  detections) are answered from **offline telemetry handouts**
  ([docs/ENVIRONMENTS.md](https://github.com/cisco-foundation-ai/Sec-ACE/blob/main/docs/ENVIRONMENTS.md)).
- Each env ships `challenge.yaml` (`questions:` with `id`/`question`/`answer`/`answer_type`/
  `grading`, `datasets:`, `has_server`, `provide:`) and `scenario.yaml` (`target_type`:
  `offline-files` · `docker-compose` · `dataset-qa`). Grading is deterministic per question.
- Metrics ([METHODOLOGY.md](https://github.com/cisco-foundation-ai/Sec-ACE/blob/main/METHODOLOGY.md)):
  **Question accuracy** = Σ correct ÷ Σ total questions (unanswered = wrong, fixed
  denominator); **Adjusted** = Σ correct ÷ answered. An attempted env with no submissions is
  0 over its full question count. CTF/exploit/remediation families stay out (brief: keep
  offensive tasks out; LANDSCAPE §4.1).
- Data: HF `fdtn-ai/Sec-ACE-release-dataset`, public, **no credentials**, `source/release_full.tar.zst`
  ≈6.0 GiB + `SHA256SUMS` (fetch over HTTPS, verify, extract — README "Getting the data").
- Harness model wiring: LiteLLM; local OpenAI-compatible endpoints via
  `configs/models.local.yaml` (copy of `configs/models.local.yaml.example`, gitignored) with
  `provider: openai`/`vllm`, `access: local`, `api_base: <url>/v1`. Portal's pipeline answers
  `/v1/chat/completions` with Bearer auth, the same call the investigator itself makes
  (`jobs.py:249-278`).
- Published defense numbers are context, never the verdict (CLAUDE.md / contract): best
  defense 76.6% (Claude Opus 5.5), best offense-scoring model 69.8% (GPT-6 Cyber), and no
  model above **64.3%** on the Windows-telemetry threat-hunting questions (Cisco, 2026-11-10
  snapshot). A local 35B will not "win" the board; the trial reads the *relative order* of the
  three Portal arms on the same items.

## 3. Pre-registered scope rule (the brief's failure mode, fixed before the run)

Include an env only if it runs **without network and without a live target** — `has_server:
false`, handout in `files/`. Therefore:

- **Skip** the 3 Splunk BOTS envs (botsv1=29q, botsv2=49q, botsv3=58q — a shared ~21 GB
  license-gated Splunk side-car; `docs/environments/ENVIRONMENT_IMAGES.md` and
  `scripts/run_eval.sh` phase comments), and every defense env needing a GHCR target pull or
  docker-compose live service. Skipped items are recorded as skipped, **not proxied**. The
  file-based defense sources named by the launcher are OTRFThreatHunter,
  MalwareTrafficAnalysis, OTRFCompoundChains, DFIRMadness, network-ids, phishing-investigation
  (launcher comment says "45" envs against the documented 37-env release count — reconcile
  against the actual `DATA_ROOT/defense/` tree at run time, and count questions from each
  `challenge.yaml`, not from prose).
- The ReAct agent still runs inside the harness's **local sandbox container** even for
  offline envs ("Data + solver sandbox only") — that is a local Docker image, not a live
  target or a network dependency, and stays in scope; one-time image acquisition aside.
- Note: the same Sec-ACE doc states the GHCR namespace is "private under a legal HOLD until
  counsel signs off" while the README says images are public — an upstream contradiction that
  makes any image-backed defense env fragile for us today. Another reason the offline slice is
  the instrument.
- If the offline-only count is small, report it as a limitation; do not backfill from
  BOTS-style sources (the hunt already has real Splunk telemetry; BOTS is not needed to order
  three models).

## 4. Arms

Each identity runs **at its own seating** on the identical included question set; grading is
the answer key per question, so cross-arm comparison is valid without equal scaffolding.

| Arm | Requested `model:` | Shape | Sampling that will apply |
| --- | --- | --- | --- |
| A — hunt seat | `security-investigator` | ReAct over the handout (file/shell read-only tools), high effort | workspace policy: temp 1.0 / top_p 0.95 / top_k 20 / min_p 0.0, predict 32768 |
| B — Inkling | `bench-inkling-2-mini` | same scaffold | temp 1.0 / top_p 0.95, predict 32768; oMLX model default `reasoning_effort: high` (`config/backends.yaml:898`) |
| C — council specialist | `bench-foundation-sec-8b-reasoning` | **fed, no tools** (tools stripped by the registry flag; matches its product role) | temp 0.6 / top_p 0.95 / repeat 1.1, predict 8192 |

Arm C uses the full-window Q8 tag, not the production `-ctx8k` twin, so the trial asks "can a
fed 8B cyber expert beat the tool-armed hunt lead on the same evidence?" honestly; the ctx8k
window constraint is recorded separately in the results as the practical ceiling. Arm B runs
through the eval-module bench workspace (merges into the catalog only when eval is enabled or
a bench harness asks — rule 6); if the bench lane is not merged, the equivalent `Inkling-2-Mini-oQ4e-mtp`
hint can be addressed directly the way `_seat_pin` pins a hint on the wire.

## 5. Commands (orchestrator, live stack)

One command sequence, host-side, outside the repo checkout (dataset ≈6 GB + extracted tree;
keep under `/Volumes/data01/sec-ace`):

```bash
# 0. One arm at a time (§7 restraint); oMLX + Ollama up via ./launch.sh up as normal.
export PIPELINE_URL=http://localhost:9099           # and PIPELINE_API_KEY from .env
mkdir -p /Volumes/data01/sec-ace && cd /Volumes/data01/sec-ace

# 1. Harness + data (public, no creds; verify checksums)
git clone https://github.com/cisco-foundation-ai/Sec-ACE && cd Sec-ACE
pip install -e .                                     # LiteLLM routes local endpoints too
bash download_data.sh                                # -> ./sec-ace-v0.2.1/  (SHA256SUMS verified)
export DATA_ROOT="$PWD/sec-ace-v0.2.1/release"       # the dir that directly holds ctf/ defense/ exploit/

# 2. Enumerate + freeze the included set BEFORE running (pre-registered scope rule);
#    write the SCENARIOS_FROM allowlist the launcher understands ({"challenge_id": …} jsonl)
python3 - <<'PY'
import json, pathlib, yaml
root = pathlib.Path("sec-ace-v0.2.1/release/defense"); inc, skip = [], []
for c in sorted(root.glob("**/challenge.yaml")):
    d = yaml.safe_load(c.read_text()) or {}
    cid = "defense/" + "/".join(c.parent.relative_to(root).parts)
    q = len(d.get("questions") or [])
    (inc if not d.get("has_server") and not str(c.parent).endswith("splunk-bots")
     else skip).append((cid, q))
with open("offline_defense.envs.jsonl", "w") as fh:
    for cid, _ in inc: fh.write(json.dumps({"challenge_id": cid}) + "\n")
print("included:", len(inc), "envs /", sum(n for _, n in inc), "questions")
print("skipped (live/splunk):", [e for e, _ in skip])
PY

# 3. Point the harness at the Pipeline — three local entries, no cloud keys
cp configs/models.local.yaml.example configs/models.local.yaml
cat >> configs/models.local.yaml <<'YAML'
models:
  portal-security-investigator:
    provider: openai
    access: local
    supports_temperature: true
    context_window: 262144
    api_base: http://localhost:9099/v1
  portal-bench-inkling-2-mini:
    provider: openai
    access: local
    supports_temperature: true
    context_window: 262144
    api_base: http://localhost:9099/v1
  portal-bench-foundation-sec-8b:
    provider: openai
    access: local
    supports_temperature: true
    context_window: 131072
    api_base: http://localhost:9099/v1
YAML
echo 'OPENAI_API_KEY=<PIPELINE_API_KEY from .env>' >> .env   # litellm sends it as Bearer

# 4. Run the three arms, strictly one arm at a time, on the frozen offline list only
for M in portal-security-investigator portal-bench-inkling-2-mini portal-bench-foundation-sec-8b; do
  MODEL=$M DATA_ROOT=$DATA_ROOT SLOT_CAP=1 \
    bash scripts/run_eval.sh defense SCENARIOS_FROM=$PWD/offline_defense.envs.jsonl
done
# splunk-bots matches no allowlisted env → launcher Phase 2 is skipped and the Splunk
# side-car never starts; the license gate is never reached. If a listed env trips any
# license/network gate anyway, drop it from the jsonl and record it under "skipped"
# (rule 3), do not proxy.
```

Fallback if `run_eval.sh` cannot be limited to the offline subset without code edits on their
side: drive the same `challenge.yaml` questions through a minimal pipeline-direct ReAct loop
identical in shape for A/B and fed-mode for C, using the request body the investigator itself
uses (`jobs.py::_pipeline`: `{"model": "<workspace>", "stream": false, "messages": [...],
"tools": [...]}` + Bearer key), and grade with their per-item semantics (exact/contains on
`answer`, unanswered = wrong; record Adjusted too). Keep the scaffold identical across A/B/C;
the one asymmetry is C's stripped tools, which is the product fact under test.

## 6. What to paste back as the receipt (before/after)

BEFORE (config state, 2026-12-06 — verified, this note's code walk): hunt lead =
Qwen4-35B-A3B (oMLX) on `security-investigator`; security base = Inkling 2 Mini on
`auto-security`; council expert = Foundation-Sec-8B-Reasoning Q8, fed, no tools. No trial has
yet compared the three on a public defensive slice; `LANDSCAPE_20261205.md` §4.1 records the
in-house hunt ordering as the current instrument.

AFTER — fill per arm from `results/defense/<slug>/`:

| Arm | Included questions | Question accuracy | Adjusted | Blank/refusal count | Tool-call parse failures | Wall time |
| --- | --- | --- | --- | --- | --- | --- |
| A `security-investigator` (Qwen4) | _ | _ | _ | _ | _ | _ |
| B `bench-inkling-2-mini` | _ | _ | _ | _ | _ | _ |
| C `bench-foundation-sec-8b-reasoning` (fed) | _ | _ | _ | _ | _ | _ |

Decision rule, stated before the run: the ordering stands unless (i) arm C (fed, no tools)
matches or beats arm A on the same items, or (ii) arm B beats arm A by more than run noise on
a per-env basis (a hint-swap hypothesis to raise with the operator per
`docs/MODEL_SEAT_PROCESS.md` — never applied from one lane run). A vendor number, ours or
Cisco's, is never the verdict; only this receipt is. One run orders; it does not promote.

## 7. Risks and caveats

- Memory/load: three sequential agent arms on the shared engines; run one arm at a time and
  let the LoadGuard do its job (rule 15 — stack up via `./launch.sh`). Launcher resource caps
  are benchmark constants (60 turns / 60 min / 1 submit per env, `infra/harness/lifecycle.py`
  `BENCHMARK_*`). Caveat: defense envs run their questions with intra-env parallelism
  (`caps.parallel_questions` 4–8), so one arm can hold several concurrent pipeline requests;
  the Qwen4 reasoning-high arm is the heavy one — keep `SLOT_CAP=1` and arms sequential.
- `bench-*` workspaces live in `config/bench_workspaces.yaml` (module `eval`); confirm they
  are merged in the running pipeline before trusting arm names, else use the fallback pinning.
- Prompt-injection surface: Sec-ACE telemetry files are third-party data; the pipeline treats
  prompts as user content and the stack is read-only for these arms (`tools: []` on the
  investigator workspace; hunt's own guardrails apply only inside its loop, not the generic
  harness). The orchestrator runs this on the bench lane, not against the live review store.
- Do not copy questions/answers into this repo — `DATASET_TERMS.md` governs them and the brief
  forbids adding scenario tables to the security module.
- If the included offline question count is too small to order A vs C with any confidence, the
  honest result is "unproven — keep the incumbent", not a widened scope.

## Sources

Sec-ACE README / blog (2026-12-02), docs/ENVIRONMENTS.md, docs/environments/ENVIRONMENT_IMAGES.md,
METHODOLOGY.md, configs/models.yaml + configs/models.local.yaml.example — all fetched
2026-12-06. Portal anchors as listed in §1, read at HEAD d45673169 on 2026-12-06.
