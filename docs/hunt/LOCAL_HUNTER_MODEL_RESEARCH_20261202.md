# Local hunter model — 2026-12-02

Research note only. It does not seat a model. `docs/MODEL_SEAT_PROCESS.md:9` and `:33`: a measurement exists for a named seat, and "unproven — keep the incumbent" is a final answer. There is no hunter-model seat in that ledger. Downloads, runs, the test bar, and any seat change stay with the orchestrator.

Pages below were opened on 2026-12-02 unless a repo line is cited instead. Estimates are marked. Times from saved hunt logs are wall-clock lines in those files, not a new run by this worker.

## What was already measured

Same script, `coding_task/scratch/coldhunt/hunt.py` in the live checkout (read only). It posts straight to oMLX `http://localhost:8085/v1/chat/completions` (`hunt.py:38`). It does not go through the Pipeline, and it does not use the `security-reviewer` or `hunt-reasoning` seats.

`queue.sh` (no `HUNT_EFFORT`, so the script default applies) ran `Qwen3.8-27B-oQ4e-mtp` on:

- `coding_task/scratch/orca15/ainc7.parquet` 2024-11-05, 1 day → `qwen_attack.md`. Windows sources (Microsoft-Windows-Sysmon). `DONE queries 44, 1380s`. The report's top case is a compromise of `media.office.bnhq7.rotso`.
- same parquet, 2024-11-01, 1 day → `qwen_normal.md`. `DONE queries 45, 1325s`. The report's last line calls routine admin "A confirmed, ongoing compromise".
- `/Volumes/data01/portal5_hunt/coldhunt/santos.parquet` 2022-01-17, 1 day → `qwen_santos.md` (started from `queue2.sh`). `DONE queries 41, 1428s`. The report's top case is a WordPress web shell on that estate.

The current script writes an effort line and defaults `reasoning_effort` to `low` (`hunt.py:34` and `:36`). Those three logs have no effort line, so they were written by a copy that did not record it. The brief states the Qwen runs were thinking effort low, and `queue.sh` does not export `HUNT_EFFORT`. Treat "low" as the brief plus the script default, not as a line inside the log.

Gemma on the same Windows windows, model id `gemma-4-26b-a4b-it-QAT-4bit`: `gemma_attack.md` `DONE queries 4, 43s`; `gemma_normal.md` `DONE queries 8, 113s`. Neither file contains a `# REPORT` section.

`queue4.sh` is in flight with `HUNT_EFFORT=high` and `HUNT_MAX_TOKENS=24000` for `Inkling-2-Mini-oQ4e-mtp`, then a Qwen high-effort ordinary-day arm. This note does not grade those files. Do not wait on them, and do not start a second copy.

## 1. What published evidence predicts this job

The job is the conjunction of four things: many tool turns, SQL against a schema the model has not been shown, abstaining when the innocent explanation holds, and not inventing small facts. No public benchmark opened for this note is that job.

Closest independent signal, Artificial Analysis, Qwen3.8 27B page, opened 2026-12-02: <https://artificialanalysis.ai/models/qwen3-8-27b>

