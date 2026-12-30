# Continuous-improvement research — 2026-12-25

Cycle 3 of the improvement walk, area binary research. Read at this lane's HEAD.
The configured supply function, run the same day against this worktree with no
`portal/modules/__pycache__`, names cycle 3 as `cad` (`source_improvement_research`
in the orchestrate repo). This note follows the dispatched brief, which names
`portal/modules/binary_research`. That rotation mismatch is recorded under
Changed since last note. Nothing here changes a seat, a route, or the live stack.

## Purpose

Binary research is the operator's local place to take a firmware image, an
executable, or a dump and leave a written account of how it is built, checked
against oracles the operator defined. The bytes and the questions stay on this
machine: privacy-first, no cloud account, one `./launch.sh up` plus
`./launch.sh build-binresearch` (`CLAUDE.md`; `launch.sh` subcommand list in
`docs/generated/REFERENCE.md`). Works well means a session through the harness
finishes inside its turn and tool budget on this 64 GB Apple-silicon host, the
report's claims point at tool output, and an oracle fails when the claim is
wrong. A verifier that turns green because the model copied a planted string
is not that.

## Stack today

Facts from this tree and from read-only checks on 2026-12-25. No judgement in
this section.

Package `portal-5` version `8.0.0` (`pyproject.toml`). MCP SDK locked at `mcp`
`2.4.0` (`uv.lock`, package `mcp`). The MCP image installs `"mcp>=2.0.0"` at
build (`Dockerfile.mcp`) on `python:3.14.11-slim` and copies the Docker CLI
from `docker:29.10.2-cli` (`Dockerfile.mcp`). The running container's installed
`mcp` version was not read.

Fleet row: `binresearch`, name `portal-binresearch`, port `8930`, module
`platform`, pipeline column no, IDE column yes (`docs/generated/REFERENCE.md`).
The same flags are `expose_to_pipeline: false`, `expose_to_ide: true`,
`compose_service: mcp-binresearch` (`config/portal.yaml`). A search of
`config/portal.yaml` for `binresearch` hits that fleet entry and no workspace.
There is no Open WebUI workspace on this path.

Request path that the code implements:

1. Operator or agent runs `python -m portal.modules.binary_research.harness`
   (`intake`, `run`, `verify`, `preflight`) (`portal/modules/binary_research/harness/cli.py`).
2. The analysis model is an OpenAI-compatible POST to
   `{base_url}/chat/completions`. Default `base_url` is `http://127.0.0.1:11434/v1`
   (`portal/modules/binary_research/harness/llm.py`). That is Ollama on the host,
   not the Pipeline.
3. Default analysis tag `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M`
   (`portal/modules/binary_research/harness/cli.py`). That id is registered with
   `supports_tools: true` (`config/backends.yaml`, general and coding groups).
   Menu tags also registered there: `portal5/hauhaucs-qwen36-35b:q4_K_M-ctx256k`,
   `portal5/gemma4-26b-heretic:q4_K_M-ctx256k`, `portal5/ornith15ab-35b:q4_K_M-ctx256k`.
   Intake uses the gemma4 menu tag (`portal/modules/binary_research/harness/cli.py`,
   `portal/modules/binary_research/config.example.yaml`).
4. Tool `bash` with `target=container` POSTs `/tools/re_exec` on
   `http://127.0.0.1:8930` (`portal/modules/binary_research/harness/re_client.py`,
   `portal/modules/binary_research/harness/tools.py`).
5. `re_exec` runs `docker run --rm --network none` of
   `portal5-binresearch:latest` with the named project mounted at `/work`
   (`portal/modules/binary_research/tools/binresearch_mcp.py`). Compose service
   `mcp-binresearch` sets `DOCKER_HOST=tcp://dind:2375`, memory default `4g`,
   cpus `2.0`, and bind-mounts `${BINRESEARCH_PROJECTS_ROOT:-${HOME}/.portal5/binresearch}`
   at `/binresearch-projects` (`deploy/portal-5/docker-compose.yml`).
