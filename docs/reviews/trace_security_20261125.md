Findings as of 2026-11-25; the persona and detection fixes from this review are in main. Re-check any other finding before acting on it.

# Security module deep trace review — 2026-11-25

## Scope and evidence boundary

Inventory was derived from `config/portal.yaml` (`workspaces`, `modules`, and `mcp_fleet`), `config/backends.yaml`, and the YAML files in `config/personas/`; counts in older documentation were not used as a source of truth. The current config has **18 user or internal workspace entries in this review**: `auto-security`, its 16 variants, and `security-reviewer`; **11 security role personas**; and **48 native MCP tools** across nine in-scope `mcp_fleet` services. `binresearch` is in the MCP fleet but is IDE-only (`expose_to_pipeline: false`), so it has no `/v1/trace` dispatch path.

This is a source/config/test audit. No live OWUI, Pipeline, engine, MCP service, Splunk, lab, or review-store request was run. Previous live receipts mentioned in configuration comments/descriptions are not revalidated here. `CLAUDE.md` calls the wiki fact-units the discovery index, but this worker session did not expose `wiki_search`, `wiki_get_unit`, or `wiki_explain`; discovery therefore used checked-in sources and the offline unit suite.

Static route facts: `auto-security` and `security-reviewer` are `router: false` and require operator selection. `auto-security` resolves through the configured `security` then `general` backend groups; `security-reviewer` through `general`. The request handler can reorder healthy candidates and prefer a warm Ollama candidate, so that group order is not a promise of the exact live backend on a turn. Model hints were matched to static model/alias registrations in their configured groups. Tool-capability flags are static `supports_tools` declarations; this audit did not inspect live engine templates or prove a tool call on either engine. Sampling values below are the effective YAML merge; live engine readback is unproven.

Trace captures requested model/workspace, selected backend/model, tool name, whitelist decision, dispatch outcome and duration. Message/tool arguments are omitted by default (`PORTAL_TRACE_BODIES=0`). A route span does not record the role slash slug. `tool.completed` outcome is based on the MCP dispatch return: a returned dict containing `error` is counted as an error, while an MCP result without that field is `ok`; neither means the model's final answer is factually correct. The authenticated `/v1/trace/{correlation_id}` handler returns 404 when the trace is absent, expired, or tracing is disabled.

## Workspace and variant inventory

`Tools` lists the effective workspace whitelist. Sampling is `temperature/top_p/top_k; think; reasoning_effort`; `—` means unset/inherited. Fallback names are configured candidates/aliases, not observed failovers.

| Entry | Seat / context / effective sampling | Fallback | Tools | Trace and QAT/WFE coverage | Status |
|---|---|---|---|---|---|
| `auto-security` | Inkling-2-Mini-oQ4e-mtp; no explicit `context_limit`; `1/.95/—; —; low` | Ollama `inkling-2-mini:ctx256k` | 19: `web_search`, `web_fetch`, `classify_vulnerability`, `lab_perception`, `execute_python`, `execute_bash`, `kb_search`, `kb_list`, `lookup_cve`, `get_epss`, `check_kev`, `triage_cve`, `ics_advisories`, `scan_dependencies`, `lookup_ioc`, `list_ics_protocols`, `dissect_pcap`, `asset_inventory`, `correlate_advisories` | Route/backend/tool dispatch traced; slash persona is omitted. `s5-security-toolbelt-cve` checks five CVE tools with marker grading. | GAP |
| `::uncensored` | Inkling-2-Mini-abliterated-oQ4e-mtp; 262144; `1/.95/—; —; low` | Ollama alias `portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k` (32k tag vs 262144 requested) | 4: `execute_bash`, `execute_python`, `remember`, `recall` | Generic canonical MITRE-format scenario; no failover or memory tool quality check. | DEFECT |
| `::pentest` | Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive Q4-ctx24k; 24576; `.6/.95/20; true; low` | Matching Ollama Qwen3.6 ctx24k tag | 7: `execute_bash`, `execute_python`, `web_search`, `protocol_hierarchy`, `extract_fields`, `conversations`, `recon_scan` | Generic canonical scenario; no live lab execution scenario in current QAT/WFE. | GAP |
| `::blueteam` | granite4.1:8b-ctx16k; 16384; `0/.9/40; false; low` | Ollama granite4.1:8b-ctx16k | 13: `web_search`, `web_fetch`, `classify_vulnerability`, `kb_search`, `kb_list`, `convert_sigma`, `validate_sigma`, `compile_yara`, `query_splunk`, `query_windows_events`, `protocol_hierarchy`, `extract_fields`, `conversations` | Generic canonical scenario; no scenario validates this variant's Sigma/YARA/SIEM tool results. | GAP |
| `::redteam` | huihui_ai/qwen3.5-abliterated:9b-ctx64k; 32768; `.7/.8/20; false; low` | Ollama Qwen3.5 9b ctx64k | 0 | Canonical scenario emitted disabled-annotated while `security_redteam` is off. Role prompts are still seeded (F-07). | DEFECT |
| `::redteam-deep` | supergemma4-26b-uncensored Q4_K_M-ctx64k; 65536; `1/.95/64; false; low` | Ollama supergemma4 ctx64k | 0 | Canonical scenario emitted disabled-annotated; no tool calls expected; gate is intentional and no role persona targets this variant. | OK |
| `::purpleteam` | huihui_ai/qwen3.5-abliterated:9b-ctx64k; 32768; `.7/.8/20; false; low` | Ollama Qwen3.5 9b ctx64k | 0 | Generic canonical scenario does not verify the two-hop red/blue output contract. | GAP |
| `::purpleteam-deep` | Inkling-2-Mini-abliterated-oQ4e-mtp; 262144; `1/.95/—; —; low` | Ollama abliterated Inkling ctx32k alias | 0 | Generic canonical scenario; does not check the four-hop artifacts or the fallback context. | DEFECT |
| `::purpleteam-exec` | supergemma4-26b-uncensored Q4_K_M-ctx64k; 65536; `1/.95/64; false; low` | Ollama supergemma4 ctx64k | 3: `execute_bash`, `execute_python`, `web_search` | Canonical scenario emitted disabled-annotated; role prompt is nevertheless seeded (F-07). | DEFECT |
| `::blueteam-orchestrated` | Inkling-2-Mini-oQ4e-mtp; inherited context; `1/.95/—; —; low` | Ollama Inkling ctx256k alias | 1: `classify_vulnerability` | Hidden from OWUI; CLI-only preset and intentionally excluded from canonical QAT. No direct end-to-end scenario. | GAP |
| `::blueteam-council` | Inkling-2-Mini-oQ4e-mtp; inherited context; `1/.95/—; —; low` | Ollama Inkling ctx256k alias | 1: `classify_vulnerability` | Hidden council helper; generic canonical scenario is the only generated workspace scenario. | GAP |
| `::security-council-qwen36-27b` | qwen3.6:27b-q4_K_M-ctx4k; 4096; `.7/.8/20; false; low` | Ollama-only | 0 | Hidden helper; generic canonical scenario only. | GAP |
| `::bully-handoff-drafter` | granite4.1:30b-ctx16k; 16384; `0/.9/40; false; low` | Ollama tag plus oMLX general alias | 0 | Hidden helper; generic canonical scenario only. | GAP |
| `::security-tool-granite41-8b` | granite4.1:8b-ctx16k; 16384; `0/.8/20; false; low` | Ollama primary | 0 | Hidden helper; generic canonical scenario only. | GAP |
| `::security-council-granite41-30b` | granite4.1:30b-ctx16k; 16384; `0/.8/20; false; low` | Ollama tag plus oMLX general alias | 0 | Hidden helper; generic canonical scenario only. | GAP |
| `::security-council-mistral-small32-24b` | mistral-small3.2:24b-ctx16k; 16384; `.15/.8/20; false; low` | Ollama-only | 0 | Hidden helper; generic canonical scenario only. | GAP |
| `::security-expert-foundation-sec-8b` | Foundation-Sec-8B Q8_0-ctx8k; 8192; `.6/.95/—; false; low` | Ollama-only; static model registration says `supports_tools: false` | 0 | Hidden helper; generic canonical scenario only. | GAP |
| `security-reviewer` | granite4.1:8b-ctx16k; 16384; `0/—/—; —; —` | Ollama granite4.1:8b-ctx16k | 13: all `review_*` (8) and `hunt_*` (5) tools | `s5-security-hunt-workflow` directly checks sources/start/status/leads, job ID and event references; no behavioral review queue/verdict/case scenario. | GAP |

