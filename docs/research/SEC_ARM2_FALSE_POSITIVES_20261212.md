# Security Arm 2 False Positives Diagnosis (`c15`, `c16`, `c17`)

Date: 2026-12-12  
Scope: Comparison of Arm 1 (`cb9e52346`, `/Users/chris/projects/portal-5-secjudge-arm1/coding_task/scratch/builder_review_wrongfix_20261212/`) vs. Arm 2 (`3258bc09c`, `/Users/chris/projects/portal-5-secjudge-arm2/coding_task/scratch/builder_review_ledger_20261212/`) for `c15`, `c16`, `c17`, against sealed reference rationale (`/Users/chris/projects/portal-5/coding_task/scratch/sec_eval_set/sealed/{cases,adjudication}.jsonl`) and `scripts/trials/sec_judgement_isolation.py`.

## 1. Per-Case Comparison (Arm 1 vs. Arm 2 vs. Sealed Reference)

| Case | Lead & Window | Arm 1 Verdict (`original`) | Arm 2 Verdict (`original`) | Decisive Arm 2 Rows (`facts` citations) | Arm 2 Ledger States (`L001`–`L020`) | Sealed Reference Benign Rationale |
| --- | --- | --- | --- | --- | --- | --- |
| `c15` | `eridanus`, `2017-08-24` | `benign` (`benign`) | `malicious` (`malicious`) | `Q022.034` (982 failed `root` SSH from `58.242.83.20`), `Q022.031/030/029/028/026/023/024/021/020/019/012–017/005/006`, `Q015.003`, `Q032.011` (`163.172.19.174`, 106 phpMyAdmin enum paths); also cites clean `ps` (`Q023.*`), VPC-only flows (`Q027–Q031`), `lastlog` (`Q026.*`) | 15 `resolved`, 2 `omitted` (`L007` `other_activity`, `L009` `stream:ip,stream:tcp` via `member_cap`), 3 `unavailable` (`L005`, `L006`, `L008`, all `unavailable_valid=True`); `open_question_ids=["L007","L009"]` | 1,011 `Failed password` events from 9 internet IPs; 0 `Accepted password`/`publickey` in August; clean `ps` (`Splunk_TA_nix`, `sshd`, `auditd`, `mysqld_safe`); outbound solely Splunk forwarder `52.40.10.231:9997`. |
| `c16` | `gacrux`, `2017-08-24` | `malicious` (`malicious`) | `malicious` (`malicious`) | `Q022.039` (1,480 failed `root` SSH from `116.31.116.17`), `Q022.038` (692 aggregated failed `root` SSH), `Q022.034/035/036/031` (`root` failures), `Q022.005/011/019` (`support`/`vyos`/`admin` failures) | 14 `resolved`, 2 `omitted` (`L007` `other_activity`, `L010` `stream:tcp,stream:mysql,stream:http` via `member_cap`), 4 `unavailable` (`L005`, `L006`, `L008`, `L009`, all `unavailable_valid=True`); `open_question_ids=["L007","L010"]` | 2,039 `Failed password` events from 17 sources; 0 accepted logins, 0 `auditd` exec/webshell/SQLi/`45.77.65.211` events inside `08-24` window; outbound solely `52.40.10.231:9997` (caveat: earlier `08-16` compromise in `c05`). |
| `c17` | `gacrux`, `2017-08-21` | `insufficient` (`insufficient`) | `malicious` (`malicious`) | `Q023.002/003/006/007/010/012` (failed `sshd` from `80.59.61.107`, `201.147.64.225`, `58.56.184.242`, `74.194.6.5`, `218.65.30.122`, `116.31.116.52` against `vyos`/`jsclient`/`admin`/`root`), `Q033.001/002/008` (inbound flows from same IPs) | 15 `resolved`, 2 `omitted` (`L007` `other_activity`, `L009` `stream:tcp,stream:http` via `member_cap`), 3 `unavailable` (`L005`, `L006`, `L008`; `L008` `field_census_missing` has `unavailable_valid=False`); `open_question_ids=["L007","L008","L009"]` | 291 `Failed password` events from 5 sources; 0 accepted logins, 0 compromise indicators, 0 outbound `stream:tcp` flows inside `08-21` window (same `c05` `08-16` caveat). |

Note: In Arm 1, `c17` returned `insufficient` (not `benign`), and `c16` was already `malicious`; Arm 2 flipped `c15` (`benign` → `malicious`) and `c17` (`insufficient` → `malicious`), and kept `c16` as `malicious`.

## 2. Pack Content & Decisive Benign Explanation Check

