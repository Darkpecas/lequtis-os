"""LeQutis Intelligence Cube: bounded, read-only composition proposals.
Never grants permissions, runs user commands, installs models or changes canonical state.
"""
import json, re, time, urllib.request, subprocess
from pathlib import Path
from datetime import datetime, timezone

BASE=Path(__file__).resolve().parent
REG=BASE/"cube_registry.json"
RECEIPT=BASE/"cube_local_receipt.json"
TOOL_RECEIPT=BASE/"cube_tool_receipt.json"
ENUM_RECEIPT=BASE/"cube_enum_receipt.json"
MODEL=Path("/opt/ab-bot-inference/model.gguf")
URL="http://127.0.0.1:18799"
PROFILES={
 "simple_text": ("short_text","local_inference",["local_text"]),
 "research": ("deep_reasoning","agent_execution",["research","canonical_read"]),
 "engineering": ("code_reasoning","agent_execution",["terminal","canonical_read"]),
 "private_documents": ("document_analysis","local_inference",["canonical_read"]),
 "monitoring": ("monitor_reasoning","agent_execution",["canonical_read"]),
 "personal_coaching": ("conversation","agent_execution",["canonical_read"]),
 "verification": ("verification_reasoning","agent_execution",["canonical_verify"]),
}
RULES=[
 ("verification",r"\b(verif\w*|audit\w*|test\w*|proof)\b"),
 ("engineering",r"\b(build|implement\w*|deploy\w*|repair\w*|coding|code|software|install\w*|fix)\b"),
 ("private_documents",r"\b(private|confidential|document\w*|summari[sz]\w*)\b"),
 ("research",r"\b(research|investigat\w*|compare|evolution|discover\w*)\b"),
 ("monitoring",r"\b(monitor\w*|sentinel|backlog|obligation\w*|recover\w*)\b"),
 ("personal_coaching",r"\b(coach\w*|life|personal|wellbeing)\b"),
 ("simple_text",r"\b(short text|simple text|format text|rewrite a sentence)\b"),
]
def read_json(p): return json.loads(p.read_text(encoding="utf-8"))
def request(path, data=None, timeout=3):
    req=urllib.request.Request(URL+path, data=None if data is None else json.dumps(data).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=timeout) as response:
        return json.load(response)
def active(unit):
    try:
        return subprocess.run(["systemctl","is-active","--quiet",unit],timeout=2).returncode==0
    except (OSError,subprocess.TimeoutExpired): return False
def resources():
    d={}
    for line in Path("/proc/meminfo").read_text().splitlines():
        p=line.split()
        if p[0] in ("MemAvailable:","MemTotal:","SwapTotal:","SwapFree:"):
            d[p[0][:-1]]=int(p[1])//1024
    return {"available_mib":d["MemAvailable"],"total_mib":d["MemTotal"],"swap_used_mib":d["SwapTotal"]-d["SwapFree"],"additional_model_load_allowed":False}
def fingerprint():
    st=MODEL.stat()
    return {"size":st.st_size,"mtime_ns":st.st_mtime_ns,"inode":st.st_ino}
def local_observation():
    try:
        health=request("/health")
        models=request("/v1/models").get("data",[])
        receipt=read_json(RECEIPT)
        same=receipt["fingerprint"]==fingerprint() and receipt["model_id"]==str(MODEL)
        healthy=health.get("status")=="ok" and any(m.get("id")==str(MODEL) for m in models)
        return {"healthy":healthy,"smoke_pass":bool(same and receipt["pass"] and healthy),"receipt_utc":receipt["utc"],"receipt_scope":"exact short-text response only","elapsed_s":receipt["elapsed_s"],"pass_count":sum(x.get("pass") is True for x in receipt.get("results",[])),"test_count":len(receipt.get("results",[]))}
    except (OSError,ValueError,KeyError,TypeError):
        return {"healthy":False,"smoke_pass":False,"reason":"local health or receipt unavailable"}
def direct_observation():
    try:
        r=read_json(TOOL_RECEIPT)
        return {x["tool"]:x["pass"] is True for x in r["results"]}
    except (OSError,ValueError,TypeError,KeyError):
        return {}
def direct_goal(goal):
    normalized=" ".join(goal.casefold().strip().rstrip("?.!").split())
    routes={
      "show canonical status":"lequtis_status",
      "check lequtis status":"lequtis_status",
      "show lequtis status":"lequtis_status",
      "verify canonical event chain":"lequtis_verify",
      "verify lequtis event chain":"lequtis_verify",
    }
    return routes.get(normalized)
def validate_registry(r):
    if r.get("schema")!="lequtis.cube.registry.v1":
        raise ValueError("unrecognized registry")
    for group in ("models","harnesses","tools"):
        entries=r.get(group)
        if not isinstance(entries,list) or not entries or any(not isinstance(x,dict) or not isinstance(x.get("id"),str) or not x["id"] for x in entries):
            raise ValueError("invalid passport group: "+group)
        ids=[x["id"] for x in entries]
        if len(set(ids))!=len(ids): raise ValueError("duplicate passport: "+group)
    model_ids={x["id"] for x in r["models"]}
    for h in r["harnesses"]:
        if not set(h["compatible_models"]).issubset(model_ids): raise ValueError("unknown compatible model")
    return r
