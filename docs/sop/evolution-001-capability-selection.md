---
id: EVO-001
title: Continuous comparative capability evolution
owner: alan_operator
version: 0.1.0
status: draft
last_reviewed: 2026-12-03
sources:
  - https://github.com/Darkpecas/lequtis-os/issues/58
  - https://github.com/Darkpecas/lequtis-os/issues/20
  - docs/LIQUID_NEUROLOGY_DESIGN_CONTEXT.md
  - https://www.thoughtworks.com/insights/articles/fitness-function-driven-development
  - https://airc.nist.gov/airmf-resources/playbook/measure/
evidence_status: proposal
---

# EVO-001 | Continuous comparative capability evolution

## Purpose
Finding a suitable solution must not automatically terminate investigation of superior alternatives. Existing systems are incumbents, not privileged solutions. Discover alternatives outside the existing stack, including new combinations, selective harvesting and doing nothing. Preserve continuity while searching for the best demonstrated fit to LeQutis's purpose as a personal AI partner.

## Scope
All models, quantizations, harnesses, MCPs, skills, browser/computer/terminal environments, workflow engines, infrastructure and storage. This procedure is a proposed governance extension, not runtime proof or a claim that ET participated.

## Prerequisites
- LeQutis owns priorities, authorization, decisions, memory and agenda. TBQ orchestrates investigation and assimilation; Oracle challenges strategy; DOC maintains open obligations; OG5 dispatches delegated work; Hermes executes; independent Verifier gates acceptance. See #58.
- Recover current artifacts, actual versions, resource constraints, permissions, source/licence terms and baseline receipts before changing anything.
- Default zero incremental expenditure, isolated test data, least privilege, private networking, human approval where required. No account creation, payment authorization or production switchover inferred.
- Existing issue #20 remains the live sovereign-loop acceptance gate. Never claim a new deployment or canonical state update from documentation or CI.

## Steps
1. INVENTORY: identify the capability gap and incumbent by version, actual measured behaviour, cost and dependencies. Read `git rev-parse HEAD` and `git status --short` in the authorized checkout; record source and scope.
2. DISCOVER: TBQ commissions independent searches across primary docs, upstream repositories, release history, research, negative evidence, competing implementations and alternatives outside the incumbent ecosystem. For public-source starting points use `git ls-remote <authorized-public-repository-url> HEAD` and record the resolved revision. Do not equate repository activity with quality.
3. CHALLENGE: include the incumbent, at least two credible challengers when available, a hybrid/harvest-only alternative and a no-change baseline. Record failed searches and explain absent candidates. Seek contrary evidence and test assumptions; research is not limited to existing systems.
4. DESIGN: pre-register identical workload, input corpus, resource ceiling, success criteria, repetitions, failure injection, independent evaluator and rollback. Record commands and fixtures per experiment; do not claim these exist until implemented. Proposed weights: completion 25, recovery 20, cost 15, security/privacy 15, adaptability 10, resource efficiency 5, interoperability 5, maintainability/portability 5. Weights total 100 and require LeQutis approval; hard gates cannot be averaged away.
5. EXPERIMENT: authorized isolated workers execute the registered commands against each candidate. Capture task IDs, version pins, stdout/stderr, timing, resource usage, cost and artifact hashes (e.g. `sha256sum <receipt-file>`). Test crash/restart, duplicate/replay, failure, concurrency, persistence, fresh-session readback, and security boundaries as applicable.
6. VERIFY: independent evaluator checks receipts and comparable conditions, including uncertainty and missing measurements. Reject self-report as acceptance. No candidate passes with unapproved spend, unacceptable exposure, data loss or violated sovereignty.
7. SELECT: compare Pareto trade-offs and score only verified evidence. LeQutis decides adopt, combine, harvest, hold, reject or retain incumbent. Record rationale, dissent, evidence, versions, migration/rollback and review triggers in the decision ledger. A suitable result can unblock a bounded task while the comparative research obligation remains open.
8. EVOLVE: stage reversible changes; verify migration and live acceptance before promotion. Reassess on failures, capability changes, new candidates, price/licence drift, or at the existing review cadence. Use existing DOC/TBQ orchestration, not a duplicate scheduler. Where evidence is incomplete, persist next authorized action and blocker. Bound each research cycle by pre-approved time/compute; do not claim global optimality.
9. REMEMBER: update SOP, source/claim register, graph nodes/edges, decision log, benchmark receipts, failed hypotheses and authorized projections. Record exact destination and revision and read back independently. Use kernel-authorized writes only for canonical memory.

