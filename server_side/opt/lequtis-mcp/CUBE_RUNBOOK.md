# Intelligence Cube operational runbook
Updated: 2026-12-02T22:34:28.164178+00:00
Status: deployed advisory routing; full adaptive execution acceptance OPEN.

## Authority
LeQutis remains the sovereign decision layer. Existing Hermes execution, approval, canonical intake and independent verification boundaries remain unchanged. The Cube is a read-only planner inside the existing loopback MCP, not another agent service. Budget zero; local/privacy-first; do not promote candidates by documentation alone.

## Live interfaces
- lequtis_cube_inventory: inspect model, quantization, harness and tool passports and observations.
- lequtis_cube_plan: propose a configuration; never dispatch or authorize.
- lequtis_collective_route: retains its original result and adds the Cube proposal.
- Existing status, search, inventory and verification interfaces preserved.

## Evidence
- Model passports: 8; harness passports: 7; tool passports: 7. Presence is not acceptance.
- Unit/regression tests: 29 passed.
- Production MCP live checks: 10/10, 2026-12-02T22:33:28.433521+00:00.
- Canonical status and independent event-chain verification passed. Qualified deterministic routes need no LLM.
- Installed Qwen2.5 0.5B: exact short-text benchmark 3/4; FRUIT/ANIMAL fixture 4/6; no general model qualification.
- Evidence: cube_live_receipt.json, cube_tool_receipt.json, cube_local_receipt.json, cube_enum_receipt.json.

## Safe verification
Run python3 -m unittest -q test_cube test_collective from this directory.
Run the existing venv Python with verify_cube_live.py 8765. Check systemd service health.
Before any model promotion, record a fresh independent benchmark with actual model identity, quantization, resources, quality, latency, harness compatibility, tool scope and verified zero incremental cost. No parallel model loads while resource headroom is insufficient.

## Unresolved gates
1. Qualified alternative model/quantization benchmark and capacity acceptance; current installed model failed broader fixtures.
2. Live model/harness compatibility and authorization for Hermes and other candidate runtimes.
3. Per-capability MCP/tool probes, generic execution adapter acceptance and end-to-end task/receipt/learning cycle.
4. Actual Hermes/Telegram invocation and independent iPhone round-trip verification.
5. Canonical intake of acceptance evidence via existing gated write path; no direct DB edits.

## Rollback
Prior server and routing skill retained under .cube-rollback.8UWUtB. Restore only affected files and restart existing MCP if required; do not disturb Hermes or canonical state.