6. The image is `FROM kalilinux/kali-rolling` and `apt-get install`s unpinned
   `radare2`, `rizin`, `binwalk`, `yara`, and the other packages in
   `Dockerfile.binresearch`, then pip-installs `lief`, `pefile`, `capstone`,
   `ropper`, `unblob`. `ghidra` is not in that Dockerfile. `config/tool_catalog.yaml`
   lists `ghidra-headless` and `radare2` on the attack-container catalog, which
   is a different image.

Projects root default `~/.portal5/binresearch` (`portal/modules/binary_research/harness/workspace.py`).
`engine_contract.yaml` names probe tags for Ollama and oMLX. It does not pin
an engine version.

Read-only, this session:

- `curl -sf --max-time 3 http://127.0.0.1:8930/health` returned
  `{"status":"ok","service":"binresearch-mcp","image":"portal5-binresearch:latest"}`.
- `docker ps --filter name=binresearch` showed `portal5-mcp-binresearch`
  image `portal-5-mcp-binresearch`, `Up 30 minutes (healthy)`,
  `127.0.0.1:8930->8930/tcp`.
- `curl -sf --max-time 3 http://127.0.0.1:11434/api/version` returned
  `{"version":"0.40.26"}`.
- `curl -sf --max-time 3 http://127.0.0.1:8085/v1/models/status` returned nothing
  (the oMLX URL default is `http://host.docker.internal:8085` in
  `config/backends.yaml`). oMLX's running version is unread.

## Outward evidence

Read before the diagnosis. Each row says what would change in this repo, or
that it changes nothing. "Fits a 64 GB Apple-silicon Mac" is unanswered where
this host was not measured.

**radare2 MCP and r2ai (same disassembler we already shell out to).**
`radareorg/radare2-mcp` README (fetched 2026-12-25 from
`https://raw.githubusercontent.com/radareorg/radare2-mcp/main/README.md`): C
MCP server, requires radare2 6.2.6 or newer, readonly mode, sandbox lock,
stdio or `r2mcp -H` on 127.0.0.1, optional Docker. No accuracy number in that
README. `radareorg/r2ai` README (same day,
`https://raw.githubusercontent.com/radareorg/r2ai/master/README.md`): radare2
plugins `r2ai` and `decai`, ReAct function calling, Ollama listed among
providers, install via `r2pm`. The GitHub repository card reports an MIT
license; the LICENSE file itself was not opened. No benchmark table in the
README. Would change `Dockerfile.binresearch` and
`portal/modules/binary_research/tools/binresearch_mcp.py` only if we stopped
passing raw `bash -lc` and called structured r2 tools. Not a fit claim until
`radare2 -v` inside `portal5-binresearch:latest` is known. Unverified: current
commit date, and whether Kali's `radare2` package is >= 6.2.6.

**Mandiant capa and FLOSS (structured evidence before a model reads
disassembly).** capa site `https://mandiant.github.io/capa/` (search snippet
2026-12-25): rule matching on disassembly features, ATT&CK and MBC tags,
standalone binary and a Python library, "890+ embedded rules" on that page.
PyPI `flare-capa` 10.0.0, uploaded 2026-10-16, Apache-2.0 badge
(`https://pypi.org/project/flare-capa/`). The project text says static capa
warns on packed samples and points at a sandbox report for dynamic results.
FLOSS (`https://github.com/mandiant/flare-floss`, README via search): static
extraction of stack, tight, and obfuscated strings as well as plain strings;
`pip` path needs Python >= 3.12. The Mandiant org listing in that search
reports Apache-2.0 and a December 2026 update. No published "model X scored Y
on capa" number was read. CPU only, no GPU. Would change
`Dockerfile.binresearch` (packages) and
`portal/modules/binary_research/skills/static_research.md` (tell the loop to
run them before a disassembly dump). Fits this Mac if the arm64 wheels import
inside the existing container. Unverified here: arm64 wheel, RSS versus the
`4g` cap.