- Intelligence Index v5.0.2 (their composite, not a SOC bench): xhigh 20, medium 18, low 16, non-reasoning 10. Open-weights class median 11. Xhigh is rank 32 of 772 on that index section.
- AA-Omniscience v1.1, xhigh only, on the same page's benchmark list: accuracy 17.30%, non-hallucination rate 71.38%. It often abstains, and it is often wrong when it answers. The page does not publish non-hallucination for medium, low, or non-reasoning.
- AA-PersonalityBench Transparency (truthful, acknowledges uncertainty, non-sycophantic), xhigh: 34. That is a low percentile on their 1–100 scale and is the public number that lines up with overcalling.
- Output tokens on the index: xhigh 128M, medium 89.3M, low 77.3M, non-reasoning 37.5M. API minutes per index task (Alibaba's API, not this Mac): 26.7, 22.4, 18.5, 13.4. Output speed on the comparison table is 69 tok/s for xhigh. Those speeds are not this host.

Also on that xhigh FAQ list, and not a SOC false-positive rate: AutomationBench-AA 48.2%, AA-LCR v1.1 82.0%, AA-Briefcase v1.1 1391. Long context and terminal coding are adjacent skills. They do not score "routine admin is not a compromise."

Text-to-SQL (BIRD, Spider) and SOC false-positive leaderboards were not opened. That gap is stated here so it is not filled with a number.

Vendor tables are discounted. Google's Gemma 4 card reports Tau2 average 68.2% for 26B A4B (31B 76.9%). Thinking Machines' Inkling 2 Mini card, columns Inkling then Gemma 4 31B, Muse Glimmer, Qwen3.8-27B, reports its own AA-Omniscience non-hallucination at 63.4% against the Qwen column 71.4%, DeepSWE v1.1 at 48.2% against Qwen 42.2%, Terminal Bench v2.1 at 71.6% against Qwen 73.0%, and Terminal Bench v4.0 at 5.6% for both. Those are the vendor's runs. They do not override the independent AA xhigh figures, and they do not separate the models on this hunt's overcall.

## 2. Candidates that fit

Host limit from the brief: Apple M4 Pro, 64 GB unified, about 56 GB usable by the GPU, platform stays up. The landscape note records the intent router resident at about 5.4 GiB (`docs/MODEL_LANDSCAPE_REFRESH_20261029.md:12-13`, 2026-10-29, not re-measured here). Quantized weights only. A 64k-context resident size was not published on the cards opened today; KV is unproven until a live RSS reading.

### Qwen3.8-27B — the model already loaded

- Source: `Qwen/Qwen3.8-27B`, Apache-2.0, 27B dense, native context 262,144. Card opened 2026-12-02: <https://huggingface.co/Qwen/Qwen3.8-27B>
- Already served as oMLX `Qwen3.8-27B-oQ4e-mtp` (`config/backends.yaml:737-739`), `supports_tools: true`, `reasoning_effort_default: medium`. The comment at `config/backends.yaml:713-716` records MTP about 17.5–18.6 tok/s versus Ollama GGUF about 12.25 tok/s on this host. That is a recorded comment, not a new measurement.
- The comment names `txgsync/Qwen3.8-27B-oQ4e-mtp`. That page returns 404 (opened 2026-12-02). Do not pull it.
- Fresh MLX pull, if the loaded checkpoint must be replaced: `Jundot/Qwen3.8-27B-oQ4e-mtp`, re-quantized 2026-11-19 with oMLX 0.8.0. Total 17.517 GB / 16.314 GiB (page badge 17.5 GB). Apache-2.0. <https://huggingface.co/Jundot/Qwen3.8-27B-oQ4e-mtp>
- GGUF fallback: `unsloth/Qwen3.8-27B-GGUF`, Apache-2.0. UD-Q4_K_M 16.6 GB, Q4_0 16.1 GB. <https://huggingface.co/unsloth/Qwen3.8-27B-GGUF>. The fleet tag `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M` (`config/backends.yaml:319`) is a local Ollama tag. A file named exactly `Qwen3.8-27B-Q4_K_M.gguf` was not on the page opened today. Intake on 2026-11-13 recorded an existing Q4_K_M at 16.56 GB (`docs/MODEL_INTAKE_FRESHNESS_20261113.md:31`); that byte size was not re-read as a current filename.
- Weights at 17.5 GB sit beside the router. Memory with 64k context in use: unproven.
- Tool calls: the fleet comment says a direct probe returned structured `tool_calls` (`config/backends.yaml:717-718`). The cold-hunt logs show the same model emitting `tool_calls` for dozens of turns. That is evidence of tool-call reliability on this oMLX id, not a new probe.
- Phone-home note, unchanged: `docs/MODEL_LANDSCAPE_REFRESH_20261029.md:28-39`. The cold hunt's tools are `sql` and `report` only (`hunt.py:30`). No network tool. The finding still applies if this checkpoint is later given a tool that can leave the host.
- Judgement evidence is section 1 plus the ordinary-day log. Finding evidence is the attack logs above. Nothing opened shows a different fitting model with a better independent abstention number.

### Inkling-2-Mini — runner-up, run already started

- Source: `thinkingmachines/Inkling-2-Mini`, released 2026-11-20, Apache-2.0. 26.4B total, 3.4B active, 5.4B effective because the loop adds about 1.0B per extra pass and the model runs three passes. Context up to 1M. <https://huggingface.co/thinkingmachines/Inkling-2-Mini>
- Served id: `Inkling-2-Mini-oQ4e-mtp` (`config/backends.yaml:892-897`). The comment says `mlx-community/Inkling-2-Mini-oQ4e-mtp`, 15.7 GiB including the bundled draft, and that oMLX 0.8.1 parses Inkling tool calls. "Not probed live yet" is in that comment. The 15.7 GiB figure is the comment, not a page opened today. Ollama fallback `inkling-2-mini:ctx256k` (`config/backends.yaml:89-97`).
- Sized file opened today, if a new download is required: `ggml-org/Inkling-2-Mini-GGUF`. NVFP4 17.6 GB (original NVFP4 experts in layers 0–19, else Q8_0). IQ4_NL also 17.6 GB. Q8_0 27.8 GB. BF16 52.2 GB. KL versus BF16 on wikitext-2 (40×512): NVFP4 0.0029 (97.6% same top token), IQ4_NL 0.0095 (95.5%). Prefer NVFP4. Each of the three loop passes keeps its own KV and convolution cache, so 64k memory is not "one KV". Unproven until RSS is read. <https://huggingface.co/ggml-org/Inkling-2-Mini-GGUF>
- The publisher's own limitations: more likely than larger models to state incorrect information with confidence; long reasoning loops; minimum reasoning effort does not fully disable reasoning; may take destructive actions and misreport tool outcomes. Vendor omniscience non-hallucination 63.4% versus their Qwen column 71.4%. That is not an independent win, and it points the wrong way for the failure we have.
- Speed versus the 27B dense lane is an estimate from 5.4B effective parameters and three KV passes. No Apple Silicon tok/s for Inkling was opened. Do not quote one.

### Gemma 4 26B A4B QAT — harness rerun only

- Source: `google/gemma-4-26B-A4B-it`, Apache-2.0. 25.2B total, 3.8B active, 30 layers, 8 of 128 experts plus 1 shared, context 256K. <https://huggingface.co/google/gemma-4-26B-A4B-it>
- Quant opened: `mlx-community/gemma-4-26B-A4B-it-qat-4bit`, 15.6 GB, 4-bit. <https://huggingface.co/mlx-community/gemma-4-26B-A4B-it-qat-4bit>
- The cold-hunt model id is the oMLX alias target `gemma-4-26b-a4b-it-QAT-4bit` (`config/backends.yaml:925-926`). It stopped at 4 and 8 queries. That is not a judgement result.
- Vendor Tau2 68.2% is Google's number. Inkling's vendor table lists Gemma 4 31B, not this 26B A4B, at 14.5% non-hallucination. Do not move that 14.5% onto the 26B checkpoint.

### Looked at and not recommended

- Security-tuned small and same-size derivatives already on file: Foundation-Sec-8B-Reasoning was unchanged at intake with no new evidence (`docs/MODEL_INTAKE_FRESHNESS_20261113.md:52`). Qwensploit-V2-27B is watch-only, Q4_K_M 16.81 GB, license field `other`, no independent results (`docs/MODEL_INTAKE_FRESHNESS_20261113.md:65`). A Qwen3.8 fine-tune is not separated from the base on this failure.
- Closed on a recorded reason, no new evidence that answers it: Laguna-XS.2 tool-call chaining (`docs/MODEL_FLEET_CLOSEOUT_20260906.CLOSEOUT.md:112`); Bonsai agentic WFE loss (`:117`); Granite 4.2 30B stop rule (`docs/MODEL_LANDSCAPE_REFRESH_20261029.md:111`); gpt-oss zero unique wins (`docs/MODEL_FLEET_CLOSEOUT_20260906.CLOSEOUT.md:45`); Arete-27B removed (`docs/MODEL_UNUSED_INVENTORY_20261115.md:106`).
- Does not fit beside the platform: Inkling-2-Small NVFP4 390.06 GB (`docs/MODEL_INTAKE_FRESHNESS_20261113.md:38`); Mistral Small 4 Q4 about 66 GiB (`docs/MODEL_LANDSCAPE_REFRESH_20261029.md:110`, not re-opened). No new open-weight release in the pages opened on 2026-12-02 both fits in 56 GB and carries an independent abstention result better than Qwen3.8 xhigh.
- Nemotron 3.5 Lightning 30B-A3B stays the open auto-daily cold-start incumbent (`docs/MODEL_SEAT_PROCESS.md:44`). No new judgement evidence makes it the hunter.
- P40, 24 GB, Ollama: Unsloth UD-Q4_K_M is 16.6 GB before KV. A 64k context on a 24 GB card has little room left, and the platform's headroom argument does not apply there. It is the wrong home for this hunter. An 8B on the P40 is the wrong investigator on the evidence in section 5.

## 3. The model, or how it is run

The measured Qwen failure is real, and it was not run on the card's thinking recipe.

Qwen card, thinking mode: temperature 1.0, top_p 0.95, top_k 20, min_p 0.0, presence_penalty 0.0, repetition_penalty 1.0. Non-thinking: temperature 0.7, top_p 0.80, top_k 20, presence_penalty 1.5. `reasoning_effort`: xhigh (default, "complex tasks demanding thorough analysis"), medium, low ("efficient reasoning optimizing for speed and cost"). `preserve_thinking` defaults on. The card says lower effort does not always reduce total task time, because weak analysis causes retries. <https://huggingface.co/Qwen/Qwen3.8-27B>

`hunt.py:36` sends `reasoning_effort` from `HUNT_EFFORT` (default `low`) and `max_tokens` from `HUNT_MAX_TOKENS` (default 12000). It sends no temperature, top_p, or top_k. `high` is not one of the three card levels. `queue4.sh` exports `HUNT_EFFORT=high`. Whether oMLX maps `high` to `xhigh` was not re-read from the loaded template (the Unsloth `chat_template.jinja` raw URL 404'd on 2026-12-02). Send `xhigh` if that is the arm.

AA, independent, shows effort changes the composite: 20 / 18 / 16 / 10. It does not show that xhigh lowers false positives on a SOC hunt. Non-hallucination 71.38% exists only for xhigh on the page that was fetched. Local time if token volume scales with AA's 128M/77.3M ratio: 1325s × 1.66 ≈ 37 minutes. Estimate. API minutes are not Mac minutes. xhigh can miss the 30 minute bar even if judgement improves. Medium is 89.3/77.3 ≈ 1.16 × 1325s ≈ 26 minutes. Estimate. Medium's abstention rate was not on the page.

`HUNT_MAX_TOKENS=12000` can cut an xhigh trace off. The harness then nudges up to four times on `finish_reason=length` (`hunt.py:42-43`). The card's suggested reasoning budget (262,144) is not a 30-minute setting. `queue4.sh` already uses 24000. Use 24000 for the xhigh arm so the test is not mostly truncation. That is a cap already in the queue, not a new sampling invention.

Gemma card: temperature 1.0, top_p 0.95, top_k 64 for all tasks. Thinking is preserved on tool-call turns and must not be kept on other prior turns. The cold hunt does not set those, and it only counts structured `tool_calls` (`hunt.py:40-44`). The `hunt-reasoning` seat is a different path: context 8192, temperature 0.0, tools empty, sampling override reason is JSON parsing (`config/portal.yaml:2885-2896`). The cold hunt never calls that seat. Early stop at 4–8 calls is consistent with tool calls landing in content, or with a short loaded context. Which one happened is unproven from the script. A rerun is already queued. It is not a judgement bet until it finishes a report.

Inkling, ggml-org card: `reasoning_effort` values include none, minimal, low, medium, high (the default), xhigh or max, or 0.0–0.99. Official card: minimum effort does not fully disable reasoning. The in-flight arm is `high`, which is that GGUF card's default, with `HUNT_MAX_TOKENS=24000`. Official sampling numbers for temperature were not on the sections read. Do not copy Qwen's top_k 20 onto Inkling.

`security-reviewer` is a different job: model hint `Inkling-2-Mini-oQ4e-mtp`, context 262144, `reasoning_effort: low`, temperature 1.0, top_p 0.95 (`config/portal.yaml:2840-2847`). This note does not change it.

## 4. One model or two

Published debate work opened 2026-12-02 does not say a second model is a better fix than running the first one harder.

- Choi, Zhu, Li, "Debate or Vote", arXiv:2508.17536, revised 2025-10-23. Across seven NLP benchmarks, majority voting accounts for most of the gain attributed to multi-agent debate. Their model of debate is a martingale: debate alone does not improve expected correctness. <https://arxiv.org/abs/2508.17536>
- Wynn, Satija, Hadfield, "Talk Isn't Always Cheap", arXiv:2509.05396v2, 2025-10-13. Debate can lower accuracy. Models shift from correct answers to incorrect ones to agree. <https://arxiv.org/abs/2509.05396>

Neither paper is a SOC log hunt. No opened result shows a sceptic model beating higher effort on this overcall. Inkling's own card says it states incorrect facts with confidence, so it is not an established sceptic. A same-family sceptic shares the failure mode.

Fit: Qwen 17.5 GB plus Inkling NVFP4 17.6 GB is about 35 GB of weights before two 64k contexts, the router (~5.4 GiB, landscape), and the embedder. Estimate: they swap while the platform stays up. A second pass also adds another hunt's wall time, and the debate papers say agreement can spread a wrong call. One model at xhigh is the test. Two models are not.

## 5. Security-tuned small models

No independent SOC open-investigation false-positive ranking was opened, so this section does not invent one. What is on file: Foundation-Sec-8B-Reasoning had no new release or result in the 2026-11-13 intake, and Qwensploit-V2-27B is a community fine-tune with no independent results. Multiple-choice threat-intel quizzes are a different job from writing SQL, reading contrary rows, and dropping a case. The models with any independent evidence on abstention and long tool use, in a size that finishes a 45-call hunt here, are the general reasoners in section 2. A security fine-tune is not the hunter on that record.

## 6. Honest ceiling

If Qwen3.8-27B at xhigh, with the card's thinking sampling, still calls the ordinary Windows day a confirmed compromise, or still states a checkable small fact wrongly, nothing else that fits this host has independent evidence of better judgement on that error. The smallest model that would fix it is not identified. No opened result shows any model, of any size, passing "routine admin is not a compromise" on these logs. Naming a larger checkpoint as the one that would succeed would invent that result.

Models already recorded as too big (Inkling-2-Small 390 GB NVFP4, Mistral Small 4 Q4 about 66 GiB) need a machine with well above 64 GB of memory, or several GPUs. A street price was not verified.

Qwen3.8 xhigh at index 20, against an open-weights class median of 11, is the ceiling of the independent composite among models that fit. It is not proof of calibration. Transparency 34 says the calibration risk remains.

## The pick

**Pick.** Keep the loaded oMLX id `Qwen3.8-27B-oQ4e-mtp`. Run it at `reasoning_effort=xhigh`, not the harness default `low`. Card thinking sampling, which the current script does not send: temperature 1.0, top_p 0.95, top_k 20, min_p 0, presence_penalty 0, repetition_penalty 1.0. `preserve_thinking` left at the card default (on). `HUNT_MAX_TOKENS=24000`. Licence Apache-2.0. No download for this test. If the checkpoint must be replaced: `Jundot/Qwen3.8-27B-oQ4e-mtp` (17.517 GB). GGUF fallback: `unsloth/Qwen3.8-27B-GGUF` UD-Q4_K_M (16.6 GB).

**Runner-up 1.** Finish the in-flight `Inkling-2-Mini-oQ4e-mtp` run at `HUNT_EFFORT=high` and `HUNT_MAX_TOKENS=24000` before any new download. `high` is the ggml-org default, not an alias that needs inventing. New file only if needed: `ggml-org/Inkling-2-Mini-GGUF` NVFP4, 17.6 GB, Apache-2.0. Its own card expects confident factual errors. Vendor non-hallucination is worse than the Qwen column. Evidence does not separate Inkling-at-high from Qwen-at-xhigh on the overcall, because the Inkling hunt result is not graded here.

**Runner-up 2.** Gemma 4 26B A4B QAT only as the harness-corrected rerun already queued: `mlx-community/gemma-4-26B-A4B-it-qat-4bit`, 15.6 GB, Apache-2.0, card sampling temperature 1.0, top_p 0.95, top_k 64, context long enough for a 30k–60k hunt, thinking kept only on tool-call turns. Not a judgement bet until it completes a report.

**What shows the pick is wrong.** On `ainc7` 2024-11-01 the report still calls routine admin a confirmed ongoing compromise, or a checkable small fact is still stated wrong. Or on `ainc7` 2024-11-05 or `santos` 2022-01-17 the real attack is no longer the top case. Or wall time is far enough past about 30 minutes that the arm fails the operational bar even if the ordinary-day wording improves. If xhigh fails the time bar and the wording, try medium once (index 18, abstention unproven) before changing models. If xhigh fails the wording inside the time bar, the host is below a demonstrated fix.

This comparison is unproven until the orchestrator runs it. The low-effort overcall stands.
