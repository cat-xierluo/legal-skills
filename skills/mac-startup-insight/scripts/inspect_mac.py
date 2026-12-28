#!/usr/bin/env python3
"""Local read-only Mac startup inventory. stdout is private, never a public log."""
import argparse
from collections import defaultdict
from datetime import datetime
import json
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import sys
import time


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def query(*args, data=None):
    try:
        proc = subprocess.run(args, input=data, capture_output=True, timeout=10,
                              env={"LC_ALL": "C", "PATH": "/usr/bin:/bin:/usr/sbin"})
    except subprocess.TimeoutExpired as exc:
        raise ValueError("timeout") from exc
    except OSError as exc:
        raise ValueError(type(exc).__name__) from exc
    if proc.returncode:
        raise ValueError(f"exit {proc.returncode}")
    return proc.stdout.decode("utf-8", "replace")


def read_job(path):
    # Do not follow links or read arbitrary devices. Some old plists need plutil.
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > 2**20:
        raise ValueError("non-regular or oversized")
    with open(path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
        raw = f.read(2**20 + 1)
    try:
        job = plistlib.loads(raw)
    except (ValueError, plistlib.InvalidFileException):
        job = plistlib.loads(query("/usr/bin/plutil", "-convert", "xml1", "-o", "-", "-",
                                   data=raw).encode())
    if not isinstance(job, dict):
        raise ValueError("invalid plist")
    label = job.get("Label")
    if not job:
        return {"empty": True}
    if not isinstance(label, str) or not label.strip():
        raise ValueError("no Label")
    keys = ("RunAtLoad", "KeepAlive", "StartInterval", "StartCalendarInterval",
            "WatchPaths", "QueueDirectories", "MachServices", "Sockets")
    triggers = [k for k in keys if job.get(k)]
    out = {"label": label, "triggers": triggers}
    if isinstance(job.get("KeepAlive"), dict):
        out["conditional_keepalive"] = True
    if type(job.get("StartInterval")) is int:
        out["interval_s"] = job["StartInterval"]
    if type(job.get("Disabled")) is bool:
        out["plist_disabled"] = job["Disabled"]
    return out


def parse_domain(raw):
    services, overrides = {}, {}
    for name, target in (("services", services), ("disabled services", overrides)):
        section = re.search(r"(?ms)^\t" + name + r" = \{\n(.*?)^\t\}", raw)
        if not section:
            raise ValueError("unknown launchctl layout")
        for line in section[1].splitlines():
            if not line.strip():
                continue
            if name == "services":
                match = re.fullmatch(r'\s*(\d+)\s+\S+\s+(.+?)\s*', line)
                if not match:
                    raise ValueError("unknown service row")
                target[match[2]] = int(match[1])
            else:
                match = re.fullmatch(r'\s*"(.+)" => (enabled|disabled)\s*', line)
                if not match:
                    raise ValueError("unknown override row")
                target[match[1]] = match[2]
    if not services:
        raise ValueError("empty service list")
    return services, overrides


def parse_btm(raw, uid):
    records = []
    section = None
    fields = {}
    types = {"login item", "legacy agent", "legacy daemon", "agent", "daemon", "background tasks"}
    for line in raw.splitlines() + ["Name:"]:
        header = re.match(r"\s*Records for UID (-?\d+)", line)
        key, _, value = line.strip().partition(":")
        if header or key == "Name":
            kind = fields.get("Type", "").split(" (")[0]
            if section in {uid, -2} and kind in types:
                if not fields.get("Name"):
                    raise ValueError("missing background record Name")
                flags = re.search(r"\[([^\]]+)\]", fields.get("Disposition", ""))
                if not flags:
                    raise ValueError("unknown disposition")
                records.append(dict(scope="shared" if section == -2 else "user",
                                    name=fields["Name"], kind=kind,
                                    identifier=fields.get("Identifier"),
                                    flags=[s.strip() for s in flags[1].split(",")]))
            fields = {}
            if header:
                section = int(header[1])
        if key in ("Name", "Type", "Disposition", "Identifier"):
            fields[key] = value.strip()
    if not any(r["scope"] == "user" for r in records):
        raise ValueError("no recognized user records")
    return records


def inventory(errors):
    gui = f"gui/{os.getuid()}"
    roots = [(gui, "user", Path.home() / "Library/LaunchAgents"),
             (gui, "shared", Path("/Library/LaunchAgents")),
             ("system", "daemon", Path("/Library/LaunchDaemons"))]
    jobs = []
    for domain, scope, folder in roots:
        try:
            paths = sorted(p for p in folder.iterdir() if p.suffix == ".plist")
        except FileNotFoundError:
            continue
        except OSError as exc:
            errors.append(f"{scope}: {type(exc).__name__}")
            continue
        for path in paths:
            try:
                jobs.append(dict(domain=domain, scope=scope, file=path.name, **read_job(path)))
            except Exception as exc:
                errors.append(f"{scope}/{path.name}: {type(exc).__name__}")
    return jobs


def correlate(jobs, domains):
    roots = defaultdict(set)
    for job in jobs:
        domain, label = job["domain"], job.get("label")
        if not label:
            continue
        if domain not in domains:
            job.update(state="unknown", override="unknown", pid=None)
            continue
        services, overrides = domains[domain]
        pid = services.get(label)
        job.update(override=overrides.get(label, "default"), pid=pid,
                   state="unseen" if pid is None else "running" if pid else "loaded_idle")
        if pid:
            roots[pid].add((domain, label))
    return roots


def parse_ps(raw):
    rows = {}
    for line in raw.splitlines():
        parts = line.split(None, 11)
        if len(parts) != 12:
            raise ValueError("unknown ps layout")
        pid, parent, cpu, rss, elapsed, total = parts[:6]
        # Some daemons rewrite their display title with account/session details.
        name = re.split(r"[:@=/]| \[", parts[11], maxsplit=1)[0] or "(hidden)"
        rows[int(pid)] = dict(ppid=int(parent), cpu=float(cpu), rss_kib=int(rss),
                              elapsed=elapsed, cpu_time=total, start=" ".join(parts[6:11]),
                              name=name)
    if not rows:
        raise ValueError("empty ps")
    return rows


def owner(pid, rows, roots):
    seen = set()
    while pid in rows and pid not in seen:
        seen.add(pid)
        if pid in roots:
            candidates = roots[pid]
            return list(next(iter(candidates))) if len(candidates) == 1 else None
        pid = rows[pid]["ppid"]
    return None


def collect(count, interval, btm, login):
    errors = []
    result = dict(schema=1, started=now(), issues=errors, requested=count,
                  interval_s=interval, btm=None, samples=[])
    result["jobs"] = inventory(errors)
    result["legacy_login"] = None
    if login:
        try:
            query("/usr/bin/xcode-select", "-p")
            swift = str(Path(__file__).resolve().with_name("login_items.swift"))
            names = json.loads(query("/usr/bin/swift", swift))
            if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                raise ValueError("unknown login list")
            result["legacy_login"] = names
        except ValueError as exc:
            errors.append(f"legacy_login: {exc}")
    if btm:
        try:
            result["btm"] = parse_btm(query("/usr/bin/sfltool", "dumpbtm"), os.getuid())
        except ValueError as exc:
            errors.append(f"btm: {exc}")
    entries = {}
    for i in range(count):
        if i:
            time.sleep(interval)
        domains = {}
        for domain in (f"gui/{os.getuid()}", "system"):
            try:
                domains[domain] = parse_domain(query("/bin/launchctl", "print", domain))
            except ValueError as exc:
                errors.append(f"{i+1} {domain}: {exc}")
        roots = correlate(result["jobs"], domains)
        try:
            rows = parse_ps(query("/bin/ps", "-Aco", "pid=,ppid=,%cpu=,rss=,etime=,time=,lstart=,comm="))
        except ValueError as exc:
            errors.append(f"{i+1} ps: {exc}")
            continue
        result["samples"].append(now())
        for pid, row in rows.items():
            key = (pid, row["start"], row["name"])
            link = owner(pid, rows, roots)
            entry = entries.setdefault(key, dict(pid=pid, owner=link, cpu_pct=[]))
            if entry["owner"] != link:
                entry["owner"] = None
                entry["unstable_link"] = True
            entry["cpu_pct"].append(row.pop("cpu"))
            entry.update(row, last_sample=i+1)
    for item in entries.values():
        values = item["cpu_pct"]
        item["mean_pct_seen"] = round(sum(values)/len(values), 2)
    result["processes"] = sorted(entries.values(), key=lambda e: -sum(e["cpu_pct"]))
    result["finished"] = now()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=6, help="2–30")
    parser.add_argument("--interval", type=int, default=3, help="1–30 seconds")
    parser.add_argument("--btm", action="store_true", help="also request background registrations")
    parser.add_argument("--login", action="store_true", help="read partial session list via Swift")
    args = parser.parse_args()
    if sys.platform != "darwin" or os.geteuid() == 0:
        parser.error("Run as the logged-in user on macOS, without sudo.")
    if not (2 <= args.samples <= 30 and 1 <= args.interval <= 30):
        parser.error("samples must be 2–30 and interval 1–30")
    result = collect(args.samples, args.interval, args.btm, args.login)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