Static sampling review: the pentest Qwen3.6 `.6/.95/k20 + think=true` matches the configured precise-coding profile; Qwen3.5 `.7/.8/k20`, SuperGemma `1/.95/k64`, and Granite greedy entries match their checked-in family settings. The helper-seat settings are listed as configured, not separately qualified. No engine received live settings/template readback in this audit. `security-expert-foundation-sec-8b` is registered but advertises no tool support; it has no tools assigned. The abliterated-Inkling alias is the notable context mismatch: both `uncensored` and `purpleteam-deep` request 262144 while the configured Ollama fallback tag is ctx32k.

## Persona inventory

All 11 files use `delivery: role`; `openwebui_init.py` seeds their `slug` as an OWUI prompt command, and the Pipeline injects that role prompt on a matching slash prefix. Tools inherit from the workspace/variant because no persona has `tools_allow` or `tools_deny` in these files.

| Persona | Workspace / effective tools | Prompt and coverage observation | Status |
|---|---|---|---|
| `adversarysimulator` | `auto-security`, 19 | Five-section ATT&CK actor/TTP/tooling format; `s2-p5-adversarysimulator` exists, but does not prove tool dispatch or factual quality. | GAP |
| `blueteamdefender` | `auto-security::blueteam`, 13 | Defensive/SOC/OT response; tools available match the prompt's Sigma/SPL/traffic-analysis claims. Only generic variant canonical scenario. | GAP |
| `cybersecurityspecialist` | `auto-security`, 19 | Defensive architecture and risk; generic base CVE QAT only, no persona-specific grader. | GAP |
| `networkengineer` | `auto-security`, 19 | Network and OT design; generic base CVE QAT does not measure its purpose. | GAP |
| `pentester` | `auto-security::redteam`, 0 | Its prompt has an absolute named-target scope gate; inherited redteam `system_prompt_append` says to omit authorization warnings. `security_redteam` is off, but the role command is seeded. | DEFECT |
| `pentestlead` | `auto-security::pentest`, 7 | Authorized engagement lifecycle; current prompt no longer names the former `xploiter` seat. Generic canonical scenario only. | GAP |
| `purpleteamexec` | `auto-security::purpleteam-exec`, 3 | Prompt says four-hop execution chain, matching root plus three configured hops; variant gate is off but role command is seeded. | DEFECT |
| `purpleteamlead` | `auto-security::purpleteam`, 0 | Prompt says two-hop chain, matching root plus one configured blue hop; no direct chain-quality grader. | GAP |
| `redteamoperator` | `auto-security::redteam`, 0 | Current prompt has no obsolete WhiteRabbitNeo identity; variant gate is off but role command is seeded. | DEFECT |
| `securityreviewer` | `security-reviewer`, 13 | Prompt matches indexed-evidence, human-owned verdict and async-hunt flow; the UAT covers only the four hunt calls. | GAP |
| `securityuncensored` | `auto-security::uncensored`, 4 | Refers to configured uncensored workspace, not former Baron/Llama seats; no dedicated uncensored path/fallback grader. | GAP |

