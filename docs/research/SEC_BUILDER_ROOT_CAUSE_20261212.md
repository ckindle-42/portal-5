# Why the security builder loses unseen leads · 2026-12-12

**Decision at 356df9cc7. Change retrieval before changing the judge.** No, the build does not know what a host can show. It counts mentions by source, then runs the same Windows questions regardless. More rows often buy evidence about peers. Keep deterministic reads, source confinement, cited identity and abstention. Replace the raw identity input, condition reads on observed sources, remove speculative peer expansion and require affirmative support for benign. No new planner or model turn. This narrows the design in docs/research/DECISION_SECURITY_ARCHITECTURE_20261211.md:31–42,225–229.

## Saved evidence and first failure

B = scripts/trials/sec_judgement_isolation.py. E = portal/modules/security/core/investigator/evidence_splunk.py. L, J and A followed by a case number mean coding_task/scratch/sec_eval19/build_cNN.log, build_cNN.json and answer_cNN.json respectively. Each table row cites its own L:1–23 (window, attribution, Q001–010), L summary lines below, J:5–10 and cited J rows, A:5 and the corresponding line of /Users/chris/projects/portal-5/coding_task/scratch/sec_eval_set/sealed/cases.jsonl (ID and label only for analysis). Local receipts stay private. No fresh live calls under coding_task/WORKER_CONTRACT.md:9–25.

**Two exact verdicts in 19** if benign-noisy counts as benign. One malicious hit in 11 compromised, c04 false benign, 16 insufficient, zero malicious on eight controls. Checked A:5 against each recorded gate and labels. L:3 and J lead_ip_attributions agree on 19 empty lists. That includes a literal IP and a domain, so this is not 19 failed host mappings. First means earliest observed loss relevant to the case. For host rows with a usable census the shared Q002 binding defect precedes the next specific failure shown. No claim that restoring one step proves the label.

|Case and result (M malicious, B benign, I insufficient)|First loss and next diagnostic receipt|Lead/kept|Queries / build seconds / pack tokens|L lines|
|---|---|---:|---:|---|
|c01 M|Control survives Q003–006 decode failures via Q008.011 FTP process (J01:2178–2194).|14/69|21 / 117 / 10494|46–49|
|c02 I|Census cut. Only collectd visible, 50 samples collapse to metadata Q002.001 (J02:20–21,389–403). Q003–006 all time out empty.|1/2|10 / 70 / 282|24–27|
|c03 I|Source mismatch. osquery_results becomes metadata Q002.001 ×100 (J03:20–21,575–589). Q003 control loses lead.|2/4|11 / 27 / 434|26–29|
|c04 B|Q002 cut, Q003–006 incomplete, then unjustified benign. See below.|23/288|34 / 198 / 29847|72–75|
|c05 I|Identity mismatch. HTTP and mail mentions, Q002.001 identifies a database host. No attributed party survives (J05:20–21,128–129,4346–4358). Verify identifier role before mapping.|0/281|30 / 153 / 30787|64–67|
|c06 I|Q002 binding then Q003–006 JSON decode failure. Fill omits all three compact entity rows.|0/135|21 / 112 / 63906|46–49|
|c07 I|Q002.001 LDAP sensor (J07:1807–1819), Q003–006 decode failure. Q008.001 survives.|4/276|19 / 114 / 33144|42–45|
|c08 I|Q002.001 SMB sensor (J08:1539–1551), Q003–006 decode failure. Only Q008.001 survives.|1/293|17 / 108 / 46114|38–41|
|c09 I|Q002 binding then Q003–006 decode failure despite endpoint census (J09:12–47). Q002.001 survives.|36/334|28 / 93 / 37279|60–63|
|c10 B|Control survives Q004 timeout with Q002.001–002 among retained leads.|19/67|22 / 106 / 9346|48–51|
|c11 I|Binding then projection/fill. Two entity rows omitted, only Q006.024 lead.|1/150|51 / 245 / 22462|106–109|
|c12 I|Binding then projection/fill. Four entity rows omitted, Q007 plus contacts and timing consume all slots.|0/150|58 / 271 / 26376|120–123|
|c13 I|Binding then projection/fill. Three entity rows omitted, only Q006.017 lead.|1/150|54 / 238 / 25001|112–115|
|c14 I|Binding then projection/fill. Four entity rows omitted, only Q005.001 lead. Q004 control also unsafe.|1/150|58 / 202 / 31817|120–123|
|c15 I|Source mismatch. ps and linux_secure visible, Q002.001 collapses 84 samples (J15:20–33,816–830), Q003–005 time out.|7/13|14 / 84 / 1346|32–35|
|c16 I|Partial census includes ps and linux_secure (J16:68–93). Q002 decode fails. Q006.001 survives.|4/23|17 / 121 / 2047|38–41|
|c17 I|Census decode fails outright. Q006.001 ps through service (J17:688–702). Do not inherit c16 coverage.|1/5|13 / 115 / 629|30–33|
|c18 I|Literal IP routed through Windows reads Q003–006. Q007.003 gives aggregate port and sensor, no process linkage (J18:2647–2664).|18/124|26 / 125 / 12261|56–59|
|c19 I|Domain omitted as party. Q002.008 contains the domain yet remains context (J19:1919–1939).|0/86|21 / 69 / 9040|46–49|

