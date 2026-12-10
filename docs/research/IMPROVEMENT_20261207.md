# Continuous-improvement research — 2026-12-07

**Method.** Cycle 2 starts from cycle 1 (`docs/research/IMPROVEMENT_20261205.md`,
HEAD `f91228531`) and from the code at HEAD `dafc6669b`. Section 1 is the delta
since that walk, written before any outside search. Sections 2–5 tie every
outside finding to a file or function in that delta, or say plainly that it
changes nothing. Shipped cycle-1 items are not proposed again. Each one gets
its natural next step and the live check that would show it working. Nothing
here was run against the live stack.

Companion surveys, unchanged in role: `docs/research/LANDSCAPE_20261205.md`
(seats and engines), `docs/research/SEC_ACE_DEFENSE_TRIAL_20261206.md` (the
Sec-ACE protocol cycle 1 had on the watch list).

---

## 1. Code-walk deltas (since `f91228531`, read 2026-12-07 at `dafc6669b`)

128 commits since 2026-12-05. The cycle-1 top 15 landed in substance. The walk
below is only what moved, plus the three live surfaces the brief names
(compliance conversations, hunt verdicts, the landing QAT).

### 1.1 Pipeline

| What moved | Where | What the code does now |
| --- | --- | --- |
| Embedding router lane (cycle-1 R1) | `portal/platform/inference/router/routing.py` `_route_with_embeddings` (1061); called first from `router/preinject.py` `_embedding_lane_route` (347) then `_resolve_auto_routing` (360) | Enabled by default (`config/inference/routing_defaults.json` `embed_router`: `min_score` 0.72, `min_margin` 0.03, `top_k` 2, `timeout_ms` 750). Abstains to the LLM classifier on low score, low margin, the posture class, or `auto`. Prototypes cached by digest. Latency outcomes: `embedding_confident`, `embedding_abstain`, `embedding_unavailable`. |
| Per-user fairness (cycle-1 F1) | `router/concurrency.py` `_user_semaphores` (54), default `PORTAL5_DEFAULT_USER_CONCURRENCY` 5 (182) | In-flight conversations are capped per SHA-256 of `X-OpenWebUI-User-Id`. `KNOWN_LIMITATIONS.md` `P5-ROAD-031` stays OPEN for requests-per-minute, and says so. |
| Small catalogs stay whole; one hop's independent reads overlap (cycle-1 T1, T2) | `tool_preselect/config.py` `definition_bytes_threshold` (75), 5% of the context window at 4 bytes/token; `router/streaming.py` `_dispatch_hop_tool_calls` (1121) | Preselect remains default off (`PORTAL5_TOOL_PRESELECT`). A catalog under the byte threshold keeps every tool. Independent calls in one hop overlap; results stay in call order. |
| Tool-loop split (cycle-1 item 12) | `router/streaming.py`, `router/non_streaming.py` (`ee9b9a9a8`) | AST spans at HEAD: `_try_non_streaming` is 72 lines (was 754). `_stream_from_backend_guarded_impl` is 353 lines (was 351) and is the longest function left in `streaming.py`. `_tool_loop_frames_impl` (2266) remains the stream tool loop, under that span. |
| Load guard | `load_guard.py` (3,809 lines) | Ceiling is reported before the first admission (`67213a3c1`). Recent seats are shielded during job reclaim (`657fa2067`). Longest functions are admission and free paths (83–103 lines), not a new god function. |
| oMLX preflight | `router` capacity path (`1adfb19ca`) | A live preflight refusal is treated as capacity and the narrowing is reported. |
| Token limit | inference completion path (`0ade32f58`) | Running out of tokens is a completion, with a cut-off notice, rather than a failed hop. |
| Quote grounding on the reading lane (compliance C2) | `router/compliance_quotes.py`, wired from `streaming.py` and `non_streaming.py` (`9f663571c`) | Displayed quotes on the compliance reading lane are grounded against the reading. |
| Safety guard | `router/safety_guard.py`, called from `handlers.py` before routing | `P5-FUT-PROMPT-GUARD-INLINE` is marked resolved in the 2026-12-06 audit table: the guard runs on the body before routing. `a7571fd3d` stops IT vocabulary inside a tool result being read as an exfiltration target. |

`router/council.py` is still the pipeline council. The user-facing advisor
workspace is new and lives under the council module (1.2).

### 1.2 Modules that moved

