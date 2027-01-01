#!/usr/bin/env bash
# LeQutis read-only server check. Changes nothing, prints no secrets.
# Answers: which database is her real memory, and what each service uses.
python3 - <<'PY'
import glob, json, os, re, sqlite3, subprocess, time

def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception as e:
        return f"ERR {e.__class__.__name__}"

SECRET = re.compile(r"key|token|secret|pass|auth|bearer", re.I)
print("== 1. DATABASES (opened read-only) ==")
cands = set(["/var/lib/lequtis/lequtis.db", "/opt/lequtis/state/lequtis.db"])
for pat in ["/var/lib/lequtis/*.db", "/opt/lequtis*/**/*.db", "/root/.hermes/**/lequtis*.db"]:
    cands.update(glob.glob(pat, recursive=True))
for p in sorted(cands):
    if not os.path.exists(p):
        print(f"- {p}: MISSING"); continue
    st = os.stat(p)
    line = f"- {p}: {st.st_size//1024}KB, changed {time.strftime('%d %b %H:%M', time.gmtime(st.st_mtime))}"
    try:
        db = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        tabs = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "events" in tabs:
            cols = {r[1] for r in db.execute("PRAGMA table_info(events)")}
            tc = "event_type" if "event_type" in cols else "type"
            n, last = db.execute("SELECT COUNT(*), MAX(ts) FROM events").fetchone()
            kinds = db.execute(f"SELECT {tc}, COUNT(*) FROM events GROUP BY {tc} ORDER BY 2 DESC LIMIT 4").fetchall()
            line += f", events={n}, last={last}, top={kinds}"
        for t in ("tasks", "agenda", "memory"):
            if t in tabs:
                line += f", {t}={db.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]}"
        if "tasks" in tabs:
            w = db.execute("SELECT COUNT(*) FROM tasks WHERE status='awaiting_approval'").fetchone()[0]
            line += f", awaiting_approval={w}"
        db.close()
    except Exception as e:
        line += f", READ ERROR {e}"
    print(line)

print("\n== 2. SERVICES AND TIMERS ==")
units = sh("systemctl list-units --all --no-legend --plain 'lequtis*' 'hermes*' | awk '{print $1}'").split()
for u in units:
    state = sh(f"systemctl is-active {u}")
    envs = sh(f"systemctl show {u} -p Environment --value")
    envs = " ".join(e for e in envs.split() if e.startswith("LEQUTIS") and not SECRET.search(e.split("=")[0]))
    exe = sh(f"systemctl show {u} -p ExecStart --value")
    exe = re.search(r"argv\[\]=([^;]*)", exe)
    print(f"- {u}: {state} | {envs or 'no LEQUTIS env'} | {exe.group(1).strip()[:90] if exe else ''}")

print("\n== 3. CODE CHECKOUTS ==")
for d in sorted(glob.glob("/opt/lequtis*")):
    if os.path.isdir(f"{d}/.git"):
        head = sh(f"git -C {d} log -1 --format='%h %cd %s' --date=short")
        dirty = sh(f"git -C {d} status --porcelain | wc -l")
        print(f"- {d}: {head[:80]} | {dirty} changed files")
    else:
        print(f"- {d}: not a git checkout")

print("\n== 4. HERMES -> LEQUTIS WIRING (secret lines hidden) ==")
cfg = "/root/.hermes/config.yaml"
if os.path.exists(cfg):
    for ln in open(cfg, errors="replace"):
        if re.search(r"lequtis|LEQUTIS_DB|mcp_servers", ln) and not SECRET.search(ln):
            print("  " + ln.rstrip()[:110])
else:
    print("- config.yaml not found")

print("\n== 5. HEALTH FILE ==")
for f in ("/var/lib/lequtis/status.json", "/opt/lequtis/status.json"):
    if os.path.exists(f):
        try:
            s = json.load(open(f))
            keep = {k: s[k] for k in s if k in ("healthy", "commit", "chain_ok", "ts", "time", "db", "dirty")}
            print(f"- {f}: {keep}")
        except Exception as e:
            print(f"- {f}: unreadable {e}")
    else:
        print(f"- {f}: MISSING")
print("\nDone. Nothing was changed.")
PY
