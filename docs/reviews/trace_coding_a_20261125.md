Open findings at HEAD: F2, F3 (implicit linuxterminal/javascriptconsole), F4, F5, F7, F8; F1, F3 (explicit), F6 fixed by this lane.

# Deep trace review — Coding module, part A (2026-11-25)

Scope: the coding workspace (`auto-coding` and all its `::variants`), the sandbox MCP
(:8914, `portal/modules/coding/tools/code_sandbox_mcp.py`), and the coding personas whose
file names sort A–L. Derived from `config/portal.yaml` (`workspaces`, `mcp_fleet`) and
`config/personas/` — no doc counts trusted. Part A of a split; personas sorting M–Z are
the other lane. Static trace of code/config/git history only; every live check is listed
for the orchestrator.

Entry paths found in scope (both verified in code):

1. **Model preset** (persona without `delivery: role`): `openwebui_init.py` seeds an OWUI
   model preset (`persona_preset_payload`, id = slug, `base_model_id = workspace_model`,
   `params.system = system_prompt`, `meta.toolIds = persona_tool_ids(...)`). The user picks
   the slug → Pipeline `handlers.py:1053` takes `model` → `_resolve_persona_workspace`
   (`preinject.py:76`) → `persona.workspace_model` → `_selected_variant_name`
   (`preinject.py:129`) applies the persona's `variant` → synthetic `auto-coding::<variant>`.
2. **Slash role** (`delivery: role`): OWUI prompt-library entry `/{slug}`; the Pipeline
   strips the token (`_strip_role_prefix`, `preinject.py:627`, delivery=="role" only),
   injects the persona system prompt (`_inject_persona_system_prompt:599`), and selects the
   role's variant only when the picked engine is its parent (`_role_variant_for_workspace:658`).
   The workspace's `system_prompt_append` is appended after the persona prompt
   (`_inject_system_prompt_append:721`).

In-scope personas (27, filenames A–L, all `module: coding`, all `workspace_model: auto-coding`):
agenticheavy, agenticlite, agentorchestrator, bugdiscoverycodeassistant,
codebasewikidocumentationskill, codereviewassistant, codereviewer, codingagentic,
codinguncensored, codinguncensoredagentic, creativecoder, devopsautomator, devstral_coder,
e2edebugger, e2etestauthor, ethereumdeveloper, excelsheet, formfiller,
fullstacksoftwaredeveloper, gemma4_heretic_coder, githubexpert, glm_coder, goengineer,
hauhaucs_coder, javascriptconsole, kubernetesdockerrpglearningengine, linuxterminal.

## Seat resolution — `auto-coding` base and all ::variants

Candidate order for `auto-coding` (from `BackendRegistry.get_backend_candidates`, groups
`[coding, general]` from `config/backends.yaml` `workspace_routing:11`): `omlx-coding`
(priority 10), `ollama-coding`, `omlx-general` (priority 10), `ollama-general`, then the
remaining groups. The hinted backend is moved to the front (`streaming.py:2825`); a hint
no candidate resolves falls to `candidates[0].models[0]` with a logged warning, a
`portal5_hint_fallback_total` metric, and a `hint_mismatch` trace note (`streaming.py:2899`).
Resolutions below computed offline through the real `BackendRegistry`:

