#!/usr/bin/env python3
"""Fail closed unless pr-gate receipt literally allows merge with no blockers."""
import json, sys

def enforce(verdict):
    if not isinstance(verdict, dict):
        return False, "receipt is not an object"
    blocking = verdict.get("blocking")
    if not isinstance(blocking, list) or any(not isinstance(x, str) for x in blocking):
        return False, "blocking is not a valid list"
    if verdict.get("merge_allowed") is not True:
        return False, f"merge_allowed is not literal true; blocking={blocking}"
    if blocking:
        return False, f"blocking is not empty: {blocking}"
    return True, "merge_allowed=true and blocking=[]"

def main(path="evidence/pr-gate-receipt.json"):
    try:
        verdict=json.load(open(path,encoding="utf-8"))
    except Exception as e:
        print(f"Invalid gate receipt: {e}"); return 1
    ok,msg=enforce(verdict); print(msg); return 0 if ok else 1
if __name__=="__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv)>1 else "evidence/pr-gate-receipt.json"))