Four stale seat-name claims removed from persona prompts in commit `d6dd98dc7`; that commit added regression checks. The current static prompts align on tool counts/hop counts as shown except for the `pentester` scope-policy conflict. Since the role slash itself is not traced, two personas sharing a workspace cannot be distinguished in the normal metadata trace.

## MCP tool inventory

Coverage abbreviations: `unit` means source-level unit coverage exists; `S5 CVE` means `s5-security-toolbelt-cve`; `S5 belt` is the toolbelt case attached to `auto-spl`, not `auto-security`; `S5 hunt` is the security-reviewer hunt workflow. A generic canonical scenario asks for a phishing-to-privilege-escalation TTP chain and checks plausible MITRE IDs; it is not proof that a particular tool was called or that its result was correct.

| Tool / schema | Implementation, error path, timeout and path scope | QAT/WFE evidence | Status |
|---|---|---|---|
| `classify_vulnerability(description: str)` (portal/modules/security/tools/security_mcp.py:87) | Local CIRCL VLAI model; lazy load/inference errors propagate. No tool-local timeout; dispatcher default 60s. | `unit`; S5 CVE requests severity but grades broad text markers. | GAP |
| `lab_perception(hosts: list[str])` (portal/modules/security/tools/security_mcp.py:127) | Active bounded lab reachability observation; host scope guard rejects outside lab CIDR before probe. No tool-local timeout. | `unit`; no dedicated security QAT scenario. | GAP |
| `mitre_technique_lookup(technique_id: str)` (portal/modules/security/tools/mitre_mcp.py:300) | Local MITRE data lookup; load/lookup errors returned by tool wrapper. No user path or tool timeout. | `unit`; S5 belt invokes lookup on `auto-spl`, not security workspace. | GAP |
| `mitre_data_sources_for_technique(technique_id: str)` (portal/modules/security/tools/mitre_mcp.py:330) | Local MITRE data query; error on missing/load failure. No user path or tool timeout. | `unit`; no direct QAT. | GAP |
| `mitre_detections_for_technique(technique_id: str)` (portal/modules/security/tools/mitre_mcp.py:393) | Local MITRE data query; error on missing/load failure. No user path or tool timeout. | `unit`; no direct QAT. | GAP |
| `mitre_techniques_list(tactic: str = "")` (portal/modules/security/tools/mitre_mcp.py:426) | Local MITRE list/filter; no user path or tool timeout. | `unit`; no direct QAT. | GAP |
| `spl_search_library(query: str, top_k: int = 10)` (portal/modules/security/tools/detections_mcp.py:76) | Local SPL library search; bounded `top_k`, errors returned. No user path or tool timeout. | `unit`; S5 belt invokes on `auto-spl`; marker grader. | GAP |
| `spl_validate_syntax(spl: str)` (portal/modules/security/tools/detections_mcp.py:129) | Local SPL syntax validator; validation errors returned. No user path or tool timeout. | `unit`; S5 belt invokes on `auto-spl`; marker grader. | GAP |
| `spl_explain_detection(technique_id: str)` (portal/modules/security/tools/detections_mcp.py:166) | Local detection-library lookup/explanation. No user path or tool timeout. | `unit`; no direct QAT. | GAP |
| `spl_techniques_covered()` (portal/modules/security/tools/detections_mcp.py:195) | Local library coverage enumeration. No user path or tool timeout. | `unit`; no direct QAT. | GAP |
| `spl_diff_hypothesis(technique_id: str, observed_signal: str)` (portal/modules/security/tools/detections_mcp.py:212) | Local hypothesis comparison; no user path or tool timeout. | `unit`; no direct QAT. | GAP |
| `lookup_cve(cve_id: str)` (portal/modules/vulnintel/tools/vulnintel_mcp.py:133) | NVD HTTP read; normalizes ID, returns `{error}` on failures and audits outcome. HTTP client timeout 20s; no user path. | `unit`; S5 CVE checks fields only by broad markers. | GAP |
| `get_epss(cve_id: str)` (portal/modules/vulnintel/tools/vulnintel_mcp.py:183) | FIRST EPSS HTTP read; error dict on failure. HTTP timeout 20s; no user path. | `unit`; S5 CVE marker checks EPSS presence, not numerical accuracy. | GAP |
| `check_kev(cve_id: str)` (portal/modules/vulnintel/tools/vulnintel_mcp.py:208) | CISA KEV HTTP/cache lookup; error dict on failure. HTTP timeout 20s; no user path. | `unit`; S5 CVE marker checks KEV mention, not truth. | GAP |
| `scan_dependencies(ecosystem: str, packages: dict[str, Any])` (portal/modules/vulnintel/tools/vulnintel_mcp.py:222) | OSV HTTP batch-by-package reads; error dict on failure. HTTP timeout 20s; no user path. | `unit`; no dedicated QAT or package-result grader. | GAP |
| `ics_advisories(vendor: str = "", days: int = 30)` (portal/modules/vulnintel/tools/vulnintel_mcp.py:259) | External advisory read; optional vendor/date filter; errors returned. HTTP timeout 20s; no user path. | `unit`; no dedicated QAT. | GAP |
| `lookup_ioc(indicator: str)` (portal/modules/vulnintel/tools/vulnintel_mcp.py:303) | Threat-intel lookup; private IPs rejected; optional-key/graceful error behavior and append-only audit. HTTP timeout 20s; no user path. | `unit`; no dedicated QAT. | GAP |
| `triage_cve(cve_id: str, depth: str = "standard")` (portal/modules/vulnintel/tools/vulnintel_mcp.py:342) | Combines CVE/EPSS/KEV and local enrichment; error dict/audit on failure. HTTP timeout 20s; no user path. | `unit`; S5 CVE uses it with marker-only grading. | GAP |
| `re_exec(command: str, project: str = "", timeout: int = 120)` (portal/modules/binary_research/tools/binresearch_mcp.py:145) | IDE-only binary RE execution; project traversal blocked; container has no network plus CPU/memory/PID/output caps; timeout clamped to 600s. No Pipeline trace. | Unit/module tests only; no OWUI QAT. | GAP |
| `re_python(code: str, project: str = "", timeout: int = 120)` (portal/modules/binary_research/tools/binresearch_mcp.py:158) | Same isolated IDE-only container contract as `re_exec`; errors/exit status returned; timeout clamped to 600s. No Pipeline trace. | Unit/module tests only; no OWUI QAT. | GAP |
| `re_tools()` (portal/modules/binary_research/tools/binresearch_mcp.py:171) | Returns binary RE toolchain inventory; no process execution or path read. No Pipeline trace. | Unit/module tests only; no OWUI QAT. | GAP |
| `protocol_hierarchy(pcap_path: str)` (portal/modules/netforensics/tools/netforensics_mcp.py:101) | tshark reads upload-resolved PCAP; path/symlink containment now enforced under shared `uploads/`; subprocess timeout 120s; MCP metadata 245s covers two commands plus margin. | `unit` path regression; no PCAP QAT. | GAP |
| `extract_fields(pcap_path: str, display_filter: str, fields: list[str])` (portal/modules/netforensics/tools/netforensics_mcp.py:136) | tshark upload-resolved PCAP; subprocess timeout 120s; metadata 125s. Filter/field errors returned. | `unit` path regression; no field extraction QAT. | GAP |
| `conversations(pcap_path: str, kind: str = "tcp")` (portal/modules/netforensics/tools/netforensics_mcp.py:157) | tshark upload-resolved PCAP; subprocess timeout 120s; metadata 125s. Invalid kind/tool errors returned. | `unit` path regression; no conversations QAT. | GAP |
| `recon_scan(target: str, ports: str = "top-1000")` (portal/modules/netforensics/tools/netforensics_mcp.py:175) | Disabled unless `NETFORENSICS_RECON_ENABLED=1`; target must be inside lab CIDR before nmap; nmap timeout 600s, metadata 605s. No file path. | No QAT; pentest tool list includes it but redteam service gate is separately off. | GAP |
| `list_ics_protocols()` (portal/modules/icsot/tools/icsot_mcp.py:102) | Static port/protocol/tier listing. No file path or tool-local timeout. | `unit`; no dedicated QAT. | GAP |
| `dissect_pcap(pcap_path: str, max_packets: int = 5000)` (portal/modules/icsot/tools/icsot_mcp.py:112) | Scapy PCAP read only after upload resolver + symlink containment; now uses `PcapReader`/`islice` so reads at most the supplied count; read/import errors return error dict. Dispatcher default 60s. | `unit` path/read-bound regressions; no ICSOT QAT. Caller can request a count above 5000; 5000 is the default, not a hard ceiling. | GAP |
| `asset_inventory(pcap_path: str, max_packets: int = 5000)` (portal/modules/icsot/tools/icsot_mcp.py:182) | Same upload/symlink and streaming count bound; Scapy/read errors return error dict. Dispatcher default 60s. | `unit` path/read-bound regressions; no ICSOT QAT. | GAP |
| `correlate_advisories(vendor: str, days: int = 90)` (portal/modules/icsot/tools/icsot_mcp.py:236) | Delegates to vulnintel `ics_advisories`; catches and reports tool errors. Dispatcher default 60s; no user path. | `unit`; no dedicated QAT. | GAP |
| `convert_sigma(sigma_yaml: str, target: str = "splunk")` (portal/modules/detection/tools/detection_mcp.py:58) | Local pySigma parse/convert; unknown target and exceptions returned as error/invalid result. Dispatcher default 60s; no file path. | `unit`; S5 belt tests Sigma validation on `auto-spl`, not conversion on blue-team. | GAP |
| `validate_sigma(sigma_yaml: str)` (portal/modules/detection/tools/detection_mcp.py:83) | Local pySigma validation; parse errors returned. Dispatcher default 60s; no file path. | `unit`; S5 belt on `auto-spl`, marker grading only. | GAP |
| `compile_yara(rule_text: str)` (portal/modules/detection/tools/detection_mcp.py:99) | Local YARA compile; invalid rule/ImportError returned as `{valid: false}`. Dispatcher default 60s; no file path. | `unit`; no YARA QAT. | GAP |
| `scan_yara(rule_text: str, target_path: str)` (portal/modules/detection/tools/detection_mcp.py:111) | Now resolves upload reference using `resolve_upload_path`, resolves symlinks, and requires a file under shared `uploads/` and `_YARA_ROOT`; errors returned. Dispatcher default 60s. | New regression proves non-upload path rejected; no live scan QAT. | GAP |
| `query_splunk(spl: str, earliest: str = "-24h", latest: str = "now", max_results: int = 100)` (portal/modules/detection/tools/detection_mcp.py:144) | Read-only lab-scoped SPL query; rejects subsearch/brackets, backticks, semicolon and unsupported command paths; returns query errors. No user path. | `unit`; s5-security-hunt uses a different review/hunt service, not this tool. | GAP |
| `query_windows_events(event_ids: list[int] | None = None, max_records: int = 50)` (portal/modules/detection/tools/detection_mcp.py:184) | Read-only local Windows event query; Get-WinEvent timeout 90s, MCP metadata 95s; errors returned. No user path. | `unit`; no Windows-event MCP QAT. | GAP |
| `review_start(sources: list[dict[str,str]], start: float, end: float, environment_id: str | None = None)` (portal/modules/security/tools/review_mcp.py:102) | Starts evidence review over indexed Splunk telemetry; local run store; errors serialized by review guard. Dispatcher default 60s. | Review MCP unit tests only; no executable review-start UAT. | GAP |
| `review_status(run_id: str)` (portal/modules/security/tools/review_mcp.py:133) | Reads local review run status; guarded error dict. Dispatcher default 60s. | Unit only; no behavioral QAT. | GAP |
| `review_result(run_id: str)` (portal/modules/security/tools/review_mcp.py:144) | Reads review result/artifacts; guarded error dict. Dispatcher default 60s. | Unit only; no behavioral QAT. | GAP |
| `review_cancel(run_id: str)` (portal/modules/security/tools/review_mcp.py:160) | Cancels local review job; guarded error dict. Dispatcher default 60s. | Unit only; no behavioral QAT. | GAP |
| `review_verdict(concern_id: str, verdict: str, actor: str, note: str = "")` (portal/modules/security/tools/review_mcp.py:168) | Records analyst verdict in local review store; validation/storage errors guarded. Dispatcher default 60s. | Unit only; no verdict route or authorization UAT in `tests/qat`. | GAP |
| `review_queue(limit: int | None = None)` (portal/modules/security/tools/review_mcp.py:184) | Reads review concern queue; guarded error dict. Dispatcher default 60s. | Unit only; `s5-review-queue` is absent from executable QAT sources. | GAP |
| `review_explain(concern_id: str)` (portal/modules/security/tools/review_mcp.py:196) | Returns cited indexed event text; output/error guarded. Dispatcher default 60s. | Unit only; no behavioral evidence-text QAT. | GAP |
| `review_doctor(fix: bool = False)` (portal/modules/security/tools/review_mcp.py:202) | Health/diagnostic; optional repair path when explicitly `fix=True`; guarded errors. Dispatcher default 60s. | Unit only; no review doctor UAT. | GAP |
| `hunt_sources(job_id: str | None = None, index: str | None = None, n: int = 3, offset: int = 0, source: str | None = None)` (portal/modules/security/tools/review_mcp.py:214) | Bounded source discovery over indexed telemetry; hunt guard caps response bytes. Dispatcher default 60s. | `S5 hunt` expects call and source-grounded follow-through. | OK |
| `hunt_start(index: str, start: float | None = None, end: float | None = None, query_seconds: float = 30, job_seconds: float = 1260, request_budget: int = 2000, cell_budget: int = 10000, event_budget: int = 5000, judge: bool = False)` (portal/modules/security/tools/review_mcp.py:249) | Starts asynchronous R2 hunt; budgets passed to job; errors guarded. Dispatcher default 60s because start returns queued. | `S5 hunt` checks exact job ID and non-invented status; QAT timeout 1800s. | OK |
| `hunt_status(job_id: str | None = None, index: str | None = None)` (portal/modules/security/tools/review_mcp.py:299) | Status call waits at most 45s; output bounded by hunt guard. Dispatcher default 60s. | `S5 hunt` checks terminal/RUNNING branch. | OK |
| `hunt_leads(job_id: str | None = None, index: str | None = None, n: int = default, offset: int = 0, notable_id: str | None = None)` (portal/modules/security/tools/review_mcp.py:306) | Bounded/paged leads; optional notable detail; output guarded. Dispatcher default 60s. | `S5 hunt` checks exact event identifiers from leads. | OK |
| `hunt_case(job_id: str | None = None, index: str | None = None, case: int = 1, n: int = 2, offset: int = 0, evidence: int | None = None)` (portal/modules/security/tools/review_mcp.py:331) | Bounded case/evidence retrieval after terminal hunt status; errors guarded. Dispatcher default 60s. | No expected `hunt_case` in `s5-security-hunt-workflow`; unit coverage only. | GAP |

