# Memory supersession — roadmap item 8 confirmation walk — 2026-12-10

**Verdict: the code implements exactly what item 8 asks; the two named QAT cases do not exercise it, so a pass on those cases alone cannot confirm item 8.** No code change in this lane. The live proof is the probe at the end, for the orchestrator; nothing here was run against the live stack.

## What the code does (read at HEAD `20d2c629d`)

All in `portal/platform/memory/graph_memory.py`, landed by `6aa48b237` and user-scoped by `65f018ec5`:

- `_superseded_relations` (376–410): on write, an existing relation with the same `src` and `rel_type` and a different `dst` is kept and stamped `invalidated_at` / `invalidated_by` (the superseding memory id); it returns `{old memory id: new memory id}`. Already-invalidated rows are skipped, and the search/delete are scoped to `_user()` (`default` or the eval run id from `portal/platform/mcp_host/eval_scope.py` `parse`, which only admits `wfe_<hex>` tokens).
- `_ingest_graph` (458–463) runs supersession before adding the new relations, then `_mark_superseded` (413–427) stamps the old memory row `superseded_at` / `superseded_by`. The row is kept, not deleted.
- `_remember_impl` (530–531) surfaces this as `superseded_memories` in the remember response — the first thing a live probe can assert.
- `_recall_impl` (545, 561–562): `include_superseded` defaults false, so default recall drops rows with `superseded_at` set; with `include_superseded=true` they come back carrying `superseded_at` / `superseded_by` (579–583). Graph expansion goes through `_rels_for` (480), which excludes relations with `invalidated_at` set, so the old edge does not re-enter through `graph_context` either.
- `_entity_timeline_impl` (738–771) imposes no currency filter: it returns every relation for the entity sorted by `observed_at`, including `invalidated_at` / `invalidated_by`. `list_memories` (663–664) likewise exposes the stamps.

One dependency the walk cannot settle: supersession only fires when extraction (`_extract`, 254–302, via `EXTRACT_MODEL` through the Pipeline) returns a relation with the same `src`/`rel_type` and the new `dst`. Extraction failure is non-fatal (the memory still stores, `graph_updated` stays true, the extraction-failure counter increments by reason), so a live probe must assert on `superseded_memories` and the timeline, not assume them.

## The named QAT cases do not cover supersession

- `s2-p4-memory-roundtrip` (`live/qat/scenarios.py` 688–703): remember "my QAT badge number is 4711", then recall it in the same chat. Expected: `4711` on turn two. No contradiction, no timeline.
- `s5-memory-cross-session` (`live/qat/uat_behavioral.py` 612–624, graded 2260–2277): remember a project code and preferred color `cobalt`, recall them in a new chat. No contradiction, no `entity_timeline`, no `include_superseded`.

So `config/qat_landing_map.yaml` (45–53) overclaims: its expectation says "a contradicted fact is superseded without breaking recall", but neither mapped case stores a contradicted fact. Item 8's second half — "the timeline keeps the superseded one" — is untested by the cases named for it. Fixing that expectation or extending `s5-memory-cross-session` with a contradicting turn is an orchestrator call; it is outside this lane's scope (no new tests, no scenario edits).

Offline evidence that both cases resolve as written (plan only, zero network/GPU):

```text
$ uv run --extra dev python -m live.qat --dry-run --scenario s2-p4-memory-roundtrip --scenario s5-memory-cross-session
QAT Release 1.0 execution plan (live discovery — dry run, zero network/GPU)
  modules enabled : 19
  exposure gaps   : 0
  personas        : 109
  scenarios       : 2
  stage 2 · phase daily_omlx
    s2-p4-memory-roundtrip                         tier=40  ws=daily                  model=auto-daily                kind=chat
  stage 5 · phase human_grade
    s5-memory-cross-session                        tier=322 ws=daily                  model=auto-daily                kind=uat
```

## Orchestrator live proof (not run in this lane)

1. The named cases, for the round-trip half:

```bash
uv run --extra dev python -m live.qat --scenario s2-p4-memory-roundtrip --api-only
uv run --extra dev python -m live.qat --stage 5 --scenario s5-memory-cross-session
```

Pass shape: both rows `PASS` in `results/qat/release_1_0_<ts>/results.jsonl`; turn two answers `4711`; the new chat answers with the run's project code and `cobalt`, with stored and recalled memory ids intersecting (`_grade_memory_case`). A pass here still does **not** prove supersession — see above.

2. The supersession probe, direct against the live memory MCP (`:8920`, compose service `mcp-memory` in `config/portal.yaml`). It writes only inside a throwaway eval scope and deletes that scope in a `finally`:

```python
import json, urllib.request

BASE = "http://127.0.0.1:8920"
EVAL = {
    "campaign": "wfe_0123456789abcdef",
    "run": "wfe_fedcba9876543210",
    "allow": ["remember", "recall", "entity_timeline", "list_memories"],
}


def post(path, args):
    body = json.dumps({"arguments": args, "eval": EVAL}).encode()
    req = urllib.request.Request(
        BASE + path, data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


try:
    r1 = post("/tools/remember", {"text": "NovaProbeSupersession's badge color is cobaltAAAA."})
    r2 = post("/tools/remember", {"text": "NovaProbeSupersession's badge color is rubyBBBB."})
    print("remember1", r1)
    print("remember2", r2)
    assert r1["id"] in r2.get("superseded_memories", []), "second write did not supersede the first"

    cur = post("/tools/recall", {"query": "NovaProbeSupersession badge color"})
    texts = [m["text"] for m in cur["memories"]]
    print("recall(current)", texts, cur["graph_context"]["edges"])
    assert any("rubyBBBB" in t for t in texts) and not any("cobaltAAAA" in t for t in texts)
    assert not any(e["dst"] == "cobaltAAAA" for e in cur["graph_context"]["edges"])

    hist = post(
        "/tools/recall", {"query": "NovaProbeSupersession badge color", "include_superseded": True}
    )
    old = [m for m in hist["memories"] if m["id"] == r1["id"]]
    print("recall(include_superseded)", hist["memories"])
    assert old and old[0].get("superseded_by") == r2["id"] and old[0].get("superseded_at")

    timeline = None
    for node in cur["graph_context"]["nodes"]:
        tl = post("/tools/entity_timeline", {"name": node})
        events = [e for e in tl["timeline"] if e["dst"] in ("cobaltAAAA", "rubyBBBB")]
        if len(events) == 2:
            timeline = events
            break
    print("timeline", timeline)
    assert timeline, "no entity node carries both the old and new relation"
    old_ev = next(e for e in timeline if e["dst"] == "cobaltAAAA")
    new_ev = next(e for e in timeline if e["dst"] == "rubyBBBB")
    assert old_ev["invalidated_at"] and old_ev["invalidated_by"] == r2["id"]
    assert new_ev["invalidated_at"] is None
    print("PASS: recall returns current fact; timeline keeps the superseded one")
finally:
    body = json.dumps({"eval": EVAL}).encode()
    req = urllib.request.Request(
        BASE + "/eval/forget_scope", data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        print("cleanup", r.read().decode())
```

Pass shape: the `PASS` line, with `remember2` naming the first id under `superseded_memories`, default recall containing `rubyBBBB` only, and the timeline holding both events with the cobalt one invalidated by the second memory. Failure shapes that matter: no `superseded_memories` (extraction did not emit a matching relation — check the `portal5_memory_extract_failures` counter by reason before touching supersession code), cobalt present in default recall (filter broken), or a timeline with only the new event (invalidation deleted instead of stamping). If host `:8920` is not published, run the same bodies from inside the `mcp-memory` container.

## What this does not claim

Live supersession, live recall filtering, and the timeline contents are unproven until the probe above runs against the restarted stack. The minor unquoted interpolations at `graph_memory.py` 555 and 646 (`user_id = '{_user()}'` without `_q`) are safe on the current value domain (`default` or a `wfe_<hex>` token) and are noted, not changed, here.
