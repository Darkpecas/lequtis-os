#!/usr/bin/env python3
"""Profile-bound local stdio MCP. No network listener, no canonical write or credential access."""
import argparse, json, os, re, sys, stat
from pathlib import Path
from mcp.server.fastmcp import FastMCP
import workstations as w
p=argparse.ArgumentParser()
p.add_argument("profile",choices=list(w.IDS))
args=p.parse_args()
PROFILE=args.profile
w.require_root()
mcp=FastMCP("lequtis-workstation-"+PROFILE)
def manifests():
    common=json.loads((w.BASE/"shared/catalog.json").read_text())
    own=json.loads((w.BASE/"profiles"/PROFILE/"profile.json").read_text())
    return common,own
@mcp.tool()
def workspace_info()->str:
    """Identify this fixed personal workspace and shared knowledge contract. No independent agent dispatch."""
    common,own=manifests()
    return json.dumps({"profile":PROFILE,"kind":own["kind"],"workspace":"/home/agent",
        "shared_skills":len([x for x in common["universal_skills"] if x["status"]=="instruction_snapshot"]),
        "knowledge_documents":len(common["knowledge"]),"network":"denied",
        "terminal":"local sandbox; bounded execution","desktop":"fixture interaction verified on representative profiles, not a persistent desktop service",
        "browser":"blocked pending secure browser runtime","memory":common["canonical_memory"],
        "approval":"existing operator and canonical authorization gates remain in force"})
@mcp.tool()
def workspace_skill_index()->str:
    """List shared portable skills and this profile's approved local instruction overlay."""
    common,own=manifests()
    return json.dumps({"shared":common["universal_skills"],"own":own["overlay"],"scope":"instruction snapshots, not grants"})
def read_verified(path,expected):
    import hashlib
    if path.is_symlink() or not path.is_file(): raise ValueError("unavailable source")
    with path.open("rb") as f: b=f.read(160001)
    if len(b)>160000 or hashlib.sha256(b).hexdigest()!=expected: raise ValueError("snapshot changed or too large")
    return b.decode("utf-8",errors="replace")
@mcp.tool()
def workspace_read_skill(skill:str)->str:
    """Read an exact allowlisted shared or own skill snapshot. Skills are reference instructions, never permissions."""
    common,own=manifests()
    for entry in own["overlay"]+common["universal_skills"]:
        if entry.get("skill")==skill and entry.get("status")=="instruction_snapshot":
            for root in (w.BASE/"profiles"/PROFILE/"skills",w.BASE/"shared/skills"):
                path=root/skill/"SKILL.md"
                if path.is_file():
                    try: return read_verified(path,entry["sha256"])
                    except ValueError: continue
    return json.dumps({"error":"skill_not_available_or_verified"})
@mcp.tool()
def workspace_knowledge_index()->str:
    """List read-only shared LeQutis repository knowledge with source revision and hashes."""
    common,_=manifests()
    return json.dumps(common["knowledge"])
@mcp.tool()
def workspace_read_knowledge(path:str)->str:
    """Read an exact shared repository document. No access to private memory, credentials, or histories."""
    common,_=manifests()
    for entry in common["knowledge"]:
        if entry["path"]==path:
            try: return read_verified(w.BASE/"shared/knowledge"/path,entry["sha256"])
            except ValueError: break
    return json.dumps({"error":"knowledge_not_available_or_verified"})
@mcp.tool()
def workspace_terminal(argv:list[str])->str:
    """Execute a bounded command in this profile's offline sandbox. No host terminal, no network, no other homes. Use only for authorized workspace tasks."""
    if not argv or not all(isinstance(s,str) and "\0" not in s for s in argv):
        return json.dumps({"error":"invalid_argv"})
    try:
        # Resource caps are applied by the existing root-controlled launcher.
        rc,out=w.run(PROFILE,argv,timeout=25)
        return json.dumps({"profile":PROFILE,"exit":rc,"output":out,"network":"denied","scope":"isolated workspace"})
    except (ValueError,OSError,RuntimeError) as e:
        return json.dumps({"error":type(e).__name__,"detail":str(e)[:300]})
if __name__=="__main__": mcp.run(transport="stdio")

