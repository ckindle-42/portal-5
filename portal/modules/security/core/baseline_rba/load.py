# ruff: noqa

# mypy: ignore-errors

# fmt: off
"""Load a day's Windows events (Splunk export JSON) into SQLite with Sigma field names."""
import argparse, json, re, sqlite3  # noqa: E401
_parser = argparse.ArgumentParser()
_parser.add_argument("src_dir")
_parser.add_argument("day")
_parser.add_argument("db")
_args = _parser.parse_args()
src_dir, day, db = _args.src_dir, _args.day, _args.db
SYSMON_CAT = {1: "process_creation", 2: "file_change", 3: "network_connection", 5: "process_termination", 6: "driver_load",
              7: "image_load", 8: "create_remote_thread", 9: "raw_access_thread", 10: "process_access", 11: "file_event",
              12: "registry_add", 13: "registry_set", 14: "registry_rename", 15: "create_stream_hash", 17: "pipe_created",
              18: "pipe_created", 19: "wmi_event", 20: "wmi_event", 21: "wmi_event", 22: "dns_query", 23: "file_delete", 26: "file_delete"}
SEC_MAP = {"EventCode": "EventID", "New_Process_Name": "NewProcessName", "Process_Command_Line": "CommandLine",
           "Subject_Account_Name": "SubjectUserName", "Subject_Account_Domain": "SubjectDomainName", "Account_Name": "TargetUserName",
           "Account_Domain": "TargetDomainName", "Logon_Type": "LogonType", "Source_Network_Address": "IpAddress",
           "Source_Port": "IpPort", "Authentication_Package": "AuthenticationPackageName", "Workstation_Name": "WorkstationName",
           "Service_Name": "ServiceName", "Service_File_Name": "ServiceFileName", "Object_Name": "ObjectName", "Share_Name": "ShareName",
           "Relative_Target_Name": "RelativeTargetName", "Process_Name": "ProcessName", "Ticket_Encryption_Type": "TicketEncryptionType",
           "Task_Name": "TaskName", "Group_Name": "TargetUserName", "Member_Name": "MemberName", "Privileges": "PrivilegeList"}
DATA = re.compile(r"<Data Name='([^']+)'>([^<]*)</Data>|<Data Name=\"([^\"]+)\">([^<]*)</Data>")
rows = []
for kind in ("sysmon", "security"):
    for line in open(f"{src_dir}/{day}_{kind}.json"):
        r = json.loads(line).get("result")
        if not r: continue
        ev = {"host": r.get("host"), "time": r.get("_time"), "x_svc": kind}
        if kind == "sysmon":
            raw = r.get("_raw", "")
            m = re.search(r"<EventID>(\d+)</EventID>", raw)
            if not m: continue
            ev["EventID"] = int(m.group(1)); ev["x_cat"] = SYSMON_CAT.get(ev["EventID"], "")
            for a, b, c, d in DATA.findall(raw): ev[a or c] = b if a else d
        else:
            for k, v in r.items():
                if k.startswith("_") or isinstance(v, list): continue
                ev[SEC_MAP.get(k, k)] = v
            try: ev["EventID"] = int(ev.get("EventID") or 0)
            except ValueError: pass
            if ev.get("EventID") == 4688:
                ev["x_cat"] = "process_creation"; ev["Image"] = ev.get("NewProcessName")
            else:
                ev["x_cat"] = ""
        rows.append(ev)
canon = {}
for e in rows:
    for k in e: canon.setdefault(k.lower(), k)
for e in rows:
    for k in list(e):
        c = canon[k.lower()]
        if c != k:
            v = e.pop(k); e.setdefault(c, v)
cols = sorted(set(canon.values()))
con = sqlite3.connect(db); con.execute("drop table if exists events")
con.execute("create table events (" + ",".join(f'"{c}" TEXT' for c in cols) + ")")
con.executemany("insert into events (" + ",".join(f'"{c}"' for c in cols) + ") values (" + ",".join("?" * len(cols)) + ")",
                [[e.get(c) for c in cols] for e in rows])
con.commit(); print(day, len(rows), "events", len(cols), "columns")
# fmt: on
