from pathlib import Path
import ast, os, sys
stage=Path("/opt/lequtis-mcp/.collective-stage.ACjueF")
mcp=Path("/opt/lequtis-mcp/server.py")
app=Path("/opt/lequtis-app/server.py")
soul=Path("/root/.hermes/SOUL.md")
m=mcp.read_text(); a=app.read_text(); s=soul.read_text()
assert "def lequtis_collective_inventory(" not in m
assert 'path == "/api/collective"' not in a
assert "COLLECTIVE ROUTING V1" not in s
m=m.replace('if __name__ == "__main__":', '''@mcp.tool()
def lequtis_collective_inventory() -> str:
    """Observe current collective roles, services and canonical DB, read-only."""
    from collective import inventory
    return json.dumps(inventory())

@mcp.tool()
def lequtis_collective_route(goal: str) -> str:
    """Recommend existing specialist skills for a goal; no dispatch or approval."""
    from collective import route
    try:
        return json.dumps(route(goal))
    except ValueError as exc:
        return json.dumps({"ok": False, "error": str(exc)})

if __name__ == "__main__":''',1)
needle='        elif path == "/api/pending":'
assert a.count(needle)==1
a=a.replace(needle, '''        elif path == "/api/collective":
            try:
                result = subprocess.run(
                    [sys.executable, "/opt/lequtis-mcp/collective.py", "inventory"],
                    capture_output=True, text=True, timeout=60, check=True)
                self.send_json(200, json.loads(result.stdout))
            except (OSError, ValueError, subprocess.SubprocessError):
                self.send_json(503, {"error": "collective_unavailable"})
'''+needle,1)
s += "\n\n## COLLECTIVE ROUTING V1 (operator-directed, 2 Dec 2026)\nFor technical, integration, recovery, strategic or evolutionary work, proactively call the existing LeQutis MCP collective route tool (lequtis_collective_route, discover its host prefix) with a minimal non-sensitive goal. Load the selected existing skills, including plug-m whenever capability engineering is useful; do not require a manual mention. Use lequtis_collective_inventory for current observed status when needed. If the route tool is unavailable, use the existing capability-routing and plug-m skills and label the unavailable route. Treat these selections as advice, not independently executed agents or approval. Keep the existing Trinity review, canonical write and human approval gates. Routine conversation requires no extra routing.\n"
for name,value in [("mcp-server.py",m),("app-server.py",a)]:
 ast.parse(value); (stage/name).write_text(value)
(stage/"SOUL.md").write_text(s)
print("Staged MCP, PWA and Hermes routing hook; syntax checks passed.")

