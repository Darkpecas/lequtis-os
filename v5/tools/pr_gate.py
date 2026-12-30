#!/usr/bin/env python3
"""PR gate checklist helper: a checklist helper, not a lock.

Reads one PR payload (JSON file) and exits 0 with {"ok": true} only when every condition
holds, otherwise exits 1 with {"ok": false, "reason": ...} and no traceback.

This is a checklist helper, not a lock. It is not identity: all agents push through the
same GitHub account and anyone can write a payload that says anything. The real control on
`main` is GitHub branch protection plus Alan's GO GATE.

Payload shape (DESIGN.md section 5.1a, Q ruling 32d4940):
  {"reviewer": "<name>", "review_commit": "<sha>", "head_sha": "<sha>", "merged": false,
   "required_checks": ["<name>", ...], "checks": {"<name>": "<conclusion>"}}

Conditions:
  - reviewer is in REVIEWERS (Oracle, Chief of Staff, Alan: agents that do not author
    commits on the branch they review; Q authors, so Q is not a reviewer);
  - review_commit equals head_sha (otherwise stale_review);
  - every required check is present and has conclusion "success";
  - merged is false;
  - every field is present with the right type and the JSON parses.
"""
from __future__ import annotations

import json
import sys

REVIEWERS = ("Oracle", "Chief of Staff", "Alan")
REQUIRED_FIELDS = ("reviewer", "review_commit", "head_sha", "merged", "required_checks", "checks")


def check_pr(pr) -> tuple[bool, str]:
    """Return (ok, reason) for one decoded PR payload."""
    if not isinstance(pr, dict):
        return False, "malformed_payload"
    for field in REQUIRED_FIELDS:
        if field not in pr:
            return False, f"missing_field:{field}"
    reviewer = pr["reviewer"]
    if not isinstance(reviewer, str) or not reviewer.strip():
        return False, "malformed_field:reviewer"
    if not isinstance(pr["review_commit"], str) or not isinstance(pr["head_sha"], str):
        return False, "malformed_field:sha"
    if not isinstance(pr["merged"], bool):
        return False, "malformed_field:merged"
    if not isinstance(pr["required_checks"], list) or not all(isinstance(c, str) for c in pr["required_checks"]):
        return False, "malformed_field:required_checks"
    if not isinstance(pr["checks"], dict):
        return False, "malformed_field:checks"
    if reviewer not in REVIEWERS:
        if reviewer.strip().lower() == "q":
            return False, "reviewer_is_author"
        return False, "reviewer_not_allowed"
    if pr["review_commit"] != pr["head_sha"]:
        return False, "stale_review"
    for name in pr["required_checks"]:
        if name not in pr["checks"]:
            return False, f"check_missing:{name}"
        if pr["checks"][name] != "success":
            return False, f"check_not_green:{name}"
    if pr["merged"] is not False:
        return False, "pr_merged"
    return True, "ok"


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0
    if len(argv) != 2:
        print(json.dumps({"ok": False, "reason": "usage: pr_gate.py <pr.json>"}))
        return 1
    try:
        with open(argv[1], "r", encoding="utf-8") as fh:
            pr = json.load(fh)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(json.dumps({"ok": False, "reason": f"malformed_json: {type(exc).__name__}"}))
        return 1
    try:
        ok, reason = check_pr(pr)
    except Exception as exc:  # noqa: BLE001 - a checklist helper never prints a traceback
        ok, reason = False, f"error: {type(exc).__name__}"
    print(json.dumps({"ok": ok, "reason": reason}))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