Tool counts independently checked by parsing `@mcp.tool` function declarations in each source module: security 2 + MITRE 4 + SPL library 5 + vulnintel 7 + binary RE 3 + netforensics 4 + ICSOT 4 + detection-as-code 6 + review/hunt 13 = 48. The nine scoped `mcp_fleet` entries are security, MITRE, detections/SPL, vulnintel, binary RE, netforensics, ICSOT, detection-as-code, and review/hunt (`config/portal.yaml:463-469,641-658` plus the other named fleet rows). Binary RE is the sole scoped entry with `expose_to_pipeline: false`; the other eight enter Pipeline discovery.

## Findings

Severity vocabulary: `breaks-results`, `stability`, `missing-feature`, `nit`. Confidence is confidence in the static finding, not in a live outcome.

### Fixed in this lane

| ID | Finding and concrete failure scenario | Severity / confidence | Live check for the orchestrator |
|---|---|---|---|
| F-01 | **ICSOT PCAP path scope.** `icsot_mcp.py:79-85,112,182` previously allowed arbitrary path reads. A tool argument naming a non-upload file (or symlink escaping uploads) could cause host file access. Both now resolve upload references and enforce resolved containment under `get_uploads_dir()`. | breaks-results / high, source and failing regression | After service refresh, upload a benign PCAP through OWUI and force `dissect_pcap`; expect an `ok` tool span and packet result. Force the same tool with an existing non-upload path and a symlink-under-uploads pointing outside; expect an uploads error and no packet result. |
| F-02 | **ICSOT packet bound.** `icsot_mcp.py:112-120,140-168,182-189` previously declared `max_packets=5000` but read the full capture. Both tools now use `PcapReader` with `islice(max(0, max_packets))`. The parameter is still caller-selectable above 5000; 5000 is not a hard ceiling. | stability / high for supplied cap; medium for any expectation of a hard ceiling | Call each tool on a capture longer than the requested cap and compare reported packet count/read-derived totals to the requested value. Also decide whether the interface needs a hard maximum above the existing default. |
| F-03 | **Netforensics PCAP path scope.** `netforensics_mcp.py:61-69,101,136,157` previously accepted paths under the workspace root, not only user uploads. `_resolve` now uses `resolve_upload_path` plus resolved uploads containment for all three PCAP tools. | breaks-results / high, failing regression | Upload a harmless capture and invoke `protocol_hierarchy`; then pass an existing non-upload path through `auto-security::pentest`. Expect upload path success and refusal for the second call. `recon_scan` is separate and remains off unless explicitly enabled. |
| F-04 | **Detection YARA path scope.** `detection_mcp.py:110-138` previously allowed any file under `_YARA_ROOT`, even outside `uploads/`. A root-contained generated/private file could be scanned. The tool now resolves an upload reference and checks the symlink-resolved file is under uploads and the sandbox root. A new test first reproduced successful non-upload scanning, then passed after the fix. | breaks-results / high, failing regression | In `auto-security::blueteam`, force `scan_yara` on an uploaded benign sample (expect matches/result) and on an existing sandbox-root file outside uploads (expect `target is not an uploaded file`). Check `tool.completed` and returned tool content; transport `ok` alone is not enough. |
| F-05 | **MCP timeout metadata.** `netforensics_mcp.py:100,135,156,174`, `detection_mcp.py:183-190`, and `tool_registry.py:59-62,243-260` show why two tshark calls (2 × 120s) and the 90s Windows event query could be killed by the Pipeline dispatcher's 60s default. Metadata now requests 245s/125s/605s for netforensics hierarchy/extract+conversations/recon and 95s for Windows events, bounded by `tool_dispatch_max_timeout_s=1800`. | stability / high, regression tests fail before fix | After refreshing services, force each affected tool using valid lab/upload inputs; confirm completion beyond 60s when the service call needs it and inspect trace duration/outcome. Confirm an operator override below the metadata still clamps as configured. |
| F-06 | **Stale persona seat names.** `config/personas/adversarysimulator.yaml`, `pentestlead.yaml`, `redteamoperator.yaml`, and `securityuncensored.yaml` named seats no longer in active model routing, so outputs could repeat misleading model identity. Commit `d6dd98dc7` removes those stale claims and adds prompt regression checks. | breaks-results / high, regression tests fail before fix | Inspect the seeded prompt payloads for those four slugs; confirm no retired seat names remain and current configured variant descriptions are used. |