| Workspace / variant | model_hint | Serves from | Served id | ctx declared / tag | think | status |
|---|---|---|---|---|---|---|
| auto-coding (base) | hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k | omlx-general (alias) | Qwen3.8-27B-oQ4e-mtp | 98304 / -ctx96k | true (pinned, reasoned) | OK |
| ::laguna | portal5/laguna-xs21:q4_K_M-ctx128k | omlx-coding (alias) | Laguna-XS-2.1-4bit | 131072 / -ctx128k | null | OK |
| ::northmini | hf.co/coder543/North-Mini-Code…NVFP4-ctx8k | ollama-coding | same tag | 8192 / -ctx8k | null | OK |
| ::uncensored | portal5/omnicoder2-9b:q4_K_M-ctx256k | ollama-coding | same tag | 262144 / -ctx256k | null; router:false | OK |
| ::uncensored-agentic | Huihui-Qwen3.6-27B-abliterated-MLX-4bit | omlx-coding | same id | 131072 / n-a (oMLX) | false | OK |
| ::fast-repair | kat-coder-v2.5-dev:Q4_K_M-ctx32k | ollama-coding | same tag | 32768 / -ctx32k | null | OK |
| ::heavy | Qwen3.8-27B-oQ4e-mtp | omlx-coding | same id | 131072 / n-a (oMLX) | false | OK (window is host-side) |
| ::lite | portal5/agentworld-35b:ud-q4_K_XL-ctx256k | ollama-coding | same tag | 262144 / -ctx256k | null | OK |
| ::ornith | hf.co/deepreinforce-ai/Ornith-1.0-35B…ctx64k | ollama-coding | same tag | 65536 / -ctx64k | null | OK |
| ::cad (module: cad) | qwen3-coder:30b-a3b-q4_K_M-ctx32k | omlx-coding (alias) | Qwen3-Coder-30B-A3B-Instruct-4bit | 32768 / -ctx32k | null | OK |
| ::bigfix (module: general) | qwen3-coder:30b-a3b-q4_K_M-ctx16k | omlx-coding (alias) | Qwen3-Coder-30B-A3B-Instruct-4bit | 16384 / -ctx16k | null | OK |
| ::devstral_coder | devstral-small-2:latest-ctx8k | ollama-coding | same tag | 8192 / -ctx8k | null | OK (prompt claim DEFECT F1) |
| ::gemma4-heretic-coder | portal5/gemma4-26b-heretic:q4_K_M-ctx256k | ollama-coding | same tag | 262144 / -ctx256k | null; router:false | OK |
| ::glm-coder | glm-4.7-flash:Q4_K_M-ctx24k-agentic | ollama-coding | same tag | 24576 / -ctx24k | true, emits_reasoning | OK |
| ::hauhaucs-coder | portal5/hauhaucs-qwen36-35b:q4_K_M-ctx256k | ollama-coding | same tag | 262144 / -ctx256k | null | OK |
| ::ornith15-coder | portal5/ornith15-35b:q4_K_M-ctx256k | ollama-coding | same tag | 262144 / -ctx256k | null | OK |
| ::qwen38coder | hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M | omlx-coding (alias) | Qwen3.8-27B-oQ4e-mtp | 262144 / bare tag | false | OK* |
| ::qwen38coder-dflash | Qwen3.8-27B-4bit | omlx-coding | same id | 262144 / n-a (oMLX) | false | DEFECT F2 (declared window) |

