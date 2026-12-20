# Known Limitations

Canonical limitation register. An entry here is an open constraint in the tree at HEAD. Each surviving entry keeps its ID and a Status line. Resolved, obsolete, and duplicate entries are removed from the body and listed once in the dated audit table at the end of `KNOWN_LIMITATIONS.md`.

`KNOWN_LIMITATIONS.md` is a Tier-1 doc: hand-written prose, no generated blocks. `uv run portal docs check` verifies that every repo path it names still exists.

## Why

Supply builds briefs from this register, so a closed entry steers work the code has already finished. The audit table keeps the decision. The body keeps only what the code at HEAD still supports.

---

- **Status**: OPEN BY CHOICE. `deploy/portal-5/docker-compose.yml` still sets `privileged: true` on `dind`; the rootless alternative needs kernel user-namespace support this host lacks.

- **ID**: P5-ROAD-SEC-001
- **Description**: The `dind` (Docker-in-Docker) service in `deploy/portal-5/docker-compose.yml` runs with `privileged: true`. Docker-in-Docker cannot function without host kernel capabilities; the compose comment documents that `docker:dind-rootless` needs kernel user-namespace support unavailable in Docker Desktop's LinuxKit VM, so privileged DinD is accepted there. `mcp-sandbox` (port 8914) dispatches code execution through this DinD engine.
- **Impact**: In hardened environments, a compromised sandbox container could potentially escape to the host.
- **Mitigation**: Disable the code sandbox by removing `mcp-sandbox` and `dind` from the compose file, or apply host-level controls (AppArmor/seccomp on the Docker daemon). On bare-metal Linux hosts, the compose comments describe the rootless alternative.

## Why

The isolation boundary on macOS lives in Docker Desktop's LinuxKit VM, so privileged DinD does not add a second escape surface there; on bare-metal Linux the same flag does. Recording the tradeoff inline at the `privileged: true` site keeps the security decision visible to anyone editing the compose file and names the rootless configuration as the Linux escape hatch.

---

- **Status**: OPEN BY CHOICE. Per-user concurrency is capped in `portal/platform/inference/router/concurrency.py`; there is no per-user requests-per-minute quota, deliberately left to a reverse proxy for a single-user deployment.

- **ID**: P5-ROAD-031
- **Description**: There is no per-user **rate** limiting (requests per minute) in the stack. In-flight concurrency is now namespaced per user: `portal/platform/inference/router/concurrency.py` keeps a per-Open-WebUI-user semaphore (`_user_semaphores`, `PORTAL5_DEFAULT_USER_CONCURRENCY`, default 5 — a quarter of the global cap, `0` turns the tier off) keyed on the SHA-256 of the `X-OpenWebUI-User-Id` header Open WebUI forwards, and `RequestSlot` acquires it between the API-key and workspace tiers. One user therefore cannot hold the fleet: the key tier never could distinguish users, because every Open WebUI chat shares the Pipeline API key. What remains open: a request-rate quota, and the fact that the identity is a forwarded header rather than an authenticated claim (locally that is the trust model; a hostile multi-tenant deployment is not what this platform is for). `streaming.py` documents that a slot is held for the entire multi-hop conversation, not per HTTP request, so the cap bounds concurrent conversations per user, not turns.
- **Mitigation**: For per-minute quotas, deploy behind a reverse proxy (nginx, Traefik) with rate limiting, or use Open WebUI's admin controls. `portal5_user_semaphore_busy_total` counts the rejections the fairness tier produces.

## Why

Concurrency slots protect the backend from oversubscription; the per-user tier gives them a fairness dimension without inventing an identity system, because Open WebUI already forwards whose turn it is. The cap defaults well below the global ceiling so a home deployment's single user never meets it, and it is a semaphore rather than a token bucket: it bounds what one user can hold at a moment, which is the resource that actually exhausts.

---

## security-hf-cache model cache is a Docker volume on the main drive (2026-11-19)

- **ID**: P5-DISK-001
- **Status**: OPEN — the compose change is landed (2026-12-14: `security-mcp` now bind-mounts `${SECURITY_HF_CACHE_DIR:-/Volumes/data01/portal5_security_hf_cache}:/app/data/hf_cache`; the named volume is gone from compose), but the ~13 GB in `portal-5_security-hf-cache` still sits in Docker.raw until the one-time migration copies it to the bind-mount path and `security-mcp` is recreated — a maintenance-window step kept for the orchestrator (see the lane report's ORCHESTRATOR RUNS). Recorded 2026-11-19 after the main drive hit 142 MiB free and `./launch.sh rebuild` failed with ENOSPC.
- **Description**: The security MCP's HuggingFace model cache is a named Docker volume, not a data01 path: `deploy/portal-5/docker-compose.yml` mounts `security-hf-cache:/app/data/hf_cache` with `HF_HOME=/app/data/hf_cache`, so the cache lives inside `Docker.raw` on the main drive. Measured 2026-11-19 (`docker system df -v`): `portal-5_security-hf-cache` held **12.97 GB**. Cache volumes grow with model fetches and are never pruned by anything — `_disk_hygiene` in `scripts/lib/util.sh` deliberately never touches volumes (CLAUDE.md: never delete volumes or models) — so this is the same growth-on-the-main-drive class that filled the disk on 2026-11-19, minus the image-export leak (fixed: the sweep's exports now go to `/Volumes/data01/portal5_sweep_scratch/osv-image-scan`).
- **Used by Portal**: yes — the security MCP (port 8919, CIRCL/VL model downloads). A sibling volume `portal-5_portal5-hf-cache` (0.5 GB, TTS/whisper) is the same pattern at a size that does not yet matter.
- **Mitigation**: Moving the cache to data01 is a compose change (`security-hf-cache:/app/data/hf_cache` → a bind mount such as `/Volumes/data01/portal5_sweep_scratch`-style path under an env var), a data migration of the existing 13 GB, and a security-MCP restart — recorded, not applied here, because a 13 GB volume move is neither small nor safe to do blind. `./launch.sh backup`/`clean-all` semantics must be checked before any volume is moved.

## Why