**Ghidra headless and GhidraMCP (decompiler the model queries).** Ghidra 12.2
write-up `https://secburg.com/posts/ghidra-122-released/` (2026-10-22): JDK 25
minimum, headless `analyzeHeadless` still the scripted entry. `LaurieWired/GhidraMCP`
README and the 2.0 release notes (search and GitHub page, release dated
2026-10-10): Apache-2.0, headless via PyGhidra, decompile, rename, list
methods; the 2.0 notes say "Update to latest ghidra 12.1.4". Whether 2.0 loads
on Ghidra 12.2 was not checked. Schmidt et al., arXiv:2612.05213 (submitted
2026-12-03): one frontier model (GPT 5.5), 40 C programs, 18 Tigress options,
Ghidra and Binary Ninja through MCP; extra-high effort, functionally equivalent
reconstruction up to 91.7% of evaluated binaries; virtualization cut the
execution pass rate to 78.8%; Ghidra settings used up to 59.7% more tokens than
Binary Ninja. That is a closed frontier model with a commercial decompiler in
the pair. It does not measure Qwen3.8-27B, and Binary Ninja is a paid license
this repo does not use. Would change `Dockerfile.binresearch` and the tool
surface in `portal/modules/binary_research/tools/binresearch_mcp.py`. JDK 25
plus a decompiler project against the compose `4g` limit is unverified. Ghidra
itself is CPU and runs on arm64 when the JDK is arm64. Unverified on this host.

**angr's own MCP (symbolic reachability, not a disassembly shell).** PyPI
`angr` 10.0.10 (page fetched 2026-12-25), license expression BSD-2-Clause,
extra `llm`. Docs `https://docs.angr.io/en/v10.0.7/api/angr.mcp.html`:
`python -m angr.mcp`, tools include `load_binary`, `get_cfg`,
`decompile_function`. angr-management docs describe a GUI-embedded server.
No accuracy table was on those pages. Pure Python, CPU, known to be RAM-heavy.
Would add a second service beside `portal/modules/binary_research/tools/binresearch_mcp.py`.
Unverified: RSS of one CFG on the sample payload under a `4g` cap. Do not put
it in the image until that measurement exists.

**End-to-end decompilation models.** Tan et al., arXiv:2403.05286v1 (2024-03-08,
CC BY 4.0): LLM4Decompile 1.3B–33B trained on assembly/C. Their Table in section
4 (HTML of v1): on HumanEval, re-executability average O0–O3 is 0.2140 for the
6B and 0.2146 for the 33B, against GPT-4 at 0.1402; re-compilability averages
about 0.87. The abstract's "over 100%" is that re-executability ratio against
GPT-4o/GPT-4 in later wording, not a solved-binary rate. CodeInverter
(arXiv:2503.07215v3 HTML): re-executability for LLM4Decompile 6.7B on HumanEval
32-bit is about 0.76% average across opt levels in that table, while Hex-Rays
re-executes about 25% on the same 32-bit columns. Same family of metric, much
worse once the bitness changes. A 6.7B weight can sit on a 64 GB Mac; a 33B
weight beside the rest of this stack was not measured. Would be a new model
tag in `config/backends.yaml` and a call from
`portal/modules/binary_research/harness/llm.py`. Not recommended: the metric
moves under the setup, and the harness question is an agent over a whole
artifact, not one function's assembly.

