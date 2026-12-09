# ruff: noqa

# mypy: ignore-errors

# fmt: off
"""RBA step 2: hosts flagged by Sigma risk -> data-derived host->IP map -> first-seen external destinations\nreached only by flagged hosts (pan:traffic, 7-day lookback). Usage: propagate.py <day.db> <sigma.json> <index> <start> <end>"""
import argparse, json, os, sqlite3, statistics, subprocess, sys, csv, io  # noqa: E401,F401
_parser = argparse.ArgumentParser()
_parser.add_argument("db")
_parser.add_argument("sigma")
_parser.add_argument("index")
_parser.add_argument("start", type=int)
_parser.add_argument("end", type=int)
_args = _parser.parse_args()
db, sig, index, start, end = _args.db, _args.sigma, _args.index, _args.start, _args.end
ranked = json.load(open(sig))["ranked"]
scores = [r["score"] for r in ranked] or [0]
cut = max(5, 3 * statistics.median(scores))          # outlier: well above the estate's typical host
flagged = [r["host"] for r in ranked if r["score"] >= cut]
if not flagged:
    print(f"cut={cut} flagged=[] max_score={max(scores)}: nothing stands out, no propagation"); sys.exit(0)
con = sqlite3.connect(db)
have = {r[1] for r in con.execute("pragma table_info(events)")}
ws_cols = [c for c in ("WorkstationName", "Source_Workstation", "Client_Name") if c in have]
ip_cols = [c for c in ("IpAddress", "Client_Address") if c in have]
ws_x = f"coalesce({','.join(ws_cols)})" if len(ws_cols) > 1 else ws_cols[0]
ip_x = f"coalesce({','.join(ip_cols)})" if len(ip_cols) > 1 else ip_cols[0]
ipmap = {}
for ws, ip, n in con.execute(f"""select upper({ws_x}), {ip_x}, count(*)
        from events where {ip_x} like '10.%' group by 1,2 order by 3 desc"""):
    if ws and ws not in ("-", "") and ws not in ipmap: ipmap[ws] = ip
ips = sorted({ipmap[h.upper()] for h in flagged if h.upper() in ipmap})
print(f"cut={cut} flagged={flagged} ips={ips} unmapped={[h for h in flagged if h.upper() not in ipmap]}")
if not ips: sys.exit(0)
rx = "|".join("^" + ip.replace(".", r"\.") + "$" for ip in ips)
spl = (f'search index={index} sourcetype=pan:traffic earliest={start - 7*86400} latest={end} '
       'NOT (dest_ip=10.* OR dest_ip=192.168.* OR dest_ip=172.16.*) | eval w=if(_time>=' + str(start) + ',1,0) '
       '| stats min(w) as minw values(src_ip) as srcs sum(bytes_out) as bout by dest_ip | where minw=1 '
       f'| eval flagged=mvcount(mvfilter(match(srcs,"{rx}"))) | where flagged=mvcount(srcs) AND flagged>=2 '
       '| sort - flagged - bout | head 10 | table dest_ip flagged bout')
env = os.environ
out = subprocess.run(["curl", "-sk", "-u", f"{env['LAB_SPLUNK_USER']}:{env['LAB_SPLUNK_PASSWORD']}", f"{env['LAB_SPLUNK_URL']}/services/search/jobs/export",
                      "--data-urlencode", f"search={spl}", "-d", "output_mode=csv", "-d", "enable_lookups=false", "-m", "300"], capture_output=True, text=True).stdout
print(out.strip())
# fmt: on
