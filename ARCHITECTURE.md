# LeQutis Initial Architecture

LeQutis is a persistent agentic partner.

Permanent concepts:
- identity
- relationship continuity
- memory
- knowledge
- skills
- experience
- agenda
- evidence
- evolutionary history

Replaceable concepts:
- LLM
- coding agent
- tool provider
- orchestration implementation
- storage implementation
- individual skills

Evolution loop:

experience
-> evaluation
-> learning
-> knowledge/skill update
-> limitation detection
-> improvement proposal
-> sandbox experiment
-> benchmark
-> migration
-> monitoring
-> rollback

The current architecture is deliberately evolutionary.

Operating capabilities (UNVERIFIED proposal): see
`docs/OPERATING_CAPABILITIES.md`. Every reply to Alan includes a voice
memo alongside the text; one
append-only shared-memory ledger as the continuity principle (tool-local
memory is a projection); multi-tool handoff and resume through that ledger
by comparing supplied checksum strings and freshness flags (the policy
does not itself compute a SHA-256 or measure age yet); truth, purity and
integrity as operational rules. Canonical truth remains GitHub and the
evidence ledger. Source: Grok voice session 2026-12-06, relayed by Alan.
These rules are not live until Alan confirms after the originating stress
test. Production changes still need the SOP v2.5 triple gate (LeQutisOS +
TBQ + Alan). Details not yet captured (including the ledger schema) are
not invented here.
