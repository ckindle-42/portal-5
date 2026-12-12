# Security eval set — 2026-12-12

Pointer only. The cases, their labels and the search receipts are in `coding_task/scratch/sec_eval_set/` (`cases.jsonl`, `method.md`, `searches/`). That directory is gitignored. Nothing was written under `/Users/chris/projects/portal-5`.

19 cases, built from read-only `SplunkEvidence` searches against lab Splunk. Each search carried an `earliest=` and `latest=` epoch because a one-day window otherwise includes seven days of lookback. Ground truth is the returned rows plus the public Boss of the SOC write-ups named in `method.md`. No investigator was run.

Mix: 11 compromised, of which 9 are held out and 2 are scope cases; 5 benign; 3 benign-noisy. Indexes: botsv2 11, botsv1 7, botsv3 1. The three design leads on botsv2 2017-08-24 are not in the held-out set. Hosts that failed an absence check were dropped, not relabelled. The drop list is in `method.md`.
