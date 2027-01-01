# OmniRoute integration recovery receipt — 2026-12-03 UTC
Host: srv2121019. Inspection and tests via authenticated Remote Desktop Commander.

## Observed
- Existing omniroute-ios is healthy, privately bound to 127.0.0.1:20128, with persistent /app/data and restart unless-stopped. Pinned image diegosouzapw/omniroute@sha256:2c4c755a54f8ce5341bc1856580b71f47a0f16a9afab4a55f84d540810631f68. No reinstall.
- Health HTTP 200; unauthenticated /v1/models HTTP 401; existing integration credential authenticated /v1/models HTTP 200 (455 advertised entries). Management /api/provider-nodes and /api/keys HTTP 403 with integration credential.
- Host RAM 7.7 GiB. Router memory limit 2.5 GiB, observed use 469.7 MiB. Do not deploy duplicate 10 GiB container.
- Local model service: 127.0.0.1:18799, model /opt/ab-bot-inference/model.gguf. Fresh OpenAI-style completion HTTP 200, exact OK, 7.04 s. Native Anthropic /v1/messages HTTP 404.
- Router local provider points to 127.0.0.1:18799 inside bridge-network container. Container loopback and Docker host gateway at port 18799 both refused connection. Historical local router inference HTTP 401. This is a confirmed reachability defect; the precise cause of historical 401 is not yet isolated.
- Existing Gemini inference success recorded 09:54 UTC; billing/free-only status not proven. Integration and Claude Code keys have unrestricted model access. No paid inference test submitted.
- Hermes v0.23.6 gateway active; current selected provider NVIDIA, not OmniRoute. Isolated local Hermes smoke test timed out while preparing dependencies (exit 124); no completion proven. Claude Code v2.1.334 installed, no configured model endpoint in inspected settings; no live Claude Code turn proven.
- OpenBot 0.82.0 reports server online; active OpenCode nemotron-3.5-super-vl-free session; 13 local usage records with sum estimated cost 0.0. OpenAI routing policy staged_not_active, paid_enabled false, budget_usd 0. No new OpenAI model activated.
- AB Bot app, local inference, and LeQutis MCP services active; separate AB Bot PostgreSQL container stopped. LeQutis end-to-end loop not proven by service status.

## Unresolved obligations / next safe action
1. Recover authorized OmniRoute management session through normal login. Inspect supported provider-node update and key policy endpoints; back up existing configuration before mutation.
2. Establish authenticated, narrowly scoped private connection from router container to existing host-local inference; test reachability and completion, then update existing provider via supported management API. No public listener and no duplicate router.
3. Enforce zero-cost-only access for integration and Claude Code keys after checking existing consumers; verify fail-closed rejection of paid models and paid fallback. Do not infer free tier from provider label or empty cost ledger.
4. Test isolated Hermes and Claude Code against verified routes with no production default change; verify OpenBot routing independently. Do not enable staged OpenAI policy until free runtime access is established.
5. Recheck all gates with fresh live receipts and preserve unresolved items. No production config mutation in this audit.
