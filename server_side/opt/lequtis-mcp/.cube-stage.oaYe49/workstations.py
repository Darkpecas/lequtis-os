#!/usr/bin/env python3
"""LeQutis workstation foundation: operator-controlled, offline, scoped, no canonical writes."""
import argparse, fcntl, hashlib, json, os, pwd, grp, re, resource, signal, stat, subprocess, sys, tempfile
from pathlib import Path
from datetime import datetime, timezone

BASE=Path("/opt/lequtis-workstations")
HOMES=Path("/var/lib/lequtis-workstations")
SRC=Path("/root/.hermes/skills")
REPO=Path("/opt/lequtis")
DB=Path("/var/lib/lequtis/lequtis.db")
CHROME=Path("/root/.hermes/tools/chromium-1248/chrome-linux64")
PROFILES=[
("lequtis","specialist"),("oracle","specialist"),("borg-queen","specialist"),
("plugin-master","specialist"),("sentinel-doc","specialist"),("curator","specialist"),
("hermes","runtime"),("builder-swarm","specialist"),("verifier","specialist"),
("chatgpt","model-family"),("claude-code","runtime"),("codex","model-family"),
("gemini","model-family"),("grok","model-family"),("ab-bot","runtime"),
("openmausbot","runtime"),("openhuman","runtime"),("agent-os","runtime"),
("orca","integration"),("omnibridge","integration"),("n8n","integration"),
]
IDS={p:{"kind":k,"uid":31001+i} for i,(p,k) in enumerate(PROFILES)}
UNIVERSAL=[
"autonomous-ai-agents/computer-use",
"lequtis-harvest/adaptive-research-swarms","lequtis-harvest/agent-capability-assimilation",
"lequtis-harvest/capability-routing","lequtis-harvest/evolution-lab","lequtis-harvest/file-manager",
"lequtis-harvest/github-access-policy","lequtis-harvest/governance-verification",
"lequtis-harvest/hermes-handoff","lequtis-harvest/hf-capability-fabric",
"lequtis-harvest/independent-verifier","lequtis-harvest/lequtis-build-recovery",
"lequtis-harvest/lequtis-launch-template","lequtis-harvest/lequtis-live",
"lequtis-harvest/lequtis-loop-engineering","lequtis-harvest/lequtis-research-swarm",
"lequtis-harvest/lequtis-verification-gate","lequtis-harvest/objective-execution",
"lequtis-harvest/plug-m","lequtis-harvest/prime-continuation",
"lequtis-harvest/rea-investigate","lequtis-harvest/sentinel-doc",
"lequtis-harvest/tbq-evolution","lequtis-harvest/universal-work-agent",
"lequtis-harvest/upstream-intelligence","lequtis/lequtis-canonical",
"lequtis/trinity-review","target-driven-builder","research/grounded-citations",
"research/arxiv","software-development/codebase-inspection",
"software-development/dogfood","software-development/github",
"software-development/requesting-code-review","software-development/simplify-code",
"software-development/spike","software-development/systematic-debugging",
"software-development/test-driven-development"]
OVERLAYS={"lequtis":["lequtis/lequtis-canonical"],"oracle":["lequtis/oracle"],
"borg-queen":["lequtis/borg-queen"],"plugin-master":["lequtis-harvest/plug-m"],
"sentinel-doc":["lequtis-harvest/sentinel-doc"],"curator":["lequtis-harvest/file-manager"],
"hermes":["autonomous-ai-agents/hermes-agent"],"builder-swarm":["target-driven-builder"],
"verifier":["lequtis-harvest/independent-verifier"],
"claude-code":["autonomous-ai-agents/claude-code"],"codex":["autonomous-ai-agents/codex"],
"ab-bot":["autonomous-ai-agents/hermes-agent"]}
KNOWLEDGE=["README.md","ARCHITECTURE.md","ACCEPTANCE.md","docs/FIVE_PLANE_READINESS.md",
"docs/LIQUID_NEUROLOGY_DESIGN_CONTEXT.md","runtime/chatgpt_hermes_route/README.md",
"runtime/hermes-stdio-connector/README.md"]
def require_root():
    if os.geteuid()!=0: raise SystemExit("operator/root launcher required; no privilege escalation is provided")
