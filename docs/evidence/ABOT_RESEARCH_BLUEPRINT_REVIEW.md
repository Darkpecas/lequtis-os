# Assimilation review: ABot research blueprint

**Disposition:** `SELECTIVE_HARVEST` — design evidence reviewed; no runtime, code or dependency adopted.
**Candidate:** "ABot: Research Blueprint for a Platform-Independent Personal AI System" (uploaded PDF, 10 pages, prepared 6 September 2026 from official product documentation and repositories of Grok Bot, Hermes Agent, OpenClaw, OpenHands and CrewAI).
**Canonical baseline:** `Darkpecas/lequtis-os`, branch `claude/epic-allen-qb380f`.

## Evidence boundary

The PDF was read page by page. Its cited sources were not re-fetched and no upstream code was inspected or imported. Claims about the five reference systems are recorded here as the blueprint's claims, not as independently verified facts. The document itself states that it copies no source code and that licence review is required before any import.

## Where the blueprint agrees with LeQutis

LeQutis already holds the principles the blueprint arrives at independently:

- **Gateway as the only coordinator** of identity, permissions, task state, approvals and events. The blueprint's "gateway / control plane" maps to the LeQutis kernel (`core/lequtis.py`) and its single hash-chained event ledger.
- **Model independence.** Models are replaceable workers. The blueprint's model registry and provider-neutral router match the existing `LEQUTIS_WORKER` modes (deterministic, script, OpenAI-compatible HTTP).
- **Policy separate from memory and from tools.** The blueprint's "memory should not enforce permissions" matches the existing rule that ACT stays the safe registry.
- **Append-only audit and recovery.** Its event-record requirements (request, plan version, model choice, tool I/O, approvals, side effects, verification) extend the existing `events` table, which already hash-chains each phase of the loop.
- **Skills as proposals.** Agent-authored skills enter a proposal state and need human approval. This matches the existing sandbox → admission → retire lifecycle and the verifier that rejects self-report.
- **Defer list.** Unrestricted shell, self-modification, autonomous credential handling and financial actions are deferred. These are already excluded by the registered-actions-only rule in `README.md`.

## Where the blueprint adds something new

1. **Two-tier memory with provenance and lifecycle metadata.** A small user-editable profile plus a searchable archive. Each record needs source, timestamp, confidence, scope, retention and approval state, and "a memory without a source is an unverified assertion." LeQutis has memory rows and a knowledge registry but not yet confidence, scope or retention fields. This is the most valuable gap to close.
2. **Explicit execution-boundary display.** Before a risky run, show mounted paths, network access, environment variables and available credentials. Relevant once a non-host runner exists.
3. **Dry-run, retry-from-step and export of a run record.** Not present in the current loop. Useful for the planned bounded task runner.
4. **Delivery states** (pending, confirmed, sent, failed, possibly duplicated) for any external message. Relevant only once a channel adapter exists. Currently deferred.
5. **Capability-based permission table** (read workspace: allowed; cloud model with private data: ask or block; modify production: explicit approval; credentials and identity checks: human takeover only; change ABot's own permissions: never self-authorise). This is a clean policy specification to encode in the registry.
6. **Phased roadmap** (local core → task execution → dashboard → memory and skills → specialist agents → optional adapters). This is a sensible sequence and is adopted below as the planning baseline.

## Findings and cautions

- **Naming.** The blueprint calls the system "ABot". The repository's identity is LeQutis. The blueprint's own definition ("the intelligence layer ... yours") fits LeQutis. Adopting the name "ABot" would create a parallel identity, which the repo rules forbid. **Decision: treat ABot as a research label; keep LeQutis as the sovereign identity.** Alan to confirm.
2. **"Local-first" is not yet true here.** The current kernel runs locally on SQLite, but the Hermes and Hostinger routes are operator-gated and unverified. The blueprint's local-model-first routing has no local model adapter in the repo yet.
3. **Multi-agent.** The blueprint's default is a single coordinator with bounded specialists. This matches the repo's current direction. Do not add a swarm.
4. **Host execution.** The blueprint, citing OpenHands, warns that host execution is dangerous without a real sandbox. The current loop's ACT is an allowlisted registry, not a shell, which is the correct posture. Any future runner must be a container or other real sandbox.
5. **Source reliability.** Reference-system claims (for example Hermes's security characteristics) are cited but not verified in this review. Verify against the upstream repositories before any design decision relies on them.
6. **AutoGen** was not reviewed by the source. The blueprint makes no claim about it. Out of scope here.

## Assimilation decision

- **Harvest** (planning input only): the memory provenance schema, the capability permission table, the run-record and dry-run requirements, and the phased roadmap.
- **Reject:** the ABot name as a runtime identity; any plan that adds a parallel memory store or an unbounded multi-agent society; unrestricted shell access.
- **Defer:** channel adapters, browser and device control, voice, marketplace skills.
- **Do not import** any code or library named in the references without a separate licence and dependency review.

This is a selective research and evidence assimilation. It is not a runtime integration and it adds no executable behaviour.