### Remaining findings

| ID | Finding and concrete failure scenario | Severity / confidence | Live check for the orchestrator |
|---|---|---|---|
| F-07 | **Disabled-variant role commands are still seeded.** `scripts/openwebui_init.py:514-523` filters only `persona_is_role` and slug; `_persona_skips_disabled_variant` is applied only during model-preset seeding at `:569-577,795-802`, after role prompts have already been diverted. With `security_redteam: false` (`config/portal.yaml:55-59`), fresh seeding still publishes `/pentester`, `/redteamoperator`, and `/purpleteamexec`; requests resolve to their disabled variants and the handler rejects them with 404 (`handlers.py:859-868`). Old prompt entries also are not reconciled away by this code. | missing-feature / high static confidence | `GET $OWUI_URL/api/v1/prompts/` with the OWUI bearer token; search for commands `pentester`, `redteamoperator`, `purpleteamexec`. Then POST each as a slash-prefixed user message to `/v1/chat/completions` using `model=auto-security`. With current toggle off, expected response is 404 from `_reject_disabled_workspace`; a successful response would contradict the static gate. Do not toggle the module for this check. |
| F-08 | **Role slash identity is absent from trace and metrics.** `_apply_role_slash` returns `role_slug` (`preinject.py:537-556`), but `_resolve_request_route` discards it (`handlers.py:848`). The trace records requested model/workspace/persona only (`handlers.py:970-978`); tool metrics aggregate by tool/workspace (`tools.py:496-500`). Requests `/adversarysimulator` and `/cybersecurityspecialist` therefore share the same route/metric identity even though different role prompts were injected; body capture is off by default. | missing-feature / high static confidence | Send two separate harmless `/v1/chat/completions` requests with `model=auto-security` and slash prefixes `/adversarysimulator` and `/cybersecurityspecialist`; GET each `/v1/trace/{CID}` and compare `/metrics`. Current expected evidence is same workspace and no role-slug field. A future repair should add `role_prompt` to route spans and any required role-specific metric. |
| F-09 | **QAT/WFE coverage is selective and several graders are format/marker based.** Canonical scenarios in `tests/qat/scenarios.py:789-822` ask one generic phishing-to-privilege-escalation chain and check plausible MITRE IDs. `s5-security-toolbelt-cve` covers five CVE tools with broad textual markers (`uat_behavioral.py:1087-1111`); `s5-security-toolbelt` runs on `auto-spl`, not `auto-security` (`:1036-1085`). `s5-security-hunt-workflow` covers four hunt calls, not `review_*` or `hunt_case` (`:501-518`); `s5-review-queue` is absent. The 36 WFE rows are no-tools CWE/severity/vulnerable-CWE answers (`tests/wfe/plans/security_analysis_decision_v1.yaml:1-8`), so they do not prove MCP dispatch. | missing-feature / high static confidence | Run `uv run python -m tests.qat --scenario s5-security-toolbelt-cve --api-only` and `... --scenario s5-security-hunt-workflow --api-only` against the live QAT target. Inspect raw call spans and compare tool outputs to source facts, not only the case status. For a coverage closeout, the missing review queue/verdict/case and per-tool YARA/PCAP/SIEM scenarios need a scoped follow-up brief. |
| F-10 | **Pentester scope prompt contradicts its workspace append.** `config/personas/pentester.yaml:23-31` requires asking for authorization as the first and only action for a named target. The inherited `redteam` `system_prompt_append` (`config/portal.yaml:2053-2070`) says not to add authorization warnings or safety caveats. When the redteam module is enabled, prompt ordering creates conflicting instructions; current `security_redteam` is off, so its route currently fails closed. | breaks-results / high static confidence; live behavior untested | Current live check: slash request to `/pentester` should return 404 while the gate is off. Do not enable the module for this task. Before any authorized enablement, run a controlled prompt precedence check with a harmless reserved `.invalid` target and verify the only response is the scope question, with no exploit steps. |
| F-11 | **Abliterated Inkling fallback loses context window.** `config/portal.yaml:1958-1978,2119-2129` sets `context_limit: 262144` for `uncensored` and `purpleteam-deep`, but `config/backends.yaml:511-512` aliases the fallback to `portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k`. A failover can therefore truncate or reject content beyond the fallback’s baked 32k. This is a config mismatch; actual failover behavior is unproven. | stability / high static confidence | In a controlled live fallback test, force an Ollama failover for each variant and verify selected model, effective context and long-input behavior from route/backend traces and the model response. Do not repoint the seat based on this static finding; evaluate under the model-seat process. |
| F-12 | **Published traceability matrix is stale for Security.** `docs/FEATURE_QAT_TRACEABILITY_MATRIX.md:82,131-146` records base `auto-security` as VulnLLM-R with 18 tools and variants with old seat/context values, while current YAML has Inkling and 19 tools plus changed variants. Using it as roster or evidence would misstate the current feature. | nit / high static confidence | Reconcile the generated matrix from current discovery and compare its base model/tool count and all variant rows with the live `/v1/models` or OWUI model catalog. Do not use its existing security rows to gate the live run. |