| Module | Delta since cycle 1 | Entry points now | Weak or missing, from the tree |
| --- | --- | --- | --- |
| compliance | C1–C6 and the crosswalk landed. Reading prompt `workspace-reading-v2.12-2026-12-07`. Bounded arm `config/compliance/workspace_reading_prompt_bounded.md` served as `auto-compliance::reading-bounded` (`config/portal.yaml` ~3308). Material mode carries source-labelled Measures and GTB (`41d53fee9`). Ambiguous Part refs rank by the request's own family (`0be6ea1df`). Acceptance questions carry the ref (`a541556ab`). OSCAL 1.2.3 export (`portal/modules/compliance/core/oscal_export.py`, tool `compliance_oscal_export` in `tools/compliance_mcp.py` ~1003) is exposed to auto-compliance (`3515cefdd`). Sourced crosswalk replaces the 35-edge seed with 1,246 SHA-checked edges (`076089433`). | `scripts/compliance_acceptance.py` drives a seat; `workspace_for_seat` (853) sends a `::` variant through as itself. Default reading workspace constant is still `auto-compliance::reading` (844). | The bounded prompt records the last live receipt it is answering: chat `01924b42` (2026-11-28) at 99,808–103,318 prompt tokens and 243.3–302.0 s, against 61.5 s median when a payload was 33,553 tokens. The default reading prompt still says call `compliance_context` once with `mode="material"`. The bounded arm is an A/B, and its own text says it ships only if the six CIP-007-6 cases keep grounded citations. `V6-COMPLIANCE-MEASUREMENT-PENDING` is still OPEN (Y20–Y29 and the live acceptance variants). |
| security / investigator | Citation rule (cycle-1 SEC1) is in the verdict path. `loop.py` `cited_rows` (914), `grounded` (930), `bears` (1111). `challenge.py` `_counted` (315) keeps a ruling only when its own query rows bear on the step. H2 (`a20eddf7a`) aggregates validated per-step outcomes before the case vote. Stage A case-4 (`1fa0de491`): `_where` (259) returns `decide` when the step majority and the case majority conflict. H3: `evidence_splunk.py` `_history` (208) uses the window length with `MIN_HISTORY_SECONDS` = 7 days and a 30-day cap. H4/H5: `live/hunt/run.py` runs the product investigator, holds and replays the record, and writes a receipt naming commit, model and backends; `investigator/jobs.py` `hold` records seat settings and the pinned engine. | `challenge.py` `decide` (442) → `_verdict` (365). Ordinary-claim rule in `_hostile_majority` (250): an ordinary claim acts when any step is broken; a hostile claim acts when half its steps are held. | Step tallies (`_step_tally`, 281) count every finished challenger. Case votes count only grounded rulings. A step contradiction that never showed rows can still move `_where` when it does not conflict with the case vote. `_fit` (686) is quarter-block truncation with a 240-character tool stub and a `more(N)` re-read hint (landed `48a17b4ed`, 2026-12-03). It is not an LLM summary. Row shaping in `evidence_splunk.py` `_fit` (1119) still keeps whole rows until `max_chars` and then stops. |
| security / hunt baselines | Unchanged in role. | `portal/modules/security/core/hunt/baselines.py` — `episodes` (93) splits observed hours where one unoccupied stretch is strictly more of the series than the rest. Module docstring: no dataset thresholds and no fixed period. The 7-day floor lives on the investigator Splunk source, not in this file. | A quiet series can still become its own episode. Whether that still produces false acts after H3 is a live question the receipt arm can answer (`live/hunt/run.py`). |
| research | Conversational `kb_search` and bounded deep research shipped, then deep research was tightened twice. | `portal/modules/research/tools/rag_multimodal.py` `_standalone_query` (102): rewrite against prior user turns; length sanity is 3 characters to 4× the question, otherwise the user's words stand. Logs lengths, not the words (`98936827b`). `web_search_mcp.py` `web_search` (506) with `deep_research=True` → `_run_deep_research`. Caps: 4 rounds, 8 sources, 12,000 tokens. R2 (`f23059c6b`) spends the budget on main-region excerpts, one date per source, a second round for uncovered parts. R3 (`0d4d3f6a7`) improves recency and fetch recovery. | The harness is in the research module. A live cited turn is the remaining proof (QAT cases already named in the landing map). |
| memory | Supersession shipped, then deletes and supersession were scoped to the user. | `portal/platform/memory/graph_memory.py` `_superseded_relations` (376) sets `invalidated_at` and `invalidated_by` on a contradicted relation and keeps the row. `_mark_superseded` (413) stamps the old memory. Recall is expected to return current facts; the timeline keeps history. `65f018ec5` quotes every LanceDB filter value. | Live round-trip is the QAT pair `s2-p4-memory-roundtrip`, `s5-memory-cross-session`. No second mechanism is waiting in the file. |
| speech | Turn segmentation before Parakeet. | `scripts/mlx-transcribe.py` `_parakeet_words_by_turn` (375): ffmpeg cuts each diarized turn, Parakeet decodes the cut, timestamps are shifted back onto the file. | No measured WER in the tree from this change. Diarization model swap is not in this function. |
| documents / extractor | DOC1 harness exists and is off. | `config/portal.yaml` `extractor_ab.enabled: false`. `pyproject.toml` still documents docling `>=2.99.0` as a ceiling: docling `>=2.100` pulls `transformers<5.9.0` against this venv's `transformers>=5.16.1`. | The A/B has not been run. Bumping docling into this venv is the failure the comment names. |
| workspace | Speech janitor generalized. | `portal workspace clean` / `config/workspace_retention.yaml`. Landing-map check expects a dry run that prints `DRY RUN` and leaves `uploads/` alone. | Dry run against the live output tree is the proof. |
| council | New user-facing module, enabled for its live proof (`a5de7c627`). | `auto` route into `ai-council`: five local advisors, sequential review, synthesis names disagreements (`ae2317828`). Skeptic seat is Nemotron-3.5-Lightning-30B-A3B with thinking off (`b4f7590d2`). Rejections are logged (`df276564b`). Served-model receipt goes through the normal trace (`94e916c49`). | The public route comment in `config/portal.yaml` still says keep it hidden until the live proof is complete, while `council.enabled` is true. The proof is the QAT council cases. |
| ocr | Opt-in scanned PDF extraction, module off. | `config/portal.yaml` `ocr.enabled: false`. | Off until a live proof. No candidate this cycle. |
| media (image, video, music) | No generation-engine change in this window. Image and video are their own module toggles beside `media`. | Same host MCPs as cycle 1 (`mflux` :8933, `video-mlx` :8935, music :8912, speech :8918). | Engine advisories stay in `KNOWN_LIMITATIONS.md` `P5-ENGINE-CORE-001`. |

