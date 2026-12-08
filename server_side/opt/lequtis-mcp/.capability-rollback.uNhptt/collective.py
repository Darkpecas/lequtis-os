"""Read-only collective discovery and advisory routing. No execution or approval."""
import json, hashlib, subprocess, sqlite3, re, sys
from pathlib import Path
from datetime import datetime, timezone

DB = Path("/var/lib/lequtis/lequtis.db")
SKILLS = Path("/root/.hermes/skills")
ROLES = {
 "LeQutis": "lequtis/lequtis-canonical",
 "Oracle": "lequtis/oracle",
 "Borg Queen": "lequtis/borg-queen",
 "ET": "lequtis/trinity-review",
 "Plugin Master": "lequtis-harvest/plug-m",
 "Hermes": "lequtis-harvest/hermes-handoff",
 "Sentinel Doc": "lequtis-harvest/sentinel-doc",
 "Verifier": "lequtis-harvest/independent-verifier",
 "Liquid Neurology": "lequtis-harvest/adaptive-research-swarms",
 "Capability Routing": "lequtis-harvest/capability-routing",
}
UNITS = ("lequtis-app","lequtis-mcp","hermes-gateway","lequtis-stt","lequtis-tts","ab-bot","hermes-abbot-gateway")
CONTAINERS = ("openhuman-lequtis-core-1","openmausbot-omb-1","omniroute-ios","n8n-hostinger-n8n-1")
RULES = (
 ("Plugin Master", r"\b(plugin|connector|capabilit\w*|integration|authentication|interoperab\w*|tool|api|access)\b"),
 ("Borg Queen", r"\b(assimil\w*|evol\w*|new technology|harvest|clone|upgrade)\b"),
 ("Oracle", r"\b(strateg\w*|decid\w*|decision|compare|prioriti\w*|direction|risk)\b"),
 ("Sentinel Doc", r"\b(backlog|unfinished|outstanding|recover\w*|continuity|obligation\w*)\b"),
 ("Hermes", r"\b(build|implement\w*|deploy\w*|install\w*|repair\w*|fix|execute|connect\w*)\b"),
 ("Verifier", r"\b(test\w*|verif\w*|audit\w*|acceptance|complete\w*|proof)\b"),
 ("Liquid Neurology", r"\b(research|complex|investigat\w*|reassimil\w*|multidisciplinary)\b"),
 ("ET", r"\b(et|trinity|governance|architecture|purpose|self.change)\b"),
)
def run(args):
    try:
        p=subprocess.run(args,capture_output=True,text=True,timeout=4)
        return p.returncode,p.stdout.strip()
    except (OSError,subprocess.TimeoutExpired):
        return 125,""
def inventory():
    roles={}
    for role, rel in ROLES.items():
        p=SKILLS/rel/"SKILL.md"
        try:
            roles[role]={"skill":rel.split("/")[-1],"status":"documented","sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
        except OSError:
            roles[role]={"skill":rel.split("/")[-1],"status":"missing"}
    services={}
    for name in UNITS:
        code,out=run(["systemctl","is-active",name+".service"])
        services[name]=out if out in ("active","inactive","failed","activating","deactivating") else "unknown"
    containers={}
    for name in CONTAINERS:
        code,out=run(["docker","inspect","--format","{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}",name])
        containers[name]=out if code==0 and re.fullmatch(r"[a-z]+(?: [a-z]+)?",out) else "unknown"
    try:
        with sqlite3.connect("file:"+str(DB)+"?mode=ro",uri=True,timeout=2) as c:
            count,seq=c.execute("select count(*),max(seq) from events").fetchone()
            database={"status":"readable","events":count,"last_seq":seq,"journal":c.execute("pragma journal_mode").fetchone()[0]}
    except sqlite3.Error:
        database={"status":"unavailable"}
    try:
        from workstations import catalog
        ws=catalog()
        v=ws.get("verification",{})
        summary={"profiles":ws["profiles"],"universal_skill_count":ws["universal_skill_count"],"knowledge_count":ws["knowledge_count"],"terminal_tests":{"passed":sum(x.get("pass",False) for x in v.get("terminal",[])),"total":len(v.get("terminal",[]))},"desktop_tests":{"passed":sum(x.get("pass",False) for x in v.get("gui",[])),"total":len(v.get("gui",[]))},"browser_status":v.get("browser",{}).get("status","unknown"),"canonical_memory":ws["canonical_memory"],"scope":ws["scope"]}
    except (ImportError,OSError,ValueError,KeyError):
        summary={"status":"unavailable"}
    return {"workstations":summary,"schema":"lequtis.collective.v1","observed_utc":datetime.now(timezone.utc).isoformat(),"scope":"read-only observations; service health is not functional acceptance","roles":roles,"services":services,"containers":containers,"database":database}
def route(goal):
    if not isinstance(goal,str) or not goal.strip() or len(goal)>4000:
        raise ValueError("goal must contain 1-4000 characters")
    text=goal.casefold()
    selected=["LeQutis"]
    selected.extend(role for role,pattern in RULES if re.search(pattern,text))
    if "Hermes" in selected and "Verifier" not in selected: selected.append("Verifier")
    if "Borg Queen" in selected and "Plugin Master" not in selected: selected.append("Plugin Master")
    if "ET" in selected:
        for role in ("Oracle","Borg Queen","Plugin Master"):
            if role not in selected: selected.append(role)
    resolved=[]
    for role in selected:
        rel=ROLES[role]; p=SKILLS/rel/"SKILL.md"
        resolved.append({"role":role,"skill":rel.split("/")[-1],"state":"documented" if p.is_file() else "missing"})
    return {"schema":"lequtis.collective.route.v1","mode":"advisory","selected":resolved,"execution_authorized":False,"independent_verification_required":"Verifier" in selected,"note":"Load relevant existing skills; no agent dispatched by this call. Verify actual tool access and permissions. Never bypass approvals."}
if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1]=="inventory": print(json.dumps(inventory()))
    elif len(sys.argv)==3 and sys.argv[1]=="route": print(json.dumps(route(sys.argv[2])))
    else: raise SystemExit("usage: collective.py inventory | route GOAL")

