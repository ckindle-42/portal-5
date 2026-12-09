# Baseline RBA sealed protocol — preregistered 2026-12-09

This protocol was fixed before any sealed event export or label-value read. No sealed
events or label values were read while writing it. Eligible sources are selected only by
the index's sourcetype metadata; labels do not select sources or alter the baseline.

The run window is the full metadata span of the eligible input sourcetypes: `earliest` is
the minimum `firstTime` and `latest` is one second after the maximum `lastTime` returned by
`| metadata type=sourcetypes index=<index>`. The exact sourcetype names and metadata rows
are saved in the runner result.
Only the source roles listed below may be passed to `run.py`.

| Proof set | Eligible sources from metadata only | Unit and ground-truth path |
|---|---|---|
| `hb_ait_wheeler` | Sysmon XML and Windows Security sourcetypes supported by `load.py`. `pan:traffic` may be used only by the existing propagation step if metadata lists it. | Host; `/Volumes/data01/portal5_hunt/corpora/ait_lds_v21/wheeler_ingest/keys.jsonl` |
| `hb_cloudobs_aws` | AWS CloudTrail sourcetype supported by `load_cloudtrail.py`; no other source. | API principal from the preserved CloudTrail identity precedence; `/Volumes/data01/portal5_hunt/corpora/hunt_bed/cloudobs_aws_ingest/keys.jsonl` |
| `botsv1` | Sysmon XML and Windows Security sourcetypes supported by `load.py`. `pan:traffic` is eligible for propagation only if metadata lists it. Web, IDS, and other network sourcetypes are outside this baseline. | Host; `portal/modules/security/core/review_eval/bots_truth_key.json` (dataset-scoped key; confirm the BOTSv1 entry when labels are opened) |
| `hb_kyoushi_s1` (proposed unseen set) | Sysmon XML and Windows Security sourcetypes supported by `load.py`; no source-family expansion. | Host; `/Volumes/data01/portal5_hunt/corpora/hunt_bed/kyoushi_s1_ingest/keys.jsonl` |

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
6. For Windows data, propagation is `not_covered` unless a selected Security sourcetype
   and a metadata-listed `pan:traffic` sourcetype are both present.

If index/sourcetype metadata contains no eligible source for a set, record `not covered`
and stop for that set. Do not switch to a different source, add field mappings, tune the
cut, or adapt the baseline to its labels. `run.py` verifies every declared sourcetype
against metadata and records a `not_covered` result without exporting events if a selected
source is absent. Its one-shot result paths are
`results/baseline_rba/sealed/<index>.json`; it refuses to overwrite a sealed result and
refuses a second result for the same sealed index.

The metadata-only discovery command for the orchestrator is:

```spl
| metadata type=sourcetypes index=hb_ait_wheeler
| table sourcetype totalCount firstTime lastTime
```

Repeat with `hb_cloudobs_aws`, `botsv1`, and `hb_kyoushi_s1`. Choose only the source roles
registered in the table above, then pass the exact returned sourcetype strings to the
runner. The pinned SigmaHQ revision is `06c6890432a01ba6112b448642308ac0e52696d9`.