Additional retained-row anchors are J07:2805–2820, J08:2901–2916, J09:4377–4392, J10:1647–1692, J11:11167–11182, J13:11665–11680 and J14:13208–13223. Omitted IDs lack cells and relation (B:681–685). Losing Q002 rows is observable. Their probative value is unknown.

## What failed and what to change

Costs below are per lead. Query deltas count builder calls, excluding implicit control jobs (E:1719–1727,1745–1756). Seconds saved refer to recorded calls, not predicted net latency. For new calls budget 8 seconds of search each plus finalization and transfer (B:1390–1409, E:1492–1517, L06:8 shows 13.236 seconds). Token allocations are proposed ceilings within the existing pack, not measured improvements.

### 1. Identity input is structurally blind

Q002 is a bare quoted term. With _raw present E:32,1779–1785 restricts columns to time, index, sourcetype, host and raw. **None is an address field** in B:90–120. B:894–908,930–951,1318–1326 binds only that result. XML extraction comes later at B:484–509,548–553,1410–1415. Re-scoping accepts even an empty saved list at B:1014–1039. This explains the uniform miss without assuming the indexes lack addresses. Exact case-folding also misses short name versus FQDN (J04:5134–5146). A sensor host plus a client IP would be unsafe even if both were exposed.

Replace Q002 for hosts with an explicit, bounded table excluding _raw, returning endpoint name, local address, role, time and source from the same event. On botsv1/2/3 where XML exists (J06:20–33, J04:20–33, J09:44–45), check local outbound Sysmon network events with verified direction, computer and source address. [Microsoft documents event 3 and its optional collection](https://learn.microsoft.com/en-us/windows/security/operating-system-security/sysmon/sysmon-events). Otherwise check a named lease or interface assignment if present. Require unique name resolution within the index and interval. Split changing assignments by time, reject conflicts, preserve the evidence ID. Never infer ownership from a peer, observer or mere mention. Actual bindings in each index remain unverified. Replace one call with one, allow one fallback (+0–1, 0–8 s extra search, ≤500 tokens). Spend at most two source-specific reads per confirmed address (+2, 16 s, ≤1,500 tokens), replacing the eight per-IP steps implied by B:849–883.

### 2. Census measures mentions and the recipe ignores it

B:1309–1359 passes entity and IPs into B:818–883. The later estate count feeds follow-ups only. Searches also include lookback by default (E:242–244,932–937 and portal/modules/security/core/investigator/spl_time.py:227–231). J04:7–10,5798–5809 shows Q007.021 starting August 22 against an August 29 start. Set explicit case bounds, separating any historical comparison. Replace one host census with one indexed host/source count plus a bounded mention search when needed. [Splunk limits tstats WHERE to indexed fields and can omit null groups](https://help.splunk.com/en/splunk-enterprise/search/spl-search-reference/10.6/search-commands/tstats). Keep partial sources visible, retry a narrower census once on failure, leave missing coverage unknown (+0–1, 0–8 s, ≤250 tokens). Do not equate telemetry volume with endpoint coverage.

Replace Q003–006 where unsupported. Use one source-specific summary and one sample of distinct activities with original row references (2 versus 4 calls, 16 s budget, ≤2,000 tokens). The displaced calls cost about 34/10/43/37/36 s on c02/03/15/16/17 respectively (each L:8–15). Check collectd metric types for actual investigative content, osquery query names and result columns, Linux authentication outcomes by account and peer alongside process snapshots. Distinguish repeated failed logins from successful sessions and ensuing activity. If only metrics exist, abstain. For Windows constrain by source before XML extraction and return distinct parent, process, account and task changes over the interval, retaining examples across time. Keep c01's file-transfer process evidence. Preserve non-XML fields explicitly because B:498–509,548–575 discards unprojected content and merges equal projections across steps.

For c05 validate the exact identifier in structured login or application fields. For c19 extract exact DNS, HTTP or mail domain roles. For c18 use the literal IP as a party, then connect observed flows to endpoint processes by time and endpoints. B:48–89,990–1001 cannot match a domain embedded in a command line. Keep an email link distinct from a delivery or execution. Same two-read envelope per lead. Remove design-lead F1–F12 from general coverage (B:290–294,350–358,1423–1426). Record source, question, state and retained IDs instead, outside the prompt (zero calls, search seconds and prompt tokens).

### 3. Distinguish incomplete work from defective controls

* Keep TRUNCATED. Across L01–19 query lines (4 through two lines before each summary, plus the final query text), all 33 zero-row truncations report the 8 s stop and no control, also counted in J queries. L02:8 records 155,687 events scanned. B:917–924 counts returned rows. E:337–344,1679–1703 checks cuts before testing zero. Never translate a cut to absence. Surface failed questions to the judge even when no row exists (B:1690–1706,1803–1805). Zero calls or search time, ≤200 tokens.
* **Change completed-zero controls.** L03:8–13 drops the lead and joins alternatives as simultaneous terms. The 56,378 control cannot establish extraction failure on this lead. Zero for all account codes together cannot establish absence of each. See also L05:10–13, L14:10–11, L19:10–13. E:517–553 rebuilds from exact values and can lose a masked base. E:1740–1756 then trusts that count. Preserve the base, scope, alternatives and time in one equivalent raw control or return unknown for unsupported expressions. Replace one control with one (zero incremental calls, same time budget, zero additional tokens). Keep current index placement. Offline E:1196–1217 on L04:9,19 puts the index before the quoted term in both, unlike docs/findings/SEC_EVIDENCE_DIAGNOSIS_20261211.md:144–149.
* **Investigate response decoding separately.** L01,06–09:8–15, L16:6, L17:4,16 account for 23 JSONDecodeError receipts. E:209–211,1316–1323,1442–1459,1562–1569,1591–1594 cannot distinguish the failing response from these logs. No proof of malformed SPL, XML or a particular server fault. Record phase, status, content type, byte length and decode offset without bodies. Retry once with narrower time/source and explicit columns only if needed. Keep failure visible. Zero instrumentation queries, at most one retry per lead (+8 s, no extra prompt allowance).

### 4. Stop paying for unrelated peers

B:1203–1235,1349–1359 expands contacts before lead filtering. L12:24–115 contains 41 peer lookups totaling 189.1 of 270.9 s. L12:120–123 shows 929 raw pack rows, 150 retained, all context. L04:26–45 adds ten lookups costing 84 s. Delete these unbound lookups, retain attributable contacts. Savings are gross, and c12 already omits 305 peer rows. B:35–37,602–612,637–685 skips the row ceiling below the token cap, otherwise reserves Windows steps and prioritizes contacts over entity samples. Apply both caps consistently, keep attribution and distinct lead activity first, then only context needed to interpret it. Zero new reads or search seconds. Target 12,000 base tokens, saving up to 51,906 versus c06 if filled to target. Measure the actual scoped prompt separately (B:1690–1706,1803–1812).

## c04 adjudication

**Retrieval missed relevant activity. The judge overclaimed benign.** No decisive compromise evidence identifiable in the 23 eligible rows. J04:5068–5426 shows routine-looking agent, browser, console and Office task activity, including Q005.003/.005 with the ClickToRun parent. Q007.021 and Q008.001 add aggregate or metadata (J04:5798–5809,5852–5866,6715–6729,7233–7247). L04:6–15 shows sampling and cuts, L04:72–75 no final omissions. Same window J19:7–10,1919–1958 shows Q002.008/.010, browser to Outlook mailto on this host on August 29, missing from J04 rows (J04:4897 onward). That establishes a missed pivot, not compromise. The decisive event's presence upstream is unresolved without a targeted read. A04:5–12 explicitly recognizes sampling, yet A04:198–211 accepts seven cited lead rows. B:2110–2145 checks citation count, not whether the evidence explains the activity. Require a cited positive explanation of the concerning activity and sufficient coverage of the relevant question for benign. Otherwise abstain. Zero additional calls or search seconds, budget ≤100 instruction tokens. Do not veto every partial pack indiscriminately (L10:6–15).

## Confirm on fresh runs

Freeze changes before rerunning all 19 unchanged inputs, one at a time. First verify the six diagnostic cases before judging. For c02 check for non-metric sources, c04 compare distinct processes and mail activity across both days, c06 verify response phases and endpoint rows, c12 inspect retained entity rows, c15 separate authentication outcomes, c19 verify domain-role citations. Record time-scoped binding IDs or explicit unknown per host in every index. Check control equivalence and distinguish omitted, timed out and completed empty. Compare calls including controls, wall time, lead/context counts and prompt tokens to the ledger. Keep model, prompt limit and windows fixed across comparisons. Reject cheaper packs that lose decisive evidence.

Require c01 malicious and c10 benign, zero malicious c10–17. Target c06–09 and c18 malicious with linked evidence, c04 at least insufficient until malicious is supported, c11–17 benign only with positive explanations. c02/03/05/19 should flip to malicious only if new sources establish compromise. Score every abstention as unresolved and report it separately from wrong verdicts. Inspect citations even on correct labels. No credit for guessing. These are acceptance targets, not predictions.

Orchestrator only, from this lane after implementing changes. Run in an idle evaluation slot. This reads original inputs from the packs, never passes labels, and creates a fresh directory. CLI and credential anchors B:34,1782–1786,2072–2089,2259–2276,2284–2293 and E:883–890,1866. The 65,536 prompt ceiling is a proposed allowance for the 64,000 build plus scope instruction, not a claim about the old environment.

```bash
uv run python - <<'PY'
import json, os, subprocess, sys, tempfile
from pathlib import Path
from dotenv import dotenv_values

src = Path("coding_task/scratch/sec_eval19")
dst = Path(tempfile.mkdtemp(prefix="builder_review_", dir=src.parent))
print(dst, flush=True)
env = os.environ.copy()
for k, v in dotenv_values("/Users/chris/projects/portal-5/.env").items():
    if v and (k.startswith("LAB_SPLUNK_") or k == "PIPELINE_API_KEY"):
        env[k] = v
env["SEC_MAX_PROMPT_TOKENS"] = "65536"
cli = [sys.executable, "scripts/trials/sec_judgement_isolation.py"]
first = [2, 4, 6, 12, 15, 19]
for i in first + [n for n in range(1, 20) if n not in first]:
    name = f"c{i:02}"
    old = json.loads((src / f"build_{name}.json").read_text())[0]
    pack = dst / f"build_{name}.json"
    with (dst / f"build_{name}.log").open("w") as log:
        subprocess.run(cli + ["build", "--index", old["index"], "--entity", old["lead"],
            "--start", old["window"]["start"], "--end", old["window"]["end"],
            "--max-pack-tokens", "64000", "--out", str(pack)], check=True, env=env, stdout=log)
    p = json.loads(pack.read_text())[0]
    print(name, len(p["queries"]), p["wall_seconds"], p["pack_tokens"],
          sum(r["relation"] == "lead" for r in p["rows"]), p["lead_ip_attributions"], flush=True)
for i in range(1, 20):
    name = f"c{i:02}"
    answer = dst / f"answer_{name}.json"
    subprocess.run(cli + ["answer", "--packs", str(dst / f"build_{name}.json"),
                    "--out", str(answer)], check=True, env=env)
    print(name, json.loads(answer.read_text())[0]["answer"]["verdict_gate"], flush=True)
PY
```