## Candidate research queue (not ranked, not installed)
| Domain | Incumbent / comparison set |
|---|---|
| Workforce | Hermes; Paperclip; OpenClaw |
| Durable execution | Existing ledger; DBOS; Restate; Temporal; LangGraph as reasoning checkpoint layer |
| Isolated agent computers | AIO Sandbox; Cua; OpenHands; E2B |
| Browser | Playwright; Browser Use; Steel; Skyvern; FreeComputerUse |
| Infrastructure | Hostinger; Oracle Cloud; Hetzner; fresh free-tier search |
| Cognitive composition | Alternative model/harness/quantization/MCP combinations; hybrid and harvest-only |
 
Upstream seed links: https://github.com/PaperclipAI/paperclip ; https://github.com/NousResearch/hermes-agent ; https://github.com/openclaw/openclaw ; https://github.com/dbos-inc/dbos-transact-py ; https://github.com/restatedev/restate ; https://temporal.io/ ; https://github.com/langchain-ai/langgraph ; https://github.com/agent-infra/sandbox ; https://github.com/trycua/cua ; https://github.com/OpenHands/OpenHands ; https://github.com/e2b-dev/E2B ; https://github.com/microsoft/playwright-mcp ; https://github.com/browser-use/browser-use ; https://github.com/steel-dev/steel-browser ; https://github.com/Skyvern-AI/skyvern ; https://github.com/OthmaneBlial/FreeComputerUse . All require fresh verification of licence, architecture, version, cost and applicability.

## Verification
- Graph static check: parse each line of `knowledge/graph/nodes.jsonl` and `knowledge/graph/edges.jsonl`; verify unique node IDs, no dangling endpoints, allowed node/edge types, source/date/status on every record and SOP path resolution. For JSON syntax: `python3 -c 'import json,pathlib; [json.loads(l) for p in pathlib.Path("knowledge/graph").glob("*.jsonl") for l in p.read_text().splitlines() if l.strip()]'`. Expected: exit 0.
- Each proposed experiment requires actual executable commands, output receipts and independent replay before a status upgrade. No live benchmarks are included in this amendment.
- Existing live acceptance remains #20; governance enforcement remains #58; no gates are closed here.

## Rollback
Documentation-only branch: revert the reviewed commit(s) if incorrect; preserve supersession history. Runtime changes require a separate approved restoration plan, verified backups and rollback test before deployment.

## Known failure modes
Incumbent bias; premature search termination; benchmark leakage; incomparable cost/compute; fabricated swarm participation; stale licenses; promoting CI/local proof to live proof; lost obligations; duplicate infrastructure. Match against `knowledge/FAILED_HYPOTHESES.jsonl` before assigning historical IDs; do not invent them.

## Change log
2026-12-03: proposed dedicated comparative evolution procedure, graph seed and research queue. No live runtime, canonical database or external projection changed.

## Voice knowledge intake
Apply [KNOW-001](knowledge-001-voice-transcript-capture.md) to authorized spoken research, decisions, corrections and assistant output before assimilation. Preserve private source text separately from derived knowledge and evidence. Missing transcripts remain open obligations; do not claim capture without verified read-back.

## Foundational Liquid Neurology workstream
Apply [COG-001](cognition-001-liquid-neurology.md). LN is a foundational adaptive cognitive architecture, not a subordinate research-swarm function. Run recovery, durable execution, cognitive research, isolated computer experiments, infrastructure comparison and knowledge reconciliation as dependency-aware parallel tracks. Preserve current operation; verify all changes independently. The strategic programme is a proposal, not a deployed system.