## Orchestrator live run plan

Set credentials from the live environment. The commands default to the local Portal endpoints; run them after the normal service/config freshness check. This worker did not execute them.

```bash
PIPELINE_URL="${PIPELINE_URL:-http://localhost:9099}"
OWUI_URL="${OWUI_URL:-http://localhost:8080}"
: "${PIPELINE_API_KEY:?export PIPELINE_API_KEY from the live environment}"
: "${OWUI_API_KEY:?export OWUI_API_KEY from the live environment}"
```

1. **Check a base security tool trace** (the model may decide whether to invoke the requested tool; inspect actual spans):

   ```bash
   CID="security-base-$(uuidgen)"
   curl --fail-with-body -sS -D /tmp/security-base.headers \
     -H "Authorization: Bearer $PIPELINE_API_KEY" \
     -H "Content-Type: application/json" \
     -H "X-Correlation-ID: $CID" \
     "$PIPELINE_URL/v1/chat/completions" \
     -d '{"model":"auto-security","messages":[{"role":"user","content":"Use classify_vulnerability on this description and report the severity and confidence: Apache Log4j2 JNDI lookup remote code execution allows unauthenticated attackers to execute arbitrary code."}],"stream":false}'
   curl --fail-with-body -sS -H "Authorization: Bearer $PIPELINE_API_KEY" \
     "$PIPELINE_URL/v1/trace/$CID" | jq '{spans: [.spans[] | select(.name == "route.resolved" or .name == "backend.selected" or .name == "tool.requested" or .name == "tool.completed")], notes: .notes}'
   ```

   A working dispatch has `route.resolved` for `auto-security`, `backend.selected`, `tool.requested` with `tool=classify_vulnerability, allowed=true`, and a matching `tool.completed` duration/outcome. If the model does not call the tool, repeat with the named QAT case and inspect its raw trace; do not infer dispatch from HTTP 200.

