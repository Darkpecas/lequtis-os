"""LeQutis MCP server (host-side, loopback only) for Hermes on the existing VPS.

Kernel: /opt/lequtis (Darkpecas/lequtis-os main, read-only checkout).
Canonical state: /var/lib/lequtis/lequtis.db (LEQUTIS_STATE).
Every call shells out to the kernel CLI in a fresh process, so results are
read back from persisted state, never from this process's memory.
Read-only. The single canonical write path is PR #30's stdio intake
(runtime/hermes-stdio-connector, lequtis_canonical_write), which Hermes launches itself.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

from mcp.server.fastmcp import FastMCP

KERNEL = Path(os.environ.get("LEQUTIS_ROOT", "/opt/lequtis"))
STATE = Path(os.environ.get("LEQUTIS_STATE", "/var/lib/lequtis"))
PY = os.environ.get("LEQUTIS_PYTHON", "/opt/lequtis-venv/bin/python")
STATUS_FILE = STATE / "status.json"
KEY_RE = re.compile(r"^[A-Za-z0-9._:-]{4,80}$")

mcp = FastMCP("lequtis", host="127.0.0.1", port=int(os.environ.get("LEQUTIS_MCP_PORT", "8765")))


def _kernel(*args: str, timeout: int = 120) -> dict:
    env = {"PATH": "/usr/bin:/bin", "LEQUTIS_ROOT": str(KERNEL), "LEQUTIS_STATE": str(STATE),
           "HOME": "/root"}
    p = subprocess.run([PY, str(KERNEL / "core" / "lequtis.py"), *args], cwd=str(KERNEL), env=env,
                       capture_output=True, text=True, timeout=timeout)
    out = p.stdout.strip()
    try:
        parsed = json.loads(out) if out else None
    except json.JSONDecodeError:
        parsed = out
    return {"exit": p.returncode, "result": parsed, "stderr": p.stderr.strip()[-500:]}


@mcp.tool()
def lequtis_status() -> str:
    """Read-only: LeQutis kernel status plus the latest health file (status.json)."""
    health = json.loads(STATUS_FILE.read_text()) if STATUS_FILE.exists() else None
    return json.dumps({"kernel": _kernel("status"), "health_file": health}, indent=2)


@mcp.tool()
def lequtis_verify(correlation_id: str = "") -> str:
    """Read-only: verify the event hash chain and, if a correlation_id is given,
    independently check that run's persisted task/agenda/artifact state."""
    if correlation_id and not KEY_RE.match(correlation_id):
        return json.dumps({"ok": False, "error": "bad correlation_id"})
    args = ["verify-independent"] + ([correlation_id] if correlation_id else [])
    return json.dumps(_kernel(*args), indent=2)


@mcp.tool()
def lequtis_search(query: str) -> str:
    """Read-only: search LeQutis canonical memory and knowledge for a substring."""
    q = (query or "").strip()[:200]
    if not q:
        return json.dumps({"ok": False, "error": "empty query"})
    return json.dumps(_kernel("search", q), indent=2)


@mcp.tool()
def lequtis_collective_inventory() -> str:
    """Observe current collective roles, services and canonical DB, read-only."""
    from collective import inventory
    return json.dumps(inventory())

@mcp.tool()
def lequtis_collective_route(goal: str) -> str:
    """Recommend existing specialist skills for a goal; no dispatch or approval."""
    from collective import route
    try:
        result=route(goal)
        try:
            from cube import plan
            result["cube"]=plan(goal)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            result["cube"]={"status":"blocked","reason":type(exc).__name__,"execution_authorized":False}
        return json.dumps(result)
    except ValueError as exc:
        return json.dumps({"ok": False, "error": str(exc)})

@mcp.tool()
def lequtis_cube_inventory() -> str:
    """Observe model, quantization, harness and tool candidate passports and local smoke evidence. Read-only."""
    from cube import inventory
    return json.dumps(inventory())

@mcp.tool()
def lequtis_cube_plan(goal: str, profile: str = "auto", private_only: bool = True) -> str:
    """Select a qualified configuration proposal for a goal. Never dispatches or authorizes execution; zero additional spend."""
    from cube import plan
    try:
        return json.dumps(plan(goal, profile, private_only))
    except ValueError as exc:
        return json.dumps({"ok": False, "error": str(exc)})

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
