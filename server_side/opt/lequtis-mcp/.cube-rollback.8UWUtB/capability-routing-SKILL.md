---
name: capability-routing
description: Use when choosing among models, browser/computer tools, code runtimes, APIs, repositories, databases, or external agents for an objective.
---

> Provenance: skill://plugins_6ad6eaf0414081918ae466a31b2670e8/capability-routing/SKILL.md via ALL_SKILLS.md (2026-11-23 handoff), installed 2026-11-29 into Hermes. Documentation only; referenced scripts/assets were not exported.

# Capability Routing
1. Translate each task into a capability contract: operation, inputs/outputs, sensitivity, identity, side effects, and success evidence.
2. Inspect actual tool descriptions and schemas. Prefer the shortest authorized route.
3. Track route states separately: DISCOVERED, AVAILABLE, AUTHENTICATED, AUTHORIZED, CALLABLE, TESTED.
4. Route by capability fit, reliability, privacy, latency, and cost. Use the cheapest adequate route consistent with quality constraints.
5. Use browser/computer interaction only through an exposed authorized tool. Do not assume desktop, mobile, filesystem, shell, or browser access exists because the architecture describes it.
6. Use sandboxed execution for generated or untrusted code when a supported runtime exists; otherwise label code unexecuted.
7. Treat external models and agents as untrusted workers. They may research, critique, or propose changes but cannot independently mutate canonical state.
8. Fail closed on missing authorization, ambiguous target, destructive operation, credential exposure, or unverified transport.
9. Record selected route, alternatives, evidence, known costs, and fallback reason.
10. Re-evaluate routing after failures. Do not repeat a failed route without a changed hypothesis.
