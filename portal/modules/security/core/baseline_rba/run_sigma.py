# ruff: noqa

# mypy: ignore-errors

# fmt: off
"""Run every SigmaHQ Windows rule (pySigma -> SQLite) over a day's events; RBA-style risk per host."""
import argparse, sqlite3, pathlib, json, re, collections, warnings  # noqa: E401
from sigma.collection import SigmaCollection
from sigma.backends.sqlite import sqliteBackend
warnings.filterwarnings("ignore")
_parser = argparse.ArgumentParser()
_parser.add_argument("rules_dir")
_parser.add_argument("db")
_parser.add_argument("out")
_args = _parser.parse_args()
rules_dir, db, out = _args.rules_dir, _args.db, _args.out
con = sqlite3.connect(db)
cols = {r[1].lower() for r in con.execute("pragma table_info(events)")}
cats = {r[0] for r in con.execute("select distinct x_cat from events") if r[0]}
backend = sqliteBackend()
LEVEL = {"informational": 0, "low": 1, "medium": 2, "high": 4, "critical": 8}
hits, stats = [], collections.Counter()
for path in sorted(pathlib.Path(rules_dir).rglob("*.yml")):
    try:
        coll = SigmaCollection.from_yaml(path.read_text())
    except Exception:
        stats["parse_error"] += 1; continue
    for rule in coll.rules:
        ls = rule.logsource
        if ls.product == "aws" and ls.service == "cloudtrail":
            scope = "x_svc = 'cloudtrail'"
        elif ls.product != "windows": continue
        elif ls.category:
            if ls.category not in cats: stats["category_absent"] += 1; continue
            scope = f"x_cat = '{ls.category}'"
        elif ls.service in ("security", "sysmon"):
            scope = f"x_svc = '{ls.service}'"
        else:
            stats["service_absent"] += 1; continue
        try:
            queries = backend.convert_rule(rule)
        except Exception:
            stats["convert_error"] += 1; continue
        for q in queries:
            m = re.match(r"(?is)select \* from \S+ where (.*)$", q.strip())
            if not m: stats["odd_query"] += 1; continue
            sql = f"select host, time from events where {scope} and ({m.group(1)})"
            try:
                rows = con.execute(sql).fetchall()
            except sqlite3.OperationalError as ex:
                stats["field_missing" if "no such column" in str(ex) else "sql_error"] += 1; continue
            stats["ran"] += 1
            if rows:
                tags = [str(t) for t in rule.tags]
                tactics = sorted({t.split(".", 1)[1] for t in tags if t.startswith("attack.") and not re.match(r"attack\.t\d", t)})
                for host, n in collections.Counter(h for h, _ in rows).items():
                    hits.append({"rule": rule.title, "id": str(rule.id), "level": str(rule.level.name).lower() if rule.level else "", "tactics": tactics,
                                 "host": host, "n": n, "first": min(t for h, t in rows if h == host)})
risk = collections.defaultdict(lambda: {"score": 0, "rules": set(), "tactics": set()})
for h in hits:
    r = risk[h["host"]]; r["score"] += LEVEL.get(h["level"], 1); r["rules"].add(h["rule"]); r["tactics"].update(h["tactics"])
ranked = sorted(({"host": k, "score": v["score"], "n_rules": len(v["rules"]), "n_tactics": len(v["tactics"]), "tactics": sorted(v["tactics"])}
                 for k, v in risk.items()), key=lambda x: (-x["score"], -x["n_tactics"]))
json.dump({"stats": stats, "ranked": ranked, "hits": hits}, open(out, "w"), indent=1)
print(dict(stats)); print("rules firing:", len({h['rule'] for h in hits}))
for r in ranked[:12]: print(f"{r['host']:14} score {r['score']:4} rules {r['n_rules']:3} tactics {r['n_tactics']} {r['tactics']}")
# fmt: on
