"""Write /var/lib/lequtis/status.json: real kernel status + chain verify + checkout SHA."""
import datetime, json, os, subprocess
from pathlib import Path
K, S = "/opt/lequtis", "/var/lib/lequtis"
PY = "/opt/lequtis-venv/bin/python"
env = {"PATH": "/usr/bin:/bin", "LEQUTIS_ROOT": K, "LEQUTIS_STATE": S, "HOME": "/root"}
def run(*a):
    p = subprocess.run([PY, K + "/core/lequtis.py", *a], cwd=K, env=env, capture_output=True, text=True, timeout=120)
    try: r = json.loads(p.stdout)
    except Exception: r = p.stdout.strip()[-500:]
    return p.returncode, r
hb = run("heartbeat"); st = run("status"); vf = run("verify")
sha = subprocess.run(["git", "-C", K, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
dirty = bool(subprocess.run(["git", "-C", K, "status", "--porcelain"], capture_output=True, text=True).stdout.strip())
doc = {"written_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
       "kernel_commit": sha, "checkout_dirty": dirty, "db": S + "/lequtis.db",
       "heartbeat_exit": hb[0], "status_exit": st[0], "status": st[1],
       "chain_verify_exit": vf[0], "chain_ok": isinstance(vf[1], dict) and bool(vf[1].get("ok")),
       "healthy": hb[0] == 0 and st[0] == 0 and vf[0] == 0 and not dirty}
tmp = Path(S, "status.json.tmp"); tmp.write_text(json.dumps(doc, indent=2)); os.replace(tmp, Path(S, "status.json"))
print(json.dumps({"healthy": doc["healthy"], "commit": sha[:12], "chain_ok": doc["chain_ok"]}))