def now(): return datetime.now(timezone.utc).isoformat()
def sha(b): return hashlib.sha256(b).hexdigest()
def write_new(path,b,mode=0o644):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if path.is_symlink() or path.read_bytes()!=b: raise RuntimeError("existing file differs: "+str(path))
        return
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
    with os.fdopen(fd,"wb") as f: f.write(b)
def write_json(path,obj): write_new(path,(json.dumps(obj,indent=2,sort_keys=True)+"\n").encode())
def safe_dir(path,mode,uid=0):
    if path.is_symlink(): raise RuntimeError("symlink refused")
    if not path.exists(): path.mkdir(mode=mode)
    s=path.stat()
    if not stat.S_ISDIR(s.st_mode): raise RuntimeError("not a directory")
    if s.st_uid not in (0,uid): raise RuntimeError("owner mismatch")
    os.chown(path,uid,uid); os.chmod(path,mode)
def skills_copy(names,dest):
    entries=[]
    for rel in names:
        p=SRC/rel/"SKILL.md"
        if not p.is_file(): entries.append({"skill":rel,"status":"missing"}); continue
        b=p.read_bytes()
        # Copy instructions only; never credentials, attachments, executable support files or private histories.
        if len(b)>500000: entries.append({"skill":rel,"status":"review_required"}); continue
        write_new(dest/rel/"SKILL.md",b)
        entries.append({"skill":rel,"sha256":sha(b),"status":"instruction_snapshot"})
    return entries
def provision():
    require_root()
    if BASE.exists() or HOMES.exists(): raise RuntimeError("existing workstation root; reconcile instead of overwriting")
    for p,x in IDS.items():
        uid=x["uid"]
        try: pwd.getpwuid(uid); raise RuntimeError("UID collision")
        except KeyError: pass
        try: grp.getgrgid(uid); raise RuntimeError("GID collision")
        except KeyError: pass
    safe_dir(BASE,0o755); safe_dir(HOMES,0o711)
    safe_dir(BASE/"shared",0o755); safe_dir(BASE/"profiles",0o755)
    common=skills_copy(UNIVERSAL,BASE/"shared"/"skills")
    commit=subprocess.check_output(["git","-C",str(REPO),"rev-parse","HEAD"],text=True).strip()
    knowledge=[]
    for rel in KNOWLEDGE:
        r=subprocess.run(["git","-C",str(REPO),"show",commit+":"+rel],capture_output=True,check=True)
        write_new(BASE/"shared"/"knowledge"/rel,r.stdout)
        knowledge.append({"path":rel,"commit":commit,"sha256":sha(r.stdout)})
    snapshot={"schema":"lequtis.workstations.v1","created_utc":now(),"repo_commit":commit,
        "universal_skills":common,"knowledge":knowledge,
        "excluded_skill_catalog":[str(x.relative_to(SRC).parent) for x in sorted(SRC.glob("**/SKILL.md")) if str(x.relative_to(SRC).parent) not in UNIVERSAL],
        "canonical_memory":{"owner":"LeQutis","read":"existing lequtis_search MCP","submit":"existing authorized canonical intake MCP","direct_db_mount":False},
        "scope":"read-only instruction and public-repo knowledge snapshots, not new canonical memory or verified tool access"}
    write_json(BASE/"shared"/"catalog.json",snapshot)
    for p,x in IDS.items():
        uid=x["uid"]
        safe_dir(HOMES/p,0o711)
        safe_dir(HOMES/p/"home",0o700,uid)
        safe_dir(HOMES/p/"home"/"artifacts",0o700,uid)
        pp=BASE/"profiles"/p; safe_dir(pp,0o755)
        overlay=skills_copy(OVERLAYS.get(p,[]),pp/"skills")
        write_new(pp/"passwd",f"agent:x:{uid}:{uid}:LeQutis workstation:/home/agent:/bin/bash\n".encode())
        write_new(pp/"group",f"agent:x:{uid}:\n".encode())
        write_json(pp/"profile.json",{"id":p,**x,"overlay":overlay,
          "model_specific_status":"local_skill_snapshot" if overlay else "no_verified_local_model_skill_snapshot",
          "runtime_binding":"operator_only_pending_identity_bound_adapter",
          "network":"denied","canonical_writes":"existing approval path only","secrets_shared":False})
    write_json(BASE/"profiles.json",IDS)
    print(json.dumps({"profiles":len(IDS),"universal_skills":len(common),"knowledge":len(knowledge),"commit":commit}))