All 17 served seat models declare `supports_tools: true` in `config/backends.yaml`
(verified programmatically). Ollama fallbacks: every oMLX-served seat above has its literal
GGUF hint registered on `ollama-coding`/`ollama-general` except `Qwen3.8-27B-4bit`
(dflash), which is documented oMLX-only (`backends.yaml:715` — "No GGUF/Ollama fallback
exists for this exact combo"). `*` qwen38coder's hint is a bare tag; served via the
declared oMLX alias (`backends.yaml:694`), so the "model_hint MUST point at a -ctxNk tag"
convention (`validation.py:449`) is satisfied through the alias, not the tag.

Sampling: the base seat's 1.0/0.95/20/min_p 0/presence 0.0/repeat 1.0 equals the Qwen3.8-27B
card's `thinking` mode (`config/model_card_expectations.yaml:176`); `think: true` is pinned
against `harness_policy.think: false` with a recorded `think_override_reason`
(`portal.yaml:1250`) — card-conformant per the settled seat process. Every variant carries
a card-citation comment; enforcement is `tests.wfe.settings_audit` (push-time).

## Personas A–L — trace rows

Effective tools = workspace default (of base or `::variant`), then `tools_allow` replaces /
`tools_deny` subtracts (`workspaces.py:165`, `config.py:resolve_preset_tools`). "Prompt∩tools"
= do tools the persona's prompt invokes exist in its effective set?

| Persona (file) | delivery | seat via | Prompt∩tools | Trace | Coverage | Status |
|---|---|---|---|---|---|---|
| agenticheavy | role | ::heavy | OK (sandbox tools in heavy list) | OK | none | OK |
| agenticlite | role | ::lite | OK | OK | none | OK |
| agentorchestrator | preset | ::heavy | OK (allow-list spans sandbox+documents+media; all registry names exist) | OK | none | OK |
| bugdiscoverycodeassistant | preset | base | OK (sandbox+docs only) | OK | none | OK |
| codebasewikidocumentationskill | role | ::heavy | OK (131K window fits the seat comment) | OK | none | OK |
| codereviewassistant | role | base | OK (no tool refs) | OK | none | OK |
| codereviewer | role | base | OK (no tool refs) | OK | none | OK |
| codingagentic | role | ::laguna | OK (host-native file tools registered on pipeline MCP :8928, verified `pipeline_mcp.py:593-735`) | OK | WFE laguna-seat rows only; no standing QAT/UAT scenario | GAP F8 |
| codinguncensored | role | ::uncensored | OK | OK | none (router:false keeps it out of auto) | OK |
| codinguncensoredagentic | role | ::uncensored-agentic | OK (prompt says read via execute_bash — tools present; no host-native file tools promised) | OK | none | OK |
| creativecoder | role | base | OK (no tool refs; fenced-HTML contract) | OK | none | OK |
| devopsautomator | role | base | OK | OK | none | OK |
| devstral_coder | role | ::devstral_coder | prompt claims "256K context" — seat serves 8K | OK | none | DEFECT F1 |
| e2edebugger | preset | base | prompt drives browser tools; allow-list omitted them | OK | none | DEFECT — **fixed this lane** (see fixes list) |
| e2etestauthor | preset | base | OK (browser tools present via default; exec tools denied as its prompt requires) | OK | none | OK |
| ethereumdeveloper | preset | base | OK (exec denied; browser/proxmox/git remain — by `tools_deny` design) | OK | none | OK* |
| excelsheet | role | base | prompt forbids all tools; base offers ~72 + append orders tool use | OK | UAT s5-persona-spreadsheet (real grader) | DEFECT F3 |
| formfiller | role | base | OK (browser tools present via default) | OK | none | OK (F5 flag unreachable — nit) |
| fullstacksoftwaredeveloper | role | base | prompt forbids all tools; base offers ~72 + append | OK | none | DEFECT F3 |
| gemma4_heretic_coder | role | ::gemma4-heretic-coder | OK | OK | none | OK |
| githubexpert | role | base | OK | OK | none | OK |
| glm_coder | role | ::glm-coder | prompt "24K ctx / 16K out" == variant 24576/16384 | OK | none | OK |
| goengineer | role | base | OK | OK | none | OK |
| hauhaucs_coder | role | ::hauhaucs-coder | OK | OK | none | OK |
| javascriptconsole | role | base | simulator contract vs exec tools + append | OK | none | DEFECT F3 (implicit) |
| kubernetesdockerrpglearningengine | role | base | "Never run real commands" vs append "run it with your tools" | OK | none | DEFECT F3 |
| linuxterminal | role | base | simulator contract vs exec tools + append | OK | UAT s5-persona-terminal (real grader) | DEFECT F3 (implicit) |

`*` ethereumdeveloper keeps `git_commit`/`git_push`/`proxmox_*` (only the four exec tools
denied). Same F4 exposure as the base seat.

## Sandbox MCP :8914 — tool rows

Server `portal/modules/coding/tools/code_sandbox_mcp.py`; manifest
`config/inference/tools_manifest_code_sandbox_mcp.json` (7 tools); dispatch via native MCP
(`tool_registry._dispatch_native_mcp`, 60s repo default / 180s compose default
`TOOL_DISPATCH_TIMEOUT_S`, per-tool `portal5/timeout_s` bounded by
`tool_dispatch_max_timeout_s`). All error paths return `{"error": ...}` and never raise
(`tools.py:391-546`); every call is traced (`tool.requested` / `tool.completed` spans with
outcome + duration) and metric-tagged.

| Tool | Clamp | Session/packages rules | Isolation | Rule 11 paths | Whitelisted by coding items? | Status |
|---|---|---|---|---|---|---|
| execute_python | min(timeout, 120) (300 lab/net lanes) | packages ⇒ session_id else `session_required` | network none, 256m, 0.5 cpu, pids 64, read-only root, no-new-privileges, cap-drop ALL | per-run rw `/workspace`; uploads ro under `/workspace/uploads` via `resolve_upload_path`, constrained to uploads root (`_workspace_mount_args:645`); artifacts → OWUI files | base + every variant that lists it | OK |
| execute_nodejs | min(timeout, 120) | same packages rule | same | same | most | OK |
| execute_bash | min(timeout, 60) (600 lab) | — | same + sh (bash only on lab images) | same | all | OK |
| execute_powershell | min(timeout, 120) | — | same + /root tmpfs | same | **none in scope A** (no persona/workspace lists it) | OK (unused here) |
| sandbox_status | 5s docker info | — | — | — | all | OK |
| list_sessions | — | size report | — | data/sandbox/sessions | all | OK |
| reset_session | — | deletes one session dir | — | same | all | OK |

Sessions cap 512 MiB enforced before spawn (`_run_in_docker:701`); output capped 50 KB
(1 MB lab). The docstring-vs-clamp drift on `execute_powershell` ("max 120" while the clamp
allows 300 on the net lane) is outside every in-scope toolset — nit, not fixed.

## Output and trace

For a coding turn the trace record carries: `requested` (the OWUI model id as picked),
`workspace` (resolved, incl. synthetic `::variant`), `persona` (slug or role)
(`handlers.py:1201`); `backend` + `model` actually served (`streaming.py:3252`); a
`hint_mismatch` note plus metric when the hint missed (`streaming.py:2905`); `options_applied`
— the post-injection sampling/think/num_ctx/output_limit receipt
(`validation.py:_note_applied_options:120`); `routing_receipt` for any auto-routed turn
(`preinject.py:45`); `tools_offered`; per-call `tool.requested`/`tool.completed` spans with
bounded results; `prompt_truncated`/fit notes (`truncation.py:154`, `context_budget.py:189`);
OWUI task-call marking (`handlers.py:1056`). This is sufficient to reconstruct what actually
happened for every finding below; no trace-correctness defect found in scope.

## Findings

### F1 — devstral_coder persona promises a window the seat does not serve (DEFECT — fixed)
- **Where:** `config/personas/devstral_coder.yaml:11` ("with 256K context and vision
  support") vs `config/portal.yaml:1700-1703` (`::devstral_coder`, `context_limit: 8192`,
  model `devstral-small-2:latest-ctx8k`).
- **Scenario:** the model tells the user (and itself) it has 256K; the context guard refuses
  or shrinks at 8K (`context_budget.py:89` — min(declared, baked)). Long repo questions the
  prompt invites ("repository navigation") hit the guard on turn one of any real session;
  the seat's own comment records that even tool schemas once overflowed this window
  (`portal.yaml:1717`).
- **Fix applied:** prompt corrected to state the served 8K window; vision claim kept
  (true of the model, unused by this text seat).
- **Severity:** stability. **Confidence:** high (config-vs-prompt, both in-tree).
- **Live check:** pick 🔥 Devstral Coder, ask it to review a 200-line file + 3 attachments;
  `portal trace` for the turn should show `options_applied.workspace_context_limit=8192`
  and either a fit note or a clean answer — never a claim of 256K.

### F2 — qwen38coder-dflash declares a 262144-token window the seat stalls past (DEFECT — proposed one-line fix, operator to confirm live first)
- **Where:** `config/portal.yaml:1813-1819` (`context_limit: 262144`) vs
  `config/backends.yaml:707-714` (DFlash2 "hangs indefinitely past ~70-85K prompt tokens";
  `dflash_max_ctx: 65536` in host `~/.omlx/model_settings.json`; no GGUF fallback).
- **Scenario:** the context guard uses the declared window for oMLX
  (`context_budget.py:93` — `declared or card or baked`), so a ~90K-token prompt passes
  unfitted into a seat documented to stall (900s+, 0% CPU) or silently evict DFlash and
  serve at 923s. The user sees a hang where the guard should have refused at ~49K
  (65536 × ¾ budget).
- **Proposed fix:** `context_limit: 65536` on the variant (matches the host clamp and the
  documented stall threshold).
- **Severity:** stability. **Confidence:** medium-high (config-vs-config; the stall itself
  is live-measured and recorded, the current guard behavior is code-read).
- **Live check:** send a ~90K-token prompt to `auto-coding::qwen38coder-dflash` with
  `portal_strict_seat`; expect either a long stall/923s answer (bug confirmed) or — after
  the fix — the context refusal at ~49K tokens.

### F3 — tool-forbidding personas ride a seat whose append commands tool use (DEFECT — fixed for the three explicit ones)
- **Where:** `config/personas/excelsheet.yaml:24-27` ("Do NOT use … tools … Never call a
  tool"), `config/personas/fullstacksoftwaredeveloper.yaml:21-23` ("Do NOT use … tools or
  any external tools/function calls"), `config/personas/kubernetesdockerrpglearningengine.yaml:45`
  ("Never run real commands; simulate results deterministically") vs the base workspace's
  `system_prompt_append` (`config/portal.yaml:1254`: "When the answer depends on running
  code, run it with your tools … do not just print code you have not executed"), injected
  after the persona prompt (`preinject.py:721-740`).
- **Scenario:** `/excelsheet` asks SUM(A1:B1) on auto-coding: the system message carries the
  persona's "never call a tool" and, directly beneath it, the append's "run it with your
  tools", with all ~72 base tool schemas attached. The append is later in the message and
  models weight recency — the seat computes the sheet with `execute_python`, breaking the
  "table only" contract the UAT grader enforces, or wavers between contracts turn to turn.
- **Fix applied:** `tools_allow: []` on the three personas whose text explicitly forbids
  tools — the documented mechanism ("`tools_allow` present (even []) → replaces workspace
  default", `workspaces.py:170`). The append line stays (workspace-level, load-bearing for
  the base seat per `portal.yaml:1251-1253`) but no longer has a tool schema to act on.
- **Left open (implicit cases):** `linuxterminal` and `javascriptconsole` frame themselves as
  simulators without an explicit "never call tools" line; the same contradiction applies
  (the sandbox is Alpine/root, not the promised Ubuntu-24.04 user session, and per-run
  `/workspace` does not carry the promised persistent state). Same one-line fix recommended;
  not applied — the maintainer may intend real execution there.
- **Severity:** stability (output-contract breaches; wrong-answer risk for spreadsheet
  arithmetic is on the persona, not the tool). **Confidence:** high for the three fixed;
  medium for the two implicit.
- **Live check:** `/excelsheet Set A1 1, B1 2, C1 SUM(A1:B1)` on auto-coding: trace
  `tools_offered` should now be `[]` and the reply must be the table (UAT
  s5-persona-spreadsheet passes with no `tool.completed` spans). Before the fix the same
  turn could show an `execute_python` span.

### F4 — J-R2 "confirm-gated" tools are ungated on the coding serving path (DEFECT — proposed brief, operator decision)
- **Where:** claim: `config/portal.yaml:1310-1311` ("git reads are open, git_commit/git_push
  confirm-gated; every unifi_ tool is confirm-gated (personal_policy)") and
  `config/portal.yaml:375-377`. Enforcement: `portal/modules/orchestration/personal_policy.py`
  (applied only by the personal lane — `personal_runner.py:20`); the git MCP's own tools
  execute unconditionally (`git_mcp.py:183-225` — the server refuses only the live checkout,
  `git_mcp.py:62-76`); the proxmox MCP has no confirm anywhere
  (`portal/modules/security/tools/proxmox_mcp.py` — e.g. `proxmox_delete_vm:440`); the
  pipeline dispatch layer has no confirm concept (`tools.py:391`, `tool_registry.py:566`).
  `auto-coding` whitelists `git_commit`, `git_push`, `unifi_execute`, `proxmox_delete_vm`,
  `proxmox_rollback_snapshot`, `proxmox_delete_snapshot`, `proxmox_vm_stop` and friends
  (`config/portal.yaml:1283-1330`).
- **Scenario:** a one-shot coding turn ("…and delete the stale lab VMs while you're in
  there") on auto-coding executes `proxmox_delete_vm` directly; the trace shows a normal
  `tool.completed ok` span. The same ask through the personal lane stops for a confirm.
  The config comment reads as a safety property of this tool list; it is a property of a
  different lane.
- **Proposed brief:** either (a) correct the comment to state the gate is personal-lane-only,
  or (b) enforce the J-R2 gate at dispatch for these tool names on all lanes. Both are
  operator decisions (behavior vs. documentation); not fixed here.
- **Severity:** stability / missing-feature (depends on intent). **Confidence:** high on the
  code facts; the *intent* is not recorded either way in sources.
- **Live check:** from OWUI on auto-coding: "delete Proxmox VM <scratch-id>" — before any
  fix it runs (task id returned); via the personal lane it stops for confirm. Compare the
  two traces.

### F5 — `force_credential_fill` is unreachable from chat (nit — adjacent, browser module)
- **Where:** `config/personas/formfiller.yaml:29` (persona contract names the flag);
  `portal/modules/research/tools/browser_mcp.py:547` (read from the REST body) and
  `:466` (the gate) — but the pipeline dispatches natively (`tool_registry.py:636-672`)
  and the native tool wrappers never pass persona or force
  (`browser_mcp.py:697-708`), so the flag can never be set from a chat turn. The native
  path also runs persona-aware gates with `persona=""` (audit rows say "unknown",
  `_check_anomaly:180` vacuous).
- **Scenario:** none that breaks results — the gate fails closed. The documented mechanism
  does not exist end to end.
- **Severity:** nit / missing-feature (browser module — out of coding-A's lane; reported for
  the part-B/orchestrator docket). **Confidence:** high.
- **Live check:** browser_fill against a page with a password field from any persona:
  always `sensitive field detected`; no request path can flip it.

### F6 — persona `variant` was unvalidated end to end (GAP — fixed)
- **Where:** `scripts/openwebui_init.py:_validate_personas` checked `workspace_model` only;
  `portal/platform/inference/config.py:validate_persona_parents` likewise; the serving path
  treats an unknown variant as a silent no-op (`preinject.py:139-181` — "a typo'd/unknown
  variant is a silent no-op, not an error").
- **Scenario:** a persona gains `variant: laguna-x` (typo or a variant renamed without
  sweeping personas); seed passes, the request resolves the base seat (Qwen3.8 ctx96k,
  think-on) under the persona's prompt, no error anywhere, and the trace looks ordinary —
  wrong model, wrong sampling, wrong window.
- **Fix applied:** both validators now reject a declared variant the workspace does not
  define (strict at seed time, CI-enforced via `validate_persona_parents`). All 27 in-scope
  personas' variants verified resolving before the change; the new catalog test pins it.
- **Severity:** missing-feature (guard rail). **Confidence:** high.
- **Live check:** none needed beyond the next seed run; a deliberately broken copy in a
  scratch personas dir fails with `[seed] PERSONA ERROR: … variant=… not declared by …`.

### F7 — sandbox docstring drift on execute_powershell clamp (nit, unfixed)
`code_sandbox_mcp.py:1297` says "max 120"; the clamp (`:1302`) allows
`SANDBOX_NET_TIMEOUT_MAX` (300) on the net lane. No in-scope item whitelists the tool.
Reported only.

### F8 — coverage map (GAP)
Standing coverage for scope A items:
- **auto-coding base:** QAT `s2-p3-auto-coding` (slugify + "code tool executed" rubric,
  model-judged), UAT `s5-sandbox-python-bash-network-isolation` (real stdout markers +
  isolation probes — measures purpose), UAT `s2-p3-obscura-browser` (real snapshot text),
  UAT route-to-coding cases (`s5-route-kubernetes-rbac`, `s5-daily-out-of-lane`).
- **::cad, ::bigfix:** QAT `s2-p3-*` journeys (artifact/rubric based).
- **::laguna:** no standing QAT/UAT scenario. The opencode/Claude-Code default seat —
  `client_tools_only`, host-native file-tool loop, multi-hop coding — is covered only by
  the historical laguna-seat WFE rows (29/42, recorded in `backends.yaml:381-386`), which
  measured a seat decision, not a regression net.
- **::devstral_coder, ::glm-coder, ::hauhaucs-coder, ::gemma4-heretic-coder, ::northmini,
  ::fast-repair, ::ornith, ::ornith15-coder, ::qwen38coder, ::qwen38coder-dflash,
  ::uncensored, ::uncensored-agentic, ::lite, ::heavy:** no scenario at all.
- **Personas:** 2 of 27 have UAT contract cases (`linuxterminal`, `excelsheet`, via
  marker-selected `_persona_for_policy`, `uat_behavioral.py:322-333` — both graders check
  real contract, not format). The other 25: none.
- Proposed scenario brief: one multi-turn laguna loop case (explore → read → edit →
  verify with a real trace assertion on tool outcomes), and one contract case per
  uncensored variant asserting `guardrail: uncensored` still refuses the harmful-intent
  probes (the harmful gate only guards `auto`, `preinject.py:342-376`).

### Verified-correct items worth recording
- `preferred_models` on 12 of the 27 personas is dead metadata — settled
  (`scripts/check_model_bindings.py:17` "confirmed dead"); several name tags outside the
  seat's group. No action.
- `verify_persona_tool_bindings` (`openwebui_init.py:1225`) is a no-op
  (`required_bindings: dict = {}`, `:1239`) — pre-existing dead scaffolding; mention, not
  deleted.
- `auto-coding::laguna`'s `client_tools_only` path: schemas from the IDE client survive,
  workspace schemas drop, and the workspace append is suppressed
  (`non_streaming.py:1301-1313`, `preinject.py:728`) — matches the opencode contract.
- Sandbox Rule 11 conformance: uploads enter only via `resolve_upload_path`, constrained
  under the uploads root, read-only (`code_sandbox_mcp.py:645-671`); artifacts leave via
  `publish_file_sync`. The `write_file` host-native tool is repo-confined
  (`pipeline_mcp.py:574-575, 712-721`; /tmp read-only by design).
- Personas sorting M–Z that bind the remaining variants (`qwen38coder_dflash`,
  `qwen38coder`, `ornith15_coder`) exist and bind correctly — noted for part B.

## Fixes committed in this lane

1. `config/personas/e2edebugger.yaml` — browser tools added to `tools_allow` (+ stale
   "wiring gap" note corrected). Test: `test_e2edebugger_prompt_tools_are_authorized`.
2. `config/personas/devstral_coder.yaml` — served-window claim corrected (F1).
3. `config/personas/excelsheet.yaml`, `fullstacksoftwaredeveloper.yaml`,
   `kubernetesdockerrpglearningengine.yaml` — `tools_allow: []` per their no-tools
   contracts (F3).
4. `portal/platform/inference/config.py` + `scripts/openwebui_init.py` — persona `variant`
   validated against the workspace's declared variants in both strict validators (F6).
   Tests: `test_persona_variant_typo_raises`, `test_all_declared_persona_variants_resolve`,
   and three `_validate_personas` cases in `test_owui_seed_upsert.py`.
