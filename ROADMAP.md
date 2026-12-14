# ROADMAP — Portal 5 open work

This file lists work that is still wanted. Completed milestones stay in `CHANGELOG.md`. Each block below is rendered from its roadmap unit, so the queue and the wiki say the same thing. A now-doable row is a limitation whose pieces already exist.

Open roadmap, ranked. Shipped, canceled, and retired items are not in this queue. An input-side refusal already runs before routing, so `P5-FUT-PROMPT-GUARD-INLINE` is PARKED (2026-12-06): `portal/platform/inference/router/handlers.py` calls `safety_guard.check_body`, and unit `unit-p5-roadmap-p5-fut-prompt-guard-inline` carries its decision, evidence and reopen triggers.

1. `P5-FUT-RBP-MCP-SECURITY` — `config/challenge_classes.yaml` still marks classes `status: aspirational`.
2. `P5-FUT-RBP-LLM-SECURITY-EXPAND` — OWASP probe set expanded to all 10 categories (20 probes); live dogfood run against Pipeline pending (orchestrator).
3. `P5-FUT-ABLATION-CAPTURE-PERSIST` — `portal/modules/security/core/corpus_replay_bench.py` records verdicts and does not record Expert/Hunter handoffs.
4. `P5-FUT-MODEL-CHAINWALK` — `preferred_models` is dead metadata (`scripts/persona_intent_audit.py`). No chain-walk consumes it. `workspace_model` is what `portal/platform/inference/config.py` reads.
5. `P5-FUT-WS-FROM-MODULE` — a workspace is not derived from a module. The served selector remains `workspace_model`.
6. `P5-FUT-SPEECH-002` — see the speech shootout unit. The candidates are not in `config/portal.yaml`.
7. Now doable → landed in compose (2026-12-14): the security MCP HuggingFace cache bind-mounts `${SECURITY_HF_CACHE_DIR:-/Volumes/data01/portal5_security_hf_cache}` (`P5-DISK-001`, `deploy/portal-5/docker-compose.yml`); only the one-time 13 GB volume migration + `security-mcp` recreate remains, orchestrator-owned during restart.
8. Now doable: choose a per-workspace `auto_rag_kb_id` and set `AUTO_RAG_ENABLED`. The call shape in `portal/platform/inference/router/context_inject.py` is already corrected (`SEAM-V1-AUTORAG-001`).
9. Now doable: bind the compliance cancel token on the MCP-protocol path the way `invoke_tool` already does (`HOST-MEMORY-SAFETY-W3-MCP`, `portal/modules/compliance/tools/compliance_mcp.py`).

## Why

A roadmap entry stays only when the code it names is still missing. Items whose implementation is already in tree were steering briefs at finished work, including the inline refusal that now runs before a model sees the turn. The now-doable rows are limitations whose pieces exist, so supply can turn them into a brief without inventing a design.

- **Status**: OPEN. Still wanted. Production speech is `scripts/mlx-transcribe.py` and `scripts/mlx-speech.py`. The shootout has not been run, and the V7 speech candidates are not in `config/portal.yaml`.

P5-FUT-SPEECH-002 is planned work. The current production speech stack is
`scripts/mlx-transcribe.py` — Parakeet-TDT-v3 for the transcript plus Sortformer
(`mlx-community/diar_sortformer_4spk-v1-fp32`) speaker diarization merged at the
word level, American English only, serving on port 8924 — and
`scripts/mlx-speech.py` (`mlx-community/Kokoro-82M-bf16` plus three Qwen3-TTS
12Hz-1.7B variants for custom-voice, voice-design, and base/cloning, and Qwen3-ASR
for plain STT, serving on port 8918). The three bench-only speech candidates from
TASK_MODEL_REFRESH_V7 — Voxtral-Mini-4B-Realtime-2602, Voxtral-4B-TTS-2603, and
Granite-Speech-4.1-2B — are recorded in `CHANGELOG.md` but are not registered in
`config/portal.yaml`. The planned shootout would score WER, keyword F1, TTFT, and
subjective Likert ratings and emit a Pareto frontier for the speech lane.
`live/benchmarks/bench_tps.py` is a text TPS harness and would not exercise
streaming ASR or TTS rendering.

## Why

Speech evaluation cannot reuse the text benchmark because the artifacts are
audio: WER and keyword F1 need a shared audio corpus, TTFT measures first audio
chunk rather than first token, and TTS has no transcript to score. The bench
candidates are kept out of the serving fleet until the shootout runs, so
`config/portal.yaml`, which defines the fleet, registers only the production
speech servers and the roadmap keeps the candidates out of routing.