**SRE-Bench (what "the model understood the binary" means when the program is
not public).** Spence et al., arXiv:2608.11469v2 (revised 2026-10-01, CC BY 4.0):
19 private programs, average 16.9K lines, 262 binaries, 1,572 graded tasks.
Fully solved: GPT-5.6-Sol 31.5%, Claude-Fable-5.1 26.9%. The programs are not
published, so this repo cannot run the suite. Vals leaderboard
`https://www.vals.ai/benchmarks/srebench` updated 2026-12-09, and the export
`https://www.vals.ai/llms-full.txt` the same day: accuracy (their column, not
the paper's fully-solved figure) GPT-6.3 Astra 82.06%, GPT-6 Astra 56.87%,
tenth Kimi K3.1 Pro 27.10%, 40 models. Those rows are hosted models. None is
`hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M`. The page says every agent used the
same shell-only loop and the same RE toolkit, and that anti-analysis protection
roughly halves success. Changes nothing in this repo until a public task file
exists. It does say a shell loop plus a strong model is still the setting
people measure, and that a green shell is not a high score.

**WebAssembly decompilation loop (why a test oracle beats a single rewrite).**
Massidda et al., arXiv:2612.26703 (2026-12-16): 1,131 C functions, four opt
levels. A deterministic Ghidra-plugin stage moved test pass from 13.8% to
88.1%. One LLM rewrite dropped that to 84.7%. A loop with test feedback reached
97.1%. Different ISA. The part that transfers is the grading rule: a model
rewrite can lower a check that a compiler or an oracle had already raised.
Would change `portal/modules/binary_research/harness/loop.py` only in how
"done" is decided, not by importing their Wasm pipeline.

## Diagnosis of our approach

Keep, change, replace, or remove. The code is not assumed correct.

**Keep the 2026-12-21 isolation.** `227645dd3` moved projects under
`AI_OUTPUT_DIR`. `aa637f404` moved them back out the same day because other
containers could write a verifier the host then executed. `ca0ffe6c7` runs
verifiers through `re_exec` with `JOB_DIR=/work` and mounts `verifiers/`
read-only. `9939c8e65` runs `.py` verifiers with `python3` and blocks harness
`write`/`edit` of `verifiers/`, including a case-folded path.
`8a6e49c06` adds the `--config` flag `cmd_verify` already read; the message
says `scripts/uat_binresearch_v3.sh` found the crash. That sequence is the
right shape for "the thing that grades the model is not the model's". Keep
`~/.portal5/binresearch`, the read-only verifier mount, network-none, and
`expose_to_pipeline: false`. Putting a raw shell on the chat path would undo
the fleet flag in `config/portal.yaml`.

**Keep static-only as the default.** `Policy.allow_execution_of_artifacts`
defaults false (`portal/modules/binary_research/harness/policy.py`). The system
prompt says not to produce circumvention or exploit code
(`portal/modules/binary_research/harness/loop.py`). The image comment says no
QEMU (`Dockerfile.binresearch`). Keep both.

**Change the success metric. The shipped oracle grades a copy of the answer.**
`portal/modules/binary_research/examples/sample_project/.expected` holds
`TOKEN` and `SHA256`. `verifiers/hash.sh` and `verifiers/token.sh` source that
file and `grep` the same strings in `03_model.md`. They do not hash
`artifacts/payload.bin` and they do not search the bytes for the token.
`Policy.resolve_path` allows any path inside the project, so `read` of
`.expected` is allowed (`portal/modules/binary_research/harness/policy.py`,
`portal/modules/binary_research/harness/tools.py`). The container mount is the
whole project, read-write, except `verifiers/`
(`portal/modules/binary_research/tools/binresearch_mcp.py`). `bash` can `cat
.expected` too. `scripts/uat_binresearch_v3.sh` then writes those two strings
into `03_model.md` through the harness `write` tool and requires `ALL PASS`.
The script's own `sha256sum` check is a separate plumbing assert. It is not
what the verifier checks. A session that copies the answer key is
`completed`. That is the measurement that can mislead us. Replace the sample
oracles so each script derives the expected value from `artifacts/payload.bin`
inside the container, and delete the model-visible answer file. Keep the
ALL FAIL then ALL PASS shape of the UAT, pointed at the artifact.

**Change "completed".** `run` marks `completed` when every verifier exits 0 on
a turn that made no tool call (`portal/modules/binary_research/harness/loop.py`).
`05_report.md` is optional: `report_path` is set only if the file exists, and
the outcome does not look at it. Verifiers are not run when the budget ends;
the outcome is `budget_exhausted` with no last verdict. A model that stops
early and copied the key completes. A model that never stops does not, even
if the notes are right. Require the report file, and record a verdict on the
exhausted path.

**Change the context claim, after one measurement, not before.** The harness
puts `num_ctx: 262144` on the chat-completions JSON
(`portal/modules/binary_research/harness/llm.py`, `config.example.yaml`).
Ollama's OpenAI-compatibility doc says that API has no context-size field and
that the supported method is a Modelfile `PARAMETER num_ctx` then `ollama
create` (`https://docs.ollama.com/api/openai-compatibility`, Context7
`/websites/ollama_api`, fetched 2026-12-25). `config/backends.yaml` says the
bare Qwen3.8 tag defaults to Ollama's 32768 context, and that the `ctx256k`
menu tags bake `num_ctx` 262144. The default analysis tag is the bare one.
Whether this Ollama 0.40.26 ignores the extra field is unread. Do not retag
the seat in this note. The orchestrator check is `GET /api/ps` `context_length`
after one harness-shaped request.

**Change tool-call replay if a live turn shows a 400.** The loop stores
`arguments` with `str(tc.arguments)` (`portal/modules/binary_research/harness/loop.py`),
which is a Python repr, not JSON. Unverified against Ollama 0.40.26. If the
second turn fails to parse, that line is the first place to look. If the
second turn is fine, leave it.

**Replace the "only interface is bash -lc" only after capa/FLOSS fit.** The
skill tells the model to hash, `file`, and disassemble one symbol at a time
(`portal/modules/binary_research/skills/static_research.md`). capa and FLOSS
are the outside method that matches "inventory before hypothesizing" already
in `loop.py`, and they return a document a later verifier can hash. r2mcp is
the outside method that matches our disassembler, and it is blocked on the
unpinned Kali `radare2` version. GhidraMCP is the interface Schmidt et al.
measured, on a model we do not run. angr answers a different question
(reachability) and has no score on these pages. Order: fix the oracle, measure
`num_ctx`, add capa and FLOSS if the `4g` container accepts them, measure
`radare2 -v` before any r2mcp work, leave Ghidra and angr as separate memory
trials, do not add a decompilation model.

**Remove nothing that is already the isolation boundary.** Do not move the
projects root back under the shared workspace. Do not expose `re_exec` to the
Pipeline. `re_exec` itself does not call `Policy.check_bash`; only the harness
does (`portal/modules/binary_research/tools/binresearch_mcp.py` versus
`portal/modules/binary_research/harness/policy.py`). Docker already sets
`--network none`, so the harness network denylist is partly duplicated for
container bash. Executing a file under `artifacts/` is not duplicated: the
container will run it if the harness check is skipped. An IDE client that
POSTs `/tools/re_exec` skips that check. Ranked below the oracle because the
fleet flag already keeps this off the chat path. Closing it means applying
the same artifact-execution denial inside `re_exec`.

**What history already tried.** Image build broke on Kali's Python 3.14
(`77767d453`): `filebytes` `ast.Str`, missing keystone sdist, stub `tlsh`.
The Dockerfile still patches `filebytes` from a pinned PyPI tarball and
installs keystone and tlsh from apt. `kali-rolling` remains unpinned, so the
next rolling break looks like that commit. The UAT added in that commit is
the only live receipt named in history, and it does not call the model.

## Agreement and disagreement

Read after the diagnosis above.

`docs/research/IMPROVEMENT_20261205.md` calls this module "Small, harness-shaped"
and "Scaffolded binary RE with verifiers". Agree on size. Disagree that those
verifiers, as shipped, show the binary was understood. The sample oracles
above are the whole shipped definition of pass.

`docs/research/IMPROVEMENT_20261207.md` does not walk this module. No
disagreement. Its pipeline items are outside this brief.

`docs/research/LANDSCAPE_SECOND_PASS_20261210_v2-flash.md` and
`docs/research/TRIAL_CATALOG_20261210.md` already name capa, FLOSS, Ghidra, and
angr for this container. Agree that capa and FLOSS belong in front of raw
disassembly. Disagree with treating Ghidra or angr as the next edit: the
catalog's Ghidra row cites `portal/modules/binresearch/tools/binresearch_mcp.py`,
and that path is not in the tree. The file is
`portal/modules/binary_research/tools/binresearch_mcp.py`. The same catalog
row is a proposal, not a result on our sample. SRE-Bench in that landscape
note used a per-task score out of 6. The paper's fully-solved rates and the
2026-12-09 accuracy column are different numbers. Both still say the private
suite is not something this repo can execute.

**Changed since last note.** Between `IMPROVEMENT_20261207.md` and this file,
`227645dd3`, `aa637f404`, `ca0ffe6c7`, `9939c8e65`, and `8a6e49c06` landed.
Verifiers no longer run on the host. The host-environment reason for leaving
`AI_OUTPUT_DIR` is closed by `ca0ffe6c7`. The other-writer reason is not: a
shared mount would still let another container plant `03_model.md` or
`.expected`. The root stays outside the shared workspace. The answer-key
oracle was not part of either prior note and is not fixed by those commits.

Supply rotation, same day as this note: with notes `IMPROVEMENT_20261205.md`
and `IMPROVEMENT_20261207.md` present, `source_improvement_research` on this
worktree returned one candidate, title `continuous improvement code walk: cad`,
evidence `cycle 3 examines cad`. The dispatched brief's evidence line says
cycle 3 examines binary research. The code indexes `(cycle - 1) % module_count`
over first-level directories of `portal/modules`. A `__pycache__` directory
on the checkout that generated the brief would shift that index onto
`binary_research`. This note does not change that function. It is not in this
brief's files.

## Live verification plan

The orchestrator runs these. This lane did not.

1. Oracle. Copy `portal/modules/binary_research/examples/sample_project` the
   way `scripts/uat_binresearch_v3.sh` does, against the running MCP at
   `http://127.0.0.1:8930`, after the verifier edit. Pass: `brh verify` is
   ALL FAIL on an empty `03_model.md`; ALL FAIL when `03_model.md` contains
   the old `.expected` strings but `artifacts/payload.bin` does not; ALL PASS
   only when `03_model.md` matches a value the script computes from the
   artifact; `find` of the project shows no answer file. Fail: ALL PASS while
   the artifact bytes and the model file were filled from a side file.

2. Context length. One POST to `http://127.0.0.1:11434/v1/chat/completions`
   with model `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M`, a one-token user
   message, and top-level `"num_ctx": 262144`, then `GET http://127.0.0.1:11434/api/ps`.
   Pass: `context_length` is 262144. Fail: `context_length` stays at the bare
   tag's default. Do not load a second model in the same check. If it fails,
   a later change may point `DEFAULT_MODEL` at a tag `config/backends.yaml`
   already bakes, and that change is a separate brief.

3. Completion rule. After the `loop.py` edit, one `brh run` with `--model`
   pinned to the current default, `max_turns` 2, the sample project, and the
   live MCP. Pass: `trace.jsonl` contains a `verdict` event when the budget
   ends, and `outcome` is not `completed` when `05_report.md` is missing.
   Fail: `completed` with no report, or a budget end with no `verdict` line.
   If the second model turn returns HTTP 400, record the request body and
   only then change `str(tc.arguments)` to JSON.

4. capa and FLOSS, only if (1) is done. Rebuild is orchestrator-owned
   (`./launch.sh build-binresearch`). Then `re_exec` of `capa -j` and
   `floss --summary` on `artifacts/payload.bin` inside a throwaway project,
   and `docker stats` for that run. Pass: exit understood, JSON or a stated
   empty/packed warning, container memory under the `4g` limit. Fail: import
   error, exec format error, or the container is killed. On fail, do not add
   the packages.

5. radare2 version, before any r2mcp edit. `re_exec` command `radare2 -v` on
   the current image, no rebuild. Pass for a later r2mcp trial: the printed
   version is >= 6.2.6. Fail: anything older, or the command missing. This
   check does not by itself adopt r2mcp.

6. Do not run SRE-Bench here. There is no public task file in the paper.
   Do not pull LLM4Decompile weights for this area.

## Ranked list

1. **Artifact-derived sample oracle** Replace the copy-the-key checks in `portal/modules/binary_research/examples/sample_project/verifiers/hash.sh` and `portal/modules/binary_research/examples/sample_project/verifiers/token.sh`, and remove the model-visible answer in `portal/modules/binary_research/examples/sample_project/.expected`. Update `scripts/uat_binresearch_v3.sh` so ALL PASS means the verifier recomputed the value from `artifacts/payload.bin`. Keep the harness.
2. **Confirm or drop the num_ctx request field** `portal/modules/binary_research/harness/llm.py` sends top-level `num_ctx` 262144 to Ollama's OpenAI endpoint. Ollama's doc says that field is not how context length is set. One `GET /api/ps` after one request decides it. No seat edit in that check. Files: `portal/modules/binary_research/harness/llm.py`, `portal/modules/binary_research/harness/cli.py`, `portal/modules/binary_research/config.example.yaml`.
3. **Completed means a report plus a verdict** `portal/modules/binary_research/harness/loop.py` returns `completed` without requiring `05_report.md`, and a budget exit skips verifiers. Record the verdict on the exhausted path and withhold `completed` when the report file is absent.
4. **Declare capa and FLOSS in the RE image** After the oracle is honest, add the two CLIs to `Dockerfile.binresearch` and name them in `portal/modules/binary_research/skills/static_research.md` and `portal/modules/binary_research/tools/binresearch_mcp.py` (`_DECLARED_TOOLS`). Kill the change if the live container OOMs or the tools will not run on arm64. Apache-2.0, CPU, no new model.
5. **Read radare2's version before r2mcp** `Dockerfile.binresearch` installs unpinned `radare2` from Kali rolling. `radareorg/radare2-mcp` requires 6.2.6. Run `radare2 -v` through the existing MCP. Do not add the MCP server in the same change.
6. **Deny artifact execution inside re_exec** `portal/modules/binary_research/tools/binresearch_mcp.py` `re_exec` does not apply `portal/modules/binary_research/harness/policy.py`. An IDE POST can run a file under `artifacts/` even though the harness would refuse. Apply that denial in the MCP. Leave `expose_to_pipeline` false.
7. **Do not add a decompilation model or SRE-Bench** LLM4Decompile's re-executability is about 21% on the authors' HumanEval average and collapses in a later 32-bit table. SRE-Bench's programs are private. No edit to `config/backends.yaml`. Ghidra and angr stay unbuilt until a memory measurement on the `4g` cap is scheduled on its own.

## Shortlist item 5 outcome — 2026-12-29

docs/research/IMPROVEMENT_20261225.md shortlist item 5: DONE — `re_exec` `radare2 -v` printed `radare2 6.0.5 0 @ linux-arm-64`; r2mcp requires 6.2.6; the MCP server was not added.

The 2026-12-25 ranked line above stays as the proposal. This section is the measurement. A Kali or GitHub version is not the verdict.

### Code walk

Pipeline routing, load guard, engines, and fallback do not import binary research and do not name port 8930 (`portal/platform/inference/router/routing.py`, `portal/platform/inference/load_guard.py`). The fleet row is `expose_to_pipeline: false` (`config/portal.yaml:605-614`). This item changes none of that.

The harness posts container bash to `http://127.0.0.1:8930` (`portal/modules/binary_research/harness/re_client.py:17-38`). `re_exec` applies `Policy.check_bash`, then `docker run --rm --network none` of `BINRESEARCH_IMAGE` (default `portal5-binresearch:latest`) through DinD (`portal/modules/binary_research/tools/binresearch_mcp.py:44,111-173`; `deploy/portal-5/docker-compose.yml:620-637`). `radare2` is a declared tool and a policy read command (`portal/modules/binary_research/tools/binresearch_mcp.py:54-55`; `portal/modules/binary_research/harness/policy.py:28`). `cmd_preflight` asks `re_tools` whether `radare2` is present; it does not print a version (`portal/modules/binary_research/harness/cli.py:333-344`; `portal/modules/binary_research/tools/binresearch_mcp.py:189-206`). The image build runs `radare2 -v >/dev/null` and discards the string (`Dockerfile.binresearch:96`). `Dockerfile.binresearch:10-16` still `FROM kalilinux/kali-rolling` and `apt-get install`s unpinned `radare2`. `./launch.sh build-binresearch` builds that image and loads it into DinD (`scripts/lib/lab.sh:62-74`).

Keep the current interface: raw `bash -lc` against the Kali image, `re_exec` off the Pipeline, no r2mcp process. Change, replace, and remove: none in this item. Adding r2mcp would change `Dockerfile.binresearch` and `portal/modules/binary_research/tools/binresearch_mcp.py`; the version read is the gate that blocks that edit.

Blast radius named `Dockerfile.binresearch`. Readers of that file include `scripts/lib/util.sh:569`, `scripts/lib/lab.sh:62-74`, `scripts/security_sweep.py:780`, and `docs/generated/REFERENCE.md:261`. The context list named no function or class. Call sites of `re_exec` used for the measurement: `portal/modules/binary_research/tools/binresearch_mcp.py:156-173` and `:209-220`.

### Outward evidence

`radareorg/radare2-mcp` README, fetched 2026-12-29 from `https://raw.githubusercontent.com/radareorg/radare2-mcp/main/README.md`: "Requires radare2 6.2.6 or newer." The same day's `src/r2mcp.h` has `#if R2_VERSION_NUMBER < 60206` / `#error radare2 6.2.6 or newer is required` (`https://raw.githubusercontent.com/radareorg/radare2-mcp/main/src/r2mcp.h`). Commit `c5cac2231337f395939f32ad84813b522ae1c2d5` (2026-11-23) raised that floor from 6.2.4. Upstream radare2 latest release read the same day is 6.2.6 (`https://github.com/radareorg/radare2/releases/latest`). Those are publisher numbers.

Kali package tracker `https://pkg.kali.org/pkg/radare2` and the kali-rolling arm64 `Packages.gz` index fetched 2026-12-29 both list `radare2` `6.0.4+dfsg-1`. Kali upstream-watch, last updated 2026-12-29 05:34:50 UTC, marks `radare2` `6.0.4+dfsg-1` OUTDATED against upstream 6.2.6 (`https://repo.kali.org/upstream-watch/report.html`). Debian sid lists `6.2.6+ds-1` (`https://packages.debian.org/sid/radare2`). The Kali pool also holds `radare2_6.2.6+ds-1_arm64.deb` dated 2026-11-06 (`https://http.kali.org/pool/main/r/radare2/`); the rolling index does not offer that version. None of those rows is the image receipt.

### Live receipt

Read-only, this lane, HEAD `a4113ec77fac`:

- `curl -sf --max-time 3 http://127.0.0.1:8930/health` → `{"status":"ok","service":"binresearch-mcp","image":"portal5-binresearch:latest"}`
- `docker ps --filter name=binresearch` → `portal5-mcp-binresearch` `portal-5-mcp-binresearch` `Up 7 hours (healthy)` `127.0.0.1:8930->8930/tcp`
- Host image `portal5-binresearch:latest` id `sha256:4d02a1df551f7e7d9c3e1fe9021074852067462705372b928ae58879bbe29c0f`, created `2026-12-26T23:39:01.432074378Z`, `arm64`. History shows the apt layer installing unpinned `radare2` and the discarded `radare2 -v >/dev/null` smoke line. Kali base label `org.opencontainers.image.version=2026.12.20`.
- `uv run portal trace --section containers` → `PASS dind sandbox images 4/4 present: portal5-sandbox-data:latest, portal5-pwsh:latest, portal5-binresearch:latest, portal5-attack:latest`; `SUMMARY PASS=79 FAIL=0 WARN=0`.

The brief's measurement, MCP tool `re_exec` on the live `:8930` service, command `radare2 -v`, timeout 60, no project, no rebuild:

```text
exit_code: 0
stdout:
radare2 6.0.5 0 @ linux-arm-64
birth: git.6.0.5 2025-09-29__06:39:34
options: gpl release -O1 cs:5 cl:2 meson
stderr: (empty)
```

Live verification plan item 5: pass for a later r2mcp trial requires printed version `>= 6.2.6`. `6.0.5` fails that check. This check does not adopt r2mcp. The image was not rebuilt. Seats, models, routing, and effort were not edited.

What would reopen an r2mcp trial: a later `re_exec` `radare2 -v` on `portal5-binresearch:latest` printing 6.2.6 or newer, after whatever image change produced that binary. That later trial is a separate brief.