def rank_candidates(candidates):
    eligible=[x for x in candidates if x.get("eligible") is True]
    def key(x):
        m=x.get("observed_metrics",{})
        return (-float(m.get("pass_rate",0)),float(m.get("latency_s",float("inf"))),str(x.get("model")),x["harness"])
    return sorted(eligible,key=key)
def inventory():
    r=validate_registry(read_json(REG))
    o=local_observation()
    try:
        enum=read_json(ENUM_RECEIPT)
        o["classification_fixture"]={"pass":enum["pass"],"pass_count":enum["pass_count"],"test_count":enum["test_count"],"scope":enum["scope"]}
    except (OSError,ValueError,KeyError,TypeError):
        o["classification_fixture"]={"pass":False,"scope":"missing evidence"}
    o["direct_tools"]=direct_observation()
    return {"schema":"lequtis.cube.inventory.v1","observed_utc":datetime.now(timezone.utc).isoformat(),"resources":resources(),"local":o,"components":r,"harness_health":{"local_llama":o["healthy"],"hermes":active("hermes-gateway.service"),"collective_mcp":active("lequtis-mcp.service")},"scope":"observed presence and bounded smoke evidence; not production acceptance"}
def infer_profile(goal):
    # Unknown goals are never silently treated as simple or cheap.
    for name,pattern in RULES:
        if re.search(pattern,goal,re.I): return name
    return "unclassified"
def plan(goal, profile="auto", private_only=True):
    if not isinstance(goal,str) or not goal.strip() or len(goal)>4000: raise ValueError("goal must contain 1-4000 characters")
    if type(private_only) is not bool: raise ValueError("private_only must be boolean")
    if profile!="auto" and profile not in PROFILES: raise ValueError("invalid profile")
    p=infer_profile(goal) if profile=="auto" else profile
    inv=inventory()
    r=inv["components"]
    out={"schema":"lequtis.cube.plan.v1","profile":p,"private_only":private_only,"budget_eur":0,"execution_authorized":False,"automatic_dispatch":False,"independent_verification_required":True,"resources":inv["resources"],"selected":None,"candidates":[],"status":"blocked","next_gate":"classify objective explicitly"}
    direct=direct_goal(goal) if profile=="auto" else None
    if direct:
        out["profile"]="deterministic_read"
        out["requirements"]={"model_capability":None,"harness_capability":"read_only_mcp","tool_capabilities":[direct]}
        ready=bool(inv["harness_health"].get("collective_mcp") and inv["local"].get("direct_tools",{}).get(direct))
        option={"model":None,"quantization":None,"harness":"collective_mcp","tools":[direct],"eligible":ready,"reasons":[] if ready else ["missing live tool receipt or service health"]}
        out["candidates"]=[option]
        if ready:
            out["selected"]=option
            out["status"]="qualified_proposal"
            out["next_gate"]="call existing read-only MCP tool; verify fresh result"
        else:
            out["next_gate"]="retest the existing read-only tool"
        return out
    if p=="unclassified": return out
    need,harness_need,tools=PROFILES[p]
    out["requirements"]={"model_capability":need,"harness_capability":harness_need,"tool_capabilities":tools}
    for model in r["models"]:
        reasons=[]
        if model["location"]!="local" and private_only: reasons.append("private-only policy")
        if model["cost"]!="zero_verified": reasons.append("zero cost not verified")
        if model["id"]=="existing-qwen":
            if not inv["local"]["smoke_pass"]: reasons.append("local smoke or health unavailable")
            if need!="short_text": reasons.append("required capability not independently tested")
        else: reasons.append("model not live accepted")
        for h in r["harnesses"]:
            why=list(reasons)
            if model["id"] not in h["compatible_models"]: why.append("model/harness compatibility not accepted")
            if harness_need not in h["capabilities"]: why.append("harness capability not accepted")
            if not inv["harness_health"].get(h["id"],False): why.append("harness health not observed")
            chosen_tools=[]
            for cap in tools:
                ts=[t for t in r["tools"] if cap in t["capabilities"] and t["status"]=="tested_readonly" and inv["harness_health"].get(t["health_dependency"],False)]
                if not ts: why.append("tool gate: "+cap)
                else: chosen_tools.append(ts[0]["id"])
            option={"model":model["id"],"quantization":model["quantization"],"harness":h["id"],"tools":chosen_tools,"eligible":not why,"reasons":why}
            if model["id"]=="existing-qwen" and inv["local"].get("test_count"):
                option["observed_metrics"]={"pass_rate":inv["local"]["pass_count"]/inv["local"]["test_count"],"latency_s":inv["local"]["elapsed_s"]}
            out["candidates"].append(option)
    eligible=rank_candidates(out["candidates"])
    if eligible:
        out["selected"]=eligible[0]; out["status"]="qualified_proposal"; out["next_gate"]="confirm task scope; execute through existing approved route; verify actual output"
    else:
        out["next_gate"]="benchmark missing model capability and verify free/private route, harness compatibility and tool authorization; retain unresolved obligation"
    return out
if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=["inventory","plan"])
    parser.add_argument("goal",nargs="?",default="")
    parser.add_argument("--profile",default="auto")
    parser.add_argument("--allow-remote-proposals",action="store_true")
    args=parser.parse_args()
    print(json.dumps(inventory() if args.command=="inventory" else plan(args.goal,args.profile,not args.allow_remote_proposals),indent=2))