def limits():
    os.umask(0o077)
    for r,v in [(resource.RLIMIT_CPU,20),(resource.RLIMIT_FSIZE,32*1024*1024),(resource.RLIMIT_NOFILE,256),(resource.RLIMIT_NPROC,96)]:
        resource.setrlimit(r,(v,v))
def command(profile,argv,browser=False):
    if profile not in IDS: raise ValueError("unknown profile")
    if not argv or len(argv)>40 or sum(len(s) for s in argv)>16000: raise ValueError("invalid argv")
    uid=IDS[profile]["uid"]; home=HOMES/profile/"home"; pp=BASE/"profiles"/profile
    if home.is_symlink() or home.stat().st_uid!=uid or (home.stat().st_mode&0o077): raise RuntimeError("unsafe home")
    args=["/usr/bin/setpriv","--reuid",str(uid),"--regid",str(uid),"--clear-groups","--no-new-privs",
          "/usr/bin/bwrap","--unshare-all","--unshare-user","--die-with-parent","--new-session","--cap-drop","ALL",
          "--clearenv","--setenv","HOME","/home/agent","--setenv","USER","agent","--setenv","PATH","/usr/bin:/bin",
          "--setenv","LANG","C.UTF-8","--setenv","DISPLAY",":99",
          "--ro-bind","/usr","/usr","--ro-bind","/lib","/lib","--ro-bind","/lib64","/lib64",
          "--ro-bind","/bin","/bin","--proc","/proc","--dev","/dev","--tmpfs","/tmp","--tmpfs","/run",
          "--tmpfs","/dev/shm","--dir","/home","--bind",str(home),"/home/agent",
          "--ro-bind",str(BASE/"shared"),"/shared","--ro-bind",str(pp),"/profile",
          "--ro-bind",str(pp/"passwd"),"/etc/passwd","--ro-bind",str(pp/"group"),"/etc/group",
          "--ro-bind","/etc/fonts","/etc/fonts","--chdir","/home/agent"]
    if browser: args += ["--ro-bind",str(BASE/"browser"),"/opt/google/chrome"]
    else: args += ["--disable-userns"]
    return args+["--"]+argv
def run(profile,argv,browser=False,timeout=25):
    require_root()
    with open("/run/lock/lequtis-workstation.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        with tempfile.TemporaryFile() as out:
            p=subprocess.Popen(["/usr/bin/systemd-run","--scope","--quiet","--property=MemoryMax=768M","--property=TasksMax=96","--property=CPUQuota=50%",*command(profile,argv,browser)],stdout=out,stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,start_new_session=True,preexec_fn=limits)
            try: rc=p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid,signal.SIGKILL); p.wait(); rc=124
            out.seek(0)
            result=out.read(65536).decode(errors="replace")
            return rc,result
def catalog():
    m=json.loads((BASE/"shared"/"catalog.json").read_text())
    profiles=[]
    for p,x in IDS.items():
        pp=BASE/"profiles"/p/"profile.json"; h=HOMES/p/"home"
        a=json.loads(pp.read_text()) if pp.is_file() else {}
        profiles.append({"id":p,"kind":x["kind"],"home_provisioned":h.is_dir() and h.stat().st_uid==x["uid"],
          "model_specific_status":a.get("model_specific_status","missing"),"runtime_binding":a.get("runtime_binding","missing")})
    receipt=BASE/"verification.json"
    return {"schema":m["schema"],"profiles":profiles,"universal_skill_count":sum(x["status"]=="instruction_snapshot" for x in m["universal_skills"]),
        "knowledge_count":len(m["knowledge"]),"canonical_memory":m["canonical_memory"],
        "verification":json.loads(receipt.read_text()) if receipt.is_file() else {"status":"not_tested"},
        "scope":"operator-controlled offline workstations; model/runtime access not automatically granted"}
def main():
    a=argparse.ArgumentParser()
    s=a.add_subparsers(dest="action",required=True); s.add_parser("provision"); s.add_parser("catalog")
    r=s.add_parser("terminal"); r.add_argument("profile",choices=list(IDS)); r.add_argument("argv",nargs=argparse.REMAINDER)
    x=a.parse_args()
    if x.action=="provision": provision()
    elif x.action=="catalog": print(json.dumps(catalog(),indent=2))
    else:
        argv=x.argv[1:] if x.argv and x.argv[0]=="--" else x.argv
        rc,out=run(x.profile,argv); print(out,end=""); raise SystemExit(rc)
if __name__=="__main__": main()