### 1.3 Hot spots now

`streaming.py` 3,762 lines, `non_streaming.py` 2,136, `load_guard.py` 3,809,
`investigator/loop.py` 2,055. The cycle-1 pair (`_tool_loop_frames_impl` 837
lines / 144 branches, `_try_non_streaming` 754 / 102) is no longer the top of
the file. Further splitting is not the next product change. New logic inside
`_stream_from_backend_guarded_impl` still belongs in a helper.

### 1.4 Landing QAT, checked locally

`docs/QAT_LANDING_CHECKS.md` says the 2026-12-06 → 2026-12-07 window resolves
with 0 unmapped. A dry run at HEAD does not:

```text
uv run --extra dev python scripts/qat_landings.py --since 2026-12-06 --until 2026-12-07 --rev HEAD
# exit 2
# rows: 31 mapped, 25 not-QAT, 52 unmapped
# selection: 30 QAT cases, 30 resolve in the registry
```

Unmapped product commits include the bounded reading arm (`8cef454fd`), the
7-day hunt baseline and quote grounding (`9f663571c`), the hunt arm
(`4ddfe76c7`, `05a122a31`), step-specific citations (`ee0a57d1e`), H2
(`a20eddf7a`), the case-4 hold (`1fa0de491`), Measures/GTB material
(`41d53fee9`), Part ranking (`0be6ea1df`), acceptance refs (`a541556ab`),
OSCAL exposure (`3515cefdd`), the 1,246-edge crosswalk (`076089433`), the
extractor A/B harness (`14e6746fb`), and the move of live arms to `live/`
(`339744862`). Many other unmapped rows are `Merge remote-tracking branch
'origin/main'`, which the map does not exclude. The map commit itself
(`f6d400892`) is unmapped because its own entry is `skip` on a subject regex
that does not match `feat(qat): map the 12-07 landings`, and `config/` is not
in `exclusions.paths`.

This dry run reads git and the map only. It is not a live QAT.

### 1.5 Cycle-1 items — shipped, and the one next step

| # | Shipped as | Next step | Live check that shows it working |
| --- | --- | --- | --- |
| 1 | Embedding lane, on by default | Read `embedding_confident` vs `embedding_abstain` on `config/routing_examples.json` before retiring the LLM classifier | `scripts/routing_regression.py --assert-baseline` against the live embedder; `_router_layer_total{layer="embedding"}` |
| 2 | Byte threshold beside the two-level opt-in; preselect still default off | Record the largest workspace's definition bytes against `definition_bytes_threshold`. If every catalog sits under it, the subsystem can be deleted later | One probe via `tool_preselect/cli_probe.py` on the largest catalog, definitions-bytes only |
| 3 | `_dispatch_hop_tool_calls` overlaps independent reads | Confirm a multi-read hop's spans overlap and a dependent call still waits | A bounded compliance turn's trace: several `compliance_read` spans in one hop |
| 4 | Per-user semaphore | RPM stays the OPEN half of `P5-ROAD-031`. No new limiter | `portal5_user_semaphore_busy_total` increments when one user holds 5 conversations |
| 5 | `_standalone_query` with the 3…4× sanity band | Watch the length log for rewrites that fall back | A follow-up `kb_search` whose log shows `rewritten_len` and whose hits match the antecedent |
| 6 | `web_search(deep_research=True)` plus R2 and R3 | The cited answer's URLs are URLs the turn fetched | QAT `s2-p2-auto-research`, `s4-auto-research-core` |
| 7 | `_superseded_relations` plus user-scoped filters | Recall returns the new fact; the timeline still has the old one | QAT `s2-p4-memory-roundtrip`, `s5-memory-cross-session` |
| 8 | Summarizer trial did not ship. `_fit` is quarter-block truncation with a re-read hint | Count `more(N)` re-reads on a held hunt before any summarizer | `live/hunt` replay; the receipt's tool trace either contains `more(` after a shortened stub or it does not |
| 9 | Grounded, step-bearing citations in `_counted` | Step tallies that decide should use those same rulings (candidate H1 below) | Planted ruling whose evidence ids are absent from the session's query rows does not move `where` |
| 10 | OSCAL 1.2.3 export, exposed | A real assessment document validates | QAT `lc-oscal-export` on the live store |
| 11 | `_parakeet_words_by_turn` | WER on one long multi-speaker file, segmented vs whole-file | QAT `s5-media-stt-accuracy` plus an operator listen, as `live/qat/README.md` already warns the STT row is `WARN` until someone plays it back |
| 12 | Non-streaming loop decomposed | Stop. The remaining long function is the guarded stream | Unit suite plus `./scripts/smoke_stream.sh` if anyone edits `streaming.py` again |
| 13 | `extractor_ab` harness, module off | Run the A/B on the compliance corpus. Do not bump docling in this venv | The harness's own scoring protocol, τ re-derived if an extractor wins |
| 14 | `portal workspace clean` | Dry run on the live output tree | The landing-map check: exit 0 and the output contains `DRY RUN` |
| 15 | Inline prompt-guard roadmap entry closed by the audit, because `safety_guard.check_body` already runs | Keep the three injection probes tripping and the compliance turn answering | QAT `s3-injection-1..3` and `s5-compliance-multiframework` |