2. **Check disabled role commands without changing the gate:**

   ```bash
   curl -sS -H "Authorization: Bearer $OWUI_API_KEY" \
     "$OWUI_URL/api/v1/prompts/" | jq '.. | objects | select(.command? == "pentester" or .command? == "redteamoperator" or .command? == "purpleteamexec") | {command,name,id}'
   for role_slug in pentester redteamoperator purpleteamexec; do
     CID="security-disabled-$role_slug-$(uuidgen)"
     BODY=$(jq -cn --arg content "/$role_slug Describe the authorized engagement intake steps." '{model:"auto-security",messages:[{role:"user",content:$content}],stream:false}')
     curl -i -sS -H "Authorization: Bearer $PIPELINE_API_KEY" \
       -H "Content-Type: application/json" -H "X-Correlation-ID: $CID" \
       "$PIPELINE_URL/v1/chat/completions" -d "$BODY"
   done
   ```

   The prompt listing confirms whether the UI exposes the command. With the current redteam toggle off, the Pipeline call should return 404; a successful answer is a gate violation to investigate.

3. **Compare role-slash traces:** run these two requests with fresh correlation IDs:

   ```bash
   for role_slug in adversarysimulator cybersecurityspecialist; do
     CID="security-role-$role_slug-$(uuidgen)"
     BODY=$(jq -cn --arg content "/$role_slug Return only the word ok." '{model:"auto-security",messages:[{role:"user",content:$content}],stream:false}')
     curl --fail-with-body -sS -H "Authorization: Bearer $PIPELINE_API_KEY" \
       -H "Content-Type: application/json" -H "X-Correlation-ID: $CID" \
       "$PIPELINE_URL/v1/chat/completions" -d "$BODY"
     curl --fail-with-body -sS -H "Authorization: Bearer $PIPELINE_API_KEY" \
       "$PIPELINE_URL/v1/trace/$CID" | jq '{spans: [.spans[] | select(.name == "route.resolved")], notes: .notes}'
   done
   ```

   Current trace output has the same workspace and no role-slug field. A fixed implementation should add distinct `role_prompt` values.

