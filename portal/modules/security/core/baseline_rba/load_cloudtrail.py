# ruff: noqa

# mypy: ignore-errors

# fmt: off
"""Flatten CloudTrail JSON (_raw) to dotted Sigma field names in SQLite; entity = userIdentity arn/userName."""
import argparse, json, sqlite3  # noqa: E401
_parser = argparse.ArgumentParser()
_parser.add_argument("src")
_parser.add_argument("db")
_args = _parser.parse_args()
src, db = _args.src, _args.db
def flat(d, p=""):
    out = {}
    for k, v in d.items():
        key = f"{p}{k}"
        if isinstance(v, dict): out.update(flat(v, key + "."))
        elif isinstance(v, list): out[key] = json.dumps(v)
        else: out[key] = v
    return out
rows = []
for line in open(src):
    r = json.loads(line).get("result")
    if not r: continue
    try: ev = flat(json.loads(r["_raw"]))
    except Exception: continue
    ui = ev.get("userIdentity.userName") or ev.get("userIdentity.arn") or ev.get("userIdentity.principalId") or ev.get("userIdentity.type")
    ev.update({"host": ui, "time": r.get("_time"), "x_svc": "cloudtrail", "x_cat": ""}); rows.append(ev)
canon = {}
for e in rows:
    for k in e: canon.setdefault(k.lower(), k)
for e in rows:
    for k in list(e):
        c = canon[k.lower()]
        if c != k: v = e.pop(k); e.setdefault(c, v)
cols = sorted(set(canon.values()))
con = sqlite3.connect(db); con.execute("drop table if exists events")
con.execute("create table events (" + ",".join(f'"{c}" TEXT' for c in cols) + ")")
con.executemany("insert into events (" + ",".join(f'"{c}"' for c in cols) + ") values (" + ",".join("?" * len(cols)) + ")", [[e.get(c) for c in cols] for e in rows])
con.commit(); print(len(rows), "events", len(cols), "cols")
# fmt: on
