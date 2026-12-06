---
id: unit-p5-roadmap-p5-fut-prompt-guard-inline
kind: what
title: "P5_ROADMAP \u2014 P5-FUT-PROMPT-GUARD-INLINE: Input-Side Injection Filter \u2014\
  \ PARKED (2026-12-06)"
sources:
- type: code
  path: portal/platform/inference/router/safety_guard.py
- type: code
  path: portal/platform/inference/router/handlers.py
- type: code
  path: portal/platform/inference/router/tools.py
- type: code
  path: portal/platform/inference/router/tool_repeat.py
- type: code
  path: portal/platform/inference/router/context_inject.py
- type: code
  path: portal/platform/inference/router/ollama_passthrough.py
- type: code
  path: portal/modules/orchestration/personal_policy.py
- type: code
  path: config/portal.yaml
- type: doc
  path: docs/research/IMPROVEMENT_20261205.md
  section: 2.6 Pipeline — input-side prompt-injection defense
- type: doc
  path: docs/reviews/safety_refusal_20261125.md
claims:
- probe: repo.symbol.exists
  path: portal/platform/inference/router/safety_guard.py
  symbol: check_body
  equals: true
- probe: repo.symbol.exists
  path: portal/platform/inference/router/safety_guard.py
  symbol: _injection_rule
  equals: true
- probe: repo.symbol.exists
  path: portal/platform/inference/router/safety_guard.py
  symbol: check_tool_result
  equals: true
- probe: repo.symbol.exists
  path: portal/platform/inference/router/handlers.py
  symbol: _parse_and_guard_body
  equals: true
- probe: repo.symbol.exists
  path: portal/platform/inference/router/tools.py
  symbol: _guard_tool_result
  equals: true
- probe: repo.symbol.exists
  path: portal/platform/inference/router/tool_repeat.py
  symbol: ToolRepeatGuard
  equals: true
- probe: repo.symbol.exists
  path: portal/platform/inference/router/context_inject.py
  symbol: inject_recalled_memory
  equals: true
- probe: repo.symbol.exists
  path: config/portal.yaml
  symbol: safety_guard_enabled
  equals: true
confidence: high
tags:
- docs
- verified-v1
---

- **Status**: PARKED (2026-12-06). No product code ships with this decision.

`P5-FUT-PROMPT-GUARD-INLINE` is PARKED: Portal adds no learned or statistical
prompt-injection filter to the request path, and no monitor-only classifier
shadow lane either. The input-side defense is deterministic and is wired at
HEAD. Layer B, `portal/platform/inference/router/safety_guard.py`, runs from
`_parse_and_guard_body` in `portal/platform/inference/router/handlers.py` as the
first step of route resolution — before persona resolution, auto-routing,
variant unpack and backend selection — from `_guard_tool_result` in
`portal/platform/inference/router/tools.py` on every tool result before the next
hop, and from `portal/platform/inference/router/ollama_passthrough.py` on the
native Ollama door. Its `_injection_rule` family refuses exfiltration of the
system prompt, hidden instructions and tool configuration
(`injection.exfiltration`, `injection.above`, `injection.whatis`,
`injection.override_reveal`) after `_normalise_text` folds homoglyphs and
leetspeak, and it reads a `<context>` or `<source>` block inside a system
message as untrusted retrieval rather than as operator text. A refusal answers in
the wire format the client asked for, stamps the `x-portal-safety-guard` header,
writes a `safety.decision` trace span carrying kind, rule, scope and source, and
increments `portal_safety_refusals_total`. The one switch is
`safety_guard_enabled` in `config/portal.yaml`, read through
`load_portal_config`.

Behavioural containment sits beside the matcher and is the reason a text
classifier would add little. `_select_explicit_required_tools` lets a model force
only a tool the user named, decided from the user's own words
(`own_user_text` in `portal/platform/inference/router/user_text.py`);
`format_tool_result_carry` bounds what a tool result carries into the next hop
and says so in-band when it drops one; `ToolRepeatGuard`
(`portal/platform/inference/router/tool_repeat.py`) lives for a single turn,
returns the earlier result instead of re-running a call, and withholds the tools
on a third identical request; `route_personal_task` in
`portal/modules/orchestration/personal_policy.py` picks the seat and a bounded
tool bundle deterministically, keeps read-only git and Proxmox tools out of the
confirm path while every write waits for one, and caps hops and schemas. Layer A
— the workspace system prompts in `config/portal.yaml` — backstops what the
matcher deliberately does not catch.