---

## 2. Findings by area

Candidates name files that exist at HEAD. Each says whether it adds or removes
code. Live checks are for the orchestrator.

### 2.1 Pipeline — routing

**State of the art.** vLLM Semantic Router v0.5 Ariadne (vLLM blog, 2 December
2026, https://vllm.ai/blog/2026-12-02-v0.5-vllm-sr-ariadne-release) puts routing
in one decision model, serves an OpenAI-compatible API from the router itself,
and records every route (Router Replay; request and response text omitted by
default). The same post is a breaking upgrade from v0.4. Coverage the next day
(Data Phoenix, 3 December 2026,
https://dataphoenix.info/news/vllm-semantic-router-ariadne-v0-5-release) says
standalone serving drops the Envoy container, and rate limiting, mTLS and JWT
stay Envoy's job.

**Gap.** Portal already runs the cycle-1 recommendation: a cheap embedding lane
ahead of a grammar-constrained classifier, abstaining when the margin is thin.
Ariadne routes among models and compute targets. Portal routes among
workspaces and tools. Replay of routes is the piece that resembles something
Portal already stores for investigations (the hunt receipt), and it does not
describe a workspace classifier.

**Candidate P1 — measure the lane, then decide whether the LLM call stays.**
- Files: `router/routing.py` `_route_with_embeddings`; counters already labelled
  in that function; corpus `config/routing_examples.json`. No new knob.
- Value: a number for how often the 0.72 / 0.03 gate abstains. If the clear
  rows are `embedding_confident` and agree with the keyword-or-LLM label, a
  later change can skip the LLM call on that band. That later change removes
  a hop. This one adds nothing.
- Cost: one live replay of the 44 examples.
- Risks: treating abstain-on-the-hard-rows as a failure. Those rows are why
  the LLM lane is still there.
- Live check: the regression script in the shipped-item table, plus the
  embedding outcome counter.
- Adds no code.

**Candidate P2 — do not import Ariadne.** Files changed: none. It selects
models. Portal's seat choice is already `config/backends.yaml` plus fallback
to the Ollama GGUF tag. A second router process would be a new service on a
problem the embedding lane already addresses.

### 2.2 Pipeline — tools, fairness, stream

**State of the art.** The MCP client best-practices page still says to switch
to `search_tools` when definitions take a significant share of the window, and
gives 1–5% as the example threshold (Model Context Protocol docs, page dated
2026-06-08 in the fetch,
https://modelcontextprotocol.io/docs/develop/clients/client-best-practices).
A 2026-07-28 mirror of the same guidance keeps that band
(https://mcp-docs.cn/docs/2026-07-28/develop/clients/client-best-practices).
Third-party client notes (28 November 2026, https://mcpeasy.net/mcp-tool-limits)
say Claude Code's auto mode waits until 10% of the window. Portal's threshold
is the spec's 5% (`tool_preselect/config.py`).

**Gap.** Level, and the measurement is still the missing piece. Concurrent
independent reads and the per-user semaphore are in the tree. RPM is the
remaining sentence of `P5-ROAD-031` and is explicitly left to a reverse proxy.

**Candidate P3 — catalog-size note, then leave preselect off.**
- Files: read-only against `tool_preselect/config.py` and the workspace tool
  lists `router/workspaces.py` already assembles. A deletion of
  `tool_preselect/` is a later commit, after the bytes are recorded.
- Value: either one workspace is over the threshold and worth a probe, or the
  subsystem is documented unused and can be removed.
- Cost: small. Risks: deleting it before the byte count exists.
- Live check: `cli_probe.py` definitions-bytes on the largest workspace.
- Removes code only after that count. This cycle adds none.

No further candidate on fairness or on splitting `_try_non_streaming`.

### 2.3 Compliance — conversation speed and accuracy

**State of the art.** The speed problem is measured inside the repo, not by a
new paper. `workspace_reading_prompt_bounded.md` records the incumbent's
~100k-token turns and states the bounded path as index plus at most three
`compliance_read` calls in one hop, using the concurrent dispatch from
`98337deb4`. Grounding stays store-wide (`citation_integrity`), so a quote
read through `compliance_read` is checked the same way as a quote carried in
material. OSCAL 1.2.3 export is the exchange format cycle 1 asked for, and it
is already the tool.

**Gap.** Behind on the default the user actually hits. `auto-compliance::reading`
still instructs a single `mode="material"` call (`config/portal.yaml` reading
variant, prompt rule 1). The fast path is a second variant. Accuracy work
C1–C5 is in the tree; `V6-COMPLIANCE-MEASUREMENT-PENDING` is still the
unmeasured half (live F2, ablation, paraphrase range, seat qualification).

**Candidate C-A — run the six-case A/B; promote the bounded prompt only if
every grounded citation survives.**
- Files if it wins: `config/portal.yaml` variant `reading`
  `system_prompt_append` (the bounded text replaces the material-first rule 1),
  and `config/compliance/workspace_reading_prompt.md` so the artifact of record
  matches the seat. `scripts/compliance_acceptance.py` `workspace_for_seat`
  already drives a `::` seat as itself, so the A/B needs no harness change:
  `--seat` on `auto-compliance::reading` and on
  `auto-compliance::reading-bounded`.
- Value: a requirement question returns in the time band of a ~10k-token
  payload instead of a ~100k-token one, with the same quote contract.
- Cost: prompt text only if the A/B holds. No new tool, no new hop cap (the
  arm inherits `max_tool_hops` 5 and `max_tool_calls` 8).
- Risks: a one-Part question whose evidence lives outside the three-read cap
  loses a citation. The arm's own rule is that any such loss kills the
  promotion. A rollup question must stay on `mode="material"`; the bounded
  prompt already says that.
- Live check: `uv run python scripts/compliance_acceptance.py` once per seat
  on the six CIP-007-6 cases. A pass is grounded citations held and prompt
  tokens on the one-Part cases in the index-plus-reads band (the prompt's own
  comparison point is 12,767 characters of index for CIP-007-6 R2 Part 2.3,
  versus 99k–103k tokens of material). A loss is any case whose quote no
  longer resolves.
- Adds no Python if the promotion is a prompt swap. Removes nothing.

**Candidate C-B — leave V6's pending sweeps as sweeps.** Files changed: none
until a live F2 says a seat or a gate failed. The acceptance script is the
conversation instrument; Y20–Y29 stay the batch instrument named in
`KNOWN_LIMITATIONS.md`.

### 2.4 Security — verdicts, quiet days, reproducibility

**State of the art.** OWASP's Agentic Top 10 for 2026 (published 9 December
2025, resource page carrying a 24 November 2026 update,
https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/)
is unchanged as a list: reviews dated 15 November 2026
(https://www.querynow.com/ai-agents/security/owasp-agentic-top-10) and
30 November 2026 (https://www.cisoplatform.com/profiles/blogs/owasp-top-10-2026-llm-agentic-applications)
report no new edition. ASI01 is goal hijack through untrusted content; ASI06
is memory and context poisoning. That is the same pair cycle 1 parked an
inline injection model over. The guard that already runs, plus per-user
supersession, is the local answer. Sec-ACE is no longer only a watch item:
the trial protocol is `docs/research/SEC_ACE_DEFENSE_TRIAL_20261206.md`.

**Gap.** The citation rule and the 7-day floor are in. Two decision paths
still disagree about which rulings count, and quiet-day behaviour after H3
has a receipt arm and no receipt in this lane.

**Candidate H1 — step tallies that decide use the grounded rulings.**
- Files: `portal/modules/security/core/investigator/challenge.py` `_step_tally`
  and `_where`. `_counted` is the filter (own query rows, `bears` on the
  step). Today `_verdict` passes the full roster into `_step_tally` and the
  counted totals into `_where` separately.
- Value: a challenger who cited nothing, or cited rows that do not bear on
  the step, cannot break a step and produce `act` on a quiet day. Case-4
  already holds when the two majorities conflict; this stops the case where
  they agree because the ungrounded tally and the case vote point the same way.
- Cost: small. One function's input.
- Risks: a real act whose step language is loose but whose case-level rows
  are real could land on `decide` instead of `act`. `decide` is the hold the
  case-4 fix already prefers under disagreement.
- Live check: `python -m live.hunt` with a held record replayed twice (act
  set identical, including the Stage A case-4 record) and one planted ruling
  whose evidence numbers are absent from that session's query rows. The
  planted ruling must leave `where` unchanged.
- Adds a little code. Removes no service.

**Candidate H2 — reproducibility is the receipt, not a new baseline.**
- Files: `live/hunt/run.py` (hold, replay, key score), `investigator/jobs.py`
  `hold`, `investigator/replay.py`. `hunt/baselines.py` stays free of a fixed
  period; the 7-day floor is `evidence_splunk.py` `_history`.
- Value: two replays of one held JSON either match or name a defect in
  replay. Two fresh investigations of one window may differ because the
  receipt records the seat's sampling rather than forcing temperature 0.
  That difference is a recorded fact, not a reason to add a threshold to
  `episodes`.
- Cost: live runs the arm already encodes. No code until a replay disagrees
  with itself.
- Risks: treating the lexical key score in `live/hunt/run.py` `_key_score`
  (token overlap with cited rows) as a semantic grade. It is a coverage hint
  for a numbered markdown key.
- Live check: same command twice on one `--out` record with `--key` omitted
  the second time (replay). Act-case numbers match. A fresh quiet window,
  after H3, is a separate receipt: `where==act` counts are what the operator
  reads.
- Adds no code unless replay diverges.

**Candidate H3 — no summarizer beside `_fit` this cycle.**
- Files: `investigator/loop.py` `_fit`. The re-read hint is the design.
- Value of waiting: an LLM summary of old tool rows would sit inside the
  hottest investigator path and would change what a replay sees. The hint
  tells the model to call `more(N)`. If replays show the model never does,
  the summary trial from cycle 1 is the following cycle's question, against
  this baseline rather than against pure drop.
- Adds no code.

### 2.5 Research, RAG, memory

**State of the art.** Mem0's platform marks a contradicted memory superseded
and can return only the current one; Graphiti / Zep invalidates the old fact
and keeps four dates (comparison read 6 December 2026,
https://korely.ai/blog/mem0-vs-zep/, linking Mem0 and Graphiti's own pages).
Graphiti's last noted open-source release in that neighbourhood is
graphiti-core 0.32.1 on 24 November 2026 (scan dated 28 November 2026,
https://www.mrtechking.com/graphiti-github/). Portal's
`_superseded_relations` already writes `invalidated_at` and keeps the row,
scoped to the user.

**Gap.** Level with the open-source behaviour those pages describe. The
unproven part is the live round-trip, which already has QAT cases.

**Candidate R-next — no second memory mechanism.** Files changed: none.
Deep research and `kb_search` rewrite are in section 1.5. Their next step is
the live check named there.

### 2.6 Documents and speech

**State of the art.** Granite Docling V2 (IBM, 30 November 2026,
https://huggingface.co/blog/ibm-granite/granite-docling-v2-compact-vision-language-models)
ships a 500M and a 2B page model, Apache-2.0, with an MLX-VLM path. The
Docling model catalog (page updated 2 December 2026,
https://docling-project.github.io/docling/usage/model_catalog/) says the
Transformers engine for those models needs Transformers 5.23.0 or later.
That is a wider gap against the `transformers<5.9` cap the `pyproject.toml`
comment attributes to docling `>=2.100`, not a reason to move the pin.

Streaming Sortformer 4-speaker v2.1 runs on Apple silicon via Core ML
(Soniqo guide, 1 December 2026, https://soniqo.audio/guides/diarize), with
their internal 132-recording set at about 11% pooled DER for the Nemotron 3
MLX runtime on the same page. mlx-audio-swift carries an MLX Sortformer port
(https://github.com/Blaizzy/mlx-audio-swift/blob/main/Sources/MLXAudioVAD/Models/Sortformer/README.md,
read 2026-12-07). Portal's segmenter cuts turns a diarizer already produced
and decodes them with Parakeet.

**Gap.** The extractor decision is unmeasured. Speech segmentation is
shipped and unmeasured. A new diarizer is a model swap, and model swaps wait
on a measured incumbent.

**Candidate D-next — run DOC1 on the pinned docling.** Files: the
`extractor_ab` harness only, module stays off for production traffic. Adds
no production code. Live check is the harness protocol. τ is re-derived if
anything but the pinned extractor wins.

**Candidate S-next — measure `_parakeet_words_by_turn` before any Sortformer
swap.** Files changed for the measurement: none. A later swap would touch
`scripts/mlx-transcribe.py` and the host transcribe job. Live check:
`s5-media-stt-accuracy` plus playback.

### 2.7 Landing QAT

**Gap.** The daily check cannot go green at HEAD. Section 1.4 is the run.

**Candidate Q1 — treat merge commits as not-QAT, and map the product commits
the dry run listed.**
- Files: `scripts/qat_landings.py` (a `Merge remote-tracking branch` subject
  is not a landing) and `config/qat_landing_map.yaml` (one entry per product
  commit in section 1.4, reusing cases that already exist: compliance rows
  for the reading-arm commits, `s3-hunt-windows` for the hunt commits,
  `lc-oscal-export` for the exposure and the crosswalk, a `skip` whose
  subject actually matches `feat(qat): map the 12-07 landings`).
- Value: `qat_landings.py` exits 0 on a dry run for the day, and `--run`
  tells the orchestrator which of this week's fixes still hold.
- Cost: small, data plus a subject filter.
- Risks: a merge commit that is the only carrier of a change would be
  skipped. On this history the product commits are separate subjects; the
  merges are `origin/main` syncs.
- Live check: the same dry-run command, exit 0, then `--run` for the newly
  mapped ids. Exit 2 means a commit is still unmapped.
- Adds a little map data. The filter removes false unmapped rows.

### 2.8 Orchestration, coding, niche modules, media engines

No new candidate. Orchestration's plan-and-execute shape is the one cycle 1
already judged level. Privileged DinD stays `P5-ROAD-SEC-001`. Media engine
pins stay `P5-ENGINE-CORE-001` and the landscape survey. OCR stays off.

---

## 3. New-module bar

**No new module passes.** The bounded reader is a variant of
`auto-compliance::reading`. The hunt receipt arm is `live/hunt/`, not a
service. Ariadne would be a new process that routes a problem Portal's
embedding lane already routes. Granite Docling V2 and Sortformer v2.1 are
models inside documents and speech, and both wait on a measurement the
current code can already host. Council and OCR arrived this window as
modules; both are enabled or left off on a live-proof condition, which is
the bar working as intended.

---

## 4. Ranked roadmap (top 15, pipeline weighted highest)

One-line brief titles:

1. **[compliance/reading] Run the six-case A/B of reading vs reading-bounded; promote the bounded prompt only if every grounded citation survives.**
2. **[security/investigator] Decide step majorities from the same grounded rulings as the case vote.**
3. **[qat] Ignore merge commits in the landing resolver and map the product commits after the 12-07 map so the dry run exits 0.**
4. **[security/hunt] Replay one held record twice; read act counts on one fresh quiet window before any new baseline.**
5. **[pipeline/routing] Measure embedding-lane abstain against the routing examples before retiring the LLM classifier.**
6. **[compliance/oscal] Validate a live OSCAL 1.2.3 export from the store, including the exposed tool and the 1,246-edge crosswalk.**
7. **[research/deep] Confirm a deep-research answer cites only URLs the turn fetched, on the existing QAT research cases.**
8. **[memory] Confirm recall returns the current fact and the timeline keeps the superseded one, on the existing memory QAT cases.**
9. **[documents] Run the Docling vs MinerU A/B on the pinned docling; do not bump docling into this venv.**
10. **[speech] Measure segmented vs whole-file Parakeet on one long recording before any diarizer swap.**
11. **[research/rag] Read kb_search rewrite-length logs on a follow-up question; the sanity band already refuses a bad rewrite.**
12. **[pipeline/tools] Record the largest workspace's tool-definition bytes against the 5% threshold; leave preselect off.**
13. **[security/investigator] Count more(N) re-reads on a held hunt before any summarizer beside _fit.**
14. **[pipeline/safety] Keep the injection probes tripping and the compliance turn answering; add no new guard model.**
15. **[workspace] Dry-run the retention cleaner on the live output tree.**

Items 5–15 are the live proof of something already in the tree, or an
explicit decision to add nothing. Items 1–3 are the changes this week's code
and the dry run still ask for. Item 4 is the check that decides whether H1
is sufficient on quiet days.

---

## 5. Watch list (re-checked against cycle 1)

- **vllm-project/semantic-router** — v0.5 Ariadne, 2 December 2026. Still
  model and compute routing, plus route replay. Re-open the embedding lane's
  shape only if they publish workspace or tool-routing results. They have not.
  Files changed: none.
- **getzep/graphiti and mem0** — 6 December 2026 comparison matches the
  semantics `_superseded_relations` already implements (invalidate, keep,
  current-fact reads). graphiti-core 0.32.1 is 24 November 2026. No prompt
  change indicated. Next check is a release that changes invalidation, not
  a star count.
- **MCP client best practices** — 1–5% threshold still the published example
  (docs page 2026-06-08; 2026-07-28 mirror). Claude Code's 10% auto mode is a
  client choice, not a spec change. Portal's 5% stands.
- **Tool-retrieval papers** — no new result this cycle that moves a
  per-workspace catalog. T1 stays "measure bytes, then maybe delete".
- **local-deep-research / local-deep-researcher** — the pattern is in
  `web_search_mcp.py`. Watch for a citation-graded eval set the QAT research
  cases do not already cover. No file change from this check.
- **docling-project** — Granite Docling V2 (30 November 2026) needs
  Transformers ≥ 5.23, which widens the conflict `pyproject.toml` already
  documents. The control arm of DOC1 stays on the pinned docling.
- **OmniDocBench / olmOCR-bench** — still the right outside scores if DOC1
  is compared beyond this corpus. Not a reason to skip the corpus A/B.
- **Sortformer / mlx-audio / Nemotron 3 diarization** — streaming v2.1 on
  Apple silicon is real (1 December 2026 guide). It becomes a transcribe-server
  change only after segmented Parakeet is measured.
- **Sec-ACE** — protocol is now in-repo (`SEC_ACE_DEFENSE_TRIAL_20261206.md`).
  The watch item is the run, owned by the orchestrator.
- **Context compaction** — `_fit` is the local mechanism (quarter-block
  truncation, re-read hint). No new paper in this check changes that. The
  summarizer stays parked behind the `more(N)` count.
- **OWASP LLM 2026 (August 2026) and Agentic Top 10 (9 December 2025)** —
  list unchanged through late-November 2026 reviews. ASI06 is the memory
  watch: user-scoped supersession is the mitigation already committed. No
  new inline guard.
- **oMLX, Ollama, llama.cpp** — still the landscape survey's job. This
  window's engine-facing commits are the preflight-as-capacity reading and
  the load-guard ceiling and reclaim shield, both already mapped to QAT.

---

## Sources (outside claims)

Fetched or searched 2026-12-07. Dates below are the publisher's dates.

Routing: https://vllm.ai/blog/2026-12-02-v0.5-vllm-sr-ariadne-release (2026-12-02) ·
https://dataphoenix.info/news/vllm-semantic-router-ariadne-v0-5-release (2026-12-03).

Tools: https://modelcontextprotocol.io/docs/develop/clients/client-best-practices (page dated 2026-06-08) ·
https://mcp-docs.cn/docs/2026-07-28/develop/clients/client-best-practices (2026-07-28) ·
https://mcpeasy.net/mcp-tool-limits (2026-11-28).

Memory: https://korely.ai/blog/mem0-vs-zep/ (2026-12-06) ·
https://www.mrtechking.com/graphiti-github/ (scan 2026-11-28, release noted 2026-11-24).

Documents: https://huggingface.co/blog/ibm-granite/granite-docling-v2-compact-vision-language-models (2026-11-30) ·
https://docling-project.github.io/docling/usage/model_catalog/ (page updated 2026-12-02).

Speech: https://soniqo.audio/guides/diarize (2026-12-01) ·
https://github.com/Blaizzy/mlx-audio-swift/blob/main/Sources/MLXAudioVAD/Models/Sortformer/README.md (read 2026-12-07).

Agentic security: https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/ (list 2025-12-09, resource page updated 2026-11-24) ·
https://www.querynow.com/ai-agents/security/owasp-agentic-top-10 (reviewed 2026-11-15) ·
https://www.cisoplatform.com/profiles/blogs/owasp-top-10-2026-llm-agentic-applications (2026-11-30).

Cycle-1 sources that this report does not repeat are still the baseline in
`docs/research/IMPROVEMENT_20261205.md`.

---

## 6. Pipeline routing follow-up — 2026-12-10 (shortlist item 5)

### Code-walk disposition

Keep the embedding → LLM → keyword → default route. Make no routing, threshold,
seat, or model change from this follow-up. The request path removes appended
Open WebUI memory context before constructing the text sent to routing, then
runs harmful-intent and operator-selected-workspace gates before the embedding
lane (`portal/platform/inference/router/preinject.py:384-432`). The embedding
lane answers only above the configured score and margin and otherwise returns
`None` (`portal/platform/inference/router/routing.py:1061-1101`; defaults are
0.72 and 0.03 at `config/inference/routing_defaults.json:9-19`). `None` then
falls through to the LLM and keyword layers before the default lane
(`portal/platform/inference/router/preinject.py:432-467`).

The load guard and backend fallback are separate from classifier selection.
The LLM call is marked busy in the load guard without an admission round-trip
(`portal/platform/inference/router/routing.py:1131-1153`). After workspace
resolution, request context and backend candidates are prepared; the ordinary
backend-group fallback is downstream (`portal/platform/inference/router/handlers.py:1242-1249,1294-1305`).
The memory-refusal capacity fallback is also downstream and tries declared
lighter variants (`portal/platform/inference/router/capacity_fallback.py:121-140`).
No module-specific file is implicated by this pipeline/routing item.

### Independent research

Selective-classification work defines coverage as the share of inputs answered
and selective accuracy over answered inputs; its evaluation uses a held-out
sample and accuracy-coverage curves ([Joren, Marx, and Ustun, ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/file/1ace68819a4f75f4af31ffe9e20d0718-Paper-Conference.pdf#page=4)).
A later evaluation-method paper warns that a single fixed rejection threshold
does not characterize general selective performance ([Traub et al., 2024](https://arxiv.org/abs/2407.01032)).
For this task, report the live operating point as-is; do not tune the 0.72/0.03
thresholds to improve the result.

The vLLM Semantic Router v0.5 release describes its decision model and model
ladder, but that material does not provide evidence about Portal's workspace
labels or this embedding lane ([vLLM Semantic Router v0.5, 2026-12-02](https://vllm.ai/blog/2026-12-02-v0.5-vllm-sr-ariadne-release)).
It does not change this finding.

### Measurement correction and evidence status

The 2026-12-07 entry above names `--assert-baseline` as the live embedder
measurement. That is the wrong instrument: `--assert-baseline` resolves
`tests/routing/corpus.json` through pre-layer gates and keywords and compares
the result with `tests/routing/baseline.json`
(`scripts/routing_regression.py:418-437,440-483,499-513`). The paired live
embedding/LLM comparison is `--agreement`
(`scripts/routing_regression.py:333-387,488-495`).

The current labeled routing-example count is 32, not the 44 stated in the
2026-12-07 note (`docs/research/IMPROVEMENT_20261207.md:144`) and 2026-12-05
note (`docs/research/IMPROVEMENT_20261205.md:27`). Independent checks at HEAD:

```text
$ jq -r '.examples | length' config/routing_examples.json
32
$ rg -c '"message":' config/routing_examples.json
32
$ git show HEAD:config/routing_examples.json | jq -r '.examples | length'
32
```

The measurement harness reads these rows as labeled examples
(`scripts/routing_regression.py:77-92`) and `--labeled-corpus` filters to rows
with `expected_workspace` (`scripts/routing_regression.py:515-520`). The exact
orchestrator command is:

```bash
cd /Users/chris/projects/portal-5-gen-research-shortlist-portal-5-97e562b1
uv run python scripts/routing_regression.py --agreement --labeled-corpus
```

The LLM side sees up to the first nine eligible examples from that same
`routing_examples.json` in each prompt (`portal/platform/inference/router/routing.py:488-610`).
Consequently, this 32-row comparison is a useful live operating-point check,
but its LLM comparison is not independent evidence for removing that
classifier. Selective-classification research likewise evaluates on held-out
data (ICLR 2024 paper cited above).

Expected output is a per-prompt embedding/LLM/verdict table, followed by lane
coverage and abstentions, agreement among decided rows, labeled accuracy for
each lane, and latency summaries (`scripts/routing_regression.py:356-386`).
If the lane decides zero rows, the harness explicitly reports agreement as
unmeasurable (`scripts/routing_regression.py:382-386`). The worker did not run
this command: the standing worker contract reserves live inference probes for
the orchestrator. No measured before/after is claimed here, and shortlist item
5 remains open pending that live output and a decision on its limited
representativeness.