The 2026-11-19 ENOSPC came from three main-drive growers at once (build cache, superseded images, and the sweep's `$TMPDIR` exports). The first two are now pruned by `_disk_hygiene` and the third moved to data01, but a volume can never be pruned by an automated path, so anything a container caches into a named volume keeps growing on the main drive until an operator moves it. This record keeps the 13 GB visible next to the mechanisms that did get fixed instead of letting the next disk-full look spontaneous.

---

- **ID**: P5-NPX-CACHE-001
- **Status**: OPEN UPSTREAM. The pins have no newer upstream release to move to (checked 2026-11-19). Recorded 2026-11-19 from the 19:20 CST sweep (`~/.portal5/security/security_sweep_20261119.md`) and a read of every cache's root `package.json` under `~/.npm/_npx`.
- **Description**: The sweep counts only the npx caches a current `config/portal.yaml` pin can launch: `_split_npx_caches` matches each cache's root dependency set against the pins' name + exact version (a floating pin matches by name), skips the rest, and the report's Inventory block lists every skipped cache with its root spec. On this host the three pins (`@modelcontextprotocol/server-filesystem@2.4.0`, `mcp-docker-server@1.0.1`, `@upstash/context7-mcp@4.7.3`) map to six caches and seven are skipped. Two pinned sources sit at the npm registry `latest` and still resolve CRITICAL transitives into their caches — `mcp-docker-server@1.0.1`: `proxy-addr 2.0.7` (GHSA-jqcg-44mw-7w3h, fixed 2.0.8) and `protobufjs 7.5.4` (GHSA-xq3m-2v4x-88gg, OSV lists 6.11.6); `@upstash/context7-mcp@4.7.3`: `proxy-addr 2.0.7` via express 5 (same GHSA). No newer upstream release exists to bump (registry `latest` equals each pin, checked 2026-11-19), so these stay open until upstream moves. Excluded from the count by the filter, recorded here so the exclusion is not silent: the two `promptfoo@^0.121.17` caches carry `mongoose 9.7.1` (GHSA-pcrw-h46h-c93h), `simple-git 3.36.0` (GHSA-x6jw-m9v5-85vh) and `@simple-git/argv-parser 1.1.1` (GHSA-v5rq-49vh-5v5c); promptfoo is the dev-only eval CLI (`pyproject.toml` dev extra), launched by an operator rather than a portal pin, so its caches leave the sweep's count with it.
- **Used by Portal**: yes — the pins are the `filesystem`, `docker` and `context7` MCP fleet services; the filter is the sweep's own inventory step.
- **Mitigation**: bump a pin when upstream publishes past the vulnerable transitives: the sweep re-counts a cache the moment a pin's name+version matches it, and the superseded cache drops out with the old pin. The promptfoo dev caches ride the dev-only eval lane; if evals ever become a production path, pin the CLI there and the same filter picks its cache up.

## Why

Round 2 pinned the npx MCP sources so a cache can be attributed to the pin that creates it, but the floating-era leftovers kept the sweep counting advisories nothing on this host launches. Matching cache to pin inside the sweep — the one mechanism that already reads the pin inventory — fixes the count without adding a prune job, and the skipped-cache listing keeps the exclusion auditable instead of hiding it.

---

## Host Python venvs held below 3.15 by upstream wheels (2026-12-13)

- **ID**: P5-PY315-001
- **Status**: OPEN. Host venvs moved to uv-managed CPython 3.15.3 on 2026-12-13 and were proven live: MFLUX produced an image, ltx-2-mlx produced a video, EmbeddingGemma 2 returned a 768-dimension embedding, music answered `/health`. The ones below stay on older interpreters because a dependency publishes no wheel for 3.15.
- **Project `.venv` (3.13)**: `yara-python` 4.5.4 ships macOS wheels only through cp313, and its source build fails against OpenSSL 3 (`incomplete definition of type 'ASN1_STRING'` in the bundled authenticode parser). `cadquery-ocp` / `cadquery-ocp-novtk` 8.0.1.1.0 (build123d CAD) ship through cp314.
- **ACE-Step (`~/.portal5/music/ACE-Step-1.5/.venv`, 3.12)**: upstream `pyproject.toml` caps `requires-python <3.13`. Lifting the cap still fails: the lock re-resolves torch to 2.12.1, which has no cp315 wheel, because `torchaudio` stops at 2.11.1.
- **oMLX (`~/omlx-live/venv`, 3.13)**: upstream release wheels stop at cp313, up to v0.8.6rc2 (cp311/cp312/cp313 `macosx_15_0_universal2`), and `scripts/omlx_venv_install.py` installs that per-tag wheel. Move it when a release ships cp314 or cp315 wheels: extend `PYTHON_VERSIONS`, install the matching python.org framework, and run the engine updater's staged path.
- **Docker `Dockerfile.mcp` (python 3.14.11)**: `onnxruntime` 1.32.0, which faster-whisper needs, has no cp315 Linux arm64 wheel. `av` is not the blocker: its cp312-abi3 wheel installs on 3.15. Every MCP module the image serves imports on 3.14.11 (2026-12-13). `deploy/browser-mcp/Dockerfile` is on 3.15.3, and its `CMD ["python3", "/app/browser_mcp.py"]` now passes the base-bump import gate.
- **Mitigation**: re-check each item when its upstream publishes cp315 wheels. Rebuild with `uv venv --python 3.15` on the uv-managed interpreter, not a Homebrew one: `brew uninstall` autoremove took `python@3.14` and broke nine venvs on 2026-12-13.

### Why

Building these packages from source, or vendoring patched copies, would fork upstream and still leave the venv one interpreter behind. Holding each venv at the newest interpreter its wheels support, and recording which wheel blocks it, keeps the upgrade a one-command step once upstream ships.

---

## Transitive DiskCache advisory — Sigma tag validation cache (2026-12-07)

- **ID**: P5-DEP-CVE-001
- **Status**: CLOSED for the `diskcache` distribution (2026-12-10). pySigma 2.4.0 depends on `diskcache-community` (locked 5.8.5), not grantjenks `diskcache` 5.6.3. PYSEC-2026-2447 / CVE-2025-69872 name `diskcache` through 5.6.3, and that package is no longer on `portal-5[mcp]`. PyPI still has no `diskcache` release after 5.6.3.
- **Dependency path**: `portal-5[mcp]` → `pysigma==2.4.0` → `diskcache-community>=5.8.5,<6`. Companions pinned in the same extra: `pysigma-backend-splunk==3.1.0`, `pysigma-backend-elasticsearch==2.2.1`, `pysigma-backend-sqlite==2.3.0`, `pysigma-pipeline-sysmon==3.0.0`, `pysigma-pipeline-windows==3.0.0`. Each 1.x backend required `pysigma<2`, so they moved with the core pin. `pysigma-backend-kusto==1.0.1` still requires `pysigma<2.0.0` (PyPI, 2026-12-10) and is not installed. The previous pin (`pysigma` 1.5.1, Splunk backend 2.1.0, Elasticsearch 2.1.1, SQLite 1.2.4, pipelines 2.0.0, Kusto 1.0.1) is the parent of this change in git history.
- **KQL**: retired. `convert_sigma(target="kql")` returns that error and does not import `sigma.backends.kusto`. A separate environment held at pySigma 1.5.1 is the only way to run the old Kusto backend; it is not part of this extra.
- **Exposure**: `convert_sigma` and `validate_sigma` still call `SigmaCollection.from_yaml` and the selected backend. They do not invoke the ATT&CK/D3FEND tag validators. Whether `diskcache-community` still defaults to pickle is not claimed here.
- **Mitigation**: Keep pySigma at 2.4.0 or later. Do not re-add `pysigma-backend-kusto` until a release accepts `pysigma>=2.4`. The related Accelerate advisory stays cleared by the lock's upgrade to 1.16.0; that advisory marks versions only through 1.14.0 affected.

### Why

Both packages are installed transitively, but their vulnerable inputs are not supplied by Portal's current user-facing routes, and neither advisory has a fixed release for the sweep to move to. This boundary would change if those routes gained control over cache paths or model checkpoint indexes.

---

- **ID**: P5-ENGINE-CORE-001
- **Status**: OPEN — held engine versions; closeout needs an operator maintenance window and live proof. `scripts/engine_install_plan.py` still holds torch, transformers, diffusers, huggingface-hub, numpy, and mlx for the music, mflux, and video-mlx installers. The 2026-11-19 version pins (music torch 2.10.0, transformers 4.57.6, video-mlx transformers 5.3.0) are that run's freeze, not a constant in the repo. Re-read each engine venv with `uv pip freeze` before treating an advisory as still present.
- **Description**: The music, mflux and video-mlx installers hold each engine's core stack (torch, transformers, diffusers, huggingface-hub, numpy, mlx*) at the versions `uv pip freeze` reports for that venv, and apply sweep fixes only where the flagged version is the one installed there. The advisories the sweep flags against the held core therefore remain open until an operator deliberately bumps the engine: music holds `torch==2.10.0` (`GHSA-rrmf-rvhw-rf47` / `PYSEC-2026-139`, fixed 2.13.0) and `transformers==4.57.6` (`GHSA-xrqw-3rrv-vx5w` / `PYSEC-2026-3929`, fixed 5.10.0; an OSV query on 2026-11-19 returned 11 advisories for that version); video-mlx holds `transformers==5.3.0` (same advisories, fix 5.10.0; 5 advisories per OSV). mflux holds nothing vulnerable (torch 2.13.0 and transformers 5.16.1 already satisfy the fixes). Music additionally holds `mlx==0.30.6` from the ACE-Step lock.
- **Used by Portal**: yes. `scripts/engine_install_plan.py` builds each installer's pip plan; `scripts/lib/services.sh` applies it for `install-music`, `install-mflux` and `install-video-mlx`.
- **Mitigation**: an operator picks a maintenance window, checks the ACE-Step/ltx-2/mflux engine locks, and bumps the core stack as a deliberate engine change (not a sweep remediation), then re-runs the installer. Until then the torch/transformers advisories stay open in the held versions.

## Why

Round 3 proved the hold discipline works — services stayed loaded and core upgrades were refused — but its refusal list mixed advisories from other environments into each engine. Anchoring the plan in the installed venv makes the refusal list per-engine and truthful; the cost is that the remaining core advisories are now explicitly held rather than silently fixed, which is the deliberate tradeoff of not taking a live service down.

---

- **ID**: P5-ENGINE-TCC-001
- **Status**: OPEN BY CHOICE. oMLX serves from LaunchAgent `com.portal5.omlx` and the fixed `~/omlx-live/venv`. Wheel upgrades stay on that signed interpreter, which is what macOS keys `data01` access to. A release that loses model visibility still pages and rolls back.
- **Description**: macOS must grant each executable identity access to the external `data01` volume that holds the models. Homebrew's ad-hoc signed Python changes identity when the formula upgrades Python, so a new build can trigger another Allow popup. Pre-approval needs an MDM-installed privacy profile, which this host does not have.
- **Mitigation**: Ollama runs from fixed `~/ollama-live/` with a stable Developer ID requirement. The oMLX installer uses a fixed `~/omlx-live/venv` backed by a Developer ID-signed ARM64 python.org framework interpreter, and the updater replaces only the package in a staged copy at that path. The interpreter path and signing identity therefore stay constant across oMLX wheel upgrades; the first post-cutover access and later releases still require model-count verification. `scripts/engine_autoupdate.py` compares model counts after a switch; a drop sends a high-priority Pushover request and waits 30 minutes before restoring the previous version and retrying the next day. `engine_contract_check.py` alerts the same way when a probe model vanishes after a manual upgrade. The 2026-10-22 updater run moved this host's Ollama from 0.40.5 to 0.40.8 and recorded `contract_rc` 0 (`updated` in `~/.portal5/engine_update.json`). `flint:40b-a2b-qat-int4` is installed on that release. The tag is not registered in `config/backends.yaml`.

## Why

An unattended update that silently leaves the engine blind to its models would take every seat down while reporting success; the popup is the one step automation cannot perform, so the design makes it loud, bounded and reversible.

---

## Ollama 0.40 `/api/ps` under-reports llamacpp-runner residents — the load guard unloads to measure (2026-10-21)

- **Status**: OPEN. `LoadGuard._free_ollama` in `portal/platform/inference/load_guard.py` unloads idle residents because `/api/ps` size is not the child RSS. Whether 0.40 still under-reports by the 2026-10-21 ratio needs a live measurement: `/api/ps` versus process RSS.


- **ID**: P5-LOADGUARD-PS-001
- **Description**: Ollama 0.40's llamacpp runner reports a resident model's `/api/ps` size from less than its `llama-server` child actually holds: `devstral-small-2` (24B Q4) reported **1.8 GB** while the child process held **~15 GB** RSS (measured 2026-10-21). The load guard builds host headroom as oMLX's ceiling minus its residents, plus idle Ollama residents at their reported size, so an idle resident that under-reports is credited with a fraction of the memory it would release.
- **Impact**: A cold load could wait out its full deadline (120 s) and then refuse with HTTP 507 for memory Ollama frees on load. On 2026-10-21, 9 of 54 engine-UAT shots did exactly that.
- **Mitigation**: When a shortfall survives the oMLX pass, `LoadGuard._free_ollama` unloads the idle, unpinned, not-busy Ollama residents with `keep_alive: 0` — least recently used first, and only until the shortfall is covered — and re-measures through oMLX's ceiling, which sees the freed bytes even though `/api/ps` never counted them. Busy models are never unloaded, and a model inside its failover cool-down is not a candidate at all. When the pipeline has no in-flight work, oMLX reports no load, and no idle resident remains, admission re-measures oMLX's memory counter once and refuses at once when it is stable instead of waiting out the deadline. A model swap whose unload has not yet moved that counter can still look like that settled state; [[unit-known-limitations-load-guard-omlx-swap]] records the 2026-10-22 refusal.

## Why

The reported size is engine bookkeeping, not an accounting of the child process, so trusting it made the guard wait for memory it could have freed itself. Unloading makes oMLX's ceiling the measurement authority — the host sees bytes the model scheduler does not — at the cost of a cold load for whoever asks for that model next, which is why only idle, unpinned, unprotected residents are candidates.

---

## Load guard refused during an oMLX model swap (2026-10-22)

- **ID**: P5-LOADGUARD-SWAP-001
- **Status**: OPEN UPSTREAM. A reported load is waited out; oMLX still exposes no unload signal, so the remaining quiet-path race waits on the engine.
- **Description**: On 2026-10-22 the load guard refused an Ollama cold load at once, with the reason "nothing in flight to wait for", while oMLX was mid-swap. A swap is not an in-flight pipeline request and not an idle resident the guard can free, so the quiet path treated the host as settled and returned HTTP 507 without waiting.
- **First fix**: `1a32e66f` merges `9ff0deeb` (wait during engine model swaps). Admission waits while oMLX reports `is_loading` or `models_loading`, and keeps refusing at once only when those surfaces are clear and nothing is in flight.
- **Rework**: `plan/guard-race` continues that wait so a transition the guard can see is not classified as quiet.
- **Counter round**: round 6 (commit a73c88dc) makes oMLX's memory counter act as the unload signal the status surfaces lack: admission snapshots `current_model_memory` before posting an unload, treats a queued (202) unload as settled on any counter drop, and re-measures instead of refusing quiet when the counter drops between passes or on the quiet path's own re-measure.
- **Round 9 (2026-10-22 UAT `auto-coding::fast-repair`)**: the guard had already unloaded the idle oMLX seat (202 at 08:18:58.9, unloaded 08:19:02.4, 16.00 GB freed); the refusal's `oMLX headroom 19.8` was the whole host-derived ceiling with nothing resident. The only reclaimable memory was an idle Ollama resident, which admission unloaded and then wrote off as soon as `/api/ps` dropped it, refusing quiet ~0.2 s later against the pre-free ceiling. A free stays pending until `/api/ps` drops the model and oMLX's raw `final_ceiling` has risen by its reported bytes; a settle slower than `_FREE_SETTLE_EXPECTED_S` (measured, 4.6 s from oMLX admin unloads) warns with its measured time, and the free waits inside the request's own load wait, the only refusal bound.
- **Fixed budget and metrics (2026-10-22)**: with `LOAD_GUARD_CEILING_GB` set, admission headroom is fixed, but Ollama free accounting still requires `/api/ps` disappearance and a rise in oMLX's raw `final_ceiling`; an unreadable ceiling cannot credit the free. Refusals are now counted by their raise site in `portal5_load_guard_refusals_total` (this remaining gap is the `quiet` bucket) and charted with admissions, waits, unloads and the last-decision headroom/ceiling on the Model Management dashboard, so a recurrence is visible without a log dive.
- **Remaining gap**: oMLX still exposes no unload field. A swap whose unload has not yet moved the counter when the guard re-measures still looks like a settled host, and admission can refuse at once; an observed drop buys one re-measure, so an unload that lands later still races the deadline.

## Why

The quiet path exists so a load that cannot fit, and that nothing currently running will free, fails immediately instead of sitting out the deadline. That is the right call when oMLX's memory is stable. The status surfaces the guard reads name loads and active requests; they do not name an unload, so the guard reads the counter's direction instead — a falling counter keeps admission waiting, and only a counter stable across a re-measure counts as settled. A swap whose unload has not moved the counter yet can still be refused as if the machine were settled.

---

## oMLX balanced memory-guard ceiling moves with free memory (2026-10-22)

- **ID**: P5-OMLX-CEILING-001
- **Status**: OPEN — a fixed budget is available on both sides and neither is applied on this host, so closing it is an operator decision and needs live proof on a quiet host: `LOAD_GUARD_CEILING_GB` in the Pipeline (unset budgets against the live ceiling), and oMLX's `custom` tier with `memory.memory_guard_custom_ceiling_gb` (host still runs `balanced`). The record is `coding_task/REPORT_OMLX_CEILING.md`.
- **Description**: oMLX's `final_ceiling` under the balanced tier moves with host free memory. Across one night it ranged from 18 GB to 42 GB. The load guard takes headroom as that ceiling minus oMLX's residents, plus idle Ollama residents, minus the margin. The same large Ollama load can fit or be refused as the ceiling moves, with no change in this repo.
- **Mitigation**: The guard budgets against `LOAD_GUARD_CEILING_GB` when it is set — a fixed cap on model memory (oMLX residents plus idle Ollama residents), so a given load gets the same verdict while the ceiling moves — and against oMLX's live `final_ceiling` when it is not. The cap covers Ollama admission only: oMLX's own guard never sees it, so a value above oMLX's normal ceiling lets oMLX fill the budget alone and the guard then refuses Ollama loads until an oMLX model is freed. oMLX's fixed figures cannot be substituted directly: the tier's static ceiling and physical total are maxima, and on 2026-10-22 balanced's `static_ceiling` (58.88 GiB) exceeded the live ceiling (40.21 GiB) by the 18.67 GiB of memory other processes held, so budgeting against it would readmit the 2026-10-07 load shape. The host-side equivalent is `memory_guard_tier: custom` with `memory.memory_guard_custom_ceiling_gb` pinned (40 GiB reproduces the quiet-host ceiling); `./launch.sh up` rewrites the tier to balanced (`launch.sh:54`) and `scripts/omlx_memory_tier.py` cannot set `custom`, so applying it is an operator decision. Live measurements of large Ollama loads still need a quiet host, and a fit recorded earlier in the night is stale while no fixed budget is set.
- **Watching the movement (2026-10-22)**: the headroom the guard decided on and oMLX's live `final_ceiling` at that decision are now gauges — `portal5_load_guard_headroom_bytes` and `portal5_load_guard_ceiling_bytes`, last-decision values across Pipeline workers — charted on the Model Management dashboard (`config/grafana/dashboards/portal5_model_management.json`), so the ceiling's drift through the night is visible without a log dive. With a fixed `LOAD_GUARD_CEILING_GB` the headroom gauge stops moving with free memory while the ceiling gauge keeps recording oMLX's live figure; without one, both move together, and a refusal is judged against the headroom the gauge shows at that moment. The seat-fit report follows the same rule: `over_budget` is the live snapshot, and `never_fit` is asserted only against a fixed budget (2026-11-16: the same seat flipped in and out of `never_fit` as the ceiling moved 29–34 GiB in minutes).

## Why

The guard uses oMLX's ceiling as the host oracle because Ollama's own resident sizes under-report what a runner holds. That oracle is only as stable as the tier that computes it. Balanced follows free memory, so other loads, cache, and parallel test workers move the number the guard subtracts from. An admission or a refusal then describes the host at that moment, not a property of the model. A fixed budget makes the verdict a property of the model set again, at the cost of fixing the reserve for everything else — which is why the number is an operator decision, not a constant this repo can derive.

---

## oMLX prefix cache — a store is not a hit, another model wipes it, and auto fills the disk (2026-10-21)

- **ID**: P5-OMLX-PREFIX-CACHE-001
- **Status**: OPEN BY CHOICE. Host measurement 2026-10-21, oMLX 0.7.2, M4 Pro, 64 GB. The pipeline does not rewrite the figure: `_omlx_request` sends the chat body on unchanged, so clients see the engine's usage object. Numbers and the paths where reuse did hold are in the archived 2026-10-21 engine prefix-cache measurement record.
- **Not a hit counter**: after a call, oMLX puts the length of the blocks it just saved into usage `cached_tokens`. opencode's cache.read is that saved length from the previous call. Reading either one as "tokens resumed" is wrong. First-token latency on a warm-looking seat still moved by more than an order of magnitude.
- **Residency**: only one oMLX model stays loaded. Bringing another in unloads the current one and deep-resets every cache, including a prefix saved moments earlier. There is no error on the request that lost it.
- **Disk**: the SSD directory defaults to ~/.omlx/cache. Leaving the max size on auto means half of free space, which on this volume grew to 189 GB. The 0.7.2 process then refused 166 GB of those blocks as incompatible with 0.7.0. The directory is capped at 64 GB. Budget roughly 38 MB typical and 231 MB at the 90th percentile for each 4096-token block, about 3–8 GB for a 64K-token agent session, and a 15–25 GB working set — the cap then covers something like 8–12 sessions.
- **Mitigation**: cap the directory, and judge reuse from first-token time or an engine log that names a resumed block, not from cache.read. Do not admit a second oMLX model during a seat that must keep its prefix.
- **Shipped 2026-10-22 — hot-seat placement**: `defaults.hot_seat_protect_s` in `config/backends.yaml` (shipped default 0 = off; production runs 900 s since 2026-10-22) turns on an advisory router policy (`portal/platform/inference/router/placement.py`): while an oMLX model served within the window, a request another candidate can serve is steered to the first later candidate that does not touch that engine, instead of deep-resetting the seat. Pinned `::model=` requests and the seat's own requests are unchanged, service is never denied (with no qualifying alternative the order stands and the load guard stays the final arbiter), and the tracker is per Pipeline worker — a seat touched in another worker is invisible, degrading to today's ordering, never to a failure.

## Why

The field is named as if it were a hit, and the client copies it into a read counter, so a trace looks warm while oMLX is still pre-filling. That sends the next look at the pipeline, which only forwarded the number. A second model load and an uncapped directory are the other two silent ways a seat goes cold: admission clears process caches, and blocks kept from the previous oMLX build are skipped after an upgrade instead of being resumed. The cap and the per-block size are what make 64 GB a chosen working set rather than another fill-the-disk default.

---

- **ID**: P5-OLLAMA-STREAM-ABORT-001
- **Status**: OPEN UPSTREAM (ollama#18563; fix PRs #18571 / #14915 unmerged as of v0.40.8-rc0). The Pipeline now contains the failure on its own side.
- **Description**: Ollama's `qwen3coder` parser (`model/parsers/qwen3coder.go`, "qwen tool call parsing failed") aborts on a malformed tool call, and `server/routes.go` writes `{"error": ...}` as an NDJSON line *inside* the already-started HTTP 200 body. The OpenAI-compat layer cannot represent it: the stream ends with its content deltas but no finish chunk and no `[DONE]`, and a client that requires a `finish_reason` (opencode's `@ai-sdk/openai-compatible`) reports "OpenAI Chat stream ended without finish_reason". `nemotron35-lightning:code` (`PARSER nemotron-3.5-nano`) and the `PARSER qwen3.5` seats (`kat-coder-35b:code`, `qwen3.6-35b-a3b:q3code`) all delegate to that parser, so the three share it. It is rare but client-fatal: one event in the 2026-10-20 incident, one other on the box since 2026-10-19, and it did not retrigger in 6 valid live probes.
- **What the Pipeline does now**: an `{"error": ...}` line seen after a stream has started — Ollama native NDJSON or an OpenAI `data: {"error": ...}` frame — closes the client stream well-formed: the message as assistant content, one `finish_reason: "stop"` chunk, then `data: [DONE]` (`router/streaming.py`, `ollama_native.native_stream_to_sse`). The hop is logged with the correlation id and counted as `portal_errors_total{error_type="backend_in_band_error"}`; it is not retried, and no non-streaming fallback answer is appended after the partial one. The non-streaming path raises the engine's error (HTTP 500 at the Ollama transport) instead of returning a 200 body with no `choices`.
- **Mitigation (external, unchanged)**: `nemotron35-lightning:code-fix` on thebrain lowers the trigger rate (temperature 1.0 → 0.6, `top_k 20`) but cannot prove elimination; `:code` itself is untouched.

## Why

The error is generated server-side after headers are sent, so no HTTP status can carry it — the only lever the Pipeline has is how it ends the stream it is already writing. Leaving it to the engine means an agent client treats a cancelled turn as a transport failure and aborts the step; terminating with content, a finish reason and `[DONE]` turns it into an answer the client can see and continue from, without inventing a retry the operator did not ask for.

---

- **ID**: P5-OLLAMA-V1-SAMPLING-001
- **Status**: OPEN BY CHOICE — residual limits are deliberate or upstream. The /v1 sampling drop is closed: `OllamaNativeTransport` in `portal/platform/inference/ollama_native.py` serves Ollama from native `/api/chat`. Still open, in `portal/platform/inference/router/validation.py`: `tool_choice=required` does not force a call on Ollama, `keep_alive` is not forwarded, and production seats that ask for presence 1.5 still carry the `repeat_penalty: 1.05` substitute until a per-seat A/B.
- **Description**: The pipeline sent each workspace's sampling inside `options`, which Ollama's `/v1/chat/completions` ignores entirely; `/v1` also has no field for `top_k`, `min_p` or `repeat_penalty`, and forces `temperature`/`top_p` to 1.0 when a request omits them (`FromChatRequest` in Ollama's `openai.go`). Every Ollama-served workspace therefore ran at temperature 1.0 / top_p 1.0 with the tag's baked top_k/min_p/repeat_penalty, never at its `config/portal.yaml` sampling; a `think: true` was dropped as well. Upstream declined to add the fields (ollama#11325, closed not-planned). Measured 2026-09-25 on 0.34.2 with extreme values (top_k=1 / min_p=1 collapse three seeds to one output only when honoured).
- **Fix**: an httpx transport on the pipeline's shared client answers `/v1/chat/completions` for registered Ollama backends from `/api/chat` and returns the exact `/v1` response shape (parity-verified on text, tools, tool-result turns, non-thinking models and image parts — content, tool calls and prompt tokens identical). `scripts/engine_contract_check.py` re-proves delivery of every key through production's own request builders on each engine version change.
- **Residual limits**: (1) `presence_penalty` was a no-op in Ollama's sampler through 0.34.x; it is applied since 0.35.0 and `scripts/engine_contract_check.py` now requires its delivery (2026-10-07, Ollama 0.40.0). The production Ollama seats whose card asks for presence 1.5 still carry the 2026-09-25 substitute `repeat_penalty: 1.05` (`docs/TASK_SEAT_SAMPLING_AB_V1.md`); the settings auditor now reports that as a card deviation (WARN), and moving a seat back to the card's presence value is a per-seat A/B, not a default; (2) Ollama has no `tool_choice` field: `"none"` and a named function are expressed through the offered tools list (since 2026-09-25), but `tool_choice=required` forcing has never applied on Ollama seats — the single-tool schema is what narrows the call; (3) `keep_alive` is deliberately NOT forwarded: `/v1` never delivered it, so every model has always been released on Ollama's server default, and turning on the pipeline's `-1` default would pin models oMLX cannot reclaim — an operator decision, not a bug fix. Measured 2026-10-21 on this M4 Pro: reuse of a growing prefix does hold when the runner stays resident (Ollama 0.40.5 on a Qwen3.6 hybrid, via llama.cpp context checkpoints; oMLX 0.7.2; the same traffic through the Pipeline; Ollama 0.40.8 MLX on Flint). An Ollama sidecar started with `OLLAMA_KEEP_ALIVE=0` restarts that runner on every request and the cache is gone. The measurement record is the archived 2026-10-21 prefix-cache measurement record.

## Why

The failure returned HTTP 200 on every request, so nothing in the stack could see it; only a behavioural probe can. Recording the residual limits keeps the three keys that still do not behave as configured from being mistaken for a regression of the fix. The 2026-10-21 sidecar result is the same class of silent success: the request completes, and the prefix the engine would have reused was discarded because the runner did not stay up.

---

- **ID**: P5-OLLAMA-OPTIONS-001
- **Status**: OPEN BY CHOICE. Ollama `/v1` ignores `options`. The pipeline already serves Ollama from native `/api/chat` and deliberately does not forward `num_ctx` (`portal/platform/inference/router/validation.py`: a runtime value shifted context). Baked `-ctx` tags remain the lever.
- **Description**: Ollama's OpenAI-compatible `/v1/chat/completions` endpoint ignores the `options` sub-object (VERIFY-1 probes, 2026-06). The pipeline still injects `options.num_ctx` (from each workspace's `context_limit`) and `options.num_batch` (fixed 2048) because a future Ollama version may honor them; `predict_limit` is mapped to top-level `max_tokens`, which IS honored. `_apply_workspace_settings` in `portal/platform/inference/router/validation.py` implements all three injections.
- **Consequence**: `context_limit` per workspace (e.g. `auto-coding: 16384`) is not enforced through `/v1` — it must be baked into the model's Modelfile or set via `OLLAMA_CONTEXT_LENGTH`. `num_batch` injection is likewise inert.
- **Mitigation proof**: Raw `granite4.1:30b` loaded at 131,072 tokens while `granite4.1:8b` loaded at the same default, so the security evaluation workspaces now use baked `granite4.1:30b-ctx16k` and `granite4.1:8b-ctx8k` tags (registered in `config/backends.yaml`; used by `portal/modules/security/core/blue_orchestrate.py` and `agentic_blue_eval.py`). Ollama then reports contexts 16,384 and 8,192 respectively. This mitigates the operated workspaces but does not resolve the general `/v1` limitation.
- **Current path**: Ollama seats are already served from native `/api/chat`. Switching the URL is not remaining work. `num_ctx` is still not forwarded, so a workspace `context_limit` is honored only when the tag bakes it.
- **Recurrence (2026-08-10)**: TASK-BATCH-BENCH-002's `bench-deepwen-cad` workspace was created with a bare `context_limit: 8192` (not a pre-baked tag), reproducing this exact limitation — the resulting corrupted tool-call JSON was initially misdiagnosed as a broken GGUF quant conversion before being root-caused back to this entry. Fixed via `./launch.sh apply-model-params` (note: requires `PORTAL_ENABLE_EVAL=1` to see eval-module workspaces). See the archived Deepwen-3.6 model-catalog run record for the full misdiagnosis-and-correction narrative.

## Why

The `/v1` compatibility surface is convenient but drops the `options` object, so context and prefill tuning must travel through a channel the endpoint actually honors. Baking a context-limited tag per workspace is the pragmatic fix because it moves the constraint into the Modelfile where Ollama cannot ignore it, while the pipeline keeps injecting `options` for future compatibility rather than deleting a currently-inert but standards-shaped field.

---

## Ollama 0.40 model store — v2 manifests, hidden llamacpp builds, and the safe blob-deletion reference set (2026-10-28)

- **ID**: P5-OLLAMA-STORE-001
- **Status**: OPEN BY CHOICE. The store layout is engine behaviour, not a Portal defect; what has to hold is the reference-set rule below.
- **Description**: Ollama 0.40 keeps tag manifests in BOTH stores: `manifests/` (v1 layout, regular files) and `manifests-v2/` (0.40, every entry a symlink into `blobs/`). 50 of the 104 tags `ollama list` shows have their only manifest in `manifests-v2/`, so a walk of `manifests/` alone sees about half the installed tags (measured 2026-10-28). The engine also writes hidden engine builds at `manifests/registry.ollama.ai/library/llamacpp/<sha>` that `ollama list` never shows — four on this store, carrying their own weights blobs of 2.3–18.4 GiB each. `<sha>` is the config-blob digest of the tag the build was made from; when the source tag is removed the build is orphaned and is not pruned on restart — all four builds here are orphaned (each `<sha>` names an existing config blob, and no installed tag in either store has that config digest), and they outlived the 2026-10-28 11:00 daemon restart, the oldest dating from 2026-10-06.
- **Impact**: any blob-deletion pass that walks `manifests/` alone takes half the installed tags — and every blob only they name — for garbage. A manifests/-only walk deleted a live tag's weights on 2026-10-28 (rebuilt the same hour). The hidden llamacpp builds are a second blind spot: a tag-only reference set never sees their weights at all, and no restart reclaims them, so they accumulate.
- **Mitigation**: the safe reference set for any blob deletion is the union of (a) every `FROM /…/blobs/sha256-…` line in `ollama show <tag> --modelfile` for each installed tag — tag-to-blob facts taken from Ollama itself — and (b) every digest named by any manifest file in BOTH stores. That union is what the tooling encodes: `scripts/model_upstream.py` deletes a blob only when `ollama show` and both manifest stores leave it unnamed (refcounted delete), feeding the models component of `scripts/check_updates.py` and the weekly replace in `scripts/model_autoupdate.py`. Tags that differ only by a baked `num_ctx` (`-ctxNk`) share one weights blob (verified across the gemma4 26b, granite4.1 30b and qwen3-coder 30b families), so per-tag size accounting double-counts and tag-similarity heuristics are unsafe.
- **Evidence**: 2026-10-28 on the data01 store: `manifests/` = 58 regular files (54 tags + 4 llamacpp builds), `manifests-v2/` = 58 entries, all symlinks into `blobs/`; `ollama list` = 104 tags, of which 54 resolve in `manifests/` and 50 only in `manifests-v2/`, none unaccounted; each llamacpp filename exists as a 665–1160-byte config blob in `blobs/` while matching no installed tag's config digest; orphan mtimes 2026-10-06 through 2026-10-09 against daemon start 2026-10-28 11:00.

## Why

Deletion is the one store operation that cannot be undone quietly: the file that goes missing is the weights blob behind a tag the operator still runs. 0.40 split the manifest store without changing the walk that every existing cleaner had hard-coded, so a v1-era reference set is silently half-sized, and the hidden llamacpp builds are a second blind spot on top of it. Deriving the safe set from `ollama show` plus both stores is the only union that names every live byte; anything smaller eventually deletes something live, as the 2026-10-28 deletion showed.

---

- **ID**: P5-MLX-EVAL-004
- **Status**: OPEN — needs live proof. The stalls were seen on one connection during the MLX evaluation. No retry wrapper is committed under `scripts/`.

- **Description**: During the MLX evaluation, several separate large downloads (each in the 18-26GB range) silently stalled mid-transfer for 30+ minutes with no error — the blob stopped growing with stale TCP close-wait sockets. It happened on both the official registry (`ollama pull`, via `./launch.sh pull-models`) and HuggingFace (`hf download`, the mechanism `scripts/lib/services.sh` uses for MLX model pulls), so it is a network/CDN reliability issue for large single-file transfers on this connection, not a tool-specific bug. No stalls appeared on smaller pulls.
- **Mitigation**: A stall-detection wrapper (poll the blob size every 10s, kill and retry after 90s with no growth) recovered every case on retry. It is **not** a committed script — the codebase has no such wrapper today. If large-model pulls become a recurring pain point, promote this pattern into `scripts/`.

## Why

The platform's model-download path is plain `ollama pull` / `hf download` with no progress guard, so an intermittent CDN stall is invisible until the operator notices the transfer stopped. Recording the observed behavior and the throwaway wrapper that fixed it keeps the failure mode known — and documents explicitly that the mitigation is not yet part of the tooling, so nobody assumes the protection exists.

---

### VL_TEXT_GATE — τ was fitted to an index the ingest doubled

- **ID**: T2-RAG-TAU-001
- **Status**: OPEN — needs a live re-measure. Absolute τ is still the shipped mode (`VL_TEXT_GATE_MODE` default `absolute` in `portal/platform/retrieval/fusion.py`). The default value is **0.88**, not 0.72: EG2 text cosines sit higher, and the comment above the constant records that every τ at or above 0.88 scored the same on the EG2 sweep. 0.72 was the Qwen3-VL knee on the doubled index and does not transfer. Re-measure τ after any embedder, chunker, or figure-policy change. `P5-VL-RETR-002` was the older copy of this entry and is removed as a duplicate.
- **Description**: Before SUBSTRATE_MIGRATION_V1, `kb_ingest` VL-embedded **every**
  rendered PDF page into the visual arm (O7). On the compliance eval corpus that
  was **435 page images, of which 419 (96%) were prose pages already covered by
  the text chunks** — indexed a second time and searched with the same query
  vector. `VL_TEXT_GATE` (the τ that decides whether a page image may outrank a
  text chunk) existed to referee that collision, and its knee — 0.72 on the
  fixed chunker — was measured on the doubled index.
  - Figure-scoping the visual arm (index only pages under `FIGURE_PAGE_MAX_TEXT`)
    costs **no recall**: diagram r@1 0.952 → 0.952, prose r@1/r@5 unchanged. The
    419 removed images never produced a correct top hit the text arm lacked.
  - The docling `HybridChunker` then makes the **text arm more confident**
    (better-formed chunks score higher). Sweeping τ = 0.72 / 0.80 / 0.86 / 0.92
    on the docling index: prose r@1 collapses 0.938 → 0.50 → 0.25 as τ rises,
    diagram r@1 maxes at 1.0 from τ = 0.80 — **no τ serves both lanes**. But the
    diagram-lane loss at τ = 0.72 is a synthetic-corpus artifact (every synthetic
    figure doc's page 2 has a "See the … drawing" caption the chunker isolates
    and every fusion mode ranks above the figure image; r@5 stays 1.000). So the
    prose lane keeps τ = 0.72; the diagram lane needs a real figure corpus. See
    `reports/retrieval/SUBSTRATE_MIGRATION_V1.md`.
- **Lesson**: a threshold tuned against a distribution you also generate at
  ingest is not measuring the world — it is measuring your own pipeline. The
  retrieval eval could not see this because it scored a hit whenever the right
  file ranked ≤ k, and the doubled page images were the same file. Any future
  chunker, figure-policy, or fusion change re-opens the τ question; the
  stage-set stamp (check `HD`) now forces a re-ingest when any of them changes,
  and this unit is the reminder to re-measure τ with it.

## Why

`prose-cip-07` — the archetypal compliance question, "how does CIP-002
categorize BES Cyber Systems" — sat outside the top 5 across three builds,
hidden by an aggregate recall number, while τ was tuned and re-tuned around it.
The fix was not a better τ; it was removing the manufactured collision (O7) and
using a real chunker (O5). Recording this keeps the next person from spending
another cycle fitting τ to an artifact.

---

### Auto-RAG is off by default and has never run in production

- **ID**: SEAM-V1-AUTORAG-001
- **Status**: OPEN BY CHOICE (silent-failure half RESOLVED 2026-09-02, TASK_RAG_COMPOSITION_SEAM_V1 P1).
  The feature is OFF by default and the silent-failure hole is closed; re-enabling it is a
  deliberate gated choice, not a bug fix, so the capability has still never run in production.
- **Description**: `inject_retrieved_context` dispatched `kb_search` with
  `{"query": …, "k": _TOP_K}` — **no `kb_id`**, and `k` where the tool contract
  says `top_k`. `_search` returned `{"error": "kb_id and query required"}` with
  HTTP 400. `_extract_snippets` returns `[]` for any dict containing `"error"`,
  and that branch short-circuited **before** the `ValueError`-on-unparseable
  safety net that the function's own docstring promised. So the metric recorded
  `_auto_context_inject_total{source="rag", outcome="miss"}` — indistinguishable
  from "the KB genuinely had nothing". `_AUTO_RAG_ENABLED` defaulted `true` and
  one production workspace (`auto-daily`) had `auto_rag: true`, so the capability
  was wired live and had **never once worked** — for as long as the workspace
  flag existed.
- **Why it stayed hidden**: same class as the paraphrased-traceback lesson —
  the observable signal (`outcome="miss"`) was a plausible normal state, so a
  dashboard showing all-misses looked like an empty KB, not a broken contract.
  Nothing distinguished a 400 from a legitimate zero-result search.
- **Fixes landed**:
  1. `_dispatch_outcome()` classifies an `{"error": …}` auto-context dispatch as
     a distinct `outcome="error"` with a WARNING log, for both memory and RAG
     injection — a contract mismatch is now visible, not silent.
  2. `_AUTO_RAG_ENABLED` defaults **false** (`AUTO_RAG_ENABLED=true` to opt in);
     `auto_rag` removed from `auto-daily`. This is P1 `[GATE]` option (c) — the
     honest representation of today's behaviour, since which KB a workspace
     should draw from is not settled and turning it on is a real ~52 s/turn
     latency change.
  3. The call shape is corrected (`top_k`, optional `kb_id` from a workspace
     `auto_rag_kb_id`) so it is ready when the gate is answered.
  4. `portal/platform/inference/router/context_inject.py` keeps the corrected
     call shape (`top_k`, optional `kb_id`) and does not reintroduce the `k` /
     missing-`kb_id` drift.
- **Residual**: auto-RAG is a capability that has still never run in production.
  Enabling it needs the P1 `[GATE]` answered — a per-workspace `auto_rag_kb_id`
  or a deliberate route to `kb_search_all` (which carries cross-corpus exposure
  between, e.g., a security workspace and compliance content).

## Why

The failure was invisible for the same reason a paraphrased traceback was: the
signal it produced — `outcome="miss"` — is a legitimate normal state, so nothing
distinguished a broken 400 from an empty KB. Recording it here keeps the lesson
(a best-effort feature must still make a contract mismatch *visible*, and a
capability wired live is not the same as a capability that runs) attached to the
fix, and documents that "off by default" is the current honest state rather than
a regression.

---

### CIP register — version divergence, Attachment-part shortfall, newer versions published

- **ID**: T3-COMPLIANCE-REG-001
- **Status**: OPEN UPSTREAM. Items 1 and 2 RESOLVED (2026-09-03); item 3 waits on NERC's published Implementation Plan enforcement dates. The engine
  flags what remains rather than serving stale data silently.
- **Description**:
  1. **Register vs the old map (RESOLVED 2026-09-03).** The pre-existing
     `nerc_cip_map.json` was 27 R-level entries with *paraphrased* titles, no
     requirement text, and pinned to **CIP-003-8 / CIP-012-1** — the superseded
     versions — while the corpus manifest already held cip-003-9 / cip-012-2. The
     `auto-compliance` persona was instructed to treat CIP-003-9 R1 Part 1.2.6
     gaps as Priority-1 against a register on the wrong version. This stood
     because there were two disagreeing sources of truth and no test comparing
     them. Fixed: the register is now derived, verbatim, Part-level, on the
     enforceable versions; `nerc_cip_map.json` is a generated view of it.
  2. **Attachment / prose parts not extracted (RESOLVED 2026-09-03,
     TASK_CIP_REGISTER_COMPLETENESS_V1).** CIP-002/003/012/013/014 carry
     obligations in Attachment 1 or a colon-terminated prose list, not the
     `Table R<n>` the extractor read. The register held R-level text for these
     and **0 Parts**, yet `n_missing` reported **0** — because it was a fidelity
     round-trip over the extractor's own output, not a completeness check
     (**the denominator was the numerator**). Fixed: `_prose_list_parts` +
     `_cip002_attachment1` + `_cip003_attachment1` (register 152 → 254 nodes,
     130 → 232 Parts); `assess_completeness` is a separate, document-derived
     metric (colon-lead-in with no children; the document naming its own
     children; numbering gaps) that never derives its denominator from the
     extractor. `denominator_source` per standard is asserted never
     `"extractor"`. **General lesson: a completeness metric computed by
     iterating what you found is a fidelity metric.**
  3. **Newer versions are already published.** The Phase 8 currency probe
     (`nerc_cip_currency`) finds that **12 of 13** held standards have a newer
     version PDF live on nerc.com (CIP-002-7, CIP-003-10, CIP-004-8, …,
     CIP-011-4, CIP-013-3). These are adopted-but-not-necessarily-effective; the
     standard PDFs defer their enforcement date to a separate Implementation
     Plan, so the engine reports "verify the enforcement date" and never infers
     one. The register should be rebuilt on whichever versions are enforceable
     once those dates are confirmed against NERC's schedule.

## Why

Recording this keeps the honest position visible: the register is a real
improvement over a paraphrased map on superseded versions, but it is not
complete (Attachment parts) and not guaranteed current (a newer published wave
exists). Each shortfall is surfaced by a test or a probe rather than hidden —
which is the point of building currency as a prerequisite rather than a
follow-on.

---

### CIP change pipeline — implicit-change detection recall ceiling

- **ID**: T4-COMPLIANCE-CHANGE-001
- **Status**: OPEN BY CHOICE. Item 1 (attachment/prose obligations) is RESOLVED (2026-09-03); the remaining implicit-change class is an accepted recall ceiling. Phase 3 verification publishes false-negative
  and unmatched counts separately and does not assume the implementation plan is
  exhaustive; the rollup states the recall figure plainly.
- **Description**: The change pipeline
  ([[unit-compliance-change-pipeline]]) detects a Part-level change only where it
  is visible **in the register** — the verbatim requirement text, applicable-systems
  column, measure text or VRF differs between two versions, or a Part id
  appears/disappears. One class escapes it:
  1. ~~**Attachment / prose obligations.**~~ **RESOLVED 2026-09-03**
     (TASK_CIP_REGISTER_COMPLETENESS_V1). Attachment 1 sections and prose
     part-lists are now register Parts, so a new section like CIP-003-9's
     Section 6 (vendor electronic remote access) is raised as `PART_ADDED`.
     `T3-COMPLIANCE-REG-001` item 2 is closed; diff-false-negatives vs the T4
     ground truth: 1 → 0.
  2. **Implicit change with no textual delta.** Wording whose *meaning* shifted
     through a defined-term redefinition, a moved cross-reference, or an
     implementation-plan clarification, with the Part text itself unchanged.
     Comparable published work on versioned-document QA reports ~60% recall on
     this class; the pipeline is bounded by the same ceiling and is **not**
     measured as exhaustive.
- **Verified transition**: `CIP-003-8 → CIP-003-9` (re-run P4) — 22 rows,
  6 substantive: the new 1.2.6 wording, the 1.2.6→1.2.7 renumber, **and
  Attachment 1 Section 6 + 6.1–6.3 as `PART_ADDED`**. See
  `reports/compliance/REGISTER_COMPLETENESS_V1.md` (supersedes the
  `CHANGE_PIPELINE_V1.md` figures).

## Why

Stating this ceiling is the difference between a tool an SME can calibrate
against and one they will eventually trust past its evidence. The failure mode
this whole subsystem exists to prevent is a silently stale policy; a diff engine
that over-claims its own completeness reintroduces exactly that risk one level up.
Nobody should read a clean diff as proof that nothing material changed — only
that nothing changed in the register's extracted surface.

---

- **ID**: HOST-MEMORY-SAFETY-W3-MCP
- **Status**: OPEN BY CHOICE. The production path is covered; the direct MCP-protocol path is deliberately not.
- **Description**: Client-disconnect cancellation (`TASK_HOST_MEMORY_SAFETY_V1` W3) lives in the compliance MCP's REST route `/tools/{tool_name}` (`invoke_tool`). The pipeline's tool registry and the acceptance harnesses call that route, so their abandoned calls stop within seconds. A client that speaks the MCP protocol itself (streamable HTTP, for example Claude Code's `portal-compliance` tools) goes through the MCP SDK's request handling, which does not bind the cancel token, so a long tool call it abandons runs to completion server-side.
- **Mitigation**: The model calls such a run makes still pass through the pipeline's load guard, so a cold load cannot exceed host memory; the abandoned work only holds its model busy until it finishes.
- **Revisit trigger**: a long compliance tool (`compliance_ask`, sweeps) becomes routinely called over the MCP protocol, or the SDK exposes a per-request cancellation hook the tool runner can bind to the same token.

## Why

The cancel token is bound where the tool is dispatched. The REST route is the one Portal code owns end to end, and it carries the production traffic. Binding it inside the MCP SDK's own dispatch would mean patching or wrapping the SDK's request loop, for clients that today are operator tools rather than production callers.

---

### Voice Cloning Constraints

- **Status**: OPEN BY CHOICE. Cloning stays on Higgs in `scripts/mlx-speech.py`, Apple Silicon only, with no provenance watermark.


- **ID**: P5-SPEECH-CLONE-001
- **Description**: Cloning runs through `mlx-community/higgs-audio-v2-3B-mlx-q8` (Boson AI
  Higgs Audio v2) in the host `scripts/mlx-speech.py` — Apple-Silicon-only, no
  CPU/CUDA/Docker path (the Docker `tts_mcp.py` only proxies to it). It is zero-shot from
  a clip/profile — **not** a fine-tune, so fidelity tracks reference-clip quality, and the
  engine reads only the first ~10-15s of the reference (a tight, expressive clip beats a
  long flat one). Output is 24 kHz. Higgs Audio v2 emits **no provenance watermark**, so
  clones cannot be automatically identified as AI-generated. The engine was chosen over
  Chatterbox (`mlx-community/chatterbox-fp16`, still selectable via `MLX_CLONE_MODEL`) in
  the operator fidelity gate — Chatterbox's 24 kHz output was consistently ~1 kHz darker in
  spectral centroid than the reference; Higgs tracked it closely. Higgs is a 3B model:
  measured on this host, load ~3s (warm; first pull ~3-4 GB of weights), per-clone ~4s,
  ~7 GB peak working set (vs Chatterbox ~3.4 GB).
- **Impact**: Off Apple Silicon, cloning is unavailable. A poor reference yields a poor
  clone. Unwatermarked output should not be presented as an indistinguishable real
  recording.
- **Mitigation**: Capture trainer reference clips carefully (quiet room, close mic,
  10-15s, natural conversational delivery, accurate transcript) and register them as
  profiles once — via the `register_voice` tool, `POST /v1/voices`, or
  `scripts/register_trainer_voice.py`. Set `MLX_CLONE_MODEL=mlx-community/chatterbox-fp16`
  to fall back to the lighter engine.

## Why

A register-once/reuse profile design fits the training use case better than per-call
cloning, and storing the reference WAV+transcript (not a serialized embedding) keeps
profiles valid across mlx-audio upgrades and across an engine swap. Recording the engine
choice, the no-watermark fact, and the no-fallback constraint here keeps them visible in
the limitations register.

---

### MiniMax-Music3 8-bit fallback — removed 2026-12-19

- **Status**: RESOLVED BY REMOVAL. The operator dropped the MiniMax music fallback on 2026-12-19: `mlx_audio` was never installed in the music venv (the `mlx>=0.32.4` requirement contradicted the ACE-Step lock), its model-cache entry was empty, and the weights are deleted. ACE-Step 1.5 XL-Turbo is the only music engine; the `engine` tool argument is gone and every offer (tool schema, prompts, health, admission, installer) has been removed with it.


- **ID**: P5-MUSIC-MINIMAX-001
- **Description**: The removed fallback was `engine=minimax` inside `music_worker.py`, loading `mlx-community/MiniMax-Music3-8bit` through `mlx_audio.music` (`mlx-audio==0.6.6`). It accepted `text2music` only and its output fell under the MiniMax-Music3 Community License; admission reserved `music:minimax3-8bit` = 22 GB plus headroom — the live vm_stat peak measured for the retired PocketAiHub port of the same MiniMax-Music3 model. That engine path, admission entry, venv pin and installer download are all gone; dated history and research rows keep the record.

## Why

The fallback could never run here — its runtime was never installable beside the ACE-Step lock and its cache entry was empty — so the register records why it left instead of pretending an offer existed.

---

### ACE-Step 1.5 XL-Turbo — Apple Silicon only, tight memory envelope

- **ID**: P5-MUSIC-ACESTEP-001
- **Status**: OPEN BY CHOICE. The 2026-08-27 dual-daemon deployment (2B `acestep-v15-sft`, `music_ace_mcp.py` plus `acestep-api`, ports 8933/8934) is retired. Those files and launchd labels are gone. The replacement is one MCP (`music_mcp.py`, port 8912) that spawns ACE-Step 1.5 XL-Turbo (`use_mlx_dit`, LM backend `mlx`) per job. The engine is installed on this host and proven live: the 2026-11-19 media trace (`portal trace --section media`) generated a wav end-to-end, with system free memory falling to ~22% at the peak. Live enablement is `portal config show`, not this unit.
- **Description**: Install is `./launch.sh install-music`, which pins `ace-step/ACE-Step-1.5` at `ca1e85fe9430179831e6bc6be790c332190a3866` and refuses non-arm64. Admission uses `music:acestep-xl-turbo` = 16 GB plus headroom. That figure is a research estimate, not a live sample. XL-Turbo download size cited for the installer is about 18.8 GB for `ACE-Step/acestep-v15-xl-turbo`; the LM and core-bundle sizes are not pinned. The venv holds only the ACE-Step stack (`mlx-audio` left with the MiniMax fallback on 2026-12-19). No extra int8 quantization is applied.
- **Impact**: A host that is not arm64 cannot run it, and a song job squeezes the box — the 2026-11-19 trace peaked with system free memory at ~22%.
- **Mitigation**: Re-prove after any engine or admission change with `portal trace --section media --timeout 900` (published wav URL, 200 + bytes, idle RSS drops after the child exits), and keep large Ollama residents unloaded around a song job (`unit-HOWTO-media-memory-and-launch-order`).

## Why

The old two-process memory ceiling was specific to the 2B sft deployment and is not a measurement of this subprocess path. Recording both the retirement and the measured envelope keeps an operator from treating the research admission table as a live result — or the dated trace figure as a guarantee.

---

- **ID**: TASK_TRANSCRIBE_VIBEVOICE_PARAKEET_REPLACE
- **Status**: OPEN BY CHOICE. Sortformer v1 is a 4-speaker ceiling and speaker labels need the host MLX server. `scripts/mlx-transcribe.py`.

- **Two-stage, word-level merge.** `transcribe_with_speakers` = Parakeet-TDT-v3 transcript + Sortformer diarization (`mlx-community/diar_sortformer_4spk-v1-fp32`), merged by assigning each Parakeet word to the Sortformer speaker whose turn it overlaps. Fast: ~4s for a 2.5-min conversation on a warm model (Parakeet ~4s, Sortformer ~0.5s), plus a one-time model load.
- **4-speaker ceiling.** The Sortformer v1 model tops out at 4 concurrent speakers; a 5+-person recording will misassign. `num_speakers` only *caps* the count (folding over-segmented speakers into the nearest kept one), it cannot raise the ceiling.
- **Diarization verified on real 2-speaker audio.** The pyannote CallHome demo clip plus two operator-supplied 2-speaker phone recordings (137s monologue-heavy, 148s conversation): the conversation labelled correctly turn-by-turn end-to-end; the monologue collapsed to the one speaker as it should. Not stress-tested on 3+ speakers or heavy crosstalk. Speaker labels are arbitrary indices (`SPEAKER_00` = whoever speaks first), not identified people.
- **Boundary artefacts are smoothed, not eliminated.** A short speaker run wedged between two runs of the same other speaker is flipped back (`MLX_DIARIZE_MIN_TURN`, default 1.0s), and sentence-final punctuation is pinned to the previous word's speaker. A genuine <1s backchannel ("mm-hm", "okay") can therefore be absorbed into the other speaker's turn.
- **Long audio is chunked; limits are memory, not a hard cap.** On 64 GB Apple Silicon: Parakeet's single forward pass OOMs past ~40 min, so files over `MLX_PARAKEET_CHUNK_S` (120s) are transcribed in overlapping chunks (verified: 40 min → ~22s). Sortformer's full-context pass runs up to `MLX_DIARIZE_FULL_CONTEXT_MAX_S` (900s; clean to 20 min, swap-thrash by 25, OOM by 40), then switches to Sortformer's streaming pass (bounded memory, slightly noisier speaker identity). Above `MLX_DIARIZE_MAX_S` (10800s / 3 h) diarization is skipped.
- **Degrades to a transcript, never truncates.** If diarization is skipped or raises, the Parakeet transcript comes back as one speaker with a `warning`. JSON + Markdown + Word (`.docx`) sidecars are written to the workspace regardless, so a transcript survives an OWUI chat timeout.
- **OWUI wall-clock.** ~1 min transcription per hour of audio, plus seconds-to-~1 min diarization; a 2 h file is ~3–4 min. `WHISPER_PROXY_TIMEOUT` and `AIOHTTP_CLIENT_TIMEOUT*` both cap at 30 min.
- **Apple-Silicon-only for speaker labels.** The Docker fallback (`portal/modules/media/tools/whisper_mcp.py`) is faster-whisper `large-v3-turbo` with **no diarization**; `transcribe_with_speakers` returns an error (pointing at `transcribe_audio`) when the host MLX server (:8924) is unreachable.
- **OWUI tool-call timeout for long files.** OWUI's MCP tool-call ceiling can fire before a long file finishes. Raise `AIOHTTP_CLIENT_TIMEOUT_TOOL_SERVER_DATA` (set to 1800 in `.env.example`) or use the direct endpoint on port `8924`.

## Why

Splitting transcription (Parakeet) from diarization (Sortformer) instead of using one joint model means a diarization failure costs only the speaker labels, never the transcript — the single-pass model this replaced (VibeVoice-ASR 9B) stopped early on long single-speaker stretches and lost both text and labels for the remainder. It is also ~20× faster (VibeVoice ran ~2–3.5× real-time; this runs a few seconds regardless of length). Word-level assignment keeps a speaker change on a word boundary, and the smoothing pass suppresses the sub-second flicker that word-granularity would otherwise introduce at turn edges. Still no `HF_TOKEN` gate — both models are ungated on `mlx-community`.

---

- **ID**: TASK-OWUI-AUDIO-DROP-001
- **Status**: OPEN UPSTREAM. `.env.example` raises the client timeout to 1800s. An OWUI-side tool ceiling can still drop the chat turn after the sidecars are written.

- **OWUI internal tool-call ceiling.** Some OWUI builds enforce a hard internal timeout on tool execution that `AIOHTTP_CLIENT_TIMEOUT_TOOL_SERVER_DATA` does not affect; `.env.example` sets that variable to 1800 but the OWUI-side ceiling can still fire. When it does, the model never sees the tool result — but the transcribe server has already written the JSON + Markdown + Word (`.docx`) sidecars to `~/AI_Output/generated/transcripts/`, so the transcript is not lost. For a file long enough to hit the ceiling, POST it straight to `http://localhost:8924/v1/audio/transcribe-with-speakers`.
- **WEBUI_SECRET_KEY rotation invalidates OAuth tokens.** If `.env` is regenerated and the secret key changes, all MCP OAuth tools need re-authentication. The variable is set in `.env.example` with a placeholder.
- **Microphone voice input depends on the ASR weights being fetched.** `.env.example` now sets `OWUI_AUDIO_STT_ENGINE=openai` so OWUI's mic and upload transcription go to the MLX transcribe server (:8924) instead of the in-container CPU faster-whisper "base". Both host audio services run with `HF_HUB_OFFLINE=1`, so `./launch.sh pull-asr-models` must run once (idempotent) before either can serve; until it has, `/health` reports `asr_available: false` and OWUI's STT call gets a `503` naming that command. OWUI itself keeps working — chat, uploads and the MCP transcription tools are unaffected.

## Why

The tool server timeout is only one knob in a two-sided timeout path: `.env.example` raises Portal's client timeout, but an OWUI-side hard ceiling can still drop a completed result. Rather than work around it with an out-of-band script, the transcribe server writes all three sidecars (JSON, Markdown, `.docx`) before it replies, so a dropped chat turn costs the conversational summary, never the transcript. Recording the three audio-UX constraints together keeps the known failure modes and their environment variables in one place for an operator diagnosing a dropped file.

---

- **ID**: TASK-WORKSPACE-001
- **Status**: OPEN. The shared workspace migration is incomplete: `mcp-documents` still writes `OUTPUT_DIR=/app/data/generated` while other MCPs use `WORKSPACE_DIR=/workspace`. `workspace-clean` now exists as a dry run with opt-in deletion, but retention is not scheduled. Voice input is wired to the MLX transcribe server (`OWUI_AUDIO_STT_ENGINE=openai` in `.env.example`), not left on the in-container engine.

- **Voice-input via microphone runs on Portal's ASR, not OWUI's local engine.** `OWUI_AUDIO_STT_ENGINE=openai` in `.env.example` (passed through by `deploy/portal-5/docker-compose.yml`) sends OWUI's mic and upload transcription to the MLX transcribe server on `host.docker.internal:8924/v1`, which replaces the in-container CPU faster-whisper "base". An empty value is not "off" — it selects that local engine. The ASR weights must be fetched once with `./launch.sh pull-asr-models` (the services run `HF_HUB_OFFLINE=1`); until then OWUI's STT call returns a `503` naming that command and everything else in OWUI keeps working. The global toggle is OWUI's only knob.
- **Existing MCPs not migrated to /workspace.** `mcp-documents` and `mcp-tts` in `deploy/portal-5/docker-compose.yml` write to `${AI_OUTPUT_DIR}` via `OUTPUT_DIR=/app/data/generated` (mounted flat), while newer MCPs (e.g. `mcp-whisper`) use `WORKSPACE_DIR=/workspace` with `/workspace/generated/<category>/` subpaths. Both layouts coexist; migration is opportunistic.
- **Permissions assume single-host deployment.** `launch.sh` and `scripts/lib/services.sh` apply `chmod -R 0775` to the workspace tree, which assumes operator-owned files and compatible Docker UIDs. Multi-tenant or hardened hosts need explicit UID mapping.
- **Retention is opt-in per category, not scheduled.** `config/workspace_retention.yaml` declares a per-category age (`<int><s|m|h|d|w>` or `never`); `./launch.sh workspace-clean` (cli `workspace clean`) lists stale `generated/<category>/` files as a dry run and only deletes with `--apply`. `uploads/` is never scanned, and nothing runs it on a schedule — `${AI_OUTPUT_DIR}` still grows between operator runs. Today only `generated/speech` (7d) opts in; every other category is `never`, and the legacy flat-root cleanup stays with `scripts/mlx-speech.py`.

## Why

The shared-workspace contract is the single path for user files, but the migration from flat `${AI_OUTPUT_DIR}` writes to the `/workspace/generated/<category>/` layout is still incomplete, so both layouts coexist and any code must handle both. `workspace-clean` now prunes eligible generated files on operator command, but there is no scheduler and most categories retain files indefinitely. Voice input is wired to Portal's own ASR rather than kept in-container: the MLX Parakeet server is the engine the transcription tools already use, so OWUI and the tools now share one engine and one model, and the only prerequisite is the one-time weight fetch. Permissive permissions are accepted because the deployment is single-host — each constraint is a deliberate, documented trade-off rather than an accident.

---

- **ID**: P5-CAD-B3D-SESSION-001
- **Status**: OPEN BY CHOICE — sessions are bound to the pipeline request by design.
- **Description**: The `cad_*` tools run against an in-container `build123d-mcp` engine, and the CAD session handle is the pipeline request id: one isolated CAD session per request. Live session state (shapes registered with `show()`, variables) does not persist across chat turns or requests; the engine caps concurrent sessions (`CAD_B3D_MAX_SESSIONS`, default 4, LRU eviction by the bridge) and expires idle ones (`CAD_B3D_IDLE_TIMEOUT_S`, default 900 s).
- **Impact**: A follow-up turn ("make the holes 5 mm") cannot `cad_execute` against the previous turn's live shape.
- **Mitigation**: Continuity is carried by the saved artifacts: every `cad_finalize` publishes the build123d script (`script_url`) and the STEP; the model re-sends the (edited) script to `cad_build`. `generate_part` is stateless by construction.

## Why

Binding sessions to requests keeps the stateless-pipeline rule (CLAUDE.md rule 4) and lets the bridge bound memory (`CAD_B3D_MEMORY_LIMIT_MB`) without a session registry the pipeline would have to own.

---

- **ID**: P5-CAD-BREP-KERNEL-GAP-001
- **Status**: OPEN BY CHOICE — explicit errors, no silent degradation.
- **Description**: `generate_part` renders the same JSON IR as `generate_scad` on the build123d BREP kernel, with SCAD-parity gates (volume, genus, bbox on the corpus). Two feature sets are not expressible and return `error_category: "kernel_gap"` pointing the model at `cad_build`: (1) Tier-B `linear_extrude`/`rotate_extrude` escape-hatch nodes (the IR has no 2D primitives, so the SCAD form is degenerate too); (2) a base carrying both `fillets` and `chamfers` (the second operation would select the first one's blended edges). `generate_scad` is unaffected.
- **Vocabulary note**: polygon prisms, stepped/revolved bodies and L-brackets are now
  first-class bases (`prism`, `revolve`, `angle`) and are NOT gaps; they accept holes only.
  Gears, T/U shapes, multi-body assemblies, lofts, and features inside a shelled box still
  need `cad_build`.
- **Also**: the SCAD fillet envelope always rounds a box's vertical edges whatever `edges` says; the BREP backend matches that for fillets only. OCC's STL tessellation of an all-edges-filleted box can leave a few zero-area sliver triangles, so a strict watertight mesh check may flag it although the BREP solid is valid.
- **Mitigation**: write such parts with `cad_build`, or use `generate_scad`.

## Why

Failing loudly at emit time keeps the model's correction loop honest: a silent approximation would pass validation while building the wrong part, and the structured `kernel_gap` category tells the model exactly which tool to switch to instead of guessing.

---

- **Status**: OPEN BY CHOICE. Variance on the fixed CC-01 task is the signal.

- **ID**: P5-BENCH-001
- **Description**: The CC-01 Asteroids challenge is the creative-coding benchmark wired across the `bench-` workspaces in `config/portal.yaml`, one identical task per model (ship rotation, thrust, bullet fire, asteroid split, level advance). The bench persona catalog (`config/personas/`) shares a single `prompt_template`, and `live/benchmarks/bench/prompts.py` documents that CC-01 deliberately uses the coding category so cross-bench numbers stay comparable even though creative coding is not every model's strength. Score variance on the fixed task is therefore the benchmark's purpose: it reflects model capability, not a test harness defect.
- **Operator action**: Use bench scores as model-selection signal. A low CC-01 score against a reasoning-heavy model is expected, not a defect; a model that cannot clear a basic creative-coding bar should not be promoted into HTML-generation routing.

## Why

Benchmark workspaces exist to isolate model capability from routing and harness noise, so the corpus and prompt must be held fixed across every candidate. If each bench persona carried its own system prompt, score deltas would be unreadable as model signal. Keeping one shared template and one task makes the output comparable, and the documented category assignment prevents a low score from being misread as a regression.

---

## BOTSV2 notables recall: 1 of 15 pre-fix (2026-11-18), 3 of 15 at top-50 after the merged fixes (2026-11-19)

- **ID**: P5-HUNT-BOTSV2-001
- **Status**: OPEN. The merged sampler fixes are in tree. The remaining causes are still in code: `peer_rare` weight 0 in `portal/modules/security/core/hunt/notables/merge.py` and `MISFIT_MAX_SHARE` in `portal/modules/security/core/hunt/notables/misfit.py`. The 1-of-15 and 3-of-15 figures are the 2026-11-18/19 receipts, not a current recall. A current number needs a live botsv2 notables run. Per-lane notes stay in `docs/hunt/OPEN_PROBLEM_INDEX.md`.
- **Diagnosis (2026-11-18 run)**: A full botsv2 notables run located 1 of 15 scenario steps at top-100. `docs/hunt/BOTSV2_DIAGNOSIS.md` holds the run, the per-artefact trace and the loss categories. The dominant cause is upstream of ranking: the behaviour stage reads a 306,466-event slice of a 266,560,601-event index, and 21 of the 24 admitted artefacts have no event in that slice. `wineventlog:security` was carded `understood` with no roles, so the source that carries most of those artefacts was skipped `no_roles`. `peer_rare`'s host-share measure ranks the one keyed attack IP below its cut, and its measured merge weight 0 would append it after the ranked head regardless. `MISFIT_MAX_SHARE` drops a whole source that carries one artefact.
- **Fixed (2026-11-18)**: `parse_kv` now reads the line-start `Label: value` detail body that rendered Windows Security events carry (11 → 27–32 fields, which unlocks `Account Name`, `SAM Account Name`, `New Process Name`, `Source Network Address`), verified as a no-op on 262,024 real kyoushi, santos and russell KV lines. `read_windows` gained `sub_windows`, and the behaviour stage reads the newest share of each half-window at the same budget, so reads are no longer confined to each window's tail; cards and alerts keep the default, so source understanding did not move for any family.
- **Merged (2026-11-19, hunt-open-kimi)**: temporal bursts inside a behaviour became first-class `deviation` evidence — a DuckDB join finds each behaviour's largest four-hour bucket, `log1p(peak)` is z-scored within its source, and at most two admitted behaviour bursts compete inside the existing source-burst allocation (allowance 2 selected by LOFO on kyoushi/santos/russell, botsv2 excluded; measured generator weights unchanged). Live receipt `b947b840a`: botsv2 0→2 of 15 steps at top-50, scenario coverage 2 of 4; kyoushi 12 of 12, santos 14, russell 15 at 50.
- **Merged (2026-11-19, hunt-open-astra)**: carded reads select rows by sourcetype ownership — discovery records inverted source ownership before per-card truncation, so a shared source name can no longer fill another type's read slice (on the 2026-11-18 runs, 19 of 104 botsv2 sourcetypes had first-eight sources overlapping another type, and the rank-one threat card's raw read held 4,530 distinct lines against a claimed 2 events); single-timestamp sources get one window at their observed time, and sources that fit are read whole within their existing allocation. Live receipt `080f89314`: botsv2 2→3 of 15 steps at top-50, scenario coverage 2 of 4; kyoushi 12 of 12, santos 14 of 21, russell 15 of 22 at 50.
- **Remaining**: the sampling floor (2–12-event artefacts in multi-million-event sources), the `peer_rare` rarity signal and its measured `DEFAULT_WEIGHTS["peer_rare"]=0`, and `MISFIT_MAX_SHARE` are unchanged by the merged fixes; each is an operator decision recorded in the diagnosis. `stream:smtp` keys nothing — its only roles are `from`/`to` — so the quiet email-borne artefacts have no keyable source.
- **Scope of the numbers**: 1 of 15 is the dated 2026-11-18 pre-fix measurement; the 2026-11-19 figures are the merged lanes' live four-family receipts, each measuring its own run, not a current-state claim. The next live run is the measurement for any further change; `docs/hunt/OPEN_PROBLEM_INDEX.md` carries the per-lane state.

## Why

A hunt that reads one slice of a 266M-event index and reports its ranking as the recall result measures the sampler, not the detector. Recording the loss categories separately — never read, read but not keyed, keyed but not kept, kept but ranked below the cut — is what let the sampler, generator and attribution fixes land without tuning anything to botsv2, and what keeps the operator-owned causes visible instead of being quietly absorbed into a threshold.

---

### Bully discovery scored its own answer key; blind, it rarely finds cross-source cousins (NARROWED)

- **ID**: BULLY-DISCOVERY-TRUTH-LEAK-001
- **Status**: OPEN (narrowed 2026-10-08). The leak is fixed, the value-less corpus is fixed, the
  source-dominated composite weighting is fixed (cousin-v2, B1; unit-mass cousin-v3, F1), and the thresholds are re-fit
  to the adopted space (B1.4). Still open: the retrieval axes surface a truth-related candidate
  for only 430/988 probes (410/988 re-measured 2026-12-07 at k=8 on main).
- **Measured 2026-12-07 — coverage is not the bottleneck, ranking is**: widening discovery
  retrieval to k=32 (lane gen-limitations-portal-5-f5c4f5b0, not landed) raised coverage
  410 → 560/988 but lowered correct discoveries in nearly every arm (base 136 → 124,
  values_fallback_base 189 → 169, adopted F1 unit 216 → 215; live EG2 embedder, specimen
  corpus v3; receipts `~/AI_Output/review/experiments/bully_discovery_k{8,32}/b1_summary.json`).
  The next lever is how the engine ranks a candidate set that already holds the truth.
- **Leak**: `independent_truth_related` judges a discovery correct when probe and reference share
  a `data.yml` ATT&CK technique or a scenario family. Both of those labels sat in the probe's
  `engine_view.telemetry_view` (`attack_mappings`, `context_topology.family`, which is
  `attack:<technique>` on 672 of 988 probes), and the engine read them through its ATT&CK and
  family retrieval axes and its `attack` distance channel. The module docstring said the engine
  "never touches" them. `discovery_bench.probe_signature` now strips both before the engine
  sees the probe.
- **Effect on reported numbers**: on SPECIMEN_CORPUS_V2, every discovery precision before
  2026-10-08 is inflated: 0.72 with the leak, about 4–6% related across all 988 probes once
  blind (chance is about 1%). The leak also reversed the EG2 embedder comparison. Leaky: Qwen3
  33/46 vs EG2 26/46 (p=0.039). Blind: Qwen3 43/988 vs EG2 63/988 (paired 17 vs 37, p=0.009).
- **Weighting (fixed 2026-10-08, B1)**: the composite gave `telemetry` (0.20) + `context` (0.10)
  as much pull as `behavior` (0.30), so a same-log-source record beat a cross-source cousin that
  shared the behavior — 965–981 of 988 chosen references were same-source, cross-source
  discovery 1/988. cousin-v2 moves the mass to `behavior` (0.40) + `semantic` (0.40)
  (`telemetry`/`context` 0.10 each) and computes the behavior channel on
  `artifacts.behavior_values` value terms (Jaccard) with an action-sequence fallback for
  signatures that predate the values capture. Measured on the same 988 probes over the same
  seeded EG2 projection (`reports/bully_b1/20261008T195439Z`, paired exact McNemar vs v1):
  related 154 -> 241 (p<1e-4), cross-source related 1 -> 16 (p=6e-5). Corrected 2026-10-09
  (review F1, `reports/bully_b1/20261009T010139Z`): the v2 proportions summed to 1.15, not 1.00,
  so `confidence` could exceed 1 and the 0.6 classification gate was loosened; v2's
  "0 ANOMALOUS" rested on that. cousin-v3 divides v2 by its total — identical ranking (related
  240 vs 241, cross-source 16 vs 16, paired p=1.0); the 90 chosen pairs with semantic and attack
  both absent (present mass 0.52) now abstain as ANOMALOUS, and 89 of them were not
  truth-related. Twins
  (identical evidence under two labels: identical event streams or identical value sets) are
  reported separately, 97 of the 241; a hand-checked sample of the cross-source hits is genuine
  (gacutil IIS dll install, appcmd log-disable, netsh firewall allow, WMI account manipulation,
  certutil -backupdb — each seen through two log sources). The five SA2 fixture tests asserting
  a cross-class discovery run unmarked since this change; the sixth (`test_all_p74_style_controls`)
  stays strict-xfail on the identity control's frozen `same_max_distance` scale, not on
  discovery (B1.4 re-derives it).
- **Instrumentation (B1.1)**: per probe, the chosen reference's channel decomposition vs the best
  truth-related candidate's (`reports/bully_b1/20261008T195439Z/b1_instrumentation.json`):
  154 chosen truth-related, 276 probes retrieved a truth-related candidate but outranked it
  (best-truth rank 1–6 for 237 of them), 558 never retrieved one — retrieval-axis coverage, not
  grading, is now the binding constraint. Cross-class truth candidates in the candidate set have
  near-identical semantic distance to the chosen same-source records (0.069 vs 0.061) while the
  action-sequence channel differs hugely (0.849 vs 0.249) — the values channel is what carries
  them.
- **Data limit (fixed 2026-10-08)**: SPECIMEN_CORPUS_V2 kept no field values (`observed_fields`
  only) and only the first 32 events of each dataset. `bully.behavior_values` now extracts the
  behavior-bearing values (process lineage, command lines, files, registry, services, syscalls,
  URIs, identity events), masking ids, hashes, IPs, generated names and lab host names, and every
  adapter emits them as `artifacts.behavior_values`, which leads `semantic_query` as `content:`.
  `scripts/build_specimen_corpus_v3.py` rebuilt the corpus (SPECIMEN_CORPUS_V3) from the source
  datasets without a SIEM query. Blind, related references over 988 probes went from
  43/66/99 (Qwen3/EG2/TF-IDF, V2) to 139/154/148 (paired gain p≈0 for every arm); masking lab
  identity changes none of it (p≥0.29), and 10–22 hits per arm are evidence twins (one log
  published under two techniques). A hand-checked sample of the rest is genuinely related
  (plink tunnels, gdrive exfiltration across OSes, sudo GTFOBins, `[adsisearcher]` ≈ `Get-ADGroup`).
- **Thresholds (re-fit 2026-10-08, B1.4; rescaled 2026-10-09, F1)**: `same_max_distance` 0.05 -> 0.063
  (v2 scale) -> 0.055 under cousin-v3's unit-mass weights (composites scale by 1/1.15; measured
  identity max 0.0621 -> 0.0540; `bully-cousin-thresholds-v3`) — under v2 weights
  the true self-pair composite carries the truth-strip's context asymmetry (~0.033; the probe's
  `family` is stripped, the indexed record keeps it) and measured 0.0387 median / 0.0621 max
  over 100 real probes, so the frozen 0.05 failed 2/100 identity checks. On the same 988 probes
  the raise leaves ranking untouched (241 related) and moves 4 chosen pairs into the SAME band
  (DISCOVERY -> REGRESSION). The reference constants in `embedding_spaces` are re-measured on
  EG2+V3 (self 0 / near 0.1336 / far 0.1630); the upward-only clamp stays — EG2+V3 sits above
  the retired harrier constants on every band, so the clamp never binds for the primary space
  and remains the anti-tuning guard for tighter future spaces
  (`reports/bully_b1/20261008T195439Z/THRESHOLDS_B1_4.md`).
- **Thresholds T1 check (2026-10-08, TASK_BULLY_V3_THRESHOLD_VALIDATION_V1)**: `same_max_distance`
  stays 0.055 (`bully-cousin-thresholds-v3`). With `family` removed from both sides, the self-pair
  composite is max 0.0250 (p95 0.0142), and 0.026 would be the right band in isolation. But the blind
  path (`probe_signature`) keeps the truth-strip asymmetry, so 68/100 blind self-pairs compose above
  0.026 and fail the identity control. Lowering the band is valid only after the blind path is
  symmetric. Evidence: the summary and the one-off runner that produced it are in git history at
  commit `ff254ebc9` (raw run output left the tree with `b1e62a511`, 2026-10-20).
  SAME-band precision is ~26% at every cut-off; 43 of the 45 not-related SAME pairs at 0.026 are
  evidence twins, so the false-SAME rate is label noise, not the threshold.
- **Still open**: 558/988 probes retrieve no truth-related candidate at all (the semantic axis's
  k=8 pool and the family axis, which is dead for probes because the probe's family is stripped
  to its source-class fallback, cap cross-source reach).
## Why

A scorer that shares its inputs with the thing it scores stops measuring the engine and measures
the overlap. Here the embedder's job became string-matching the answer key, which is why the
leaky numbers looked strong and why they picked the wrong embedder. Recording the blind numbers
and pinning the cross-class tests as strict-xfail keeps the real gap visible until a corpus with
field values gives the engine actual behavior to compare.

This limitation applies to the retained offline discovery and evaluation paths. The autonomous hunt CLI and orchestrator have been retired.

---

### VL Retrieval Server (:8942) — Serial Inference Queue

- **ID**: P5-VL-RETR-001
- **Status**: OPEN BY CHOICE — model calls remain serialized by design, so concurrent reranks wait for the single MLX worker.
- **Description**: `scripts/vl-retrieval-server.py` serialises every model call behind one `asyncio.Lock`. Measured (`reports/runtime/HARDENING_V2_P4_MEASUREMENTS.md`, O2): N concurrent `kb_search` reranks form a strict FIFO queue — wall time ≈ N × single-call latency (N=2 → 17 s, N=3 → 28 s, N=5 → 46 s) — and **every request returns HTTP 200**, nothing is dropped. That queueing is intended: MLX/Metal cannot encode command buffers concurrently, so throughput is bounded by the one GPU stream regardless.
- **RESOLVED (liveness half)**: the original defect was that the forward pass ran *inline on the event-loop thread*, so `mx.eval` held the GIL and `/health` / `/ready` blocked for the full length of a rerank (8–27 s, `ReadTimeout` at N=5) — a short-timeout launchd probe could false-negative and restart the server mid-rerank. Every MLX touch now runs on a **single persistent worker thread** (`_mx_pool`, `max_workers=1`, via `_run_mx`). The precedent that banned `run_in_executor` here was a *multi-worker* pool; one worker preserves the exact serialisation the inline path had while freeing the loop. Soak-verified: 49 requests over 330 s of mixed sequential + concurrent load, **0 failures, no Metal crash**, and `/health` p95 **4 ms** (was 8–27 s). `VL_MX_EXECUTOR=0` reverts to the inline path.
- **Remaining**: concurrent callers still wait their turn — that is a GPU-throughput bound, not a bug. `/health` and `/stats` expose an `inflight` gauge so an operator can see queue depth. The service is launchd-supervised (`com.portal5.vl-retrieval`), which O1's `VL_MAX_REQUESTS` self-exit depends on.

## Why

The VL retrieval path trades concurrency for MPS stability — one lock, one GPU stream. That is the right call for a local single-user platform where a Metal crash takes down the whole server. What was *not* acceptable was letting that serialisation also freeze the liveness endpoints, because it made the supervisor unable to distinguish "busy" from "hung". Pinning all MLX work to one dedicated thread keeps the stability property and gives the supervisor an honest answer.

---

### Compliance council — the seat F2 numbers are prompt-sensitive

- **ID**: P5-CMPL-PROMPT-001
- **Status**: OPEN — needs a live re-measure; single-prompt F2 values remain unsuitable
  for close seat comparisons, and the historical Y23 sweep does not cover the current
  roster. Mistral was replaced by DeepSeek-R1 on 2026-09-26.
- **Description**: Y23 re-ran the 30-case judgment probe across four
  semantically-equivalent wordings of the seat system prompt for the D0-M
  roster. Two of those historical seats move more than their seat gaps:
  `mistral-small3.2:24b` **0.641–0.802** (range 0.162), `granite4.1:30b`
  **0.833–0.919** (range 0.086), `hf.co/unsloth/Qwen3.8-27B` **0.952 flat**
  (range 0.000). Threshold for calling a number a prompt artifact is 0.05, so
  the verdict is **PROMPT_ARTIFACT**.
- **What this invalidates**: close comparisons based on one prompt's F2. The
  12-seat sweep that produced the roster (Y29) was run on one wording, and
  Mistral's shipped-prompt 0.802 is its BEST case, not a stable value. A
  candidate rejected at, say, 0.78 against a seat at 0.80 was not distinguished
  by that comparison. This is why the F2 leg of the phi4 4th-seat decision was
  withdrawn (`coding_task/v9_compliance/Y25_ISSUE_AND_REMAINING.md`); that
  decision now rests only on throughput and quorum arithmetic, which do not move
  with wording.
- **What it does NOT establish**: current seat orderability. No paraphrase
  reordered the three historical seats; their ranges were separated by only
  0.031–0.033 between adjacent seats. Mistral has since been replaced by
  DeepSeek-R1, which the old sweep did not measure.
- **How to report an F2 from this probe**: with its range attached, never bare.
- **Guard**: `scripts/compliance_y23_aggregate.py` recomputes the range from
  saved debug transcripts in seconds (no model calls) and refuses to report
  ranges or a verdict unless all four paraphrases cover every current council
  seat. `verify_compliance_v6_closeout.py` reports Y23 as PENDING until the
  complete sweep receipt exists, then carries its range and verdict.
- **Bearing on the fix Y21 made**: the same sweep measured the added
  OUTDATED_LANGUAGE trigger as a fifth, non-paraphrase arm — Qwen3.8 0.952 →
  **1.000**, mistral 0.802 → **0.904** (above its entire wording range),
  granite 0.919 → **0.930** (marginal, inside noise). The trigger earns its
  place on two of three seats on measured evidence rather than assumption.

## Why

An absolute threshold is the wrong shape for this job and is shipped anyway, because every scale-free alternative measured worse on the actual corpus. The honest position is that τ is a fitted constant with a known invalidation mode, guarded by a unit test that encodes the boundary and a documented manual eval that has to be re-run when its inputs move.

---

---

### Compliance V6 — the machinery is built and unit-verified; the measurement gates are pending a live run

- **ID**: V6-COMPLIANCE-MEASUREMENT-PENDING
- **Status**: OPEN. `TASK_COMPLIANCE_REASONING_V6` landed the full architecture
  — typed policy graph, organization graph, vocabulary bridge, the no-model
  gate, the sealed listwise council with exception override, the six
  operations, the planner, live `compliance_analyze`, the docling+BM25
  substrate — with 60+ new unit/acceptance tests and the code-verifiable
  closeout checks green (`scripts/verify_compliance_v6_closeout.py`:
  17 PASS / 0 FAIL / 13 PENDING).
- **What is not yet measured**: the 13 PENDING checks are the ones that need a
  live model roster and cannot run in CI —
  - **Y20/Y21** F2 per finding type + a fresh stratified 40-row adjudication
    against source docs to the false-gap ≤ 10% / zero-false-supported ceiling;
  - **Y22** the six-arm ablation (full / no-typing / no-org-graph / no-bridge /
    no-reference-traversal / single-seat) F2-delta table;
  - **Y23** the judge-prompt paraphrase F2 range;
  - **Y24/Y27/Y28/Y29** the D0-M per-seat qualification — F2, abstention
    honesty, JSON validity, citation-violation rate, context headroom at real
    packet size, thinking-mode control, `ctx_validated` preflight — and the
    roster decision;
  - **Y25** the `prose-cip-07` rank-1 confirmation after a live re-ingest on
    the new docling+BM25 compliance composition;
  - **Y12/Y13/Y16** the Q05 / Q09 / Q12 live-route acceptance variants.
- **Why it is not simply done**: each needs an uninterrupted GPU-bound sweep
  and the operator's private ACME corpus; the D0 judgment probe
  (`tests/compliance_probe/judgment_probe_v6.jsonl`, 30 cases, committed before
  any model pull) and `bench_judgment_probe_v6.py` are the instrument, and the
  fidelity harness (`scripts/compliance_graph_fidelity.py`) already passes Y19
  (policy clean 0.86 > δ0.10 0.81; org 0.93 > 0.88). The prior art warns a
  24–30B local seat may not carry the judgment step at acceptable recall — that
  is exactly what the pending sweep decides, and if it falls short the finding
  is reported with numbers, not absorbed.

## Why

The architecture is the part that is hard to get right and it is done and
guarded; the measurement is the part that is slow, not uncertain. Splitting
them lets the code land and be reviewed now while the sweep runs, rather than
holding a correct build hostage to a multi-hour eval.

---

### OSCAL Assessment Results lack a resolvable Assessment Plan

- **ID**: P5-COMP-OSCAL-AP-001
- **Status**: RESOLVED — the exporter now resolves ``import-ap`` to a persisted Assessment Plan tied to a real System Security Plan, and exports the plan with its results.
- **Description**: `portal/modules/compliance/core/oscal_export.py:75-104` sets `import-ap.href` to a Portal assessment/run URN. `Repository.assessment_records` (`portal/modules/compliance/core/repository.py:963-982`) returns only each result and its timestamp; `analysis_runs.request_json` (`portal/modules/compliance/core/repository.py:991-1015`) stores the assessment request, with no AP or SSP reference. The [OSCAL 1.2.3 Assessment Results schema](https://github.com/usnistgov/OSCAL/releases/download/v1.2.3/oscal_assessment-results_schema.json) requires `import-ap`; the [Assessment Plan schema](https://github.com/usnistgov/OSCAL/releases/download/v1.2.3/oscal_assessment-plan_schema.json) requires `import-ssp`, whose [href must resolve to the SSP](https://pages.nist.gov/OSCAL-Reference/models/v1.2.3/assessment-plan/json-reference/) for the system being assessed. Run scope and requirement IDs alone do not provide that SSP. Emitting an invented plan or SSP would misrepresent the assessment.
- **Impact**: Assessment Results JSON can pass the structural schema while its `import-ap.href` fails to resolve to a real Assessment Plan.
- **Mitigation**: Persist or import a real Assessment Plan tied to a real SSP, then export the plan with its results and verify both references against the OSCAL v1.2.3 schemas and the actual documents.
- **Resolution**: Persisted an Assessment Plan tied to a real SSP in the compliance repository (:func:`Repository.record_assessment_plan` / :meth:`Repository.get_assessment_plan_for_run`, new ``assessment_plans`` table and ``analysis_runs.assessment_plan_id`` link), added an OSCAL assessment-plan export (:func:`oscal_export.assessment_plan`) whose ``import-ssp.href`` names the real SSP, and wired ``import-ap.href`` in :func:`oscal_export.assessment_results` to the plan the run was produced under via :mod:`portal.modules.compliance.tools.compliance_mcp`. Neither the plan nor the SSP is invented: ``ssp_href`` is the operator's own system security plan reference, recorded at runtime. The live receipt (end-to-end export against a real plan and SSP, verified against the OSCAL v1.2.3 schemas) is the orchestrator's live proof.

## Why

OSCAL defines Assessment Results in the context of an Assessment Plan, and the Assessment Plan imports the system security plan. The current canonical store persists assessment records and run requests but has no source for either linked document. A resolvable link therefore needs real assessment and system data before the export can claim to be complete.

### QAT pipeline trace lookup returned no serving receipt

- **ID**: P5-QAT-TRACE-001
- **Status**: OPEN for code-owned compliance turns. The 2026-12-10 `lc-oscal-export` empty `backend` and the `compliance_ask` observation were one path.
- **Description**: `_maybe_dispatch_compliance_judgment` takes every `auto-compliance` request whose `tool_choice` is missing or `auto` and that has no `portal_bite_tools`, unless the current user turn names a roster tool (`_explicit_roster_tools` in `portal/platform/inference/router/handlers.py`). The OSCAL prompt names no CIP Part, so it does not classify; when it also does not name a roster tool, `_dispatch_code_owned_compliance_conversation` dispatches `compliance_ask` and returns before `_select_streaming_backend` and `trace_note(backend=..., model=...)`. The trace can hold `tool.completed` for `compliance_ask` with an empty model. `_unverified_model_failure` in `live/qat/runner.py` treats that empty model the same as a missing trace (`missing pipeline trace or served_model`). A user turn that names a roster tool skips this dispatch and uses the normal tool loop, which records backend and model. Code-owned judgment and conversation turns that do not name a roster tool still omit the serving model, and the QAT string still does not say whether `/v1/trace` missed the row or returned a row with an empty model. A Part question such as "What does CIP-007-6 R2 Part 2.1 require?" does not name a roster tool, and `_named_part_addresses` returns that Part, so stream and non-stream both still dispatch `compliance_ask` after an intent classifier. That classifier is its own non-stream engine call (`tools: []`, `tool_choice: none`, `portal_no_tools`) and is what logs `Non-stream routing` plus `Tool offer: ... count=0`. The count=0 line was added with `log_tools_sent` in `e59100217`; the classifier call is the same at `02c69ad22`. It is not the user-facing tool offer. `compliance_ask` is the later `tool.requested` trace span. The user-facing route header is `compliance-reading` or `compliance-judgment`.
- **Impact**: QAT can show a completed `compliance_ask` span while `backend` is empty whenever the code-owned path handles the turn.
- **Mitigation**: Explicit roster-tool requests take the normal tool loop. For a remaining code-owned turn, read `/v1/trace/<correlation_id>` and check whether `model` is empty rather than treating the QAT string as proof the lookup missed.

## Why

The code-owned compliance answer is produced without selecting a backend, so the trace has a tool span and no serving model. QAT's check collapses those two shapes into one sentence. An explicitly named roster tool no longer takes that path; other code-owned turns still do. The classifier hop on a Part question logs a zero tool offer because that hop is deliberately toolless; the grounded `compliance_ask` dispatch is the span after it.

### Landing case addresses a retired reading-bounded model

- **ID**: P5-QAT-READING-BOUNDED-001
- **Status**: RESOLVED — `lc-compliance-reading-bounded` retargeted to `auto-compliance::reading` (`qat_landing_cases.yaml` line 82). The variant was removed when the bounded prompt became the default `auto-compliance::reading` seat (`cc241a0f6`); the landing case was updated on the same pass.
- **Description**: `config/qat_landing_cases.yaml` set `model_slug: auto-compliance::reading-bounded`. `config/portal.yaml` exposes only the `reading` variant under `auto-compliance`. `emit_owui_presets` in `portal/platform/inference/sync_config.py` writes an Open WebUI preset for an exposed workspace or variant, so `imports/openwebui/workspaces/` has `auto-compliance` and `auto-compliance::reading` and no bounded id. Open WebUI answers the model lookup with HTTP 400 Model not found before the pipeline runs. `_resolve_workspace_variant` in `portal/platform/inference/router/preinject.py` treats an unknown variant as a silent no-op, so a request that reached the pipeline would be served as base `auto-compliance` (the code-owned `compliance_ask` seat), not the reading seat's index-then-read tool loop. Restoring the variant would put back a retired A/B prompt.
- **Impact**: Was blocking `lc-compliance-reading-bounded` from starting.
- **Resolution**: Retargeted the landing case to `auto-compliance::reading`. The case now exercises the reading seat's index-then-read path as intended.

## Why

The bounded arm was promoted into the reading seat and its preset was removed with it. Open WebUI's model list is that preset list, so the old slug is rejected before any pipeline route runs. The pipeline's unknown-variant fallback is a different workspace, so making the slug resolve to the base would not run the case the landing file describes.

### Image / Video Generation Run Outside Docker (MLX, host layer)

- **Status**: OPEN BY CHOICE — generation requires host-native MLX services and manual installation on Apple Silicon.
- **Description**: Image generation (MFLUX MCP, :8933) and video generation (video-mlx MCP, :8935) run host-native on the Apple Silicon MLX layer, not in Docker — a container cannot reach the Metal GPU. `_launch_install_mflux` / `_launch_install_video_mlx` in `scripts/lib/services.sh` set them up as launchd services (Apple Silicon only; no CPU/CUDA fallback). This replaced a ComfyUI-based path removed in TASK_IMAGE_VIDEO_OVERHAUL_V1 — Metal has no FP8, so ComfyUI's standard quantized checkpoints never ran here.
- **Impact**: Manual engine setup is required on a fresh box outside `./launch.sh up` — `./launch.sh install-mflux` for image and `install-video-mlx` for video; module enablement lives in `config/portal.yaml` (`portal config show`, wiki `portal config show`). Video stays heavy, thermally punishing, preview-grade, ~4–6 s practical ceiling — the 2026-11-19 media trace measured the video worker at ~9 GB peak with system free memory ≥52%.
- **Mitigation**: `./launch.sh install-mflux` / `install-video-mlx` handle setup on Apple Silicon.

## Why

The MLX generation servers sit alongside the other host-native MLX runtimes (speech, transcription, and the VL reranker) rather than in the compose lifecycle, because the Metal path is the only one that works and is substantially faster. Video is footprint-first — a separate engine install plus its own module toggle — so turning it off is a one-command toggle, not a rebuild.

---

### phi4-reasoning:plus crashes Ollama's llama-server on this host — CONFIRMED NOT a corrupted download

- **ID**: P5-MODEL-PHI4REASONING-001
- **Status**: OPEN exclusion. `config/backends.yaml` still omits `phi4-reasoning:plus-ctx32k` from the reasoning group. Whether the abort still reproduces on the current Ollama build needs a live run of that excluded tag.
- **Description**: `phi4-reasoning:plus` crashes Ollama's llama-server on this host — the runtime reports `llama-server process has terminated: signal: abort trap` on direct generation. `config/backends.yaml` records the confirmed exclusion: the `reasoning` group deliberately omits `phi4-reasoning:plus-ctx32k` with a comment saying the model crashes Ollama's llama-server on load and must not be made reachable from any production workspace until resolved upstream. This is a local Ollama/model-file incompatibility (llama.cpp device-memory-fitting at load on the Apple Silicon Metal backend), not a routing or pipeline bug.
- **Root cause confirmed**: a full `ollama rm` plus re-pull of the base model and rebuild of the ctx-tagged variants reproduced the identical abort — not a corrupted download.
- **Impact**: The `phi4stemanalyst` persona was re-identified generically: `config/personas/phi4stemanalyst.yaml` has no `model_pin` and documents the crash, serving `auto-reasoning`'s pool default (`DeepSeek-R1-0528-Qwen3-8B`) instead of Phi-4-reasoning-plus.
- **Do not add** `phi4-reasoning:plus` or `phi4-reasoning:plus-ctx32k` to a reachable backend group without first resolving this crash. Re-pulling alone will NOT fix it — already tried and reproduced.
- **Mitigation options not yet tried**: upgrade/downgrade Ollama to a different llama.cpp vendor commit and retest; try a different quantization/source GGUF; file upstream against Ollama/llama.cpp with the log excerpt.

## Why

A model that aborts during load is indistinguishable from a corrupted download without the reproduction, so the re-pull experiment was necessary to prove it is a real incompatibility between this GGUF and the installed llama-server build. Recording the confirmed crash and the persona's generic re-identification keeps the persona honest about what it serves and prevents anyone from "fixing" the model by re-adding it to the reachable catalog.

---

## Models Out of M4 Pro 64 GB Budget

The following models were evaluated and explicitly **refused** from the Portal 5 catalog. They exceed the M4 Pro 64 GB unified memory ceiling at the lowest quality-preserving quantization. Do not re-propose without a cluster scaling plan (ROADMAP Stage 3 vLLM node). The refuse list is preserved in `coding_task/TASK_MODEL_REFRESH_V7.md`, and the newer April-2026 exclusions are recorded in `coding_task/TASK_MODEL_REFRESH_V8.md`.

**Guardrail**: before recommending any MoE model with total params over 100B on a 64 GB M4 Pro budget, compute the 4-bit weight footprint; if it exceeds 50 GB, refuse and reference this section. Mac Studio 128 GB+ is the path for these models.

| Model | 4-bit MLX resident | Why refused |
|-------|--------------------|-------------|
| `mlx-community/MiniMax-M2-4bit` | ~129 GB | 230B-A10B MoE. 4-bit weight footprint alone exceeds 64 GB before any KV cache. |
| `mlx-community/MiniMax-M2.5-4bit` (and Uncensored variant) | ~129 GB | Same architecture as M2. |
| `mlx-community/MiniMax-M2.7-4bit-mxfp4` | ~129 GB | mxfp4 does not reduce the dense-weight component substantially. |
| `thetom-ai/MiniMax-M2.7-ConfigI-MLX` (mixed-precision) | ~87 GB | Aggressive Config-I 2-bit on expert MLPs, still over 64 GB. |
| `mlx-community/DeepSeek-V4-Flash` (community 4-bit) | ~142 GB | 284B-A13B MoE FP4+FP8 base. |
| `mlx-community/DeepSeek-V4-Pro` (community 4-bit) | ~800 GB | 1.6T total params. |
| `mlx-community/Kimi-K2-Instruct-0905-mlx-4bit` (Instruct + Thinking) | ~578 GB | 1T total MoE, 32B active. |
| `mlx-community/Kimi-K2-Instruct-0905-mlx-DQ3_K_M` | ~450 GB | Mixed 3-4 bit still over budget. |
| GLM-5 (Z.AI flagship) | 192+ GB at 4-bit | 744B params; not yet in MLX. |
| `huihui-ai/Huihui-GLM-5.1-abliterated` (754B) | 377+ GB at 4-bit | Same bucket as GLM-5 — abliterated variant, total params far exceed 64 GB. |

**P5-MODEL-64GB principle**: MoE active-parameter count governs decode *speed*, but total parameters govern *whether it fits* — 64 GB gates on total, not active. The April-2026 headline releases (DeepSeek-V4-Flash 284B/13B active, Kimi-K2.6 1T/32B active) are verified real but excluded on this basis. They become relevant only at the cluster Stage-3 / Mac-Studio tier on the roadmap.

The same ceiling covers the V8 deferrals (`sjakek/Nex-N2-Pro`, full `DeepSeek-R1-0528`, `Harness-1`) and `AtomicChat/Ling-3.0-flash-GGUF`. None of those names is a workspace `model_hint` in `config/portal.yaml` or a routed id in `config/backends.yaml`. The 8B distill of DeepSeek-R1-0528 is the seated variant. Ling additionally needed a TurboQuant llama.cpp build that is not in this repo.

## Why

Large-MoE marketing focuses on the small active-parameter count, which predicts decode speed but not residency, so the refusal record is written to short-circuit future re-proposals: the footprint figures are captured at decision time, and the 100B/50 GB guardrail turns the reasoning into a mechanical pre-check. Because these models are MLX-tier artifacts and never entered `config/backends.yaml`, the audit trail lives in the refresh task docs rather than the serving config. Total parameters decide whether a model fits this 64 GB host. Keeping the refused names next to the catalog stops a later refresh from treating absence as an oversight.

## Audit 2026-12-06

Removed entries. The surviving body is the open set. Evidence is a HEAD path or a commit already named by the old entry.

| ID | Verdict | Evidence |
|---|---|---|
| P5-VL-RETR-002 | duplicate | Same gate as T2-RAG-TAU-001. Shipped default is 0.88 in `portal/platform/retrieval/fusion.py`. |
| P5-HINT-FALLBACK-001 | resolved | `hint_unroutable` in `live/wfe/settings_audit.py`. |
| P5-OMLX-QWEN3CODER-TOOLTEXT-001 | resolved | `salvage_text_tool_calls` in `portal/platform/inference/router/text_tool_calls.py`. |
| P5-PIPELINE-HARDEN-001 | resolved | Fixes live in `portal/platform/inference/router/no_answer.py` and `portal/platform/inference/load_guard.py`. |
| P5-SEC-META3-001 | resolved | Entry's own 2026-07-31 reconciliation; catalog text no longer lists the seven-scenario gap. |
| P5-SEC-BENIGN-CORPUS-001 | resolved | Adversarial-evidence rule in `portal/modules/security/core/blue_orchestrate.py`. |
| P5-EMERGENT-001 | resolved | Live allowlist recorded in the old entry; stateful tools stay excluded on purpose. |
| P5-MATH-001 | obsolete | `auto-math` in `config/portal.yaml` redirects to `auto-reasoning::math`. |
| P5-TOOL-001 | obsolete | baronllm is no longer a routed seat in `config/backends.yaml`. |
| P5-TOOLPRESELECT-001 | resolved | `PORTAL5_TOOL_PRESELECT` defaults off in `portal/platform/inference/tool_preselect/config.py`. |
| MLX proxy limitations | obsolete | Proxy retired at `75c24a9`. Chat inference is oMLX and Ollama. |
| P5-FUT-PARITY-001 | resolved | Foundation-Sec GGUF is in `config/backends.yaml`. ToolACE slot accepted as granite4.1. |
| P5-MLX-EVAL-001 | obsolete | Ollama 0.31.1 GGUF-regression note. MLX serving is oMLX, not that engine. |
| P5-MLX-EVAL-002 | obsolete | No `gemma4:*-mlx` tag in `config/backends.yaml`. |
| P5-MLX-EVAL-003 | obsolete | oMLX aliases HF MLX checkpoints in `config/backends.yaml`. |
| P5-MLX-EVAL-005 | obsolete | `supergemma4-26b-uncensored:Q4_K_M-ctx64k` aliases to an oMLX id in `config/backends.yaml`. |
| P5-VRAM-DEVSTRAL-001 | obsolete | `devstral:24b` is not registered. The seat is `devstral-small-2:latest-ctx8k`. |
| P5-SPEC-001 / P5-MTP-001 / P5-MTP-PATH | obsolete | Draft-model path left with the MLX proxy at `75c24a9`. |
| P5-SPEED-001 | obsolete | `llama3.3:70b-q4_k_m` is `retired: true` in `config/portal.yaml`. |
| P5-CODING-CTX256K-001 | obsolete | `auto-coding` `model_hint` is `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` in `config/portal.yaml`. |
| P5-SPINE-COVERAGE-001 | resolved | Retired with the knowledge-unit store; the generated reference lists modules and owners. |
| P5-FARA-CUA-001 | obsolete | `portal5/fara1.5-27b` is not in `config/portal.yaml` or `config/backends.yaml`. |
| P5-ANTARES-GATE-E1 | obsolete | antares-1b is not a seated model. |
| P5-LING30-GATE-C | duplicate | Same 64 GB ceiling as the refused-model section. Not in the routed catalog. |
| V8 catalog deferrals | duplicate | Folded into the refused-model section. |
| P5-CI-DRAFT-REVISIONS-FLAKE-001 | resolved | `store if store is not None` in `portal/modules/compliance/core/change_pipeline.py`. The old test name is gone. |
| T5-COMPLIANCE-LANDING-001 | resolved | Compliance tools are registered on `portal/modules/compliance/tools/compliance_mcp.py`. |
| T5-COMPLIANCE-LANDING-003 | resolved | The queue shipped as designed in `portal/modules/compliance/core/review_queue.py`. Not an open gap. |
| OMLX-GRANITE-8B-MXFP8-GARBLE-001 | resolved | No `granite-4.1-8b-mxfp8` alias in `config/backends.yaml`. |
| P5-FUT-004 | resolved | `portal/platform/inference/notifications/channels/webhook.py`. |
| P5-FUT-006 | resolved | `_route_with_llm` in `portal/platform/inference/router/routing.py`. |
| P5-FUT-009 | obsolete | Admission control left with the MLX proxy. |
| P5-FUT-013 | resolved | oMLX is a backend type in `config/backends.yaml`. |
| P5-FUT-014-V7 | resolved | The waterline's surviving benches are already in config. Not an open item. |
| P5-FUT-EMBED-001 | obsolete | Platform embedder is `google/embeddinggemma-2` on port 8946 in `config/portal.yaml`. The :8917 Harrier server is retired in `config/backends.yaml`. |
| Speculative decoding roadmap row | obsolete | Same retirement as P5-SPEC-001. |
| Roadmap score history | obsolete | Historical percentages. Not open work. |
| P5-FUT-PROMPT-GUARD-INLINE | resolved | `safety_guard.check_body` in `portal/platform/inference/router/handlers.py` calls `portal/platform/inference/router/safety_guard.py` before routing. |

No security-investigator entry under `portal/modules/security/core/investigator/` is in this register, so none was rewritten.

## Audit 2026-12-07

Removed entries. The surviving body is the open set. Evidence is a HEAD path or a commit already named by the old entry.

| ID | Verdict | Evidence |
|---|---|---|
| P5-HOST-MEASURE-001 | resolved | Hook capped at `-n 4` (`2fd0da3a`, `scripts/pytest_unit_with_tree_marker.py`); `scripts/host_quiet.py` gates the UAT, acceptance, and seat-preflight runners (`2182ae1e`). |
| P5-OMLX-QWEN38-MTP-001 | resolved | Chat-template `reasoning_effort` default fixed (`bc66578fb`): `reasoning_effort_default: medium` in `config/backends.yaml`, applied in `portal/platform/inference/router/validation.py`; analysis in `docs/findings/QWEN38_MTP_RUNAWAY_ROOT_20261127.md`. |