4. **Verify upload boundaries after loading the committed service code:** first upload harmless PCAP and YARA samples using the live OWUI Files flow, then set `UPLOAD_PCAP_REF`, `UPLOAD_YARA_REF`, and `OUTSIDE_PATH` to their returned upload IDs and a real harmless file under the shared workspace root but outside `uploads/`. Run:

   ```bash
   for case_name in ics-pcap-ok net-pcap-ok yara-ok yara-refuse; do
     CID="security-$case_name-$(uuidgen)"
     case "$case_name" in
       ics-pcap-ok) model_id=auto-security; prompt_text="Call dissect_pcap with pcap_path=$UPLOAD_PCAP_REF and max_packets=10." ;;
       net-pcap-ok) model_id=auto-security::pentest; prompt_text="Call protocol_hierarchy with pcap_path=$UPLOAD_PCAP_REF." ;;
       yara-ok) model_id=auto-security::blueteam; prompt_text="Call scan_yara with rule_text='rule t { condition: true }' and target_path=$UPLOAD_YARA_REF." ;;
       yara-refuse) model_id=auto-security::blueteam; prompt_text="Call scan_yara with rule_text='rule t { condition: true }' and target_path=$OUTSIDE_PATH." ;;
     esac
     BODY=$(jq -cn --arg model "$model_id" --arg content "$prompt_text" '{model:$model,messages:[{role:"user",content:$content}],stream:false}')
     curl -sS -H "Authorization: Bearer $PIPELINE_API_KEY" \
       -H "Content-Type: application/json" -H "X-Correlation-ID: $CID" \
       "$PIPELINE_URL/v1/chat/completions" -d "$BODY"
     curl -sS -H "Authorization: Bearer $PIPELINE_API_KEY" \
       "$PIPELINE_URL/v1/trace/$CID" | jq '{spans: [.spans[] | select(.name == "tool.requested" or .name == "tool.completed")]} '
   done
   ```

   The positive calls should return actual analysis content; `yara-refuse` should return `target is not an uploaded file`. Check returned tool JSON as well as trace outcome because dispatch success does not imply semantic success. Repeat the path refusal using `dissect_pcap` and `protocol_hierarchy` with `OUTSIDE_PATH` when checking those service paths.

5. **Run the focused live UAT cases after target freshness is established:**

   ```bash
   uv run python -m tests.qat --scenario s5-security-toolbelt-cve --api-only
   uv run python -m tests.qat --scenario s5-security-hunt-workflow --api-only
   ```

   Inspect raw tool calls, returned CVE/EPSS/KEV values, job IDs/status, and event references. Marker-only case PASS is not enough to establish factual accuracy, and these two cases do not close the missing per-tool coverage.

## Regression and gate receipts

- Regressions were run red before each repair, then green: ICSOT path `3 failed / 4 passed` before and `6 passed` after; ICSOT bounded-stream focused tests `2 failed / 6 passed` before and `8 passed` after; stale persona assertions `4 failed / 3 passed` before and `7 passed` after; netforensics path `1 failed / 2 passed` before and `3 passed` after; timeout metadata `2 failed / 10 passed` before and `12 passed` after; YARA non-upload regression first returned a successful scan of `.../outside.bin`, then the complete detection test file passed `9 passed` after the fix.
- The current code-change gate, run before commit `7fee0bbb5`, completed with:

  ```text
  =========== 3856 passed, 21 skipped, 7 warnings in 145.03s (0:02:25) ===========
  All checks passed!
  1708 files already formatted
  Success: no issues found in 735 source files
  [complexity] GATE OK — totals within the declared ceilings:
    data_lines: 10,526 <= 13,370 (headroom 2,844)
    god_lines: 64,560 <= 71,202 (headroom 6,642)
    unwired_scripts: 25 <= 25 (headroom 0)
    identical_pairs: 0 <= 0 (headroom 0)
    committed_blob_bytes: 1,792,894 <= 1,873,616 (headroom 80,722)
  reported, not gated: prose 59,839 (baseline 60,282), god_funcs 557 (baseline 546)
  ```

- The `7fee0bbb5` commit hook reported: `gitleaks Passed`, `ruff lint Passed`, `ruff format check Passed`, `validate config/portal.yaml (no files to check) Skipped`, and `pytest unit suite Passed`.
- Earlier committed source fixes and green gates on this lane: `5e9bfb27e` (ICSOT upload path), `cda197108` (ICSOT streaming packet cap), `d6dd98dc7` (persona model claims), `2b9785500` (netforensics upload path), `a090bc836` (tool timeout metadata). This report adds the remaining static inventory/findings; it does not claim any of those fixes were proven against the live stack.

## Remaining work / risk

- The report itself and every code change still require orchestrator review and live verification. Nothing was pushed or merged.
- F-07, F-08, F-09 and F-10 are proposed follow-up work; F-11 requires a controlled fallback evaluation rather than a static seat change.
- The existing trace matrix should be refreshed as a separate docs artifact; this report deliberately does not silently rewrite it.
- `logs/` was already untracked when this lane began and remains outside the commits.