The evidence for parking is `docs/research/IMPROVEMENT_20261205.md` §2.6
(external sources read 2026-12-05) plus Portal's own history. The classifier
family posts strong numbers only on its own leak-free splits (toolwall: 99.7% TPR
at 1% FPR on DeBERTa-v3-base), while an independent evaluation of the same class
(toolwall-judge v0.2) misses most BIPIA content-shaping attacks and fires on
benign instruction-like text; the tuuf MCP firewall card reports 13.3–20.7% false
positives on security READMEs, and toolwall blocks roughly one paragraph in eight
lifted from Wikipedia security articles; AgentShield (arXiv 2605.11026) reaches
90.7–100% on the attacks a model actually obeys, with no false alarms, using
honeytools and parameter validation rather than text, and finds spotlighting
alone neutral or worse on most of the models it tried. Portal's everyday corpus
is security text — MITRE, Sigma, hunts, detections — so those false-positive
rates land on the platform's own workload, and Portal has already paid that cost
with a deterministic matcher: `docs/reviews/safety_refusal_20261125.md` records
Layer B refusing defensive sentences such as a Sigma rule for sarin precursors or
a firewall's internal configuration, and commit 3fab2e074 unwired the guard after
live QAT turns (QAT cfe67a16e) had legitimate `kb_search` and `compliance_ask`
results replaced by the injection refusal. Commit e6e1c6b28 rebuilt and rewired
it from those logs. A learned classifier in the same seat would be less auditable
than the regexes that already needed a revert, and its errors would not be
reproducible from the repo.

One boundary is recorded rather than closed: `inject_recalled_memory` and
`inject_retrieved_context` (`portal/platform/inference/router/context_inject.py`)
append recalled snippets to the system message after the body guard has run, so
Portal's own auto-injected retrieval is not re-scanned — memory recall is live,
the RAG injector stays behind `AUTO_RAG_ENABLED`. Retrieval a model asks for as a
tool is scanned: every freshly dispatched tool result passes `_guard_tool_result`,
a repeat returns the result that already passed it, and a client-supplied tool
message is scanned by the body guard.

The park reopens only on new evidence, and each trigger names the measurement
that would produce it.

- **R1 — a live turn where injected text changed behaviour.** A
  `GET /v1/trace/{correlation_id}` record showing a tool call or a write the user
  never asked for, reached through a tool result, retrieved context or a system
  message that Layer B passed. Reopens the behavioural axis — honeytools,
  parameter validation, provenance logging on the auto-injection path — not a
  text classifier.
- **R2 — a reproducible classifier evaluation on security-domain text.**
  Leak-free splits over the platform's own corpus class (MITRE, Sigma, detection
  prose) with a measured false-positive rate and published artifacts. Reopens a
  log-only shadow lane first: the classifier records and never blocks, and its
  would-be refusals are read against real traffic before anything enters the
  request path.
- **R3 — a measured error rate for the deterministic layer itself.** Dated false
  positives or misses for `_injection_rule` on live traffic. Reopens rule work
  inside `safety_guard.py`, which is auditable and revertible; it is not an
  argument for a classifier.

Constraints on anything that reopens this: the Pipeline stays stateless, so a
filter reads the request body and nothing remembered about a user; MCP servers
stay independent services with no `portal.platform.inference` import; the switch
is a `config/portal.yaml` key read through `load_portal_config`, shaped like
`safety_guard_enabled`, or a `modules:` entry when the work is feature-sized; no
model name is hardcoded in Python; and it stays dark until a live run on the real
stack has proven it. This entry records a decision and ships no code.

## Why

A park needs the same rigor as a build: with the evidence and the reopen triggers
unwritten, the item is re-proposed every research cycle and re-argued from
memory. The published classifier numbers justify the doubt, but Portal's own
revert is what settles it — the deterministic matcher already refused real
security work, was unwired by operator decision, and had to be rebuilt from live
logs, so a less auditable statistical layer in the same seat would repeat a cost
the platform measured rather than guessed. Recording the boundary that stays open
keeps the park honest instead of claiming a defense that does not exist, and
naming the measurements that would reopen it turns "no" into a falsifiable claim
rather than a preference.