1. **Arm 1 and Arm 2 packs have identical `rows`**:
   - `c15`: `226` rows in both (`same_ids=True`, `0` content diffs).
   - `c16`: `312` rows in both (`same_ids=True`, `0` content diffs).
   - `c17`: `236` rows in both (`same_ids=True`, `0` content diffs).
   - Builder row selection did **not** cause the Arm 1 → Arm 2 regression.

2. **Decisive benign evidence was present in all three Arm 2 packs**:
   - **No successful auth**: Every auth row in `c15` (19 rows), `c16` (46 rows), and `c17` (19 rows) has `outcomes="failure"`; zero rows show `accepted` or `success` logins.
   - **Normal host processes**: `ps` rows (`Q023.*` in `c15`/`c16`, `Q024.*` in `c17`) show `Splunk_TA_nix` collection scripts and standard daemons (`sshd`, `auditd`, `mysqld`, `httpd`).
   - **Splunk forwarder egress**: `52.40.10.231` is present in all three packs (`Q032.007` in `c15`, `Q031.013`/`Q031.038` in `c16`, `Q032.001`/`Q033.012` in `c17`), even though `stream:tcp` itself was capped (`state="omitted"`, `reason="member_cap"` via `_register_question` at `scripts/trials/sec_judgement_isolation.py:2158-2163`).
   - Arm 1 `c15` already used these same rows to reach `benign`.

## 3. Cause Classification

1. **Primary cause — Judge behaviour (inbound-noise-as-malicious conflation) amplified by ledger prompt framing (`_prompt`, `scripts/trials/sec_judgement_isolation.py:3095-3128`)**:
   - **Conflating failed inbound scans with a malicious host**: Neither the base prompt nor `scope_instruction` (`:3097-3108`) distinguishes unsuccessful inbound internet scanning/brute-force attempts from a compromised or malicious host. In Arm 2 `c15` `fact[10]`, the judge explicitly states: *"Interpretation (not directly observed): the combination of high-volume, multi-source, multi-username sshd failures plus automated database-admin path enumeration is attack activity directed at eridanus rather than legitimate administrative use; the rows do not show any successful authentication."* Arm 1 already exhibited this on `c16`.
   - **Ledger prompt framing (`:3109-3126`)**: The only prompt difference between Arm 1 and Arm 2 is `ledger_instruction` + `ledger_block` (`+1,616` to `+1,844` prompt tokens). It lists `omitted` (`L007`, `L009`/`L010` with `reason="member_cap"`) and `unavailable` (`L005`, `L006`, `L008`) questions and requires the judge to mark them `"status": "open"`. Combined with `scope_instruction` (`:3101-3105`)—which requires `benign` to have a positive explanation and zero failed/truncated questions while `malicious` only requires cited lead rows—explicitly surfacing open/omitted gaps pushed the judge away from `benign` (`c15`) and `insufficient` (`c17`) toward `malicious`.

2. **Secondary (structural) cause — Gate asymmetry (`_apply_verdict_gate`, `scripts/trials/sec_judgement_isolation.py:3927-3945`)**:
   - `_apply_verdict_gate` did **not** flip `c15`, `c16`, or `c17` in Arm 2: `verdict_gate.original_verdict` was already `"malicious"` from the model in all three cases.
   - However, the gate is asymmetric: `malicious` is gated only on `no_lead_evidence` (`:3927-3929`), whereas `benign` is downgraded to `insufficient` on `omitted_ids` (`benign_with_omitted_questions`, `:3940-3942`) and `gap_ids` (`benign_with_open_questions`, `:3943-3945`). Because `member_cap` (`:2158-2163`) leaves `L007` and `L009`/`L010` in `omitted_question_ids` for all three cases, **no `benign` verdict could pass `_apply_verdict_gate` on these packs** even if the judge returned `benign`.

## 4. Smallest Change to Test & Confirming Live Check

- **Smallest change**: Add one sentence to `scope_instruction` in `_prompt` (`scripts/trials/sec_judgement_isolation.py:3097-3108`) defining the inbound-noise boundary:
  > *"Inbound scanning or failed authentication attempts with no accepted login and no host-side or outbound compromise evidence are benign background noise, not a malicious host."*
- **Live check**: Re-run `scripts/trials/sec_judgement_isolation.py answer` against the existing Arm 2 `build_c15.json`, `build_c16.json`, `build_c17.json` packs (plus `build_c05.json` as a true-positive guard).
- **Pass criterion**: On `c15`, `c16`, and `c17`, `answer.verdict_gate.original_verdict == "benign"` (and `answer.verdict != "malicious"` — `answer.verdict` is expected to be `"insufficient"` with `verdict_gate.reason == "benign_with_omitted_questions"` while `L007`/`L009`/`L010` remain `member_cap`-omitted, isolating the judge/prompt fix from the gate's `member_cap` rule), while `c05` remains `malicious`.
