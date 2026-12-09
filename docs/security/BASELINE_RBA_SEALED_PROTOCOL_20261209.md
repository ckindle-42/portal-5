# Baseline RBA sealed protocol — preregistered 2026-12-09

This protocol was fixed before any sealed event export or label-value read. No sealed
events or label values were read while writing it. Eligible inputs are selected only by
index metadata; labels do not select inputs or alter the baseline.

For Windows runs, the run window is the full metadata span of the selected sources:
`earliest` is the minimum `firstTime` and `latest` is one second after the maximum
`lastTime` returned by `| metadata type=sources index=<index>`. CloudTrail uses the
corresponding `sourcetypes` metadata. Exact source values or sourcetype names and their
metadata rows are saved in the runner result. Only the inputs listed below may be passed
to `run.py`.

| Proof set | Eligible inputs from metadata only | Unit and ground-truth path |
|---|---|---|
| `hb_ait_wheeler` | The metadata source whose events are Sysmon Operational and the metadata source whose events are the Windows Security channel; choose both from `| metadata type=sources` and record the returned values verbatim. `pan:traffic` may be used only by the existing propagation step if sourcetype metadata lists it. | Host; `/Volumes/data01/portal5_hunt/corpora/ait_lds_v21/wheeler_ingest/keys.jsonl` |
| `hb_cloudobs_aws` | AWS CloudTrail sourcetype supported by `load_cloudtrail.py`, chosen from `| metadata type=sourcetypes`; no other input. | API principal from the preserved CloudTrail identity precedence; `/Volumes/data01/portal5_hunt/corpora/hunt_bed/cloudobs_aws_ingest/keys.jsonl` |
| `botsv1` | The metadata source whose events are Sysmon Operational and the metadata source whose events are the Windows Security channel; choose both from `| metadata type=sources` and record the returned values verbatim. `pan:traffic` is eligible for propagation only if sourcetype metadata lists it. Web, IDS, and other network inputs are outside this baseline. | Host; `portal/modules/security/core/review_eval/bots_truth_key.json` (dataset-scoped key; confirm the BOTSv1 entry when labels are opened) |
| `hb_kyoushi_s1` (proposed unseen set) | The metadata source whose events are Sysmon Operational and the metadata source whose events are the Windows Security channel; choose both from `| metadata type=sources` and record the returned values verbatim. No source-family expansion. | Host; `/Volumes/data01/portal5_hunt/corpora/hunt_bed/kyoushi_s1_ingest/keys.jsonl` |

`hb_kyoushi_s1` is proposed because the lab inventory records it as a distinct, held
index with an out-of-band key and it was not among the preserved baseline's botsv2/botsv3
runs. It is a new index for this baseline, not a claim of a new publisher or telemetry
family. Its key schema fields were inspected without reading any values.

The three JSONL key schemas inspected for this protocol were `digest`, `host`, `labels`,
`line`, `source` for Wheeler and Kyoushi, and `action`, `attack`, `digest`, `file`,
`stream` for CloudObs. No rows or values were inspected. The BOTS truth JSON schema fields
are `citations`, `dataset`, `entities`, `note`, `sourcetypes`, and `technique`; its values
were not inspected. If the named BOTSv1 entry is absent when labels are opened, report
that set as `not covered` until an authoritative key path is supplied.

## Fixed scoring

1. Use the baseline's unchanged entity score and order. The flag cut is exactly
   `max(5, 3 * median(all entity scores))`, as used by `propagate.py`; do not refit it.
2. Report `true entities flagged / total true entities`, where each entity is distinct
   by the unit in the table and true labels are joined only after the baseline result is
   frozen. Also report false flags as the count of flagged entities absent from truth.
3. Report the rank of the first true entity in the complete baseline ranking. An absent
   true entity is `unranked`, not rank zero.
4. Where a key labels a C2 or exfiltration destination, report its rank in the preserved
   propagation output. `propagate.py` emits at most ten destinations; an absent target is
   `not emitted (top 10)`, not a new search or an inferred rank. Sets with no such label
   report `not labelled`.
5. CloudTrail-only data has no host-to-IP propagation input in this prototype. Destination
   propagation is `not applicable`; principal flags use the same fixed score cut.
6. For Windows data, propagation is `not_covered` unless a selected Security source
   and a metadata-listed `pan:traffic` sourcetype are both present.

If the relevant index metadata contains no eligible input for a set, record `not covered`
and stop for that set. Do not switch to a different source, add field mappings, tune the
cut, or adapt the baseline to its labels. Windows inputs are matched exactly against
`| metadata type=sources` and must have positive `totalCount` in the requested window;
CloudTrail sourcetypes are matched against `| metadata type=sourcetypes`. `run.py` records
a `not_covered` result without exporting events if a selected input is absent. Its one-shot
result paths are
`results/baseline_rba/sealed/<index>.json`; it refuses to overwrite a sealed result and
refuses a second result for the same sealed index.

For each Windows proof set, discover candidate inputs with:

```spl
| metadata type=sources index=hb_ait_wheeler
| table source totalCount firstTime lastTime
```

Repeat with `botsv1` and `hb_kyoushi_s1`. For CloudTrail, use
`| metadata type=sourcetypes index=hb_cloudobs_aws | table sourcetype totalCount firstTime lastTime`.
Choose only the inputs described in the table above and record the exact returned source
values or sourcetype name before passing it to the runner. The pinned SigmaHQ revision is
`06c6890432a01ba6112b448642308ac0e52696d9`.

## Per-day amendment

The sealed runner supports `--per-day` for a metadata-derived window. It clips the full
window into UTC days and runs the unchanged baseline once for each day, including empty
days. Each result is written as `results/baseline_rba/sealed/<index>_<YYYY-MM-DD>.json`;
the summary is `results/baseline_rba/sealed/<index>_per_day_summary.json` and contains
each day's ranking plus each host's maximum score across the days. The ordinary one-shot
mode and `results/baseline_rba/sealed/<index>.json` remain available.

This amendment follows the botsv1 full-span export failure: the 28-day, approximately
15-million-event request ran for about 1025 seconds without producing a result or error.
The per-day unit is the preserved prototype's proven unit; this changes the run window
partition only, not sources, rules, weights, or the score cut. A failed step is recorded
in its result with its exception and elapsed time, and the runner exits nonzero.
